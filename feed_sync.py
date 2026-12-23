# -*- coding: utf-8 -*-
"""feed_sync.py - haelt den eigenen Feed exakt auf dem Stand der Upstream-Feeds.

Ablauf:
  1. Upstream-Packages lesen (mediaportal, GP4, Nobody, BluePanel)
  2. filtern: nur One/Two-Architekturen, kein armhf/mipsel, kein gp4|gemini in Depends
  3. mit dem lokalen Bestand vergleichen (Groesse, optional SHA256)
  4. nur neue/geaenderte .deb herunterladen
  5. Packages / Packages.gz / Release neu schreiben
  6. optional per SFTP zu SourceForge hochladen (nur mit --upload)

Aufrufe:
  python feed_sync.py --dry-run
  python feed_sync.py --dry-run --only mediaportal
  python feed_sync.py --sync
  python feed_sync.py --sync --upload
"""

import argparse
import gzip
import hashlib
import io
import os
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
UA = "Debian APT-HTTP/1.3 (1.2.12)"

# name, unterordner, base_url, filter_gp4
FEEDS = [
    ("mediaportal", "mediaportal", "https://apt.fury.io/mediaportal/", True),
    ("gp4-aarch64", "GP4/aarch64", "http://download.blue-panel.com/gemini4/pyro-gemini4-unstable/aarch64/", True),
    ("gp4-aio", "GP4/aio", "http://download.blue-panel.com/gemini4/pyro-gemini4-unstable/aio/", True),
    ("gp4-one", "GP4/one", "http://download.blue-panel.com/gemini4/pyro-gemini4-unstable/one/", True),
    ("gp4-two", "GP4/two", "http://download.blue-panel.com/gemini4/pyro-gemini4-unstable/two/", True),
    ("gp4-all", "GP4/all", "http://download.blue-panel.com/gemini4/pyro-gemini4-unstable/all/", True),
    ("gp4-allcodes", "GP4/allcodes", "http://download.blue-panel.com/gemini4/pyro-gemini4-unstable/allcodes/", True),
    ("gp4-extra", "GP4/extraPluginsAarch64", "http://download.blue-panel.com/gemini4/pyro-gemini4-unstable/extraPluginsAarch64/", True),
    ("gp4-comm", "GP4/comm-aarch64-aio", "https://apt.fury.io/comm-aarch64-aio/", True),
    ("bp-aarch64", "BluePanel/opendreambox_2.6_aio_aarch64", "http://download.blue-panel.com/opendreambox/2.6/unstable/r0/dreambox/deb/aarch64/", False),
    ("bp-all", "BluePanel/opendreambox_2.6_aio_all", "http://download.blue-panel.com/opendreambox/2.6/unstable/r0/dreambox/deb/all/", False),
    ("bp-one", "BluePanel/opendreambox_2.6_dreamone", "http://download.blue-panel.com/opendreambox/2.6/unstable/r0/dreamone/deb/dreamone/", False),
    ("bp-two", "BluePanel/opendreambox_2.6_dreamtwo", "http://download.blue-panel.com/opendreambox/2.6/unstable/r1/dreamtwo/deb/dreamtwo/", False),
]

# One/Two ist aarch64 - alles andere fliegt raus
KEEP_ARCH = {"arm64", "aarch64", "all", "dreambox", "dreamone", "dreamtwo", "one", "two", "meson64"}
DROP_DEP = re.compile(r"(gp4|gemini)", re.I)
DROP_NAME = re.compile(r"(gp4|gemini)", re.I)
DEP_FIELDS = ("Depends", "Pre-Depends")

RELEASE_TPL = """Origin: DreamMediaCenter
Label: DreamMediaCenter
Suite: dreamos-oe26
Codename: pyro
Version: 1.0
Architectures: arm64 aarch64 all dreambox
Components: main
Description: DreamMediaCenter Feed fuer Dreambox One und Two
"""


def http_get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def parse_packages(txt):
    out = []
    for blk in txt.replace("\r\n", "\n").split("\n\n"):
        if not blk.strip():
            continue
        kv = {}
        cur = None
        for ln in blk.splitlines():
            if not ln.strip():
                continue
            if ln[0] in " \t" and cur:
                kv[cur] += "\n" + ln.strip()
                continue
            if ":" in ln:
                k, v = ln.split(":", 1)
                cur = k.strip()
                kv[cur] = v.strip()
        if kv.get("Package") and kv.get("Filename"):
            out.append(kv)
    return out


def keep(entry, filter_gp4):
    if entry.get("Architecture", "") not in KEEP_ARCH:
        return False
    if filter_gp4:
        if DROP_NAME.search(entry.get("Package", "")):
            return False
        dep = " ".join(entry.get(f, "") for f in DEP_FIELDS)
        if DROP_DEP.search(dep):
            return False
    return True


def safe_name(fn):
    """Windows kann ':' und einige Zeichen nicht im Dateinamen; apt stoert das nicht."""
    for ch in (":", "*", "?", '"', "<", ">", "|"):
        fn = fn.replace(ch, "_")
    return fn


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def plan_feed(name, folder, base, filter_gp4, want_hash):
    dest = os.path.join(ROOT, *folder.split("/"))
    os.makedirs(dest, exist_ok=True)
    url = urllib.parse.urljoin(base, "Packages")
    try:
        raw = http_get(url)
    except Exception as e:
        return dict(name=name, folder=folder, error="%s: %s" % (url, e), todo=[], have=0, drop=0)
    entries = parse_packages(raw.decode("utf-8", "replace"))
    kept = [e for e in entries if keep(e, filter_gp4)]
    todo = []
    have = 0
    for e in kept:
        fn = safe_name(os.path.basename(e["Filename"]))
        p = os.path.join(dest, fn)
        if not os.path.isfile(p):
            todo.append((e, p, "neu"))
            continue
        size = os.path.getsize(p)
        try:
            usize = int(e.get("Size", "0"))
        except ValueError:
            usize = 0
        if usize and size != usize:
            todo.append((e, p, "Groesse %d != %d" % (size, usize)))
            continue
        if want_hash and e.get("SHA256"):
            if sha256_file(p) != e["SHA256"]:
                todo.append((e, p, "SHA256 abweichend"))
                continue
        have += 1
    return dict(name=name, folder=folder, base=base, dest=dest, entries=kept,
                todo=todo, have=have, drop=len(entries) - len(kept), error=None)


def download(entry, dest, base):
    url = urllib.parse.urljoin(base, entry["Filename"])
    tmp = dest + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as fh:
        while True:
            b = r.read(1 << 18)
            if not b:
                break
            fh.write(b)
    os.replace(tmp, dest)
    return os.path.getsize(dest)


def write_index(dest, entries):
    lines = []
    for e in entries:
        e = dict(e)
        e["Filename"] = "./" + safe_name(os.path.basename(e.get("Filename", "")))
        keys = ["Package", "Version", "Architecture", "Maintainer", "Installed-Size",
                "Depends", "Pre-Depends", "Recommends", "Section", "Priority",
                "Filename", "Size", "MD5sum", "SHA256", "Description"]
        for k in keys:
            if k in e and e[k]:
                v = e[k].replace("\n", "\n ")
                lines.append("%s: %s" % (k, v))
        for k in e:
            if k not in keys and e[k]:
                lines.append("%s: %s" % (k, e[k].replace("\n", "\n ")))
        lines.append("")
    txt = "\n".join(lines)
    if not txt.endswith("\n\n"):
        txt = txt.rstrip("\n") + "\n\n"
    raw = txt.encode("utf-8")
    open(os.path.join(dest, "Packages"), "wb").write(raw)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(raw)
    open(os.path.join(dest, "Packages.gz"), "wb").write(buf.getvalue())
    open(os.path.join(dest, "Release"), "w", encoding="utf-8").write(RELEASE_TPL)
    return len(raw), len(buf.getvalue())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--sync", action="store_true")
    ap.add_argument("--upload", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--hash", action="store_true")
    a = ap.parse_args()
    if not (a.dry_run or a.sync):
        ap.error("--dry-run oder --sync angeben")
    only = set(x.strip() for x in a.only.split(",") if x.strip())

    total_todo = 0
    total_bytes = 0
    reports = []
    for name, folder, base, filt in FEEDS:
        if only and name not in only:
            continue
        r = plan_feed(name, folder, base, filt, a.hash)
        reports.append(r)
        if r.get("error"):
            print("[FEHLER] %-14s %s" % (name, r["error"]))
            continue
        tb = sum(int(e.get("Size", "0") or 0) for e, p, w in r["todo"])
        total_todo += len(r["todo"])
        total_bytes += tb
        print("[%s] %-14s %4d Pakete, %4d aktuell, %4d gefiltert, %3d zu laden (%.1f MB)"
              % ("dry" if a.dry_run else "sync", name, len(r["entries"]), r["have"],
                 r["drop"], len(r["todo"]), tb / 1048576.0))
        for e, p, why in r["todo"][:5]:
            print("        %-62s %s" % (os.path.basename(p), why))
        if len(r["todo"]) > 5:
            print("        ... %d weitere" % (len(r["todo"]) - 5))

    print("")
    print("SUMME: %d Dateien zu laden, %.1f MB" % (total_todo, total_bytes / 1048576.0))
    if a.dry_run:
        return 0

    done = 0
    for r in reports:
        if r.get("error") or not r["todo"]:
            continue
        for e, p, why in r["todo"]:
            try:
                n = download(e, p, r["base"])
                done += 1
                print("  geholt %-64s %9d" % (os.path.basename(p), n), flush=True)
            except Exception as ex:
                print("  FEHLER %-64s %s" % (os.path.basename(p), ex), flush=True)
    print("geladen: %d" % done)

    for r in reports:
        if r.get("error"):
            continue
        a1, a2 = write_index(r["dest"], r["entries"])
        print("Index %-14s Packages %7d B, Packages.gz %6d B" % (r["name"], a1, a2))

    if a.upload:
        print("Upload: siehe upload_feed.py (SFTP-Zugang noetig)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
