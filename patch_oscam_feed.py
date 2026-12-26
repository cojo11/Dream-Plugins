# -*- coding: utf-8 -*-
"""Gleicht im oscam/-Feed control und Index an, damit keine Schein-Updates bleiben.

Befund 26.12.2026 auf der Box (192.168.0.142):
  apt list --upgradable  ->  dmc-cam-oscam-2 2.26.12-12091-r4 [upgradable from: 2.26.12-12091-r4]
  dpkg -s dmc-cam-oscam-2  ->  Depends: ... libpcsclite1     (kein Installed-Size)
  Index                    ->  Installed-Size: 1300

Die Box liest nur /etc/apt/sources.list.d/dmc-oscam-feed.list, also
r2.dev/oscam. Der Pfad dmc/nobody/ kommt dort nicht vor.

Zwei Richtungen der Abweichung, beide werden hier geradegezogen:
  - Index hat Installed-Size, das .deb nicht   (dmc-cam-oscam-2)
  - .deb hat Installed-Size, der Index nicht   (die uebrigen sieben)

Ausserdem: der Indexwert 1300 stammt aus `du -sk` und zaehlt DEBIAN mit.
Hier wird nach dpkg-Art gerechnet: jede Datei aus data.tar auf 1 KiB
aufgerundet, Verzeichnisse und Symlinks 0.

Aufruf
  python patch_oscam_feed.py --dry-run
  python patch_oscam_feed.py --run
"""

import argparse
import gzip
import hashlib
import io
import os
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nobody_rebuild as nr  # noqa: E402  (r2_client, ar-Bau)

PRAEFIX = "oscam/"
INDEX = PRAEFIX + "Packages"


# ---------------------------------------------------------------- ar

def ar_teile(daten):
    out = []
    pos = 8
    while pos + 60 <= len(daten):
        kopf = daten[pos:pos + 60]
        name = kopf[:16].decode("ascii", "replace").strip().rstrip("/")
        groesse = int(kopf[48:58].decode("ascii", "replace").strip() or "0")
        out.append((name, daten[pos + 60:pos + 60 + groesse]))
        pos += 60 + groesse + (groesse % 2)
    return out


def ar_bauen(teile):
    buf = io.BytesIO()
    buf.write(b"!<arch>\n")
    for name, inhalt in teile:
        kopf = ("%-16s%-12s%-6s%-6s%-8s%-10s`\n" % (
            name, "0", "0", "0", "100644", str(len(inhalt)))).encode("ascii")
        buf.write(kopf)
        buf.write(inhalt)
        if len(inhalt) % 2:
            buf.write(b"\n")
    return buf.getvalue()


# ---------------------------------------------------------------- control

def tar_oeffnen(inhalt, endung):
    """tar öffnen, auch wenn die Endung nicht zur Kompression passt.
    Am 26.12.2026 stand ein control.tar.xz in R2, das unkomprimiert war."""
    modus = {"gz": "r:gz", "xz": "r:xz", "bz2": "r:bz2"}.get(endung, "r:")
    versuche = [modus] + [m for m in ("r:xz", "r:gz", "r:bz2", "r:") if m != modus]
    letzter = None
    for m in versuche:
        try:
            return tarfile.open(fileobj=io.BytesIO(inhalt), mode=m), m
        except Exception as ex:
            letzter = ex
    raise SystemExit("control.tar nicht lesbar (%s): %s" % (endung, letzter))


def control_lesen(deb):
    for name, inhalt in ar_teile(deb):
        if not name.startswith("control.tar"):
            continue
        endung = name.rsplit(".", 1)[-1]
        tf, _m = tar_oeffnen(inhalt, endung)
        with tf:
            for m in tf.getmembers():
                if m.name.lstrip("./") == "control" and m.isfile():
                    return tf.extractfile(m).read().decode("utf-8", "replace"), name, endung
    raise SystemExit("kein control im Paket")


def control_schreiben(deb, neuer_text):
    """control.tar neu packen, data.tar und debian-binary byte-gleich lassen."""
    teile = ar_teile(deb)
    neu = []
    for name, inhalt in teile:
        if not name.startswith("control.tar"):
            neu.append((name, inhalt))
            continue
        endung = name.rsplit(".", 1)[-1]
        eintraege = []
        tf, _m = tar_oeffnen(inhalt, endung)
        with tf:
            for m in tf.getmembers():
                daten = tf.extractfile(m).read() if m.isfile() else None
                if m.name.lstrip("./") == "control":
                    daten = neuer_text.encode("utf-8")
                eintraege.append((m, daten))
        roh = io.BytesIO()
        with tarfile.open(fileobj=roh, mode="w", format=tarfile.GNU_FORMAT) as tf:
            for m, daten in eintraege:
                m2 = tarfile.TarInfo(m.name)
                m2.mode = m.mode
                m2.uid, m2.gid = m.uid, m.gid
                m2.uname, m2.gname = m.uname, m.gname
                m2.mtime = m.mtime
                m2.type = m.type
                if daten is None:
                    tf.addfile(m2)
                else:
                    m2.size = len(daten)
                    tf.addfile(m2, io.BytesIO(daten))
        gepackt = roh.getvalue()
        if endung == "gz":
            gepackt = gzip.compress(roh.getvalue(), mtime=0)
        elif endung == "xz":
            import lzma
            gepackt = lzma.compress(roh.getvalue(), preset=6)
        elif endung == "bz2":
            import bz2
            gepackt = bz2.compress(roh.getvalue(), 9)
        neu.append((name, gepackt))
    return ar_bauen(neu)


def feld_setzen(text, feld, wert):
    """Feld ersetzen oder direkt hinter Architecture einsetzen."""
    zeilen = text.split("\n")
    raus = []
    treffer = False
    for z in zeilen:
        if z.split(":", 1)[0] == feld:
            raus.append("%s: %s" % (feld, wert))
            treffer = True
            continue
        raus.append(z)
    if treffer:
        return "\n".join(raus)
    neu = []
    for z in raus:
        neu.append(z)
        if z.split(":", 1)[0] == "Architecture":
            neu.append("%s: %s" % (feld, wert))
    return "\n".join(neu)


def felder(text):
    out = {}
    letztes = None
    for z in text.split("\n"):
        if z[:1] in (" ", "\t") and letztes:
            out[letztes] += "\n" + z.strip()
            continue
        if ":" not in z:
            continue
        k, v = z.split(":", 1)
        letztes = k.strip()
        out[letztes] = v.strip()
    return out


def installed_size_dpkg(deb):
    """Wie dpkg-deb: jede Datei aus data.tar auf 1 KiB aufgerundet."""
    for name, inhalt in ar_teile(deb):
        if not name.startswith("data.tar"):
            continue
        endung = name.rsplit(".", 1)[-1]
        tf, _m = tar_oeffnen(inhalt, endung)
        with tf:
            gesamt = 0
            for m in tf.getmembers():
                if m.isfile():
                    gesamt += (m.size + 1023) // 1024
            return gesamt
    return 0


# ---------------------------------------------------------------- Index

def bloecke_lesen(text):
    out = []
    for b in text.split("\n\n"):
        if not b.strip():
            continue
        f = felder(b)
        if "Package" in f:
            out.append((f["Package"], b.strip("\n")))
    return out


def block_neu(block, isize, depends):
    zeilen = []
    for z in block.split("\n"):
        k = z.split(":", 1)[0]
        if k in ("Installed-Size", "Depends"):
            continue
        zeilen.append(z)
    ziel = None
    for i, z in enumerate(zeilen):
        if z.split(":", 1)[0] == "Version":
            ziel = i + 1
            break
    if ziel is None:
        ziel = len(zeilen)
    neu = []
    if isize:
        neu.append("Installed-Size: %d" % isize)
    if depends:
        neu.append("Depends: %s" % depends)
    return "\n".join(zeilen[:ziel] + neu + zeilen[ziel:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    if not (a.dry_run or a.run):
        ap.error("--dry-run oder --run angeben")

    s3, bucket = nr.r2_client()
    roh = s3.get_object(Bucket=bucket, Key=INDEX)["Body"].read()
    bloecke = bloecke_lesen(roh.decode("utf-8", "replace"))
    print("Index %s: %d Bloecke, %d B" % (INDEX, len(bloecke), len(roh)))

    neu_blocks = []
    geaendert = 0
    for name, block in bloecke:
        f = felder(block)
        key = PRAEFIX + f.get("Filename", "").lstrip("./")
        try:
            deb = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        except Exception:
            print("  %-30s PAKET FEHLT: %s" % (name, key))
            neu_blocks.append((name, block))
            continue

        ctrl, _cname, _cend = control_lesen(deb)
        cf = felder(ctrl)
        is_deb = cf.get("Installed-Size")
        is_idx = f.get("Installed-Size")
        soll = installed_size_dpkg(deb)

        neu_deb = deb
        if not is_deb:
            ctrl2 = feld_setzen(ctrl, "Installed-Size", str(soll))
            neu_deb = control_schreiben(deb, ctrl2)
            is_deb = str(soll)

        dep_ctrl = cf.get("Depends", "")
        dep_idx = f.get("Depends", "")
        block2 = block_neu(block, int(is_deb), dep_ctrl)

        # Size, MD5 und SHA256 muessen zum Paket passen, das wirklich in R2 liegt.
        md5_ist = hashlib.md5(neu_deb).hexdigest()
        sha_ist = hashlib.sha256(neu_deb).hexdigest()
        kopf_ok = (f.get("Size") == str(len(neu_deb))
                   and f.get("MD5sum") == md5_ist
                   and f.get("SHA256") == sha_ist)
        if not kopf_ok:
            block2 = block2.replace("Size: %s" % f.get("Size", ""),
                                    "Size: %d" % len(neu_deb))
            block2 = block2.replace("MD5sum: %s" % f.get("MD5sum", ""),
                                    "MD5sum: %s" % md5_ist)
            block2 = block2.replace("SHA256: %s" % f.get("SHA256", ""),
                                    "SHA256: %s" % sha_ist)

        gleich = (is_idx == is_deb and dep_idx == dep_ctrl
                  and neu_deb == deb and kopf_ok)
        print("  %-30s IS Index=%-6s deb=%-6s soll=%-6s Depends %s%s" % (
            name, is_idx or "-", is_deb or "-", soll,
            "gleich" if dep_idx == dep_ctrl else "ANDERS",
            "" if gleich else "   -> wird angepasst"))
        if not gleich:
            geaendert += 1
            if a.run:
                if neu_deb != deb:
                    s3.put_object(Bucket=bucket, Key=key, Body=neu_deb)
                    print("     R2: %s  %d -> %d B" % (key, len(deb), len(neu_deb)))
        neu_blocks.append((name, block2))

    print("zu aendern: %d von %d" % (geaendert, len(bloecke)))
    if a.dry_run or not geaendert:
        return 0

    txt = ("\n\n".join(b for _n, b in neu_blocks) + "\n\n").encode("utf-8")
    s3.put_object(Bucket=bucket, Key=INDEX, Body=txt)
    s3.put_object(Bucket=bucket, Key=INDEX + ".gz", Body=gzip.compress(txt, mtime=0))
    print("R2: %s  %d B" % (INDEX, len(txt)))
    print("R2: %s.gz  %d B" % (INDEX, len(gzip.compress(txt, mtime=0))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
