# -*- coding: utf-8 -*-
"""Baut das optionale Add-on-Paket (.deb) für MediaPortal-Button in DMC (DreamOS 2.5 / 2.6)."""
import hashlib
import io
import lzma
import os
import tarfile
import time

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(BASE, "DMCMP", "mp_bridge.py")
OUT_DEB = r"C:\Users\MyPC\Desktop 3\LineaIPTV\enigma2-plugin-extensions-dmc-mp_1.0_all.deb"
DST_REL = "usr/lib/enigma2/python/Plugins/Extensions/DMC/mp_bridge.py"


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
    data = io.open(SRC, "rb").read().replace(b"\r\n", b"\n")
    files = [(DST_REL, data, 0o644)]
    md5 = "".join("%s  %s\n" % (hashlib.md5(d).hexdigest(), a) for a, d, _ in files)

    control = (
        "Package: enigma2-plugin-extensions-dmc-mp\n"
        "Version: 1.0\n"
        "Architecture: all\n"
        "Maintainer: DMC Studio <root@localhost>\n"
        "Section: extra\n"
        "Priority: optional\n"
        "Depends: enigma2-plugin-extensions-dmc (>= 2.3), enigma2-plugin-extensions-mediaportal\n"
        "Description: Optionaler MediaPortal-Button fuer DMC - DreamMultiMediaCenter\n"
        " Fuegt den Menuepunkt MediaPortal als optionalen Schnellstart-Button in DMC ein\n"
    )
    postinst = (
        "#!/bin/sh\n"
        "python -O -m py_compile /usr/lib/enigma2/python/Plugins/Extensions/DMC/mp_bridge.py >/dev/null 2>&1 || true\n"
        "exit 0\n"
    )
    prerm = (
        "#!/bin/sh\n"
        "rm -f /usr/lib/enigma2/python/Plugins/Extensions/DMC/mp_bridge.pyc "
        "/usr/lib/enigma2/python/Plugins/Extensions/DMC/mp_bridge.pyo\n"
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

    deb_bytes = make_ar([
        ("debian-binary", b"2.0\n"),
        ("control.tar.gz", ctrl_buf.getvalue()),
        ("data.tar.xz", tar_xz(files)),
    ])
    os.makedirs(os.path.dirname(OUT_DEB), exist_ok=True)
    with open(OUT_DEB, "wb") as f:
        f.write(deb_bytes)
    print("OK:", OUT_DEB, len(deb_bytes), "Bytes")


if __name__ == "__main__":
    main()
