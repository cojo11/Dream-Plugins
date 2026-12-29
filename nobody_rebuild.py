#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Baut reines OSCam 2 (oscam-2) aus der neuesten Upstream-Binary (apt.fury.io/nobody/)
inkl. sauberer systemd-Unit (oscam_2.service), CamManager-JSON (camd_oscam_2.json)
und Maintainer-Skripten (preinst, postinst, prerm, postrm, md5sums) und
veroeffentlicht es auf Cloudflare R2 unter oscam/ (0 dmc-cam-oscam-Pakete!).

Aufruf:
  python nobody_rebuild.py --dry-run
  python nobody_rebuild.py --run
  python nobody_rebuild.py --run --force
"""

import argparse
import email.utils
import gzip
import hashlib
import io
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
ZIEL = "oscam"                 # Index-Dateien: oscam/Packages, .gz, Release
ZIEL_CAMS = ZIEL + "/cams"     # Pakete: oscam/cams/*.deb
OUTDIR = os.path.join(HERE, "oscam")
SUFFIX = "-r5"
SECRET = os.path.join(HERE, "r2_secret.txt")
VORLAGE = os.path.join(HERE, "vorlage")
FIXED_MTIME = 1766400000

# Ausschliesslich reines oscam-2 (KEIN dmc-cam-oscam* mehr!)
UMBENENNEN = ("gp4-cam-oscam-", "oscam-")
QUELL_PAKETE = ("gp4-cam-oscam-2",)
ERLAUBTE_ZIEL_PAKETE = ("oscam-2",)

ALT_KONFLIKTE = (
    "dmc-cam-oscam-2",
    "dmc-cam-oscam-2-emu",
    "dmc-cam-oscam-2-ipv6",
    "dmc-cam-oscam-2-ipv6-emu",
    "dmc-cam-oscam-1.20",
    "dmc-cam-oscam-1.20-ipv6",
    "dmc-cam-oscam-cycecplus",
    "dmc-cam-oscam-modern",
    "dmc-cam-oscam-smod",
    "dmc-cam-oscam-smod-ipv6",
    "gp4-cam-oscam-2",
)


def neuer_name(pk):
    if pk.startswith(UMBENENNEN[0]):
        return UMBENENNEN[1] + pk[len(UMBENENNEN[0]):]
    return pk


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


def versions_vergleich(a, b):
    """dpkg-Reihenfolge: Ziffernbloecke numerisch, Rest alphabetisch."""
    def teile(v):
        out = []
        for st in re.findall(r"\d+|[A-Za-z]+", v):
            out.append((1, int(st), "") if st.isdigit() else (0, 0, st))
        return out
    ta, tb = teile(a), teile(b)
    for x, y in zip(ta, tb):
        if x != y:
            return 1 if x > y else -1
    if len(ta) != len(tb):
        return 1 if len(ta) > len(tb) else -1
    return 0


def neueste(bloecke):
    """Je erlaubtem Quell-Paket (gp4-cam-oscam-2 -> oscam-2) die hoechste Version."""
    best = {}
    for b in bloecke:
        pk = feld(b, "Package")
        if pk not in QUELL_PAKETE:
            continue
        fn = feld(b, "Filename")
        vr = feld(b, "Version")
        if not fn or not vr:
            continue
        ziel = neuer_name(pk)
        alt = best.get(ziel)
        if alt is None or versions_vergleich(vr, alt[0]) > 0:
            best[ziel] = (vr, fn, b)
    return best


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
        kopf = ("%-16s%-12s%-6s%-6s%-8s%-10s" % (name, str(FIXED_MTIME), "0", "0", "100644", len(daten))).encode("ascii")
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


def neuer_ordner(name, mode=0o755):
    m = tarfile.TarInfo(name)
    m.size = 0
    m.mode = mode
    m.mtime = FIXED_MTIME
    m.type = tarfile.DIRTYPE
    m.uid = m.gid = 0
    m.uname = m.gname = "root"
    return (m, None)


def neuer_eintrag(name, daten, mode=0o644):
    m = tarfile.TarInfo(name)
    m.size = len(daten)
    m.mode = mode
    m.mtime = FIXED_MTIME
    m.type = tarfile.REGTYPE
    m.uid = m.gid = 0
    m.uname = m.gname = "root"
    return (m, daten)


# ---------------------------------------------------------------- Umbau

def vorlage(name, werte):
    pfad = os.path.join(VORLAGE, name)
    with io.open(pfad, encoding="utf-8") as f:
        tpl = f.read().replace("\r\n", "\n").replace("\r", "\n")
    return tpl % werte


def installed_size_kib(teile):
    """Installed-Size in KiB wie dpkg-deb: jede reguläre Datei auf 1 KiB aufgerundet."""
    gesamt = 0
    for _m, daten in teile:
        if daten is None:
            continue
        gesamt += (len(daten) + 1023) // 1024
    return gesamt


def umbauen(paket, version, deb_daten):
    """Extrahiert /usr/bin/oscam_2 und baut ein sauberes oscam-2 .deb mit
    oscam_2.service, camd_oscam_2.json, preinst, postinst, prerm, postrm und md5sums."""
    _ctrl, data = entpacken(deb_daten)
    d_teile = eintraege_von(data[0], data[1])

    bin_daten = None
    for m, daten in d_teile:
        if daten is not None and re.match(r"^\.?/?usr/bin/oscam", m.name):
            bin_daten = daten
            break
    if bin_daten is None:
        raise ValueError("kein /usr/bin/oscam* im Quell-Paket")

    # Einheitlicher Binary- & Unit-Name fuer reines OSCam 2:
    # Binary: /usr/bin/oscam_2 | Unit: oscam_2.service | Camd: /etc/enigma2/camd_oscam_2.json
    bin_name = "oscam_2"
    binary = "/usr/bin/oscam_2"
    unit = "oscam_2.service"
    kurz = "2"
    konflikte = [x for x in ALT_KONFLIKTE if x != paket]

    werte = {
        "paket": paket,
        "version": version + SUFFIX,
        "kurz": kurz,
        "bin": bin_name,
        "binary": binary,
        "unit": unit,
        "konflikte": ", ".join(konflikte),
    }

    unit_bytes = vorlage("unit.tpl", werte).encode("utf-8")
    camd_bytes = vorlage("camd.json.tpl", werte).encode("utf-8")

    neu_d = [
        neuer_ordner(".", 0o755),
        neuer_ordner("./usr", 0o755),
        neuer_ordner("./usr/bin", 0o755),
        neuer_eintrag("./usr/bin/%s" % bin_name, bin_daten, 0o755),
        neuer_ordner("./lib", 0o755),
        neuer_ordner("./lib/systemd", 0o755),
        neuer_ordner("./lib/systemd/system", 0o755),
        neuer_eintrag("./lib/systemd/system/%s" % unit, unit_bytes, 0o644),
        neuer_ordner("./etc", 0o755),
        neuer_ordner("./etc/enigma2", 0o755),
        neuer_eintrag("./etc/enigma2/camd_%s.json" % bin_name, camd_bytes, 0o644),
    ]

    installed_size = installed_size_kib(neu_d)
    werte["installed_size"] = installed_size

    control_text = vorlage("control.tpl", werte)
    if not control_text.endswith("\n"):
        control_text += "\n"

    md5_zeilen = []
    for m, daten in neu_d:
        if daten is not None:
            md5_zeilen.append("%s  %s" % (hashlib.md5(daten).hexdigest(), m.name.lstrip("./")))
    md5sums_bytes = ("\n".join(md5_zeilen) + "\n").encode("utf-8")

    neu_c = [
        neuer_ordner(".", 0o755),
        neuer_eintrag("./control", control_text.encode("utf-8"), 0o644),
        neuer_eintrag("./md5sums", md5sums_bytes, 0o644),
    ]
    for skript in ("preinst", "postinst", "prerm", "postrm"):
        tpl_p = os.path.join(VORLAGE, skript + ".tpl")
        if os.path.isfile(tpl_p):
            neu_c.append(neuer_eintrag("./" + skript, vorlage(skript + ".tpl", werte).encode("utf-8"), 0o755))

    teile = [
        ("debian-binary", b"2.0\n"),
        ("control.tar.gz", tar_bauen(neu_c, "gz")),
        ("data.tar.xz", tar_bauen(neu_d, "xz")),
    ]
    return ar_bauen(teile), control_text, unit, binary, installed_size


# ---------------------------------------------------------------- Index

def block_aus_control(control_text, datei, deb_bytes):
    """Erzeugt den Packages-Block 1:1 aus dem gerenderten control-Text (0 Schein-Updates)."""
    md5 = hashlib.md5(deb_bytes).hexdigest()
    sha1 = hashlib.sha1(deb_bytes).hexdigest()
    sha256 = hashlib.sha256(deb_bytes).hexdigest()
    groesse = len(deb_bytes)
    zeilen = []
    eingefuegt = False
    for z in control_text.rstrip("\n").split("\n"):
        if z.startswith("Description:") and not eingefuegt:
            zeilen.append("Filename: ./cams/%s" % datei)
            zeilen.append("Size: %d" % groesse)
            zeilen.append("MD5sum: %s" % md5)
            zeilen.append("SHA1: %s" % sha1)
            zeilen.append("SHA256: %s" % sha256)
            eingefuegt = True
        zeilen.append(z)
    if not eingefuegt:
        zeilen.append("Filename: ./cams/%s" % datei)
        zeilen.append("Size: %d" % groesse)
        zeilen.append("MD5sum: %s" % md5)
        zeilen.append("SHA1: %s" % sha1)
        zeilen.append("SHA256: %s" % sha256)
    return "\n".join(zeilen)


def release_bytes(eintraege):
    gz = gzip.compress(eintraege, mtime=0)
    txt = ("Origin: DreamMediaCenter\nLabel: DreamMediaCenter\nSuite: dreamos-oe26\n"
           "Codename: pyro\nVersion: 1.0\nArchitectures: arm64 aarch64 all dreambox\n"
           "Components: main\nDescription: DreamMediaCenter OSCam 2 Feed fuer Dreambox One und Two\n"
           "Date: %s\nMD5Sum:\n %s %16d Packages\n %s %16d Packages.gz\n"
           "SHA256:\n %s %16d Packages\n %s %16d Packages.gz\n") % (
        email.utils.formatdate(time.time(), usegmt=True),
        hashlib.md5(eintraege).hexdigest(), len(eintraege),
        hashlib.md5(gz).hexdigest(), len(gz),
        hashlib.sha256(eintraege).hexdigest(), len(eintraege),
        hashlib.sha256(gz).hexdigest(), len(gz))
    return txt.encode("utf-8"), gz


# ---------------------------------------------------------------- R2

def r2_client():
    werte = {}
    if os.path.isfile(SECRET):
        for zeile in io.open(SECRET, encoding="utf-8"):
            zeile = zeile.strip()
            if "=" in zeile:
                k, v = zeile.split("=", 1)
                werte[k.strip()] = v.strip()
    for k in ("R2_ACCOUNT", "R2_BUCKET", "R2_KEY", "R2_SECRET"):
        if not werte.get(k) and os.environ.get(k):
            werte[k] = os.environ[k].strip()
    import boto3
    from botocore.config import Config
    return boto3.client("s3",
                        endpoint_url="https://%s.r2.cloudflarestorage.com" % werte["R2_ACCOUNT"],
                        aws_access_key_id=werte["R2_KEY"],
                        aws_secret_access_key=werte["R2_SECRET"],
                        config=Config(signature_version="s3v4"), region_name="auto"), werte["R2_BUCKET"]


def index_von_r2(s3, bucket):
    try:
        roh = s3.get_object(Bucket=bucket, Key=ZIEL + "/Packages")["Body"].read()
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


def bereinige_r2_altlasten(s3, bucket, dry_run=False):
    """Entfernt jegliche dmc-cam-oscam* / gp4-cam-oscam* / dmc/nobody* Objekte aus R2."""
    zu_loeschen = []
    for prefix in ("oscam/cams/", "oscam/pool/", "dmc/nobody/", "dmc/cams/"):
        token = None
        while True:
            kw = {"Bucket": bucket, "Prefix": prefix}
            if token:
                kw["ContinuationToken"] = token
            resp = s3.list_objects_v2(**kw)
            for obj in resp.get("Contents", []):
                key = obj["Key"]
                bn = os.path.basename(key)
                if (prefix == "dmc/nobody/"
                        or prefix == "oscam/pool/"
                        or bn.startswith(("dmc-cam-oscam", "gp4-cam-oscam", "dmc-conf-oscam_"))):
                    zu_loeschen.append(key)
            if not resp.get("IsTruncated"):
                break
            token = resp.get("NextContinuationToken")

    for key in sorted(set(zu_loeschen)):
        if dry_run:
            print("   [dry-run] wuerde aus R2 loeschen: %s" % key)
        else:
            s3.delete_object(Bucket=bucket, Key=key)
            print("   R2 geloescht: %s" % key)
    return len(set(zu_loeschen))


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    if not (a.dry_run or a.run):
        ap.error("--dry-run oder --run angeben")

    bloecke = hole_index()
    best = neueste(bloecke)
    print("Upstream-Index: %d Bloecke, Ziel-Pakete: %s" % (len(bloecke), ", ".join(sorted(best))))

    s3, bucket = r2_client()
    alt = index_von_r2(s3, bucket)
    fremde_im_index = [k for k in alt if k not in ERLAUBTE_ZIEL_PAKETE]
    print("Cloudflare-Index (%s/Packages): %d Pakete (%d veraltete Eintraege)" % (ZIEL, len(alt), len(fremde_im_index)))

    nur = [neuer_name(x.strip()) for x in a.only.split(",") if x.strip()]
    arbeit = []
    for pk in sorted(best):
        if nur and pk not in nur:
            continue
        vr, fn, blk = best[pk]
        ziel_ver = vr + SUFFIX
        if not a.force and pk in alt:
            if alt[pk][0] == ziel_ver and "Installed-Size:" in alt[pk][1]:
                print("   aktuell: %-16s %s" % (pk, ziel_ver))
                continue
            if versions_vergleich(alt[pk][0], ziel_ver) > 0:
                print("   behalten: %-15s %s (Upstream: %s)" % (pk, alt[pk][0], ziel_ver))
                continue
        arbeit.append((pk, vr, fn, blk))

    if a.dry_run:
        bereinige_r2_altlasten(s3, bucket, dry_run=True)
        for pk, vr, _fn, _ in arbeit:
            print("   zu bauen: %-15s -> %s%s" % (pk, vr, SUFFIX))
        if fremde_im_index:
            print("   aus Index entfernen: %s" % ", ".join(sorted(fremde_im_index)))
        return 0

    bereinige_r2_altlasten(s3, bucket, dry_run=False)

    # Nur erlaubte Ziel-Pakete im Index behalten (kein dmc-cam-oscam*!)
    sauber_alt = {k: v for k, v in alt.items() if k in ERLAUBTE_ZIEL_PAKETE}

    if not arbeit and not fremde_im_index:
        print("Alles aktuell und sauber, nichts zu tun.")
        return 0

    os.makedirs(os.path.join(OUTDIR, "cams"), exist_ok=True)
    # Lokale Altdateien in OUTDIR bereinigen
    for sub in ("", "cams", "pool"):
        d = os.path.join(OUTDIR, sub) if sub else OUTDIR
        if os.path.isdir(d):
            for fn in os.listdir(d):
                fp = os.path.join(d, fn)
                if os.path.isfile(fp) and (fn.startswith(("dmc-cam-oscam", "gp4-cam-oscam")) or sub == "pool"):
                    os.remove(fp)

    hochzuladen_debs = []
    for pk, vr, fn, _blk in arbeit:
        url = FEED + fn.lstrip("./")
        print("Lade %s ..." % url)
        roh = http_get(url, 300)
        deb, ctrl_txt, unit, binary, isize = umbauen(pk, vr, roh)
        deb_name = "%s_%s%s_arm64.deb" % (pk, vr, SUFFIX)
        lokal_deb = os.path.join(OUTDIR, "cams", deb_name)
        with open(lokal_deb, "wb") as f:
            f.write(deb)
        print("   gebaut: %s (%d B, Installed-Size=%d KiB, Binary=%s, Unit=%s)"
              % (deb_name, len(deb), isize, binary, unit))
        sauber_alt[pk] = (vr + SUFFIX, block_aus_control(ctrl_txt, deb_name, deb))
        hochzuladen_debs.append((lokal_deb, deb_name))

    txt = ("\n\n".join(sauber_alt[k][1] for k in sorted(sauber_alt)) + "\n\n").encode("utf-8")
    rel_raw, gz_raw = release_bytes(txt)

    p_pkg = os.path.join(OUTDIR, "Packages")
    p_gz = os.path.join(OUTDIR, "Packages.gz")
    p_rel = os.path.join(OUTDIR, "Release")
    with open(p_pkg, "wb") as f:
        f.write(txt)
    with open(p_gz, "wb") as f:
        f.write(gz_raw)
    with open(p_rel, "wb") as f:
        f.write(rel_raw)

    for lokal_deb, deb_name in hochzuladen_debs:
        ziel_key = ZIEL_CAMS + "/" + deb_name
        s3.upload_file(lokal_deb, bucket, ziel_key, ExtraArgs={"ContentType": "application/vnd.debian.binary-package"})
        print("R2: %s (%d B)" % (ziel_key, os.path.getsize(lokal_deb)))

    for p, key, ct in (
        (p_pkg, ZIEL + "/Packages", "text/plain"),
        (p_gz, ZIEL + "/Packages.gz", "application/gzip"),
        (p_rel, ZIEL + "/Release", "text/plain"),
    ):
        s3.upload_file(p, bucket, key, ExtraArgs={"ContentType": ct})
        print("R2: %s (%d B)" % (key, os.path.getsize(p)))

    print("Fertig: %d Paket(e) im sauberen oscam-Feed (%s)." % (len(sauber_alt), ", ".join(sorted(sauber_alt))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
