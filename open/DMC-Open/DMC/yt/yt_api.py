# -*- coding: utf-8 -*-
"""
Stabile YouTube-API + Chunked-Range-Proxy + FFmpeg-MPEGTS-Muxer für DreamOS (Python 2.7 / aarch64).
- Suche, Kategorien, Ähnliche Videos & Kanal-Videos über youtubei/v1 (kein API-Key nötig)
- Stream-Auflösung via IOS / ANDROID Client + 512-KB-Range-Proxy (verhindert 403 Forbidden)
- 1080p/720p H.264 + AAC Hardware-kompatibles Live-Muxing via /usr/bin/ffmpeg mit Seek (-ss) & Live-HLS
"""
from __future__ import unicode_literals
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import ssl
import subprocess
import threading
import time
import uuid
import xml.etree.ElementTree as ET

try:
    from urllib2 import Request, urlopen, HTTPError
    from urllib import quote as url_quote, urlencode
    import BaseHTTPServer
    import SocketServer
    from urlparse import urlparse, parse_qs
except ImportError:
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError
    from urllib.parse import quote as url_quote, urlencode, urlparse, parse_qs
    import http.server as BaseHTTPServer
    import socketserver as SocketServer

from . import yt_store

WEB_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
IOS_UA = "com.google.ios.youtube/20.10.4 (iPhone16,2; U; CPU iOS 18_3_2 like Mac OS X;)"
IOS_CTX = {
    "clientName": "IOS",
    "clientVersion": "20.10.4",
    "deviceMake": "Apple",
    "deviceModel": "iPhone16,2",
    "osName": "iPhone",
    "osVersion": "18.3.2.22D82",
    "hl": "de",
    "gl": "DE",
}
AND_UA = "com.google.android.youtube/20.10.38 (Linux; U; Android 14) gzip"
AND_CTX = {
    "clientName": "ANDROID",
    "clientVersion": "20.10.38",
    "androidSdkVersion": 34,
    "osName": "Android",
    "osVersion": "14",
    "hl": "de",
    "gl": "DE",
}
WEB_CTX = {
    "clientName": "WEB",
    "clientVersion": "2.20261201.00.00",
    "hl": "de",
    "gl": "DE",
}
VOS_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7_3) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15"
VOS_CTX = {
    "clientName": "VISIONOS",
    "clientVersion": "1.02",
    "deviceMake": "Apple",
    "deviceModel": "RealityDevice17,1",
    "userAgent": VOS_UA,
    "osName": "visionOS",
    "osVersion": "26.5.23O471",
    "hl": "de",
    "gl": "DE",
}
_VISITOR_CACHE = [0.0, ""]
_VISITOR_LOCK = threading.Lock()
TV_UA = "Mozilla/5.0 (PS4; Leanback Shell) Gecko/20100101 Firefox/65.0 LeanbackShell/01.00.01.75 Sony PS4/ (PS4, , no, CH)"
TV_CTX = {
    "clientName": "TVHTML5",
    "clientVersion": "7.20261209.18.00",
    "hl": "de",
    "gl": "DE",
}
_TV_CREDS = None
_TV_CREDS_LOCK = threading.Lock()

RANGE_CHUNK = 524288  # 512 KB (YouTube CDN limitiert Audio-Chunks > ~1.5 MB)
FFMPEG_BIN = "/usr/bin/ffmpeg"

CATEGORIES = [
    {"id": "subs", "name": "Meine Abonnements", "icon": "yt_subs.png", "group": "main"},
    {"id": "home", "name": "Empfehlungen", "icon": "yt_home.png", "group": "main"},
    {"id": "related", "name": "Ähnliche Videos", "icon": "yt_related.png", "group": "main"},
    {"id": "trending", "name": "Angesagt", "icon": "yt_trending.png", "query": "deutschland", "params": "CAMSBAgDEAE%3D", "group": "main"},
    {"id": "search", "name": "Suchen", "icon": "yt_search.png", "group": "main"},
    {"id": "my_channel", "name": "Mein Kanal", "icon": "yt_channel.png", "group": "main"},
    {"id": "watch_later", "name": "Später ansehen", "icon": "yt_watchlater.png", "group": "main"},
    {"id": "liked", "name": "Positiv bewertete Videos", "icon": "yt_liked.png", "group": "main"},
    {"id": "disliked", "name": "Negativ bewertete Videos", "icon": "yt_disliked.png", "group": "main"},
    {"id": "recent", "name": "Verlauf", "icon": "yt_history.png", "group": "main"},
    {"id": "playlists", "name": "Wiedergabelisten", "icon": "yt_playlists.png", "group": "main"},
    {"id": "fav", "name": "Favoriten", "icon": "yt_fav.png", "group": "main"},
    {"id": "explore", "name": "Themen & Live", "icon": "yt_explore.png", "group": "main"},
]

_CAT_CACHE = {}
_CH_CACHE = {}
_CH_TTL = 600
_THUMB_SEM = threading.Semaphore(4)

_REL_UNITS = {
    "sekunde": 1, "sekunden": 1, "second": 1, "seconds": 1,
    "minute": 60, "minuten": 60, "min": 60,
    "stunde": 3600, "stunden": 3600, "hour": 3600, "hours": 3600,
    "tag": 86400, "tagen": 86400, "tage": 86400, "day": 86400, "days": 86400,
    "woche": 604800, "wochen": 604800, "week": 604800, "weeks": 604800,
    "monat": 2592000, "monaten": 2592000, "month": 2592000, "months": 2592000,
    "jahr": 31536000, "jahren": 31536000, "year": 31536000, "years": 31536000,
}


def _age_secs(it):
    """Wie alt ist ein Eintrag in Sekunden? Kleiner = neuer.

    Kann ISO-Datum ("2026-12-13 23:00") und YouTubes relative Angabe
    ("vor 2 Tagen", "2 days ago"). Unbekanntes landet ganz hinten.
    """
    if it.get("_age") is not None:
        try:
            return float(it["_age"])
        except Exception:
            pass
    pub = yt_store.to_unicode(it.get("published") or "").strip()
    if pub:
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})", pub)
        if m:
            try:
                t = time.mktime((int(m.group(1)), int(m.group(2)), int(m.group(3)),
                                 int(m.group(4)), int(m.group(5)), 0, 0, 0, -1))
                return max(0.0, time.time() - t)
            except Exception:
                pass
        low = pub.lower()
        # Der Datumsteil kann irgendwo stehen - YouTube klebt ihn an den
        # Kanalnamen ("PCB Solder54.515vor 9 Tagen"). Deshalb alle
        # Zahl+Wort-Paare durchgehen und das erste mit bekannter Einheit nehmen.
        for m in re.finditer(r"(\d+)\s*([a-z\u00e4\u00f6\u00fc]+)", low):
            n = int(m.group(1))
            w = m.group(2)
            mult = _REL_UNITS.get(w) or _REL_UNITS.get(w.rstrip("s")) or _REL_UNITS.get(w.rstrip("en"))
            if mult:
                return float(n * mult)
    return 1e12


def sort_rows(rows, mode="new"):
    """Sortiert Video-Eintraege nach Modus, Aktionen und Zurueck bleiben oben."""
    if not rows:
        return rows
    fuss = [r for r in rows if r.get("is_action") == "load_more"]
    kopf = [r for r in rows if (r.get("is_action") or r.get("is_back")) and r.get("is_action") != "load_more"]
    vids = [r for r in rows if not (r.get("is_action") or r.get("is_back"))]
    if mode == "az":
        vids.sort(key=lambda x: yt_store.to_unicode(x.get("name") or "").lower())
    elif mode == "old":
        vids.sort(key=_age_secs, reverse=True)
    else:
        vids.sort(key=_age_secs)
    return kopf + vids + fuss


def _fill_missing_pub(rows):
    """Eintraegen ohne Datum eine Ersatzposition geben.

    YouTube liefert den Feed bereits neueste-zuerst. Wer kein Datum im
    Eintrag hat, bekommt das Alter seines Nachbarn, damit die Reihenfolge
    des Feeds erhalten bleibt statt ans Ende zu rutschen.
    """
    if not rows:
        return rows
    n = len(rows)
    ages = []
    for r in rows:
        v = _age_secs(r)
        ages.append(None if v >= 1e12 else v)
    letzte = None
    for i in range(n):
        if ages[i] is None:
            ages[i] = letzte
        else:
            letzte = ages[i]
    naechste = None
    for i in range(n - 1, -1, -1):
        if ages[i] is None:
            ages[i] = naechste
        else:
            naechste = ages[i]
    for i, r in enumerate(rows):
        v = ages[i]
        if v is None:
            r["_age"] = 1e12
        else:
            r["_age"] = float(v) + i * 0.001
    return rows


def _sort_newest(rows):
    """Sortiert Video-Eintraege nach Aktualitaet, Aktionen bleiben oben."""
    if not rows:
        return rows
    kopf = [r for r in rows if r.get("is_action") or r.get("is_back")]
    vids = [r for r in rows if not (r.get("is_action") or r.get("is_back"))]
    vids.sort(key=_age_secs)
    return kopf + vids
_THUMB_MAX = 700


def _ssl_ctx():
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    except Exception:
        return None


def _tv_client_creds():
    global _TV_CREDS
    with _TV_CREDS_LOCK:
        if _TV_CREDS:
            return _TV_CREDS
    cid = "861556708454-d6dlm3lh05idd8npek18k6be8ba3oc68.apps.googleusercontent.com"
    csec = "SboVhoG9s0rNafixCSGGKXAT"
    try:
        rsp = urlopen(Request("https://www.youtube.com/tv", headers={"User-Agent": TV_UA}), context=_ssl_ctx(), timeout=8)
        html = rsp.read().decode("utf-8", "replace")
        rsp.close()
        m = re.search(r'clientId:"([^"]+\.apps\.googleusercontent\.com)",u:"([^"]+)"', html)
        if m:
            cid, csec = m.group(1), m.group(2)
        mv = re.search(r'"INNERTUBE_CLIENT_VERSION"\s*:\s*"([^"]+)"', html)
        if mv:
            TV_CTX["clientVersion"] = mv.group(1)
    except Exception:
        pass
    with _TV_CREDS_LOCK:
        _TV_CREDS = (cid, csec)
    return cid, csec


def _oauth_form_post(url, params, timeout=12):
    body = urlencode(params).encode("utf-8")
    req = Request(url, data=body, headers={
        "User-Agent": TV_UA,
        "Content-Type": "application/x-www-form-urlencoded",
    })
    try:
        resp = urlopen(req, context=_ssl_ctx(), timeout=timeout)
        raw = resp.read()
        resp.close()
        return 200, json.loads(raw.decode("utf-8", "replace"))
    except HTTPError as e:
        raw = e.read() if hasattr(e, "read") else b""
        try:
            return e.code, json.loads(raw.decode("utf-8", "replace"))
        except Exception:
            return e.code, {"error": "http_%d" % e.code, "error_description": raw[:200]}


def _device_id():
    st = yt_store._load_state()
    did = st.get("tv_device_id") or ""
    if not did:
        did = str(uuid.uuid4())
        with yt_store._LOCK:
            st = yt_store._load_state()
            if not st.get("tv_device_id"):
                st["tv_device_id"] = did
                yt_store._save_state(st)
            else:
                did = st["tv_device_id"]
    return yt_store.u8(did)


def start_device_login():
    cid, csec = _tv_client_creds()
    code, res = _oauth_form_post("https://oauth2.googleapis.com/device/code", {
        "client_id": yt_store.u8(cid),
        "scope": "http://gdata.youtube.com https://www.googleapis.com/auth/youtube",
        "device_id": _device_id(),
        "device_model": "ytlr::Dreambox",
    })
    if code != 200 or not res.get("device_code") or not res.get("user_code"):
        raise RuntimeError(res.get("error_description") or res.get("error") or "Code-Abruf fehlgeschlagen (%s)" % code)
    return {
        "client_id": cid,
        "client_secret": csec,
        "device_code": res["device_code"],
        "user_code": res["user_code"],
        "verification_url": res.get("verification_url") or "https://www.google.com/device",
        "interval": max(3, int(res.get("interval") or 5)),
        "expires_in": int(res.get("expires_in") or 1800),
    }


def poll_device_token(sess):
    if not sess or not sess.get("device_code"):
        return "error", "Keine aktive Anmeldung"
    code, res = _oauth_form_post("https://oauth2.googleapis.com/token", {
        "client_id": yt_store.u8(sess["client_id"]),
        "client_secret": yt_store.u8(sess["client_secret"]),
        "device_code": yt_store.u8(sess["device_code"]),
        "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
    })
    if code == 200 and res.get("access_token"):
        tok = {
            "client_id": sess["client_id"],
            "client_secret": sess["client_secret"],
            "access_token": res["access_token"],
            "refresh_token": res.get("refresh_token") or "",
            "expires_at": int(time.time()) + int(res.get("expires_in") or 3600),
        }
        yt_store.save_oauth(tok)
        return "ok", tok
    err = res.get("error") or ""
    if err == "authorization_pending":
        return "pending", None
    if err == "slow_down":
        return "slow_down", None
    if err in ("access_denied", "expired_token"):
        return "error", "Abgelehnt oder abgelaufen (%s)" % err
    return "error", yt_store.to_unicode(res.get("error_description") or err or ("HTTP %s" % code))


def _get_oauth_access_token():
    d = yt_store.load_oauth()
    if not d:
        return ""
    now = int(time.time())
    if d.get("access_token") and int(d.get("expires_at") or 0) - 90 > now:
        return d["access_token"]
    rtok = d.get("refresh_token") or ""
    if not rtok:
        return d.get("access_token") or ""
    cid = d.get("client_id")
    csec = d.get("client_secret")
    if not cid or not csec:
        cid, csec = _tv_client_creds()
    code, res = _oauth_form_post("https://oauth2.googleapis.com/token", {
        "client_id": yt_store.u8(cid),
        "client_secret": yt_store.u8(csec),
        "refresh_token": yt_store.u8(rtok),
        "grant_type": "refresh_token",
    })
    if code == 200 and res.get("access_token"):
        d["access_token"] = res["access_token"]
        d["expires_at"] = now + int(res.get("expires_in") or 3600)
        if res.get("refresh_token"):
            d["refresh_token"] = res["refresh_token"]
        yt_store.save_oauth(d)
        return d["access_token"]
    return d.get("access_token") or ""


def _post_json(url, payload, ua=WEB_UA, timeout=12, use_auth=False, extra_hdrs=None):
    body = json.dumps(payload).encode("utf-8")
    hdrs = {"Content-Type": "application/json", "User-Agent": ua}
    if extra_hdrs:
        hdrs.update(extra_hdrs)
    if use_auth:
        tok = _get_oauth_access_token() if yt_store.has_oauth() else ""
        if tok:
            hdrs["Authorization"] = yt_store.u8("Bearer " + tok)
            hdrs["X-YouTube-Client-Name"] = "7"
            hdrs["X-YouTube-Client-Version"] = yt_store.u8(TV_CTX["clientVersion"])
        else:
            ah = yt_store.auth_headers()
            if ah:
                hdrs.update(ah)
    req = Request(url, data=body, headers=hdrs)
    resp = urlopen(req, context=_ssl_ctx(), timeout=timeout)
    try:
        raw = resp.read()
    finally:
        try:
            resp.close()
        except Exception:
            pass
    return json.loads(raw.decode("utf-8", "replace"))


def _runs_text(obj):
    if not isinstance(obj, dict):
        return ""
    if obj.get("simpleText"):
        return yt_store.to_unicode(obj["simpleText"]).strip()
    runs = obj.get("runs") or []
    return "".join(yt_store.to_unicode(r.get("text") or "") for r in runs if isinstance(r, dict)).strip()


def _parse_dur_str(txt):
    s = (txt or "").strip()
    if not s or ":" not in s:
        return 0
    try:
        parts = [int(p) for p in s.split(":")]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        if len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
    except Exception:
        pass
    return 0


def _pick_thumb(thumbs_obj, vid):
    ts = (thumbs_obj or {}).get("thumbnails") or []
    for t in reversed(ts):
        u = t.get("url") or ""
        if u.startswith("//"):
            u = "https:" + u
        if u.startswith("http"):
            return u
    return "https://i.ytimg.com/vi/%s/hqdefault.jpg" % vid if vid else ""


def _vr_to_item(vr, cat_label="YouTube"):
    vid = vr.get("videoId") or ""
    if not vid:
        return None
    title = _runs_text(vr.get("title")) or "YouTube Video"
    ch_runs = (vr.get("ownerText") or vr.get("longBylineText") or vr.get("shortBylineText") or {}).get("runs") or []
    ch_name = "".join(yt_store.to_unicode(r.get("text") or "") for r in ch_runs).strip()
    ch_id = ""
    if ch_runs:
        ch_id = ((ch_runs[0].get("navigationEndpoint") or {}).get("browseEndpoint") or {}).get("browseId") or ""
    dur_txt = _runs_text(vr.get("lengthText"))
    dur_s = _parse_dur_str(dur_txt)
    badges = []
    for b in vr.get("badges") or []:
        lbl = ((b.get("metadataBadgeRenderer") or {}).get("label") or "").upper()
        if lbl:
            badges.append(lbl)
    is_live = (dur_s == 0 and any("LIVE" in x for x in badges)) or any("LIVE" in _runs_text(o).upper() for o in (vr.get("thumbnailOverlays") or []))
    views = _runs_text(vr.get("shortViewCountText") or vr.get("viewCountText"))
    pub = _runs_text(vr.get("publishedTimeText"))
    snip = _runs_text(vr.get("detailedMetadataSnippets", [{}])[0].get("snippetText") if vr.get("detailedMetadataSnippets") else {})
    meta_parts = [x for x in (ch_name, views, pub) if x]
    return {
        "videoId": vid,
        "id": vid,
        "name": title,
        "channel": ch_name,
        "channelId": ch_id,
        "duration": "LIVE" if is_live else (dur_txt or yt_store.fmt_sec(dur_s)),
        "duration_s": dur_s,
        "views": views,
        "published": pub,
        "cat_name": "%s · %s" % (cat_label, ch_name) if ch_name else cat_label,
        "logo": _pick_thumb(vr.get("thumbnail"), vid),
        "plot": ("\n".join(meta_parts) + ("\n\n" + snip if snip else "")).strip() or title,
        "is_live": bool(is_live),
    }


def _tr_line_texts(line_obj):
    items = ((line_obj or {}).get("lineRenderer") or {}).get("items") or []
    parts = []
    cid = ""
    for it in items:
        li = (it or {}).get("lineItemRenderer") or {}
        if li.get("badge"):
            lbl = ((li["badge"].get("metadataBadgeRenderer") or {}).get("label") or "").strip()
            if lbl:
                parts.append(yt_store.to_unicode(lbl))
        txt_obj = li.get("text")
        if isinstance(txt_obj, dict):
            t = _runs_text(txt_obj)
            if t:
                parts.append(t)
            for r in (txt_obj.get("runs") or []):
                nav = ((r or {}).get("navigationEndpoint") or {}).get("browseEndpoint") or {}
                if nav.get("browseId") and not cid:
                    cid = nav["browseId"]
    return "".join(parts).strip(), cid


def _tr_to_video_item(tr, cat_label="YouTube"):
    if not isinstance(tr, dict):
        return None
    sel = tr.get("onSelectCommand") or {}
    we = sel.get("watchEndpoint") or {}
    vid = we.get("videoId") or ""
    if not vid and tr.get("contentType") == "TILE_CONTENT_TYPE_VIDEO":
        vid = tr.get("contentId") or ""
    if not vid:
        return None
    meta = ((tr.get("metadata") or {}).get("tileMetadataRenderer") or {})
    title = _runs_text(meta.get("title")) or "YouTube Video"
    lines = meta.get("lines") or []
    ch_name, ch_id = ("", "")
    extra = []
    for idx, ln in enumerate(lines):
        lt, lcid = _tr_line_texts(ln)
        if idx == 0 and lt:
            ch_name = lt
            if lcid:
                ch_id = lcid
        elif lt:
            extra.append(lt)
    hdr = ((tr.get("header") or {}).get("tileHeaderRenderer") or {})
    dur_txt = ""
    is_live = False
    for ov in (hdr.get("thumbnailOverlays") or []):
        ts = (ov or {}).get("thumbnailOverlayTimeStatusRenderer")
        if isinstance(ts, dict):
            dur_txt = _runs_text(ts.get("text"))
            if (ts.get("style") or "").upper() == "LIVE" or "LIVE" in dur_txt.upper():
                is_live = True
            break
    dur_s = _parse_dur_str(dur_txt)
    if dur_txt and ":" in dur_txt:
        is_live = False
    meta_parts = [x for x in ([ch_name] + extra) if x]
    return {
        "videoId": vid,
        "id": vid,
        "name": title,
        "channel": ch_name,
        "channelId": ch_id,
        "duration": "LIVE" if is_live else (dur_txt or yt_store.fmt_sec(dur_s)),
        "duration_s": dur_s,
        "views": "",
        "published": "",
        "cat_name": "%s · %s" % (cat_label, ch_name) if ch_name else cat_label,
        "logo": _pick_thumb(hdr.get("thumbnail"), vid),
        "plot": "\n".join(meta_parts).strip() or title,
        "is_live": bool(is_live),
    }


def _extract_videos(data, cat_label="YouTube", skip_ids=None, limit=60, default_channel="", default_channel_id=""):
    out = []
    seen = set(skip_ids or ())

    def walk(o):
        if len(out) >= limit:
            return
        if isinstance(o, dict):
            for rk in ("videoRenderer", "gridVideoRenderer", "playlistVideoRenderer", "compactVideoRenderer"):
                vr = o.get(rk)
                if isinstance(vr, dict) and vr.get("videoId"):
                    vid = vr["videoId"]
                    if vid not in seen:
                        seen.add(vid)
                        it = _vr_to_item(vr, cat_label=cat_label)
                        if it:
                            out.append(it)
            tr = o.get("tileRenderer")
            if isinstance(tr, dict):
                it = _tr_to_video_item(tr, cat_label=cat_label)
                if it and it["videoId"] not in seen:
                    seen.add(it["videoId"])
                    out.append(it)
            lv = o.get("lockupViewModel")
            if isinstance(lv, dict) and lv.get("contentId"):
                vid = lv["contentId"]
                if vid not in seen and len(vid) == 11:
                    seen.add(vid)
                    meta = ((lv.get("metadata") or {}).get("lockupMetadataViewModel") or {})
                    ttl = (meta.get("title") or {}).get("content") or "YouTube Video"
                    rows = ((meta.get("metadata") or {}).get("contentMetadataViewModel") or {}).get("metadataRows") or []
                    ch = ""
                    pub = ""
                    if rows and rows[0].get("metadataParts"):
                        _parts = rows[0]["metadataParts"]
                        ch = (_parts[0].get("text") or {}).get("content") or ""
                        for _p in reversed(_parts):
                            _t = ((_p.get("text") or {}).get("content") or "").strip()
                            if _t and _age_secs({"published": _t}) < 1e12:
                                pub = _t
                                break
                    out.append({
                        "videoId": vid,
                        "id": vid,
                        "name": yt_store.to_unicode(ttl).strip(),
                        "channel": yt_store.to_unicode(ch).strip(),
                        "channelId": "",
                        "duration": "",
                        "duration_s": 0,
                        "published": yt_store.to_unicode(pub).strip(),
                        "cat_name": "%s · %s" % (cat_label, ch) if ch else cat_label,
                        "logo": "https://i.ytimg.com/vi/%s/hqdefault.jpg" % vid,
                        "plot": ch or ttl,
                        "is_live": False,
                    })
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(data)
    _fill_missing_pub(out)
    if default_channel or default_channel_id:
        for it in out:
            if default_channel and not it.get("channel"):
                it["channel"] = yt_store.to_unicode(default_channel)
                if it.get("cat_name") == cat_label:
                    it["cat_name"] = yt_store.to_unicode(default_channel)
            if default_channel_id and not it.get("channelId"):
                it["channelId"] = yt_store.to_unicode(default_channel_id)
    return out

def _extract_continuation_token(data):
    tokens = []

    def walk(o):
        if isinstance(o, dict):
            cir = o.get("continuationItemRenderer")
            if isinstance(cir, dict):
                ep = cir.get("continuationEndpoint") or {}
                cc = ep.get("continuationCommand") or {}
                if cc.get("token") and cc["token"] not in tokens:
                    tokens.append(cc["token"])
                for cmd in ((ep.get("commandExecutorCommand") or {}).get("commands") or []):
                    cc2 = (cmd or {}).get("continuationCommand") or {}
                    if cc2.get("token") and cc2["token"] not in tokens:
                        tokens.append(cc2["token"])
            ncd = o.get("nextContinuationData")
            if isinstance(ncd, dict) and ncd.get("continuation") and ncd["continuation"] not in tokens:
                tokens.append(ncd["continuation"])
            for k, v in o.items():
                if k in ("header", "topbar", "microformat", "frameworkUpdates"):
                    continue
                walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(data)
    return tokens[0] if tokens else ""


def _make_next_page_item(token, endpoint="browse", cat_label="YouTube", page_num=2, use_auth=False, default_channel="", default_channel_id=""):
    pnum = int(page_num or 2)
    return {
        "id": "yt_more_%d_%s" % (pnum, yt_store.to_unicode(token)[:18]),
        "name": "» Nächste Seite laden (Seite %d) …" % pnum,
        "is_action": "load_more",
        "cont_token": token,
        "cont_ep": endpoint,
        "cont_label": cat_label,
        "cont_page": pnum,
        "cont_auth": bool(use_auth),
        "cont_ch": default_channel or "",
        "cont_cid": default_channel_id or "",
        "cat_name": "%s · Seite %d" % (cat_label, pnum),
        "duration": "Seite %d" % pnum,
        "logo": "",
        "plot": "Lädt die nächsten Videos (Seite %d) direkt unten in die Liste nach.\n\nTipp: Einfach OK drücken oder am Listenende nochmals CH- / Bouquet- drücken." % pnum,
    }


def load_continuation(cont_item, existing_ids=None):
    if not isinstance(cont_item, dict) or not cont_item.get("cont_token"):
        return []
    tok = cont_item["cont_token"]
    ep = cont_item.get("cont_ep") or "browse"
    if ep == "local":
        rows = cont_item.get("cont_rows") or []
        pg = int(cont_item.get("cont_page") or 2)
        skip = set(existing_ids or ())
        out = [r for r in _subs_page(rows, cont_item.get("cont_label") or "Abos", pg)]
        return [r for r in out if r.get("is_action") or r.get("videoId") not in skip]
    use_auth = bool(cont_item.get("cont_auth")) and yt_store.has_account()
    ctx, ua = _auth_client() if use_auth else (WEB_CTX, WEB_UA)
    data = _post_json(
        "https://www.youtube.com/youtubei/v1/" + ep,
        {"context": {"client": ctx}, "continuation": tok},
        ua=ua,
        use_auth=use_auth,
    )
    lbl = cont_item.get("cont_label") or "YouTube"
    def_ch = cont_item.get("cont_ch") or ""
    def_cid = cont_item.get("cont_cid") or ""
    pnum = int(cont_item.get("cont_page") or 2)
    vids = _extract_videos(
        data,
        cat_label=lbl,
        skip_ids=existing_ids,
        limit=60,
        default_channel=def_ch,
        default_channel_id=def_cid,
    )
    nxt_tok = _extract_continuation_token(data)
    if vids and nxt_tok and nxt_tok != tok:
        vids.append(_make_next_page_item(
            nxt_tok,
            endpoint=ep,
            cat_label=lbl,
            page_num=pnum + 1,
            use_auth=use_auth,
            default_channel=def_ch,
            default_channel_id=def_cid,
        ))
    return vids



def search_youtube(query, params="", cat_label="YouTube Suche"):
    payload = {
        "context": {"client": WEB_CTX},
        "query": yt_store.to_unicode(query),
    }
    if params:
        payload["params"] = params
    data = _post_json("https://www.youtube.com/youtubei/v1/search", payload, ua=WEB_UA)
    ch_rows = []
    if not params:
        seen_c = set()

        def _walk_ch(o):
            if len(ch_rows) >= 4:
                return
            if isinstance(o, dict):
                cr = o.get("channelRenderer")
                if isinstance(cr, dict) and cr.get("channelId"):
                    cid = cr["channelId"]
                    if cid not in seen_c:
                        seen_c.add(cid)
                        ttl = _runs_text(cr.get("title")) or cid
                        sub_t = _runs_text(cr.get("subscriberCountText") or cr.get("videoCountText"))
                        desc_t = _runs_text(cr.get("descriptionSnippet"))
                        ch_rows.append({
                            "id": "yt_srch_ch_" + cid,
                            "name": "Kanal: %s%s" % (ttl, (" (%s)" % sub_t) if sub_t else ""),
                            "is_action": "open_channel",
                            "icon_name": "yt_channel.png",
                            "channelId": cid,
                            "channel": ttl,
                            "cat_name": "YouTube-Kanal",
                            "duration": sub_t or "Kanal",
                            "logo": _pick_thumb(cr.get("thumbnail"), ""),
                            "plot": ("%s\n%s\n\n%s" % (ttl, sub_t, desc_t)).strip(),
                        })
                for v in o.values():
                    _walk_ch(v)
            elif isinstance(o, list):
                for x in o:
                    _walk_ch(x)

        _walk_ch(data)
    vids = _extract_videos(data, cat_label=cat_label, limit=40)
    nxt_tok = _extract_continuation_token(data)
    if vids and nxt_tok:
        vids.append(_make_next_page_item(nxt_tok, endpoint="search", cat_label=cat_label, page_num=2, use_auth=False))
    return ch_rows + vids


def load_channel_rss(channel_id, channel_name=""):
    cid = yt_store.to_unicode(channel_id or "").strip()
    if cid.startswith("UC"):
        try:
            u = "https://www.youtube.com/feeds/videos.xml?channel_id=%s" % url_quote(yt_store.u8(cid))
            rsp = urlopen(Request(u, headers={"User-Agent": WEB_UA}), context=_ssl_ctx(), timeout=10)
            raw = rsp.read()
            rsp.close()
            root = ET.fromstring(raw)
            ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "m": "http://search.yahoo.com/mrss/"}
            ch_title = yt_store.to_unicode(root.findtext("a:title", "", ns) or channel_name or "Kanal").strip()
            out = []
            for e in root.findall("a:entry", ns):
                vid = (e.findtext("yt:videoId", "", ns) or "").strip()
                if not vid:
                    continue
                ttl = yt_store.to_unicode(e.findtext("a:title", "", ns) or "Video").strip()
                pub = (e.findtext("a:published", "", ns) or "")[:16].replace("T", " ")
                grp = e.find("m:group", ns)
                desc = yt_store.to_unicode(grp.findtext("m:description", "", ns) if grp is not None else "").strip()
                th = grp.find("m:thumbnail", ns) if grp is not None else None
                logo = (th.attrib.get("url") if th is not None else "") or ("https://i.ytimg.com/vi/%s/hqdefault.jpg" % vid)
                out.append({
                    "videoId": vid,
                    "id": vid,
                    "name": ttl,
                    "channel": ch_title,
                    "channelId": cid,
                    "duration": "",
                    "duration_s": 0,
                    "published": pub,
                    "cat_name": "%s · %s" % (ch_title, pub) if pub else ch_title,
                    "logo": logo,
                    "plot": ("%s\n%s\n\n%s" % (ch_title, pub, desc)).strip(),
                    "is_live": False,
                })
            if out:
                return out
            raise RuntimeError("RSS-Feed von %s ist leer." % cid)
        except Exception as e:
            raise RuntimeError("RSS-Feed %s nicht lesbar: %s" % (cid, e))
    raise RuntimeError("Ungueltige Kanal-ID: %s" % (cid or "(leer)"))




def load_channel_videos(channel_id, channel_name=""):
    """Lädt Kanal-Videos über InnerTube (30 Videos pro Seite + beliebig viele Folgeseiten statt 15er-RSS-Limit)."""
    cid = yt_store.to_unicode(channel_id or "").strip()
    cname = yt_store.to_unicode(channel_name or "").strip()
    if cid.startswith("UC"):
        for params_try in ("EgZ2aWRlb3PyBgQKAjoA", ""):
            try:
                payload = {"context": {"client": WEB_CTX}, "browseId": cid}
                if params_try:
                    payload["params"] = params_try
                data = _post_json("https://www.youtube.com/youtubei/v1/browse", payload, ua=WEB_UA)
                if not cname:
                    hdr = (data.get("header") or {})
                    c4 = hdr.get("c4TabbedHeaderRenderer") or {}
                    ph = ((hdr.get("pageHeaderRenderer") or {}).get("pageTitle")) or ""
                    cname = yt_store.to_unicode(c4.get("title") or ph or "Kanal").strip()
                lbl = cname or "Kanal"
                vids = _extract_videos(
                    data,
                    cat_label=lbl,
                    limit=60,
                    default_channel=lbl,
                    default_channel_id=cid,
                )
                if vids:
                    vids = _sort_newest(vids)
                    nxt_tok = _extract_continuation_token(data)
                    if nxt_tok:
                        vids.append(_make_next_page_item(
                            nxt_tok,
                            endpoint="browse",
                            cat_label=lbl,
                            page_num=2,
                            use_auth=False,
                            default_channel=lbl,
                            default_channel_id=cid,
                        ))
                    return vids
            except Exception:
                pass
        # Fallback auf VLUU Uploads-Playlist
        try:
            vluu = "VLUU" + cid[2:]
            vids = load_browse_videos(vluu, label=cname or "Kanal")
            if vids:
                return vids
        except Exception:
            pass
    if cid.startswith("UC"):
        return load_channel_rss(cid, cname)
    if cname:
        return search_youtube(cname, cat_label="Kanal: %s" % cname)
    return []


_SUBS_PAGE = 30
_SUBS_MAX = 400


def _subs_page(rows, label, page=1):
    """Teilt die gesammelte Abo-Liste in Seiten (lokal, ohne Netz). Deckel _SUBS_MAX."""
    rows = list(rows or [])[:_SUBS_MAX]
    start = (page - 1) * _SUBS_PAGE
    chunk = rows[start:start + _SUBS_PAGE]
    if start + _SUBS_PAGE < len(rows):
        it = _make_next_page_item("local", endpoint="local", cat_label=label, page_num=page + 1)
        it["cont_rows"] = rows
        it["cont_start"] = start + _SUBS_PAGE
        it["plot"] = "Zeigt aeltere Videos deiner Abos (Seite %d, insgesamt %d)." % (page + 1, len(rows))
        chunk.append(it)
    return chunk


def load_local_subs_feed(force=False):
    """Neueste Videos aller am TV gemerkten Kanaele.

    force=False liefert den Stand aus dem Cache (10 Minuten), force=True
    holt immer frisch. Schlaegt ein Kanal fehl, wird das gemeldet statt
    still auf eine Suche auszuweichen - sonst steht ewig dieselbe Liste da.
    """
    subs = yt_store.subscriptions()
    if not subs:
        return []
    now = time.time()
    hit = _CH_CACHE.get("local_subs")
    if hit and not force and (now - hit[0]) < _CH_TTL:
        return list(hit[1])

    bucket = []
    errs = []
    lock = threading.Lock()

    def w(s):
        cid = s.get("channelId") or ""
        cname = s.get("channel") or ""
        try:
            rows = load_channel_rss(cid, cname)
        except Exception as e:
            with lock:
                errs.append("%s: %s" % (cname or cid, e))
            return
        with lock:
            bucket.extend(rows)

    threads = []
    for s in subs[:20]:
        t = threading.Thread(target=w, args=(s,))
        t.daemon = True
        t.start()
        threads.append(t)
    for t in threads:
        t.join(6.0)

    seen = set()
    uniq = []
    for it in sort_rows(bucket, "new"):
        vid = it.get("videoId")
        if vid and vid not in seen:
            seen.add(vid)
            uniq.append(it)
    res = _subs_page(_fill_missing_pub(uniq[:_SUBS_MAX]), "Lokale Kanal-Abos")
    if res:
        _CH_CACHE["local_subs"] = (now, list(res))
    if errs and not res:
        raise RuntimeError("Kein Kanal lieferte Daten. " + " | ".join(errs[:3]))
    return res


def _auth_client():
    if yt_store.has_oauth():
        _tv_client_creds()
        return TV_CTX, TV_UA
    return WEB_CTX, WEB_UA


def load_account_subs_feed(force=False):
    """Neueste Videos je abonniertem Kanal, echt nach Datum sortiert.

    Statt sich auf die Reihenfolge des Konto-Feeds zu verlassen (die keine
    Datumsangaben mitliefert), wird jeder Kanal einzeln ueber seinen
    RSS-Feed gefragt - der liefert ein exaktes Datum. Danach wird gemischt
    und nach Alter sortiert.
    """
    now = time.time()
    hit = _CH_CACHE.get("acct_subs")
    if hit and not force and (now - hit[0]) < _CH_TTL:
        return list(hit[1])

    chans = []
    seen_c = set()
    for r in load_account_channels():
        cid = r.get("channelId") or ""
        if cid.startswith("UC") and cid not in seen_c:
            seen_c.add(cid)
            chans.append((cid, r.get("channel") or r.get("name") or cid))
    if not chans:
        return []

    bucket = []
    lock = threading.Lock()

    def w(cid, cname):
        try:
            rows = load_channel_rss(cid, cname)
        except Exception:
            return
        with lock:
            bucket.extend(rows[:15])

    threads = []
    for cid, cname in chans[:40]:
        t = threading.Thread(target=w, args=(cid, cname))
        t.daemon = True
        t.start()
        threads.append(t)
    for t in threads:
        t.join(6.0)

    seen = set()
    uniq = []
    for it in sort_rows(bucket, "new"):
        vid = it.get("videoId")
        if vid and vid not in seen:
            seen.add(vid)
            uniq.append(it)
    res = _subs_page(_fill_missing_pub(uniq[:_SUBS_MAX]), "Abo-Feed")
    if res:
        _CH_CACHE["acct_subs"] = (now, list(res))
    return res


def load_account_feed():
    if not yt_store.has_account():
        raise RuntimeError("Kein YouTube-Konto verbunden.")
    res = []
    data = {}
    try:
        res = load_account_subs_feed()
    except Exception:
        res = []
    if res:
        return res
    if not res:
        ctx, ua = _auth_client()
        data = _post_json("https://www.youtube.com/youtubei/v1/browse", {
            "context": {"client": ctx},
            "browseId": "FEsubscriptions",
        }, ua=ua, use_auth=True)
        res = _extract_videos(data, cat_label="Abo-Feed", limit=60)
    if not res:
        raise RuntimeError("Konto-Abos konnten nicht geladen werden (bitte ggf. neu anmelden).")
    nxt_tok = _extract_continuation_token(data) if data else None
    res = _sort_newest(res)
    if nxt_tok:
        res.append(_make_next_page_item(nxt_tok, endpoint="browse", cat_label="Abo-Feed", page_num=2, use_auth=True))
    return res


def load_account_channels():
    if not yt_store.has_account():
        raise RuntimeError("Kein YouTube-Konto verbunden.")
    ctx, ua = _auth_client()
    data = _post_json("https://www.youtube.com/youtubei/v1/browse", {
        "context": {"client": ctx},
        "browseId": "FEchannels",
    }, ua=ua, use_auth=True)
    out = []
    seen = set()

    def walk(o):
        if isinstance(o, dict):
            for ck in ("channelRenderer", "gridChannelRenderer"):
                cr = o.get(ck)
                if isinstance(cr, dict) and cr.get("channelId"):
                    cid = cr["channelId"]
                    if cid not in seen:
                        seen.add(cid)
                        ttl = _runs_text(cr.get("title")) or cid
                        sub_txt = _runs_text(cr.get("subscriberCountText"))
                        out.append({
                            "id": "yt_acct_ch_" + cid,
                            "name": ttl,
                            "is_action": "open_channel",
                            "channelId": cid,
                            "channel": ttl,
                            "cat_name": "Abonnierter Kanal",
                            "duration": sub_txt,
                            "logo": _pick_thumb(cr.get("thumbnail"), ""),
                            "plot": ("%s\n%s" % (ttl, sub_txt)).strip(),
                        })
            tr = o.get("tileRenderer")
            if isinstance(tr, dict):
                be = (tr.get("onSelectCommand") or {}).get("browseEndpoint") or {}
                cid = be.get("browseId") or (tr.get("contentId") if tr.get("contentType") == "TILE_CONTENT_TYPE_CHANNEL" else "")
                if cid and cid.startswith("UC") and cid not in seen:
                    seen.add(cid)
                    meta = ((tr.get("metadata") or {}).get("tileMetadataRenderer") or {})
                    ttl = _runs_text(meta.get("title"))
                    if not ttl:
                        ttl = (be.get("canonicalBaseUrl") or "").lstrip("/@") or cid
                    hdr = ((tr.get("header") or {}).get("tileHeaderRenderer") or {})
                    out.append({
                        "id": "yt_acct_ch_" + cid,
                        "name": yt_store.to_unicode(ttl).strip(),
                        "is_action": "open_channel",
                        "channelId": cid,
                        "channel": yt_store.to_unicode(ttl).strip(),
                        "cat_name": "Abonnierter Kanal",
                        "duration": "",
                        "logo": _pick_thumb(hdr.get("thumbnail"), ""),
                        "plot": yt_store.to_unicode(ttl).strip(),
                    })
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(data)
    if not out:
        raise RuntimeError("Keine Konto-Kanäle gefunden (bitte ggf. neu anmelden).")
    return out


def load_account_library():
    if not yt_store.has_account():
        raise RuntimeError("Kein YouTube-Konto verbunden.")
    ctx, ua = _auth_client()
    out = []
    seen = set()

    def walk(o):
        if isinstance(o, dict):
            for pk in ("playlistRenderer", "gridPlaylistRenderer"):
                pr = o.get(pk)
                if isinstance(pr, dict) and pr.get("playlistId"):
                    pid = pr["playlistId"]
                    if pid not in seen:
                        seen.add(pid)
                        ttl = _runs_text(pr.get("title")) or "Playlist"
                        cnt = _runs_text(pr.get("videoCountText") or pr.get("videoCountShortText"))
                        out.append({
                            "id": "yt_pl_" + pid,
                            "name": ttl,
                            "is_action": "open_browse",
                            "browseId": pid if pid.startswith("VL") else "VL" + pid,
                            "cat_name": "Konto-Playlist",
                            "duration": cnt,
                            "logo": _pick_thumb(pr.get("thumbnail"), ""),
                            "plot": ("%s (%s)" % (ttl, cnt)).strip(),
                        })
            tr = o.get("tileRenderer")
            if isinstance(tr, dict):
                be = (tr.get("onSelectCommand") or {}).get("browseEndpoint") or {}
                bid = be.get("browseId") or ""
                if (tr.get("contentType") == "TILE_CONTENT_TYPE_PLAYLIST" or bid.startswith(("VL", "PL"))) and bid:
                    if bid not in seen:
                        seen.add(bid)
                        meta = ((tr.get("metadata") or {}).get("tileMetadataRenderer") or {})
                        ttl = _runs_text(meta.get("title")) or "Playlist"
                        hdr = ((tr.get("header") or {}).get("tileHeaderRenderer") or {})
                        out.append({
                            "id": "yt_pl_" + bid,
                            "name": ttl,
                            "is_action": "open_browse",
                            "browseId": bid,
                            "cat_name": "Konto-Playlist",
                            "duration": "",
                            "logo": _pick_thumb(hdr.get("thumbnail"), ""),
                            "plot": ttl,
                        })
            lv = o.get("lockupViewModel")
            if isinstance(lv, dict) and (lv.get("contentType") == "LOCKUP_CONTENT_TYPE_PLAYLIST" or str(lv.get("contentId") or "").startswith(("PL", "WL", "LL"))):
                pid = lv.get("contentId") or ""
                if pid and pid not in seen:
                    seen.add(pid)
                    meta = ((lv.get("metadata") or {}).get("lockupMetadataViewModel") or {})
                    ttl = (meta.get("title") or {}).get("content") or "Playlist"
                    out.append({
                        "id": "yt_pl_" + pid,
                        "name": yt_store.to_unicode(ttl).strip(),
                        "is_action": "open_browse",
                        "browseId": "VL" + pid,
                        "cat_name": "Konto-Playlist",
                        "duration": "",
                        "logo": "",
                        "plot": ttl,
                    })
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    for bid in ("FElibrary", "FEmy_youtube"):
        try:
            data = _post_json("https://www.youtube.com/youtubei/v1/browse", {
                "context": {"client": ctx},
                "browseId": bid,
            }, ua=ua, use_auth=True)
            walk(data)
            if out:
                break
        except Exception:
            pass
    return out


def load_browse_videos(browse_id, label="Playlist"):
    use_a = yt_store.has_account()
    ctx, ua = _auth_client() if use_a else (WEB_CTX, WEB_UA)
    data = _post_json("https://www.youtube.com/youtubei/v1/browse", {
        "context": {"client": ctx},
        "browseId": browse_id,
    }, ua=ua, use_auth=use_a)
    res = _extract_videos(data, cat_label=label, limit=60)
    nxt_tok = _extract_continuation_token(data)
    if res and nxt_tok:
        res.append(_make_next_page_item(nxt_tok, endpoint="browse", cat_label=label, page_num=2, use_auth=use_a))
    return res


def lan_ip():
    s = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "dreambox"
    finally:
        if s is not None:
            try:
                s.close()
            except Exception:
                pass


class YTAccountWeb(object):
    def __init__(self, port=8766):
        self._port = int(port)
        self._srv = None
        self._lock = threading.Lock()
        self.on_saved_cb = None

    def ensure_started(self, on_saved_cb=None):
        if on_saved_cb:
            self.on_saved_cb = on_saved_cb
        with self._lock:
            if self._srv is not None:
                return "http://%s:%d" % (lan_ip(), self._port)
            web_ref = self

            class WebHandler(BaseHTTPServer.BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def _send_html(self, msg="", ok=True):
                    logged = yt_store.has_account_cookies()
                    ck_cnt = len(yt_store.load_cookies())
                    st_badge = (
                        '<span style="color:#4ade80;font-weight:bold;">Verbunden (%d Cookies gespeichert)</span>' % ck_cnt
                        if logged else
                        '<span style="color:#f87171;font-weight:bold;">Nicht verbunden</span>'
                    )
                    banner = ""
                    if msg:
                        col = "#166534" if ok else "#991b1b"
                        banner = '<div style="background:%s;padding:12px;border-radius:8px;margin-bottom:16px;">%s</div>' % (col, yt_store.u8(msg))
                    html = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>DMC YouTube – Konto verbinden</title>
<style>body{background:#0E1215;color:#EDEFF2;font-family:Segoe UI,Arial,sans-serif;max-width:720px;margin:30px auto;padding:16px;}
.card{background:#13191C;border:1px solid #41535C;border-radius:10px;padding:20px;}
textarea{width:100%%;height:180px;background:#0B0E11;color:#EDEFF2;border:1px solid #3B9EFF;border-radius:6px;padding:10px;font-family:monospace;box-sizing:border-box;}
button{background:#3B9EFF;color:#fff;border:0;padding:12px 22px;border-radius:6px;font-size:16px;cursor:pointer;margin-top:10px;margin-right:8px;}
button.red{background:#E53935;} h2{color:#E5B243;margin-top:0;} ol{line-height:1.6;}</style></head>
<body><div class="card">
<h2>DMC YouTube · Konto-Anmeldung</h2>
<p>Status: %s</p>%s
<ol>
<li>Öffne <b>youtube.com</b> im Browser und melde dich mit deinem Google-Konto an.</li>
<li>Exportiere die YouTube-Cookies z. B. mit der Browser-Erweiterung <i>„Get cookies.txt LOCALLY“</i> (Chrome/Edge) oder <i>„cookies.txt“</i> (Firefox) — oder kopiere den <code>Cookie:</code>-Header.</li>
<li>Füge den Inhalt hier ein und klicke auf <b>Cookies speichern</b>:</li>
</ol>
<form method="POST" action="/save">
<textarea name="cookies" placeholder="# Netscape HTTP Cookie File ... oder Cookie-Text hier einfügen"></textarea><br>
<button type="submit">Cookies speichern</button>
</form>
<form method="POST" action="/logout" style="margin-top:8px;">
<button type="submit" class="red">Abmelden (Cookies löschen)</button>
</form>
</div></body></html>""" % (st_badge, banner)
                    body = html if isinstance(html, bytes) else html.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def do_GET(self):
                    self._send_html()

                def do_POST(self):
                    cl = int(self.headers.get("Content-Length") or 0)
                    raw = self.rfile.read(min(cl, 524288)) if cl > 0 else b""
                    if self.path == "/logout":
                        yt_store.clear_cookies()
                        if web_ref.on_saved_cb:
                            try:
                                web_ref.on_saved_cb()
                            except Exception:
                                pass
                        self._send_html("Cookies gelöscht. Konto abgemeldet.", ok=True)
                        return
                    qs = parse_qs(raw.decode("utf-8", "replace"))
                    txt = (qs.get("cookies") or [""])[0]
                    cnt = yt_store.save_cookies_text(txt)
                    if cnt > 0 and yt_store.has_account_cookies():
                        if web_ref.on_saved_cb:
                            try:
                                web_ref.on_saved_cb()
                            except Exception:
                                pass
                        self._send_html("Gespeichert (%d Cookies, Konto aktiv)! Du kannst jetzt am TV „Meine Abos & Konto“ nutzen." % cnt, ok=True)
                    else:
                        self._send_html("Keine gültigen YouTube-Anmelde-Cookies erkannt (SAPISID / __Secure-3PAPISID fehlt). Bitte vollständige cookies.txt von youtube.com einfügen.", ok=False)

            self._srv = _ThreadedHTTPServer(("0.0.0.0", self._port), WebHandler)
            t = threading.Thread(target=self._srv.serve_forever)
            t.daemon = True
            t.start()
            return "http://%s:%d" % (lan_ip(), self._port)


ACCOUNT_WEB = YTAccountWeb(8766)


def rate_video_remote(video_id, rating):
    """Sendet Positiv/Negativ-Bewertung ('like' | 'dislike' | 'none') an das verknüpfte YouTube-Konto."""
    if not video_id or not yt_store.has_account():
        return False
    ep_map = {"like": "like/like", "dislike": "like/dislike", "none": "like/removelike"}
    ep = ep_map.get(rating)
    if not ep:
        return False
    try:
        ctx, ua = _auth_client()
        _post_json(
            "https://www.youtube.com/youtubei/v1/" + ep,
            {"context": {"client": ctx}, "target": {"videoId": yt_store.to_unicode(video_id)}},
            ua=ua,
            use_auth=True,
        )
        _CAT_CACHE.pop("liked", None)
        return True
    except Exception:
        return False


def add_watch_later_remote(video_id):
    if not video_id or not yt_store.has_account():
        return False
    try:
        ctx, ua = _auth_client()
        _post_json(
            "https://www.youtube.com/youtubei/v1/browse/edit_playlist",
            {
                "context": {"client": ctx},
                "playlistId": "WL",
                "actions": [{"addedVideoId": yt_store.to_unicode(video_id), "action": "ACTION_ADD_VIDEO"}],
            },
            ua=ua,
            use_auth=True,
        )
        _CAT_CACHE.pop("watch_later", None)
        return True
    except Exception:
        return False


def _login_prompt_row(sub_hint=""):
    return {
        "id": "yt_acct_oauth",
        "name": "Mit Handy anmelden (einfacher TV-Code)",
        "is_action": "acct_oauth",
        "icon_name": "yt_channel.png",
        "cat_name": "YouTube Konto · Ohne PC",
        "duration": "Anmelden",
        "plot": (
            (sub_hint + "\n\n") if sub_hint else ""
        ) + "Ganz einfach ohne PC: Die Box zeigt einen kurzen Code an. Am Handy google.com/device öffnen, Code eintippen und ‚Zulassen‘ drücken — fertig!",
        "logo": "",
    }


def _dedup_videos(*lists):
    out = []
    seen = set()
    for lst in lists:
        for it in (lst or []):
            if not isinstance(it, dict):
                continue
            vid = it.get("videoId") or it.get("id") or ""
            if vid and vid not in seen:
                seen.add(vid)
                out.append(it)
    return out


def load_category(cat_id, force=False):
    logged = yt_store.has_account()
    subs = yt_store.subscriptions()

    if cat_id == "fav":
        return yt_store.favorites()

    if cat_id == "recent":
        loc = yt_store.recent_list()
        rem = []
        if logged:
            try:
                rem = load_browse_videos("FEhistory", label="Verlauf")
            except Exception:
                rem = []
        return _dedup_videos(loc, rem)[:yt_store.RECENT_MAX]

    if cat_id == "subs":
        if force:
            _CH_CACHE.pop("local_subs", None)
        rows = []
        if logged:
            rows.append({
                "id": "yt_acct_channels",
                "name": "Abonnierte Kanäle anzeigen",
                "is_action": "acct_channels",
                "icon_name": "yt_subs.png",
                "cat_name": "Meine Abonnements · Kanäle",
                "duration": "",
                "plot": "Öffnet die Liste aller Kanäle, die in deinem Google-Konto abonniert sind.",
                "logo": "",
            })
            if subs:
                rows.append({
                    "id": "yt_local_subs_all",
                    "name": "Am TV gemerkte Kanäle (%d)" % len(subs),
                    "is_action": "local_subs_all",
                    "icon_name": "yt_channel.png",
                    "cat_name": "Lokale Kanal-Abos",
                    "duration": "",
                    "plot": "Neueste Videos deiner direkt am TV abonnierten Kanäle.",
                    "logo": "",
                })
            try:
                rows.extend(load_account_feed())
            except Exception:
                if subs:
                    rows.extend(load_local_subs_feed())
            return rows
        rows.append(_login_prompt_row("Für deine Google-Konto-Abonnements bitte einmalig per Handy-Code anmelden."))
        if subs:
            rows.append({
                "id": "yt_local_subs_all",
                "name": "Alle am TV abonnierten Kanäle laden (%d)" % len(subs),
                "is_action": "local_subs_all",
                "icon_name": "yt_subs.png",
                "cat_name": "Kanal-Abos (Direkt am TV)",
                "duration": "",
                "plot": "Neueste Videos aller direkt am TV gemerkten Kanäle.",
                "logo": "",
            })
            for s in subs:
                rows.append({
                    "id": "yt_sub_ch_" + (s.get("channelId") or ""),
                    "name": "Kanal: %s" % (s.get("channel") or s.get("channelId") or ""),
                    "is_action": "open_channel",
                    "channelId": s.get("channelId") or "",
                    "channel": s.get("channel") or "",
                    "cat_name": "Abonnierter Kanal",
                    "duration": "",
                    "plot": "Neueste Videos von „%s“ laden." % (s.get("channel") or ""),
                    "logo": "",
                })
        return rows

    if cat_id == "home":
        if logged:
            try:
                res = load_browse_videos("FEwhat_to_watch", label="Empfehlungen")
                if res:
                    return res
            except Exception:
                pass
        seed = (yt_store.recent_list() or yt_store.favorites() or [None])[0]
        if seed and seed.get("videoId"):
            try:
                rel = load_related(seed["videoId"])
                if rel:
                    return rel
            except Exception:
                pass
        return search_youtube("deutschland", params="CAMSBAgDEAE%3D", cat_label="Empfehlungen")

    if cat_id == "related":
        seed = None
        for cand_list in (yt_store.recent_list(), yt_store.favorites()):
            for x in (cand_list or []):
                if isinstance(x, dict) and x.get("videoId"):
                    seed = x
                    break
            if seed:
                break
        if not seed and logged:
            try:
                hist = load_browse_videos("FEhistory", label="Verlauf")
                if hist:
                    seed = hist[0]
            except Exception:
                pass
        if seed and seed.get("videoId"):
            rel = load_related(seed["videoId"])
            if rel:
                stitle = yt_store.to_unicode(seed.get("name") or "")[:36]
                for r in rel:
                    if stitle:
                        r["cat_name"] = "Ähnlich zu „%s“" % stitle
                return rel
        return load_category("home")

    if cat_id == "trending":
        now = time.time()
        hit = _CAT_CACHE.get("trending")
        if hit and (now - hit[0]) < 600:
            return list(hit[1])
        res = search_youtube("deutschland", params="CAMSBAgDEAE%3D", cat_label="Angesagt")
        _CAT_CACHE["trending"] = (now, res)
        return list(res)

    if cat_id == "search":
        rows = [{
            "id": "yt_new_search",
            "name": "Neue YouTube-Suche starten …",
            "is_action": "new_search",
            "icon_name": "yt_search.png",
            "cat_name": "YouTube · Suche",
            "duration": "",
            "plot": "Tastatur öffnen und nach Videos, Kanälen, Konzerten oder Live-Streams suchen.",
            "logo": "",
        }]
        hist = yt_store.search_history()
        for q in hist:
            rows.append({
                "id": "yt_hist_" + q,
                "name": "Suche: %s" % q,
                "is_action": "run_search",
                "query": q,
                "cat_name": "Suchverlauf",
                "duration": "",
                "plot": "Gespeicherte Suche „%s“ erneut aufrufen." % q,
                "logo": "",
            })
        if hist:
            rows.append({
                "id": "yt_clear_hist",
                "name": "Suchverlauf löschen",
                "is_action": "clear_search_hist",
                "cat_name": "Suchverlauf",
                "duration": "",
                "plot": "Alle gespeicherten Suchbegriffe von der Box löschen.",
                "logo": "",
            })
        return rows

    if cat_id == "my_channel":
        rows = []
        if logged:
            try:
                my_vids = load_browse_videos("FEmy_videos", label="Mein Kanal")
                rows.extend(my_vids)
            except Exception:
                pass
            rows.extend([
                {
                    "id": "yt_acct_channels",
                    "name": "Abonnierte Kanäle",
                    "is_action": "acct_channels",
                    "icon_name": "yt_subs.png",
                    "cat_name": "Mein Kanal · Abos",
                    "duration": "",
                    "plot": "Alle Kanäle, die in deinem Google-Konto abonniert sind.",
                    "logo": "",
                },
                {
                    "id": "yt_acct_oauth",
                    "name": "Konto wechseln / neu verknüpfen (TV-Code)",
                    "is_action": "acct_oauth",
                    "icon_name": "yt_channel.png",
                    "cat_name": "YouTube Konto · Verbunden",
                    "duration": "Verbunden",
                    "plot": "Mit einem anderen Google-Konto über Handy-Code anmelden.",
                    "logo": "",
                },
                {
                    "id": "yt_acct_logout",
                    "name": "Konto abmelden",
                    "is_action": "acct_logout",
                    "cat_name": "YouTube Konto",
                    "duration": "",
                    "plot": "Gespeicherte YouTube-Anmeldung auf der Box entfernen.",
                    "logo": "",
                },
            ])
        else:
            rows.append(_login_prompt_row("Melde dich per Handy-Code an, um deine eigenen Kanal-Videos, Abos & Playlists zu sehen."))
        for s in subs:
            rows.append({
                "id": "yt_sub_ch_" + (s.get("channelId") or ""),
                "name": "TV-Abo: %s" % (s.get("channel") or s.get("channelId") or ""),
                "is_action": "open_channel",
                "channelId": s.get("channelId") or "",
                "channel": s.get("channel") or "",
                "cat_name": "Am TV abonnierter Kanal",
                "duration": "",
                "plot": "Neueste Videos von „%s“ laden." % (s.get("channel") or ""),
                "logo": "",
            })
        return rows

    if cat_id == "watch_later":
        if logged:
            try:
                return load_browse_videos("VLWL", label="Später ansehen")
            except Exception:
                pass
        return [_login_prompt_row("Für deine YouTube-„Später ansehen“-Liste bitte einmalig mit Handy-Code anmelden.")] + yt_store.favorites()

    if cat_id == "liked":
        loc_lk = yt_store.liked_videos()
        rem_lk = []
        if logged:
            try:
                rem_lk = load_browse_videos("VLLL", label="Positiv bewertet")
            except Exception:
                rem_lk = []
        res = _dedup_videos(loc_lk, rem_lk)
        if not res and not logged:
            return [_login_prompt_row("Melde dich per Handy-Code an, um alle positiv bewerteten Videos aus deinem Konto zu laden.")]
        return res

    if cat_id == "disliked":
        loc_dk = yt_store.disliked_videos()
        if loc_dk:
            return loc_dk
        return [{
            "id": "yt_dislike_info",
            "name": "Noch keine am TV negativ bewerteten Videos",
            "is_action": "noop_info",
            "icon_name": "yt_disliked.png",
            "cat_name": "Negativ bewertete Videos",
            "duration": "",
            "plot": "Tipp: Drücke auf einem beliebigen YouTube-Video die MENÜ-Taste -> „Negativ bewerten (👎)“, dann wird die Bewertung an YouTube gesendet und das Video erscheint hier.\n\n(Hinweis: Ältere am Handy/PC negativ bewertete Videos gibt YouTube seit der Dislike-Umstellung nicht mehr über die TV-Schnittstelle heraus.)",
            "logo": "",
        }]

    if cat_id == "playlists":
        rows = []
        favs = yt_store.favorites()
        if favs:
            rows.append({
                "id": "yt_pl_local_favs",
                "name": "DMC Favoriten (%d)" % len(favs),
                "is_action": "open_local_favs",
                "icon_name": "yt_fav.png",
                "cat_name": "Lokale Playlist",
                "duration": "%d Videos" % len(favs),
                "plot": "Deine auf der Box gespeicherten YouTube-Favoriten.",
                "logo": favs[0].get("logo") or "",
            })
        if logged:
            try:
                rows.extend(load_account_library())
            except Exception:
                pass
        else:
            rows.insert(0, _login_prompt_row("Melde dich per Handy-Code an, um alle deine YouTube-Wiedergabelisten zu sehen."))
        return rows

    if cat_id == "explore":
        topics = [
            ("Aktuelle Live-Streams & News (Deutsch)", "nachrichten live deutsch", "EgJAAQ%3D%3D", "Aktuell laufende deutsche Nachrichten-, Event- & TV-Livestreams."),
            ("Sport & Highlights (Bundesliga, CL, F1, Darts)", "sport highlights deutsch bundesliga champions league 2026", "", "Aktuelle Sport-Highlights und Zusammenfassungen auf Deutsch."),
            ("Video-Podcasts & Talk (Deutsch)", "video podcast talk deutsch komplett", "", "Beliebte deutsche Video-Podcasts, Interviews und Talkrunden in voller Länge."),
            ("Live-Konzerte & Festivals (Full-HD)", "live konzert komplett full hd", "", "Komplette Live-Konzerte, Festivals und Unplugged-Shows."),
            ("Dokus & Reportagen (Komplett HD)", "doku deutsch komplett hd", "", "Ausführliche deutschsprachige Dokumentationen und Reportagen."),
            ("Ganze Spielfilme (Deutsch & Kostenlos)", "ganzer film deutsch komplett hd", "", "Frei verfügbare komplette Spielfilme auf Deutsch."),
            ("Comedy & Kabarett (Ganze Programme)", "kabarett comedy deutsch komplett", "", "Stand-up-Comedy, Satire und komplette Kabarett-Abende."),
            ("Wissenschaft, Raumfahrt & Technik", "wissenschaft raumfahrt technik doku deutsch", "", "Wissen, Astronomie, Zukunftstechnik und Experimente."),
            ("Live-Webcams Weltweit (24/7 Live)", "live webcam 24/7", "EgJAAQ%3D%3D", "Weltweite Live-Webcams aus Städten, Häfen, Bergen und Natur."),
            ("Gaming & Let's Plays (Deutsch)", "gaming deutsch", "", "Aktuelle Gaming-Videos und Streams auf Deutsch."),
        ]
        out = []
        for idx_t, (ttl, q_t, p_t, pl_t) in enumerate(topics):
            out.append({
                "id": "yt_topic_%d" % idx_t,
                "name": ttl,
                "is_action": "run_topic",
                "icon_name": "yt_explore.png",
                "query": q_t,
                "params": p_t,
                "cat_name": "Themen & Live",
                "duration": "LIVE" if p_t else "1080p",
                "plot": pl_t,
                "logo": "",
            })
        return out

    cat = next((c for c in CATEGORIES if c["id"] == cat_id), None)
    if not cat:
        return []
    now = time.time()
    hit = _CAT_CACHE.get(cat_id)
    if hit and (now - hit[0]) < 600:
        return list(hit[1])
    res = search_youtube(cat.get("query") or "deutschland", params=cat.get("params") or "", cat_label=cat["name"])
    _CAT_CACHE[cat_id] = (now, res)
    return list(res)


def load_related(video_id):
    data = _post_json("https://www.youtube.com/youtubei/v1/next", {
        "context": {"client": WEB_CTX},
        "videoId": video_id,
    }, ua=WEB_UA)
    out = []
    seen = set([video_id])

    def walk(o):
        if isinstance(o, dict):
            cv = o.get("compactVideoRenderer")
            if isinstance(cv, dict) and cv.get("videoId"):
                vid = cv["videoId"]
                if vid not in seen:
                    seen.add(vid)
                    it = _vr_to_item(cv, cat_label="Ähnliches Video")
                    if it:
                        out.append(it)
            lv = o.get("lockupViewModel")
            if isinstance(lv, dict) and lv.get("contentId"):
                vid = lv["contentId"]
                if vid not in seen and len(vid) == 11:
                    seen.add(vid)
                    meta = ((lv.get("metadata") or {}).get("lockupMetadataViewModel") or {})
                    ttl = (meta.get("title") or {}).get("content") or "YouTube Video"
                    rows = ((meta.get("metadata") or {}).get("contentMetadataViewModel") or {}).get("metadataRows") or []
                    ch = ""
                    pub = ""
                    if rows and rows[0].get("metadataParts"):
                        _parts = rows[0]["metadataParts"]
                        ch = (_parts[0].get("text") or {}).get("content") or ""
                        for _p in reversed(_parts):
                            _t = ((_p.get("text") or {}).get("content") or "").strip()
                            if _t and _age_secs({"published": _t}) < 1e12:
                                pub = _t
                                break
                    out.append({
                        "videoId": vid,
                        "id": vid,
                        "name": yt_store.to_unicode(ttl).strip(),
                        "channel": yt_store.to_unicode(ch).strip(),
                        "channelId": "",
                        "duration": "",
                        "duration_s": 0,
                        "published": yt_store.to_unicode(pub).strip(),
                        "cat_name": "Ähnlich · %s" % ch if ch else "Ähnliches Video",
                        "logo": "https://i.ytimg.com/vi/%s/hqdefault.jpg" % vid,
                        "plot": ch or ttl,
                        "is_live": False,
                    })
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(data)
    return out[:25]


def _prune_thumbs():
    """Haelt den Vorschaubild-Cache klein, damit /tmp nicht volllaeuft."""
    try:
        d = yt_store.LOGO_CACHE
        if not os.path.isdir(d):
            return
        names = os.listdir(d)
        if len(names) <= _THUMB_MAX:
            return
        files = []
        for fn in names:
            fp = os.path.join(d, fn)
            try:
                files.append((os.path.getmtime(fp), fp))
            except Exception:
                pass
        files.sort()
        for _mt, fp in files[:len(files) - _THUMB_MAX]:
            try:
                os.remove(fp)
            except Exception:
                pass
    except Exception:
        pass


def fetch_thumb_async(url, cb):
    u = yt_store.u8(url).strip()
    if not u:
        return
    yt_store._ensure_dirs()
    fn = hashlib.md5(u.encode("utf-8") if not isinstance(u, bytes) else u).hexdigest() + ".jpg"
    path = os.path.join(yt_store.LOGO_CACHE, fn)
    if os.path.isfile(path) and os.path.getsize(path) > 128:
        cb(u, path)
        return

    def w():
        with _THUMB_SEM:
            try:
                if os.path.isfile(path) and os.path.getsize(path) > 128:
                    cb(u, path)
                    return
                req = Request(u, headers={"User-Agent": WEB_UA})
                resp = urlopen(req, context=_ssl_ctx(), timeout=8)
                raw = resp.read()
                resp.close()
                if raw and len(raw) > 128:
                    tmp = path + ".tmp"
                    with open(tmp, "wb") as f:
                        f.write(raw)
                    if os.path.exists(path):
                        os.remove(path)
                    os.rename(tmp, path)
                    _prune_thumbs()
                    cb(u, path)
            except Exception:
                pass

    t = threading.Thread(target=w)
    t.daemon = True
    t.start()


# ================================================================ Stream-Resolver + Localhost Range/FFmpeg Proxy
def _get_visitor_data():
    now = time.time()
    with _VISITOR_LOCK:
        if _VISITOR_CACHE[1] and (now - _VISITOR_CACHE[0]) < 1200:
            return _VISITOR_CACHE[1]
    try:
        d = _post_json("https://www.youtube.com/youtubei/v1/visitor_id", {
            "context": {"client": VOS_CTX},
        }, ua=VOS_UA, timeout=8)
        vd = yt_store.u8((d.get("responseContext") or {}).get("visitorData") or "")
        if vd:
            with _VISITOR_LOCK:
                _VISITOR_CACHE[0] = now
                _VISITOR_CACHE[1] = vd
            return vd
    except Exception:
        pass
    return _VISITOR_CACHE[1]


def _fetch_visionos_player(video_id):
    vd = _get_visitor_data()
    cctx = dict(VOS_CTX)
    hdrs = {
        "X-YouTube-Client-Name": "101",
        "X-YouTube-Client-Version": "1.02",
        "Origin": "https://www.youtube.com",
    }
    if vd:
        cctx["visitorData"] = vd
        hdrs["X-Goog-Visitor-Id"] = vd
    return _post_json("https://www.youtube.com/youtubei/v1/player", {
        "context": {"client": cctx},
        "videoId": video_id,
        "contentCheckOk": True,
        "racyCheckOk": True,
    }, ua=VOS_UA, timeout=12, extra_hdrs=hdrs)


def _has_hw_vp9():
    return os.path.exists("/sys/module/amvdec_vp9") or os.path.exists("/sys/class/vdec/vdec_status")


def _parse_hls_master(master_url, ua, max_h=1080, allow_vp9=False):
    req = Request(master_url, headers={"User-Agent": ua})
    resp = urlopen(req, context=_ssl_ctx(), timeout=12)
    try:
        master = resp.read().decode("utf-8", "replace")
    finally:
        try:
            resp.close()
        except Exception:
            pass
    lines = master.splitlines()
    audios = []
    videos = []
    for i, ln in enumerate(lines):
        if ln.startswith("#EXT-X-MEDIA:") and "TYPE=AUDIO" in ln:
            um = re.search(r'URI="([^"]+)"', ln)
            if not um:
                continue
            gm = re.search(r'GROUP-ID="([^"]+)"', ln)
            nm = re.search(r'NAME="([^"]+)"', ln)
            lm = re.search(r'LANGUAGE="([^"]+)"', ln)
            audios.append({
                "group": gm.group(1) if gm else "",
                "name": nm.group(1) if nm else "",
                "lang": (lm.group(1) if lm else "").lower(),
                "default": ("DEFAULT=YES" in ln),
                "url": um.group(1),
            })
        elif ln.startswith("#EXT-X-STREAM-INF:") and i + 1 < len(lines) and lines[i + 1].startswith("http"):
            rm = re.search(r'RESOLUTION=(\d+)x(\d+)', ln)
            cm = re.search(r'CODECS="([^"]+)"', ln)
            am = re.search(r'AUDIO="([^"]+)"', ln)
            bm = re.search(r'BANDWIDTH=(\d+)', ln)
            fm = re.search(r'FRAME-RATE=(\d+)', ln)
            h = int(rm.group(2)) if rm else 0
            videos.append({
                "height": h,
                "fps": int(fm.group(1)) if fm else 30,
                "codecs": (cm.group(1) if cm else "").lower(),
                "audio_group": am.group(1) if am else "",
                "bw": int(bm.group(1)) if bm else 0,
                "url": lines[i + 1].strip(),
            })
    if not videos:
        return None, None, 0, "avc"
    sort_key = lambda x: (x["height"] <= max_h, x["height"] if x["height"] <= max_h else -x["height"], "mp4a.40.2" in x["codecs"], x["bw"])
    avc = sorted([v for v in videos if "avc1" in v["codecs"]], key=sort_key, reverse=True)
    vp9 = sorted([v for v in videos if ("vp09" in v["codecs"] or "vp9" in v["codecs"])], key=sort_key, reverse=True)

    vcodec = "avc"
    if allow_vp9 and vp9 and (not avc or avc[0]["fps"] > 30 or vp9[0]["height"] > avc[0]["height"]):
        pv = vp9[0]
        vcodec = "vp9"
    else:
        pv = (avc or vp9 or videos)[0]
        if "vp09" in pv["codecs"] or "vp9" in pv["codecs"]:
            vcodec = "vp9"

    a_url = ""
    if audios:
        pool = [a for a in audios if a["group"] == pv["audio_group"]] or audios
        orig = [a for a in pool if "original" in a["name"].lower()]
        de_a = [a for a in pool if a["lang"].startswith("de")]
        dflt = [a for a in pool if a["default"]]
        # Inner playlist order puts higher-bitrate AAC after lower HE-AAC in each group
        pick = (orig or dflt or de_a or pool)[-1]
        a_url = pick["url"]
    return pv["url"], a_url, pv["height"], vcodec


def _fetch_player(video_id, ctx_obj, ua):
    return _post_json("https://www.youtube.com/youtubei/v1/player", {
        "context": {"client": ctx_obj},
        "videoId": video_id,
        "contentCheckOk": True,
        "racyCheckOk": True,
    }, ua=ua)


def _pick_avc_audio(afmts, max_h=1080, allow_vp9=False):
    v_avc = []
    v_vp9 = []
    a_cands = []
    for f in afmts:
        url = f.get("url") or ""
        if not url:
            continue
        mime = (f.get("mimeType") or "").lower()
        if "video/mp4" in mime and "avc1" in mime:
            h = int(f.get("height") or 0)
            fps = int(f.get("fps") or 0)
            br = int(f.get("bitrate") or 0)
            v_avc.append((h <= max_h, h, fps, br, f))
        elif allow_vp9 and "video/webm" in mime and ("vp9" in mime or "vp09" in mime):
            h = int(f.get("height") or 0)
            fps = int(f.get("fps") or 0)
            br = int(f.get("bitrate") or 0)
            v_vp9.append((h <= max_h, h, fps, br, f))
        elif "audio/mp4" in mime and "mp4a" in mime:
            br = int(f.get("bitrate") or 0)
            a_cands.append((br, f))
    v_avc.sort(key=lambda x: (x[0], x[1], x[2], x[3]), reverse=True)
    v_vp9.sort(key=lambda x: (x[0], x[1], x[2], x[3]), reverse=True)
    a_cands.sort(key=lambda x: x[0], reverse=True)
    af = a_cands[0][1] if a_cands else None
    if allow_vp9 and v_vp9 and (not v_avc or v_avc[0][2] > 30 or v_vp9[0][1] > v_avc[0][1]):
        return v_vp9[0][4], af, "vp9"
    return (v_avc[0][4] if v_avc else None), af, "avc"


class _ThreadedHTTPServer(SocketServer.ThreadingMixIn, BaseHTTPServer.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        pass


HLS_ROOT = "/tmp/dmc_yt_hls"
_HAS_HLS_MUXER = None


def _ffmpeg_has_hls_muxer():
    global _HAS_HLS_MUXER
    if _HAS_HLS_MUXER is not None:
        return _HAS_HLS_MUXER
    try:
        p = subprocess.Popen([FFMPEG_BIN, "-hide_banner", "-muxers"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out_b, _ = p.communicate()
        txt = (out_b or b"").decode("utf-8", "replace")
        _HAS_HLS_MUXER = bool(re.search(r"\bE\s+hls\b", txt))
    except Exception:
        _HAS_HLS_MUXER = False
    return _HAS_HLS_MUXER


class YTLocalProxy(object):
    def __init__(self):
        self._lock = threading.Lock()
        self._tokens = {}
        self._active_procs = set()
        self._hls_sessions = {}
        self._srv = None
        self._port = 0

    def ensure_started(self):
        with self._lock:
            if self._srv is not None:
                return self._port
            proxy_ref = self

            class Handler(BaseHTTPServer.BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def finish(self):
                    try:
                        BaseHTTPServer.BaseHTTPRequestHandler.finish(self)
                    except Exception:
                        pass

                def do_HEAD(self):
                    self.send_response(200)
                    self.end_headers()

                def do_GET(self):
                    parsed = urlparse(self.path)
                    path = parsed.path or ""
                    if path.startswith("/raw/"):
                        parts = path.strip("/").split("/")
                        if len(parts) != 3:
                            self.send_error(404)
                            return
                        kind, tok = parts[1], parts[2]
                        proxy_ref._serve_raw(self, kind, tok)
                    elif path.startswith("/hls/"):
                        parts = path.strip("/").split("/")
                        if len(parts) != 3:
                            self.send_error(404)
                            return
                        sid, fn = parts[1], parts[2]
                        proxy_ref._serve_hls_file(self, sid, fn)
                    elif path.startswith("/ts/") or path.startswith("/mkv/"):
                        parts = path.strip("/").split("/")
                        if len(parts) != 2:
                            self.send_error(404)
                            return
                        sid = parts[1]
                        for ext in (".ts", ".mkv"):
                            if sid.endswith(ext):
                                sid = sid[:-len(ext)]
                                break
                        proxy_ref._serve_ts_stream(self, sid)
                    else:
                        self.send_error(404)

            self._srv = _ThreadedHTTPServer(("127.0.0.1", 0), Handler)
            self._port = self._srv.server_address[1]
            t = threading.Thread(target=self._srv.serve_forever)
            t.daemon = True
            t.start()
            return self._port

    def stop_active_streams(self):
        with self._lock:
            procs = list(self._active_procs)
            self._active_procs.clear()
            sids = list(self._hls_sessions.items())
            self._hls_sessions.clear()
        for _, sess in sids:
            sess["stop"] = True
            cond = sess.get("cond")
            if cond is not None:
                try:
                    with cond:
                        cond.notify_all()
                except Exception:
                    pass
            p = sess.get("proc")
            if p is not None and p not in procs:
                procs.append(p)
        for p in procs:
            try:
                os.kill(p.pid, signal.SIGCONT)
            except Exception:
                pass
            try:
                p.kill()
            except Exception:
                pass
            try:
                p.wait()
            except Exception:
                pass
        for _, sess in sids:
            shutil.rmtree(sess.get("dir") or "", True)
        if os.path.isdir(HLS_ROOT):
            try:
                for d in os.listdir(HLS_ROOT):
                    shutil.rmtree(os.path.join(HLS_ROOT, d), True)
            except Exception:
                pass

    def register(self, info):
        self.ensure_started()
        tok = uuid.uuid4().hex[:12]
        with self._lock:
            if len(self._tokens) > 24:
                oldest = sorted(self._tokens.items(), key=lambda kv: kv[1].get("ts", 0))[:8]
                for k, _ in oldest:
                    self._tokens.pop(k, None)
            info["ts"] = time.time()
            self._tokens[tok] = info
        return tok, self._port

    def get_token(self, tok):
        with self._lock:
            return self._tokens.get(tok)

    def _probe_len(self, url, ua):
        req = Request(url, headers={"User-Agent": ua, "Range": "bytes=0-0"})
        resp = urlopen(req, context=_ssl_ctx(), timeout=10)
        try:
            cr = resp.headers.get("Content-Range") or ""
            if "/" in cr:
                return int(cr.split("/")[-1])
        finally:
            try:
                resp.close()
            except Exception:
                pass
        return 0

    def _serve_raw(self, handler, kind, tok):
        info = self.get_token(tok)
        if not info:
            handler.send_error(404)
            return
        url = info.get("v_url" if kind == "v" else "a_url") or ""
        total = int(info.get("v_len" if kind == "v" else "a_len") or 0)
        ua = info.get("ua") or IOS_UA
        if not url:
            handler.send_error(404)
            return
        try:
            if total <= 0:
                total = self._probe_len(url, ua)
                info["v_len" if kind == "v" else "a_len"] = total
            rng = handler.headers.get("Range") or ""
            start = 0
            end = max(0, total - 1) if total > 0 else 0
            is_partial = False
            if rng.startswith("bytes=") and total > 0:
                is_partial = True
                p = rng[6:].split("-", 1)
                start = int(p[0]) if p[0] else 0
                if len(p) > 1 and p[1]:
                    end = min(total - 1, int(p[1]))
            clen = max(0, end - start + 1) if total > 0 else 0
            handler.send_response(206 if is_partial else 200)
            handler.send_header("Accept-Ranges", "bytes")
            if clen > 0:
                handler.send_header("Content-Length", str(clen))
            if is_partial and total > 0:
                handler.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, total))
            handler.end_headers()
            if total <= 0:
                return
            pos = start
            ctx = _ssl_ctx()
            while pos <= end:
                c_end = min(end, pos + RANGE_CHUNK - 1)
                req = Request(url, headers={"User-Agent": ua, "Range": "bytes=%d-%d" % (pos, c_end)})
                resp = urlopen(req, context=ctx, timeout=12)
                try:
                    while True:
                        buf = resp.read(65536)
                        if not buf:
                            break
                        handler.wfile.write(buf)
                        pos += len(buf)
                        if pos > end:
                            break
                finally:
                    try:
                        resp.close()
                    except Exception:
                        pass
        except Exception:
            pass

    def _hls_max_seg(self, hdir):
        max_idx = -1
        try:
            for fn in os.listdir(hdir):
                if fn.startswith("seg_") and fn.endswith(".ts"):
                    try:
                        idx = int(fn[4:-3])
                        if idx > max_idx:
                            max_idx = idx
                    except Exception:
                        pass
        except Exception:
            pass
        return max_idx

    def _hls_resume_if_needed(self, sess):
        p = sess.get("proc")
        if p is None or p.poll() is not None or sess.get("is_live"):
            return
        max_idx = self._hls_max_seg(sess["dir"])
        cap = max(5, sess["last_served"] + 8)
        if max_idx < cap and sess.get("paused"):
            try:
                os.kill(p.pid, signal.SIGCONT)
                sess["paused"] = False
            except Exception:
                pass

    def _prepare_ts_pipe(self, tok, info, sid, ss=0):
        """Streamt Video+Audio über FFmpeg pipe:1 (VP9->Matroska bzw. H.264->MPEG-TS) mit 6-MB-RAM-Fenster."""
        mode = info.get("mode")
        ua = info.get("ua") or IOS_UA
        is_live = bool(info.get("is_live"))
        is_vp9 = (info.get("vcodec") == "vp9")
        mux_tail = (
            ["-c:v", "copy", "-c:a", "mp2", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-live", "1", "-f", "matroska", "pipe:1"]
            if is_vp9 else
            ["-c:v", "copy", "-c:a", "mp2", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-f", "mpegts", "pipe:1"]
        )

        if mode == "hls":
            cmd = [
                FFMPEG_BIN, "-nostdin", "-v", "error",
                "-fflags", "+genpts",
                "-probesize", "300000", "-analyzeduration", "500000",
                "-user_agent", ua,
                "-i", info["hls_url"],
            ] + mux_tail
        elif mode == "hls_mux":
            cmd = [
                FFMPEG_BIN, "-nostdin", "-v", "error",
                "-fflags", "+genpts",
                "-probesize", "300000", "-analyzeduration", "500000",
                "-user_agent", ua,
            ]
            if ss > 0:
                cmd += ["-ss", str(int(ss))]
            cmd += [
                "-i", info["v_url"],
                "-probesize", "131072", "-analyzeduration", "300000",
                "-user_agent", ua,
            ]
            if ss > 0:
                cmd += ["-ss", str(int(ss))]
            cmd += ["-i", info["a_url"], "-map", "0:v:0", "-map", "1:a:0"] + mux_tail
        else:
            v_local = "http://127.0.0.1:%d/raw/v/%s" % (self._port, tok)
            a_local = "http://127.0.0.1:%d/raw/a/%s" % (self._port, tok)
            cmd = [
                FFMPEG_BIN, "-nostdin", "-v", "error",
                "-fflags", "+genpts",
                "-probesize", "300000", "-analyzeduration", "500000",
            ]
            if ss > 0:
                cmd += ["-ss", str(int(ss))]
            cmd += [
                "-i", v_local,
                "-probesize", "131072", "-analyzeduration", "300000",
            ]
            if ss > 0:
                cmd += ["-ss", str(int(ss))]
            cmd += ["-i", a_local, "-map", "0:v:0", "-map", "1:a:0"] + mux_tail

        devnull = open(os.devnull, "wb")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=devnull, bufsize=0)
        try:
            devnull.close()
        except Exception:
            pass

        cond = threading.Condition()
        sess = {
            "sid": sid,
            "dir": "",
            "proc": proc,
            "cond": cond,
            "chunks": [],       # [(start_off, bytes), ...]
            "base_off": 0,
            "write_off": 0,
            "max_read": 0,
            "eof": False,
            "stop": False,
            "is_live": is_live,
            "is_vp9": is_vp9,
        }
        with self._lock:
            self._hls_sessions[sid] = sess
            self._active_procs.add(proc)

        max_ahead = 6 * 1024 * 1024
        keep_behind = 768 * 1024

        def _pump():
            try:
                while not sess["stop"]:
                    buf = proc.stdout.read(32768)
                    if not buf:
                        break
                    with cond:
                        off = sess["write_off"]
                        sess["chunks"].append((off, buf))
                        sess["write_off"] = off + len(buf)
                        # Ältere Chunks hinter max_read - keep_behind freigeben
                        if is_live:
                            trim_before = max(0, sess["write_off"] - (3 * 1024 * 1024))
                        else:
                            trim_before = max(0, sess["max_read"] - keep_behind)
                        while len(sess["chunks"]) > 4 and (sess["chunks"][0][0] + len(sess["chunks"][0][1])) < trim_before:
                            sess["chunks"].pop(0)
                        if sess["chunks"]:
                            sess["base_off"] = sess["chunks"][0][0]
                        cond.notify_all()
                        # Backpressure bei VOD: FFmpeg pausiert automatisch über die Pipe, wenn der Player pausiert
                        while (not is_live) and (not sess["stop"]) and (sess["write_off"] - sess["max_read"]) > max_ahead:
                            cond.wait(0.25)
            except Exception:
                pass
            finally:
                with cond:
                    sess["eof"] = True
                    cond.notify_all()

        pt = threading.Thread(target=_pump)
        pt.daemon = True
        pt.start()

        deadline = time.time() + 22.0
        while time.time() < deadline and not sess["stop"]:
            if sess["write_off"] >= 65536:
                break
            if sess["eof"]:
                break
            time.sleep(0.05)

        if sess["write_off"] < 188:
            self.stop_active_streams()
            raise RuntimeError("Stream konnte nicht gestartet werden")
        if is_vp9:
            return "http://127.0.0.1:%d/mkv/%s.mkv" % (self._port, sid)
        return "http://127.0.0.1:%d/ts/%s.ts" % (self._port, sid)

    def _serve_ts_stream(self, handler, sid):
        with self._lock:
            sess = self._hls_sessions.get(sid)
        if not sess or sess.get("stop"):
            handler.send_error(404)
            return
        cond = sess["cond"]
        ctype = "video/x-matroska" if sess.get("is_vp9") else "video/mp2t"
        try:
            handler.send_response(200)
            handler.send_header("Content-Type", ctype)
            handler.send_header("Cache-Control", "no-cache")
            handler.end_headers()
            with cond:
                read_pos = sess["base_off"]
            while not sess["stop"]:
                chunk_to_send = None
                with cond:
                    if read_pos < sess["base_off"]:
                        read_pos = sess["base_off"]
                    for c_off, c_buf in sess["chunks"]:
                        c_end = c_off + len(c_buf)
                        if c_end > read_pos:
                            rel = max(0, read_pos - c_off)
                            chunk_to_send = c_buf[rel:]
                            read_pos = c_end
                            if read_pos > sess["max_read"]:
                                sess["max_read"] = read_pos
                            cond.notify_all()
                            break
                    if chunk_to_send is None:
                        if sess["eof"] or sess["stop"]:
                            break
                        cond.wait(0.5)
                        continue
                if chunk_to_send:
                    handler.wfile.write(chunk_to_send)
        except Exception:
            pass

    def prepare_hls(self, tok, ss=0):
        self.ensure_started()
        info = self.get_token(tok)
        if not info:
            raise RuntimeError("Ungültiges Stream-Token")
        self.stop_active_streams()

        sid = "%s_%d" % (tok, int(time.time() * 1000))
        if not _ffmpeg_has_hls_muxer() or info.get("vcodec") == "vp9":
            return self._prepare_ts_pipe(tok, info, sid, ss=ss)

        hdir = os.path.join(HLS_ROOT, sid)
        os.makedirs(hdir)

        mode = info.get("mode")
        ua = info.get("ua") or IOS_UA
        is_live = bool(info.get("is_live"))
        seg_pat = os.path.join(hdir, "seg_%05d.ts")
        m3u8_p = os.path.join(hdir, "index.m3u8")

        if mode == "hls":
            cmd = [
                FFMPEG_BIN, "-nostdin", "-y", "-v", "error",
                "-fflags", "+genpts",
                "-probesize", "300000", "-analyzeduration", "500000",
                "-user_agent", ua,
                "-i", info["hls_url"],
                "-c", "copy", "-f", "hls",
                "-hls_time", "2", "-hls_list_size", "8", "-hls_flags", "delete_segments",
                "-hls_segment_filename", seg_pat, m3u8_p,
            ]
        elif mode == "hls_mux":
            cmd = [
                FFMPEG_BIN, "-nostdin", "-y", "-v", "error",
                "-fflags", "+genpts",
                "-probesize", "300000", "-analyzeduration", "500000",
                "-user_agent", ua,
            ]
            if ss > 0:
                cmd += ["-ss", str(int(ss))]
            cmd += [
                "-i", info["v_url"],
                "-probesize", "131072", "-analyzeduration", "300000",
                "-user_agent", ua,
            ]
            if ss > 0:
                cmd += ["-ss", str(int(ss))]
            cmd += [
                "-i", info["a_url"], "-map", "0:v:0", "-map", "1:a:0",
                "-c", "copy", "-f", "hls",
                "-hls_time", "2", "-hls_list_size", "8" if is_live else "24", "-hls_flags", "delete_segments",
                "-hls_segment_filename", seg_pat, m3u8_p,
            ]
        else:
            v_local = "http://127.0.0.1:%d/raw/v/%s" % (self._port, tok)
            a_local = "http://127.0.0.1:%d/raw/a/%s" % (self._port, tok)
            cmd = [
                FFMPEG_BIN, "-nostdin", "-y", "-v", "error",
                "-fflags", "+genpts",
                "-probesize", "300000", "-analyzeduration", "500000",
            ]
            if ss > 0:
                cmd += ["-ss", str(int(ss))]
            cmd += [
                "-i", v_local,
                "-probesize", "131072", "-analyzeduration", "300000",
            ]
            if ss > 0:
                cmd += ["-ss", str(int(ss))]
            cmd += [
                "-i", a_local, "-map", "0:v:0", "-map", "1:a:0",
                "-c", "copy", "-f", "hls",
                "-hls_time", "2", "-hls_list_size", "24", "-hls_flags", "delete_segments",
                "-hls_segment_filename", seg_pat, m3u8_p,
            ]

        devnull = open(os.devnull, "wb")
        proc = subprocess.Popen(cmd, stdout=devnull, stderr=devnull)
        try:
            devnull.close()
        except Exception:
            pass

        sess = {
            "sid": sid,
            "dir": hdir,
            "proc": proc,
            "last_served": -1,
            "paused": False,
            "stop": False,
            "is_live": is_live,
        }
        with self._lock:
            self._hls_sessions[sid] = sess
            self._active_procs.add(proc)

        if not is_live:
            def monitor():
                while not sess["stop"] and proc.poll() is None:
                    try:
                        max_idx = self._hls_max_seg(hdir)
                        cap = max(5, sess["last_served"] + 8)
                        if max_idx >= cap and not sess["paused"]:
                            os.kill(p_pid(proc), signal.SIGSTOP)
                            sess["paused"] = True
                        elif max_idx < cap and sess["paused"]:
                            os.kill(p_pid(proc), signal.SIGCONT)
                            sess["paused"] = False
                    except Exception:
                        pass
                    time.sleep(0.15)

            def p_pid(p):
                return p.pid

            mt = threading.Thread(target=monitor)
            mt.daemon = True
            mt.start()

        # Warte maximal 25s bis erstes komplettes Segment in index.m3u8 eingetragen ist
        deadline = time.time() + 25.0
        ready_ok = False
        while time.time() < deadline and not sess["stop"]:
            if os.path.isfile(m3u8_p) and os.path.getsize(m3u8_p) > 25:
                try:
                    if b".ts" in open(m3u8_p, "rb").read():
                        ready_ok = True
                        break
                except Exception:
                    pass
            if proc.poll() is not None:
                break
            time.sleep(0.08)

        if not ready_ok:
            self.stop_active_streams()
            raise RuntimeError("HLS-Puffer konnte nicht gestartet werden")
        return "http://127.0.0.1:%d/hls/%s/index.m3u8" % (self._port, sid)

    def _serve_hls_file(self, handler, sid, fn):
        with self._lock:
            sess = self._hls_sessions.get(sid)
        if not sess or sess.get("stop"):
            handler.send_error(404)
            return
        safe_fn = os.path.basename(fn)
        fp = os.path.join(sess["dir"], safe_fn)
        if safe_fn.endswith(".ts") and safe_fn.startswith("seg_"):
            try:
                idx = int(safe_fn[4:-3])
                if idx > sess["last_served"]:
                    sess["last_served"] = idx
                self._hls_resume_if_needed(sess)
            except Exception:
                pass
        data = None
        if safe_fn.endswith(".m3u8"):
            for _ in range(6):
                if os.path.isfile(fp):
                    try:
                        raw = open(fp, "rb").read()
                        if b"#EXTM3U" in raw:
                            data = raw
                            break
                    except Exception:
                        pass
                time.sleep(0.03)
        elif os.path.isfile(fp):
            try:
                data = open(fp, "rb").read()
            except Exception:
                data = None
        if data is None:
            handler.send_error(404)
            return
        try:
            handler.send_response(200)
            handler.send_header("Content-Type", "application/vnd.apple.mpegurl" if safe_fn.endswith(".m3u8") else "video/mp2t")
            handler.send_header("Cache-Control", "no-cache")
            handler.send_header("Content-Length", str(len(data)))
            handler.end_headers()
            handler.wfile.write(data)
        except Exception:
            pass


PROXY = YTLocalProxy()


def _fill_video_meta(item, vd):
    dur_s = int(vd.get("lengthSeconds") or item.get("duration_s") or 0)
    desc = (vd.get("shortDescription") or "").strip()
    if desc:
        item["plot"] = desc
    if vd.get("author") and not item.get("channel"):
        item["channel"] = vd.get("author")
    if dur_s > 0:
        item["duration_s"] = dur_s
        item["duration"] = yt_store.fmt_sec(dur_s)
    return dur_s


def resolve_stream(item, max_h=1080, skip_visionos=False, allow_vp9=None):
    vid = item.get("videoId") or item.get("id") or ""
    if not vid:
        raise ValueError("Keine Video-ID")
    if allow_vp9 is None:
        allow_vp9 = _has_hw_vp9()

    # 1. Primär VISIONOS HLS (kein 1-MB-403-Abbruch, kein PO-Token, mit Original-Tonspur)
    if not skip_visionos:
        try:
            vdata = _fetch_visionos_player(vid)
            vps = vdata.get("playabilityStatus") or {}
            vsd = vdata.get("streamingData") or {}
            vvd = vdata.get("videoDetails") or {}
            vhls = vsd.get("hlsManifestUrl") or ""
            if vps.get("status") == "OK" and vhls:
                vis_live = bool(vvd.get("isLiveContent") or item.get("is_live"))
                dur_s = _fill_video_meta(item, vvd)
                v_u, a_u, vh, vcodec = _parse_hls_master(vhls, VOS_UA, max_h=max_h, allow_vp9=(bool(allow_vp9) and not vis_live))
                if v_u and a_u:
                    tok, port = PROXY.register({"mode": "hls_mux", "v_url": v_u, "a_url": a_u, "ua": VOS_UA, "is_live": vis_live, "vcodec": vcodec})
                    return {
                        "mode": "hls_mux",
                        "token": tok,
                        "port": port,
                        "quality": ("LIVE %dp" % vh if vh else "LIVE") if vis_live else ("%dp" % vh if vh else "HLS"),
                        "duration_s": 0 if vis_live else dur_s,
                        "is_live": vis_live,
                        "vcodec": vcodec,
                    }
                if v_u or vis_live:
                    tok, port = PROXY.register({"mode": "hls", "hls_url": v_u or vhls, "ua": VOS_UA, "is_live": vis_live, "vcodec": vcodec})
                    return {"mode": "hls", "token": tok, "port": port, "quality": "LIVE" if vis_live else ("%dp" % vh if vh else "HLS"), "duration_s": 0 if vis_live else dur_s, "is_live": vis_live}
        except Exception:
            pass

    # 2. Fallback: ANDROID (bei VP9-Bedarf) / IOS
    if allow_vp9:
        data = _fetch_player(vid, AND_CTX, AND_UA)
        used_ua = AND_UA
        if (data.get("playabilityStatus") or {}).get("status") != "OK":
            data = _fetch_player(vid, IOS_CTX, IOS_UA)
            used_ua = IOS_UA
    else:
        data = _fetch_player(vid, IOS_CTX, IOS_UA)
        used_ua = IOS_UA
    ps = data.get("playabilityStatus") or {}
    sd = data.get("streamingData") or {}
    vd = data.get("videoDetails") or {}
    is_live = bool(vd.get("isLiveContent") or item.get("is_live"))

    if ps.get("status") != "OK" or (is_live and not sd.get("hlsManifestUrl")):
        alt_ctx, alt_ua = (IOS_CTX, IOS_UA) if used_ua == AND_UA else (AND_CTX, AND_UA)
        data2 = _fetch_player(vid, alt_ctx, alt_ua)
        ps2 = data2.get("playabilityStatus") or {}
        if ps2.get("status") == "OK":
            data, ps, sd, vd = data2, ps2, (data2.get("streamingData") or {}), (data2.get("videoDetails") or {})
            used_ua = alt_ua

    if ps.get("status") != "OK":
        raise RuntimeError(ps.get("reason") or "Video nicht abrufbar (%s)" % (ps.get("status") or "ERR"))

    dur_s = _fill_video_meta(item, vd)

    hls = sd.get("hlsManifestUrl") or ""
    if is_live and hls:
        tok, port = PROXY.register({"mode": "hls", "hls_url": hls, "ua": used_ua, "is_live": True})
        return {
            "mode": "hls",
            "token": tok,
            "port": port,
            "quality": "LIVE",
            "duration_s": 0,
            "is_live": True,
        }

    afmts = sd.get("adaptiveFormats") or []
    vf, af, vcodec = _pick_avc_audio(afmts, max_h=max_h, allow_vp9=bool(allow_vp9))
    if vf and af:
        h = int(vf.get("height") or 0)
        fps = int(vf.get("fps") or 0)
        qlbl = "%dp%d" % (h, fps) if fps >= 48 else "%dp" % h
        tok, port = PROXY.register({
            "mode": "mux",
            "v_url": vf["url"],
            "v_len": int(vf.get("contentLength") or 0),
            "a_url": af["url"],
            "a_len": int(af.get("contentLength") or 0),
            "ua": used_ua,
            "vcodec": vcodec,
        })
        return {
            "mode": "mux",
            "token": tok,
            "port": port,
            "quality": qlbl,
            "duration_s": dur_s,
            "is_live": False,
            "vcodec": vcodec,
        }

    if hls:
        tok, port = PROXY.register({"mode": "hls", "hls_url": hls, "ua": used_ua, "is_live": is_live})
        return {
            "mode": "hls",
            "token": tok,
            "port": port,
            "quality": "HLS",
            "duration_s": dur_s,
            "is_live": is_live,
        }

    raise RuntimeError("Kein kompatibler H.264/AAC-Stream gefunden.")


# ================================================================ Hintergrund-MP4-Download auf HDD
_DL_LOCK = threading.Lock()
_DL_ACTIVE = {}


def active_dl_count():
    with _DL_LOCK:
        return len(_DL_ACTIVE)


def _parse_ffmpeg_out_time(val):
    try:
        s = yt_store.to_unicode(val).strip()
        if not s or s.startswith("N/A") or s.startswith("-"):
            return 0.0
        parts = s.split(":")
        if len(parts) == 3:
            return int(parts[0]) * 3600.0 + int(parts[1]) * 60.0 + float(parts[2])
    except Exception:
        pass
    return 0.0


def active_dl_jobs():
    with _DL_LOCK:
        out = []
        now = time.time()
        for j in _DL_ACTIVE.values():
            cur_b = int(j.get("bytes") or 0)
            for cand_p in (j.get("tmp_path"), j.get("path")):
                fp = yt_store.u8(cand_p) if cand_p else ""
                if fp and os.path.exists(fp):
                    try:
                        cur_b = max(cur_b, os.path.getsize(fp))
                    except Exception:
                        pass
            kbps = float(j.get("kbps") or 0.0)
            if kbps <= 0.0 and cur_b > 0:
                el = max(0.5, now - float(j.get("started_at") or now))
                kbps = (cur_b / 1024.0) / el
            tot_b = int(j.get("total_bytes") or 0)
            if tot_b > 0 and cur_b > tot_b:
                tot_b = cur_b
            out.append({
                "kind": "yt",
                "title": j.get("name") or "YouTube",
                "bytes": cur_b,
                "total_bytes": tot_b,
                "kbps": kbps,
                "started_at": j.get("started_at") or now,
            })
        return out


def start_download(item, on_done=None):
    vid = item.get("videoId") or item.get("id") or ""
    if not vid or item.get("is_live"):
        return None, "no_direct"
    key = yt_store.item_key(item)
    with _DL_LOCK:
        if key in _DL_ACTIVE:
            return _DL_ACTIVE[key], "exists"
        rec_dir = yt_store.u8(yt_store.default_rec_dir())
        base_u = yt_store.safe_filename(item.get("name") or vid)
        out_path = os.path.join(rec_dir, yt_store.u8(base_u + ".mp4"))
        i = 2
        while os.path.exists(out_path):
            out_path = os.path.join(rec_dir, yt_store.u8("%s (%d).mp4" % (base_u, i)))
            i += 1
        tmp_path = out_path + yt_store.u8(".tmp.mp4")
        job = {
            "key": key,
            "name": item.get("name") or base_u,
            "path": out_path,
            "tmp_path": tmp_path,
            "bytes": 0,
            "total_bytes": 0,
            "kbps": 0.0,
            "started_at": time.time(),
        }
        _DL_ACTIVE[key] = job

    def worker():
        tmp = tmp_path
        try:
            item_copy = dict(item)
            res = resolve_stream(item_copy, max_h=1080, allow_vp9=False)
            info = PROXY.get_token(res["token"]) or {}
            known_tot = int((info.get("v_len") or 0) + (info.get("a_len") or 0))
            dur_s = int(res.get("duration_s") or item_copy.get("duration_s") or 0)
            job["total_bytes"] = known_tot
            dl_ua = info.get("ua") or IOS_UA
            if res["mode"] == "mux":
                v_u = "http://127.0.0.1:%d/raw/v/%s" % (res["port"], res["token"])
                a_u = "http://127.0.0.1:%d/raw/a/%s" % (res["port"], res["token"])
                cmd = [FFMPEG_BIN, "-nostdin", "-y", "-v", "error", "-nostats", "-progress", "pipe:1", "-i", v_u, "-i", a_u, "-c", "copy", "-movflags", "+faststart", tmp]
            elif res["mode"] == "hls_mux":
                cmd = [FFMPEG_BIN, "-nostdin", "-y", "-v", "error", "-nostats", "-progress", "pipe:1", "-user_agent", dl_ua, "-i", info["v_url"], "-user_agent", dl_ua, "-i", info["a_url"], "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", tmp]
            else:
                cmd = [FFMPEG_BIN, "-nostdin", "-y", "-v", "error", "-nostats", "-progress", "pipe:1", "-user_agent", dl_ua, "-i", info["hls_url"], "-c", "copy", "-movflags", "+faststart", tmp]
            cmd_fs = [yt_store.u8(x) for x in cmd]
            devnull = open(os.devnull, "wb")
            p = subprocess.Popen(cmd_fs, stdout=subprocess.PIPE, stderr=devnull)
            devnull.close()
            last_t = time.time()
            last_b = 0
            out_sec = 0.0
            try:
                if p.stdout is not None:
                    while True:
                        raw_ln = p.stdout.readline()
                        if not raw_ln:
                            break
                        ln = yt_store.to_unicode(raw_ln).strip()
                        if "=" not in ln:
                            continue
                        k_p, v_p = ln.split("=", 1)
                        k_p = k_p.strip()
                        v_p = v_p.strip()
                        if k_p == "total_size" and v_p.isdigit():
                            cur_sz = int(v_p)
                            if cur_sz > job["bytes"]:
                                job["bytes"] = cur_sz
                        elif k_p == "out_time":
                            ts_s = _parse_ffmpeg_out_time(v_p)
                            if ts_s > out_sec:
                                out_sec = ts_s
                        elif k_p == "progress":
                            cur_b = job["bytes"]
                            if os.path.exists(tmp):
                                try:
                                    cur_b = max(cur_b, os.path.getsize(tmp))
                                    job["bytes"] = cur_b
                                except Exception:
                                    pass
                            now_p = time.time()
                            if now_p - last_t >= 0.8:
                                job["kbps"] = max(0.0, ((cur_b - last_b) / 1024.0) / max(0.1, now_p - last_t))
                                last_t = now_p
                                last_b = cur_b
                            if known_tot <= 0 and dur_s > 0 and out_sec >= 1.0 and cur_b > 16384:
                                frac = min(0.99, max(0.02, out_sec / float(dur_s)))
                                job["total_bytes"] = max(cur_b + 1024, int(cur_b / frac))
            except Exception:
                pass
            finally:
                try:
                    if p.stdout is not None:
                        p.stdout.close()
                except Exception:
                    pass
            rc = p.wait()
            if rc == 0 and os.path.isfile(tmp) and os.path.getsize(tmp) > 4096:
                if os.path.exists(out_path):
                    os.remove(out_path)
                os.rename(tmp, out_path)
                final_sz = os.path.getsize(out_path)
                # Poster, .txt & .meta für DMC Movieplayer mitspeichern
                stem = os.path.splitext(out_path)[0]
                if item_copy.get("logo"):
                    try:
                        rsp = urlopen(Request(yt_store.u8(item_copy["logo"]), headers={"User-Agent": WEB_UA}), context=_ssl_ctx(), timeout=8)
                        img = rsp.read()
                        rsp.close()
                        if img and len(img) > 128:
                            with open(stem + yt_store.u8(".jpg"), "wb") as jf:
                                jf.write(img)
                    except Exception:
                        pass
                plot_u = yt_store.to_unicode(item_copy.get("plot") or "").strip()
                chan_u = yt_store.to_unicode(item_copy.get("channel") or item_copy.get("cat_name") or "").strip()
                txt_lines = []
                if plot_u:
                    txt_lines.append("Inhalt: %s" % plot_u)
                if chan_u:
                    txt_lines.append("Genre: YouTube · %s" % chan_u)
                if txt_lines:
                    try:
                        with open(stem + yt_store.u8(".txt"), "wb") as tf:
                            tf.write(("\n".join(txt_lines) + "\n").encode("utf-8", "replace"))
                    except Exception:
                        pass
                try:
                    t_clean = re.sub(r"[\r\n]+", " ", yt_store.to_unicode(item_copy.get("name") or base_u)).strip()
                    d_clean = re.sub(r"[\r\n]+", " ", plot_u).strip()[:500]
                    meta_lines = [
                        "4097:0:1:0:0:0:0:0:0:0:",
                        t_clean or "YouTube",
                        d_clean,
                        str(int(time.time())),
                        "DMC YouTube",
                        str(int(max(0, dur_s) * 90000)),
                        str(int(final_sz)),
                    ]
                    with open(out_path + yt_store.u8(".meta"), "wb") as mf:
                        mf.write(("\n".join(meta_lines) + "\n").encode("utf-8", "replace"))
                except Exception:
                    pass
            else:
                try:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                except Exception:
                    pass
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass
        finally:
            with _DL_LOCK:
                _DL_ACTIVE.pop(key, None)
            if on_done:
                try:
                    on_done()
                except Exception:
                    pass

    t = threading.Thread(target=worker)
    t.daemon = True
    t.start()
    return job, "started"
