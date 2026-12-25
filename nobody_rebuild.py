#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Nobody-Feed: neueste Oscam-Pakete umbauen und zu Cloudflare R2 schieben.

Was das Skript macht
  1. Packages.gz vom Nobody-Feed holen (https://apt.fury.io/nobody/)
  2. je Paketname nur die hoechste Version nehmen
  3. mit nobody_state.json vergleichen - nur Geaendertes anfassen
  4. .deb herunterladen, in /tmp entpacken
  5. umbauen: geminicamswitch aus Depends raus, systemd-Unit mit Type=forking,
     camd_<name>.json, postinst/prerm, Version mit -dmc1 hoch
  6. wieder als .deb packen, Index schreiben, zu R2 hochladen

Aufruf
  python nobody_rebuild.py --dry-run          nur zeigen, nichts schreiben
  python nobody_rebuild.py --run              wirklich bauen und hochladen
  python nobody_rebuild.py --run --only gp4-cam-oscam-2
"""

import argparse
import email.utils
import gzip
import hashlib
import io
import json
import lzma
import os
import re
import sys
import tarfile
import time
import urllib.request

FEED = "https://apt.fury.io/nobody/"
UA = "Debian APT-HTTP/1.3"
HERE = os.path.dirname(os.path.abspath(__file__))
# Kein Zustand auf der Platte: der Index in Cloudflare ist der Zustand.
OUTDIR = os.path.join(HERE, "dmc", "nobody")
SUFFIX = "-dmc1"
SECRET = os.path.join(HERE, "r2_secret.txt")
DROP_DEP = "geminicamswitch"
# Eigene Oscam-Config ist fest im Image - fremde Config-Pakete brauchen wir nicht.
DROP_PKG = ("gp4-conf-oscam",)
KEEP_SUFFIX = ("-dbg", "-dev", "-doc", "-src")


# ---------------------------------------------------------------- Netz

def http_get(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=timeout).read()


def hole_index():
    raw = gzip.decompress(http_get(FEED + "Packages.gz"))
    txt = raw.decode("utf-8", "replace")
    return [b for b in txt.split("\n\n") if b.strip()]


def feld(block, name):
    m = re.search(r"^%s: (.*)$" % name, block, re.M)
    return m.group(1).strip() if m else ""


# ---------------------------------------------------------------- Auswahl

def neueste(bloecke):
    """je Paketname die hoechste Version, nur Oscam, keine -dbg/-dev."""
    best = {}
    for b in bloecke:
        pk = feld(b, "Package")
        if not pk or "oscam" not in pk:
            continue
        if pk.endswith(KEEP_SUFFIX) or pk in DROP_PKG:
            continue
        fn = feld(b, "Filename")
        if not fn:
            continue
        vr = feld(b, "Version")
        alt = best.get(pk)
        if alt is None or vergleich(vr, alt[0]) > 0:
            best[pk] = (vr, fn, b)
    return best


def vergleich(a, b):
    """grober dpkg-Vergleich: Ziffernblockweise, dann Text."""
    def teile(v):
        return [int(x) if x.isdigit() else x for x in re.findall(r"\d+|[A-Za-z]+", v)]
    ta, tb = teile(a), teile(b)
    for x, y in zip(ta, tb):
        if x == y:
            continue
        if isinstance(x, int) and isinstance(y, int):
            return 1 if x > y else -1
        return 1 if str(x) > str(y) else -1
    return (len(ta) > len(tb)) - (len(ta) < len(tb))


# ---------------------------------------------------------------- .deb

def ar_teile(daten):
    if daten[:8] != b"!<arch>\n":
        raise ValueError("kein ar-Archiv")
    off, teile = 8, []
    while off + 60 <= len(daten):
        kopf = daten[off:off + 60]
        off += 60
        name = kopf[0:16].decode("ascii", "replace").strip().rstrip("/")
        groesse = int(kopf[48:58].decode("ascii").strip())
        teile.append((name, daten[off:off + groesse]))
        off += groesse + (groesse & 1)
    return teile


def ar_bauen(teile):
    out = [b"!<arch>\n"]
    for name, daten in teile:
        kopf = ("%-16s%-12s%-6s%-6s%-8s%-10s" % (name, "0", "0", "0", "100644", len(daten))).encode("ascii")
        out.append(kopf + b"`\n" + daten)
        if len(daten) & 1:
            out.append(b"\n")
    return b"".join(out)


def tar_lesen(daten, endung):
    if endung == "xz":
        daten = lzma.decompress(daten)
    elif endung == "gz":
        daten = gzip.decompress(daten)
    tf = tarfile.open(fileobj=io.BytesIO(daten))
    return tf, tf.getmembers()


def tar_bauen(eintraege, endung):
    buf = io.BytesIO()
    tf = tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT)
    for m, daten in eintraege:
        if daten is not None:
            m.size = len(daten)
        tf.addfile(m, io.BytesIO(daten) if daten is not None else None)
    tf.close()
    roh = buf.getvalue()
    if endung == "xz":
        return lzma.compress(roh, preset=6)
    if endung == "gz":
        return gzip.compress(roh, mtime=0)
    return roh


def entpacken(daten):
    """liefert (control_teile, data_teile, control_endung, data_endung)."""
    teile = ar_teile(daten)
    ctrl = data = None
    for name, inhalt in teile:
        if name.startswith("control.tar"):
            ctrl = (inhalt, name.rsplit(".", 1)[-1] if "." in name[11:] else "")
        elif name.startswith("data.tar"):
            data = (inhalt, name.rsplit(".", 1)[-1] if "." in name[11:] else "")
    if ctrl is None or data is None:
        raise ValueError("control.tar oder data.tar fehlt")
    return ctrl, data


def eintraege_von(daten, endung):
    tf, members = tar_lesen(daten, endung)
    out = []
    for m in members:
        if m.isdir():
            out.append((m, None))
        elif m.isfile():
            out.append((m, tf.extractfile(m).read()))
        else:
            out.append((m, None))
    return out


def neuer_eintrag(name, daten, mode=0o644):
    m = tarfile.TarInfo(name)
    m.size = len(daten)
    m.mode = mode
    m.mtime = int(time.time())
    m.type = tarfile.REGTYPE
    m.uid = m.gid = 0
    m.uname = m.gname = "root"
    return (m, daten)


# ---------------------------------------------------------------- Umbau

UNIT = """[Unit]
Description=OSCam (%(name)s) fuer DreamMediaCenter
After=network.target

[Service]
Type=forking
ExecStart=%(bin)s -b
Restart=on-failure
RestartSec=5
KillSignal=SIGTERM

[Install]
WantedBy=multi-user.target
"""

POSTINST = """
# --- DreamMediaCenter: Dienst einrichten ---
if command -v systemctl >/dev/null 2>&1; then
    systemctl daemon-reload || true
    systemctl enable %(unit)s >/dev/null 2>&1 || true
    systemctl restart %(unit)s >/dev/null 2>&1 || true
fi
# --- Ende DreamMediaCenter ---
"""

PRERM = """#!/bin/sh
set -e
if command -v systemctl >/dev/null 2>&1; then
    systemctl stop %(unit)s >/dev/null 2>&1 || true
    systemctl disable %(unit)s >/dev/null 2>&1 || true
fi
exit 0
"""


VORLAGE = os.path.join(HERE, "vorlage")


def vorlage(name, werte):
    with io.open(os.path.join(VORLAGE, name), encoding="utf-8") as f:
        return f.read() % werte


def umbauen(paket, version, deb_daten):
    """Nur die Binary aus dem Nobody-Paket nehmen. Alles andere kommt aus
    vorlage/ - fester control, feste Unit, feste JSON, feste Skripte."""
    ctrl, data = entpacken(deb_daten)
    d_teile = eintraege_von(data[0], data[1])

    binary = ""
    bin_daten = None
    bin_mode = 0o755
    for m, daten in d_teile:
        if daten is not None and re.match(r"^\.?/?usr/bin/oscam", m.name):
            binary = "/" + m.name.lstrip("./")
            bin_daten = daten
            bin_mode = m.mode or 0o755
            break
    if not binary or bin_daten is None:
        raise ValueError("kein /usr/bin/oscam* im Paket")

    bin_name = os.path.basename(binary)
    unit = "%s.service" % paket
    kurz = bin_name.replace("oscam_", "").replace("oscam", "2") or "2"
    werte = {"paket": paket, "version": version + SUFFIX, "kurz": kurz,
             "bin": bin_name, "binary": binary, "unit": unit}

    neu_c = [neuer_eintrag("./control", vorlage("control.tpl", werte).encode("utf-8")),
             neuer_eintrag("./postinst", vorlage("postinst.tpl", werte).encode("utf-8"), 0o755),
             neuer_eintrag("./prerm", vorlage("prerm.tpl", werte).encode("utf-8"), 0o755)]

    neu_d = [neuer_eintrag(binary.lstrip("/"), bin_daten, bin_mode),
             neuer_eintrag("./lib/systemd/system/%s" % unit,
                           vorlage("unit.tpl", werte).encode("utf-8")),
             neuer_eintrag("./etc/enigma2/camd_%s.json" % bin_name,
                           vorlage("camd.json.tpl", werte).encode("utf-8"))]

    teile = [("debian-binary", b"2.0\n"),
             ("control.tar.gz", tar_bauen(neu_c, "gz")),
             ("data.tar.gz", tar_bauen(neu_d, "gz"))]
    return ar_bauen(teile), unit, binary


# ---------------------------------------------------------------- Index

def block_schreiben(paket, version, datei, groesse, md5, sha, alt):
    zeilen = []
    for zeile in alt.split("\n"):
        if not zeile.strip():
            continue
        k = zeile.split(":", 1)[0]
        if k in ("Version", "Filename", "Size", "MD5sum", "SHA256", "SHA1"):
            continue
        if k == "Depends":
            # dieselbe Bereinigung wie im control.tar, sonst zieht apt die
            # Gemini-Abhaengigkeit aus dem Index und bricht ab.
            zeile = re.sub(r"\s*%s\s*\([^)]*\)\s*,?" % DROP_DEP, "", zeile)
            zeile = zeile.replace(", ,", ",").rstrip(" ,")
            if zeile.strip() in ("Depends:", "Depends: ,"):
                continue
        zeilen.append(zeile)
    zeilen.append("Version: %s%s" % (version, SUFFIX))
    zeilen.append("Filename: ./%s" % datei)
    zeilen.append("Size: %d" % groesse)
    zeilen.append("MD5sum: %s" % md5)
    zeilen.append("SHA256: %s" % sha)
    return "\n".join(zeilen)


def release_schreiben(pfad, eintraege):
    md5 = hashlib.md5(eintraege).hexdigest()
    sha = hashlib.sha256(eintraege).hexdigest()
    txt = ("Origin: DreamMediaCenter\nLabel: DreamMediaCenter\nSuite: dreamos-oe26\n"
           "Codename: pyro\nVersion: 1.0\nArchitectures: arm64 aarch64 all dreambox\n"
           "Components: main\nDescription: DreamMediaCenter Feed fuer Dreambox One und Two\n"
           "Date: %s\nMD5Sum:\n %s %16d Packages\n %s %16d Packages.gz\n"
           "SHA256:\n %s %16d Packages\n %s %16d Packages.gz\n") % (
        email.utils.formatdate(time.time(), usegmt=True),
        hashlib.md5(eintraege).hexdigest(), len(eintraege),
        hashlib.md5(gzip.compress(eintraege, mtime=0)).hexdigest(), len(gzip.compress(eintraege, mtime=0)),
        sha, len(eintraege),
        hashlib.sha256(gzip.compress(eintraege, mtime=0)).hexdigest(), len(gzip.compress(eintraege, mtime=0)))
    with io.open(pfad, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)


# ---------------------------------------------------------------- R2

def r2_client():
    werte = {}
    for zeile in io.open(SECRET, encoding="utf-8"):
        zeile = zeile.strip()
        if "=" in zeile:
            k, v = zeile.split("=", 1)
            werte[k.strip()] = v.strip()
    import boto3
    from botocore.config import Config
    return boto3.client("s3",
                        endpoint_url="https://%s.r2.cloudflarestorage.com" % werte["R2_ACCOUNT"],
                        aws_access_key_id=werte["R2_KEY"],
                        aws_secret_access_key=werte["R2_SECRET"],
                        config=Config(signature_version="s3v4"), region_name="auto"), werte["R2_BUCKET"]


# ---------------------------------------------------------------- main

def hat_gp4(paket, block):
    """Pakete, die nach dem Entfernen von geminicamswitch noch GP4/Gemini in den
    Abhaengigkeiten haben, bleiben draussen. Der Name allein zaehlt nicht -
    im Nobody-Feed heissen alle gp4-cam-*."""
    for zeile in block.split("\n"):
        if zeile.split(":", 1)[0] in ("Depends", "Pre-Depends", "Recommends"):
            rest = re.sub(r"\s*%s\s*\([^)]*\)\s*,?" % DROP_DEP, "", zeile, flags=re.I)
            rest = re.sub(r"\s*%s\s*,?" % DROP_DEP, "", rest, flags=re.I)
            if re.search(r"gp4|gemini", rest, re.I):
                return True
    return False


def index_von_r2(s3, bucket):
    """Den vorhandenen Index aus dem Bucket holen - er ist der Zustand."""
    try:
        roh = s3.get_object(Bucket=bucket, Key="dmc/nobody/Packages")["Body"].read()
    except Exception:
        return {}
    alt = {}
    for b in roh.decode("utf-8", "replace").split("\n\n"):
        mo = re.search(r"^Package: (.+)$", b, re.M)
        if not mo:
            continue
        mv = re.search(r"^Version: (.+)$", b, re.M)
        alt[mo.group(1).strip()] = (mv.group(1).strip() if mv else "", b.strip("\n"))
    return alt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    if not (a.dry_run or a.run):
        ap.error("--dry-run oder --run angeben")

    bloecke = hole_index()
    best = neueste(bloecke)
    print("Nobody-Index: %d Bloecke, %d Oscam-Namen" % (len(bloecke), len(best)))

    s3, bucket = r2_client()
    alt = index_von_r2(s3, bucket)
    print("Cloudflare-Index: %d Pakete" % len(alt))

    nur = [x.strip() for x in a.only.split(",") if x.strip()]
    arbeit = []
    gleich = 0
    gesperrt = 0
    for pk in sorted(best):
        if nur and pk not in nur:
            continue
        vr, fn, blk = best[pk]
        if hat_gp4(pk, blk):
            print("   gesperrt %-34s GP4/Gemini im Paket" % pk)
            gesperrt += 1
            continue
        # schon im Bucket und dieselbe Upstream-Version -> nicht anfassen
        if pk in alt and alt[pk][0] == vr + SUFFIX:
            gleich += 1
            continue
        arbeit.append((pk, vr, fn, blk))
    print("unveraendert: %d, gesperrt: %d, zu tun: %d von %d" % (gleich, gesperrt, len(arbeit), len(best)))
    for pk, vr, fn, _ in arbeit:
        print("   %-34s %s" % (pk, vr))
    if not arbeit:
        print("nichts zu tun")
        return 0
    if a.dry_run:
        return 0

    os.makedirs(OUTDIR, exist_ok=True)
    neue_bloecke = []
    for pk, vr, fn, blk in arbeit:
        url = FEED + fn.lstrip("./")
        print("hole %s" % url)
        roh = http_get(url, 300)
        try:
            deb, unit, binary = umbauen(pk, vr, roh)
        except ValueError as ex:
            # z.B. reine Config-Pakete ohne Binary - ueberspringen, nicht abbrechen
            print("   uebersprungen %s: %s" % (pk, ex))
            continue
        name = "%s_%s%s_arm64.deb" % (pk, vr, SUFFIX)
        ziel = os.path.join(OUTDIR, name)
        with open(ziel, "wb") as f:
            f.write(deb)
        md5 = hashlib.md5(deb).hexdigest()
        sha = hashlib.sha256(deb).hexdigest()
        print("   gebaut %s  %d B  md5 %s  (%s)" % (name, len(deb), md5, unit))
        neue_bloecke.append(block_schreiben(pk, vr, name, len(deb), md5, sha, blk))

    # Vorhandene Bloecke aus dem Bucket behalten, nur die neu gebauten ersetzen.
    for b in neue_bloecke:
        mo = re.search(r"^Package: (.+)$", b, re.M)
        mv = re.search(r"^Version: (.+)$", b, re.M)
        alt[mo.group(1).strip()] = (mv.group(1).strip() if mv else "", b.strip("\n"))
    txt = ("\n\n".join(alt[k][1] for k in sorted(alt)) + "\n\n").encode("utf-8")
    with open(os.path.join(OUTDIR, "Packages"), "wb") as f:
        f.write(txt)
    with open(os.path.join(OUTDIR, "Packages.gz"), "wb") as f:
        f.write(gzip.compress(txt, mtime=0))
    release_schreiben(os.path.join(OUTDIR, "Release"), txt)

    for f in sorted(os.listdir(OUTDIR)):
        p = os.path.join(OUTDIR, f)
        if not os.path.isfile(p):
            continue
        s3.upload_file(p, bucket, "dmc/nobody/" + f)
        print("R2: dmc/nobody/%s  %d B" % (f, os.path.getsize(p)))

    print("fertig: %d Pakete" % len(neue_bloecke))
    return 0


if __name__ == "__main__":
    sys.exit(main())
