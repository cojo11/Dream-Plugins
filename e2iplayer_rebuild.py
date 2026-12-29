# -*- coding: utf-8 -*-
"""e2iplayer_rebuild.py - prueft oe-mirrors/e2iplayer-zadmario, baut bei neuer Version
das vollstaendige native Python-2.7-Komplettpaket (inkl. Uebernahme aller vorkompilierten
arm64-Binaries/C-Module aus dem bestehenden R2-Paket, WQHD-Fixes, DreamOS-ALSA-Release,
0-Popup-Vorkonfiguration und dreamos_update_hook.sh) und laedt es nach R2 unter dmc/extensions/.

  python e2iplayer_rebuild.py --dry-run     nur Versionen vergleichen
  python e2iplayer_rebuild.py --run         bauen + hochladen
  python e2iplayer_rebuild.py --run --force auch bei gleicher Version neu bauen

Abbruch (Exit 1) ohne Upload, wenn die arm64-Binaries oder eine kritische Fix-Stelle fehlen.
R2-Zugang: Umgebung R2_ACCOUNT, R2_BUCKET, R2_KEY, R2_SECRET (oder r2_secret.txt).
"""
import argparse
import datetime
import email.utils
import gzip
import hashlib
import io
import lzma
import os
import re
import sys
import tarfile
import urllib.request
import boto3
from botocore.config import Config

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "oe-mirrors/e2iplayer-zadmario"
PKG = "enigma2-plugin-extensions-e2iplayer"
PLUG = "usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer"
MTIME = 1766400000
MAX_FILES = 15000

CARRY_SYSTEM_FILES = (
    "usr/bin/duk",
    "usr/bin/qjs",
    "usr/bin/hlsdl",
    "usr/bin/cmdwrap",
    "usr/bin/lsdir",
    "usr/bin/f4mdump",
    "usr/bin/e2ipow",
    "usr/bin/uchardet",
    "usr/bin/curl-impersonate",
    "usr/lib/exteplayer3png.so",
)

CARRY_PLUGIN_FILES = (
    "bin/aarch64/platformtester",
    "bin/duk",
    "bin/hlsdl",
    "bin/cmdwrap",
    "bin/lsdir",
    "bin/f4mdump",
    "libs/iptvsubparser/_subparser.so",
    "libs/e2ipycurl/pycurl.so",
    "iptvupdate/custom/dreamos_update_hook.sh",
    "plugin.pe2i",
)


def get(url):
    rq = urllib.request.Request(url, headers={"User-Agent": "dmc-feed"})
    return urllib.request.urlopen(rq, timeout=180).read()


def s3client():
    w = {k: os.environ.get(k, "").strip() for k in ("R2_ACCOUNT", "R2_BUCKET", "R2_KEY", "R2_SECRET")}
    sec = os.path.join(HERE, "r2_secret.txt")
    if not all(w.values()) and os.path.isfile(sec):
        for ln in io.open(sec, encoding="utf-8"):
            if "=" in ln:
                k, v = ln.strip().split("=", 1)
                if not w.get(k.strip()):
                    w[k.strip()] = v.strip()
    if not all(w.values()):
        sys.exit("R2-Zugang fehlt")
    return boto3.client(
        "s3",
        endpoint_url="https://%s.r2.cloudflarestorage.com" % w["R2_ACCOUNT"],
        aws_access_key_id=w["R2_KEY"],
        aws_secret_access_key=w["R2_SECRET"],
        config=Config(signature_version="s3v4"),
        region_name="auto",
    ), w["R2_BUCKET"]


def vkey(v):
    return [int(x) for x in re.findall(r"\d+", v)]


def ar_members(deb_bytes):
    if deb_bytes[:8] != b"!<arch>\n":
        raise RuntimeError("Referenz-.deb ist kein ar-Archiv")
    off, out = 8, []
    while off + 60 <= len(deb_bytes):
        hdr = deb_bytes[off:off + 60]
        off += 60
        nm = hdr[:16].decode("ascii", "replace").strip().rstrip("/")
        sz = int(hdr[48:58].decode("ascii").strip())
        out.append((nm, deb_bytes[off:off + sz]))
        off += sz + (sz & 1)
    return out


def extract_carry_binaries_from_r2(s3, B, pk_txt):
    """Liest das aktuelle vollstaendige E2iPlayer-.deb aus R2 und extrahiert alle arm64-Binaries/.so + Update-Hook."""
    m = re.search(r"Package: %s\n[\s\S]*?Filename: \./(extensions/[^\s\n]+)" % re.escape(PKG), pk_txt)
    if not m:
        raise RuntimeError("Kein bestehendes %s Paket in dmc/Packages gefunden (arm64-Binaries koennen nicht uebernommen werden)" % PKG)
    r2_key = "dmc/" + m.group(1)
    print("Lade arm64-Binaries aus Referenzpaket R2:%s ..." % r2_key)
    ref_deb = s3.get_object(Bucket=B, Key=r2_key)["Body"].read()
    data_raw = None
    for nm, body in ar_members(ref_deb):
        if nm.startswith("data.tar"):
            if nm.endswith(".gz"):
                data_raw = gzip.decompress(body)
            elif nm.endswith(".xz"):
                data_raw = lzma.decompress(body)
            else:
                data_raw = body
            break
    if not data_raw:
        raise RuntimeError("Kein data.tar im Referenzpaket")

    sys_map = {}
    plug_map = {}
    want_sys = set(CARRY_SYSTEM_FILES)
    want_plug = {PLUG + "/" + p: p for p in CARRY_PLUGIN_FILES}
    with tarfile.open(fileobj=io.BytesIO(data_raw), mode="r:") as tf:
        for ti in tf.getmembers():
            if not ti.isfile():
                continue
            p = ti.name.lstrip("./")
            if p in want_sys:
                sys_map[p] = (tf.extractfile(ti).read(), ti.mode or 0o755)
            elif p in want_plug:
                rel = want_plug[p]
                plug_map[rel] = (tf.extractfile(ti).read(), ti.mode or (0o644 if rel == "plugin.pe2i" else 0o755))

    missing_sys = [p for p in CARRY_SYSTEM_FILES if p not in sys_map]
    missing_plug = [p for p in CARRY_PLUGIN_FILES if p not in plug_map]
    if missing_sys or missing_plug:
        raise RuntimeError("Fehlende arm64-Dateien im Referenzpaket: sys=%s plug=%s" % (missing_sys, missing_plug))
    return sys_map, plug_map


def patch_text(txt, rel_path, replacements, required=True):
    for old, new in replacements:
        if old not in txt:
            if required:
                raise RuntimeError("Patch-Stelle fehlt in %s: %r" % (rel_path, old[:80]))
            continue
        txt = txt.replace(old, new, 1)
    return txt


ALSA_RELEASE_SNIPPET = """        try:
            from enigma import eAlsaOutput
            for _port in (eAlsaOutput.HDMI, eAlsaOutput.SPDIF):
                try:
                    _ao = eAlsaOutput.getInstance(_port)
                    if _ao is not None:
                        try:
                            if _ao.running():
                                _ao.stop()
                        except Exception:
                            pass
                        _ao.close()
                except Exception:
                    pass
        except Exception:
            pass
        self.console = eConsoleAppContainer()"""


def apply_dreamos_patches(rel, txt):
    if rel == "plugin.py":
        txt = patch_text(txt, rel, [
            ('    if screenwidth and screenwidth == 1920:', '    if screenwidth and screenwidth >= 1920:'),
            ('    if menuid == "system":', '    if menuid in ("system", "system_selection"):'),
            (
                '    wgetpath = IsExecutable(config.plugins.iptvplayer.wgetpath.value)\n'
                '    rtmpdumppath = IsExecutable(config.plugins.iptvplayer.rtmpdumppath.value)\n'
                '    f4mdumppath = IsExecutable(config.plugins.iptvplayer.f4mdumppath.value)\n'
                '    platform = config.plugins.iptvplayer.plarform.value\n'
                '    lsdirpath = IsExecutable(GetLsdirPath())',
                '    if config.plugins.iptvplayer.plarform.value in ["auto", "unknown", "armv7"] and os.uname()[4].startswith("aarch64"):\n'
                '        config.plugins.iptvplayer.plarform.value = "aarch64"\n'
                '        config.plugins.iptvplayer.plarform.save()\n'
                '    if not IsExecutable(config.plugins.iptvplayer.wgetpath.value) and IsExecutable("/usr/bin/wget"):\n'
                '        config.plugins.iptvplayer.wgetpath.value = "/usr/bin/wget"\n'
                '        config.plugins.iptvplayer.wgetpath.save()\n'
                '    wgetpath = IsExecutable(config.plugins.iptvplayer.wgetpath.value)\n'
                '    rtmpdumppath = IsExecutable(config.plugins.iptvplayer.rtmpdumppath.value)\n'
                '    f4mdumppath = IsExecutable(config.plugins.iptvplayer.f4mdumppath.value)\n'
                '    platform = config.plugins.iptvplayer.plarform.value\n'
                '    lsdirpath = IsExecutable(GetLsdirPath())\n'
                '    if platform == "aarch64" and wgetpath and rtmpdumppath and f4mdumppath and lsdirpath and config.plugins.iptvplayer.setupversion.value != SETUP_VERSION:\n'
                '        config.plugins.iptvplayer.setupversion.value = SETUP_VERSION\n'
                '        config.plugins.iptvplayer.setupversion.save()',
            ),
        ])
    elif rel == "setup/iptvsetupimpl.py":
        txt = patch_text(txt, rel, [
            ('        self.supportedPlatforms = ["sh4", "mipsel", "i686", "armv7", "armv5t"]',
             '        self.supportedPlatforms = ["aarch64", "armv7", "mipsel", "sh4", "i686", "armv5t"]'),
            ("        self.wgetVersion = '1.19.2'", "        self.wgetVersion = '1.19.1'"),
            ('        self.setInfo(_("Detection of the platform."), _("Plugin can be run on one of the following platforms: sh4, mipsel, i686, armv7, armv5t."))',
             '        self.setInfo(_("Detection of the platform."), _("Plugin can be run on one of the following platforms: aarch64, armv7, mipsel, sh4, i686, armv5t."))'),
        ])
    elif rel == "components/iptvconfigmenu.py":
        txt = patch_text(txt, rel, [
            ('from Plugins.Extensions.IPTVPlayer.setup.iptvsetupwidget import IPTVSetupMainWidget',
             'from Plugins.Extensions.IPTVPlayer.setup.iptvsetupwidget import IPTVSetupMainWidget\n'
             'from Plugins.Extensions.IPTVPlayer.setup.iptvsetupimpl import SETUP_VERSION'),
            ('config.plugins.iptvplayer.plarform = ConfigSelection(default="auto", choices=[("auto", "auto"), ("mipsel", _("mipsel")), ("sh4", _("sh4")), ("i686", _("i686")), ("armv7", _("armv7")), ("armv5t", _("armv5t")), ("unknown", _("unknown"))])',
             'config.plugins.iptvplayer.plarform = ConfigSelection(default="aarch64", choices=[("auto", "auto"), ("aarch64", "aarch64"), ("mipsel", _("mipsel")), ("sh4", _("sh4")), ("i686", _("i686")), ("armv7", _("armv7")), ("armv5t", _("armv5t")), ("unknown", _("unknown"))])'),
            ('config.plugins.iptvplayer.exteplayer3path = ConfigText(default=defaultToolPath("exteplayer3"), fixed_size=False)\n'
             'config.plugins.iptvplayer.gstplayerpath = ConfigText(default="", fixed_size=False)\n'
             'config.plugins.iptvplayer.wgetpath = ConfigText(default="", fixed_size=False)\n'
             'config.plugins.iptvplayer.hlsdlpath = ConfigText(default="", fixed_size=False)\n'
             'config.plugins.iptvplayer.cmdwrappath = ConfigText(default="", fixed_size=False)\n'
             'config.plugins.iptvplayer.dukpath = ConfigText(default="", fixed_size=False)\n'
             'config.plugins.iptvplayer.rtmpdumppath = ConfigText(default="", fixed_size=False)\n'
             'config.plugins.iptvplayer.f4mdumppath = ConfigText(default="", fixed_size=False)\n'
             'config.plugins.iptvplayer.uchardetpath = ConfigText(default="", fixed_size=False)',
             'config.plugins.iptvplayer.exteplayer3path = ConfigText(default="/usr/bin/exteplayer3", fixed_size=False)\n'
             'config.plugins.iptvplayer.gstplayerpath = ConfigText(default="/usr/bin/gstplayer", fixed_size=False)\n'
             'config.plugins.iptvplayer.wgetpath = ConfigText(default="/usr/bin/wget", fixed_size=False)\n'
             'config.plugins.iptvplayer.hlsdlpath = ConfigText(default="/usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer/bin/hlsdl", fixed_size=False)\n'
             'config.plugins.iptvplayer.cmdwrappath = ConfigText(default="/usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer/bin/cmdwrap", fixed_size=False)\n'
             'config.plugins.iptvplayer.dukpath = ConfigText(default="/usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer/bin/duk", fixed_size=False)\n'
             'config.plugins.iptvplayer.rtmpdumppath = ConfigText(default="/usr/bin/rtmpdump", fixed_size=False)\n'
             'config.plugins.iptvplayer.f4mdumppath = ConfigText(default="/usr/bin/f4mdump", fixed_size=False)\n'
             'config.plugins.iptvplayer.uchardetpath = ConfigText(default="/usr/bin/uchardet", fixed_size=False)'),
            ('config.plugins.iptvplayer.setupversion = ConfigText(default="", fixed_size=False)',
             'config.plugins.iptvplayer.setupversion = ConfigText(default=SETUP_VERSION, fixed_size=False)'),
            ('#armv7\n'
             'config.plugins.iptvplayer.defaultARMV7MoviePlayer0 = ConfigSelection(default="auto", choices=[ConfigPlayer("auto"), ConfigPlayer("mini"), ConfigPlayer("standard"), ConfigPlayer(\'extgstplayer\'), ConfigPlayer(\'exteplayer\')])\n'
             'config.plugins.iptvplayer.alternativeARMV7MoviePlayer0 = ConfigSelection(default="auto", choices=[ConfigPlayer("auto"), ConfigPlayer("mini"), ConfigPlayer("standard"), ConfigPlayer(\'extgstplayer\'), ConfigPlayer(\'exteplayer\')])',
             '#armv7 / aarch64\n'
             'config.plugins.iptvplayer.defaultARMV7MoviePlayer0 = ConfigSelection(default="exteplayer", choices=[ConfigPlayer("auto"), ConfigPlayer("mini"), ConfigPlayer("standard"), ConfigPlayer(\'extgstplayer\'), ConfigPlayer(\'exteplayer\')])\n'
             'config.plugins.iptvplayer.alternativeARMV7MoviePlayer0 = ConfigSelection(default="extgstplayer", choices=[ConfigPlayer("auto"), ConfigPlayer("mini"), ConfigPlayer("standard"), ConfigPlayer(\'extgstplayer\'), ConfigPlayer(\'exteplayer\')])'),
            ('#armv7\n'
             'config.plugins.iptvplayer.defaultARMV7MoviePlayer = ConfigSelection(default="auto", choices=[ConfigPlayer("auto"), ConfigPlayer("mini"), ConfigPlayer("standard"), ConfigPlayer(\'extgstplayer\'), ConfigPlayer(\'exteplayer\')])\n'
             'config.plugins.iptvplayer.alternativeARMV7MoviePlayer = ConfigSelection(default="auto", choices=[ConfigPlayer("auto"), ConfigPlayer("mini"), ConfigPlayer("standard"), ConfigPlayer(\'extgstplayer\'), ConfigPlayer(\'exteplayer\')])',
             '#armv7 / aarch64\n'
             'config.plugins.iptvplayer.defaultARMV7MoviePlayer = ConfigSelection(default="exteplayer", choices=[ConfigPlayer("auto"), ConfigPlayer("mini"), ConfigPlayer("standard"), ConfigPlayer(\'extgstplayer\'), ConfigPlayer(\'exteplayer\')])\n'
             'config.plugins.iptvplayer.alternativeARMV7MoviePlayer = ConfigSelection(default="extgstplayer", choices=[ConfigPlayer("auto"), ConfigPlayer("mini"), ConfigPlayer("standard"), ConfigPlayer(\'extgstplayer\'), ConfigPlayer(\'exteplayer\')])'),
            ('config.plugins.iptvplayer.usepycurl = ConfigYesNo(default=False)',
             'config.plugins.iptvplayer.usepycurl = ConfigYesNo(default=True)'),
            ("            elif 'armv7' == config.plugins.iptvplayer.plarform.value:",
             "            elif config.plugins.iptvplayer.plarform.value in ('armv7', 'aarch64'):"),
            ("        elif 'armv7' == config.plugins.iptvplayer.plarform.value:",
             "        elif config.plugins.iptvplayer.plarform.value in ('armv7', 'aarch64'):"),
            ("    if config.plugins.iptvplayer.plarform.value in ['sh4', 'mipsel', 'armv7', 'armv5t'] and IsExecutable(config.plugins.iptvplayer.exteplayer3path.value):",
             "    if config.plugins.iptvplayer.plarform.value in ['sh4', 'mipsel', 'armv7', 'armv5t', 'aarch64'] and IsExecutable(config.plugins.iptvplayer.exteplayer3path.value):"),
            ("    elif 'armv7' == config.plugins.iptvplayer.plarform.value:",
             "    elif config.plugins.iptvplayer.plarform.value in ('armv7', 'aarch64'):"),
        ])
    elif rel == "components/configextmovieplayer.py":
        txt = patch_text(txt, rel, [
            ('config.plugins.iptvplayer.dts_software_decode = ConfigYesNo(default=False)',
             'config.plugins.iptvplayer.dts_software_decode = ConfigYesNo(default=True)'),
            ("            if config.plugins.iptvplayer.plarform.value in ['sh4', 'mipsel', 'armv7', 'armv5t', 'i686']:",
             "            if config.plugins.iptvplayer.plarform.value in ['sh4', 'mipsel', 'armv7', 'armv5t', 'i686', 'aarch64']:"),
        ])
    elif rel == "components/iptvextmovieplayer.py":
        txt = patch_text(txt, rel, [
            ("            if config.plugins.iptvplayer.plarform.value in ('sh4', 'mipsel', 'armv7', 'armv5t'):",
             "            if config.plugins.iptvplayer.plarform.value in ('sh4', 'mipsel', 'armv7', 'armv5t', 'aarch64'):"),
            ("            elif config.plugins.iptvplayer.plarform.value in ('sh4', 'mipsel', 'armv7', 'armv5t'):",
             "            elif config.plugins.iptvplayer.plarform.value in ('sh4', 'mipsel', 'armv7', 'armv5t', 'aarch64'):"),
            ("            if config.plugins.iptvplayer.plarform.value in ('sh4', 'mipsel', 'armv7', 'armv5t'):\n                subtitleTrackIdx",
             "            if config.plugins.iptvplayer.plarform.value in ('sh4', 'mipsel', 'armv7', 'armv5t', 'aarch64'):\n                subtitleTrackIdx"),
            ("        self.console = eConsoleAppContainer()", ALSA_RELEASE_SNIPPET),
            ("clockFontSize = 30 if getDesktop(0).size().width() == 1920 else 24",
             "clockFontSize = 30 if getDesktop(0).size().width() >= 1920 else 24"),
        ])
    elif rel == "tools/iptvtools.py":
        txt = patch_text(txt, rel, [
            ("    if '/duk' not in cmd and config.plugins.iptvplayer.plarform.value in ('mipsel', 'armv7', 'armv5t'):",
             "    if '/duk' not in cmd and config.plugins.iptvplayer.plarform.value in ('mipsel', 'armv7', 'armv5t', 'aarch64'):"),
        ])
    elif rel == "iptvdm/wgetdownloader.py":
        txt = patch_text(txt, rel, [
            ("self.console.execute(E2PrioFix(cmd))", "self.console.execute(str(E2PrioFix(cmd)))"),
            ("self.console.execute(E2PrioFix(self.downloadCmd))", "self.console.execute(str(E2PrioFix(self.downloadCmd)))"),
            ("self.console.execute(E2PrioFix(self.downloadCmd))", "self.console.execute(str(E2PrioFix(self.downloadCmd)))"),
        ], required=False)
    elif rel == "components/cover.py":
        txt = patch_text(txt, rel, [
            ("class Cover3(Pixmap):\n    def __init__(self):\n        Pixmap.__init__(self)\n        self.visible = True",
             "class Cover3(Pixmap):\n    def __init__(self):\n        Pixmap.__init__(self)\n        self.visible = True\n\n"
             "    def postWidgetCreate(self, instance):\n        Pixmap.postWidgetCreate(self, instance)\n"
             "        try:\n            from enigma import ePixmap\n            instance.setScale(getattr(ePixmap, 'SCALE_TYPE_ASPECT', 1))\n"
             "        except Exception:\n            pass"),
        ])
    elif rel == "components/playerselector.py":
        txt = patch_text(txt, rel, [
            ('        x = self.pageItemStartX + self.currPage * self.pageItemSize\n'
             '        y = self.pageItemStartY\n'
             '        self["page_marker"].instance.move(ePoint(int(x), y))',
             '        aw = getattr(self, "additionalWidgets", None) or []\n'
             '        if self.numOfPages > 0 and len(aw) >= self.numOfPages and getattr(aw[-self.numOfPages + self.currPage], "instance", None) is not None:\n'
             '            dpos = aw[-self.numOfPages + self.currPage].instance.position()\n'
             '            x, y = dpos.x(), dpos.y()\n'
             '        else:\n'
             '            step = self["page_marker"].instance.size().width() if self["page_marker"].instance is not None else self.pageItemSize\n'
             '            x = self.pageItemStartX + self.currPage * step\n'
             '            y = self.pageItemStartY\n'
             '        self["page_marker"].instance.move(ePoint(int(x), int(y)))'),
            ('        # calculate position of image\n'
             '        imgPosX = self.offsetCoverX + (self.iconSize + self.disWidth) * self.dispX\n'
             '        imgPosY = self.offsetCoverY + (self.iconSize + self.disHeight) * self.dispY\n'
             '        # calculate postion of marker for current image\n'
             '        x = int(imgPosX - (self.markerWidth - self.iconSize) / 2)\n'
             '        y = int(imgPosY - (self.markerHeight - self.iconSize) / 2)\n'
             '        self["marker"].instance.move(ePoint(x, y))',
             '        cover = self["cover_%s%s" % (self.dispX + 1, self.dispY + 1)]\n'
             '        if cover.instance is not None and self["marker"].instance is not None:\n'
             '            cpos = cover.instance.position()\n'
             '            csize = cover.instance.size()\n'
             '            msize = self["marker"].instance.size()\n'
             '            x = int(cpos.x() - (msize.width() - csize.width()) // 2)\n'
             '            y = int(cpos.y() - (msize.height() - csize.height()) // 2)\n'
             '        else:\n'
             '            imgPosX = self.offsetCoverX + (self.iconSize + self.disWidth) * self.dispX\n'
             '            imgPosY = self.offsetCoverY + (self.iconSize + self.disHeight) * self.dispY\n'
             '            x = int(imgPosX - (self.markerWidth - self.iconSize) / 2)\n'
             '            y = int(imgPosY - (self.markerHeight - self.iconSize) / 2)\n'
             '        self["marker"].instance.move(ePoint(x, y))'),
        ])
    elif rel == "components/iptvarticlerichvisualizer.py":
        txt = patch_text(txt, rel, [
            ('            x = int(self.richDesc[\'page_item_start_x\'] + page * self.richDesc[\'page_item_size\'])\n'
             '            y = int(self.richDesc[\'page_item_start_y\'])\n'
             '            self["page_marker"].instance.move(ePoint(x, y))',
             '            aw = getattr(self, "additionalWidgets", None) or []\n'
             '            pcnt = self.richDesc.get(\'pages_count\', 0)\n'
             '            if pcnt > 0 and len(aw) >= pcnt and getattr(aw[-pcnt + page], "instance", None) is not None:\n'
             '                dpos = aw[-pcnt + page].instance.position()\n'
             '                x, y = int(dpos.x()), int(dpos.y())\n'
             '            else:\n'
             '                step = self["page_marker"].getWidth() if self["page_marker"].instance is not None else self.richDesc[\'page_item_size\']\n'
             '                x = int(self["page_marker"].getPosition()[0] if page == 0 else (self.richDesc[\'page_item_start_x\'] + page * step))\n'
             '                y = int(self["page_marker"].getPosition()[1] if self["page_marker"].instance is not None else self.richDesc[\'page_item_start_y\'])\n'
             '            self["page_marker"].instance.move(ePoint(x, y))'),
        ], required=False)
    elif rel == "components/recaptcha_v2widget.py":
        txt = patch_text(txt, rel, [
            ('        # calculate position of image\n'
             '        x = int(self.offsetCoverX + self.markerWidth * self.currX)\n'
             '        y = int(self.offsetCoverY + self.markerHeight * self.currY)\n'
             '        self["marker"].instance.move(ePoint(x, y))',
             '        cover = self.get("cover_%s%s" % (self.currX, self.currY))\n'
             '        if cover is not None and cover.instance is not None:\n'
             '            x, y = cover.getPosition()\n'
             '        else:\n'
             '            x = int(self.offsetCoverX + self.markerWidth * self.currX)\n'
             '            y = int(self.offsetCoverY + self.markerHeight * self.currY)\n'
             '        self["marker"].instance.move(ePoint(int(x), int(y)))'),
        ], required=False)
    elif rel == "components/iptvlist.py":
        txt = patch_text(txt, rel, [
            ('            if self.screenwidth and self.screenwidth == 1920:\n'
             '                self.font = ("Regular", 28, 40, 0)\n'
             '            else:\n'
             '                self.font = ("Regular", 18, 35, 0)',
             '            if self.screenwidth and self.screenwidth >= 2560:\n'
             '                self.font = ("Regular", 37, 54, 0)\n'
             '            elif self.screenwidth and self.screenwidth >= 1920:\n'
             '                self.font = ("Regular", 28, 40, 0)\n'
             '            else:\n'
             '                self.font = ("Regular", 18, 35, 0)\n'
             '        self.ICON_Y = max(1, (self.font[2] - self.ICON_H) // 2)\n'
             '        self.BADGE_Y = self.ICON_Y + (self.ICON_H - self.BADGE_H) // 2'),
        ])
    elif rel in ("components/configbase.py", "components/iptvdirbrowser.py",
                 "components/iptvsubdownloader.py", "components/iptvplayerwidget.py"):
        txt = txt.replace("screenwidth == 1920:", "screenwidth >= 1920:")
    elif rel == "skins/halidri1080p1/playlist.xml":
        txt = txt.replace('icons/line2.png" transparent="1"/>', 'icons/line2.png" scale="stretch" transparent="1"/>')
    return txt


def build(s3, B, ver, pk):
    debver = ".".join(str(int(x)) for x in re.findall(r"\d+", ver)) + "-r1"
    sys_map, plug_map = extract_carry_binaries_from_r2(s3, B, pk)

    print("Lade Quelle von %s ..." % REPO)
    src = tarfile.open(fileobj=io.BytesIO(get("https://github.com/%s/archive/refs/heads/master.tar.gz" % REPO)), mode="r:gz")
    files = []
    for m in src:
        parts = m.name.split("/", 1)
        if len(parts) < 2 or not (parts[1] == "IPTVPlayer" or parts[1].startswith("IPTVPlayer/")):
            continue
        rel = parts[1][len("IPTVPlayer"):].lstrip("/")
        if rel.startswith("bin/") or (rel.startswith("locale/") and rel.endswith(".po")):
            continue
        if m.isdir():
            files.append((rel, None, 0o755))
        elif m.isfile():
            files.append((rel, src.extractfile(m).read(), 0o755 if (m.mode & 0o111) else 0o644))
    if len(files) > MAX_FILES or len(files) < 500:
        raise RuntimeError("Dateizahl unplausibel: %d" % len(files))

    out = []
    seen_rel = set()
    for rel, d, mo in files:
        if d is not None and rel.endswith((".py", ".xml")):
            d = apply_dreamos_patches(rel, d.decode("utf-8").replace("\r\n", "\n")).encode("utf-8")
        out.append((rel, d, mo))
        seen_rel.add(rel)

    for d_rel in ("bin", "bin/aarch64", "libs/iptvsubparser", "libs/e2ipycurl", "iptvupdate/custom"):
        if d_rel not in seen_rel:
            out.append((d_rel, None, 0o755))
            seen_rel.add(d_rel)
    for rel, (raw, mo) in sorted(plug_map.items()):
        out = [o for o in out if o[0] != rel]
        out.append((rel, raw, mo))

    buf = io.BytesIO()
    tf = tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT)
    md5 = []
    installed_kb = 0
    seen_dirs = set()

    def add_dir(dpath):
        if dpath in seen_dirs:
            return
        seen_dirs.add(dpath)
        ti = tarfile.TarInfo("./" + dpath if dpath != "." else ".")
        ti.type = tarfile.DIRTYPE
        ti.mode = 0o755
        ti.mtime = MTIME
        ti.uname = ti.gname = "root"
        tf.addfile(ti)

    def add_entry(name, d, mo):
        nonlocal installed_kb
        if d is None:
            add_dir(name)
            return
        parent = os.path.dirname(name)
        if parent:
            parts_p = parent.split("/")
            for i in range(1, len(parts_p) + 1):
                add_dir("/".join(parts_p[:i]))
        ti = tarfile.TarInfo("./" + name)
        ti.mtime = MTIME
        ti.uname = ti.gname = "root"
        ti.size = len(d)
        ti.mode = mo
        installed_kb += (len(d) + 1023) // 1024
        md5.append("%s  %s" % (hashlib.md5(d).hexdigest(), name))
        tf.addfile(ti, io.BytesIO(d))

    add_dir(".")
    for sys_p, (raw, mo) in sorted(sys_map.items()):
        add_entry(sys_p, raw, mo)
    for rel, d, mo in out:
        add_entry(PLUG + ("/" + rel if rel else ""), d, mo)
    tf.close()
    data_gz = gzip.compress(buf.getvalue(), 6, mtime=0)

    ctl = (
        "Package: %s\n"
        "Version: %s\n"
        "Architecture: arm64\n"
        "Section: extra\n"
        "Priority: optional\n"
        "Maintainer: DMC\n"
        "Installed-Size: %d\n"
        "Depends: enigma2 (>= 4.5.1r11-r0.0), wget, curl, rtmpdump, python-html, python-json, python-sqlite3, ca-certificates\n"
        "Recommends: enigma2-plugin-extensions-exteplayer3-serviceapp | exteplayer3\n"
        "Provides: enigma2-plugin-extensions-iptvplayer, enigma2-plugin-extensions-e2iplayer-dreamos, enigma2-plugin-extensions-e2iplayer-deps\n"
        "Replaces: enigma2-plugin-extensions-iptvplayer, enigma2-plugin-extensions-e2iplayer-dreamos, enigma2-plugin-extensions-e2iplayer-deps, uchardet\n"
        "Homepage: https://github.com/oe-mirrors/e2iplayer-zadmario\n"
        "Description: E2iPlayer (Nativ Python 2.7 Komplettpaket inkl. PycURL TLS 1.3, QuickJS, Duktape & Curl-Impersonate) fuer DreamOS 2.6 & AIO\n"
        " Vollstaendiges 1:1 Python-2.7-Komplettpaket fuer Dreambox One & Two (DreamOS 2.6 & AIO, ohne Py3-Emulator).\n"
        " Alle arm64-Abhaengigkeiten vorab integriert & konfiguriert (0 Start-Abfragen) + Online-Update-Hook + WQHD-Support.\n"
        % (PKG, debver, installed_kb)
    )

    postinst_raw = open(os.path.join(HERE, "e2iplayer_postinst"), "rb").read().replace(b"\r\n", b"\n")
    prerm_raw = (
        b"#!/bin/sh\n"
        b"PDIR=\"/usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer\"\n"
        b"find \"$PDIR\" \\( -name \"*.pyc\" -o -name \"*.pyo\" \\) -delete 2>/dev/null || true\n"
        b"exit 0\n"
    )

    cb = io.BytesIO()
    c = tarfile.open(fileobj=cb, mode="w", format=tarfile.GNU_FORMAT)
    for n, d, mo in (
        ("control", ctl.encode("utf-8"), 0o644),
        ("postinst", postinst_raw, 0o755),
        ("prerm", prerm_raw, 0o755),
        ("md5sums", ("\n".join(md5) + "\n").encode("utf-8"), 0o644),
    ):
        t = tarfile.TarInfo("./" + n)
        t.size = len(d)
        t.mode = mo
        t.mtime = MTIME
        t.uname = t.gname = "root"
        c.addfile(t, io.BytesIO(d))
    c.close()
    ctrl_gz = gzip.compress(cb.getvalue(), 9, mtime=0)

    name = "%s_%s_arm64.deb" % (PKG, debver)
    deb_buf = io.BytesIO()
    deb_buf.write(b"!<arch>\n")
    for n, d in (("debian-binary", b"2.0\n"), ("control.tar.gz", ctrl_gz), ("data.tar.gz", data_gz)):
        deb_buf.write(("%-16s%-12s%-6s%-6s%-8s%-10s" % (n, str(MTIME), "0", "0", "100644", len(d))).encode("ascii") + b"`\n" + d + (b"\n" if len(d) % 2 else b""))
    deb = deb_buf.getvalue()
    open(os.path.join(HERE, name), "wb").write(deb)
    print("Gebaut:", name, len(deb), "Bytes,", len(md5), "Dateien, Installed-Size:", installed_kb, "KiB")

    if os.environ.get("E2I_NO_UPLOAD"):
        print("E2I_NO_UPLOAD gesetzt: kein Upload")
        return 0

    for f in ("Packages", "Packages.gz", "Release"):
        s3.copy_object(Bucket=B, Key="tmp/backup-vor-e2iplayer/" + f, CopySource={"Bucket": B, "Key": "dmc/" + f})
    s3.put_object(Bucket=B, Key="dmc/extensions/" + name, Body=deb, ContentType="application/vnd.debian.binary-package")

    blocks = [b.strip() for b in pk.replace("\r\n", "\n").split("\n\n") if b.strip() and not b.strip().startswith("Package: " + PKG + "\n")]
    stanza_lines = []
    ins = False
    for ln in ctl.rstrip("\n").splitlines():
        if ln.startswith("Description:") and not ins:
            stanza_lines += [
                "Filename: ./extensions/%s" % name,
                "Size: %d" % len(deb),
                "MD5sum: %s" % hashlib.md5(deb).hexdigest(),
                "SHA1: %s" % hashlib.sha1(deb).hexdigest(),
                "SHA256: %s" % hashlib.sha256(deb).hexdigest(),
            ]
            ins = True
        stanza_lines.append(ln)
    blocks.append("\n".join(stanza_lines))
    blocks.sort(key=lambda b: b.splitlines()[0])

    new = ("\n\n".join(blocks) + "\n\n").encode("utf-8")
    gz = gzip.compress(new, 9, mtime=0)
    rel = s3.get_object(Bucket=B, Key="dmc/Release")["Body"].read().decode("utf-8", "replace")
    head = rel.split("MD5Sum:")[0]
    head = re.sub(r"Date: .*", "Date: " + email.utils.format_datetime(datetime.datetime.now(datetime.timezone.utc), usegmt=True), head)
    rel = head + "MD5Sum:\n %s %8d Packages\n %s %8d Packages.gz\nSHA256:\n %s %8d Packages\n %s %8d Packages.gz\n" % (
        hashlib.md5(new).hexdigest(), len(new), hashlib.md5(gz).hexdigest(), len(gz),
        hashlib.sha256(new).hexdigest(), len(new), hashlib.sha256(gz).hexdigest(), len(gz))
    s3.put_object(Bucket=B, Key="dmc/Packages", Body=new, ContentType="text/plain")
    s3.put_object(Bucket=B, Key="dmc/Packages.gz", Body=gz, ContentType="application/gzip")
    s3.put_object(Bucket=B, Key="dmc/Release", Body=rel.encode("utf-8"), ContentType="text/plain")
    print("Hochgeladen: dmc/extensions/" + name)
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
        "https://raw.githubusercontent.com/%s/master/IPTVPlayer/version.py" % REPO).decode("utf-8")).group(1)
    pk = s3.get_object(Bucket=B, Key="dmc/Packages")["Body"].read().decode("utf-8", "replace")
    m = re.search(r"Package: %s\nVersion: ([^\n]+)" % re.escape(PKG), pk)
    feed = m.group(1) if m else ""
    print("zadmario:", ver, "| Feed:", feed or "-")
    if feed and vkey(feed.split("-r")[0]) >= vkey(ver) and not a.force:
        print("aktuell, nichts zu tun")
        return 0
    if a.dry_run:
        print("Update waere faellig")
        return 0
    try:
        return build(s3, B, ver, pk)
    except RuntimeError as e:
        print("ABBRUCH, nichts hochgeladen:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
