# -*- coding: utf-8 -*-
"""
Lokaler RAM-Ringpuffer-HTTP-Proxy für DreamOS 2.5 / 2.6.
- Puffert MPEG-TS / MP4 / MKV / HTTP-Streams vorab im Arbeitsspeicher,
  damit kurze Netzwerkschwankungen oder Provider-Hänger ruckelfrei abgefedert werden.
- HLS (.m3u8 / #EXTM3U) wird sauber per 302-Redirect an GStreamer weitergereicht,
  da gst-plugins-bad-hls Segment-Playlisten nativ verwaltet.
"""
from __future__ import unicode_literals
from collections import deque
import os
import ssl
import subprocess
import threading
import time
import uuid

try:
    from BaseHTTPServer import BaseHTTPRequestHandler, HTTPServer
    from SocketServer import ThreadingMixIn
    from urllib2 import Request, urlopen, HTTPError, URLError
    from urlparse import urlparse, parse_qs
except ImportError:
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from socketserver import ThreadingMixIn
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError, URLError
    from urllib.parse import urlparse, parse_qs

from . import i18n
import socket

USER_AGENT = "LineaIPTV/1.1 (DreamOS)"
CHUNK_SIZE = 32768  # 32 KB
VOD_PREBUF_BYTES = 4 * 1024 * 1024  # Vorlauf vor dem ersten Byte an den Player
FFMPEG_BIN = "/usr/bin/ffmpeg"


class _StreamSlot(object):
    def __init__(self, url, max_bytes, use_ffmpeg=False, start_sec=0, is_live_src=True):
        self.url = i18n.u8(url)
        self.max_bytes = max(512 * 1024, int(max_bytes))
        self.use_ffmpeg = bool(use_ffmpeg)
        self.start_sec = max(0, int(start_sec or 0))
        self.is_live_src = bool(is_live_src)
        if self.is_live_src:
            self.prebuf_bytes = (192 * 1024) if self.use_ffmpeg else min(768 * 1024, max(256 * 1024, self.max_bytes // 5))
        else:
            self.prebuf_bytes = (1024 * 1024) if self.use_ffmpeg else min(4 * 1024 * 1024, max(1024 * 1024, self.max_bytes // 3))
        self.chunks = deque()
        self.buffered = 0
        self.total_read = 0
        self.started_at = time.time()
        self.kbps = 0.0
        self.eof = False
        self.error = None
        self.is_hls = False
        self.content_type = "video/mp2t"
        self.cond = threading.Condition()
        self.stop_event = threading.Event()
        self.producer_started = False
        self.seek_offset = 0
        self.proc = None
        self.active_resp = None


class _VodReader(object):
    def __init__(self, meta, start_offset=0, remaining=-1):
        self.meta = meta
        self.start_offset = int(start_offset)
        self.remaining = int(remaining)
        self.chunks = deque()
        self.buffered = 0
        self.total_read = 0
        self.kbps = 0.0
        self.eof = False
        self.cond = threading.Condition()
        self.stop_event = threading.Event()
        self.active_resp = None


class _VodMeta(object):
    def __init__(self, url, max_bytes):
        self.url = i18n.u8(url)
        self.max_bytes = max(512 * 1024, int(max_bytes))
        self.total_size = -1
        self.accept_ranges = False
        self.content_type = ""
        self.is_hls = False
        self.probe_lock = threading.Lock()
        self.readers_lock = threading.Lock()
        self.readers = set()
        self.active_reader = None
        self.stop_event = threading.Event()


def _close_resp_hard(resp):
    if resp is None:
        return
    for attr_chain in (
        ("fp", "_sock"),
        ("fp", "raw", "_sock"),
        ("_sock",),
    ):
        try:
            obj = resp
            for a in attr_chain:
                obj = getattr(obj, a, None)
                if obj is None:
                    break
            if obj is not None:
                try:
                    obj.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    obj.close()
                except Exception:
                    pass
        except Exception:
            pass
    try:
        resp.close()
    except Exception:
        pass


def _terminate_slot(slot):
    if slot is None:
        return
    slot.stop_event.set()
    if isinstance(slot, _VodMeta):
        with slot.readers_lock:
            readers = list(slot.readers)
        for r in readers:
            r.stop_event.set()
            _close_resp_hard(getattr(r, "active_resp", None))
            r.active_resp = None
            with r.cond:
                r.cond.notify_all()
        return
    _close_resp_hard(getattr(slot, "active_resp", None))
    slot.active_resp = None
    proc = getattr(slot, "proc", None)
    if proc is not None:
        try:
            proc.kill()
        except Exception:
            pass
    with slot.cond:
        slot.cond.notify_all()


_SLOTS_LOCK = threading.Lock()
_SLOTS = {}
_ACTIVE_IDS = []


def _ssl_ctx():
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    except Exception:
        return None


def _open_upstream(url, byte_offset=0, byte_end=None, timeout=15):
    headers = {"User-Agent": USER_AGENT, "Connection": "close"}
    if byte_offset > 0 or byte_end is not None:
        if byte_end is not None:
            headers["Range"] = "bytes=%d-%d" % (byte_offset, byte_end)
        else:
            headers["Range"] = "bytes=%d-" % byte_offset
    req = Request(url, headers=headers)
    ctx = _ssl_ctx()
    if ctx is not None:
        return urlopen(req, timeout=timeout, context=ctx)
    return urlopen(req, timeout=timeout)


def _guess_vod_ctype(url):
    low = (url or "").lower().split("?")[0]
    if low.endswith(".mkv"):
        return "video/x-matroska"
    if low.endswith(".mp4") or low.endswith(".m4v"):
        return "video/mp4"
    if low.endswith(".avi"):
        return "video/x-msvideo"
    if low.endswith(".ts") or low.endswith(".m2ts"):
        return "video/mp2t"
    return "application/octet-stream"


def _probe_vod(meta):
    if meta.total_size >= 0:
        return
    with meta.probe_lock:
        if meta.total_size >= 0 or meta.stop_event.is_set():
            return
        resp = None
        try:
            resp = _open_upstream(meta.url, byte_offset=0, byte_end=0, timeout=10)
            code = getattr(resp, "getcode", lambda: 200)()
            ct = (resp.headers.get("Content-Type") or "").lower()
            cr = resp.headers.get("Content-Range") or ""
            cl = resp.headers.get("Content-Length") or ""
            ar = (resp.headers.get("Accept-Ranges") or "").lower()
            meta.content_type = ct.split(";")[0].strip() or _guess_vod_ctype(meta.url)
            if "mpegurl" in ct or meta.url.lower().split("?")[0].endswith(".m3u8"):
                meta.is_hls = True
                meta.total_size = 0
                return
            if code == 206 and "/" in cr:
                tot = cr.split("/")[-1].strip()
                if tot.isdigit():
                    meta.total_size = int(tot)
                    meta.accept_ranges = True
                    return
            if cl.isdigit():
                meta.total_size = int(cl)
                meta.accept_ranges = ("bytes" in ar)
                return
            meta.total_size = 0
        except Exception:
            meta.content_type = meta.content_type or _guess_vod_ctype(meta.url)
            meta.total_size = 0
        finally:
            if resp is not None:
                try:
                    resp.close()
                except Exception:
                    pass


def _vod_producer_loop(reader):
    meta = reader.meta
    cur_pos = reader.start_offset
    rem = reader.remaining
    retries = 0
    last_t = time.time()
    last_b = 0

    while not meta.stop_event.is_set() and not reader.stop_event.is_set():
        if rem == 0:
            break
        resp = None
        try:
            resp = _open_upstream(meta.url, byte_offset=cur_pos, timeout=10)
            reader.active_resp = resp
            if meta.stop_event.is_set() or reader.stop_event.is_set():
                break
            code = getattr(resp, "getcode", lambda: 200)()
            if cur_pos > 0 and code != 206:
                break

            got_any = False
            while not meta.stop_event.is_set() and not reader.stop_event.is_set():
                if rem == 0:
                    break
                with reader.cond:
                    while (
                        reader.buffered >= meta.max_bytes
                        and not meta.stop_event.is_set()
                        and not reader.stop_event.is_set()
                    ):
                        reader.cond.wait(0.2)
                if meta.stop_event.is_set() or reader.stop_event.is_set():
                    break

                to_read = min(CHUNK_SIZE, rem) if rem > 0 else CHUNK_SIZE
                data = resp.read(to_read)
                if not data:
                    break
                got_any = True
                n = len(data)
                cur_pos += n
                if rem > 0:
                    rem -= n
                retries = 0
                with reader.cond:
                    reader.chunks.append(data)
                    reader.buffered += n
                    reader.total_read += n
                    now = time.time()
                    if now - last_t >= 0.8:
                        reader.kbps = ((reader.total_read - last_b) / 1024.0) / max(0.1, now - last_t)
                        last_t = now
                        last_b = reader.total_read
                    reader.cond.notify_all()

            if meta.stop_event.is_set() or reader.stop_event.is_set() or rem == 0:
                break
            if meta.total_size > 0 and cur_pos >= meta.total_size:
                break
            if retries < 8:
                retries += 1
                time.sleep(0.25 if got_any else 0.5)
                continue
            break
        except Exception:
            if meta.stop_event.is_set() or reader.stop_event.is_set():
                break
            if retries < 8:
                retries += 1
                time.sleep(0.4)
                continue
            break
        finally:
            reader.active_resp = None
            if resp is not None:
                _close_resp_hard(resp)

    with reader.cond:
        reader.eof = True
        reader.cond.notify_all()


def _ffmpeg_producer_loop(slot):
    retries = 0
    last_t = time.time()
    last_b = 0

    while not slot.stop_event.is_set():
        proc = None
        try:
            cmd = [
                FFMPEG_BIN,
                "-loglevel", "error",
                "-fflags", "+genpts+discardcorrupt",
                "-reconnect", "1",
                "-reconnect_streamed", "1",
                "-reconnect_delay_max", "2",
                "-user_agent", USER_AGENT,
            ]
            if slot.start_sec > 0 and not slot.is_live_src:
                cmd.extend(["-ss", str(int(slot.start_sec))])
            cmd.extend([
                "-i", slot.url,
                "-map", "0:v:0",
                "-map", "0:a:0?",
                "-c", "copy",
                "-f", "mpegts",
                "-",
            ])
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            slot.proc = proc
            slot.content_type = "video/mp2t"

            while not slot.stop_event.is_set():
                with slot.cond:
                    while slot.buffered >= slot.max_bytes and not slot.stop_event.is_set():
                        slot.cond.wait(0.2)
                if slot.stop_event.is_set():
                    break

                data = proc.stdout.read(CHUNK_SIZE)
                if not data:
                    break
                n = len(data)
                retries = 0
                with slot.cond:
                    slot.chunks.append(data)
                    slot.buffered += n
                    slot.total_read += n
                    now = time.time()
                    if now - last_t >= 1.0:
                        slot.kbps = ((slot.total_read - last_b) / 1024.0) / max(0.1, now - last_t)
                        last_t = now
                        last_b = slot.total_read
                    slot.cond.notify_all()

            if slot.stop_event.is_set():
                break
            if not slot.is_live_src:
                try:
                    rc = proc.poll()
                    if rc is None:
                        rc = proc.wait()
                except Exception:
                    rc = 0
                if rc == 0 and slot.total_read > 0:
                    break
            if retries < 2:
                retries += 1
                time.sleep(0.4)
                continue
            break
        except Exception as e:
            if slot.stop_event.is_set():
                break
            if not slot.is_live_src:
                try:
                    rc = proc.poll()
                    if rc is None:
                        rc = proc.wait()
                except Exception:
                    rc = 0
                if rc == 0 and slot.total_read > 0:
                    break
            if retries < 2:
                retries += 1
                time.sleep(0.5)
                continue
            slot.error = str(e)
            break
        finally:
            if proc is not None:
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    proc.wait()
                except Exception:
                    pass
                slot.proc = None

    with slot.cond:
        slot.eof = True
        slot.cond.notify_all()


def _producer_loop(slot):
    if slot.use_ffmpeg:
        _ffmpeg_producer_loop(slot)
        return
    offset = slot.seek_offset
    retries = 0
    last_t = time.time()
    last_b = 0

    while not slot.stop_event.is_set():
        resp = None
        try:
            resp = _open_upstream(slot.url, byte_offset=offset)
            slot.active_resp = resp
            if slot.stop_event.is_set():
                break
            ct = (resp.headers.get("Content-Type") or "").lower()
            slot.content_type = ct or "video/mp2t"
            if "mpegurl" in ct or slot.url.lower().split("?")[0].endswith(".m3u8"):
                slot.is_hls = True
                with slot.cond:
                    slot.eof = True
                    slot.cond.notify_all()
                return

            first_probe = True
            while not slot.stop_event.is_set():
                # Warte falls Ringpuffer komplett voll (Backpressure)
                with slot.cond:
                    while slot.buffered >= slot.max_bytes and not slot.stop_event.is_set():
                        slot.cond.wait(0.2)
                if slot.stop_event.is_set():
                    break

                data = resp.read(CHUNK_SIZE)
                if not data:
                    break
                if first_probe:
                    first_probe = False
                    if data.lstrip().startswith(b"#EXTM3U"):
                        slot.is_hls = True
                        with slot.cond:
                            slot.eof = True
                            slot.cond.notify_all()
                        return

                n = len(data)
                offset += n
                retries = 0
                with slot.cond:
                    slot.chunks.append(data)
                    slot.buffered += n
                    slot.total_read += n
                    now = time.time()
                    if now - last_t >= 1.0:
                        slot.kbps = ((slot.total_read - last_b) / 1024.0) / max(0.1, now - last_t)
                        last_t = now
                        last_b = slot.total_read
                    slot.cond.notify_all()

            # Normales Stream-Ende (bei Live-TS evtl. kurzer Reconnect)
            if slot.stop_event.is_set():
                break
            if "mp4" in slot.content_type or "matroska" in slot.content_type:
                break
            if slot.is_live_src and not slot.is_hls:
                retries += 1
                offset = 0
                time.sleep(min(3.0, 0.5 * retries))
                continue
            if retries < 3 and not slot.is_hls:
                retries += 1
                time.sleep(0.5)
                continue
            break

        except (HTTPError, URLError, Exception) as e:
            if slot.stop_event.is_set():
                break
            if slot.is_live_src:
                retries += 1
                offset = 0
                time.sleep(min(3.0, 0.6 * retries))
                continue
            if retries < 3:
                retries += 1
                time.sleep(0.6)
                continue
            slot.error = str(e)
            break
        finally:
            slot.active_resp = None
            if resp is not None:
                _close_resp_hard(resp)

    with slot.cond:
        slot.eof = True
        slot.cond.notify_all()


class _ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return  # Kein Log-Spam im Enigma2-Stdout

    def finish(self):
        try:
            BaseHTTPRequestHandler.finish(self)
        except Exception:
            pass

    def do_HEAD(self):
        self._handle(head_only=True)

    def do_GET(self):
        self._handle(head_only=False)

    def _handle_vod(self, meta, head_only=False):
        self.close_connection = True
        if meta.stop_event.is_set():
            self.send_response(404)
            self.end_headers()
            return
        _probe_vod(meta)
        if meta.stop_event.is_set():
            return
        if meta.is_hls:
            self.send_response(302)
            self.send_header("Location", meta.url)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return

        total = meta.total_size
        start = 0
        end = (total - 1) if total > 0 else -1
        is_range = False

        rng = self.headers.get("Range") or ""
        if meta.accept_ranges and total > 0 and rng.lower().startswith("bytes="):
            spec = rng[6:].split(",")[0].strip()
            try:
                if spec.startswith("-"):
                    suf = int(spec[1:])
                    start = max(0, total - suf)
                    end = total - 1
                    is_range = True
                elif "-" in spec:
                    a, b = spec.split("-", 1)
                    start = int(a) if a.strip() else 0
                    end = min(int(b), total - 1) if b.strip() else (total - 1)
                    is_range = True
            except Exception:
                start = 0
                end = total - 1
                is_range = False

        if total > 0 and (start < 0 or start >= total or (end >= 0 and end < start)):
            self.send_response(416)
            self.send_header("Content-Range", "bytes */%d" % total)
            self.send_header("Connection", "close")
            self.end_headers()
            return

        req_len = (end - start + 1) if (total > 0 and end >= start) else -1
        if is_range and total > 0:
            self.send_response(206, "Partial Content")
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, total))
            self.send_header("Content-Length", str(req_len))
        elif total > 0:
            self.send_response(200)
            self.send_header("Content-Length", str(req_len))
        else:
            self.send_response(200)

        self.send_header("Content-Type", meta.content_type or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes" if meta.accept_ranges else "none")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        if head_only:
            return

        reader = _VodReader(meta, start_offset=start, remaining=req_len)
        with meta.readers_lock:
            meta.readers.add(reader)
            if req_len < 0 or req_len > 2 * 1024 * 1024:
                meta.active_reader = reader

        t = threading.Thread(target=_vod_producer_loop, args=(reader,))
        t.daemon = True
        t.start()

        # Vorlauf: erst senden, wenn genug im RAM liegt (verhindert Stocken am Anfang)
        prebuf = min(VOD_PREBUF_BYTES, max(1024 * 1024, meta.max_bytes // 3))
        deadline = time.time() + 8.0
        with reader.cond:
            while (
                reader.buffered < prebuf
                and not reader.eof
                and not meta.stop_event.is_set()
                and not reader.stop_event.is_set()
                and time.time() < deadline
            ):
                reader.cond.wait(0.1)

        try:
            while not meta.stop_event.is_set() and not reader.stop_event.is_set():
                chunk = None
                with reader.cond:
                    while (
                        not reader.chunks
                        and not reader.eof
                        and not meta.stop_event.is_set()
                        and not reader.stop_event.is_set()
                    ):
                        reader.cond.wait(0.25)
                    if reader.chunks:
                        chunk = reader.chunks.popleft()
                        reader.buffered -= len(chunk)
                        reader.cond.notify_all()
                    elif reader.eof:
                        break
                if chunk:
                    try:
                        self.wfile.write(chunk)
                    except Exception:
                        break
        finally:
            reader.stop_event.set()
            with reader.cond:
                reader.cond.notify_all()
            with meta.readers_lock:
                meta.readers.discard(reader)
                if meta.active_reader is reader:
                    meta.active_reader = None

    def _handle(self, head_only=False):
        self.close_connection = True
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        sid = (qs.get("id") or [""])[0]
        with _SLOTS_LOCK:
            slot = _SLOTS.get(sid)
        if slot is None:
            self.send_response(404)
            self.end_headers()
            return
        if isinstance(slot, _VodMeta):
            self._handle_vod(slot, head_only=head_only)
            return

        # Falls HLS-URL ohne FFmpeg-Mux direkt erkannt: 302 auf Original-URL -> GStreamer übernimmt nativ
        if not slot.use_ffmpeg and slot.url.lower().split("?")[0].endswith(".m3u8"):
            slot.is_hls = True
            self.send_response(302)
            self.send_header("Location", slot.url)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        # Range-Seek Unterstützung (falls GStreamer bei VOD spult)
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes=") and not slot.is_live_src:
            try:
                want_start = int(rng[6:].split("-")[0] or "0")
                if want_start > 0:
                    slot.seek_offset = want_start
            except Exception:
                pass

        if not slot.producer_started:
            slot.producer_started = True
            t = threading.Thread(target=_producer_loop, args=(slot,))
            t.daemon = True
            t.start()

        if slot.use_ffmpeg:
            # Bei FFmpeg-TS sofort 200 OK senden, damit Enigma2s Zapping-UI nicht auf Vorlauf blockiert
            self.send_response(200)
            self.send_header("Content-Type", "video/mp2t")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            if head_only:
                return
            deadline = time.time() + 4.0
            with slot.cond:
                while (
                    slot.buffered < slot.prebuf_bytes
                    and not slot.eof
                    and not slot.stop_event.is_set()
                    and time.time() < deadline
                ):
                    slot.cond.wait(0.1)
        else:
            # Warte auf ersten Vorlauf (max 6 Sek.) oder HLS-Erkennung
            deadline = time.time() + 6.0
            with slot.cond:
                while (
                    slot.buffered < slot.prebuf_bytes
                    and not slot.eof
                    and not slot.is_hls
                    and not slot.stop_event.is_set()
                    and time.time() < deadline
                ):
                    slot.cond.wait(0.15)

            if slot.is_hls:
                self.send_response(302)
                self.send_header("Location", slot.url)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            self.send_response(200)
            self.send_header("Content-Type", slot.content_type or "video/mp2t")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            if head_only:
                return

        try:
            while not slot.stop_event.is_set():
                chunk = None
                with slot.cond:
                    while not slot.chunks and not slot.eof and not slot.stop_event.is_set():
                        slot.cond.wait(0.25)
                    if slot.chunks:
                        chunk = slot.chunks.popleft()
                        slot.buffered -= len(chunk)
                        slot.cond.notify_all()
                    elif slot.eof:
                        break
                if chunk:
                    try:
                        self.wfile.write(chunk)
                    except Exception:
                        break
        finally:
            if slot.use_ffmpeg and not head_only:
                _terminate_slot(slot)


class _ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


_SERVER = None
_PORT = 0
_SRV_LOCK = threading.Lock()


def ensure_started():
    global _SERVER, _PORT
    with _SRV_LOCK:
        if _SERVER is not None:
            return _PORT
        _SERVER = _ThreadedHTTPServer(("127.0.0.1", 0), _ProxyHandler)
        _PORT = _SERVER.server_address[1]
        t = threading.Thread(target=_SERVER.serve_forever)
        t.daemon = True
        t.start()
        return _PORT


def registrieren(url, buffer_mb, is_live=True, use_ffmpeg=True, force_ffmpeg=False, start_sec=0):
    """
    Gibt (playback_url, slot_id, is_ts_muxed) zurück.
    - Live-HLS mit use_ffmpeg=True & vorhandenem /usr/bin/ffmpeg (oder force_ffmpeg=True für beliebige Live-Streams):
      remuxt per FFmpeg (-c copy -f mpegts) in den RAM-Puffer -> perfekter Audio/Video-Sync via Hardware-TS (1:0:1).
    - VOD/Serien mit buffer_mb > 0: HTTP-Range-fähiger (206 Partial Content) RAM-Ringpuffer mit
      automatischem Reconnect bei Aussetzern.
    """
    raw_url = i18n.u8(url).strip()
    if not raw_url or not raw_url.lower().startswith(("http://", "https://")):
        return raw_url, None, False

    clean_path = raw_url.lower().split("?")[0]
    is_hls_url = clean_path.endswith(".m3u8")

    if not is_live and not (force_ffmpeg and os.path.exists(FFMPEG_BIN)):
        eff_mb = int(buffer_mb or 0)
        if eff_mb <= 0 or is_hls_url:
            return raw_url, None, False
        port = ensure_started()
        sid = uuid.uuid4().hex[:12]
        meta = _VodMeta(raw_url, eff_mb * 1024 * 1024)
        with _SLOTS_LOCK:
            for old_id in list(_ACTIVE_IDS):
                old = _SLOTS.pop(old_id, None)
                _terminate_slot(old)
            _ACTIVE_IDS[:] = [sid]
            _SLOTS[sid] = meta
        return "http://127.0.0.1:%d/vod?id=%s" % (port, sid), sid, False

    can_ffmpeg = bool((force_ffmpeg or (is_live and use_ffmpeg and is_hls_url)) and os.path.exists(FFMPEG_BIN))

    if not can_ffmpeg and (int(buffer_mb or 0) <= 0 or is_hls_url):
        return raw_url, None, False

    eff_mb = int(buffer_mb or 0)
    if can_ffmpeg and eff_mb <= 0:
        eff_mb = 4

    port = ensure_started()
    sid = uuid.uuid4().hex[:12]
    slot = _StreamSlot(raw_url, eff_mb * 1024 * 1024, use_ffmpeg=can_ffmpeg, start_sec=start_sec, is_live_src=is_live)
    slot.producer_started = True
    with _SLOTS_LOCK:
        for old_id in list(_ACTIVE_IDS):
            old = _SLOTS.pop(old_id, None)
            _terminate_slot(old)
        _ACTIVE_IDS[:] = [sid]
        _SLOTS[sid] = slot

    t = threading.Thread(target=_producer_loop, args=(slot,))
    t.daemon = True
    t.start()
    return "http://127.0.0.1:%d/stream?id=%s" % (port, sid), sid, can_ffmpeg


def stop_slot(sid):
    if not sid:
        return
    with _SLOTS_LOCK:
        slot = _SLOTS.pop(sid, None)
        if sid in _ACTIVE_IDS:
            _ACTIVE_IDS.remove(sid)
    _terminate_slot(slot)


def stop_all():
    with _SLOTS_LOCK:
        slots = list(_SLOTS.values())
        _SLOTS.clear()
        _ACTIVE_IDS[:] = []
    for sl in slots:
        _terminate_slot(sl)


def status(sid):
    """Gibt (buffered_mb, max_mb, kbps, is_hls) oder None zurück."""
    if not sid:
        return None
    with _SLOTS_LOCK:
        slot = _SLOTS.get(sid)
    if slot is None:
        return None
    if isinstance(slot, _VodMeta):
        max_mb = max(1, int(round(slot.max_bytes / (1024.0 * 1024.0))))
        r = slot.active_reader
        if r is None:
            with slot.readers_lock:
                for cand in slot.readers:
                    r = cand
                    break
        if r is None:
            return (0.0, max_mb, 0.0, slot.is_hls)
        return (r.buffered / (1024.0 * 1024.0), max_mb, r.kbps, slot.is_hls)
    return (
        slot.buffered / (1024.0 * 1024.0),
        max(1, int(round(slot.max_bytes / (1024.0 * 1024.0)))),
        slot.kbps,
        slot.is_hls,
    )
