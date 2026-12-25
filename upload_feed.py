# -*- coding: utf-8 -*-
"""upload_feed.py - laedt den lokalen Feed-Stand zu Cloudflare R2.

Zugang kommt aus der Umgebung, nie aus der Datei:
    R2_ACCOUNT   Account-ID
    R2_BUCKET    Bucket, z.B. dreambox
    R2_KEY       Access Key
    R2_SECRET    Secret

Aufrufe:
    python upload_feed.py --dry-run
    python upload_feed.py --upload
    python upload_feed.py --upload --only mediaportal
"""

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
SECRET_FILE = os.path.join(ROOT, "r2_secret.txt")


def load_secret():
    """Liest R2_* aus der Umgebung oder aus r2_secret.txt."""
    werte = {"R2_ACCOUNT": "", "R2_BUCKET": "", "R2_KEY": "", "R2_SECRET": ""}
    for k in werte:
        werte[k] = os.environ.get(k, "")
    if not all(werte.values()) and os.path.isfile(SECRET_FILE):
        for ln in open(SECRET_FILE, encoding="utf-8", errors="replace"):
            ln = ln.strip()
            if not ln or ln.startswith("#") or "=" not in ln:
                continue
            k, v = ln.split("=", 1)
            k = k.strip().upper()
            v = v.strip()
            if k in werte and not werte[k]:
                werte[k] = v
    return werte


def client(werte):
    import boto3
    from botocore.config import Config
    return boto3.client("s3",
                        endpoint_url="https://%s.r2.cloudflarestorage.com" % werte["R2_ACCOUNT"],
                        aws_access_key_id=werte["R2_KEY"],
                        aws_secret_access_key=werte["R2_SECRET"],
                        config=Config(signature_version="s3v4"), region_name="auto")

# lokaler Unterordner -> Zielordner im Bucket
MAP = [
    ("mediaportal", "mediaportal"),
    ("GP4/aarch64", "GP4/aarch64"),
    ("GP4/aio", "GP4/aio"),
    ("GP4/one", "GP4/one"),
    ("GP4/two", "GP4/two"),
    ("GP4/all", "GP4/all"),
    ("GP4/allcodes", "GP4/allcodes"),
    ("GP4/extraPluginsAarch64", "GP4/extraPluginsAarch64"),
    ("GP4/comm-aarch64-aio", "GP4/comm-aarch64-aio"),
    ("Nobody", "Nobody"),
    ("BluePanel/opendreambox_2.6_aio_aarch64", "BluePanel/opendreambox_2.6_aio_aarch64"),
    ("BluePanel/opendreambox_2.6_aio_all", "BluePanel/opendreambox_2.6_aio_all"),
    ("BluePanel/opendreambox_2.6_dreamone", "BluePanel/opendreambox_2.6_dreamone"),
    ("BluePanel/opendreambox_2.6_dreamtwo", "BluePanel/opendreambox_2.6_dreamtwo"),
]

INDEX_FILES = ("Packages", "Packages.gz", "Release")


def collect(only):
    jobs = []
    for local, remote in MAP:
        if only and remote not in only and local not in only:
            continue
        d = os.path.join(ROOT, *local.split("/"))
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            p = os.path.join(d, f)
            if os.path.isfile(p):
                jobs.append((p, remote + "/" + f, os.path.getsize(p)))
    return jobs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--upload", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--skip-existing", action="store_true", default=True)
    a = ap.parse_args()
    if not (a.dry_run or a.upload):
        ap.error("--dry-run oder --upload angeben")
    only = set(x.strip() for x in a.only.split(",") if x.strip())

    jobs = collect(only)
    total = sum(s for _, _, s in jobs)
    print("Dateien: %d, %.1f MB" % (len(jobs), total / 1048576.0))
    if a.dry_run:
        for p, r, s in jobs[:20]:
            print("   %-70s %9d -> %s" % (os.path.basename(p), s, r))
        if len(jobs) > 20:
            print("   ... %d weitere" % (len(jobs) - 20))
        return 0

    werte = load_secret()
    fehlt = [k for k in ("R2_ACCOUNT", "R2_BUCKET", "R2_KEY", "R2_SECRET") if not werte.get(k)]
    if fehlt:
        print("R2-Zugang fehlt: %s (Umgebung oder r2_secret.txt)" % ", ".join(fehlt))
        return 2
    s3 = client(werte)
    bucket = werte["R2_BUCKET"]

    # vorhandene Groessen einmal einlesen, dann je Datei vergleichen
    vorhanden = {}
    if a.skip_existing:
        pag = s3.get_paginator("list_objects_v2")
        for seite in pag.paginate(Bucket=bucket):
            for o in seite.get("Contents", []):
                vorhanden[o["Key"]] = o["Size"]
        print("im Bucket: %d Objekte" % len(vorhanden))

    done = 0
    skipped = 0
    failed = 0
    t0 = time.time()
    for i, (p, r, s) in enumerate(jobs, 1):
        if a.skip_existing and vorhanden.get(r) == s:
            skipped += 1
            continue
        try:
            s3.upload_file(p, bucket, r)
            done += 1
        except Exception as ex:
            failed += 1
            print("  FEHLER %-60s %s" % (r, ex), flush=True)
            continue
        if i % 25 == 0 or i == len(jobs):
            mb = sum(x[2] for x in jobs[:i]) / 1048576.0
            dt = time.time() - t0
            print("  %d/%d  %d hoch, %d uebersprungen, %d Fehler  %.1f MB  %.0f s  %.1f MB/min"
                  % (i, len(jobs), done, skipped, failed, mb, dt, mb / max(dt, 1) * 60), flush=True)
    print("hochgeladen: %d, uebersprungen: %d, Fehler: %d" % (done, skipped, failed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
