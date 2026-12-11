# -*- coding: utf-8 -*-
"""
Aufnahme-Engine, VOD-Downloader und EPG-Timer-Manager für Linea IPTV (DreamOS 2.5 / 2.6).
- Live-TV Sofort- und Timer-Aufnahmen als Standard-.ts (+ .meta für EMC / MovieList)
- Schneller HTTP-Downloader für VOD-Filme & Serienfolgen (.mp4 / .mkv / .ts)
- Thread-sicher, arbeitet weiter auch wenn LineaIPTV im Hintergrund / Idle ist
"""
from __future__ import unicode_literals
import os
import re
import shutil
import signal
import ssl
import subprocess
import threading
import time
import uuid

try:
    from urllib2 import Request, urlopen, HTTPError, URLError
    from urlparse import urlparse
    from urllib import quote as url_quote
except ImportError:
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError, URLError
    from urllib.parse import urlparse, quote as url_quote

from . import i18n
from . import iptv_api
from . import speicher

USER_AGENT = "LineaIPTV/1.3 (DreamOS)"
FFMPEG_BIN = "/usr/bin/ffmpeg"
CHUNK_SIZE = 65536
VIDEO_EXTS = (
    ".ts", ".mts", ".m2ts", ".m2t", ".trp", ".tp",
    ".mkv", ".webm", ".mp4", ".m4v", ".mov", ".3gp", ".3g2", ".f4v",
    ".avi", ".divx", ".xvid", ".mpg", ".mpeg", ".mpe", ".mpv",
    ".vob", ".evo", ".iso", ".asf", ".wmv", ".flv", ".ogv", ".ogm", ".rm", ".rmvb",
)

_LOCK = threading.Lock()
_ACTIVE = {}   # job_id -> job dict
_HISTORY = []  # last 25 finished/failed jobs
_SCHED_STARTED = False
_SCHED_STOP = threading.Event()
_CHANGE_CBS = []
_SESSION_BROWSE_DIR = ""


def register_listener(cb):
    with _LOCK:
        if cb and cb not in _CHANGE_CBS:
            _CHANGE_CBS.append(cb)


def unregister_listener(cb):
    with _LOCK:
        while cb in _CHANGE_CBS:
            _CHANGE_CBS.remove(cb)


def _notify():
    with _LOCK:
        cbs = list(_CHANGE_CBS)
    for cb in cbs:
        try:
            cb()
        except Exception:
            pass


def _ssl_ctx():
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    except Exception:
        return None


def _is_writable_dir(d):
    try:
        if not os.path.isdir(d):
            return False
        test_p = os.path.join(d, ".linea_rw_test")
        with open(test_p, "wb") as f:
            f.write(b"1")
        os.remove(test_p)
        return True
    except Exception:
        return False


def _free_gb(path):
    try:
        st = os.statvfs(path)
        return (st.f_bavail * st.f_frsize) / (1024.0 * 1024.0 * 1024.0)
    except Exception:
        return 0.0


def _has_large_data_part():
    return os.path.isdir("/data") and (_free_gb("/data") >= 2.0)


def ensure_rec_dir(custom_dir=None):
    st = speicher.get_settings()
    cand = [custom_dir or st.get("rec_dir") or "/media/hdd/movie", "/media/hdd/movie", "/media/usb/movie"]
    if _has_large_data_part():
        cand.append("/data/movie")
    for d in cand:
        if not d:
            continue
        dp = i18n.u8(d)
        parent = os.path.dirname(dp.rstrip(i18n.u8("/")))
        try:
            if not os.path.isdir(dp) and parent and os.path.isdir(parent) and os.access(parent, os.W_OK):
                os.makedirs(dp)
        except Exception:
            pass
        if _is_writable_dir(dp):
            return dp
    return i18n.u8("/tmp")


def get_browse_dir(custom_dir=None):
    """Gibt den in dieser Sitzung geöffneten Ordner zurueck (nach Neustart/Beenden wieder rec_dir)."""
    if custom_dir:
        dp = i18n.u8(custom_dir)
        if os.path.isdir(dp):
            return dp
    if _SESSION_BROWSE_DIR:
        dp = i18n.u8(_SESSION_BROWSE_DIR)
        if os.path.isdir(dp):
            return dp
    return ensure_rec_dir()


def set_browse_dir(path):
    global _SESSION_BROWSE_DIR
    _SESSION_BROWSE_DIR = i18n.to_unicode(path or "")


def reset_browse_dir():
    global _SESSION_BROWSE_DIR
    _SESSION_BROWSE_DIR = ""


def is_nondefault_browse_dir(path=None):
    try:
        def_d = os.path.normpath(i18n.to_unicode(ensure_rec_dir())).rstrip("/")
        cur_d = os.path.normpath(i18n.to_unicode(path if path is not None else get_browse_dir())).rstrip("/")
        return bool(cur_d and def_d and cur_d != def_d)
    except Exception:
        return False


def rec_dir_choices():
    st = speicher.get_settings()
    raw = [st.get("rec_dir") or "", "/media/hdd/movie", "/media/usb/movie"]
    if _has_large_data_part():
        raw.append("/data/movie")
    out = []
    seen = set()
    for d in raw:
        if not d:
            continue
        dp = i18n.u8(d)
        if dp in seen:
            continue
        seen.add(dp)
        parent = os.path.dirname(dp.rstrip(i18n.u8("/")))
        mount_ok = os.path.isdir(dp) or (parent and os.path.isdir(parent) and os.access(parent, os.W_OK))
        if not mount_ok:
            continue
        probe = dp if os.path.isdir(dp) else parent
        gb = _free_gb(probe)
        lbl = ("%s (%.0f GB frei)" % (i18n.to_unicode(dp), gb)) if gb >= 1.0 else i18n.to_unicode(dp)
        out.append((i18n.u8(lbl), dp))
    if not out:
        fb = "/data/movie" if _has_large_data_part() else "/tmp"
        out.append((i18n.u8(fb), i18n.u8(fb)))
    return out


def safe_filename(txt, max_len=88):
    s = i18n.to_unicode(txt or "").strip()
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", s)
    s = re.sub(r"\s+", " ", s).strip(" .")
    if len(s) > max_len:
        s = s[:max_len].strip(" .")
    return s or "Aufnahme"


def _unique_path(directory, stem, ext):
    dir_p = i18n.u8(directory)
    base = safe_filename(stem)
    cand = os.path.join(dir_p, i18n.u8("%s%s" % (base, ext)))
    idx = 2
    while os.path.exists(cand):
        cand = os.path.join(dir_p, i18n.u8("%s_%d%s" % (base, idx, ext)))
        idx += 1
    return cand


def _write_meta(filepath, sref, title, desc, start_ts, duration_s=0, filesize=0, tags="LineaIPTV"):
    try:
        t_u = i18n.u8(re.sub(r"[\r\n]+", " ", title or "").strip())
        d_u = i18n.u8(re.sub(r"[\r\n]+", " ", desc or "").strip())[:500]
        pts = int(max(0, duration_s) * 90000)
        lines = [
            i18n.u8(sref),
            t_u or "Aufnahme",
            d_u,
            str(int(start_ts or time.time())),
            i18n.u8(tags),
            str(pts),
            str(int(filesize)),
        ]
        with open(i18n.u8(filepath) + i18n.u8(".meta"), "wb") as f:
            f.write(b"\n".join([x.encode("utf-8", "replace") if not isinstance(x, bytes) else x for x in lines]) + b"\n")
    except Exception:
        pass


def _update_timer_status(timer_id, new_status):
    if not timer_id:
        return
    try:
        timers = speicher.load_timers()
        changed = False
        for t in timers:
            if t.get("id") == timer_id:
                if t.get("status") != new_status:
                    t["status"] = new_status
                    changed = True
                break
        if changed:
            speicher.save_timers(timers)
            _notify()
    except Exception:
        pass


def _finish_job(job, status="done", err=""):
    now = time.time()
    try:
        if os.path.exists(job["path"]):
            job["bytes"] = os.path.getsize(job["path"])
    except Exception:
        pass
    sref = "1:0:1:0:0:0:0:0:0:0:" if job["kind"] == "live" else "4097:0:1:0:0:0:0:0:0:0:"
    if status != "cancelled" and os.path.exists(job["path"]):
        _write_meta(
            job["path"],
            sref,
            job.get("title") or job.get("ch_name") or "Aufnahme",
            job.get("desc") or "",
            job["started_at"],
            duration_s=(now - job["started_at"]),
            filesize=job.get("bytes", 0),
        )
    job["status"] = status
    job["error"] = err
    job["ended_at"] = now
    with _LOCK:
        _ACTIVE.pop(job["id"], None)
        _HISTORY.insert(0, dict(
            id=job["id"],
            kind=job["kind"],
            ch_name=job.get("ch_name", ""),
            title=job.get("title", ""),
            path=job["path"],
            bytes=job.get("bytes", 0),
            status=status,
            error=err,
            started_at=job["started_at"],
            ended_at=now,
        ))
        if len(_HISTORY) > 25:
            _HISTORY[:] = _HISTORY[:25]
    if job.get("timer_id"):
        _update_timer_status(job["timer_id"], "done" if status == "done" else "error")
    _notify()


def _open_http(url, byte_offset=0, timeout=20):
    headers = {"User-Agent": USER_AGENT, "Connection": "keep-alive"}
    if byte_offset > 0:
        headers["Range"] = "bytes=%d-" % byte_offset
    req = Request(i18n.u8(url), headers=headers)
    ctx = _ssl_ctx()
    if ctx is not None:
        return urlopen(req, timeout=timeout, context=ctx)
    return urlopen(req, timeout=timeout)


def _live_record_worker(job):
    url = i18n.u8(job["url"])
    out_path = job["path"]
    stop_ev = job["stop_ev"]
    stop_at = job.get("stop_at", 0)
    use_ff = os.path.exists(FFMPEG_BIN)

    if use_ff:
        retries = 0
        part_idx = 1
        while not stop_ev.is_set():
            if stop_at and time.time() >= stop_at:
                break
            cur_path = out_path if part_idx == 1 else (out_path[:-3] + i18n.u8("_p%d.ts" % part_idx))
            cmd = [
                FFMPEG_BIN,
                "-loglevel", "error",
                "-fflags", "+genpts+discardcorrupt",
                "-reconnect", "1",
                "-reconnect_streamed", "1",
                "-reconnect_delay_max", "3",
                "-user_agent", USER_AGENT,
                "-i", url,
                "-c", "copy",
                "-f", "mpegts",
                "-y",
                cur_path,
            ]
            proc = None
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                job["proc"] = proc
                while proc.poll() is None:
                    if stop_ev.is_set() or (stop_at and time.time() >= stop_at):
                        try:
                            proc.send_signal(signal.SIGINT)
                        except Exception:
                            try:
                                proc.terminate()
                            except Exception:
                                pass
                        t_w = time.time()
                        while proc.poll() is None and (time.time() - t_w < 2.0):
                            time.sleep(0.1)
                        if proc.poll() is None:
                            try:
                                proc.kill()
                            except Exception:
                                pass
                        break
                    try:
                        if os.path.exists(cur_path):
                            job["bytes"] = os.path.getsize(cur_path)
                    except Exception:
                        pass
                    time.sleep(0.5)
                job["proc"] = None
                if stop_ev.is_set() or (stop_at and time.time() >= stop_at):
                    _finish_job(job, "done")
                    return
                # Stream unerwartet beendet: falls Datei leer -> Raw-HTTP Fallback probieren, sonst Reconnect
                sz = os.path.getsize(cur_path) if os.path.exists(cur_path) else 0
                if sz == 0:
                    break
                if retries < 3:
                    retries += 1
                    part_idx += 1
                    time.sleep(1.5)
                    continue
                _finish_job(job, "done")
                return
            except Exception as e:
                job["proc"] = None
                if retries < 2 and not stop_ev.is_set():
                    retries += 1
                    time.sleep(1.5)
                    continue
                _finish_job(job, "error", str(e))
                return

    # Raw HTTP Fallback für direktes MPEG-TS (ohne ffmpeg oder falls ffmpeg 0 Bytes lieferte)
    resp = None
    f = None
    retries = 0
    try:
        f = open(out_path, "wb")
        while not stop_ev.is_set():
            if stop_at and time.time() >= stop_at:
                break
            try:
                resp = _open_http(url, timeout=15)
                while not stop_ev.is_set():
                    if stop_at and time.time() >= stop_at:
                        break
                    data = resp.read(CHUNK_SIZE)
                    if not data:
                        break
                    f.write(data)
                    job["bytes"] += len(data)
                try:
                    resp.close()
                except Exception:
                    pass
                resp = None
                if stop_ev.is_set() or (stop_at and time.time() >= stop_at):
                    break
                if retries < 3:
                    retries += 1
                    time.sleep(1.0)
                    continue
                break
            except Exception as e:
                if retries < 3 and not stop_ev.is_set():
                    retries += 1
                    time.sleep(1.5)
                    continue
                _finish_job(job, "error" if job["bytes"] == 0 else "done", str(e))
                return
    finally:
        if resp is not None:
            try:
                resp.close()
            except Exception:
                pass
        if f is not None:
            try:
                f.close()
            except Exception:
                pass
    _finish_job(job, "done" if job["bytes"] > 0 else "error", "" if job["bytes"] > 0 else "Stream leer")


def _stem_of(filepath):
    p = i18n.u8(filepath)
    root, _ext = os.path.splitext(p)
    return root


def _write_emc_txt(filepath, ch, info=None, desc=""):
    try:
        info = info or {}
        plot = i18n.to_unicode(info.get("plot") or desc or (ch or {}).get("plot") or "").strip()
        lines = []
        if plot:
            lines.append("Inhalt: %s" % plot)
            lines.append("")
        dur = i18n.to_unicode(info.get("duration") or (ch or {}).get("duration") or "").strip()
        if dur:
            lines.append("Laufzeit: %s" % dur)
        genre = i18n.to_unicode(info.get("genre") or "").strip()
        if genre:
            lines.append("Genre: %s" % genre)
        director = i18n.to_unicode(info.get("director") or "").strip()
        if director:
            lines.append("Regie: %s" % director)
        cast = i18n.to_unicode(info.get("cast") or "").strip()
        if cast:
            lines.append("Besetzung: %s" % cast)
        rel = i18n.to_unicode(info.get("releasedate") or info.get("year") or "").strip()
        if rel:
            lines.append("Erscheinungsdatum: %s" % rel)
        rating = i18n.to_unicode(info.get("rating") or "").strip()
        if rating:
            lines.append("Bewertung: %s" % rating)
        if not lines:
            cat = i18n.to_unicode((ch or {}).get("cat_name") or "").strip()
            if cat:
                lines.append("Kategorie: %s" % cat)
        if not lines:
            return
        txt_path = _stem_of(filepath) + i18n.u8(".txt")
        with open(txt_path, "wb") as f:
            f.write(i18n.as_bytes("\n".join(lines) + "\n"))
    except Exception:
        pass


def _save_poster(filepath, ch, info=None):
    try:
        cover_url = ((info or {}).get("cover") or (ch or {}).get("logo") or "").strip()
        if not cover_url or not cover_url.lower().startswith(("http://", "https://")):
            return
        resp = _open_http(cover_url, timeout=12)
        try:
            raw = resp.read()
        finally:
            try:
                resp.close()
            except Exception:
                pass
        if not raw or len(raw) < 256:
            return
        low = cover_url.lower().split("?")[0]
        ext = ".png" if (low.endswith(".png") or raw[:8] == b"\x89PNG\r\n\x1a\n") else ".jpg"
        cov_path = _stem_of(filepath) + i18n.u8(ext)
        with open(cov_path, "wb") as f:
            f.write(raw)
        return cov_path
    except Exception:
        return ""


def _prepare_vod_sidecars(job):
    try:
        ch = job.get("_ch") or {}
        srv = job.get("_srv")
        info = dict(job.get("_info") or ch.get("_vod_info") or {})
        if (not info) and ch.get("type") == "vod" and ch.get("movie_id") and srv:
            try:
                info = iptv_api.load_vod_info(srv, ch["movie_id"]) or {}
                if info:
                    ch["_vod_info"] = info
            except Exception:
                info = {}
        plot = i18n.to_unicode(info.get("plot") or job.get("desc") or ch.get("plot") or "").strip()
        if plot:
            job["desc"] = i18n.u8(plot)
        _write_meta(
            job["path"],
            "4097:0:1:0:0:0:0:0:0:0:",
            job.get("title") or job.get("ch_name") or "Film",
            job.get("desc") or "",
            job["started_at"],
        )
        _write_emc_txt(job["path"], ch, info=info, desc=job.get("desc") or "")
        _save_poster(job["path"], ch, info=info)
    except Exception:
        pass


def _cleanup_vod_sidecars(filepath):
    try:
        stem = _stem_of(filepath)
        for p in (
            i18n.u8(filepath),
            i18n.u8(filepath) + i18n.u8(".meta"),
            stem + i18n.u8(".txt"),
            stem + i18n.u8(".jpg"),
            stem + i18n.u8(".png"),
        ):
            if os.path.exists(p):
                os.remove(p)
    except Exception:
        pass


def _vod_download_worker(job):
    _prepare_vod_sidecars(job)
    url = i18n.u8(job["url"])
    out_path = i18n.u8(job["path"])
    stop_ev = job["stop_ev"]
    offset = 0
    retries = 0
    last_t = time.time()
    last_b = 0

    try:
        while not stop_ev.is_set():
            resp = None
            f = None
            try:
                resp = _open_http(url, byte_offset=offset, timeout=25)
                cl = resp.headers.get("Content-Length")
                if cl and cl.isdigit():
                    cl_i = int(cl)
                    job["total_bytes"] = (offset + cl_i) if offset > 0 else cl_i
                mode = "ab" if offset > 0 else "wb"
                f = open(out_path, mode)
                while not stop_ev.is_set():
                    data = resp.read(CHUNK_SIZE)
                    if not data:
                        break
                    f.write(data)
                    n = len(data)
                    offset += n
                    job["bytes"] = offset
                    now = time.time()
                    if now - last_t >= 0.8:
                        job["kbps"] = ((offset - last_b) / 1024.0) / max(0.1, now - last_t)
                        last_t = now
                        last_b = offset
                f.close()
                f = None
                resp.close()
                resp = None
                if stop_ev.is_set():
                    break
                if job["total_bytes"] > 0 and offset < job["total_bytes"] and retries < 3:
                    retries += 1
                    time.sleep(1.5)
                    continue
                break
            except Exception as e:
                if f is not None:
                    try:
                        f.close()
                    except Exception:
                        pass
                if resp is not None:
                    try:
                        resp.close()
                    except Exception:
                        pass
                if stop_ev.is_set():
                    break
                if retries < 3 and offset > 0:
                    retries += 1
                    time.sleep(1.5)
                    continue
                if offset == 0:
                    _cleanup_vod_sidecars(out_path)
                _finish_job(job, "error", str(e))
                return

        if stop_ev.is_set():
            _cleanup_vod_sidecars(out_path)
            _finish_job(job, "cancelled")
            return

        if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            _finish_job(job, "done")
        else:
            _finish_job(job, "error", "Download leer")
    except Exception as e:
        _finish_job(job, "error", str(e))


def is_recording_channel(ch):
    if not ch:
        return None
    u = ch.get("url") or ""
    with _LOCK:
        for j in _ACTIVE.values():
            if j.get("url") == u:
                return j
    return None


def start_live_recording(ch, title="", desc="", stop_at=0, timer_id=""):
    if not ch or not ch.get("url"):
        return None, "Keine Stream-URL"
    existing = is_recording_channel(ch)
    if existing:
        return existing, "exists"

    rec_dir = ensure_rec_dir()
    stamp = time.strftime("%Y%m%d %H%M", time.localtime())
    ch_name = i18n.to_unicode(ch.get("name") or "Live")
    t_str = i18n.to_unicode(title or "").strip()
    stem = "%s - %s - %s" % (stamp, ch_name, t_str) if t_str else "%s - %s" % (stamp, ch_name)
    out_path = _unique_path(rec_dir, stem, ".ts")

    _write_meta(out_path, "1:0:1:0:0:0:0:0:0:0:", t_str or ch_name, desc or "", time.time())
    jid = uuid.uuid4().hex[:10]
    job = {
        "id": jid,
        "kind": "live",
        "url": ch.get("url"),
        "ch_name": i18n.u8(ch_name),
        "title": i18n.u8(t_str or ch_name),
        "desc": i18n.u8(desc or ""),
        "path": out_path,
        "started_at": time.time(),
        "stop_at": int(stop_at or 0),
        "bytes": 0,
        "total_bytes": 0,
        "kbps": 0.0,
        "status": "recording",
        "proc": None,
        "stop_ev": threading.Event(),
        "timer_id": timer_id or "",
    }
    with _LOCK:
        _ACTIVE[jid] = job
    t = threading.Thread(target=_live_record_worker, args=(job,))
    t.daemon = True
    t.start()
    _notify()
    return job, "started"


def start_vod_download(ch, desc="", srv=None, info=None):
    if not ch or not ch.get("url"):
        return None, "Keine Video-URL"
    existing = is_recording_channel(ch)
    if existing:
        return existing, "exists"

    rec_dir = ensure_rec_dir()
    url_path = urlparse(ch.get("url") or "").path.lower()
    ext = ".mp4"
    for cand_ext in (".mkv", ".mp4", ".avi", ".ts", ".m4v", ".mov"):
        if url_path.endswith(cand_ext):
            ext = cand_ext
            break
    ch_name = i18n.to_unicode(ch.get("name") or "Film")
    out_path = _unique_path(rec_dir, ch_name, ext)
    use_desc = desc or ch.get("plot") or ch.get("cat_name") or ""
    _write_meta(out_path, "4097:0:1:0:0:0:0:0:0:0:", ch_name, use_desc, time.time())

    jid = uuid.uuid4().hex[:10]
    job = {
        "id": jid,
        "kind": "vod",
        "url": ch.get("url"),
        "ch_name": i18n.u8(ch_name),
        "title": i18n.u8(ch_name),
        "desc": i18n.u8(use_desc),
        "path": out_path,
        "started_at": time.time(),
        "stop_at": 0,
        "bytes": 0,
        "total_bytes": 0,
        "kbps": 0.0,
        "status": "downloading",
        "proc": None,
        "stop_ev": threading.Event(),
        "timer_id": "",
        "_ch": ch,
        "_srv": srv,
        "_info": info,
    }
    with _LOCK:
        _ACTIVE[jid] = job
    t = threading.Thread(target=_vod_download_worker, args=(job,))
    t.daemon = True
    t.start()
    _notify()
    return job, "started"


def stop_job(job_id):
    with _LOCK:
        job = _ACTIVE.get(job_id)
    if not job:
        return False
    job["stop_ev"].set()
    proc = job.get("proc")
    if proc is not None:
        try:
            proc.send_signal(signal.SIGINT)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
    _notify()
    return True


def toggle_live_recording(ch, title="", desc=""):
    cur = is_recording_channel(ch)
    if cur:
        stop_job(cur["id"])
        return cur, "stopped"
    return start_live_recording(ch, title=title, desc=desc)


def active_jobs():
    with _LOCK:
        rows = []
        for j in _ACTIVE.values():
            try:
                p = j["path"]
                if os.path.exists(p):
                    j["bytes"] = os.path.getsize(p)
            except Exception:
                pass
            rows.append(dict(j))
        rows.sort(key=lambda x: x["started_at"])
        return rows


def active_count():
    with _LOCK:
        return len(_ACTIVE)


def history_jobs():
    with _LOCK:
        return list(_HISTORY)


# ---------------------------------------------------------------- EPG Timer-Verwaltung
def list_timers():
    timers = speicher.load_timers()
    timers.sort(key=lambda t: int(t.get("start", 0)))
    return timers


def has_timer_for(ch, start_ts):
    if not ch:
        return None
    u = ch.get("url") or ""
    st_i = int(start_ts or 0)
    for t in speicher.load_timers():
        if t.get("status") in ("pending", "recording") and (t.get("ch") or {}).get("url") == u:
            if abs(int(t.get("start", 0)) - st_i) < 120:
                return t
    return None


def add_epg_timer(ch, prog):
    """prog = (start_ts, stop_ts, time_str, title, desc)"""
    if not ch or not ch.get("url") or not prog:
        return None, "invalid"
    st_ts, sp_ts, _ts_str, title, desc = prog
    existing = has_timer_for(ch, st_ts)
    if existing:
        return existing, "exists"
    cfg = speicher.get_settings()
    pre_sec = int(cfg.get("timer_pre_min", 2)) * 60
    post_sec = int(cfg.get("timer_post_min", 5)) * 60
    t_obj = {
        "id": uuid.uuid4().hex[:10],
        "ch": {
            "name": ch.get("name") or "",
            "url": ch.get("url") or "",
            "type": "live",
            "epg_id": ch.get("epg_id") or "",
            "cat_name": ch.get("cat_name") or "",
            "stream_id": ch.get("stream_id") or "",
        },
        "title": title or (ch.get("name") or "Live"),
        "desc": desc or "",
        "start": int(st_ts),
        "stop": int(sp_ts),
        "pre_sec": pre_sec,
        "post_sec": post_sec,
        "status": "pending",
    }
    timers = speicher.load_timers()
    timers.append(t_obj)
    speicher.save_timers(timers)
    ensure_scheduler_started()
    _notify()
    return t_obj, "added"


def remove_timer(timer_id):
    timers = speicher.load_timers()
    kept = []
    removed = False
    for t in timers:
        if t.get("id") == timer_id:
            removed = True
            with _LOCK:
                for j in list(_ACTIVE.values()):
                    if j.get("timer_id") == timer_id:
                        stop_job(j["id"])
        else:
            kept.append(t)
    if removed:
        speicher.save_timers(kept)
        _notify()
    return removed


def _scheduler_loop():
    while not _SCHED_STOP.is_set():
        try:
            now = int(time.time())
            timers = speicher.load_timers()
            changed = False
            kept = []
            for t in timers:
                st = int(t.get("start", 0))
                sp = int(t.get("stop", 0))
                pre = int(t.get("pre_sec", 120))
                post = int(t.get("post_sec", 300))
                status = t.get("status", "pending")
                if status in ("done", "error", "missed") and (now - sp > 3 * 86400):
                    changed = True
                    continue
                if status == "pending":
                    if now >= (sp + post):
                        t["status"] = "missed"
                        changed = True
                    elif now >= (st - pre):
                        job, _res = start_live_recording(
                            t.get("ch"),
                            title=t.get("title") or "",
                            desc=t.get("desc") or "",
                            stop_at=(sp + post),
                            timer_id=t.get("id"),
                        )
                        t["status"] = "recording" if job else "error"
                        changed = True
                elif status == "recording":
                    with _LOCK:
                        running = any(j.get("timer_id") == t.get("id") for j in _ACTIVE.values())
                    if not running and now >= (st - pre):
                        t["status"] = "done"
                        changed = True
                kept.append(t)
            if changed:
                speicher.save_timers(kept)
                _notify()
        except Exception:
            pass
        _SCHED_STOP.wait(8.0)


def ensure_scheduler_started():
    global _SCHED_STARTED
    with _LOCK:
        if _SCHED_STARTED:
            return
        _SCHED_STARTED = True
        _SCHED_STOP.clear()
        t = threading.Thread(target=_scheduler_loop)
        t.daemon = True
        t.start()


def shutdown_all():
    _SCHED_STOP.set()
    with _LOCK:
        ids = list(_ACTIVE.keys())
    for jid in ids:
        stop_job(jid)
    time.sleep(0.3)


def _parse_local_txt(txt_path):
    info = {}
    try:
        with open(txt_path, "rb") as f:
            raw = f.read().decode("utf-8", "replace")
        plot_lines = []
        in_plot = True
        for raw_ln in raw.splitlines():
            ln = raw_ln.strip()
            low = ln.lower()
            if low.startswith("inhalt:"):
                val = ln.split(":", 1)[1].strip()
                if val:
                    plot_lines.append(val)
                in_plot = True
            elif low.startswith("laufzeit:"):
                info["duration"] = ln.split(":", 1)[1].strip()
                in_plot = False
            elif low.startswith("genre:"):
                info["genre"] = ln.split(":", 1)[1].strip()
                in_plot = False
            elif low.startswith("regie:"):
                info["director"] = ln.split(":", 1)[1].strip()
                in_plot = False
            elif low.startswith("besetzung:"):
                info["cast"] = ln.split(":", 1)[1].strip()
                in_plot = False
            elif low.startswith("erscheinungsdatum:") or low.startswith("jahr:"):
                val = ln.split(":", 1)[1].strip()
                info["releasedate"] = val
                info["year"] = val[:4]
                in_plot = False
            elif low.startswith("bewertung:"):
                info["rating"] = ln.split(":", 1)[1].strip()
                in_plot = False
            elif in_plot and ln:
                plot_lines.append(ln)
        if plot_lines:
            info["plot"] = " ".join(plot_lines).strip()
    except Exception:
        pass
    return info


def _parse_local_meta(meta_path):
    title = ""
    desc = ""
    try:
        if os.path.exists(meta_path):
            with open(meta_path, "rb") as f:
                lines = [x.decode("utf-8", "replace").strip() for x in f.read().splitlines()]
            if len(lines) > 1 and lines[1]:
                title = lines[1]
            if len(lines) > 2 and lines[2]:
                desc = lines[2]
    except Exception:
        pass
    return title, desc


def _find_local_poster(full_path, stem):
    for cand in (
        stem + i18n.u8(".jpg"),
        stem + i18n.u8(".png"),
        full_path + i18n.u8(".jpg"),
        full_path + i18n.u8(".png"),
        stem + i18n.u8("_md.jpg"),
        stem + i18n.u8("_md.png"),
    ):
        if os.path.isfile(cand) and os.path.getsize(cand) > 128:
            return cand
    return ""


def scan_local_movies(custom_dir=None):
    """Durchsucht nur den gewählten/geöffneten Ordner (ohne Unterordner) nach Filmformaten inkl. Poster & Beschreibung."""
    rec_dir = get_browse_dir(custom_dir)
    if not rec_dir or not os.path.isdir(rec_dir):
        return []
    found = []
    try:
        names = os.listdir(rec_dir)
    except Exception:
        return []

    for fn in names:
        low = fn.lower()
        if not any(low.endswith(ext) for ext in VIDEO_EXTS):
            continue
        full_p = os.path.join(rec_dir, fn)
        if not os.path.isfile(full_p):
            continue
        try:
            st = os.stat(full_p)
            fsize = st.st_size
            mtime = st.st_mtime
        except Exception:
            fsize = 0
            mtime = 0
        stem, ext = os.path.splitext(full_p)
        base_title = os.path.splitext(fn)[0]
        meta_title, meta_desc = _parse_local_meta(full_p + i18n.u8(".meta"))
        txt_p = stem + i18n.u8(".txt")
        vinfo = _parse_local_txt(txt_p) if os.path.isfile(txt_p) else {}
        if meta_desc and not vinfo.get("plot"):
            vinfo["plot"] = meta_desc
        size_mb = fsize / (1024.0 * 1024.0)
        size_str = ("%.2f GB" % (size_mb / 1024.0)) if size_mb >= 1024.0 else ("%.0f MB" % size_mb)
        if not vinfo.get("duration"):
            vinfo["duration"] = "%s · %s" % (ext.lstrip(".").upper(), size_str)
        poster = _find_local_poster(full_p, stem)
        disp_name = meta_title or base_title
        if isinstance(disp_name, bytes):
            disp_name = disp_name.decode("utf-8", "replace")
        cat_lbl = "%s · %s" % (i18n.to_unicode(rec_dir), ext.lstrip(".").upper())
        found.append({
            "name": disp_name,
            "type": "local",
            "url": full_p,
            "logo": poster,
            "epg_id": "",
            "cat_name": cat_lbl,
            "stream_id": "",
            "movie_id": "",
            "series_id": "",
            "plot": vinfo.get("plot", ""),
            "_vod_info": vinfo,
            "_mtime": mtime,
        })

    found.sort(key=lambda x: x.get("_mtime", 0), reverse=True)
    return found


_E2_REC_PREFIX_RE = re.compile(r"^\d{8}\s+\d{4}\s*-\s*[^-]+-\s*")
_YEAR_RE = re.compile(r"(?:\(|\[|\b)((?:19|20)\d{2})(?:\)|\]|\b)")
_NOISE_RE = re.compile(
    r"\b(?:2160p|1080p|1080i|720p|480p|4k|uhd|hdr10?|bluray|blu-ray|bdrip|brrip|"
    r"web-dl|webdl|webrip|hdtv|dvdrip|dvd|x264|x265|h264|h265|hevc|xvid|divx|"
    r"aac|ac3|dts|dd5\.?1|eac3|atmos|german|deutsch|eng|english|dual|dl|ml|"
    r"multi|subbed|uncut|unrated|remastered|extended|directors\.?cut|proper|repack|hd|sd)\b",
    re.IGNORECASE,
)


def clean_movie_query(raw_name):
    """Bereinigt Dateinamen/Aufnahmetitel fuer Poster- & Inhaltssuche."""
    s = i18n.to_unicode(raw_name or "").strip()
    base, ext = os.path.splitext(s)
    if ext.lower() in VIDEO_EXTS:
        s = base
    s = _E2_REC_PREFIX_RE.sub("", s)
    s = s.replace("_", " ").replace(".", " ")
    m_yr = _YEAR_RE.search(s)
    yr = m_yr.group(1) if m_yr else ""
    s = _YEAR_RE.sub(" ", s)
    s = _NOISE_RE.sub(" ", s)
    s = re.sub(r"-[A-Za-z0-9]{2,14}$", "", s)
    s = re.sub(r"[\[\]()]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" -·:")
    if not s:
        s = i18n.to_unicode(raw_name or "").strip()
    return s, yr


def _norm_title_key(txt):
    return re.sub(r"[^a-z0-9]+", "", i18n.to_unicode(txt or "").lower())


def _match_provider_vod(title_query, all_cats, srv):
    if not all_cats or not srv:
        return None
    q_norm = _norm_title_key(title_query)
    if len(q_norm) < 2:
        return None
    best = None
    best_score = 0
    for cat in all_cats:
        if cat.get("type") not in ("vod", "series"):
            continue
        for item in (cat.get("items") or []):
            inorm = _norm_title_key(item.get("name"))
            if not inorm:
                continue
            score = 0
            if inorm == q_norm:
                score = 100
            elif q_norm in inorm or inorm in q_norm:
                score = 60 - abs(len(inorm) - len(q_norm))
            if score > best_score and (item.get("logo") or item.get("plot") or item.get("movie_id")):
                best = item
                best_score = score
    if not best:
        return None
    res = {
        "title": i18n.to_unicode(best.get("name") or title_query),
        "cover": best.get("logo") or "",
        "plot": i18n.to_unicode(best.get("plot") or "").strip(),
    }
    if best.get("type") == "vod" and best.get("movie_id"):
        try:
            vi = iptv_api.load_vod_info(srv, best["movie_id"]) or {}
            if vi.get("cover"):
                res["cover"] = vi["cover"]
            if vi.get("plot"):
                res["plot"] = i18n.to_unicode(vi["plot"]).strip()
            for k in ("year", "genre", "director", "cast", "rating", "duration"):
                if vi.get(k):
                    res[k] = vi[k]
        except Exception:
            pass
    if res.get("cover") or res.get("plot"):
        return res
    return None


def _wiki_search_summary(lang, query_u):
    try:
        for suffix in (" Film", ""):
            q = (query_u + suffix).strip()
            su = "https://%s.wikipedia.org/w/api.php?action=query&list=search&srsearch=%s&srlimit=4&format=json" % (
                lang, url_quote(i18n.u8(q))
            )
            data = iptv_api.fetch_json(su, timeout=8)
            hits = (data.get("query") or {}).get("search") or []
            if not hits:
                continue
            pick = hits[0].get("title") or ""
            for h in hits:
                ht = (h.get("title") or "").lower()
                if "(film)" in ht or "(fernseh" in ht or "(serie" in ht or "film" in (h.get("snippet") or "").lower():
                    pick = h.get("title") or pick
                    break
            if not pick:
                continue
            sum_u = "https://%s.wikipedia.org/api/rest_v1/page/summary/%s" % (
                lang, url_quote(i18n.u8(pick.replace(" ", "_")))
            )
            sm = iptv_api.fetch_json(sum_u, timeout=8)
            ext = i18n.to_unicode(sm.get("extract") or "").strip()
            img = ((sm.get("originalimage") or {}).get("source")
                   or (sm.get("thumbnail") or {}).get("source") or "")
            if ext and len(ext) > 24:
                return ext, img
    except Exception:
        pass
    return "", ""


def _lookup_movie_online(title_query, year_hint=""):
    q_u = i18n.to_unicode(title_query or "").strip()
    if not q_u:
        return {}
    res = {"title": q_u}

    # 1. IMDb Suggestion API (Poster, Jahr, Besetzung)
    try:
        q_clean = re.sub(r"[^\w\s-]+", " ", q_u).strip().lower()
        first = (re.sub(r"[^a-z0-9]", "", q_clean) or "x")[0]
        iu = "https://v2.sg.media-imdb.com/suggestion/%s/%s.json" % (first, url_quote(i18n.u8(q_clean)))
        idata = iptv_api.fetch_json(iu, timeout=8)
        best_it = None
        best_sc = -1
        for it in (idata.get("d") or []):
            img_u = (it.get("i") or {}).get("imageUrl") or ""
            qid = (it.get("qid") or "").lower()
            sc = 10 if img_u else 0
            if qid in ("movie", "tvseries", "tvminiseries", "tvmovie"):
                sc += 20
            if year_hint and str(it.get("y") or "") == str(year_hint):
                sc += 15
            if sc > best_sc:
                best_sc = sc
                best_it = it
        if best_it:
            img_u = (best_it.get("i") or {}).get("imageUrl") or ""
            if "._V1_." in img_u:
                img_u = img_u.replace("._V1_.", "._V1_UX500_.")
            if img_u:
                res["cover"] = img_u
            if best_it.get("l"):
                res["title"] = i18n.to_unicode(best_it["l"])
            if best_it.get("y"):
                res["year"] = str(best_it["y"])
            if best_it.get("s"):
                res["cast"] = i18n.to_unicode(best_it["s"])
    except Exception:
        pass

    # 2. Wikipedia DE fuer deutsche Inhaltsbeschreibung (+ Poster-Fallback)
    ext_de, img_de = _wiki_search_summary("de", q_u)
    if ext_de:
        res["plot"] = ext_de
    if not res.get("cover") and img_de:
        res["cover"] = img_de

    # 3. TVmaze / Wikipedia EN Fallback
    if not res.get("plot") or not res.get("cover"):
        try:
            tvu = "https://api.tvmaze.com/singlesearch/shows?q=%s" % url_quote(i18n.u8(q_u))
            tv = iptv_api.fetch_json(tvu, timeout=7)
            if not res.get("cover"):
                tv_img = (tv.get("image") or {}).get("original") or (tv.get("image") or {}).get("medium") or ""
                if tv_img:
                    res["cover"] = tv_img
            if not res.get("plot") and tv.get("summary"):
                plain = re.sub(r"<[^>]+>", "", i18n.to_unicode(tv["summary"])).strip()
                if plain:
                    res["plot"] = plain
            if not res.get("genre") and tv.get("genres"):
                res["genre"] = ", ".join(tv["genres"])
        except Exception:
            pass

    if not res.get("plot"):
        ext_en, img_en = _wiki_search_summary("en", q_u)
        if ext_en:
            res["plot"] = ext_en
        if not res.get("cover") and img_en:
            res["cover"] = img_en

    return res


def enrich_local_movie(ch, custom_query=None, srv=None, all_cats=None, force=True):
    """Laedt nachtraeglich Poster (.jpg) & Inhalt (.txt) fuer eine lokale Datei."""
    if not ch:
        return False, False, False, ""
    filepath = ch.get("url") or ""
    if not filepath or not os.path.isfile(filepath):
        return False, False, False, ""
    stem = _stem_of(filepath)
    has_poster = bool(_find_local_poster(filepath, stem))
    txt_p = stem + i18n.u8(".txt")
    cur_plot = (ch.get("plot") or "").strip()
    if not force and has_poster and cur_plot:
        return True, False, False, ch.get("name") or ""

    if custom_query:
        q_title, yr = clean_movie_query(custom_query)
    else:
        q_title, yr = clean_movie_query(ch.get("name") or os.path.basename(filepath))

    info = _match_provider_vod(q_title, all_cats, srv)
    if not info or not info.get("cover") or not info.get("plot"):
        online = _lookup_movie_online(q_title, year_hint=yr)
        if not info:
            info = online
        else:
            if not info.get("cover") and online.get("cover"):
                info["cover"] = online["cover"]
            if not info.get("plot") and online.get("plot"):
                info["plot"] = online["plot"]

    got_poster = False
    got_plot = False
    if info and info.get("cover") and (force or not has_poster):
        saved_p = _save_poster(filepath, ch, info=info)
        if saved_p and os.path.isfile(saved_p):
            ch["logo"] = saved_p
            got_poster = True

    if info and (info.get("plot") or info.get("year") or info.get("cast")) and (force or not cur_plot):
        old_dur = (ch.get("_vod_info") or {}).get("duration") or ""
        if old_dur and not info.get("duration"):
            info["duration"] = old_dur
        _write_emc_txt(filepath, ch, info=info, desc=info.get("plot") or "")
        if os.path.isfile(txt_p):
            vinfo = _parse_local_txt(txt_p)
            ch["_vod_info"] = vinfo
            if vinfo.get("plot"):
                ch["plot"] = vinfo["plot"]
                got_plot = True

    return bool(got_poster or got_plot), got_poster, got_plot, q_title


def get_trash_dir(custom_dir=None):
    cur_dir = i18n.u8(get_browse_dir(custom_dir))
    for name in ("trashcan", ".trashcan", ".Trash"):
        cand = os.path.join(cur_dir, name)
        if os.path.isdir(cand):
            return cand
    return os.path.join(cur_dir, "trashcan")


def trash_info(custom_dir=None):
    tdir = get_trash_dir(custom_dir)
    if not tdir or not os.path.isdir(tdir):
        return tdir, 0, 0, 0.0
    total_files = 0
    movie_cnt = 0
    total_bytes = 0
    try:
        for root, _dirs, files in os.walk(tdir):
            for fn in files:
                total_files += 1
                if any(fn.lower().endswith(ext) for ext in VIDEO_EXTS):
                    movie_cnt += 1
                fp = os.path.join(root, fn)
                try:
                    total_bytes += os.path.getsize(fp)
                except Exception:
                    pass
    except Exception:
        pass
    return tdir, movie_cnt, total_files, total_bytes / (1024.0 * 1024.0)


def move_to_trash(ch, custom_dir=None):
    if not ch:
        return False
    fp = i18n.u8((ch.get("url") or "").strip())
    if not fp or not os.path.isfile(fp):
        return False
    tdir = get_trash_dir(custom_dir or os.path.dirname(fp))
    if not os.path.isdir(tdir):
        try:
            os.makedirs(tdir)
        except Exception:
            return False
    stem, _ext = os.path.splitext(fp)
    moved_main = False
    cands = [
        fp,
        stem + ".txt",
        fp + ".meta",
        stem + ".jpg",
        stem + ".png",
        fp + ".jpg",
        fp + ".png",
        stem + "_md.jpg",
        fp + ".eit",
        fp + ".cuts",
        fp + ".ap",
        fp + ".sc",
    ]
    for src in cands:
        if not os.path.isfile(src):
            continue
        dst = os.path.join(tdir, os.path.basename(src))
        try:
            shutil.move(src, dst)
            if src == fp:
                moved_main = True
        except Exception:
            if src == fp:
                return False
    return moved_main


def empty_trash(custom_dir=None):
    tdir = get_trash_dir(custom_dir)
    if not tdir or not os.path.isdir(tdir):
        return 0, 0.0
    removed = 0
    freed = 0
    for fn in os.listdir(tdir):
        p = os.path.join(tdir, fn)
        try:
            if os.path.isdir(p):
                for root, _dirs, files in os.walk(p):
                    for sf in files:
                        try:
                            freed += os.path.getsize(os.path.join(root, sf))
                            removed += 1
                        except Exception:
                            pass
                shutil.rmtree(p, True)
            elif os.path.isfile(p):
                try:
                    freed += os.path.getsize(p)
                except Exception:
                    pass
                os.remove(p)
                removed += 1
        except Exception:
            pass
    return removed, freed / (1024.0 * 1024.0)


def enrich_missing_local_movies(custom_dir=None, srv=None, all_cats=None, progress_cb=None):
    """Laedt fuer alle lokalen Filme ohne Poster oder Beschreibung die Metadaten nach."""
    items = scan_local_movies(custom_dir=custom_dir)
    missing = [ch for ch in items if (not ch.get("logo") or not (ch.get("plot") or "").strip())]
    total = len(missing)
    updated = 0
    for idx, ch in enumerate(missing):
        if progress_cb:
            try:
                progress_cb(idx + 1, total, ch.get("name") or "")
            except Exception:
                pass
        ok, _gp, _gd, _q = enrich_local_movie(ch, srv=srv, all_cats=all_cats, force=False)
        if ok:
            updated += 1
    return updated, total


def delete_local_movie(ch):
    """Loescht eine lokale Aufnahme/Datei inkl. Poster- und Info-Dateien."""
    if not ch:
        return False
    fp = (ch.get("url") or "").strip()
    if not fp or not os.path.exists(fp):
        return False
    stem, _ext = os.path.splitext(fp)
    ok = False
    try:
        os.remove(fp)
        ok = True
    except Exception:
        return False
    for cand in (
        stem + ".txt",
        fp + ".meta",
        stem + ".jpg",
        stem + ".png",
        fp + ".jpg",
        fp + ".png",
        stem + "_md.jpg",
        fp + ".eit",
        fp + ".cuts",
        fp + ".ap",
        fp + ".sc",
    ):
        try:
            if os.path.isfile(cand):
                os.remove(cand)
        except Exception:
            pass
    return ok
