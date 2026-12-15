# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import hashlib
import json
import os
import time
try:
    from urlparse import urlparse
except ImportError:
    from urllib.parse import urlparse

from . import i18n

OLD_CFG_DIR = "/etc/enigma2/lineaiptv"
CFG_DIR = "/data/lineaiptv" if os.path.isdir("/data") else OLD_CFG_DIR
SERVERS_FILE = os.path.join(CFG_DIR, "servers.json")
VERLAUF_FILE = os.path.join(CFG_DIR, "verlauf.json")
SETTINGS_FILE = os.path.join(CFG_DIR, "settings.json")
TIMERS_FILE = os.path.join(CFG_DIR, "timers.json")


def _migrate_old_dir():
    if CFG_DIR == OLD_CFG_DIR or not os.path.isdir(OLD_CFG_DIR):
        return
    try:
        if not os.path.isdir(CFG_DIR):
            os.makedirs(CFG_DIR)
        for fn in ("servers.json", "verlauf.json", "settings.json"):
            src = os.path.join(OLD_CFG_DIR, fn)
            dst = os.path.join(CFG_DIR, fn)
            if os.path.exists(src) and not os.path.exists(dst):
                with open(src, "rb") as f:
                    raw = f.read()
                with open(dst, "wb") as f:
                    f.write(raw)
    except Exception:
        pass


_migrate_old_dir()

KODINERDS_URL = "https://raw.githubusercontent.com/jnk22/kodinerds-iptv/master/iptv/kodi/kodi_tv_main.m3u"

DEFAULT_SETTINGS = {
    "lang": "",
    "buffer_mb": 4,
    "engine": "auto",
    "hls_ffmpeg": True,
    "subtitles": False,
    "autostart": False,
    "boot_autostart": False,
    "rec_dir": "/media/hdd/movie",
    "timer_pre_min": 2,
    "timer_post_min": 5,
    "vod_sort": "added",
}


def _ensure_dir():
    if not os.path.isdir(CFG_DIR):
        try:
            os.makedirs(CFG_DIR)
        except Exception:
            pass


def _read_json(path, default):
    try:
        if os.path.exists(path):
            with open(path, "rb") as f:
                raw = f.read().decode("utf-8", "replace")
            data = json.loads(raw)
            if isinstance(data, type(default)):
                return data
    except Exception:
        pass
    return dict(default) if isinstance(default, dict) else list(default)


def _write_json(path, data):
    _ensure_dir()
    try:
        tmp = path + ".tmp"
        txt = json.dumps(data, ensure_ascii=False, indent=2)
        if i18n.PY2 and isinstance(txt, unicode):
            raw = txt.encode("utf-8")
        else:
            raw = txt.encode("utf-8")
        with open(tmp, "wb") as f:
            f.write(raw)
        if os.path.exists(path):
            os.remove(path)
        os.rename(tmp, path)
    except Exception:
        pass


# ---------------------------------------------------------------- Settings
def get_settings():
    d = dict(DEFAULT_SETTINGS)
    d.update(_read_json(SETTINGS_FILE, {}))
    i18n.set_lang(d.get("lang", ""))
    return d


def save_settings(d):
    clean = dict(DEFAULT_SETTINGS)
    clean.update(d or {})
    i18n.set_lang(clean.get("lang", ""))
    _write_json(SETTINGS_FILE, clean)


# ---------------------------------------------------------------- Server-Profile
def short_name(name, server, m3u_url):
    n = (name or "").strip()
    if n:
        return n
    src = (m3u_url or "").strip() or (server or "").strip()
    if not src:
        return "Server"
    if not src.lower().startswith(("http://", "https://")):
        src = "http://" + src
    try:
        host = urlparse(src).hostname
        if host:
            return host
    except Exception:
        pass
    return src[:28]


def _load_servers_raw():
    d = _read_json(SERVERS_FILE, {"active": 0, "list": []})
    lst = d.get("list", [])
    if not isinstance(lst, list):
        lst = []
    act = int(d.get("active", 0) or 0)
    if lst and (act < 0 or act >= len(lst)):
        act = 0
    return {"active": act, "list": lst}


def servers_all():
    return _load_servers_raw()["list"]


def server_active_index():
    return _load_servers_raw()["active"]


def server_active():
    d = _load_servers_raw()
    lst = d["list"]
    if not lst:
        return None
    idx = max(0, min(len(lst) - 1, d["active"]))
    return lst[idx]


def server_id(srv):
    if not srv:
        return "none"
    key = "%s|%s|%s" % (srv.get("server", ""), srv.get("username", ""), srv.get("m3u_url", ""))
    return hashlib.md5(i18n.as_bytes(key)).hexdigest()[:12]


def server_add_or_update(prof, edit_idx=-1):
    d = _load_servers_raw()
    lst = d["list"]
    clean = {
        "name": (prof.get("name") or "").strip(),
        "server": (prof.get("server") or "").strip(),
        "username": (prof.get("username") or "").strip(),
        "password": (prof.get("password") or "").strip(),
        "m3u_url": (prof.get("m3u_url") or "").strip(),
    }
    if not clean["name"]:
        clean["name"] = short_name("", clean["server"], clean["m3u_url"])
    if 0 <= edit_idx < len(lst):
        lst[edit_idx] = clean
        d["active"] = edit_idx
    else:
        lst.append(clean)
        d["active"] = len(lst) - 1
    _write_json(SERVERS_FILE, d)
    return d["active"]


def server_activate(idx):
    d = _load_servers_raw()
    if 0 <= idx < len(d["list"]):
        d["active"] = idx
        _write_json(SERVERS_FILE, d)


def server_delete(idx):
    d = _load_servers_raw()
    lst = d["list"]
    if 0 <= idx < len(lst):
        lst.pop(idx)
        if not lst:
            d["active"] = 0
        elif d["active"] >= len(lst):
            d["active"] = len(lst) - 1
        _write_json(SERVERS_FILE, d)


_VERLAUF_MEM = None


# ---------------------------------------------------------------- Verlauf / Favoriten / Gesehen / Filter
def _load_verlauf():
    global _VERLAUF_MEM
    if _VERLAUF_MEM is not None:
        return _VERLAUF_MEM
    _VERLAUF_MEM = _read_json(VERLAUF_FILE, {
        "fav": {},          # srv_id -> list of item dicts
        "recent": {},       # srv_id -> list of item dicts
        "seen": [],         # list of watch keys (VOD & Serien-Folgen)
        "hidden_cats": {},  # srv_id -> list of cat names
        "hidden_ch": {},    # srv_id -> list of channel keys
        "last_ch": {},      # srv_id -> item dict (for autostart)
    })
    return _VERLAUF_MEM


def _save_verlauf(v):
    global _VERLAUF_MEM
    _VERLAUF_MEM = v
    _write_json(VERLAUF_FILE, v)


def seen_set():
    v = _load_verlauf()
    return set(v.get("seen") or [])


def item_key(ch):
    if not ch:
        return ""
    t = ch.get("type", "live")
    if ch.get("series_id"):
        return "%s|ser|%s" % (t, ch["series_id"])
    if ch.get("movie_id"):
        return "%s|mov|%s" % (t, ch["movie_id"])
    if ch.get("url"):
        return "%s|u|%s" % (t, hashlib.md5(i18n.as_bytes(ch["url"])).hexdigest()[:12])
    return "%s|n|%s" % (t, ch.get("name", ""))


def watch_key(ch):
    """Eindeutiger Schlüssel für ✓ Gesehen (Filme, Serien und Episoden)."""
    if not ch:
        return ""
    if ch.get("ep_id") and ch.get("series_id"):
        return "ep_%s_%s" % (ch["series_id"], ch["ep_id"])
    if ch.get("series_id"):
        return "ser_%s" % ch["series_id"]
    if ch.get("movie_id"):
        return "mov_%s" % ch["movie_id"]
    url = ch.get("url") or ""
    if url:
        return "u_%s" % hashlib.md5(i18n.as_bytes(url)).hexdigest()[:12]
    return ""


def is_seen(wk):
    if not wk:
        return False
    v = _load_verlauf()
    return wk in (v.get("seen") or [])


def mark_seen(wk, on=True):
    if not wk:
        return False
    v = _load_verlauf()
    seen = v.setdefault("seen", [])
    changed = False
    if on and wk not in seen:
        seen.append(wk)
        if len(seen) > 4000:
            seen[:] = seen[-4000:]
        changed = True
    elif (not on) and wk in seen:
        seen.remove(wk)
        changed = True
    if changed:
        _save_verlauf(v)
    return on


def toggle_seen(wk):
    if not wk:
        return False
    return mark_seen(wk, not is_seen(wk))


def fmt_resume(sec):
    sec = max(0, int(sec or 0))
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h > 0:
        return str("%d:%02d:%02d" % (h, m, s))
    return str("%02d:%02d" % (m, s))


def _resume_valid(pos_s, len_s=0):
    if pos_s < 15:
        return False
    if len_s > 90 and (pos_s >= len_s - 45 or pos_s >= int(len_s * 0.95)):
        return False
    return True


def all_resumes():
    v = _load_verlauf()
    res = v.get("resume") or {}
    out = {}
    if isinstance(res, dict):
        for k, row in res.items():
            if isinstance(row, dict):
                ps = int(row.get("pos") or 0)
                ls = int(row.get("len") or 0)
                if _resume_valid(ps, ls):
                    out[k] = ps
    return out


def get_resume(wk):
    if not wk:
        return 0
    v = _load_verlauf()
    row = (v.get("resume") or {}).get(wk)
    if not isinstance(row, dict):
        return 0
    ps = int(row.get("pos") or 0)
    ls = int(row.get("len") or 0)
    return ps if _resume_valid(ps, ls) else 0


def set_resume(wk, pos_s, len_s=0, force=False):
    if not wk:
        return
    ps = int(pos_s or 0)
    ls = int(len_s or 0)
    if ls > 90 and (ps >= ls - 45 or ps >= int(ls * 0.95)):
        clear_resume(wk)
        return
    if ps < 15:
        return
    v = _load_verlauf()
    res = v.setdefault("resume", {})
    old = res.get(wk)
    if (not force) and isinstance(old, dict):
        if abs(int(old.get("pos") or 0) - ps) < 8 and abs(int(old.get("len") or 0) - ls) < 8:
            return
    res[wk] = {"pos": ps, "len": ls, "ts": int(time.time())}
    if len(res) > 1500:
        oldest = sorted(res.items(), key=lambda kv: (kv[1] or {}).get("ts", 0))[:200]
        for ok, _ov in oldest:
            res.pop(ok, None)
    _save_verlauf(v)


def clear_resume(wk):
    if not wk:
        return
    v = _load_verlauf()
    res = v.get("resume")
    if isinstance(res, dict) and wk in res:
        res.pop(wk, None)
        _save_verlauf(v)


def is_fav(srv, ch):
    v = _load_verlauf()
    sid = server_id(srv)
    k = item_key(ch)
    for row in v.get("fav", {}).get(sid, []):
        if item_key(row) == k:
            return True
    return False


FAV_MAX = 20


def favorites(srv):
    v = _load_verlauf()
    # Deckel auch beim Lesen (alte Eintraege aus frueheren Versionen)
    return list(v.get("fav", {}).get(server_id(srv), []))[:FAV_MAX]


def toggle_fav(srv, ch):
    v = _load_verlauf()
    sid = server_id(srv)
    favs = v.setdefault("fav", {}).setdefault(sid, [])
    k = item_key(ch)
    for i, row in enumerate(favs):
        if item_key(row) == k:
            favs.pop(i)
            _save_verlauf(v)
            return False
    favs.insert(0, dict(ch))
    del favs[FAV_MAX:]
    _save_verlauf(v)
    return True


def recent_list(srv):
    v = _load_verlauf()
    # Deckel auch beim Lesen (alte Eintraege aus frueheren Versionen)
    return list(v.get("recent", {}).get(server_id(srv), []))[:15]


def clear_recent():
    v = _load_verlauf()
    v["recent"] = {}
    _save_verlauf(v)


def remember_recent(srv, ch):
    if not ch or not ch.get("url"):
        return
    v = _load_verlauf()
    sid = server_id(srv)
    rec = v.setdefault("recent", {}).setdefault(sid, [])
    k = item_key(ch)
    rec[:] = [r for r in rec if item_key(r) != k]
    rec.insert(0, dict(ch))
    if len(rec) > 15:
        rec[:] = rec[:15]
    v.setdefault("last_ch", {})[sid] = dict(ch)
    _save_verlauf(v)


def last_channel(srv):
    v = _load_verlauf()
    return v.get("last_ch", {}).get(server_id(srv))


def hidden_cats(srv):
    v = _load_verlauf()
    return set(v.get("hidden_cats", {}).get(server_id(srv), []))


def hidden_channels(srv):
    v = _load_verlauf()
    return set(v.get("hidden_ch", {}).get(server_id(srv), []))


def save_hidden(srv, cats_set, chans_set):
    v = _load_verlauf()
    sid = server_id(srv)
    v.setdefault("hidden_cats", {})[sid] = sorted(list(cats_set))
    v.setdefault("hidden_ch", {})[sid] = sorted(list(chans_set))
    _save_verlauf(v)


# ---------------------------------------------------------------- EPG-Timer
def load_timers():
    d = _read_json(TIMERS_FILE, [])
    return d if isinstance(d, list) else []


def save_timers(lst):
    _write_json(TIMERS_FILE, list(lst or []))
