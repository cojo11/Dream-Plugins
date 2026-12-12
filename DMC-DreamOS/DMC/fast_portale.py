# -*- coding: utf-8 -*-
"""
Kostenlose Live-TV-, FAST-, Twitch-, Radio.de- & Audiothek-Portale für DMC (DreamOS 2.5 / 2.6).
- Pluto TV (DE) inkl. Live-EPG (Jetzt & Gleich + Beschreibung)
- Samsung TV Plus (DE) inkl. XMLTV-Live-EPG
- Plex Free Live-TV (Deutschland & internationale Kategorien) inkl. XMLTV-EPG
- Twitch (eigene Kategorie: Suche, Top Deutsch, Top Weltweit, Kategorien/Spiele, 1080p60 HLS)
- Radio.de + Radio-Browser (Genres & Top DE) + ARD Audiothek
"""
from __future__ import unicode_literals
import calendar
import gzip
import io
import json
import re
import ssl
import threading
import time
import uuid

try:
    import xml.etree.cElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET

try:
    from urllib2 import Request, urlopen
    from urllib import quote as url_quote
    from urlparse import urljoin
except ImportError:
    from urllib.request import Request, urlopen
    from urllib.parse import quote as url_quote, urljoin

from . import mc_store

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
TWITCH_CID = "kimne78kx3ncx6brgo4mv6wki5h1ko"
TWITCH_DE_TAG = "9166ad14-41f1-4b04-a3b8-c8eb838c6be6"

SAMSUNG_M3U_URL = "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/main/playlists/samsungtvplus_de.m3u"
SAMSUNG_EPG_URL = "https://github.com/matthuisman/i.mjh.nz/raw/master/SamsungTVPlus/de.xml.gz"
PLEX_M3U_URL = "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/main/playlists/plex_all.m3u"
PLEX_EPG_URL = "https://github.com/matthuisman/i.mjh.nz/raw/master/Plex/all.xml.gz"
TCL_M3U_URL = "https://raw.githubusercontent.com/cojo11/epg/data/tcl_de.m3u"
TCL_FALLBACK_URL = "https://www.apsattv.com/tcl.m3u"
RAKUTEN_M3U_URL = "https://raw.githubusercontent.com/cojo11/epg/data/rakuten_de.m3u"
RAKUTEN_FALLBACK_URL = "https://www.apsattv.com/rakuten_de.m3u"
LG_M3U_URL = "https://raw.githubusercontent.com/cojo11/epg/data/lg_de.m3u"
LG_FALLBACK_URL = "https://www.apsattv.com/delg.m3u"
FAST_DE_EPG_TSV_URL = "https://raw.githubusercontent.com/cojo11/epg/data/epg_de.tsv.gz"

_LOCK = threading.Lock()
_PLUTO_CACHE = {"ts": 0.0, "channels": None}
_PLUTO_BOOT = {"ts": 0.0, "token": "", "stitcher": "", "sp": ""}
_SAMSUNG_M3U_CACHE = {"ts": 0.0, "channels": None}
_SAMSUNG_EPG_CACHE = {"ts": 0.0, "map": None}
_PLEX_M3U_CACHE = {"ts": 0.0, "channels": None}
_PLEX_EPG_CACHE = {"ts": 0.0, "map": None}
_FAST_EXTRA_M3U_CACHE = {}
_FAST_DE_TSV_EPG_CACHE = {"ts": 0.0, "by_id": None, "by_norm": None}


def _ssl_ctx():
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    except Exception:
        return None


def _http_get(url, headers=None, timeout=12):
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    req = Request(mc_store.u8(url), headers=hdrs)
    resp = urlopen(req, context=_ssl_ctx(), timeout=timeout)
    try:
        return resp.read()
    finally:
        try:
            resp.close()
        except Exception:
            pass


def _http_json(url, payload=None, headers=None, timeout=12):
    hdrs = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8") if not isinstance(payload, bytes) else payload
        if "Content-Type" not in hdrs:
            hdrs["Content-Type"] = "application/json"
    req = Request(mc_store.u8(url), data=data, headers=hdrs)
    resp = urlopen(req, context=_ssl_ctx(), timeout=timeout)
    try:
        raw = resp.read()
    finally:
        try:
            resp.close()
        except Exception:
            pass
    return json.loads(raw.decode("utf-8", "replace"))


def _menu(portal, name, fk, fa, plot="", cat_name="", logo="", dur=""):
    return {
        "portal": portal,
        "id": "%s_%s_%s" % (portal, fk, mc_store.u8(fa or name)),
        "name": name,
        "folder_kind": fk,
        "folder_arg": fa,
        "cat_name": cat_name or name,
        "duration": dur,
        "logo": logo,
        "plot": plot or name,
        "is_folder": True,
        "no_fav": True,
        "is_live": False,
        "is_audio": False,
    }


# ================================================================ EPG-Zeit & Formatierung
def _parse_iso_ts(s):
    if not s:
        return 0
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})", s.strip())
    if not m:
        return 0
    try:
        tm = tuple(int(m.group(i)) for i in range(1, 7)) + (0, 0, 0)
        return int(calendar.timegm(tm))
    except Exception:
        return 0


def _parse_xmltv_ts(s):
    if not s:
        return 0
    m = re.match(r"^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(?:\s*([+-]\d{4}))?", s.strip())
    if not m:
        return 0
    try:
        tm = tuple(int(m.group(i)) for i in range(1, 7)) + (0, 0, 0)
        ep = int(calendar.timegm(tm))
        tz = m.group(7)
        if tz:
            sign = 1 if tz[0] == "+" else -1
            oh = int(tz[1:3])
            om = int(tz[3:5])
            ep -= sign * (oh * 3600 + om * 60)
        return ep
    except Exception:
        return 0


def _fmt_hhmm(ts):
    if not ts:
        return ""
    try:
        return mc_store.to_unicode(time.strftime("%H:%M", time.localtime(int(ts))))
    except Exception:
        return ""


def _attach_epg(item, sender_name, progs):
    """Reichere Live-TV-Eintrag mit Jetzt/Gleich/Zeiten/Beschreibung aus EPG-Liste an."""
    now = int(time.time())
    cur_p = None
    nxt_p = None
    upcoming = []
    for p in (progs or []):
        st, en, ttl, desc = p
        if st <= now < en and cur_p is None:
            cur_p = p
        elif st >= now:
            if cur_p is not None and nxt_p is None and st >= cur_p[1]:
                nxt_p = p
            upcoming.append(p)
    if cur_p is None and upcoming:
        cur_p = upcoming[0]
        if len(upcoming) > 1:
            nxt_p = upcoming[1]

    item["ch_name"] = sender_name
    item["epg_list"] = [list(x) for x in (progs or [])[:12]]
    if cur_p:
        cst, cen, cttl, cdesc = cur_p
        item["epg_now"] = cttl
        item["epg_start"] = cst
        item["epg_stop"] = cen
        trng = "%s–%s" % (_fmt_hhmm(cst), _fmt_hhmm(cen))
        item["duration"] = trng
        item["name"] = "%s  (%s)" % (sender_name, cttl)
        lines = ["Jetzt (%s): %s" % (trng, cttl)]
        if cdesc:
            lines.append(cdesc)
        if nxt_p:
            nst, nen, nttl, _nd = nxt_p
            item["epg_next"] = nttl
            item["epg_next_start"] = nst
            item["epg_next_stop"] = nen
            lines.append("\nDanach (%s–%s): %s" % (_fmt_hhmm(nst), _fmt_hhmm(nen), nttl))
        if len(upcoming) > 1:
            lines.append("\nWeitere Sendungen:")
            for u_st, u_en, u_ttl, _ in upcoming[1:5]:
                lines.append("• %s–%s  %s" % (_fmt_hhmm(u_st), _fmt_hhmm(u_en), u_ttl))
        item["plot"] = "\n".join(lines).strip()
    else:
        item["name"] = sender_name
        item["duration"] = "LIVE"
        item["epg_now"] = sender_name
    return item


# ================================================================ 1) Pluto TV (DE + Live-EPG)
def _fetch_pluto_channels():
    now = time.time()
    with _LOCK:
        if _PLUTO_CACHE["channels"] is not None and (now - _PLUTO_CACHE["ts"]) < 240:
            return _PLUTO_CACHE["channels"]
    inow = int(now)
    t0 = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(inow - 1800))
    t1 = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(inow + 14400))
    u = "https://api.pluto.tv/v2/channels?start=%s&stop=%s" % (url_quote(t0), url_quote(t1))
    chs = _http_json(u, timeout=12)
    out = [c for c in (chs or []) if isinstance(c, dict) and c.get("isStitched") and c.get("name")]
    with _LOCK:
        _PLUTO_CACHE["ts"] = now
        _PLUTO_CACHE["channels"] = out
    return out


def _pluto_boot():
    now = time.time()
    with _LOCK:
        if _PLUTO_BOOT["token"] and _PLUTO_BOOT["stitcher"] and (now - _PLUTO_BOOT["ts"]) < 1200:
            return _PLUTO_BOOT["token"], _PLUTO_BOOT["stitcher"], _PLUTO_BOOT.get("sp") or ""
    bu = (
        "https://boot.pluto.tv/v4/start?appName=web&appVersion=8.0.0"
        "&deviceVersion=131.0.0&deviceModel=web&deviceMake=chrome&deviceType=web"
        "&clientID=%s&clientModelNumber=1.0.0" % uuid.uuid4()
    )
    boot = _http_json(bu, timeout=10)
    tok = boot.get("sessionToken") or ""
    st = ((boot.get("servers") or {}).get("stitcher") or "").rstrip("/")
    sp = boot.get("stitcherParams") or ""
    if tok and st:
        with _LOCK:
            _PLUTO_BOOT["ts"] = now
            _PLUTO_BOOT["token"] = tok
            _PLUTO_BOOT["stitcher"] = st
            _PLUTO_BOOT["sp"] = sp
    return tok, st, sp


def resolve_pluto(ch_id, fallback=""):
    tok, st, sp = _pluto_boot()
    if not (tok and st and ch_id):
        return fallback
    qs = ("%s&jwt=%s" % (sp, tok)) if sp else ("jwt=%s&masterPlaylistParams=%s" % (tok, url_quote('{"clientTime":"0"}')))
    master_u = "%s/v2/stitch/hls/channel/%s/master.m3u8?%s" % (st, ch_id, qs)
    base = master_u.split("master.m3u8")[0]
    master = _http_get(master_u, timeout=10).decode("utf-8", "replace")

    best_v, best_bw, cur_bw = None, -1, 0
    audios = []
    for ln in master.splitlines():
        s = ln.strip()
        if s.startswith("#EXT-X-MEDIA:") and "TYPE=AUDIO" in s:
            um = re.search(r'URI="([^"]+)"', s)
            if um:
                is_de = ('LANGUAGE="de"' in s or "deutsch" in s.lower())
                is_def = ("DEFAULT=YES" in s)
                audios.append((is_de, is_def, um.group(1)))
        elif s.startswith("#EXT-X-STREAM-INF:"):
            m = re.search(r'BANDWIDTH=(\d+)', s)
            cur_bw = int(m.group(1)) if m else 0
        elif s and not s.startswith("#") and "subtitle" not in s and "audio" not in s:
            if cur_bw >= best_bw:
                best_bw, best_v = cur_bw, s

    if not best_v:
        return fallback

    def _with_jwt(rel_u):
        u = rel_u if rel_u.startswith("http") else (base + rel_u)
        if "jwt=" not in u:
            u += ("&" if "?" in u else "?") + "jwt=" + tok
        return mc_store.u8(u)

    v_u = _with_jwt(best_v)
    audios.sort(key=lambda x: (x[0], x[1]), reverse=True)
    a_u = _with_jwt(audios[0][2]) if audios else ""

    from .yt import yt_api
    if a_u:
        ptok, _ = yt_api.PROXY.register({"mode": "hls_mux", "v_url": v_u, "a_url": a_u, "ua": mc_store.u8(UA), "is_live": True})
    else:
        ptok, _ = yt_api.PROXY.register({"mode": "hls", "hls_url": v_u, "ua": mc_store.u8(UA), "is_live": True})
    return yt_api.PROXY.prepare_hls(ptok)


def _pluto_ch_to_item(c):
    cid = c.get("_id") or ""
    cname = (c.get("name") or "Pluto TV").strip()
    cat = (c.get("category") or "Pluto TV").strip()
    logo = (
        (c.get("colorLogoPNG") or {}).get("path")
        or (c.get("logo") or {}).get("path")
        or (c.get("featuredImage") or {}).get("path")
        or ""
    )
    urls = ((c.get("stitched") or {}).get("urls") or [])
    fb = urls[0].get("url") if urls else ""
    progs = []
    for tl in (c.get("timelines") or []):
        st = _parse_iso_ts(tl.get("start") or "")
        en = _parse_iso_ts(tl.get("stop") or "")
        ttl = (tl.get("title") or "").strip()
        ep = tl.get("episode") or {}
        desc = (ep.get("description") or ep.get("name") or "").strip()
        if st and en and ttl:
            progs.append((st, en, ttl, desc))
    progs.sort(key=lambda x: x[0])
    it = {
        "portal": "pluto",
        "id": "pluto_" + cid,
        "name": cname,
        "ch_name": cname,
        "url": "",
        "needs_resolve": "pluto",
        "resolve_arg": {"cid": cid, "fallback": fb},
        "logo": logo,
        "cat_name": "Pluto TV · %s" % cat,
        "duration": "LIVE",
        "date": "",
        "plot": cname,
        "is_live": True,
        "is_audio": False,
    }
    return _attach_epg(it, cname, progs)


def load_pluto_menu():
    chs = _fetch_pluto_channels()
    counts = {}
    for c in chs:
        cat = (c.get("category") or "Sonstige").strip()
        counts[cat] = counts.get(cat, 0) + 1
    out = [
        _menu("pluto", "Alle Pluto-Sender (%d)" % len(chs), "pluto_cat", "__ALL__",
              plot="Alle %d deutschen Pluto TV Sender inkl. Live-EPG." % len(chs),
              cat_name="Pluto TV · Alle"),
    ]
    for cat in sorted(counts.keys()):
        out.append(_menu(
            "pluto",
            "%s (%d)" % (cat, counts[cat]),
            "pluto_cat",
            cat,
            plot="Pluto TV Kategorie „%s“ (%d Live-Sender mit EPG)." % (cat, counts[cat]),
            cat_name="Pluto TV · %s" % cat,
        ))
    return out


def load_pluto_category(cat_name):
    chs = _fetch_pluto_channels()
    out = []
    for c in chs:
        cat = (c.get("category") or "Sonstige").strip()
        if cat_name != "__ALL__" and cat != cat_name:
            continue
        out.append(_pluto_ch_to_item(c))
    out.sort(key=lambda x: (x.get("ch_name") or "").lower())
    return out


# ================================================================ 2) M3U + XMLTV Helper (Samsung TV Plus & Plex)
def _parse_m3u(raw_bytes):
    txt = raw_bytes.decode("utf-8", "replace")
    out = []
    cur = None
    for ln in txt.splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith("#EXTINF:"):
            m_id = re.search(r'tvg-id="([^"]*)"', s)
            m_nm = re.search(r'tvg-name="([^"]*)"', s)
            m_lg = re.search(r'tvg-logo="([^"]*)"', s)
            m_gp = re.search(r'group-title="([^"]*)"', s)
            disp = s.rsplit(",", 1)[-1].strip() if "," in s else ""
            name = disp or (m_nm.group(1).strip() if m_nm else "Sender")
            cur = {
                "tvg_id": m_id.group(1).strip() if m_id else "",
                "name": name,
                "logo": m_lg.group(1).strip() if m_lg else "",
                "group": (m_gp.group(1).strip() if m_gp else "") or "Allgemein",
            }
        elif not s.startswith("#") and cur is not None:
            cur["url"] = s
            out.append(cur)
            cur = None
    return out


def _parse_xmltv_gz(raw_bytes, allowed_ids=None):
    gz = gzip.GzipFile(fileobj=io.BytesIO(raw_bytes))
    epg = {}
    now = int(time.time())
    win_start = now - 3600
    win_end = now + 21600
    for _ev, elem in ET.iterparse(gz, events=(str("end"),)):
        if elem.tag == "programme":
            cid = elem.attrib.get("channel") or ""
            if cid and (allowed_ids is None or cid in allowed_ids):
                st = _parse_xmltv_ts(elem.attrib.get("start") or "")
                en = _parse_xmltv_ts(elem.attrib.get("stop") or "")
                if en >= win_start and st <= win_end:
                    ttl = mc_store.to_unicode(elem.findtext("title") or "").strip()
                    desc = mc_store.to_unicode(elem.findtext("desc") or "").strip()
                    if st and en and ttl:
                        epg.setdefault(cid, []).append((st, en, ttl, desc))
            elem.clear()
        elif elem.tag == "channel":
            elem.clear()
    for cid in epg:
        epg[cid].sort(key=lambda x: x[0])
    return epg


def _check_hls_drm(final_u):
    u_up = (final_u or "").upper()
    if "CMAF_DRM" in u_up or "/DRM/" in u_up or "_DRM_" in u_up:
        raise RuntimeError("Dieser Sender ist DRM-geschützt und kann unter DreamOS nicht entschlüsselt werden.")
    if ".m3u8" not in (final_u or "").lower():
        return
    try:
        req = Request(mc_store.u8(final_u), headers={"User-Agent": UA})
        resp = urlopen(req, context=_ssl_ctx(), timeout=6)
        txt = resp.read(65536).decode("utf-8", "replace")
        resp.close()
    except Exception:
        return
    t_up = txt.upper()
    if "SAMPLE-AES" in t_up or "URN:UUID:" in t_up:
        raise RuntimeError("Dieser Sender ist DRM-geschützt (Widevine/SAMPLE-AES) und unter DreamOS nicht abspielbar.")
    if "#EXT-X-STREAM-INF" in txt:
        for ln in txt.splitlines():
            s = ln.strip()
            if s and not s.startswith("#"):
                vu = urljoin(final_u, s)
                if "CMAF_DRM" in vu.upper() or "/DRM/" in vu.upper():
                    raise RuntimeError("Dieser Sender ist DRM-geschützt und unter DreamOS nicht abspielbar.")
                try:
                    r2 = urlopen(Request(mc_store.u8(vu), headers={"User-Agent": UA}), context=_ssl_ctx(), timeout=5)
                    vtxt = r2.read(32768).decode("utf-8", "replace")
                    r2.close()
                    v_up = vtxt.upper()
                    if "SAMPLE-AES" in v_up or "URN:UUID:" in v_up:
                        raise RuntimeError("Dieser Sender ist DRM-geschützt (Widevine/SAMPLE-AES) und unter DreamOS nicht abspielbar.")
                except RuntimeError:
                    raise
                except Exception:
                    pass
                break


def resolve_redirect(u):
    u_s = mc_store.u8(u or "").strip()
    if not u_s:
        return ""
    final_u = u_s
    try:
        req = Request(u_s, headers={"User-Agent": UA})
        resp = urlopen(req, context=_ssl_ctx(), timeout=8)
        final_u = resp.geturl() or u_s
        resp.close()
    except Exception:
        final_u = u_s
    _check_hls_drm(final_u)
    return mc_store.to_unicode(final_u)


# ---------------- Samsung TV Plus DE ----------------
def _fetch_samsung_m3u():
    now = time.time()
    with _LOCK:
        if _SAMSUNG_M3U_CACHE["channels"] is not None and (now - _SAMSUNG_M3U_CACHE["ts"]) < 900:
            return _SAMSUNG_M3U_CACHE["channels"]
    raw = _http_get(SAMSUNG_M3U_URL, timeout=12)
    chs = _parse_m3u(raw)
    with _LOCK:
        _SAMSUNG_M3U_CACHE["ts"] = now
        _SAMSUNG_M3U_CACHE["channels"] = chs
    return chs


def _fetch_samsung_epg():
    now = time.time()
    with _LOCK:
        if _SAMSUNG_EPG_CACHE["map"] is not None and (now - _SAMSUNG_EPG_CACHE["ts"]) < 1200:
            return _SAMSUNG_EPG_CACHE["map"]
    epg = {}
    try:
        raw = _http_get(SAMSUNG_EPG_URL, timeout=15)
        epg = _parse_xmltv_gz(raw)
    except Exception:
        epg = {}
    with _LOCK:
        _SAMSUNG_EPG_CACHE["ts"] = now
        _SAMSUNG_EPG_CACHE["map"] = epg
    return epg


def load_samsung_menu():
    chs = _fetch_samsung_m3u()
    counts = {}
    for c in chs:
        g = c.get("group") or "Sonstige"
        counts[g] = counts.get(g, 0) + 1
    out = [
        _menu("samsung", "Alle Samsung-Sender (%d)" % len(chs), "samsung_cat", "__ALL__",
              plot="Alle %d kostenlosen Samsung TV Plus Deutschland Sender inkl. Live-EPG." % len(chs),
              cat_name="Samsung TV Plus · Alle"),
    ]
    for g in sorted(counts.keys()):
        out.append(_menu(
            "samsung",
            "%s (%d)" % (g, counts[g]),
            "samsung_cat",
            g,
            plot="Samsung TV Plus Kategorie „%s“ (%d Sender mit EPG)." % (g, counts[g]),
            cat_name="Samsung TV Plus · %s" % g,
        ))
    return out


def load_samsung_category(grp):
    chs = _fetch_samsung_m3u()
    epg = _fetch_samsung_epg()
    out = []
    for c in chs:
        if grp != "__ALL__" and c.get("group") != grp:
            continue
        cname = c["name"]
        tid = c.get("tvg_id") or ""
        it = {
            "portal": "samsung",
            "id": "stvp_" + (tid or cname),
            "name": cname,
            "ch_name": cname,
            "url": "",
            "needs_resolve": "redirect",
            "resolve_arg": c["url"],
            "logo": c.get("logo") or "",
            "cat_name": "Samsung TV Plus · %s" % (c.get("group") or "Live"),
            "duration": "LIVE",
            "date": "",
            "plot": cname,
            "is_live": True,
            "is_audio": False,
        }
        out.append(_attach_epg(it, cname, epg.get(tid)))
    return out


# ---------------- Plex Free Live-TV ----------------
def _fetch_plex_m3u():
    now = time.time()
    with _LOCK:
        if _PLEX_M3U_CACHE["channels"] is not None and (now - _PLEX_M3U_CACHE["ts"]) < 1200:
            return _PLEX_M3U_CACHE["channels"]
    raw = _http_get(PLEX_M3U_URL, timeout=15)
    chs = _parse_m3u(raw)
    with _LOCK:
        _PLEX_M3U_CACHE["ts"] = now
        _PLEX_M3U_CACHE["channels"] = chs
    return chs


def _fetch_plex_epg(needed_ids=None):
    now = time.time()
    with _LOCK:
        cached = _PLEX_EPG_CACHE["map"]
        ts = _PLEX_EPG_CACHE["ts"]
    if cached is not None and (now - ts) < 1200:
        if not needed_ids or any(cid in cached for cid in needed_ids):
            return cached
    try:
        raw = _http_get(PLEX_EPG_URL, timeout=20)
        epg = _parse_xmltv_gz(raw, allowed_ids=needed_ids)
        with _LOCK:
            merged = dict(cached or {})
            merged.update(epg)
            _PLEX_EPG_CACHE["ts"] = now
            _PLEX_EPG_CACHE["map"] = merged
        return merged
    except Exception:
        return cached or {}


def load_plex_menu():
    chs = _fetch_plex_m3u()
    counts = {}
    for c in chs:
        g = c.get("group") or "Sonstige"
        counts[g] = counts.get(g, 0) + 1
    out = []
    if "Germany" in counts:
        out.append(_menu(
            "plex",
            "Deutschland (%d)" % counts["Germany"],
            "plex_cat",
            "Germany",
            plot="Deutschsprachige kostenlose Plex Live-TV Sender inkl. EPG.",
            cat_name="Plex TV · Deutschland",
        ))
    for g in sorted(counts.keys()):
        if g == "Germany":
            continue
        out.append(_menu(
            "plex",
            "%s (%d)" % (g, counts[g]),
            "plex_cat",
            g,
            plot="Plex Live-TV Kategorie „%s“ (%d Sender inkl. EPG)." % (g, counts[g]),
            cat_name="Plex TV · %s" % g,
        ))
    return out


def load_plex_category(grp):
    chs = _fetch_plex_m3u()
    filt = [c for c in chs if c.get("group") == grp]
    ids = set(c["tvg_id"] for c in filt if c.get("tvg_id"))
    epg = _fetch_plex_epg(ids if ids else None)
    out = []
    for c in filt:
        cname = c["name"]
        tid = c.get("tvg_id") or ""
        it = {
            "portal": "plex",
            "id": "plex_" + (tid or cname),
            "name": cname,
            "ch_name": cname,
            "url": "",
            "needs_resolve": "redirect",
            "resolve_arg": c["url"],
            "logo": c.get("logo") or "",
            "cat_name": "Plex TV · %s" % grp,
            "duration": "LIVE",
            "date": "",
            "plot": cname,
            "is_live": True,
            "is_audio": False,
        }
        out.append(_attach_epg(it, cname, epg.get(tid)))
    return out


# ---------------- TCL Channel, Rakuten TV DE & LG Channels DE ----------------
_SSAI_MACRO_RE = re.compile(r"\[[A-Za-z0-9_.-]+\]")
_FAST_NORM_RE = re.compile(r"[^a-z0-9]+")


def _sanitize_ssai_url(u):
    s = (u or "").strip()
    if not s:
        return ""
    for k, v in (
        ("[LMT]", "0"), ("[DNS]", "0"), ("[DNT]", "0"), ("[GDPR]", "0"),
        ("[US_PRIVACY]", "1---"), ("[DEVICE_ID]", "7b8e4c12-9a3f-4d61-b821-5c90e2f14a77"),
        ("[IFA]", "7b8e4c12-9a3f-4d61-b821-5c90e2f14a77"), ("[CACHEBUSTER]", "1048576"),
    ):
        if k in s:
            s = s.replace(k, v)
    return _SSAI_MACRO_RE.sub("", s).replace(" ", "%20")


def _norm_fast_key(txt):
    if not txt:
        return ""
    s = mc_store.to_unicode(txt).strip().lower()
    s = re.sub(r"(?i)\s*(?:-\s*rakuten\s*tv|powered\s+by\s+myspass|x\s+pluto\s*tv|\.de\b|-?\s*tcl\b)\s*$", "", s)
    for src, dst in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("+", "plus"), ("&", "und")):
        s = s.replace(src, dst)
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\b(sd|hd|fhd|uhd|4k|de|at|ch|german)\b", " ", s)
    return _FAST_NORM_RE.sub("", s)


def _fetch_fast_de_tsv_epg():
    now = time.time()
    with _LOCK:
        if _FAST_DE_TSV_EPG_CACHE["by_norm"] is not None and (now - _FAST_DE_TSV_EPG_CACHE["ts"]) < 1200:
            return _FAST_DE_TSV_EPG_CACHE["by_id"], _FAST_DE_TSV_EPG_CACHE["by_norm"]
    by_id = {}
    by_norm = {}
    try:
        raw_gz = _http_get(FAST_DE_EPG_TSV_URL, timeout=12)
        raw_txt = gzip.GzipFile(fileobj=io.BytesIO(raw_gz)).read().decode("utf-8", "replace")
        min_t = int(now) - 3600
        max_t = int(now) + 21600
        for ln in raw_txt.splitlines():
            if not ln:
                continue
            parts = ln.split("\t", 6)
            if len(parts) < 6:
                continue
            try:
                st = int(parts[3]) // 1000
                en = int(parts[4]) // 1000
            except Exception:
                continue
            if en < min_t or st > max_t:
                continue
            ttl = parts[5].strip()
            if not ttl:
                continue
            desc = parts[6].strip() if len(parts) > 6 else ""
            row = (st, en, ttl, desc)
            cid = parts[2].strip().lower()
            nk = _FAST_NORM_RE.sub("", parts[1].strip().lower())
            if cid:
                by_id.setdefault(cid, []).append(row)
            if nk:
                by_norm.setdefault(nk, []).append(row)
    except Exception:
        pass
    with _LOCK:
        _FAST_DE_TSV_EPG_CACHE["ts"] = now
        _FAST_DE_TSV_EPG_CACHE["by_id"] = by_id
        _FAST_DE_TSV_EPG_CACHE["by_norm"] = by_norm
    return by_id, by_norm


def _fetch_extra_fast_m3u(tag, primary_url, fallback_url):
    now = time.time()
    with _LOCK:
        ent = _FAST_EXTRA_M3U_CACHE.get(tag)
        if ent and (now - ent[0]) < 900:
            return ent[1]
    raw = None
    try:
        raw = _http_get(primary_url, timeout=12)
    except Exception:
        raw = None
    if not raw or b"#EXTINF" not in raw:
        raw = _http_get(fallback_url, timeout=14)
    chs = _parse_m3u(raw)
    cleaned = []
    for c in chs:
        u = _sanitize_ssai_url(c.get("url") or "")
        if not u:
            continue
        low_u = u.lower()
        if "cmaf_drm" in low_u or "/drm/" in low_u or "_drm_" in low_u:
            continue
        nm = c.get("name") or "Sender"
        grp = c.get("group") or "Allgemein"
        if tag == "tcl" and grp == "Allgemein":
            is_de = (".de" in nm.lower() or "-de." in low_u or "german" in nm.lower())
            grp = "Deutschland" if is_de else "TCL TV+ International"
            nm = re.sub(r"(?i)\s*\.de\b", "", nm)
            nm = re.sub(r"(?i)\s*-?\s*tcl\s*(\(geo\))?\s*$", "", nm).strip() or nm
        elif tag == "lg" and grp == "Allgemein":
            nm = re.sub(r"^\d{2,4}\s+", "", nm).replace(" | ", " · ").strip()
            grp = "LG Channels DE"
        elif tag == "rakuten":
            nm = re.sub(r"(?i)\s*-\s*rakuten\s*tv\s*$", "", nm).strip() or nm
        c2 = dict(c)
        c2["name"] = nm
        c2["group"] = grp
        c2["url"] = u
        cleaned.append(c2)
    with _LOCK:
        _FAST_EXTRA_M3U_CACHE[tag] = (now, cleaned)
    return cleaned


def _load_extra_fast_menu(portal_id, brand_label, cat_fk, primary_url, fallback_url, all_label):
    chs = _fetch_extra_fast_m3u(portal_id, primary_url, fallback_url)
    counts = {}
    for c in chs:
        g = c.get("group") or "Allgemein"
        counts[g] = counts.get(g, 0) + 1
    out = [
        _menu(portal_id, "%s (%d)" % (all_label, len(chs)), cat_fk, "__ALL__",
              plot="Alle %d kostenlosen %s Live-Sender inkl. Live-EPG." % (len(chs), brand_label),
              cat_name="%s · Alle" % brand_label),
    ]
    ordered = sorted(counts.keys(), key=lambda x: (0 if x == "Deutschland" else 1, x.lower()))
    for g in ordered:
        out.append(_menu(
            portal_id,
            "%s (%d)" % (g, counts[g]),
            cat_fk,
            g,
            plot="%s Kategorie „%s“ (%d Sender inkl. EPG)." % (brand_label, g, counts[g]),
            cat_name="%s · %s" % (brand_label, g),
        ))
    return out


def _load_extra_fast_category(portal_id, brand_label, grp, primary_url, fallback_url):
    chs = _fetch_extra_fast_m3u(portal_id, primary_url, fallback_url)
    by_id, by_norm = _fetch_fast_de_tsv_epg()
    out = []
    for c in chs:
        if grp != "__ALL__" and c.get("group") != grp:
            continue
        cname = c["name"]
        tid = (c.get("tvg_id") or "").lower().strip()
        progs = by_id.get(tid) if tid else None
        if not progs:
            progs = by_norm.get(_norm_fast_key(cname))
        if not progs and tid:
            progs = by_norm.get(_norm_fast_key(tid))
        it = {
            "portal": portal_id,
            "id": "%s_%s" % (portal_id, tid or cname),
            "name": cname,
            "ch_name": cname,
            "url": "",
            "needs_resolve": "redirect",
            "resolve_arg": c["url"],
            "logo": c.get("logo") or "",
            "cat_name": "%s · %s" % (brand_label, c.get("group") or "Live"),
            "duration": "LIVE",
            "date": "",
            "plot": cname,
            "is_live": True,
            "is_audio": False,
        }
        out.append(_attach_epg(it, cname, progs))
    return out


def load_tcl_menu():
    return _load_extra_fast_menu("tcl", "TCL Channel", "tcl_cat", TCL_M3U_URL, TCL_FALLBACK_URL, "Alle TCL-Sender")


def load_tcl_category(grp):
    return _load_extra_fast_category("tcl", "TCL Channel", grp, TCL_M3U_URL, TCL_FALLBACK_URL)


def load_rakuten_menu():
    return _load_extra_fast_menu("rakuten", "Rakuten TV DE", "rakuten_cat", RAKUTEN_M3U_URL, RAKUTEN_FALLBACK_URL, "Alle Rakuten-Sender")


def load_rakuten_category(grp):
    return _load_extra_fast_category("rakuten", "Rakuten TV DE", grp, RAKUTEN_M3U_URL, RAKUTEN_FALLBACK_URL)


def load_lg_menu():
    return _load_extra_fast_menu("lg", "LG Channels DE", "lg_cat", LG_M3U_URL, LG_FALLBACK_URL, "Alle LG-Sender")


def load_lg_category(grp):
    return _load_extra_fast_category("lg", "LG Channels DE", grp, LG_M3U_URL, LG_FALLBACK_URL)


# ================================================================ 3) Twitch (eigene Kategorie + Kategorien)
def _twitch_gql(query_str):
    return _http_json(
        "https://gql.twitch.tv/gql",
        payload={"query": query_str},
        headers={"Client-ID": TWITCH_CID},
        timeout=10,
    )


def _twitch_node_to_item(node, cat_label="Twitch Live"):
    if not isinstance(node, dict):
        return None
    bc = node.get("broadcaster") or {}
    login = (bc.get("login") or "").strip()
    disp = (bc.get("displayName") or login or "Streamer").strip()
    if not login:
        return None
    ttl = (node.get("title") or disp).strip()
    viewers = int(node.get("viewersCount") or 0)
    game = ((node.get("game") or {}).get("name") or "Live").strip()
    logo = node.get("previewImageURL") or bc.get("profileImageURL") or ""
    logo = logo.replace("{width}", "640").replace("{height}", "360")
    v_str = "%s Zuschauer" % format(viewers, ",").replace(",", ".")
    return {
        "portal": "twitch",
        "id": "tw_" + login,
        "name": "%s  ·  %s" % (disp, ttl),
        "ch_name": disp,
        "url": "",
        "needs_resolve": "twitch",
        "resolve_arg": login,
        "logo": logo,
        "cat_name": "%s · %s" % (cat_label, game),
        "duration": v_str,
        "date": "",
        "epg_now": ttl,
        "epg_next": "Kategorie: %s  ·  %s" % (game, v_str),
        "plot": "Streamer: %s\nKategorie: %s\nZuschauer: %s\n\n%s" % (disp, game, v_str, ttl),
        "is_live": True,
        "is_audio": False,
    }


def load_twitch_menu():
    return [
        _menu("twitch", "Twitch Suche (Kanäle & Streamer) …", "search", "twitch",
              plot="Streamer oder Kanäle auf Twitch direkt suchen (1080p60 Live-Streams).",
              cat_name="Twitch · Suche"),
        _menu("twitch", "Top Live-Streams (Deutsch)", "twitch_de", "de",
              plot="Die aktuell meistgesehenen deutschsprachigen Live-Streams auf Twitch.",
              cat_name="Twitch · Deutsch"),
        _menu("twitch", "Top Live-Streams (Weltweit)", "twitch_top", "all",
              plot="Die aktuell größten Live-Streams weltweit auf Twitch.",
              cat_name="Twitch · Weltweit"),
        _menu("twitch", "Kategorien & Spiele (Top 25)", "twitch_games", "games",
              plot="Beliebte Twitch-Spiele und Kategorien (Just Chatting, IRL, Gaming, Musik …).",
              cat_name="Twitch · Kategorien"),
    ]


def load_twitch_streams(de_only=True, game_name=None):
    if game_name:
        safe_g = game_name.replace('"', '\\"')
        q = (
            '{ game(name: "%s") { streams(first: 30) { edges { node { '
            'title viewersCount previewImageURL(width: 640, height: 360) '
            'game { name } broadcaster { login displayName profileImageURL(width: 300) } '
            '} } } } }' % safe_g
        )
        d = _twitch_gql(q)
        edges = (((d.get("data") or {}).get("game") or {}).get("streams") or {}).get("edges") or []
        lbl = "Twitch · %s" % game_name
    elif de_only:
        q = (
            '{ streams(first: 30, options: {tags: ["%s"]}) { edges { node { '
            'title viewersCount previewImageURL(width: 640, height: 360) '
            'game { name } broadcaster { login displayName profileImageURL(width: 300) } '
            '} } } }' % TWITCH_DE_TAG
        )
        d = _twitch_gql(q)
        edges = (((d.get("data") or {}).get("streams") or {}).get("edges") or [])
        lbl = "Twitch · Deutsch"
    else:
        q = (
            '{ streams(first: 30) { edges { node { '
            'title viewersCount previewImageURL(width: 640, height: 360) '
            'game { name } broadcaster { login displayName profileImageURL(width: 300) } '
            '} } } }'
        )
        d = _twitch_gql(q)
        edges = (((d.get("data") or {}).get("streams") or {}).get("edges") or [])
        lbl = "Twitch · Weltweit"

    out = []
    for e in edges:
        it = _twitch_node_to_item((e or {}).get("node"), cat_label=lbl)
        if it:
            out.append(it)
    return out


def load_twitch_games():
    q = '{ games(first: 25) { edges { node { id name displayName boxArtURL(width: 285, height: 380) viewersCount } } } }'
    d = _twitch_gql(q)
    edges = (((d.get("data") or {}).get("games") or {}).get("edges") or [])
    out = []
    for e in edges:
        nd = (e or {}).get("node") or {}
        nm = (nd.get("name") or "").strip()
        disp = (nd.get("displayName") or nm).strip()
        if not nm:
            continue
        vc = int(nd.get("viewersCount") or 0)
        v_str = "%s Zuschauer" % format(vc, ",").replace(",", ".")
        it = _menu(
            "twitch",
            "%s (%s)" % (disp, v_str),
            "twitch_game",
            nm,
            plot="Live-Streams in der Twitch-Kategorie „%s“ (%s)." % (disp, v_str),
            cat_name="Twitch · Kategorie",
            logo=nd.get("boxArtURL") or "",
        )
        out.append(it)
    return out


def search_twitch(query):
    safe_q = mc_store.to_unicode(query or "").replace('"', '\\"').strip()
    if not safe_q:
        return []
    q = (
        '{ searchFor(userQuery: "%s", platform: "web") { channels { items { '
        'login displayName profileImageURL(width: 300) '
        'stream { title viewersCount previewImageURL(width: 640, height: 360) game { name } } '
        '} } } }' % safe_q
    )
    d = _twitch_gql(q)
    items = (((d.get("data") or {}).get("searchFor") or {}).get("channels") or {}).get("items") or []
    out = []
    for ch in items:
        login = (ch.get("login") or "").strip()
        disp = (ch.get("displayName") or login).strip()
        if not login:
            continue
        st = ch.get("stream")
        if st:
            vc = int(st.get("viewersCount") or 0)
            v_str = "%s Zuschauer" % format(vc, ",").replace(",", ".")
            game = ((st.get("game") or {}).get("name") or "Live").strip()
            ttl = (st.get("title") or disp).strip()
            logo = st.get("previewImageURL") or ch.get("profileImageURL") or ""
            out.append({
                "portal": "twitch",
                "id": "tw_" + login,
                "name": "[LIVE] %s  ·  %s" % (disp, ttl),
                "ch_name": disp,
                "url": "",
                "needs_resolve": "twitch",
                "resolve_arg": login,
                "logo": logo,
                "cat_name": "Twitch · %s" % game,
                "duration": v_str,
                "date": "",
                "epg_now": ttl,
                "epg_next": "Kategorie: %s  ·  %s" % (game, v_str),
                "plot": "LIVE auf Twitch\nStreamer: %s\nKategorie: %s\nZuschauer: %s\n\n%s" % (disp, game, v_str, ttl),
                "is_live": True,
                "is_audio": False,
            })
    return out


def _twitch_usher_best(safe_l, ptype):
    q = (
        'query { streamPlaybackAccessToken(channelName: "%s", '
        'params: {platform: "web", playerBackend: "mediaplayer", playerType: "%s"}) { value signature } }' % (safe_l, ptype)
    )
    hdrs = {"Client-ID": TWITCH_CID}
    if ptype == "embed":
        hdrs["Origin"] = "https://player.twitch.tv"
        hdrs["Referer"] = "https://player.twitch.tv/"
    d = _http_json("https://gql.twitch.tv/gql", payload={"query": q}, headers=hdrs, timeout=10)
    pt = (d.get("data") or {}).get("streamPlaybackAccessToken") or {}
    val = pt.get("value") or ""
    sig = pt.get("signature") or ""
    if not val or not sig:
        return "", False
    usher = "https://usher.ttvnw.net/api/channel/hls/%s.m3u8?allow_source=true&allow_audio_only=true&fast_bread=true&sig=%s&token=%s" % (
        url_quote(mc_store.u8(safe_l)),
        url_quote(mc_store.u8(sig)),
        url_quote(mc_store.u8(val)),
    )
    raw = _http_get(usher, headers={"Origin": "https://player.twitch.tv", "Referer": "https://player.twitch.tv/"}, timeout=10).decode("utf-8", "replace")
    lines = raw.splitlines()
    cands = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith("#EXT-X-STREAM-INF:") and i + 1 < len(lines):
            nxt = lines[i + 1].strip()
            if not nxt or nxt.startswith("#"):
                continue
            rm = re.search(r'RESOLUTION=(\d+)x(\d+)', s)
            bm = re.search(r'BANDWIDTH=(\d+)', s)
            vm = re.search(r'VIDEO="([^"]+)"', s)
            h = int(rm.group(2)) if rm else 0
            bw = int(bm.group(1)) if bm else 0
            vid = vm.group(1) if vm else ""
            if vid == "audio_only" or h == 0:
                continue
            cands.append((h <= 1080, h if h <= 1080 else -h, bw, nxt))
    if cands:
        cands.sort(reverse=True)
        best_u = cands[0][3]
    else:
        best_u = usher
    is_clean = True
    try:
        vp = _http_get(best_u, timeout=6).decode("utf-8", "replace")
        if "twitch-stitched-ad" in vp or (",Amazon|" in vp and ",live" not in vp):
            is_clean = False
    except Exception:
        pass
    return best_u, is_clean


def resolve_twitch(login):
    safe_l = mc_store.to_unicode(login or "").replace('"', '\\"').strip().lower()
    if not safe_l:
        raise RuntimeError("Ungültiger Twitch-Kanal")
    best_u = ""
    for ptype in ("embed", "site"):
        try:
            cand_u, is_clean = _twitch_usher_best(safe_l, ptype)
        except Exception:
            cand_u, is_clean = "", False
        if cand_u:
            if not best_u:
                best_u = cand_u
            if is_clean:
                best_u = cand_u
                break
    if not best_u:
        raise RuntimeError("Kanal „%s“ ist aktuell offline oder nicht verfügbar." % safe_l)

    from .yt import yt_api
    ptok, _ = yt_api.PROXY.register({"mode": "hls", "hls_url": mc_store.u8(best_u), "ua": mc_store.u8(UA), "is_live": True})
    return yt_api.PROXY.prepare_hls(ptok)


# ================================================================ 4) Radio.de, Radio-Browser Genres & ARD Audiothek
_RADIO_GENRES = [
    ("schlager", "Schlager & Volksmusik"),
    ("80s", "80er Hits"),
    ("90s", "90er Hits"),
    ("rock", "Rock & Classic Rock"),
    ("pop", "Pop & Charts"),
    ("techno", "Techno, House & Dance"),
    ("oldies", "Oldies & Goldies"),
    ("hiphop", "Hip-Hop & Rap"),
    ("classical", "Klassik & Kultur"),
    ("news", "Nachrichten & Talk"),
]


def load_webradio_menu():
    out = [
        _menu("radio", "Webradio-Suche (Radio-Browser) …", "search", "radio",
              plot="Suche in der weltweiten Radio-Browser-Datenbank nach deutschen Webradios.",
              cat_name="Radio · Suche"),
        _menu("radio", "Top-Sender Deutschland (Charts)", "radio_top", "DE",
              plot="Die meistgehörten deutschen Radiosender.",
              cat_name="Radio · Top DE"),
        {"name": "── RADIO-GENRES (Radio-Browser) ──", "is_header": True, "portal": "radio"},
    ]
    for tag, title in _RADIO_GENRES:
        out.append(_menu(
            "radio",
            title,
            "radio_genre",
            tag,
            plot="Deutsche Webradio-Sender im Genre „%s“." % title,
            cat_name="Radio · %s" % title,
        ))
    return out


def load_radio_menu():
    out = [{"name": "── RADIO.DE ──", "is_header": True, "portal": "radio"}]
    out.extend(load_radiode_root())
    out.extend([
        {"name": "── WEITERE QUELLEN ──", "is_header": True, "portal": "radio"},
        _menu("radio", "Webradio-Suche (Radio-Browser) …", "search", "radio",
              plot="Suche in der weltweiten Radio-Browser-Datenbank nach deutschen Webradios.",
              cat_name="Radio · Suche"),
        _menu("radio", "Top-Sender Deutschland (Charts)", "radio_top", "DE",
              plot="Die meistgehörten deutschen Radiosender.",
              cat_name="Radio · Top DE"),
        _menu("radio", "ARD Audiothek (Hörspiele, Podcasts & Doku)", "ard_aud", "shows",
              plot="Kostenlose Hörspiele, Wissens-Podcasts & Doku-Reihen der ARD zum direkt anhören.",
              cat_name="ARD Audiothek"),
        {"name": "── RADIO-GENRES (Radio-Browser) ──", "is_header": True, "portal": "radio"},
    ])
    for tag, title in _RADIO_GENRES:
        out.append(_menu(
            "radio",
            title,
            "radio_genre",
            tag,
            plot="Deutsche Webradio-Sender im Genre „%s“." % title,
            cat_name="Radio · %s" % title,
        ))
    return out


# ---------------- Radio.de (Rubriken wie auf der Homepage) ----------------
RDE_API = "https://prod.radio-api.net"
RDE_PAGE = 100
_RDE_TAGS_CACHE = {"ts": 0.0, "tags": None}
_RDE_AZ_CACHE = {"ts": 0.0, "items": None}

_RDE_SPORT_TOPICS = [
    ("sport", "Sport (alle Sportsender)"),
    ("fussball", "Fußball"),
    ("1-bundesliga", "1. Bundesliga (Konferenz & Fanradios)"),
    ("2-bundesliga", "2. Bundesliga"),
    ("3-liga", "3. Liga"),
    ("sport-nachrichten", "Sport-Nachrichten"),
    ("tennis", "Tennis"),
    ("us-sport", "US-Sport (NFL, NBA, NHL, MLB)"),
]

_RDE_DE_REGIONS = [
    ("baden-wuerttemberg", "Baden-Württemberg"),
    ("bavaria", "Bayern"),
    ("berlin", "Berlin"),
    ("brandenburg", "Brandenburg"),
    ("bremen", "Bremen"),
    ("hamburg", "Hamburg"),
    ("hessen", "Hessen"),
    ("mecklenburg-western-pomerania", "Mecklenburg-Vorpommern"),
    ("lower-saxony", "Niedersachsen"),
    ("north-rhine-westphalia", "Nordrhein-Westfalen"),
    ("rhineland-palatinate", "Rheinland-Pfalz"),
    ("saarland", "Saarland"),
    ("saxony", "Sachsen"),
    ("saxony-anhalt", "Sachsen-Anhalt"),
    ("schleswig-holstein", "Schleswig-Holstein"),
    ("thuringia", "Thüringen"),
]


def _rde_json(path, timeout=10):
    return _http_json(RDE_API + path, headers={"Accept-Language": "de-DE"}, timeout=timeout)


def _rde_station_to_item(p, cat_label="Radio.de"):
    if not isinstance(p, dict):
        return None
    streams = p.get("streams") or []
    valid = [s for s in streams if isinstance(s, dict) and s.get("url") and s.get("status") != "INVALID"] or streams
    if not valid or not isinstance(valid[0], dict) or not valid[0].get("url"):
        return None
    u = valid[0]["url"].strip()
    nm = (p.get("name") or "Radio").strip()
    city = (p.get("city") or "").strip()
    genres = ", ".join(p.get("genres") or [])
    topics = ", ".join(p.get("topics") or [])
    desc = (p.get("description") or "").strip()
    logo = (p.get("logo300x300") or p.get("logo630x630") or p.get("logo175x175") or "").strip()
    plot = "Sender: %s\nStadt: %s\nGenres: %s" % (nm, city or "—", genres or "—")
    if topics:
        plot += "\nThemen: %s" % topics
    if desc:
        plot += "\n\n%s" % desc
    return {
        "portal": "radio",
        "id": "rde_" + (p.get("id") or u),
        "name": nm,
        "ch_name": nm,
        "url": u,
        "logo": logo,
        "cat_name": ("%s · %s" % (cat_label, genres)) if genres else cat_label,
        "duration": "Live Radio",
        "date": city,
        "epg_now": nm,
        "epg_next": genres or city or "Radio.de",
        "plot": plot,
        "is_live": True,
        "is_audio": True,
    }


def _rde_stations(d, cat_label):
    out = []
    for p in (d.get("playables") or []):
        it = _rde_station_to_item(p, cat_label)
        if it:
            out.append(it)
    return out


def _rde_more(fk, base_arg, offset, total, label):
    if offset + RDE_PAGE >= total:
        return []
    nxt = offset + RDE_PAGE
    return [_menu(
        "radio",
        "▸ Weitere Sender (%d–%d von %d)" % (nxt + 1, min(total, nxt + RDE_PAGE), total),
        fk,
        "%s|%d" % (base_arg, nxt),
        plot="Nächste Seite: %s" % label,
        cat_name=label,
    )]


def _rde_tags():
    now = time.time()
    with _LOCK:
        if _RDE_TAGS_CACHE["tags"] is not None and (now - _RDE_TAGS_CACHE["ts"]) < 21600:
            return _RDE_TAGS_CACHE["tags"]
    tg = _rde_json("/stations/tags", timeout=12)
    with _LOCK:
        _RDE_TAGS_CACHE["ts"] = now
        _RDE_TAGS_CACHE["tags"] = tg
    return tg


def load_radiode_root():
    return [
        _menu("radio", "Radio.de – Sender suchen …", "search", "radio_de",
              plot="Offizielle Radio.de-Suche nach jedem deutschen oder internationalen Radiosender.",
              cat_name="Radio.de · Suche"),
        _menu("radio", "Top Sender (Top 100 auf radio.de)", "rde_top", "0",
              plot="Die 100 meistgehörten Sender auf radio.de (1LIVE, SWR3, bigFM, ANTENNE BAYERN …).",
              cat_name="Radio.de · Top Sender"),
        _menu("radio", "Podcasts", "rde_pods", "top",
              plot="Die beliebtesten Podcasts auf radio.de mit allen Folgen + Podcast-Suche.",
              cat_name="Radio.de · Podcasts"),
        _menu("radio", "Live Sport", "rde_sport", "sport",
              plot="Bundesliga-Konferenz, Fußball, Fanradios, Tennis & US-Sport live.",
              cat_name="Radio.de · Live Sport"),
        _menu("radio", "Sender aus deiner Region", "rde_region", "local",
              plot="Sender in deiner Nähe (automatisch per Standort) und alle Bundesländer.",
              cat_name="Radio.de · Region"),
        _menu("radio", "Musikrichtungen", "rde_genres", "genres",
              plot="Alle Musikrichtungen von radio.de (Pop, Rock, 80er, Schlager, Techno, Klassik …).",
              cat_name="Radio.de · Musikrichtungen"),
        _menu("radio", "Themen", "rde_topics", "topics",
              plot="Alle Themen von radio.de (Nachrichten, Comedy, Kinder, Hörspiel, Weihnachten …).",
              cat_name="Radio.de · Themen"),
        _menu("radio", "Radio von A–Z", "rde_az", "az",
              plot="Die 1000 beliebtesten deutschen Sender alphabetisch sortiert nach Anfangsbuchstaben.",
              cat_name="Radio.de · A–Z"),
    ]


def _rde_split(arg):
    a = mc_store.to_unicode(arg or "")
    if "|" in a:
        base, off = a.rsplit("|", 1)
        try:
            return base, int(off)
        except Exception:
            return base, 0
    return a, 0


def _rde_by_tag(tag_type, slug, offset, label, fk="rde_tag"):
    d = _rde_json("/stations/by-tag?tagType=%s&slug=%s&count=%d&offset=%d" % (
        url_quote(mc_store.u8(tag_type)), url_quote(mc_store.u8(slug)), RDE_PAGE, offset))
    total = int(d.get("totalCount") or 0)
    return _rde_stations(d, label) + _rde_more(fk, "%s:%s:%s" % (tag_type, slug, label), offset, total, label)


def _rde_podcast_to_folder(p):
    pid = p.get("id") or ""
    if not pid:
        return None
    nm = (p.get("name") or "Podcast").strip()
    cats = ", ".join(p.get("categories") or [])
    author = (p.get("author") or "").strip()
    desc = (p.get("description") or "").strip()
    plot = nm
    if author:
        plot += "\nvon %s" % author
    if cats:
        plot += "\nKategorie: %s" % cats
    if desc:
        plot += "\n\n%s" % desc
    return _menu(
        "radio",
        ("%s  ·  %s" % (nm, cats)) if cats else nm,
        "rde_pod",
        pid,
        plot=plot,
        cat_name="Radio.de Podcast · %s" % (cats or nm),
        logo=(p.get("logo300x300") or p.get("logo630x630") or "").strip(),
    )


def _fmt_pub(v):
    try:
        if isinstance(v, (int, float)) or (mc_store.to_unicode(v).isdigit()):
            ts = int(v)
            if ts > 100000000000:
                ts = ts // 1000
            return mc_store.to_unicode(time.strftime("%d.%m.%Y", time.localtime(ts)))
        s = mc_store.to_unicode(v)
        if len(s) >= 10 and s[4] == "-":
            return "%s.%s.%s" % (s[8:10], s[5:7], s[0:4])
        return s
    except Exception:
        return ""


def _rde_episodes(pid):
    d = _rde_json("/podcasts/episodes/by-podcast-ids?podcastIds=%s&count=50" % url_quote(mc_store.u8(pid)))
    out = []
    for e in (d.get("episodes") or []):
        u = (e.get("url") or "").strip()
        if not u:
            continue
        ttl = (e.get("title") or "Folge").strip()
        show = (e.get("parentTitle") or "Podcast").strip()
        dur_s = 0
        try:
            dur_s = int(e.get("duration") or 0)
        except Exception:
            dur_s = 0
        pdate = _fmt_pub(e.get("publishDate"))
        out.append({
            "portal": "radio",
            "id": "rdep_" + mc_store.to_unicode(e.get("id") or u),
            "name": ttl,
            "ch_name": show,
            "url": u,
            "logo": (e.get("parentLogo300x300") or e.get("parentLogo630x630") or "").strip(),
            "cat_name": "Radio.de Podcast · %s" % show,
            "duration": mc_store.to_unicode(mc_store.fmt_sec(dur_s)) if dur_s > 0 else "Podcast",
            "date": pdate,
            "plot": ("%s (%s)\n\n%s" % (show, pdate, e.get("description") or "")).strip(),
            "is_live": False,
            "is_audio": True,
        })
    return out


def _rde_az_pool():
    now = time.time()
    with _LOCK:
        if _RDE_AZ_CACHE["items"] is not None and (now - _RDE_AZ_CACHE["ts"]) < 3600:
            return _RDE_AZ_CACHE["items"]
    pool = []
    seen = set()
    for off in range(0, 1000, RDE_PAGE):
        try:
            d = _rde_json("/stations/by-tag?tagType=countries&slug=germany&count=%d&offset=%d" % (RDE_PAGE, off), timeout=12)
        except Exception:
            break
        rows = d.get("playables") or []
        for p in rows:
            it = _rde_station_to_item(p, "Radio.de · A–Z")
            if it and it["id"] not in seen:
                seen.add(it["id"])
                pool.append(it)
        if len(rows) < RDE_PAGE:
            break
    pool.sort(key=lambda x: (x.get("name") or "").lower())
    with _LOCK:
        _RDE_AZ_CACHE["ts"] = now
        _RDE_AZ_CACHE["items"] = pool
    return pool


def _az_key(name):
    c = (name or "#").strip()[:1].upper()
    c = {"Ä": "A", "Ö": "O", "Ü": "U"}.get(c, c)
    return c if ("A" <= c <= "Z") else "0–9"


def load_radiode_folder(fk, arg):
    if fk == "rde_top":
        _b, off = _rde_split(arg)
        d = _rde_json("/stations/list-by-system-name?systemName=STATIONS_TOP&count=%d&offset=%d" % (RDE_PAGE, off))
        return _rde_stations(d, "Radio.de · Top Sender")

    if fk == "rde_tag":
        base, off = _rde_split(arg)
        parts = base.split(":", 2)
        if len(parts) < 2:
            return []
        label = parts[2] if len(parts) > 2 else "Radio.de"
        return _rde_by_tag(parts[0], parts[1], off, label)

    if fk == "rde_pods":
        d = _rde_json("/podcasts/list-by-system-name?systemName=PODCASTS_TOP&count=100")
        out = [_menu("radio", "Podcast suchen …", "search", "radio_de_pod",
                     plot="Suche in allen Podcasts auf radio.de.", cat_name="Radio.de · Podcast-Suche"),
               {"name": "── TOP-PODCASTS ──", "is_header": True, "portal": "radio"}]
        for p in (d.get("playables") or []):
            f = _rde_podcast_to_folder(p)
            if f:
                out.append(f)
        return out

    if fk == "rde_pod":
        return _rde_episodes(arg)

    if fk == "rde_sport":
        tg = _rde_tags()
        counts = dict((t.get("slug"), int(t.get("count") or 0)) for t in (tg.get("topics") or []))
        out = []
        for slug, title in _RDE_SPORT_TOPICS:
            cnt = counts.get(slug, 0)
            if slug in counts and cnt <= 0:
                continue
            out.append(_menu("radio", ("%s (%d)" % (title, cnt)) if cnt else title, "rde_tag",
                             "topics:%s:Live Sport · %s|0" % (slug, title),
                             plot="Live-Sport auf radio.de: %s" % title, cat_name="Radio.de · Live Sport"))
        return out

    if fk == "rde_region":
        out = []
        try:
            d = _rde_json("/stations/local?count=%d" % RDE_PAGE)
            local = _rde_stations(d, "Radio.de · In deiner Nähe")
        except Exception:
            local = []
        out.append({"name": "── BUNDESLÄNDER ──", "is_header": True, "portal": "radio"})
        tg = _rde_tags()
        counts = dict((t.get("slug"), int(t.get("count") or 0)) for t in (tg.get("regions") or []))
        for slug, title in _RDE_DE_REGIONS:
            cnt = counts.get(slug, 0)
            out.append(_menu("radio", ("%s (%d)" % (title, cnt)) if cnt else title, "rde_tag",
                             "regions:%s:Region · %s|0" % (slug, title),
                             plot="Radiosender aus %s." % title, cat_name="Radio.de · Region"))
        if local:
            out.append({"name": "── IN DEINER NÄHE ──", "is_header": True, "portal": "radio"})
            out.extend(local)
        return out

    if fk in ("rde_genres", "rde_topics"):
        tg = _rde_tags()
        key = "genres" if fk == "rde_genres" else "topics"
        lbl = "Musikrichtung" if fk == "rde_genres" else "Thema"
        rows = [t for t in (tg.get(key) or []) if int(t.get("count") or 0) > 0 and t.get("slug")]
        if fk == "rde_genres":
            rows.sort(key=lambda t: -int(t.get("count") or 0))
        else:
            rows.sort(key=lambda t: (t.get("name") or "").lower())
        out = []
        for t in rows:
            nm = (t.get("name") or t.get("slug")).strip()
            out.append(_menu("radio", "%s (%d)" % (nm, int(t.get("count") or 0)), "rde_tag",
                             "%s:%s:%s · %s|0" % (key, t["slug"], lbl, nm),
                             plot="%s „%s“ auf radio.de (%d Sender)." % (lbl, nm, int(t.get("count") or 0)),
                             cat_name="Radio.de · %s" % lbl))
        return out

    if fk == "rde_az":
        pool = _rde_az_pool()
        counts = {}
        for it in pool:
            k = _az_key(it.get("name"))
            counts[k] = counts.get(k, 0) + 1
        out = []
        for k in ["0–9"] + [chr(c) for c in range(ord("A"), ord("Z") + 1)]:
            if counts.get(k):
                out.append(_menu("radio", "%s  (%d Sender)" % (k, counts[k]), "rde_letter", k,
                                 plot="Deutsche Radiosender mit „%s“." % k, cat_name="Radio.de · A–Z"))
        return out

    if fk == "rde_letter":
        k = mc_store.to_unicode(arg or "")
        return [it for it in _rde_az_pool() if _az_key(it.get("name")) == k]

    return []


def search_radiode_podcasts(query):
    q = url_quote(mc_store.u8((query or "").strip()))
    if not q:
        return []
    d = _rde_json("/podcasts/search?query=%s&count=50" % q)
    out = []
    for p in (d.get("playables") or []):
        f = _rde_podcast_to_folder(p)
        if f:
            out.append(f)
    return out


def search_radiode(query):
    q = url_quote(mc_store.u8((query or "").strip()))
    if not q:
        return []
    d = _rde_json("/stations/search?query=%s&count=50" % q)
    return _rde_stations(d, "Radio.de")


def load_radiobrowser_by_tag(tag):
    rows = _http_json(
        "https://de1.api.radio-browser.info/json/stations/search?countrycode=DE&tag=%s&hidebroken=true&order=votes&reverse=true&limit=60" % url_quote(mc_store.u8(tag)),
        timeout=10,
    )
    from . import portale
    return portale._radio_rows_to_items(rows)


def load_ard_audiothek_shows():
    q = "{ programSets(first: 40) { nodes { id title synopsis numberOfElements image { url1X1 } publicationService { title } } } }"
    d = _http_json("https://api.ardaudiothek.de/graphql", payload={"query": q}, timeout=10)
    nodes = (((d.get("data") or {}).get("programSets") or {}).get("nodes") or [])
    out = []
    for n in nodes:
        sid = n.get("id") or ""
        ttl = (n.get("title") or "ARD Audiothek").strip()
        if not sid:
            continue
        svc = ((n.get("publicationService") or {}).get("title") or "ARD").strip()
        cnt = int(n.get("numberOfElements") or 0)
        img = ((n.get("image") or {}).get("url1X1") or "").replace("{width}", "400")
        out.append(_menu(
            "ard_aud",
            "%s (%s · %d Folgen)" % (ttl, svc, cnt) if cnt else ("%s (%s)" % (ttl, svc)),
            "ard_aud_show",
            str(sid),
            plot=(n.get("synopsis") or ttl).strip(),
            cat_name="ARD Audiothek · %s" % svc,
            logo=img,
        ))
    return out


def load_ard_audiothek_episodes(show_id):
    safe_id = mc_store.to_unicode(show_id or "").replace('"', '\\"').strip()
    q = (
        '{ programSet(id: "%s") { title items(first: 40) { nodes { id title synopsis duration publishDate '
        'image { url1X1 } audios { url mimeType } } } } }' % safe_id
    )
    d = _http_json("https://api.ardaudiothek.de/graphql", payload={"query": q}, timeout=10)
    ps = ((d.get("data") or {}).get("programSet") or {})
    show_t = (ps.get("title") or "ARD Audiothek").strip()
    nodes = ((ps.get("items") or {}).get("nodes") or [])
    out = []
    for it in nodes:
        auds = it.get("audios") or []
        if not auds or not auds[0].get("url"):
            continue
        dur_s = int(it.get("duration") or 0)
        ttl = (it.get("title") or "Folge").strip()
        img = ((it.get("image") or {}).get("url1X1") or "").replace("{width}", "400")
        pdate = (it.get("publishDate") or "")[:10]
        out.append({
            "portal": "ard_aud",
            "id": "aud_" + str(it.get("id") or ttl),
            "name": ttl,
            "ch_name": show_t,
            "url": auds[0]["url"],
            "logo": img,
            "cat_name": "ARD Audiothek · %s" % show_t,
            "duration": mc_store.to_unicode(mc_store.fmt_sec(dur_s)) if dur_s > 0 else "Audio",
            "date": pdate,
            "plot": ("%s (%s)\n\n%s" % (show_t, pdate, it.get("synopsis") or "")).strip(),
            "is_live": False,
            "is_audio": True,
        })
    return out


# ================================================================ 5) Gratis Live-TV (FAST) Menü & Resolver
def load_fast_tv_menu():
    return [
        _menu("pluto", "Pluto TV (Deutschland · mit Live-EPG)", "pluto_root", "de",
              plot="Über 200 kostenlose deutsche Live-Sender nach Kategorien (Filme, Serien, Crime, Dokus, Comedy, Sport) inkl. EPG.",
              cat_name="Pluto TV · DE"),
        _menu("samsung", "Samsung TV Plus (Deutschland · mit Live-EPG)", "samsung_root", "de",
              plot="Über 220 kostenlose deutsche Sender von Samsung TV Plus nach Kategorien inkl. Live-EPG.",
              cat_name="Samsung TV Plus · DE"),
        _menu("tcl", "TCL Channel / TCL TV+ (Deutschland & Int. · mit Live-EPG)", "tcl_root", "de",
              plot="Die kostenlosen FAST-TV-Sender von TCL Smart-TVs (Deutschland & TCL TV+ Filme/Crime/Dokus) – automatisch auf Erreichbarkeit geprüft.",
              cat_name="TCL Channel"),
        _menu("rakuten", "Rakuten TV (Deutschland · mit Live-EPG)", "rakuten_root", "de",
              plot="Über 150 kostenlose deutsche Rakuten-TV-Kanäle (Spielfilme, Serien, Dokus, Sport & Musik) inkl. Live-EPG.",
              cat_name="Rakuten TV · DE"),
        _menu("lg", "LG Channels (Deutschland · mit Live-EPG)", "lg_root", "de",
              plot="Über 200 kostenlose deutsche LG-Smart-TV-Sender (Filme, Crime, Comedy, Wissen & Musik) inkl. Live-EPG.",
              cat_name="LG Channels · DE"),
        _menu("plex", "Plex Free Live-TV (International · UK, US, FR, ES · mit EPG)", "plex_root", "all",
              plot="Kostenlose internationale Plex Live-Kanäle (UK, USA, Kanada, Frankreich, Spanien, Australien – ohne deutschen Plex-Feed) inkl. EPG.",
              cat_name="Plex TV"),
    ]


def resolve_live_stream(item):
    if not item:
        return ""
    nr = item.get("needs_resolve") or ""
    ra = item.get("resolve_arg")
    if nr == "pluto" and isinstance(ra, dict):
        return resolve_pluto(ra.get("cid") or "", ra.get("fallback") or "")
    if nr == "twitch":
        return resolve_twitch(ra or "")
    if nr == "redirect":
        return resolve_redirect(ra or "")
    return item.get("url") or ""


# ================================================================ 6) Sport-Hub (Live-Sport-TV mit EPG + Mediatheken + Sportradio)
_SPORT_KW_RE = re.compile(
    r"(?i)\b(sport|sports|dazn|fifa|fußball|fussball|bundesliga|football|soccer|tennis|golf|poker|wpt|"
    r"billiard|snooker|dart|darts|red\s*bull|motorvision|motorsport|motor\s*sport|racing|race|formel|formula|"
    r"fight|mma|ufc|glory|wrestling|wwe|impact|boxen|boxing|surf|waves|sail|outdoor|extreme|ski|biathlon|"
    r"nba|nfl|nhl|mlb|handball|basketball|eishockey|dyn|df1|equidia|pferde|angeln|fishing)\b"
)


def _is_sport_channel(it):
    cat = mc_store.to_unicode(it.get("cat_name") or "")
    nm = mc_store.to_unicode(it.get("ch_name") or it.get("name") or "")
    return bool(_SPORT_KW_RE.search(cat) or _SPORT_KW_RE.search(nm))


def load_fast_sport_channels():
    buckets = {}
    lock = threading.Lock()
    sources = [
        ("samsung", lambda: load_samsung_category("__ALL__")),
        ("pluto", lambda: load_pluto_category("__ALL__")),
        ("rakuten", lambda: load_rakuten_category("__ALL__")),
        ("lg", lambda: load_lg_category("__ALL__")),
        ("tcl", lambda: load_tcl_category("__ALL__")),
    ]

    def _run_src(key, fn):
        try:
            rows = [x for x in (fn() or []) if _is_sport_channel(x)]
        except Exception:
            rows = []
        with lock:
            buckets[key] = rows

    threads = []
    for k, fn in sources:
        t = threading.Thread(target=_run_src, args=(k, fn))
        t.daemon = True
        t.start()
        threads.append(t)
    for t in threads:
        t.join(10.0)

    out = []
    seen_names = set()
    brand_map = {
        "samsung": "Samsung",
        "pluto": "Pluto TV",
        "rakuten": "Rakuten",
        "lg": "LG",
        "tcl": "TCL",
    }
    for k, _fn in sources:
        b_lbl = brand_map.get(k, k)
        for it in (buckets.get(k) or []):
            base_nm = mc_store.to_unicode(it.get("ch_name") or it.get("name") or "").strip()
            nk = _norm_fast_key(base_nm)
            if not nk:
                continue
            row = dict(it)
            if nk in seen_names:
                row["ch_name"] = "%s [%s]" % (base_nm, b_lbl)
                row["name"] = row["ch_name"]
            else:
                seen_names.add(nk)
            out.append(row)
    out.sort(key=lambda x: (0 if x.get("epg_now") else 1, (x.get("ch_name") or x.get("name") or "").lower()))
    return out


def load_sport_menu():
    return [
        {"name": "── LIVE-SPORT TV & RADIO ──", "is_header": True, "portal": "sport"},
        _menu("sport", "Alle kostenlosen Live-Sport-Sender (mit Live-EPG)", "sport_fast_live", "all",
              plot="Alle freien Sport-TV-Sender aus Samsung TV Plus, Pluto TV, Rakuten TV, LG Channels & TCL Channel gebündelt mit laufender Sendung (DAZN Fast/Rise, SPORT1, Red Bull TV, FIFA+, Motorvision, More Than Sports, Tennis, Billiard, Poker …).",
              cat_name="Sport · Gratis Live-TV"),
        _menu("radio", "Live-Sportradio & Bundesliga-Konferenz (Radio.de)", "rde_sport", "sport",
              plot="1. Bundesliga, 2. Bundesliga, 3. Liga, Fanradios, Fußball, Tennis & US-Sport live im Audio-Stream.",
              cat_name="Sport · Live-Radio"),
        {"name": "── SPORT-MEDIATHEKEN & HIGHLIGHTS ──", "is_header": True, "portal": "sport"},
        _menu("sport", "ARD Sportschau (Aktuelle Sendungen & Highlights)", "sport_mvw", {"ch": "ARD", "q": "Sportschau"},
              plot="Alle aktuellen Sportschau-Sendungen, Bundesliga, Wintersport & Zusammenfassungen aus der ARD Mediathek.",
              cat_name="Sport · ARD Sportschau"),
        _menu("sport", "ZDF sportstudio (Reportagen & Highlights)", "sport_mvw", {"ch": "ZDF", "q": "sportstudio"},
              plot="Das aktuelle sportstudio, sportstudio reportage & Live-Mitschnitte aus der ZDF Mediathek.",
              cat_name="Sport · ZDF sportstudio"),
        _menu("sport", "Fußball & Bundesliga (Alle Mediatheken)", "sport_mvw", {"ch": "", "q": "Fußball"},
              plot="Fußball-Sendungen, Pokal, Bundesliga & Dokus aus ARD, ZDF, 3sat, BR, WDR, NDR, SWR, MDR, ORF & SRF.",
              cat_name="Sport · Fußball"),
        _menu("sport", "Wintersport, Biathlon & Skispringen", "sport_mvw", {"ch": "", "q": "Wintersport"},
              plot="Aktuelle Wintersport-Übertragungen & Highlights aus ARD, ZDF, ORF & SRF.",
              cat_name="Sport · Wintersport"),
        _menu("sport", "ORF Sport & SRF Sport (Österreich / Schweiz)", "sport_mvw", {"ch": "ORF", "q": "Sport"},
              plot="Aktuelle Sportsendungen aus Österreich und der Schweiz.",
              cat_name="Sport · ORF / SRF"),
        _menu("sport", "YouTube Sport-Highlights (1080p · Bundesliga, CL, F1, Darts)", "yt_inline_query",
              {"q": "sport highlights deutsch bundesliga champions league formel 1", "live": False, "label": "Sport-Highlights"},
              plot="Aktuelle deutschsprachige Sport-Highlights auf YouTube in bis zu 1080p Full-HD.",
              cat_name="Sport · YouTube 1080p"),
        _menu("sport", "YouTube Live-Sport & Events (Jetzt Live)", "yt_inline_query",
              {"q": "sport live deutsch stream", "live": True, "label": "Live-Sport"},
              plot="Aktuell laufende Sport-Livestreams auf YouTube.",
              cat_name="Sport · YouTube Live"),
        _menu("sport", "Sport-Sendung in Mediatheken suchen …", "search", "sport_mvw",
              plot="Gezielt nach einer Sportart, Mannschaft oder Sendung in allen Mediatheken suchen.",
              cat_name="Sport · Suche"),
    ]


# ================================================================ 7) Podcasts & Hörbücher (ARD Audiothek + Apple/RSS + Radio.de)
_ITUNES_GENRES = [
    ("", "Top 50 Podcasts Deutschland (Charts)"),
    ("1488", "True Crime (Kriminalfälle)"),
    ("1303", "Comedy & Unterhaltung"),
    ("1489", "Nachrichten & Politik"),
    ("1545", "Sport & Fußball"),
    ("1533", "Wissen & Wissenschaft"),
    ("1462", "Geschichte & Zeitgeschehen"),
    ("1318", "Technik & Digitales"),
    ("1324", "Gesellschaft, Kultur & Talk"),
    ("1512", "Gesundheit & Fitness"),
]

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(txt):
    if not txt:
        return ""
    s = mc_store.to_unicode(txt)
    s = re.sub(r"(?i)<\s*(br|p|/p|li)\s*/?\s*>", "\n", s)
    s = _HTML_TAG_RE.sub("", s)
    for k, v in (("&amp;", "&"), ("&quot;", '"'), ("&#39;", "'"), ("&apos;", "'"), ("&lt;", "<"), ("&gt;", ">"), ("&nbsp;", " ")):
        s = s.replace(k, v)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def load_podcasts_menu():
    out = [
        _menu("podcast", "Podcast suchen (alle freien RSS-Podcasts) …", "search", "itunes_pod",
              plot="Durchsucht das komplette deutsche & internationale Podcast-Verzeichnis (werbefreie Original-RSS-Feeds).",
              cat_name="Podcasts · Suche"),
        {"name": "── HÖRBÜCHER & HÖRSPIELE (ARD AUDIOTHEK) ──", "is_header": True, "portal": "ard_aud"},
        _menu("ard_aud", "Hörbücher & Lesungen", "ard_aud_cat", "42914713",
              plot="Komplette Hörbücher, Romane und Lesungen kostenlos und werbefrei aus der ARD Audiothek.",
              cat_name="ARD Audiothek · Hörbücher"),
        _menu("ard_aud", "Hörspiele & Krimis", "ard_aud_cat", "42914712",
              plot="ARD Radio-Tatort, Krimi-Hörspiele, Science-Fiction & Literatur-Hörspiele.",
              cat_name="ARD Audiothek · Hörspiele"),
        _menu("ard_aud", "True Crime & Doku-Podcasts (ARD)", "ard_aud_cat", "63764892",
              plot="Spannende echte Kriminalfälle und investigative Serien der ARD.",
              cat_name="ARD Audiothek · True Crime"),
        _menu("ard_aud", "Alle 18 Rubriken der ARD Audiothek", "ard_aud_cats", "all",
              plot="Wissen, Geschichte, Politik, Comedy, Kinder-Hörspiele, Musik & mehr aus der ARD Audiothek.",
              cat_name="ARD Audiothek · Rubriken"),
        {"name": "── TOP-PODCASTS DEUTSCHLAND (RSS-CHARTS) ──", "is_header": True, "portal": "podcast"},
    ]
    for gid, gtitle in _ITUNES_GENRES:
        out.append(_menu(
            "podcast",
            gtitle,
            "itunes_top",
            gid,
            plot="Die aktuell beliebtesten deutschen Podcasts in der Rubrik „%s“ (direkt über den Original-RSS-Feed)." % gtitle,
            cat_name="Podcasts · %s" % gtitle,
        ))
    out.append(_menu(
        "radio",
        "Radio.de Top-100 Podcasts",
        "rde_pods",
        "top",
        plot="Top-100 Podcast-Charts und Suche über radio.de.",
        cat_name="Radio.de · Podcasts",
    ))
    return out


def load_ard_audiothek_categories():
    q = "{ editorialCategories { nodes { id title } } }"
    d = _http_json("https://api.ardaudiothek.de/graphql", payload={"query": q}, timeout=10)
    nodes = (((d.get("data") or {}).get("editorialCategories") or {}).get("nodes") or [])
    out = []
    for n in nodes:
        cid = mc_store.to_unicode(n.get("id") or "").strip()
        ttl = mc_store.to_unicode(n.get("title") or "").strip()
        if not cid or not ttl:
            continue
        out.append(_menu(
            "ard_aud",
            ttl,
            "ard_aud_cat",
            cid,
            plot="ARD Audiothek Rubrik „%s“." % ttl,
            cat_name="ARD Audiothek · %s" % ttl,
        ))
    return out


def load_ard_audiothek_category(cat_id):
    safe_id = mc_store.to_unicode(cat_id or "").replace('"', '\\"').strip()
    q = (
        '{ editorialCategory(id: "%s") { title programSets(first: 50) { nodes { '
        'id title synopsis numberOfElements image { url1X1 } publicationService { title } } } } }' % safe_id
    )
    d = _http_json("https://api.ardaudiothek.de/graphql", payload={"query": q}, timeout=10)
    ec = ((d.get("data") or {}).get("editorialCategory") or {})
    nodes = ((ec.get("programSets") or {}).get("nodes") or [])
    out = []
    for n in nodes:
        sid = n.get("id") or ""
        ttl = (n.get("title") or "ARD Audiothek").strip()
        if not sid:
            continue
        svc = ((n.get("publicationService") or {}).get("title") or "ARD").strip()
        cnt = int(n.get("numberOfElements") or 0)
        img = ((n.get("image") or {}).get("url1X1") or "").replace("{width}", "400")
        out.append(_menu(
            "ard_aud",
            "%s (%s · %d Folgen)" % (ttl, svc, cnt) if cnt else ("%s (%s)" % (ttl, svc)),
            "ard_aud_show",
            str(sid),
            plot=(n.get("synopsis") or ttl).strip(),
            cat_name="ARD Audiothek · %s" % svc,
            logo=img,
        ))
    return out


def load_itunes_top_podcasts(genre_id=""):
    gid = mc_store.to_unicode(genre_id or "").strip()
    if gid:
        u = "https://itunes.apple.com/de/rss/toppodcasts/limit=50/genre=%s/json" % url_quote(mc_store.u8(gid))
    else:
        u = "https://itunes.apple.com/de/rss/toppodcasts/limit=50/json"
    d = _http_json(u, timeout=10)
    entries = ((d.get("feed") or {}).get("entry") or [])
    if isinstance(entries, dict):
        entries = [entries]
    out = []
    for idx, e in enumerate(entries, 1):
        pid = (((e.get("id") or {}).get("attributes") or {}).get("im:id") or "").strip()
        nm = ((e.get("im:name") or {}).get("label") or "Podcast").strip()
        art = ((e.get("im:artist") or {}).get("label") or "").strip()
        summ = ((e.get("summary") or {}).get("label") or "").strip()
        cat = (((e.get("category") or {}).get("attributes") or {}).get("label") or "Podcast").strip()
        imgs = e.get("im:image") or []
        logo = (imgs[-1].get("label") if imgs and isinstance(imgs[-1], dict) else "") or ""
        if not pid:
            continue
        plot = nm
        if art:
            plot += "\nvon %s" % art
        if summ:
            plot += "\n\n%s" % _strip_html(summ)
        out.append(_menu(
            "podcast",
            "%d. %s" % (idx, nm),
            "itunes_pod_eps",
            {"id": pid, "name": nm, "logo": logo},
            plot=plot,
            cat_name="Podcast · %s" % cat,
            logo=logo,
        ))
    return out


def search_itunes_podcasts(query):
    q = url_quote(mc_store.u8((query or "").strip()))
    if not q:
        return []
    d = _http_json("https://itunes.apple.com/search?media=podcast&country=DE&limit=50&term=%s" % q, timeout=10)
    out = []
    for r in (d.get("results") or []):
        feed = (r.get("feedUrl") or "").strip()
        pid = str(r.get("collectionId") or "").strip()
        if not feed and not pid:
            continue
        nm = (r.get("collectionName") or r.get("trackName") or "Podcast").strip()
        art = (r.get("artistName") or "").strip()
        gen = (r.get("primaryGenreName") or "Podcast").strip()
        cnt = int(r.get("trackCount") or 0)
        logo = (r.get("artworkUrl600") or r.get("artworkUrl100") or "").strip()
        lbl = ("%s  ·  %s (%d)" % (nm, art, cnt)) if (art and cnt) else (("%s  ·  %s" % (nm, art)) if art else nm)
        out.append(_menu(
            "podcast",
            lbl,
            "itunes_pod_eps",
            {"id": pid, "feed": feed, "name": nm, "logo": logo},
            plot="%s\nvon %s\nGenre: %s (%d Folgen)" % (nm, art or "—", gen, cnt),
            cat_name="Podcast · %s" % gen,
            logo=logo,
        ))
    return out


def _local_tag(tag):
    if not tag:
        return ""
    return tag.split("}", 1)[-1] if "}" in tag else tag


def load_podcast_rss_episodes(arg):
    info = arg if isinstance(arg, dict) else {"id": mc_store.to_unicode(arg or "")}
    feed_url = mc_store.to_unicode(info.get("feed") or "").strip()
    pid = mc_store.to_unicode(info.get("id") or "").strip()
    show_nm = mc_store.to_unicode(info.get("name") or "Podcast").strip()
    show_logo = mc_store.to_unicode(info.get("logo") or "").strip()

    if not feed_url and pid:
        lk = _http_json("https://itunes.apple.com/lookup?id=%s&country=DE" % url_quote(mc_store.u8(pid)), timeout=10)
        res = lk.get("results") or []
        if res and isinstance(res[0], dict):
            feed_url = (res[0].get("feedUrl") or "").strip()
            if not show_nm or show_nm == "Podcast":
                show_nm = (res[0].get("collectionName") or show_nm).strip()
            if not show_logo:
                show_logo = (res[0].get("artworkUrl600") or res[0].get("artworkUrl100") or "").strip()
    if not feed_url:
        raise RuntimeError("Kein RSS-Feed für diesen Podcast gefunden.")

    raw = _http_get(feed_url, timeout=14)
    try:
        root = ET.fromstring(raw)
    except Exception:
        # Sanitize stray control chars in broken feeds
        cleaned_xml = re.sub(b"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", raw)
        root = ET.fromstring(cleaned_xml)

    ch_node = None
    for el in root.iter():
        if _local_tag(el.tag) == "channel":
            ch_node = el
            break
    if ch_node is None:
        ch_node = root

    for c in list(ch_node):
        lt = _local_tag(c.tag)
        if lt == "title" and (c.text or "").strip() and show_nm == "Podcast":
            show_nm = mc_store.to_unicode(c.text).strip()
        elif lt == "image" and not show_logo:
            href = c.attrib.get("href") or ""
            if href:
                show_logo = mc_store.to_unicode(href).strip()
            else:
                for sub in list(c):
                    if _local_tag(sub.tag) == "url" and (sub.text or "").strip():
                        show_logo = mc_store.to_unicode(sub.text).strip()
                        break

    out = []
    for item in ch_node.iter():
        if _local_tag(item.tag) != "item":
            continue
        ttl = ""
        audio_u = ""
        desc = ""
        dur_txt = ""
        pub_txt = ""
        ep_logo = ""
        for sub in list(item):
            lt = _local_tag(sub.tag)
            if lt == "title" and not ttl:
                ttl = mc_store.to_unicode(sub.text or "").strip()
            elif lt == "enclosure" and not audio_u:
                u_cand = (sub.attrib.get("url") or "").strip()
                if u_cand:
                    audio_u = mc_store.to_unicode(u_cand)
            elif lt in ("description", "summary", "encoded") and len(sub.text or "") > len(desc):
                desc = mc_store.to_unicode(sub.text or "")
            elif lt == "duration" and not dur_txt:
                raw_d = mc_store.to_unicode(sub.text or "").strip()
                if raw_d.isdigit():
                    dur_txt = mc_store.to_unicode(mc_store.fmt_sec(int(raw_d)))
                else:
                    dur_txt = raw_d
            elif lt == "pubDate" and not pub_txt:
                pub_txt = mc_store.to_unicode(sub.text or "").strip()[:16]
            elif lt == "image" and not ep_logo:
                ep_logo = mc_store.to_unicode(sub.attrib.get("href") or "").strip()
        if not audio_u:
            continue
        clean_desc = _strip_html(desc)
        out.append({
            "portal": "podcast",
            "id": "pod_" + mc_store.to_unicode(audio_u[-48:]),
            "name": ttl or "Folge",
            "ch_name": show_nm,
            "url": audio_u,
            "logo": ep_logo or show_logo,
            "cat_name": "Podcast · %s" % show_nm,
            "duration": dur_txt or "Podcast",
            "date": pub_txt,
            "plot": ("%s (%s)\n\n%s" % (show_nm, pub_txt, clean_desc)).strip() if pub_txt else ("%s\n\n%s" % (show_nm, clean_desc)).strip(),
            "is_live": False,
            "is_audio": True,
        })
        if len(out) >= 80:
            break
    return out


# ================================================================ 8) Live-Cams & Welt (24/7 Live-Streams in 1080p)
def load_live_cams_menu():
    return [
        _menu("cams", "Häfen, Schiffe & Küsten (Hamburg, Nord-/Ostsee, Venedig)", "yt_inline_query",
              {"q": "live webcam hafen schiffe elbe nordsee ostsee port", "live": True, "label": "Häfen & Küsten Live"},
              plot="24/7 Live-Webcams aus Häfen, Elbe, Nord- & Ostsee, Kreuzfahrtschiffe und Küstenorten.",
              cat_name="Live-Cams · Häfen & Meer"),
        _menu("cams", "Alpen, Berge & Panoramen (24/7 Live)", "yt_inline_query",
              {"q": "live webcam alpen berge panorama schweiz österreich bayern", "live": True, "label": "Alpen & Berge Live"},
              plot="Live-Panoramakameras aus den Alpen (Bayern, Österreich, Schweiz, Südtirol).",
              cat_name="Live-Cams · Alpen & Berge"),
        _menu("cams", "Flughäfen & Runway-Spotting (24/7 Live)", "yt_inline_query",
              {"q": "airport live cam runway plane spotting", "live": True, "label": "Airport Live-Cams"},
              plot="Starts und Landungen live an internationalen Flughäfen mit Funk & Rollfeld-Blick.",
              cat_name="Live-Cams · Flughäfen"),
        _menu("cams", "Weltall, ISS & Erde von oben (NASA / Space Live)", "yt_inline_query",
              {"q": "earth from space iss live nasa starbase", "live": True, "label": "Weltall & ISS Live"},
              plot="Live-Blick aus dem Orbit auf die Erde, ISS-Außenkameras & Raumfahrt-Livestreams.",
              cat_name="Live-Cams · Weltall"),
        _menu("cams", "Strände, Inseln & Sonne (24/7 Live)", "yt_inline_query",
              {"q": "beach live cam ocean tropic 4k", "live": True, "label": "Strände Live"},
              plot="Entspannende Live-Strandkameras mit Meeresrauschen aus aller Welt.",
              cat_name="Live-Cams · Strände"),
        _menu("cams", "Tiere, Safari & Natur-Webcams (24/7 Live)", "yt_inline_query",
              {"q": "wildlife safari animal live cam waterhole", "live": True, "label": "Natur & Tiere Live"},
              plot="Afrikanische Wasserlöcher, Vogelnester, Aquarien & Wildtier-Kameras live.",
              cat_name="Live-Cams · Tiere & Natur"),
        _menu("cams", "Weltstädte 24/7 (Tokio, New York, London, Venedig)", "yt_inline_query",
              {"q": "live webcam city 24/7 tokyo new york times square venice", "live": True, "label": "Weltstädte Live"},
              plot="Berühmte Plätze und Skylines weltweit rund um die Uhr live.",
              cat_name="Live-Cams · Weltstädte"),
        _menu("cams", "Eisenbahn & Bahnhöfe / Railcams (24/7 Live)", "yt_inline_query",
              {"q": "railcam live train webcam", "live": True, "label": "Railcams Live"},
              plot="Live-Kameras an Bahnstrecken, Gebirgsbahnen und Knotenbahnhöfen.",
              cat_name="Live-Cams · Eisenbahn"),
        _menu("cams", "Beliebige Live-Webcam weltweit suchen …", "search", "yt_live_cam",
              plot="Nach jedem Ort, Land, Flughafen oder Hafen als Live-Webcam suchen.",
              cat_name="Live-Cams · Suche"),
    ]


def load_yt_inline_query(arg):
    from .yt import yt_api
    if isinstance(arg, dict):
        q = arg.get("q") or "live webcam"
        only_live = bool(arg.get("live"))
        lbl = arg.get("label") or "YouTube"
    else:
        q = mc_store.to_unicode(arg or "live")
        only_live = False
        lbl = "YouTube"
    params = "EgJAAQ%3D%3D" if only_live else ""
    vids = yt_api.search_youtube(q, params=params, cat_label=lbl)
    out = []
    for v in (vids or []):
        if not isinstance(v, dict) or not v.get("videoId"):
            continue
        is_lv = bool(v.get("is_live") or only_live)
        v_copy = dict(v)
        v_copy["is_live"] = is_lv
        ch_lbl = mc_store.to_unicode(v.get("channel") or "").strip()
        out.append({
            "portal": "yt",
            "mc_kind": "yt_video",
            "id": "yt:%s" % v["videoId"],
            "name": v.get("name") or "Live",
            "logo": v.get("logo") or "",
            "cat_name": ("%s · %s" % (lbl, ch_lbl)) if ch_lbl else lbl,
            "duration": "LIVE" if is_lv else (v.get("duration") or "HD"),
            "plot": v.get("plot") or v.get("name") or "",
            "is_live": is_lv,
            "yt_raw": v_copy,
        })
    return out


def search_yt_live_cams(query):
    q = mc_store.to_unicode(query or "").strip()
    if not q:
        return []
    return load_yt_inline_query({"q": "%s live webcam cam" % q, "live": True, "label": "Live-Cam: %s" % q})


