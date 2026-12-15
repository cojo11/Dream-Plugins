# -*- coding: utf-8 -*-
"""Speicher für Favoriten, Suchverlauf, Konto-Cookies, Kanal-Abos und Wiedergabefortschritt in DMC YouTube."""
from __future__ import unicode_literals
import hashlib
import json
import os
import re
import threading
import time

DATA_DIR = "/data/dmc_yt" if os.path.isdir("/data") else "/etc/enigma2/dmc_yt"
STATE_FILE = os.path.join(DATA_DIR, "state.json")
COOKIES_FILE = os.path.join(DATA_DIR, "cookies.json")
OAUTH_FILE = os.path.join(DATA_DIR, "oauth.json")
LOGO_CACHE = "/tmp/dmc_cache/yt_thumbs"
RECENT_MAX = 15
_LOCK = threading.Lock()


def u8(val):
    if val is None:
        return str("")
    try:
        if isinstance(val, unicode):
            return val.encode("utf-8", "replace")
        return str(val)
    except NameError:
        if isinstance(val, bytes):
            return val.decode("utf-8", "replace")
        return str(val)


def to_unicode(val):
    if val is None:
        return ""
    try:
        if isinstance(val, bytes):
            return val.decode("utf-8", "replace")
    except Exception:
        pass
    return val


def _ensure_dirs():
    for d in (DATA_DIR, LOGO_CACHE):
        if not os.path.isdir(d):
            try:
                os.makedirs(d)
            except Exception:
                pass


def default_rec_dir():
    for lp in ("/data/lineaiptv/settings.json", "/etc/enigma2/lineaiptv/settings.json"):
        try:
            if os.path.isfile(lp):
                with open(lp, "rb") as f:
                    cfg = json.loads(f.read().decode("utf-8"))
                rd = u8((cfg.get("rec_dir") or "").strip())
                if rd and os.path.isdir(rd):
                    return rd
        except Exception:
            pass
    for d in ("/media/hdd/movie", "/media/hdd", "/media/usb/movie", "/media/usb"):
        dp = u8(d)
        if os.path.isdir(dp):
            return dp
    return u8("/tmp")


def safe_filename(name, max_len=90):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", to_unicode(name or "YouTube")).strip()
    s = re.sub(r"\s+", " ", s).strip(" .")
    return (s[:max_len].strip(" .") or "YouTube")


def _load_state():
    _ensure_dirs()
    if os.path.isfile(STATE_FILE):
        try:
            with open(STATE_FILE, "rb") as f:
                d = json.loads(f.read().decode("utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {"favs": [], "recent": [], "resume": {}, "searches": [], "subs": []}


def _save_state(st):
    _ensure_dirs()
    tmp = STATE_FILE + ".tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(json.dumps(st, ensure_ascii=False, indent=2).encode("utf-8"))
        if os.path.exists(STATE_FILE):
            os.remove(STATE_FILE)
        os.rename(tmp, STATE_FILE)
    except Exception:
        pass


def item_key(it):
    if not isinstance(it, dict):
        return ""
    return "yt:%s" % to_unicode(it.get("videoId") or it.get("id") or "")


FAV_MAX = 20


def favorites():
    with _LOCK:
        return list(_load_state().get("favs") or [])[:FAV_MAX]


def is_fav(it):
    k = item_key(it)
    return bool(k and any(item_key(x) == k for x in favorites()))


def toggle_fav(it):
    k = item_key(it)
    if not k:
        return False
    with _LOCK:
        st = _load_state()
        favs = st.setdefault("favs", [])
        for i, x in enumerate(favs):
            if item_key(x) == k:
                favs.pop(i)
                _save_state(st)
                return False
        slim = {
            "videoId": it.get("videoId") or "",
            "id": it.get("id") or it.get("videoId") or "",
            "name": it.get("name") or "",
            "logo": it.get("logo") or "",
            "channel": it.get("channel") or "",
            "channelId": it.get("channelId") or "",
            "duration": it.get("duration") or "",
            "duration_s": int(it.get("duration_s") or 0),
            "cat_name": it.get("cat_name") or "YouTube",
            "plot": it.get("plot") or "",
            "is_live": bool(it.get("is_live")),
        }
        favs.insert(0, slim)
        st["favs"] = favs[:FAV_MAX]
        _save_state(st)
        return True


def liked_videos():
    with _LOCK:
        return list(_load_state().get("liked") or [])


def disliked_videos():
    with _LOCK:
        return list(_load_state().get("disliked") or [])


def get_video_rating(it):
    k = item_key(it)
    if not k:
        return ""
    with _LOCK:
        st = _load_state()
        if any(item_key(x) == k for x in (st.get("liked") or [])):
            return "like"
        if any(item_key(x) == k for x in (st.get("disliked") or [])):
            return "dislike"
    return ""


def set_video_rating(it, rating):
    k = item_key(it)
    if not k:
        return ""
    slim = {
        "videoId": it.get("videoId") or "",
        "id": it.get("id") or it.get("videoId") or "",
        "name": it.get("name") or "",
        "logo": it.get("logo") or "",
        "channel": it.get("channel") or "",
        "channelId": it.get("channelId") or "",
        "duration": it.get("duration") or "",
        "duration_s": int(it.get("duration_s") or 0),
        "cat_name": it.get("cat_name") or "YouTube",
        "plot": it.get("plot") or "",
        "is_live": bool(it.get("is_live")),
    }
    with _LOCK:
        st = _load_state()
        lk = [x for x in (st.get("liked") or []) if item_key(x) != k]
        dk = [x for x in (st.get("disliked") or []) if item_key(x) != k]
        if rating == "like":
            lk.insert(0, slim)
        elif rating == "dislike":
            dk.insert(0, slim)
        st["liked"] = lk[:150]
        st["disliked"] = dk[:150]
        _save_state(st)
    return rating


SORT_MODES = ("new", "old", "az")


def get_sort():
    try:
        m = _load_state().get("yt_sort") or "new"
    except Exception:
        m = "new"
    return m if m in SORT_MODES else "new"


def set_sort(mode):
    if mode not in SORT_MODES:
        mode = "new"
    with _LOCK:
        st = _load_state()
        st["yt_sort"] = mode
        _save_state(st)
    return mode


def sort_label(mode):
    return {"new": "Neueste zuerst", "old": "Aelteste zuerst", "az": "A-Z"}.get(mode, "Neueste zuerst")


def recent_list():
    with _LOCK:
        # Deckel auch beim Lesen: alte Eintraege aus frueheren Versionen
        # werden sofort nicht mehr angezeigt und beim naechsten Speichern gekappt.
        return list(_load_state().get("recent") or [])[:RECENT_MAX]


def clear_recent():
    with _LOCK:
        st = _load_state()
        st["recent"] = []
        _save_state(st)


def remember_recent(it):
    k = item_key(it)
    if not k:
        return
    with _LOCK:
        st = _load_state()
        rec = [x for x in (st.get("recent") or []) if item_key(x) != k]
        slim = {
            "videoId": it.get("videoId") or "",
            "id": it.get("id") or it.get("videoId") or "",
            "name": it.get("name") or "",
            "logo": it.get("logo") or "",
            "channel": it.get("channel") or "",
            "channelId": it.get("channelId") or "",
            "duration": it.get("duration") or "",
            "duration_s": int(it.get("duration_s") or 0),
            "cat_name": it.get("cat_name") or "YouTube",
            "plot": it.get("plot") or "",
            "is_live": bool(it.get("is_live")),
        }
        rec.insert(0, slim)
        st["recent"] = rec[:RECENT_MAX]
        _save_state(st)


def search_history():
    with _LOCK:
        return list(_load_state().get("searches") or [])


def remember_search(query):
    q = to_unicode(query or "").strip()
    if not q:
        return
    with _LOCK:
        st = _load_state()
        cur = [x for x in (st.get("searches") or []) if x.lower() != q.lower()]
        cur.insert(0, q)
        st["searches"] = cur[:25]
        _save_state(st)


def clear_search_history():
    with _LOCK:
        st = _load_state()
        st["searches"] = []
        _save_state(st)


def fmt_sec(sec):
    s = max(0, int(sec or 0))
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return u8("%d:%02d:%02d" % (h, m, s))
    return u8("%02d:%02d" % (m, s))


def _resume_valid(pos_s, len_s=0):
    if pos_s < 15:
        return False
    if len_s > 90 and (pos_s >= len_s - 45 or pos_s >= int(len_s * 0.95)):
        return False
    return True


def all_resumes():
    with _LOCK:
        res = _load_state().get("resume") or {}
    out = {}
    for k, row in res.items():
        if isinstance(row, dict):
            ps = int(row.get("pos") or 0)
            ls = int(row.get("len") or 0)
            if _resume_valid(ps, ls):
                out[k] = ps
    return out


def get_resume(it):
    k = item_key(it)
    if not k:
        return 0
    with _LOCK:
        row = (_load_state().get("resume") or {}).get(k)
    if not isinstance(row, dict):
        return 0
    ps = int(row.get("pos") or 0)
    ls = int(row.get("len") or 0)
    return ps if _resume_valid(ps, ls) else 0


def set_resume(it, pos_s, len_s=0, force=False):
    if not it or it.get("is_live"):
        return
    k = item_key(it)
    if not k:
        return
    ps = int(pos_s or 0)
    ls = int(len_s or 0)
    if ls > 90 and (ps >= ls - 45 or ps >= int(ls * 0.95)):
        clear_resume(it)
        return
    if ps < 15:
        return
    with _LOCK:
        st = _load_state()
        res = st.setdefault("resume", {})
        old = res.get(k)
        if (not force) and isinstance(old, dict):
            if abs(int(old.get("pos") or 0) - ps) < 8:
                return
        res[k] = {"pos": ps, "len": ls, "ts": int(time.time())}
        if len(res) > 400:
            oldest = sorted(res.items(), key=lambda kv: (kv[1] or {}).get("ts", 0))[:80]
            for dk, _ in oldest:
                res.pop(dk, None)
        _save_state(st)


def clear_resume(it):
    k = item_key(it)
    if not k:
        return
    with _LOCK:
        st = _load_state()
        res = st.get("resume") or {}
        if k in res:
            res.pop(k, None)
            _save_state(st)


# ================================================================ Lokale Kanal-Abos
def subscriptions():
    with _LOCK:
        return list(_load_state().get("subs") or [])


def is_subscribed(channel_id):
    cid = to_unicode(channel_id or "").strip()
    return bool(cid and any(to_unicode(s.get("channelId") or "") == cid for s in subscriptions()))


def toggle_subscription(channel_id, channel_name):
    cid = to_unicode(channel_id or "").strip()
    cname = to_unicode(channel_name or cid).strip()
    if not cid:
        return False
    with _LOCK:
        st = _load_state()
        subs = st.setdefault("subs", [])
        for i, s in enumerate(subs):
            if to_unicode(s.get("channelId") or "") == cid:
                subs.pop(i)
                _save_state(st)
                return False
        subs.insert(0, {"channelId": cid, "channel": cname})
        st["subs"] = subs[:200]
        _save_state(st)
        return True


# ================================================================ Google-Konto-Cookies (cookies.txt / Cookie-Header)
def parse_cookies_text(raw_text):
    txt = to_unicode(raw_text or "").strip()
    cookies = {}
    if not txt:
        return cookies
    lines = txt.splitlines()
    netscape_hits = 0
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split("\t")
        if len(parts) >= 7:
            dom = parts[0].strip().lower()
            if "youtube.com" in dom or "google.com" in dom or dom == "":
                name = parts[5].strip()
                val = parts[6].strip()
                if name:
                    cookies[name] = val
                    netscape_hits += 1
    if netscape_hits == 0:
        # Fallback: roher Cookie-Header (k=v; k2=v2)
        cleaned = txt.lstrip("Cookie:").lstrip("cookie:").strip()
        for seg in cleaned.split(";"):
            if "=" in seg:
                k, v = seg.split("=", 1)
                k = k.strip()
                v = v.strip()
                if k and v:
                    cookies[k] = v
    return cookies


def save_cookies_text(raw_text):
    parsed = parse_cookies_text(raw_text)
    if not parsed:
        return 0
    _ensure_dirs()
    with _LOCK:
        tmp = COOKIES_FILE + ".tmp"
        with open(tmp, "wb") as f:
            f.write(json.dumps(parsed, ensure_ascii=False, indent=2).encode("utf-8"))
        if os.path.exists(COOKIES_FILE):
            os.remove(COOKIES_FILE)
        os.rename(tmp, COOKIES_FILE)
    return len(parsed)


def load_cookies():
    with _LOCK:
        if os.path.isfile(COOKIES_FILE):
            try:
                with open(COOKIES_FILE, "rb") as f:
                    d = json.loads(f.read().decode("utf-8"))
                if isinstance(d, dict):
                    return d
            except Exception:
                pass
    # Optional auch direkte cookies.txt Datei im Datenordner unterstützen
    raw_txt = os.path.join(DATA_DIR, "cookies.txt")
    if os.path.isfile(raw_txt):
        try:
            with open(raw_txt, "rb") as f:
                return parse_cookies_text(f.read().decode("utf-8", "replace"))
        except Exception:
            pass
    return {}


def has_account_cookies():
    ck = load_cookies()
    return bool(ck.get("__Secure-3PAPISID") or ck.get("SAPISID") or ck.get("__Secure-1PAPISID"))


def clear_cookies():
    with _LOCK:
        for p in (COOKIES_FILE, OAUTH_FILE, os.path.join(DATA_DIR, "cookies.txt")):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass


def load_oauth():
    with _LOCK:
        if os.path.isfile(OAUTH_FILE):
            try:
                with open(OAUTH_FILE, "rb") as f:
                    d = json.loads(f.read().decode("utf-8"))
                if isinstance(d, dict):
                    return d
            except Exception:
                pass
    return {}


def save_oauth(data):
    if not isinstance(data, dict):
        return
    _ensure_dirs()
    with _LOCK:
        tmp = OAUTH_FILE + ".tmp"
        with open(tmp, "wb") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
        if os.path.exists(OAUTH_FILE):
            os.remove(OAUTH_FILE)
        os.rename(tmp, OAUTH_FILE)


def has_oauth():
    d = load_oauth()
    return bool(d.get("refresh_token") or d.get("access_token"))


def has_account():
    return bool(has_oauth() or has_account_cookies())


def clear_account():
    clear_cookies()


def auth_headers(origin="https://www.youtube.com"):
    ck = load_cookies()
    if not ck:
        return {}
    sapisid = ck.get("__Secure-3PAPISID") or ck.get("SAPISID") or ck.get("__Secure-1PAPISID") or ""
    if not sapisid:
        return {}
    ts = str(int(time.time()))
    raw_sig = "%s %s %s" % (ts, sapisid, origin)
    hsh = hashlib.sha1(raw_sig.encode("utf-8")).hexdigest()
    hdrs = {
        "Cookie": u8("; ".join("%s=%s" % (k, v) for k, v in ck.items())),
        "Origin": u8(origin),
        "X-Origin": u8(origin),
        "X-Goog-AuthUser": "0",
    }
    if ck.get("__Secure-3PAPISID") or ck.get("SAPISID"):
        sid_auth = ck.get("SAPISID") or ck.get("__Secure-3PAPISID")
        h0 = hashlib.sha1(("%s %s %s" % (ts, sid_auth, origin)).encode("utf-8")).hexdigest()
        parts = ["SAPISIDHASH %s_%s" % (ts, h0)]
        if ck.get("__Secure-1PAPISID"):
            h1 = hashlib.sha1(("%s %s %s" % (ts, ck["__Secure-1PAPISID"], origin)).encode("utf-8")).hexdigest()
            parts.append("SAPISID1PHASH %s_%s" % (ts, h1))
        if ck.get("__Secure-3PAPISID"):
            h3 = hashlib.sha1(("%s %s %s" % (ts, ck["__Secure-3PAPISID"], origin)).encode("utf-8")).hexdigest()
            parts.append("SAPISID3PHASH %s_%s" % (ts, h3))
        hdrs["Authorization"] = u8(" ".join(parts))
    else:
        hdrs["Authorization"] = u8("SAPISIDHASH %s_%s" % (ts, hsh))
    return hdrs
