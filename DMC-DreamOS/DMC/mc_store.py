# -*- coding: utf-8 -*-
"""Speicher für Favoriten, Verlauf, Weiterschauen und Downloads im LineaMediaCenter."""
from __future__ import unicode_literals
import hashlib
import json
import os
import re
import shutil
import threading
import time

DATA_DIR = "/data/dmc" if os.path.isdir("/data") else "/etc/enigma2/dmc"
STATE_FILE = os.path.join(DATA_DIR, "state.json")
TMP_CACHE_ROOT = "/tmp/dmc_cache"
LOGO_CACHE = os.path.join(TMP_CACHE_ROOT, "thumbs")
ALL_TMP_CACHE_DIRS = (
    os.path.join(TMP_CACHE_ROOT, "thumbs"),
    os.path.join(TMP_CACHE_ROOT, "yt_thumbs"),
    os.path.join(TMP_CACHE_ROOT, "iptv_logos"),
    os.path.join(TMP_CACHE_ROOT, "epg"),
)
LEGACY_FLASH_CACHE_DIRS = (
    "/data/dmc_work",
    "/data/lineaiptv/epg",
    "/etc/enigma2/lineaiptv/epg",
    "/data/lineaiptv/logos",
    "/etc/enigma2/lineaiptv/logos",
    "/data/dmc/thumbs",
    "/etc/enigma2/dmc/thumbs",
    "/data/dmc_yt/thumbs",
    "/etc/enigma2/dmc_yt/thumbs",
    "/data/lineamediacenter",
    "/etc/enigma2/lineamediacenter",
)
DMC_VERSION = "4.12"
DMC_PLUGIN_NAME = "DMC"
DMC_TITLE = "DMC - DreamMultiMediaCenter v%s" % DMC_VERSION
_LOCK = threading.Lock()
_KEYMAP_LOADED = False
_STANDBY_HOOKED = False
_ACTIVE_PLAYERS = []
_STOP_STREAMS_CBS = []
_WAKE_TIMER = None
_WAKE_CONN = None


def ensure_keymap_loaded():
    global _KEYMAP_LOADED
    if _KEYMAP_LOADED:
        return
    _KEYMAP_LOADED = True
    try:
        from keymapparser import readKeymap
        km_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keymap.xml")
        if os.path.isfile(km_file):
            readKeymap(km_file)
    except Exception:
        pass


def u8(val):
    if val is None:
        return ""
    try:
        if isinstance(val, unicode):
            return val.encode("utf-8", "replace")
    except NameError:
        pass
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


def _load():
    _ensure_dirs()
    if not os.path.isfile(STATE_FILE):
        return {"fav": [], "recent": [], "resume": {}, "hidden_cats": [], "settings": {}}
    try:
        with open(STATE_FILE, "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
        if isinstance(data, dict):
            data.setdefault("fav", [])
            data.setdefault("recent", [])
            data.setdefault("resume", {})
            data.setdefault("hidden_cats", [])
            data.setdefault("settings", {})
            return data
    except Exception:
        pass
    return {"fav": [], "recent": [], "resume": {}, "hidden_cats": [], "settings": {}}


def _save(data):
    _ensure_dirs()
    tmp = STATE_FILE + ".tmp"
    with _LOCK:
        with open(tmp, "wb") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
        if os.path.exists(STATE_FILE):
            os.remove(STATE_FILE)
        os.rename(tmp, STATE_FILE)


def item_key(item):
    if not item:
        return ""
    portal = item.get("portal") or ""
    vid = item.get("id") or item.get("url") or item.get("name") or ""
    raw = "%s|%s" % (portal, vid)
    return hashlib.md5(u8(raw)).hexdigest()[:16]


def favorites():
    return list(_load().get("fav", []))


def is_fav(item):
    k = item_key(item)
    return any(item_key(x) == k for x in favorites())


def toggle_fav(item):
    d = _load()
    favs = d.setdefault("fav", [])
    k = item_key(item)
    for i, x in enumerate(favs):
        if item_key(x) == k:
            favs.pop(i)
            _save(d)
            return False
    clean = dict(item)
    clean.pop("_resolver", None)
    favs.insert(0, clean)
    _save(d)
    return True


def recent_list():
    # Deckel auch beim Lesen (alte Eintraege aus frueheren Versionen)
    return list(_load().get("recent", []))[:15]


def clear_recent():
    d = _load()
    d["recent"] = []
    _save(d)


def remember_recent(item):
    if not item:
        return
    d = _load()
    rec = d.setdefault("recent", [])
    k = item_key(item)
    rec[:] = [x for x in rec if item_key(x) != k]
    clean = dict(item)
    clean.pop("_resolver", None)
    rec.insert(0, clean)
    if len(rec) > 15:
        rec[:] = rec[:15]
    _save(d)


def fmt_sec(sec):
    sec = max(0, int(sec or 0))
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h > 0:
        return str("%d:%02d:%02d" % (h, m, s))
    return str("%02d:%02d" % (m, s))


def all_resumes():
    res = _load().get("resume") or {}
    out = {}
    for k, row in res.items():
        if isinstance(row, dict):
            ps = int(row.get("pos") or 0)
            ls = int(row.get("len") or 0)
            if ps >= 15 and not (ls > 90 and (ps >= ls - 45 or ps >= int(ls * 0.95))):
                out[k] = ps
    return out


def get_resume(item):
    k = item_key(item)
    if not k:
        return 0
    return all_resumes().get(k, 0)


def set_resume(item, pos_s, len_s=0, force=False):
    if not item or item.get("is_live"):
        return
    k = item_key(item)
    if not k:
        return
    ps = int(pos_s or 0)
    ls = int(len_s or 0)
    if ls > 90 and (ps >= ls - 45 or ps >= int(ls * 0.95)):
        clear_resume(item)
        return
    if ps < 15:
        return
    d = _load()
    res = d.setdefault("resume", {})
    old = res.get(k)
    if (not force) and isinstance(old, dict):
        if abs(int(old.get("pos") or 0) - ps) < 8:
            return
    res[k] = {"pos": ps, "len": ls, "ts": int(time.time())}
    if len(res) > 800:
        oldest = sorted(res.items(), key=lambda kv: (kv[1] or {}).get("ts", 0))[:150]
        for ok, _ in oldest:
            res.pop(ok, None)
    _save(d)


def clear_resume(item):
    k = item_key(item)
    if not k:
        return
    d = _load()
    res = d.get("resume")
    if isinstance(res, dict) and k in res:
        res.pop(k, None)
        _save(d)


def safe_filename(name):
    s = re.sub(r'[\\/:*?"<>|]+', "_", u8(name or "video")).strip(" ._")
    return s[:90] or "video"


def hidden_cats():
    hc = _load().get("hidden_cats") or []
    return [to_unicode(x) for x in hc if x]


def set_hidden_cats(cat_ids):
    d = _load()
    seen = []
    for x in (cat_ids or []):
        ux = to_unicode(x).strip()
        if ux and ux not in seen:
            seen.append(ux)
    d["hidden_cats"] = seen
    _save(d)


DEFAULT_DMC_SETTINGS = {
    "boot_open": False,
    "ext_menu": True,
    "start_cat": "cat:tv",
    "yt_max_h": 1080,
    "autoupdate_mode": "manual",
    "sidebar_mode": "fixed",
}


def get_dmc_settings():
    out = dict(DEFAULT_DMC_SETTINGS)
    saved = _load().get("settings")
    if isinstance(saved, dict):
        out.update(saved)
    return out


def save_dmc_settings(cfg):
    d = _load()
    cur = dict(DEFAULT_DMC_SETTINGS)
    if isinstance(d.get("settings"), dict):
        cur.update(d["settings"])
    if isinstance(cfg, dict):
        cur.update(cfg)
    d["settings"] = cur
    _save(d)
    return cur


def cleanup_legacy_caches():
    """Entfernt alte EPG-, Logo- und Vorschaubilder-Reste aus dem Flash (/data & /etc/enigma2)."""
    for ldir in LEGACY_FLASH_CACHE_DIRS:
        if os.path.exists(ldir):
            try:
                shutil.rmtree(ldir, ignore_errors=True)
            except Exception:
                pass


def prune_tmp_caches(max_img_mb=12):
    """Hält die Bilder- und EPG-Caches in /tmp/dmc_cache schlank."""
    now = time.time()
    epg_dir = os.path.join(TMP_CACHE_ROOT, "epg")
    if os.path.isdir(epg_dir):
        try:
            for fn in os.listdir(epg_dir):
                fp = os.path.join(epg_dir, fn)
                if os.path.isfile(fp) and (now - os.path.getmtime(fp)) > 6 * 3600:
                    try:
                        os.remove(fp)
                    except Exception:
                        pass
        except Exception:
            pass

    img_files = []
    total_b = 0
    for cdir in ALL_TMP_CACHE_DIRS[:3]:
        if os.path.isdir(cdir):
            try:
                for fn in os.listdir(cdir):
                    fp = os.path.join(cdir, fn)
                    if os.path.isfile(fp):
                        sz = os.path.getsize(fp)
                        mt = os.path.getmtime(fp)
                        total_b += sz
                        img_files.append((mt, sz, fp))
            except Exception:
                pass

    limit_b = int(max_img_mb * 1024 * 1024)
    if total_b > limit_b:
        target_b = int(max_img_mb * 0.7 * 1024 * 1024)
        img_files.sort(key=lambda x: x[0])
        for _mt, sz, fp in img_files:
            if total_b <= target_b:
                break
            try:
                os.remove(fp)
                total_b -= sz
            except Exception:
                pass


def thumbs_cache_info():
    cnt = 0
    total_b = 0
    for cdir in ALL_TMP_CACHE_DIRS:
        if os.path.isdir(cdir):
            try:
                for fn in os.listdir(cdir):
                    fp = os.path.join(cdir, fn)
                    if os.path.isfile(fp):
                        cnt += 1
                        total_b += os.path.getsize(fp)
            except Exception:
                pass
    return cnt, total_b / (1024.0 * 1024.0)


def cleanup_work_dir(keep_epg=False):
    """Bereinigt temporäre RAM-Caches in /tmp (und entfernt evtl. alte /data/dmc_work Reste komplett)."""
    if os.path.exists("/data/dmc_work"):
        try:
            shutil.rmtree("/data/dmc_work", ignore_errors=True)
        except Exception:
            pass
    if not keep_epg:
        for t_dir in (TMP_CACHE_ROOT, "/tmp/dmc_yt_hls"):
            if os.path.exists(t_dir):
                try:
                    shutil.rmtree(t_dir, ignore_errors=True)
                except Exception:
                    pass
        return
    for sub in ("thumbs", "yt_thumbs", "iptv_logos"):
        sp = os.path.join(TMP_CACHE_ROOT, sub)
        if os.path.exists(sp):
            try:
                shutil.rmtree(sp, ignore_errors=True)
            except Exception:
                pass


def clear_thumbs_cache():
    cleanup_legacy_caches()
    cleanup_work_dir(keep_epg=False)
    return 1


def migrate_bluepanel_entry():
    for bp_file in ("/etc/enigma2/bluepaneldesktop.json", "/tmp/.cache/gemini/bluepaneldesktop.json"):
        if not os.path.isfile(bp_file):
            continue
        try:
            with open(bp_file, "rb") as f:
                raw = f.read().decode("utf-8", "replace")
            upd = re.sub(r'"DMC - DreamMultiMediaCenter(?:\s+v[0-9][0-9A-Za-z._-]*)?"', '"%s"' % DMC_PLUGIN_NAME, raw)
            if upd != raw:
                tmp = bp_file + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(upd.encode("utf-8"))
                os.rename(tmp, bp_file)
        except Exception:
            pass


def is_in_standby():
    try:
        from Screens import Standby
        return getattr(Standby, "inStandby", None) is not None
    except Exception:
        return False


def was_timer_wakeup():
    if is_in_standby():
        return True
    try:
        from Tools.StbHardware import getFPWasTimerWakeup
        if getFPWasTimerWakeup():
            return True
    except Exception:
        pass
    return False


def register_stop_streams_cb(fn):
    if fn and fn not in _STOP_STREAMS_CBS:
        _STOP_STREAMS_CBS.append(fn)


def register_active_player(scr):
    ensure_standby_hook()
    if scr is not None and scr not in _ACTIVE_PLAYERS:
        _ACTIVE_PLAYERS.append(scr)


def unregister_active_player(scr):
    try:
        while scr in _ACTIVE_PLAYERS:
            _ACTIVE_PLAYERS.remove(scr)
    except Exception:
        pass


def _on_standby_entered(_cfg_elem=None):
    players = list(_ACTIVE_PLAYERS)
    for p in players:
        try:
            p._on_enter_standby()
        except Exception:
            pass
    for cb in list(_STOP_STREAMS_CBS):
        try:
            cb()
        except Exception:
            pass
    try:
        from Screens import Standby
        sb = getattr(Standby, "inStandby", None)
        if sb is not None and players:
            sb.prev_running_service = None
            sb.paused_service = None

            def _on_wake():
                global _WAKE_TIMER, _WAKE_CONN
                try:
                    from enigma import eTimer
                    _WAKE_TIMER = eTimer()

                    def _close_stopped_players():
                        for pl in list(players):
                            if getattr(pl, "_stopped_for_standby", False) and pl in _ACTIVE_PLAYERS:
                                try:
                                    pl.exit_player()
                                except Exception:
                                    pass

                    try:
                        _WAKE_CONN = _WAKE_TIMER.timeout.connect(_close_stopped_players)
                    except Exception:
                        _WAKE_TIMER.callback.append(_close_stopped_players)
                    _WAKE_TIMER.start(60, True)
                except Exception:
                    for pl in list(players):
                        if getattr(pl, "_stopped_for_standby", False) and pl in _ACTIVE_PLAYERS:
                            try:
                                pl.exit_player()
                            except Exception:
                                pass

            if _on_wake not in sb.onClose:
                sb.onClose.append(_on_wake)
    except Exception:
        pass


def ensure_standby_hook():
    global _STANDBY_HOOKED
    if _STANDBY_HOOKED:
        return
    try:
        from Components.config import config
        config.misc.standbyCounter.addNotifier(_on_standby_entered, initial_call=False)
        _STANDBY_HOOKED = True
    except Exception:
        pass
