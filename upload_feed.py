# -*- coding: utf-8 -*-
"""upload_feed.py - laedt den lokalen Feed-Stand per SFTP zu SourceForge.

Zugang kommt aus der Umgebung, nie aus der Datei:
    SF_USER   SourceForge-Benutzer (z.B. cojo11)
    SF_PASS   Passwort
    SF_HOST   Standard frs.sourceforge.net
    SF_PATH   Standard /home/frs/project/dmc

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
SECRET_FILE = os.path.join(ROOT, "sf_secret.txt")


def load_secret():
    """Liest SF_USER/SF_PASS aus der Umgebung oder aus sf_secret.txt."""
    user = os.environ.get("SF_USER", "")
    pw = os.environ.get("SF_PASS", "")
    host = os.environ.get("SF_HOST", "")
    base = os.environ.get("SF_PATH", "")
    if (not user or not pw) and os.path.isfile(SECRET_FILE):
        for ln in open(SECRET_FILE, encoding="utf-8", errors="replace"):
            ln = ln.strip()
            if not ln or ln.startswith("#") or "=" not in ln:
                continue
            k, v = ln.split("=", 1)
            k = k.strip().upper()
            v = v.strip()
            if k == "SF_USER" and not user:
                user = v
            elif k == "SF_PASS" and not pw:
                pw = v
            elif k == "SF_HOST" and not host:
                host = v
            elif k == "SF_PATH" and not base:
                base = v
    return (user, pw, host or "frs.sourceforge.net", base or "/home/frs/project/dmc")

# lokaler Unterordner -> Zielordner auf SourceForge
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

    user, pw, host, base = load_secret()
    if not user or not pw or pw.startswith("HIER"):
        print("SF_USER und SF_PASS fehlen (Umgebung oder sf_secret.txt)")
        return 2

    import paramiko
    cl = paramiko.SSHClient()
    cl.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    cl.connect(host, username=user, password=pw, timeout=45)
    sf = cl.open_sftp()

    def ensure(path):
        cur = ""
        for part in path.strip("/").split("/"):
            cur += "/" + part
            try:
                sf.stat(cur)
            except IOError:
                sf.mkdir(cur)

    done = 0
    skipped = 0
    failed = 0
    t0 = time.time()
    for i, (p, r, s) in enumerate(jobs, 1):
        target = base + "/" + r
        ensure(os.path.dirname(target))
        if a.skip_existing:
            try:
                if sf.stat(target).st_size == s:
                    skipped += 1
                    continue
            except IOError:
                pass
        try:
            sf.put(p, target)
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
    sf.close()
    cl.close()
    print("hochgeladen: %d, uebersprungen: %d, Fehler: %d" % (done, skipped, failed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
