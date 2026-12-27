# -*- coding: utf-8 -*-
"""e2iplayer_rebuild.py - prueft zadmario/E2iPlayer, baut bei neuer Version das .deb
mit unseren Fixes und legt es nach R2 unter dmc/extensions/.

  python e2iplayer_rebuild.py --dry-run     nur vergleichen
  python e2iplayer_rebuild.py --run         bauen + hochladen
  python e2iplayer_rebuild.py --run --force auch bei gleicher Version

Abbruch (Exit 1) ohne Upload, wenn eine Fix-Stelle nicht mehr passt.
R2-Zugang: Umgebung R2_ACCOUNT, R2_BUCKET, R2_KEY, R2_SECRET.
"""
import argparse, datetime, email.utils, gzip, hashlib, io, lzma, os, re, sys, tarfile, urllib.request
import boto3
from botocore.config import Config

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "oe-mirrors/e2iplayer-zadmario"
PKG = "enigma2-plugin-extensions-e2iplayer"
PLUG = "usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer"
MTIME = 1766400000
HLSDL_SHA = "37e0bb741825ab2d1166baaa4d9b8b703096c467d1567bb87e3be248247cb46e"
HLSDL_URL = "https://github.com/oe-mirrors/e2iplayer-zadmario/releases/download/feed-2026.12.25/armv7-hlsdl"
MAX_FILES = 12000          # Deckel gegen Ausreisser

LSDIR = b"""#!/bin/sh
# lsdir - Ersatz fuer das 32-Bit-Binary von E2iPlayer (aarch64)
dir="$1"
[ -n "$dir" ] || exit 1
[ -d "$dir" ] || exit 1
cd "$dir" 2>/dev/null || exit 1
base="${dir%/}"
for f in *; do
	[ -e "$f" ] || continue
	case "$f" in .*) continue ;; esac
	if [ -d "$f" ]; then
		printf '%s//d//1//%s/%s\\n' "$f" "$base" "$f"
	else
		printf '%s//f//0//%s/%s\\n' "$f" "$base" "$f"
	fi
done
exit 0
"""
PLATFORMTESTER = b"""#!/bin/sh
# platformtester - Ersatz fuer das 32-Bit-Binary von E2iPlayer (aarch64 / Dream OS)
echo "Test platform OK"
exit 0
"""
F4M = b"""#!/bin/sh
# f4mdump - Platzhalter fuer aarch64 (Dream OS)
case "$1" in
	--version|-v|"")
		echo "F4MDump v1.0.0 (Platzhalter, arm64)"
		exit 0
		;;
esac
echo "f4mdump: auf dieser Box nicht verfuegbar (arm64)" >&2
exit 1
"""

def get(url):
    rq = urllib.request.Request(url, headers={"User-Agent": "dmc-feed"})
    return urllib.request.urlopen(rq, timeout=120).read()

def s3client():
    w = {k: os.environ.get(k, "") for k in ("R2_ACCOUNT", "R2_BUCKET", "R2_KEY", "R2_SECRET")}
    if not all(w.values()):
        sys.exit("R2-Zugang fehlt")
    return boto3.client("s3", endpoint_url="https://%s.r2.cloudflarestorage.com" % w["R2_ACCOUNT"],
        aws_access_key_id=w["R2_KEY"], aws_secret_access_key=w["R2_SECRET"],
        config=Config(signature_version="s3v4"), region_name="auto"), w["R2_BUCKET"]

def vkey(v):
    return [int(x) for x in re.findall(r"\d+", v)]

# ---- Fixes (exakt die Aenderungen von der Box; jede Ersetzung muss genau passen) ----
def ersetze(src, alt, neu, anzahl, name):
    n = src.count(alt)
    if n != anzahl:
        raise RuntimeError("%s: Stelle nicht wie erwartet (%d statt %d): %r" % (name, n, anzahl, alt[:60]))
    return src.replace(alt, neu)

WGET_KOM = "# Dreambox One: exec1 nimmt nur ein echtes str, E2PrioFix-Ergebnis explizit nach str wandeln"

def fix_wget(src):
    for arg, ein in (("cmd", "            "), ("self.downloadCmd", "            "), ("self.downloadCmd", "                ")):
        pass
    src = ersetze(src, "            self.console.execute(E2PrioFix(cmd))\n",
        "            " + WGET_KOM + "\n            self.console.execute(str(E2PrioFix(cmd)))\n", 1, "wgetdownloader")
    src = ersetze(src, "        else:\n            self.console.execute(E2PrioFix(self.downloadCmd))\n",
        "        else:\n            " + WGET_KOM + "\n            self.console.execute(str(E2PrioFix(self.downloadCmd)))\n", 1, "wgetdownloader")
    src = ersetze(src, "            else:\n                self.console.execute(E2PrioFix(self.downloadCmd))\n",
        "            else:\n                " + WGET_KOM + "\n                self.console.execute(str(E2PrioFix(self.downloadCmd)))\n", 1, "wgetdownloader")
    return src

def fix_selector(src):
    src = ersetze(src, "        self.offsetCoverY = offsetCoverY\n        self.disWidth = disWidth\n",
        "        self.offsetCoverY = offsetCoverY\n        self.skinOffsetCoverX = offsetCoverX\n        self.skinOffsetCoverY = offsetCoverY\n        self.disWidth = disWidth\n", 1, "playerselector")
    src = ersetze(src,
        "        self.offsetCoverX = self[\"marker\"].position[0] + (self.markerWidth - self.iconSize) / 2\n"
        "        self.offsetCoverY = self[\"marker\"].position[1] + (self.markerHeight - self.iconSize) / 2\n",
        "        # Rasterposition NICHT aus der Marker-Position zurueckrechnen: die Skin-Engine\n"
        "        # meldet fuer den Marker einen um 63 px zu grossen Y-Wert, dadurch sass der\n"
        "        # Rahmen eine halbe Zeile zu tief. Die Werte aus __init__ gelten.\n", 1, "playerselector")
    src = ersetze(src,
        "        y = int(imgPosY - (self.markerHeight - self.iconSize) / 2)\n        self[\"marker\"].instance.move(ePoint(x, y))\n",
        "        y = int(imgPosY - (self.markerHeight - self.iconSize) / 2)\n"
        "        # echte Position des Icon-Widgets verwenden (gleicher Koordinatenraum wie move()),\n"
        "        # die Formel oben ist nur Rueckfall\n"
        "        try:\n"
        "            cp = self[\"cover_%s%s\" % (self.dispX + 1, self.dispY + 1)].instance.position()\n"
        "            x = int(cp.x() - (self.markerWidth - self.iconSize) / 2)\n"
        "            y = int(cp.y() - (self.markerHeight - self.iconSize) / 2)\n"
        "        except Exception:\n"
        "            printExc()\n"
        "        self[\"marker\"].instance.move(ePoint(x, y))\n", 1, "playerselector")
    return src

def tar_bytes(url):
    return get(url)

def build(s3, B, ver, pk):
    debver = ".".join(str(int(x)) for x in re.findall(r"\d+", ver)) + "-r1"
    # Quelle
    print("lade Quelle ...")
    src = tarfile.open(fileobj=io.BytesIO(get("https://github.com/%s/archive/refs/heads/master.tar.gz" % REPO)), mode="r:gz")
    files = []
    for m in src:
        parts = m.name.split("/", 1)
        if len(parts) < 2 or not (parts[1] == "IPTVPlayer" or parts[1].startswith("IPTVPlayer/")):
            continue
        rel = parts[1][len("IPTVPlayer"):].lstrip("/")
        if m.isdir():
            files.append((rel, None, 0o755)); continue
        if m.isfile():
            files.append((rel, src.extractfile(m).read(), 0o755 if (m.mode & 0o111) else 0o644))
    if len(files) > MAX_FILES or len(files) < 500:
        raise RuntimeError("Dateizahl unplausibel: %d" % len(files))
    out = []
    for rel, d, mo in files:
        if rel == "iptvdm/wgetdownloader.py":
            d = fix_wget(d.decode("utf-8")).encode("utf-8")
        elif rel == "components/playerselector.py":
            d = fix_selector(d.decode("utf-8")).encode("utf-8")
        out.append((rel, d, mo))
    out = [o for o in out if o[0] not in ("bin/armv7/platformtester", "bin/armv5t/platformtester")]
    out += [("bin/armv7/platformtester", PLATFORMTESTER, 0o755), ("bin/armv5t/platformtester", PLATFORMTESTER, 0o755)]
    # hlsdl
    hl = get(HLSDL_URL)
    if hashlib.sha256(hl).hexdigest() != HLSDL_SHA:
        raise RuntimeError("hlsdl: SHA256 stimmt nicht")
    extra = [("/usr/bin/hlsdl", hl, 0o755), ("/usr/bin/lsdir", LSDIR, 0o755), ("/usr/bin/f4mdump", F4M, 0o755)]
    # data.tar
    buf = io.BytesIO(); tf = tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT)
    md5 = []; size = 0
    def add(name, d, mo):
        nonlocal size
        ti = tarfile.TarInfo("./" + name)
        ti.mtime = MTIME; ti.uname = ti.gname = "root"
        if d is None:
            ti.type = tarfile.DIRTYPE; ti.mode = mo; tf.addfile(ti); return
        ti.size = len(d); ti.mode = mo; size += len(d)
        md5.append("%s  %s" % (hashlib.md5(d).hexdigest(), name)); tf.addfile(ti, io.BytesIO(d))
    for rel, d, mo in out:
        add(PLUG + ("/" + rel if rel else ""), d, mo)
    for p, d, mo in extra:
        add(p.lstrip("/"), d, mo)
    tf.close(); data = lzma.compress(buf.getvalue())
    ctl = ("Package: %s\nVersion: %s\nArchitecture: arm64\nMaintainer: DMC\nSection: extra\nPriority: optional\n"
           "Installed-Size: %d\nDepends: enigma2 (>=4.4)\nDescription: E2iPlayer (zadmario) mit hlsdl, lsdir, f4mdump fuer Dreambox One/Two (arm64)\n"
           % (PKG, debver, (size + 1023) // 1024))
    cb = io.BytesIO(); c = tarfile.open(fileobj=cb, mode="w")
    for n, d, mo in (("control", ctl.encode(), 0o644),
                     ("postinst", open(os.path.join(HERE, "e2iplayer_postinst"), "rb").read().replace(b"@VER@", debver.rsplit("-r", 1)[0].encode()), 0o755),
                     ("md5sums", ("\n".join(md5) + "\n").encode(), 0o644)):
        t = tarfile.TarInfo("./" + n); t.size = len(d); t.mode = mo; t.mtime = MTIME; c.addfile(t, io.BytesIO(d))
    c.close(); cx = lzma.compress(cb.getvalue())
    name = "%s_%s_arm64.deb" % (PKG, debver)
    deb = io.BytesIO(); deb.write(b"!<arch>\n")
    for n, d in (("debian-binary", b"2.0\n"), ("control.tar.xz", cx), ("data.tar.xz", data)):
        deb.write(("%-16s%-12s%-6s%-6s%-8s%-10s" % (n, str(MTIME), "0", "0", "100644", len(d))).encode() + b"`\n" + d + (b"\n" if len(d) % 2 else b""))
    deb = deb.getvalue()
    open(os.path.join(HERE, name), "wb").write(deb)
    print("gebaut:", name, len(deb), "Bytes,", len(md5), "Dateien")
    if os.environ.get("E2I_NO_UPLOAD"):
        print("E2I_NO_UPLOAD gesetzt: kein Upload"); return 0
    # Upload + Index (alter Block fuer das Paket wird ersetzt, alles andere bleibt)
    for f in ("Packages", "Packages.gz", "Release"):
        s3.copy_object(Bucket=B, Key="tmp/backup-vor-e2iplayer/" + f, CopySource={"Bucket": B, "Key": "dmc/" + f})
    s3.put_object(Bucket=B, Key="dmc/extensions/" + name, Body=deb)
    blocks = [b for b in pk.rstrip("\n").split("\n\n") if not b.startswith("Package: " + PKG + "\n")]
    blk = ("Package: %s\nVersion: %s\nArchitecture: arm64\nMaintainer: DMC\nSection: extra\nPriority: optional\n"
           "Installed-Size: %d\nDepends: enigma2 (>=4.4)\nFilename: ./extensions/%s\nSize: %d\nMD5sum: %s\nSHA1: %s\nSHA256: %s\n"
           "Description: E2iPlayer (zadmario) mit hlsdl, lsdir, f4mdump fuer Dreambox One/Two (arm64)"
           % (PKG, debver, (size + 1023) // 1024, name, len(deb), hashlib.md5(deb).hexdigest(),
              hashlib.sha1(deb).hexdigest(), hashlib.sha256(deb).hexdigest()))
    new = ("\n\n".join(blocks + [blk]) + "\n\n").encode(); gz = gzip.compress(new, 9, mtime=0)
    rel = s3.get_object(Bucket=B, Key="dmc/Release")["Body"].read().decode()
    head = rel.split("MD5Sum:")[0]
    head = re.sub(r"Date: .*", "Date: " + email.utils.format_datetime(datetime.datetime.now(datetime.timezone.utc), usegmt=True), head)
    rel = head + "MD5Sum:\n %s %16d Packages\n %s %16d Packages.gz\nSHA256:\n %s %16d Packages\n %s %16d Packages.gz\n" % (
        hashlib.md5(new).hexdigest(), len(new), hashlib.md5(gz).hexdigest(), len(gz),
        hashlib.sha256(new).hexdigest(), len(new), hashlib.sha256(gz).hexdigest(), len(gz))
    s3.put_object(Bucket=B, Key="dmc/Packages", Body=new)
    s3.put_object(Bucket=B, Key="dmc/Packages.gz", Body=gz)
    s3.put_object(Bucket=B, Key="dmc/Release", Body=rel.encode())
    print("hochgeladen: dmc/extensions/" + name)
    return 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if not (a.dry_run or a.run):
        ap.error("--dry-run oder --run")
    s3, B = s3client()
    ver = re.search(r'IPTV_VERSION\s*=\s*"([^"]+)"', get(
        "https://raw.githubusercontent.com/%s/master/IPTVPlayer/version.py" % REPO).decode()).group(1)
    pk = s3.get_object(Bucket=B, Key="dmc/Packages")["Body"].read().decode()
    m = re.search(r"Package: %s\nVersion: ([^\n]+)" % PKG, pk)
    feed = m.group(1) if m else ""
    print("zadmario:", ver, "| Feed:", feed or "-")
    if feed and vkey(feed.split("-r")[0]) >= vkey(ver) and not a.force:
        print("aktuell, nichts zu tun"); return 0
    if a.dry_run:
        print("Update waere faellig"); return 0
    try:
        return build(s3, B, ver, pk)
    except RuntimeError as e:
        print("ABBRUCH, nichts hochgeladen:", e); return 1

if __name__ == "__main__":
    sys.exit(main())
