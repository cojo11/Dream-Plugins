# -*- coding: utf-8 -*-
"""Pflegt den DMC-APT-Feed: .deb eintragen, Packages/Packages.gz/Release neu schreiben.

Aufruf:
  python oscam_feed.py add  --packages feed/Packages --deb out/xxx.deb --out outfeed/
  python oscam_feed.py check --packages feed/Packages --deb out/xxx.deb

Ohne --name/--version/... werden die Werte aus control.tar des .deb gelesen.
Geschrieben werden immer: Packages, Packages.gz, Release (mit neuen Pruefsummen).
"""
from __future__ import print_function

import argparse
import gzip
import hashlib
import io
import lzma
import os
import sys
import tarfile
import time

FIELDS_ORDER = (
    "Package", "Version", "Architecture", "PackageArch", "Section", "Priority",
    "Maintainer", "Installed-Size", "OE", "HomePage", "Depends", "Recommends", "Source",
    "Replaces", "Conflicts", "Provides", "Filename", "Size",    "MD5sum", "SHA1", "SHA256", "Description",
)


# ------------------------------------------------------------------ .deb lesen

def ar_members(path):
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:8] != b"!<arch>\n":
        raise SystemExit("kein ar-Archiv: %s" % path)
    off = 8
    out = []
    while off + 60 <= len(data):
        hdr = data[off:off + 60]
        name = hdr[:16].decode("ascii", "replace").strip().rstrip("/")
        size = int(hdr[48:58].decode("ascii", "replace").strip())
        body = data[off + 60:off + 60 + size]
        out.append((name, body))
        off += 60 + size + (size % 2)
    return out


def deb_control(path):
    """Liest das control-File aus control.tar.* eines .deb."""
    for name, body in ar_members(path):
        if not name.startswith("control.tar"):
            continue
        raw = body
        if name.endswith(".xz"):
            raw = lzma.decompress(body)
        elif name.endswith(".gz"):
            raw = gzip.decompress(body)
        tf = tarfile.open(fileobj=io.BytesIO(raw))
        for m in tf:
            if m.name.lstrip("./") == "control" and m.isfile():
                txt = tf.extractfile(m).read().decode("utf-8", "replace")
                tf.close()
                return txt
        tf.close()
    raise SystemExit("kein control im Paket: %s" % path)


def parse_control(txt):
    fields = {}
    key = None
    for line in txt.splitlines():
        if line[:1] in (" ", "\t") and key:
            fields[key] += "\n" + line
            continue
        if ":" in line:
            key, val = line.split(":", 1)
            fields[key.strip()] = val.strip()
    return fields


# ------------------------------------------------------------------ Packages

def parse_packages(txt):
    """Gibt eine Liste von (name, block_text) in Dateireihenfolge zurueck."""
    blocks = []
    for raw in txt.replace("\r\n", "\n").split("\n\n"):
        if not raw.strip():
            continue
        name = ""
        for line in raw.splitlines():
            if line.startswith("Package:"):
                name = line.split(":", 1)[1].strip()
                break
        blocks.append((name, raw.strip("\n")))
    return blocks


def block_fields(block):
    return parse_control(block)


def block_order(block):
    """Feldreihenfolge eines vorhandenen Blocks, damit er unveraendert bleibt."""
    order = []
    for line in block.splitlines():
        if line[:1] in (" ", "\t"):
            continue
        if ":" in line:
            key = line.split(":", 1)[0].strip()
            if key not in order:
                order.append(key)
    return order


def merge_block(old_block, fields):
    """Alten Block mit neuen Werten fuellen, Reihenfolge und Kommentare bleiben."""
    order = block_order(old_block)
    for key in FIELDS_ORDER:
        if key in fields and key not in order:
            order.append(key)
    for key in sorted(fields):
        if key not in order:
            order.append(key)
    lines = []
    for key in order:
        if key in fields and fields[key] not in (None, ""):
            lines.append("%s: %s" % (key, fields[key]))
    return "\n".join(lines)


def build_block(fields):
    lines = []
    for key in FIELDS_ORDER:
        if key in fields and fields[key] not in (None, ""):
            lines.append("%s: %s" % (key, fields[key]))
    for key in sorted(fields):
        if key not in FIELDS_ORDER and fields[key] not in (None, ""):
            lines.append("%s: %s" % (key, fields[key]))
    return "\n".join(lines)


def hashes(path):
    h_md5 = hashlib.md5()
    h_sha1 = hashlib.sha1()
    h_sha256 = hashlib.sha256()
    size = 0
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                break
            size += len(chunk)
            h_md5.update(chunk)
            h_sha1.update(chunk)
            h_sha256.update(chunk)
    return size, h_md5.hexdigest(), h_sha1.hexdigest(), h_sha256.hexdigest()


def entry_from_deb(deb, subdir, overrides):
    ctrl = parse_control(deb_control(deb))
    name = ctrl.get("Package", "")
    version = ctrl.get("Version", "")
    arch = ctrl.get("Architecture", "")
    if not name or not version or not arch:
        raise SystemExit("control ohne Package/Version/Architecture: %s" % deb)
    size, md5, sha1, sha256 = hashes(deb)
    fields = {
        "Package": name,
        "Version": version,
        "Architecture": arch,
        "PackageArch": "aarch64" if arch == "arm64" else arch,
        "Section": ctrl.get("Section", "cam"),
        "Priority": ctrl.get("Priority", "optional"),
        "Maintainer": ctrl.get("Maintainer", ""),
        "Installed-Size": ctrl.get("Installed-Size", ""),
        "HomePage": ctrl.get("HomePage", "https://sourceforge.net/projects/dmc/"),
        "Depends": ctrl.get("Depends", ""),
        "Recommends": ctrl.get("Recommends", ""),
        "Source": ctrl.get("Source", "https://git.streamboard.tv/common/oscam.git"),
        "Replaces": ctrl.get("Replaces", ""),
        "Conflicts": ctrl.get("Conflicts", ""),
        "Provides": ctrl.get("Provides", ""),
        "Filename": "./%s/%s" % (subdir.strip("/"), os.path.basename(deb)),
        "Size": str(size),
        "MD5sum": md5,
        "SHA1": sha1,
        "SHA256": sha256,
        "Description": ctrl.get("Description", ""),
    }
    fields.update(overrides)
    return fields


def cmd_add(args):
    with open(args.packages, "rb") as fh:
        old = fh.read().decode("utf-8", "replace")
    blocks = parse_packages(old)
    fields = entry_from_deb(args.deb, args.subdir, {})
    name = fields["Package"]

    new_block = build_block(fields)
    out = []
    replaced = False
    for bname, btext in blocks:
        if bname == name:
            out.append(merge_block(btext, fields))
            replaced = True
        else:
            out.append(btext)
    if not replaced:
        out.append(new_block)
    text = "\n\n".join(out) + "\n\n"

    os.makedirs(args.out, exist_ok=True)
    p_packages = os.path.join(args.out, "Packages")
    with open(p_packages, "wb") as fh:
        fh.write(text.encode("utf-8"))
    p_gz = os.path.join(args.out, "Packages.gz")
    with open(p_gz, "wb") as fh:
        fh.write(gzip.compress(text.encode("utf-8"), 9))

    print("Paket   :", name, fields["Version"], fields["Architecture"])
    print("Datei   :", fields["Filename"], fields["Size"], "Bytes")
    print("MD5     :", fields["MD5sum"])
    print("SHA256  :", fields["SHA256"])
    print("Eintrag :", "ersetzt" if replaced else "neu angehaengt")
    print("Pakete  :", len(out))

    if args.release and os.path.isfile(args.release):
        write_release(args.release, os.path.join(args.out, "Release"), [p_packages, p_gz])
    return 0


def write_release(src_release, dst_release, files):
    with open(src_release, "rb") as fh:
        txt = fh.read().decode("utf-8", "replace")
    head = []
    for line in txt.splitlines():
        if line.startswith(("MD5Sum:", "SHA256:", " ")):
            continue
        if line.startswith("Date:"):
            line = "Date: %s" % time.strftime("%a, %d %b %Y %H:%M:%S UTC", time.gmtime())
        head.append(line)
    md5_lines = []
    sha_lines = []
    for path in files:
        size, md5, _sha1, sha256 = hashes(path)
        base = os.path.basename(path)
        md5_lines.append(" %s %d %s" % (md5, size, base))
        sha_lines.append(" %s %d %s" % (sha256, size, base))
    body = "\n".join(head) + "\nMD5Sum:\n" + "\n".join(md5_lines) + "\nSHA256:\n" + "\n".join(sha_lines) + "\n"
    with open(dst_release, "wb") as fh:
        fh.write(body.encode("utf-8"))
    print("Release :", dst_release)


def cmd_check(args):
    fields = entry_from_deb(args.deb, args.subdir, {})
    with open(args.packages, "rb") as fh:
        blocks = parse_packages(fh.read().decode("utf-8", "replace"))
    old = dict((n, b) for n, b in blocks).get(fields["Package"])
    if old is None:
        print("Paket ist noch nicht im Feed:", fields["Package"])
        return 0
    of = block_fields(old)
    same = True
    for key in ("Version", "Size", "MD5sum", "SHA256", "Filename"):
        if of.get(key) != fields.get(key):
            print("anders  %-9s alt=%s  neu=%s" % (key, of.get(key), fields.get(key)))
            same = False
    print("identisch" if same else "abweichend")
    return 0


def cmd_sync(args):
    with open(args.packages, "rb") as fh:
        old = fh.read().decode("utf-8", "replace")
    blocks = parse_packages(old)
    order = [n for n, b in blocks]
    by_name = dict((n, b) for n, b in blocks)

    debs = []
    for entry in sorted(os.listdir(args.debs)):
        if entry.endswith(".deb"):
            debs.append(os.path.join(args.debs, entry))
    if not debs:
        raise SystemExit("keine .deb in %s" % args.debs)

    changed = 0
    for deb in debs:
        fields = entry_from_deb(deb, args.subdir, {})
        name = fields["Package"]
        if name in by_name:
            by_name[name] = merge_block(by_name[name], fields)
        else:
            by_name[name] = build_block(fields)
            order.append(name)
        print("%-28s %-18s %s" % (name, fields["Version"], fields["SHA256"][:16]))
        changed += 1

    text = "\n\n".join(by_name[n] for n in order) + "\n\n"
    os.makedirs(args.out, exist_ok=True)
    p_packages = os.path.join(args.out, "Packages")
    with open(p_packages, "wb") as fh:
        fh.write(text.encode("utf-8"))
    p_gz = os.path.join(args.out, "Packages.gz")
    with open(p_gz, "wb") as fh:
        fh.write(gzip.compress(text.encode("utf-8"), 9))

    print("Pakete  :", len(order), "(", changed, "aktualisiert )")
    print("Packages:", p_packages)
    if args.release and os.path.isfile(args.release):
        write_release(args.release, os.path.join(args.out, "Release"), [p_packages, p_gz])
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="DMC-APT-Feed pflegen")
    sub = ap.add_subparsers(dest="cmd")

    a = sub.add_parser("add", help=".deb eintragen und Feed neu schreiben")
    a.add_argument("--packages", required=True)
    a.add_argument("--deb", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--release", default=None)
    a.add_argument("--subdir", default="cams")
    a.set_defaults(func=cmd_add)

    c = sub.add_parser("check", help=".deb gegen den Feed vergleichen")
    c.add_argument("--packages", required=True)
    c.add_argument("--deb", required=True)
    c.add_argument("--subdir", default="cams")
    c.set_defaults(func=cmd_check)

    s = sub.add_parser("sync", help="alle .deb eines Ordners eintragen und Feed neu schreiben")
    s.add_argument("--packages", required=True)
    s.add_argument("--debs", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--release", default=None)
    s.add_argument("--subdir", default="cams")
    s.set_defaults(func=cmd_sync)

    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
