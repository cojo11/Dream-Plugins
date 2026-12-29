# -*- coding: utf-8 -*-
"""Gleicht im oscam/-Feed control und Index fuer oscam-2 an (0 Schein-Updates)
und entfernt etwaige veraltete dmc-cam-oscam*-Eintraege.

Aufruf:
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
import nobody_rebuild as nr  # noqa: E402

PRAEFIX = "oscam/"
INDEX = PRAEFIX + "Packages"


def tar_oeffnen(inhalt, endung):
    modus = {"gz": "r:gz", "xz": "r:xz", "bz2": "r:bz2"}.get(endung, "r:")
    versuche = [modus] + [m for m in ("r:xz", "r:gz", "r:bz2", "r:") if m != modus]
    letzter = None
    for m in versuche:
        try:
            return tarfile.open(fileobj=io.BytesIO(inhalt), mode=m), m
        except Exception as ex:
            letzter = ex
    raise SystemExit("tar nicht lesbar (%s): %s" % (endung, letzter))


def control_lesen(deb):
    for name, inhalt in nr.ar_teile(deb):
        if not name.startswith("control.tar"):
            continue
        endung = name.rsplit(".", 1)[-1]
        tf, _m = tar_oeffnen(inhalt, endung)
        with tf:
            for m in tf.getmembers():
                if m.name.lstrip("./") == "control" and m.isfile():
                    return tf.extractfile(m).read().decode("utf-8", "replace"), name, endung
    raise SystemExit("kein control im Paket")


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
    for name, inhalt in nr.ar_teile(deb):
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


def bloecke_lesen(text):
    out = []
    for b in text.split("\n\n"):
        if not b.strip():
            continue
        f = felder(b)
        if "Package" in f:
            out.append((f["Package"], b.strip("\n")))
    return out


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
        if name.startswith(("dmc-cam-oscam", "gp4-cam-oscam")):
            print("  %-30s VERALTET -> wird aus Index entfernt" % name)
            geaendert += 1
            continue
        f = felder(block)
        key = PRAEFIX + f.get("Filename", "").lstrip("./")
        deb = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        ctrl, _cname, _cend = control_lesen(deb)
        cf = felder(ctrl)
        soll = installed_size_dpkg(deb)
        block2 = nr.block_aus_control(ctrl, os.path.basename(key), deb)
        gleich = (f.get("Installed-Size") == cf.get("Installed-Size") == str(soll)
                  and f.get("Depends") == cf.get("Depends")
                  and f.get("SHA256") == hashlib.sha256(deb).hexdigest())
        print("  %-30s IS=%s (soll=%d) %s" % (name, cf.get("Installed-Size"), soll, "OK" if gleich else "-> angepasst"))
        if not gleich:
            geaendert += 1
        neu_blocks.append((name, block if gleich else block2))

    if a.dry_run or not geaendert:
        return 0

    txt = ("\n\n".join(b for _n, b in neu_blocks) + "\n\n").encode("utf-8")
    rel_raw, gz_raw = nr.release_bytes(txt)
    s3.put_object(Bucket=bucket, Key=INDEX, Body=txt, ContentType="text/plain")
    s3.put_object(Bucket=bucket, Key=INDEX + ".gz", Body=gz_raw, ContentType="application/gzip")
    s3.put_object(Bucket=bucket, Key=PRAEFIX + "Release", Body=rel_raw, ContentType="text/plain")
    print("R2 aktualisiert: %s (%d B)" % (INDEX, len(txt)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
