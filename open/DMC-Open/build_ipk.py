# -*- coding: utf-8 -*-
"""Baut das installierbare OpenATV 7.5 / 8.0 / 8.1 Paket (.ipk) für DMC - DreamMultiMediaCenter (Open-Edition mit E2iPlayer)."""
import gzip
import hashlib
import io
import os
import tarfile
import time
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(BASE, "DMC")
OUT_IPK = r"C:\Users\MyPC\Desktop\DMC\Dreambox\enigma2-plugin-extensions-dmc_3.6_all.ipk"
PLUG_DST = "usr/lib/enigma2/python/Plugins/Extensions/DMC"


def make_plugin_png():
    """Erstellt ein randloses 150x60 (2.5:1 Standard-Enigma2-Format) DMC-Banner-Logo."""
    w, h = 600, 240
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, w - 1, h - 1], radius=26, fill=(20, 34, 50, 255), outline=(68, 152, 232, 255), width=7)
    split_x = 176
    dr.rounded_rectangle([6, 6, split_x, h - 7], radius=20, fill=(36, 124, 218, 255))
    dr.rectangle([split_x - 20, 6, split_x, h - 7], fill=(36, 124, 218, 255))
    dr.rectangle([split_x, 6, split_x + 7, h - 7], fill=(238, 184, 60, 255))
    cx, cy = (6 + split_x) // 2, h // 2
    r = 66
    dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(22, 84, 156, 255), outline=(255, 255, 255, 245), width=7)
    dr.polygon([(cx - 19, cy - 33), (cx - 19, cy + 33), (cx + 35, cy)], fill=(255, 255, 255, 255))
    try:
        f_big = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 138)
    except Exception:
        f_big = ImageFont.load_default()
    tb = dr.textbbox((0, 0), "DMC", font=f_big)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    right_x0 = split_x + 7
    right_w = (w - 7) - right_x0
    tx = right_x0 + (right_w - tw) // 2 - tb[0]
    ty = (h - th) // 2 - tb[1]
    dr.text((tx, ty), "DMC", font=f_big, fill=(255, 255, 255, 255))
    out = im.resize((150, 60), Image.LANCZOS)
    out.save(os.path.join(SRC_DIR, "plugin.png"), "PNG", optimize=True)


def make_scrollbar_pngs():
    Image.new("RGBA", (6, 48), (51, 153, 204, 255)).save(os.path.join(SRC_DIR, "scroll_blue.png"), "PNG", optimize=True)
    Image.new("RGBA", (6, 48), (51, 153, 204, 255)).save(os.path.join(SRC_DIR, "scroll_white.png"), "PNG", optimize=True)
    Image.new("RGBA", (6, 48), (30, 41, 47, 230)).save(os.path.join(SRC_DIR, "scroll_bg.png"), "PNG", optimize=True)


def collect_files():
    out = []
    for root, dirs, files in os.walk(SRC_DIR):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        files.sort()
        rel = os.path.relpath(root, SRC_DIR).replace(os.sep, "/")
        rel = "" if rel == "." else rel
        for fn in files:
            if fn.endswith((".pyc", ".pyo")):
                continue
            full = os.path.join(root, fn)
            arc = ("./%s/%s/%s" % (PLUG_DST, rel, fn)).replace("//", "/")
            data = io.open(full, "rb").read()
            if fn.endswith((".py", ".xml", ".txt")):
                data = data.replace(b"\r\n", b"\n")
            out.append((arc, data, 0o644))
    return out


def tar_gz(entries):
    raw_tar = io.BytesIO()
    t = tarfile.open(fileobj=raw_tar, mode="w", format=tarfile.GNU_FORMAT)
    dirs_done = set()
    now = int(time.time())
    for arc, data, mode in entries:
        parts = arc.split("/")[:-1]
        cur = ""
        for p in parts:
            cur = (cur + "/" + p) if cur else p
            if cur in dirs_done:
                continue
            dirs_done.add(cur)
            ti = tarfile.TarInfo(cur)
            ti.type = tarfile.DIRTYPE
            ti.mode = 0o755
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = "root"
            ti.mtime = now
            t.addfile(ti)
        ti = tarfile.TarInfo(arc)
        ti.size = len(data)
        ti.mode = mode
        ti.uid = ti.gid = 0
        ti.uname = ti.gname = "root"
        ti.mtime = now
        t.addfile(ti, io.BytesIO(data))
    t.close()
    gz_buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=gz_buf, compresslevel=9, mtime=now) as gz:
        gz.write(raw_tar.getvalue())
    return gz_buf.getvalue()


def make_ar(entries):
    out = io.BytesIO()
    out.write(b"!<arch>\n")
    now = str(int(time.time()))
    for name, data in entries:
        hdr = "{:<16}{:<12}{:<6}{:<6}{:<8}{:<10}`\n".format(
            name, now, "0", "0", "100644", str(len(data))
        )
        out.write(hdr.encode("ascii"))
        out.write(data)
        if len(data) % 2:
            out.write(b"\n")
    return out.getvalue()


def main():
    make_plugin_png()
    make_scrollbar_pngs()
    files = collect_files()
    md5 = "".join("%s  %s\n" % (hashlib.md5(d).hexdigest(), a.lstrip("./")) for a, d, _ in files)

    control = (
        "Package: enigma2-plugin-extensions-dmc\n"
        "Version: 3.6\n"
        "Architecture: all\n"
        "Section: multimedia\n"
        "Priority: optional\n"
        "Maintainer: cojo_jr (boxpirates.to)\n"
        "License: Proprietary (Copyright cojo_jr - All Rights Reserved)\n"
        "Homepage: https://www.boxpirates.to\n"
        "Depends: enigma2, python3-core, ffmpeg\n"
        "Recommends: exteplayer3, enigma2-plugin-systemplugins-serviceapp, python3-json, python3-compression, python3-html, python3-xml, python3-urllib3, python3-pillow, python3-twisted-core, python3-twisted-web, python3-cryptography, ca-certificates, gstreamer1.0-plugins-bad-hls, gstreamer1.0-plugins-bad-mpegtsdemux, gstreamer1.0-plugins-bad-faad, gstreamer1.0-plugins-good-souphttpsrc, gstreamer1.0-plugins-good-isomp4, showiframe\n"
        "Description: DMC - DreamMultiMediaCenter v3.6 (OpenATV 7.5 / 8.0 / 8.1)\n"
        " Mediatheken (ARD, ZDF, 3sat, ARTE, ORF, SRF, rbb, SR), YouTube 1080p, Twitch, Pluto/Samsung/Plex EPG, Radio.de, IPTV, Movieplayer & E2iPlayer-Start\n"
    )
    postinst = (
        "#!/bin/sh\n"
        "mkdir -p /etc/enigma2/dmc /etc/enigma2/dmc_yt /tmp/dmc_cache/thumbs /tmp/dmc_cache/yt_thumbs /tmp/dmc_cache/iptv_logos /tmp/dmc_cache/epg\n"
        "rm -rf /etc/enigma2/lineaiptv/epg /etc/enigma2/lineaiptv/logos /data/lineaiptv/epg /data/lineaiptv/logos "
        "/etc/enigma2/dmc/thumbs /etc/enigma2/dmc_yt/thumbs /data/dmc/thumbs /data/dmc_yt/thumbs 2>/dev/null || true\n"
        "chmod -R 755 /usr/lib/enigma2/python/Plugins/Extensions/DMC\n"
        "python3 -m compileall -q /usr/lib/enigma2/python/Plugins/Extensions/DMC >/dev/null 2>&1 || true\n"
        "exit 0\n"
    )
    prerm = (
        "#!/bin/sh\n"
        "find /usr/lib/enigma2/python/Plugins/Extensions/DMC -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true\n"
        "find /usr/lib/enigma2/python/Plugins/Extensions/DMC -name '*.pyc' -delete 2>/dev/null || true\n"
        "find /usr/lib/enigma2/python/Plugins/Extensions/DMC -name '*.pyo' -delete 2>/dev/null || true\n"
        "exit 0\n"
    )
    ctrl_gz = tar_gz([
        ("./control", control.encode("utf-8"), 0o644),
        ("./md5sums", md5.encode("utf-8"), 0o644),
        ("./postinst", postinst.encode("utf-8"), 0o755),
        ("./prerm", prerm.encode("utf-8"), 0o755),
    ])
    data_gz = tar_gz(files)
    ipk = make_ar([
        ("debian-binary", b"2.0\n"),
        ("control.tar.gz", ctrl_gz),
        ("data.tar.gz", data_gz),
    ])
    os.makedirs(os.path.dirname(OUT_IPK), exist_ok=True)
    with io.open(OUT_IPK, "wb") as f:
        f.write(ipk)
    print("OK:", OUT_IPK, len(ipk), "Bytes,", len(files), "Dateien")


if __name__ == "__main__":
    main()
