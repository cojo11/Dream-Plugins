# -*- coding: utf-8 -*-
"""Baut das installierbare DreamOS 2.5 / 2.6 Paket (.deb) für DMC - DreamMultiMediaCenter."""
import hashlib
import io
import lzma
import os
import tarfile
import time
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(BASE, "DMC")
OUT_DEB = r"C:\Users\MyPC\Desktop\DMC\Dreambox\enigma2-plugin-extensions-dmc_3.1_all.deb"
PLUG_DST = "usr/lib/enigma2/python/Plugins/Extensions/DMC"


def make_plugin_png():
    """Erstellt ein klares Shadow-WQHD DMC-Icon (200x120 plugin.png)."""
    w, h = 200, 120
    im = Image.new("RGBA", (w, h), (19, 25, 28, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([0, 0, w - 1, 24], fill=(40, 52, 59, 255))
    dr.rectangle([0, 24, w - 1, 26], fill=(77, 121, 168, 255))
    dr.rectangle([1, 1, w - 2, h - 2], outline=(65, 83, 92, 255), width=2)
    try:
        f_big = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 34)
        f_sub = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 13)
        f_top = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 13)
    except Exception:
        f_big = ImageFont.load_default()
        f_sub = ImageFont.load_default()
        f_top = ImageFont.load_default()
    dr.text((12, 4), "DreamMultiMediaCenter", font=f_top, fill=(229, 178, 67, 255))
    dr.text((14, 34), "DMC", font=f_big, fill=(255, 255, 255, 255))
    dr.text((14, 82), "TV · YT · RADIO · HDD", font=f_sub, fill=(59, 158, 255, 255))
    im.save(os.path.join(SRC_DIR, "plugin.png"), "PNG", optimize=True)


def make_scrollbar_pngs():
    Image.new("RGBA", (6, 48), (51, 153, 204, 255)).save(os.path.join(SRC_DIR, "scroll_blue.png"), "PNG", optimize=True)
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
            arc = ("%s/%s/%s" % (PLUG_DST, rel, fn)).replace("//", "/")
            data = io.open(full, "rb").read()
            if fn.endswith((".py", ".xml", ".txt")):
                data = data.replace(b"\r\n", b"\n")
            out.append((arc, data, 0o644))
    return out


def tar_xz(files):
    buf = io.BytesIO()
    t = tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT)
    dirs_done = set()
    now = int(time.time())
    for arc, data, mode in files:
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
    return lzma.compress(buf.getvalue(), preset=6)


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
    md5 = "".join("%s  %s\n" % (hashlib.md5(d).hexdigest(), a) for a, d, _ in files)

    control = (
        "Package: enigma2-plugin-extensions-dmc\n"
        "Version: 3.1\n"
        "Architecture: all\n"
        "Maintainer: cojo_jr (boxpirates.to)\n"
        "License: Proprietary (Copyright cojo_jr - All Rights Reserved)\n"
        "Homepage: https://www.boxpirates.to\n"
        "Section: extra\n"
        "Priority: optional\n"
        "Depends: enigma2, python-core, ffmpeg, gstreamer1.0-plugins-bad-hls, gstreamer1.0-plugins-bad-mpegtsdemux, gstreamer1.0-plugins-bad-faad, gstreamer1.0-plugins-good-souphttpsrc, gstreamer1.0-plugins-good-isomp4, ca-certificates, python-compression, python-crypt, python-datetime, python-email, python-html, python-imaging, python-io, python-json, python-netclient, python-netserver, python-pyopenssl, python-re, python-subprocess, python-threading, python-twisted-core, python-twisted-web, python-xml, python-zlib\n"
        "Replaces: enigma2-plugin-extensions-lineamediacenter, enigma2-plugin-extensions-dmc-mp, enigma2-plugin-extensions-dmcyt\n"
        "Conflicts: enigma2-plugin-extensions-lineamediacenter, enigma2-plugin-extensions-dmc-mp, enigma2-plugin-extensions-dmcyt\n"
        "Provides: enigma2-plugin-extensions-lineamediacenter, enigma2-plugin-extensions-dmc-mp, enigma2-plugin-extensions-dmcyt\n"
        "Description: DMC - DreamMultiMediaCenter v3.1 (DreamOS 2.5 / 2.6)\n"
        " Mediatheken (ARD, ZDF, 3sat, ARTE, ORF, SRF, rbb, SR), YouTube 1080p, Twitch, Pluto/Samsung/Plex EPG, Radio.de, IPTV & Movieplayer\n"
    )
    postinst = (
        "#!/bin/sh\n"
        "if [ -d /data ]; then\n"
        "  mkdir -p /data/dmc /data/dmc_yt\n"
        "else\n"
        "  mkdir -p /etc/enigma2/dmc /etc/enigma2/dmc_yt\n"
        "fi\n"
        "mkdir -p /tmp/dmc_cache/thumbs /tmp/dmc_cache/yt_thumbs /tmp/dmc_cache/iptv_logos /tmp/dmc_cache/epg\n"
        "rm -rf /data/lineaiptv/epg /etc/enigma2/lineaiptv/epg "
        "/data/lineaiptv/logos /etc/enigma2/lineaiptv/logos "
        "/data/dmc/thumbs /etc/enigma2/dmc/thumbs "
        "/data/dmc_yt/thumbs /etc/enigma2/dmc_yt/thumbs "
        "/data/lineamediacenter /etc/enigma2/lineamediacenter "
        "/usr/lib/enigma2/python/Plugins/Extensions/LineaMediaCenter "
        "/usr/lib/enigma2/python/Plugins/Extensions/DMCYouTube "
        "/usr/lib/enigma2/python/Plugins/Extensions/DMCMediaPortal 2>/dev/null || true\n"
        "chmod -R 755 /usr/lib/enigma2/python/Plugins/Extensions/DMC\n"
        "python -O -m py_compile /usr/lib/enigma2/python/Plugins/Extensions/DMC/*.py /usr/lib/enigma2/python/Plugins/Extensions/DMC/iptv/*.py /usr/lib/enigma2/python/Plugins/Extensions/DMC/yt/*.py >/dev/null 2>&1 || true\n"
        "exit 0\n"
    )
    prerm = (
        "#!/bin/sh\n"
        "rm -f /usr/lib/enigma2/python/Plugins/Extensions/DMC/*.pyc "
        "/usr/lib/enigma2/python/Plugins/Extensions/DMC/*.pyo "
        "/usr/lib/enigma2/python/Plugins/Extensions/DMC/iptv/*.pyc "
        "/usr/lib/enigma2/python/Plugins/Extensions/DMC/iptv/*.pyo "
        "/usr/lib/enigma2/python/Plugins/Extensions/DMC/yt/*.pyc "
        "/usr/lib/enigma2/python/Plugins/Extensions/DMC/yt/*.pyo\n"
        "exit 0\n"
    )
    ctrl_buf = io.BytesIO()
    with tarfile.open(fileobj=ctrl_buf, mode="w:gz", format=tarfile.GNU_FORMAT) as tf:
        for fn, body, mode in (
            ("./control", control.encode("utf-8"), 0o644),
            ("./md5sums", md5.encode("utf-8"), 0o644),
            ("./postinst", postinst.encode("utf-8"), 0o755),
            ("./prerm", prerm.encode("utf-8"), 0o755),
        ):
            ti = tarfile.TarInfo(fn)
            ti.size = len(body)
            ti.mode = mode
            ti.uid = ti.gid = 0
            ti.mtime = int(time.time())
            tf.addfile(ti, io.BytesIO(body))

    data_xz = tar_xz(files)
    deb_bytes = make_ar([
        ("debian-binary", b"2.0\n"),
        ("control.tar.gz", ctrl_buf.getvalue()),
        ("data.tar.xz", data_xz),
    ])
    os.makedirs(os.path.dirname(OUT_DEB), exist_ok=True)
    with open(OUT_DEB, "wb") as f:
        f.write(deb_bytes)
    print("OK:", OUT_DEB, len(deb_bytes), "Bytes,", len(files), "Dateien")


if __name__ == "__main__":
    main()
