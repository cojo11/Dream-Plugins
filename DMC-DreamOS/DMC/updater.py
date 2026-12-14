# -*- coding: utf-8 -*-
"""
1-Klick Online-Updater für DMC über das offizielle GitHub-Repository (cojo11/Dream-Plugins).
Prüft version.json (und als Fallback den Ordner releases/), lädt auf Wunsch die neue .deb
und installiert sie sicher per dpkg -i.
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

UA = "DMC-Updater/%s (DreamOS)" % mc_store.DMC_VERSION
VERSION_JSON_URL = "https://raw.githubusercontent.com/cojo11/Dream-Plugins/main/version.json"
RELEASES_API_URL = "https://api.github.com/repos/cojo11/Dream-Plugins/contents/releases"
TMP_DEB = "/tmp/dmc_online_update.deb"


def _ssl_ctx():
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    except Exception:
        return None


def _http_get(url, timeout=10):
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
    """
    Prüft GitHub auf eine neue DMC-Version.
    Gibt ein Dict zurück:
      {"has_update": bool, "local_ver": str, "remote_ver": str, "deb_url": str, "changelog": str}
    """
    cur_v = mc_store.to_unicode(local_ver or mc_store.DMC_VERSION)
    ts = int(time.time())

    # 1. Primär über version.json (kein API-Limit, inkl. Changelog)
    try:
        raw = _http_get("%s?t=%d" % (VERSION_JSON_URL, ts), timeout=8)
        d = json.loads(raw.decode("utf-8", "replace"))
        if isinstance(d, dict) and d.get("version") and d.get("deb_url"):
            rv = mc_store.to_unicode(d["version"]).strip().lstrip("vV")
            return {
                "has_update": is_newer(rv, cur_v),
                "local_ver": cur_v,
                "remote_ver": rv,
                "deb_url": mc_store.to_unicode(d["deb_url"]).strip(),
                "changelog": mc_store.to_unicode(d.get("changelog") or "").strip(),
            }
    except Exception:
        pass

    # 2. Fallback: GitHub releases/-Verzeichnis direkt auslesen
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
            m = re.match(r"^enigma2-plugin-extensions-dmc_([0-9][0-9.]*)_all\.deb$", nm)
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
        raise RuntimeError("Keine Release-Datei auf GitHub gefunden.")

    return {
        "has_update": best_ver_t > parse_ver(cur_v),
        "local_ver": cur_v,
        "remote_ver": best_ver_s,
        "deb_url": best_url,
        "changelog": "",
    }


def download_and_install_deb(deb_url):
    """Lädt das .deb-Paket nach /tmp, prüft den Debian-Header und installiert es per dpkg -i."""
    if not deb_url:
        raise RuntimeError("Ungültige Download-URL.")
    data = _http_get(deb_url, timeout=45)
    if not data or len(data) < 50000 or not data.startswith(b"!<arch>\n"):
        raise RuntimeError("Heruntergeladenes Paket ist unvollständig oder kein gültiges .deb-Archiv.")

    with open(TMP_DEB, "wb") as f:
        f.write(data)

    try:
        p = subprocess.Popen(
            [mc_store.u8("dpkg"), mc_store.u8("-i"), mc_store.u8(TMP_DEB)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        out_b, _ = p.communicate()
        out_txt = (out_b or b"").decode("utf-8", "replace")
        if p.returncode != 0:
            # KEIN "apt-get -f install" mehr: das entfernt auf DreamOS Pakete
            # (dosfstools, e2fsprogs-tune2fs, pigz, tar, xz), um Abhaengigkeiten
            # zu "reparieren". Stattdessen nur die fehlenden Pakete nachziehen,
            # und zwar mit --no-remove, damit nichts deinstalliert wird.
            fehlt = []
            for zeile in out_txt.splitlines():
                z = zeile.strip()
                if z.startswith("depends on ") and ";" in z:
                    fehlt.append(z.split("depends on ", 1)[1].split(";")[0].strip())
                elif "unerfuellte Abhaengigkeiten" in z or "unmet dependencies" in z:
                    pass
            fehlt = [x for x in fehlt if x]
            if fehlt:
                cmd = "apt-get install -y --no-remove " + " ".join(fehlt)
                p2 = subprocess.Popen(
                    [mc_store.u8("sh"), mc_store.u8("-c"), mc_store.u8(cmd)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                )
                out2_b, _ = p2.communicate()
                out_txt += "\n" + (out2_b or b"").decode("utf-8", "replace")
            raise RuntimeError(
                "dpkg-Fehler (nichts wurde entfernt):\n%s" % out_txt[-500:]
            )
    finally:
        try:
            if os.path.exists(TMP_DEB):
                os.remove(TMP_DEB)
        except Exception:
            pass
    return True
