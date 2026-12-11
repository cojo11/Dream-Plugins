# -*- coding: utf-8 -*-
"""
1-Klick Online-Updater für DMC Open (.ipk / OpenATV 7.5, 8.0 & 8.1) über GitHub (cojo11/Dream-Plugins/open).
Prüft open/version.json (und als Fallback open/releases/), lädt die neue .ipk
und installiert sie sicher per opkg install.
"""
from __future__ import unicode_literals
import json
import os
import re
import ssl
import subprocess
import time

try:
    from urllib2 import Request, urlopen
except ImportError:
    from urllib.request import Request, urlopen

from . import mc_store

UA = "DMC-Open-Updater/%s (OpenATV)" % mc_store.DMC_VERSION
VERSION_JSON_URL = "https://raw.githubusercontent.com/cojo11/Dream-Plugins/main/open/version.json"
RELEASES_API_URL = "https://api.github.com/repos/cojo11/Dream-Plugins/contents/open/releases"
TMP_IPK = "/tmp/dmc_online_update.ipk"


def _ssl_ctx():
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    except Exception:
        return None


def _http_get(url, timeout=12):
    req = Request(mc_store.u8(url), headers={"User-Agent": mc_store.u8(UA), "Cache-Control": "no-cache"})
    resp = urlopen(req, context=_ssl_ctx(), timeout=timeout)
    try:
        return resp.read()
    finally:
        try:
            resp.close()
        except Exception:
            pass


def parse_ver(v_str):
    s = mc_store.to_unicode(v_str or "").strip().lstrip("vV")
    nums = re.findall(r"\d+", s)
    if not nums:
        return (0,)
    return tuple(int(x) for x in nums)


def is_newer(remote_v, local_v=None):
    lv = local_v if local_v is not None else mc_store.DMC_VERSION
    return parse_ver(remote_v) > parse_ver(lv)


def check_github_update(local_ver=None):
    cur_v = mc_store.to_unicode(local_ver or mc_store.DMC_VERSION)
    ts = int(time.time())

    try:
        raw = _http_get("%s?t=%d" % (VERSION_JSON_URL, ts), timeout=8)
        d = json.loads(raw.decode("utf-8", "replace"))
        if isinstance(d, dict) and d.get("version") and (d.get("ipk_url") or d.get("deb_url")):
            rv = mc_store.to_unicode(d["version"]).strip().lstrip("vV")
            pkg_u = mc_store.to_unicode(d.get("ipk_url") or d.get("deb_url")).strip()
            return {
                "has_update": is_newer(rv, cur_v),
                "local_ver": cur_v,
                "remote_ver": rv,
                "deb_url": pkg_u,
                "changelog": mc_store.to_unicode(d.get("changelog") or "").strip(),
            }
    except Exception:
        pass

    raw_api = _http_get("%s?t=%d" % (RELEASES_API_URL, ts), timeout=10)
    entries = json.loads(raw_api.decode("utf-8", "replace"))
    best_ver_t = (0,)
    best_ver_s = ""
    best_url = ""
    if isinstance(entries, list):
        for e in entries:
            if not isinstance(e, dict):
                continue
            nm = mc_store.to_unicode(e.get("name") or "")
            m = re.match(r"^enigma2-plugin-extensions-dmc_([0-9][0-9.]*)_all\.ipk$", nm)
            if not m:
                continue
            vs = m.group(1)
            vt = parse_ver(vs)
            dl = mc_store.to_unicode(e.get("download_url") or "")
            if dl and vt > best_ver_t:
                best_ver_t = vt
                best_ver_s = vs
                best_url = dl

    if not best_ver_s or not best_url:
        raise RuntimeError("Keine Open-Release-Datei (.ipk) auf GitHub gefunden.")

    return {
        "has_update": best_ver_t > parse_ver(cur_v),
        "local_ver": cur_v,
        "remote_ver": best_ver_s,
        "deb_url": best_url,
        "changelog": "",
    }


def download_and_install_deb(pkg_url):
    """Lädt das .ipk-Paket nach /tmp, prüft den Archiv-Header und installiert es per opkg."""
    if not pkg_url:
        raise RuntimeError("Ungültige Download-URL.")
    data = _http_get(pkg_url, timeout=45)
    valid_hdr = data and len(data) >= 50000 and (data.startswith(b"!<arch>\n") or data[:2] == b"\x1f\x8b")
    if not valid_hdr:
        raise RuntimeError("Heruntergeladenes Paket ist unvollständig oder kein gültiges .ipk-Archiv.")

    with open(TMP_IPK, "wb") as f:
        f.write(data)

    try:
        p = subprocess.Popen(
            ["opkg", "install", "--force-reinstall", "--force-overwrite", TMP_IPK],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        out_b, _ = p.communicate()
        out_txt = (out_b or b"").decode("utf-8", "replace")
        if p.returncode != 0:
            p2 = subprocess.Popen(
                ["sh", "-c", "opkg update && opkg install --force-reinstall --force-overwrite '%s'" % TMP_IPK],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            out2_b, _ = p2.communicate()
            out_txt += "\n" + (out2_b or b"").decode("utf-8", "replace")
            if p2.returncode != 0:
                raise RuntimeError("opkg-Fehler:\n%s" % out_txt[-350:])
    finally:
        try:
            if os.path.exists(TMP_IPK):
                os.remove(TMP_IPK)
        except Exception:
            pass
    return True
