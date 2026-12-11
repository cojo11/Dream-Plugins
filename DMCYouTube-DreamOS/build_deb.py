# -*- coding: utf-8 -*-
"""Baut das installierbare DreamOS 2.5 / 2.6 Paket (.deb) für DMC YouTube (Test-Einzelplugin)."""
import hashlib
import io
import lzma
import os
import tarfile
import time
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(BASE, "DMCYouTube")
OUT_DEB = r"C:\Users\MyPC\Desktop 3\LineaIPTV\enigma2-plugin-extensions-dmcyt_1.6_all.deb"
PLUG_DST = "usr/lib/enigma2/python/Plugins/Extensions/DMCYouTube"


def make_plugin_png():
    w, h = 200, 120
    im = Image.new("RGBA", (w, h), (19, 25, 28, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([0, 0, w - 1, 24], fill=(40, 52, 59, 255))
    dr.rectangle([0, 24, w - 1, 26], fill=(229, 57, 53, 255))
    dr.rectangle([1, 1, w - 2, h - 2], outline=(65, 83, 92, 255), width=2)
    try:
        f_big = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 30)
        f_sub = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 13)
        f_top = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 13)
    except Exception:
        f_big = ImageFont.load_default()
        f_sub = ImageFont.load_default()
        f_top = ImageFont.load_default()
    dr.text((12, 4), "DMC · Test-Plugin", font=f_top, fill=(229, 178, 67, 255))
    dr.rounded_rectangle([14, 38, 66, 76], radius=8, fill=(229, 57, 53, 255))
    dr.polygon([(34, 47), (34, 67), (52, 57)], fill=(255, 255, 255, 255))
    dr.text((76, 38), "YouTube", font=f_big, fill=(255, 255, 255, 255))
    dr.text((14, 86), "1080p · LIVE · MP4 DL", font=f_sub, fill=(59, 158, 255, 255))
    im.save(os.path.join(SRC_DIR, "plugin.png"), "PNG", optimize=True)


def make_scrollbar_pngs():
    Image.new("RGBA", (6, 48), (51, 153, 204, 255)).save(os.path.join(SRC_DIR, "scroll_blue.png"), "PNG", optimize=True)
    Image.new("RGBA", (6, 48), (30, 41, 47, 230)).save(os.path.join(SRC_DIR, "scroll_bg.png"), "PNG", optimize=True)


def collect_files():
    out = []
    for root, dirs, files in os.walk(SRC_DIR):
        dirs.sort()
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
        "Package: enigma2-plugin-extensions-dmcyt\n"
        "Version: 1.6\n"
        "Architecture: all\n"
        "Maintainer: DMC Studio <root@localhost>\n"
        "Section: extra\n"
        "Priority: optional\n"
        "Depends: enigma2, python-core, ffmpeg, gstreamer1.0-plugins-bad-hls, gstreamer1.0-plugins-bad-mpegtsdemux, gstreamer1.0-plugins-bad-faad, gstreamer1.0-plugins-good-souphttpsrc, ca-certificates, python-compression, python-crypt, python-html, python-io, python-json, python-netclient, python-netserver, python-pyopenssl, python-re, python-subprocess, python-threading, python-twisted-core, python-xml, python-zlib\n"
        "Description: DMC YouTube Test-Plugin (DreamOS 2.5 / 2.6)\n"
        " Eigenstaendiges YouTube-Plugin (Suche, 1080p H.264/AAC via Range-Proxy, Live & MP4-Download)\n"
    )
    postinst = (
        "#!/bin/sh\n"
        "mkdir -p /data/dmc_yt/thumbs\n"
        "chmod -R 755 /usr/lib/enigma2/python/Plugins/Extensions/DMCYouTube\n"
        "python -O -m py_compile /usr/lib/enigma2/python/Plugins/Extensions/DMCYouTube/*.py >/dev/null 2>&1 || true\n"
        "exit 0\n"
    )
    prerm = "#!/bin/sh\nexit 0\n"
    postrm = (
        "#!/bin/sh\n"
        "if [ \"$1\" = \"remove\" ] || [ \"$1\" = \"purge\" ]; then\n"
        "  rm -rf /usr/lib/enigma2/python/Plugins/Extensions/DMCYouTube\n"
        "fi\n"
        "exit 0\n"
    )

    c_tar = tar_xz([
        ("control", control.encode("utf-8"), 0o644),
        ("md5sums", md5.encode("utf-8"), 0o644),
        ("postinst", postinst.encode("utf-8"), 0o755),
        ("prerm", prerm.encode("utf-8"), 0o755),
        ("postrm", postrm.encode("utf-8"), 0o755),
    ])
    d_tar = tar_xz(files)
    deb = make_ar([
        ("debian-binary", b"2.0\n"),
        ("control.tar.xz", c_tar),
        ("data.tar.xz", d_tar),
    ])
    out_dir = os.path.dirname(OUT_DEB)
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    with io.open(OUT_DEB, "wb") as f:
        f.write(deb)
    print("OK: %s %d Bytes, %d Dateien" % (OUT_DEB, len(deb), len(files)))


if __name__ == "__main__":
    main()
