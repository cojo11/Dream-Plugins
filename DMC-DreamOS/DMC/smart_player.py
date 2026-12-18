# -*- coding: utf-8 -*-
"""
DMC Smart-Player (DreamOS OE 2.5/2.6 & OpenATV 7.5/8.0/8.1)
2-Stufen-Autoerkennung + Automatischer Player-Fallback + 1-Tasten-Schnellwechsel (GELB):
- Stufe 1: Erkennt in < 0,35s anhand von Datei-/Stream-Header (MP4/MKV-Boxen, MPEG-TS Annex-B VPS/SPS/PPS,
           #EXTM3U CODECS/EXT-X-MAP, 0x47 MPEG-TS Sync-Byte, Content-Type) Format & H.265/HEVC vs. H.264.
- Stufe 2: Überwacht beim Start Video-Auflösung, echte neue Decoder-Frames (Amlogic vdec) und vorzeitiges EOF.
           Bleibt das Bild schwarz, friert Frame 0 ein oder bricht der Player sofort ab, schaltet DMC
           vollautomatisch auf den nächsten registrierten Player um und merkt sich den Treffer in /tmp (RAM).
"""
from __future__ import division
import json
import os
import ssl
import struct
import sys
import threading
import time

try:
    from urllib2 import Request, urlopen
    from urlparse import urlparse
except ImportError:
    from urllib.request import Request, urlopen
    from urllib.parse import urlparse

from enigma import eServiceCenter, eServiceReference, iServiceInformation

PY2 = (sys.version_info[0] == 2)
LEARNED_PATH = "/tmp/dmc_cache/player_learned.json"
PROBE_UA = "Mozilla/5.0 (X11; Linux armv7l) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"

_LOCK = threading.Lock()
_CAPS = None
_SAPP_TUNED = False
_PROBE_CACHE = {}
_LEARNED_CACHE = None


def _u8(val):
    """Liefert immer den für Enigma2 C++-APIs erwarteten String-Typ (UTF-8 str in Py2, str in Py3)."""
    if val is None:
        return ""
    if PY2:
        try:
            if isinstance(val, unicode):  # noqa: F821
                return val.encode("utf-8", "replace")
        except Exception:
            pass
        return str(val)
    if isinstance(val, bytes):
        try:
            return val.decode("utf-8", "replace")
        except Exception:
            return str(val)
    return str(val)


def _byte_at(buf, idx):
    b = buf[idx]
    return ord(b) if isinstance(b, str) else int(b)


def _ssl_ctx():
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    except Exception:
        return None


def _factory_supports(sid):
    try:
        sc = eServiceCenter.getInstance()
        if sc is None:
            return False
        ref = eServiceReference(int(sid), 0, _u8("http://127.0.0.1/probe.mp4"))
        return sc.info(ref) is not None
    except Exception:
        return False


def _tune_serviceapp_once():
    global _SAPP_TUNED
    if _SAPP_TUNED:
        return
    _SAPP_TUNED = True
    try:
        from Components.config import config
        sa = getattr(config.plugins, "serviceapp", None)
        if sa is not None:
            candidates = [
                getattr(getattr(sa, "exteplayer3", None), "serviceexteplayer3", None),
                getattr(getattr(sa, "servicemp3", None), "exteplayer3", None),
                getattr(sa, "serviceexteplayer3", None),
                getattr(sa, "servicemp3", None),
            ]
            for sect in candidates:
                if sect is not None:
                    for opt_nm in ("aac_swdecoding", "downmix"):
                        opt = getattr(sect, opt_nm, None)
                        if opt is not None and not opt.value:
                            opt.value = True
                            opt.changed()
    except Exception:
        pass


def get_caps():
    global _CAPS
    if _CAPS is not None:
        return _CAPS
    has_sapp = os.path.exists("/usr/lib/enigma2/python/Plugins/SystemPlugins/ServiceApp")
    is_dreamos = os.path.exists("/var/lib/dpkg/status") and not has_sapp
    is_amlogic = os.path.exists("/sys/class/vdec/vdec_status")
    has_ffmpeg = os.path.exists("/usr/bin/ffmpeg")

    has_5002 = bool(has_sapp and os.path.exists("/usr/bin/exteplayer3") and _factory_supports(5002))
    if has_5002:
        _tune_serviceapp_once()
    has_5001 = bool(
        has_sapp
        and (os.path.exists("/usr/bin/gstplayer2") or os.path.exists("/usr/bin/gstplayer"))
        and _factory_supports(5001)
    )
    has_8193 = bool(is_dreamos and _factory_supports(8193))

    _CAPS = {
        "is_open": not is_dreamos,
        "is_dreamos": is_dreamos,
        "is_amlogic": is_amlogic,
        "has_ffmpeg": has_ffmpeg,
        "has_5002": has_5002,
        "has_5001": has_5001,
        "has_8193": has_8193,
        "has_4097": True,
        "has_1": True,
    }
    return _CAPS


def is_mode_supported(mode):
    c = get_caps()
    if mode == "5002":
        return c["has_5002"]
    if mode == "5001":
        return c["has_5001"]
    if mode == "8193":
        return c["has_8193"]
    if mode == "4097":
        return True
    if mode in ("1_local", "1_ts"):
        return True
    if mode == "1_ff":
        return c["has_ffmpeg"]
    return False


def mode_descriptor(mode):
    c = get_caps()
    if mode == "5002":
        return {"mode": "5002", "svc_type": 5002, "use_ffmpeg": False, "force_ffmpeg": False, "is_local_ts": False, "label": "5002 · ExtePlayer3"}
    if mode == "5001":
        lbl = "5001 · GstPlayer (HEVC)" if c["is_amlogic"] else "5001 · GstPlayer"
        return {"mode": "5001", "svc_type": 5001, "use_ffmpeg": False, "force_ffmpeg": False, "is_local_ts": False, "label": lbl}
    if mode == "8193":
        return {"mode": "8193", "svc_type": 8193, "use_ffmpeg": False, "force_ffmpeg": False, "is_local_ts": False, "label": "8193 · StreamUri"}
    if mode == "1_local":
        return {"mode": "1_local", "svc_type": 1, "use_ffmpeg": False, "force_ffmpeg": False, "is_local_ts": True, "label": "1:0:0 · DVB-TS"}
    if mode == "1_ts":
        return {"mode": "1_ts", "svc_type": 1, "use_ffmpeg": False, "force_ffmpeg": False, "is_local_ts": False, "label": "1:0:1 · DVB-TS"}
    if mode == "1_ff":
        return {"mode": "1_ff", "svc_type": 1, "use_ffmpeg": True, "force_ffmpeg": True, "is_local_ts": False, "label": "1:0:1 · FFmpeg-TS"}
    return {"mode": "4097", "svc_type": 4097, "use_ffmpeg": False, "force_ffmpeg": False, "is_local_ts": False, "label": "4097 · GStreamer"}


def build_service_ref(cand, play_url, title=""):
    u = _u8(play_url)
    svc_type = int(cand.get("svc_type") or 4097)
    if svc_type == 1 and cand.get("is_local_ts"):
        # Nativer 3-Argument-Konstruktor vermeidet jegliche ':'-Parsing-Probleme bei lokalen Dateipfaden
        ref = eServiceReference(1, 0, u)
    elif svc_type == 1:
        ref = eServiceReference(_u8("1:0:1:0:0:0:0:0:0:0:") + u.replace(":", "%3a"))
    else:
        ref = eServiceReference(svc_type, 0, u)
    if title:
        try:
            ref.setName(_u8(title))
        except Exception:
            pass
    return ref


# ================================================================ RAM-Gedächtnis (/tmp/dmc_cache)
def _load_learned():
    global _LEARNED_CACHE
    if _LEARNED_CACHE is not None:
        return _LEARNED_CACHE
    try:
        if os.path.isfile(LEARNED_PATH):
            with open(LEARNED_PATH, "r") as f:
                d = json.load(f)
                if isinstance(d, dict):
                    _LEARNED_CACHE = d
                    return _LEARNED_CACHE
    except Exception:
        pass
    _LEARNED_CACHE = {}
    return _LEARNED_CACHE


def stream_signature(url, name=""):
    u = _u8(url).strip()
    if not u:
        return ""
    if u.startswith("/"):
        return "file:" + u
    try:
        p = urlparse(u)
        host = (p.netloc or "").lower()
        if "127.0.0.1" in host or "localhost" in host:
            nm = _u8(name).strip().lower()[:60]
            return "localproxy:" + (nm or p.path)
        segs = [s for s in (p.path or "").split("/") if s]
        if len(segs) >= 4 and segs[0].lower() in ("live", "movie", "series"):
            return "xt:%s:%s:%s" % (host, segs[0].lower(), segs[-1].lower())
        tail = "/".join(segs[-2:]) if len(segs) >= 2 else (segs[0] if segs else "")
        return "http:%s/%s" % (host, tail.lower()[:80])
    except Exception:
        return u[:90]


def get_learned_mode(sig):
    if not sig:
        return ""
    with _LOCK:
        d = _load_learned()
        m = _u8(d.get(sig) or "")
    return m if (m and is_mode_supported(m)) else ""


def save_learned_mode(sig, mode):
    sig = _u8(sig)
    mode = _u8(mode)
    if not sig or not mode or not is_mode_supported(mode):
        return
    with _LOCK:
        d = _load_learned()
        if d.get(sig) == mode:
            return
        if len(d) >= 300:
            keys = list(d.keys())[:150]
            for k in keys:
                d.pop(k, None)
        d[sig] = mode
        try:
            parent = os.path.dirname(LEARNED_PATH)
            if not os.path.isdir(parent):
                os.makedirs(parent)
            tmp = LEARNED_PATH + ".tmp"
            with open(tmp, "w") as f:
                json.dump(d, f)
            os.rename(tmp, LEARNED_PATH)
        except Exception:
            pass


# ================================================================ Stufe 1: Blitz-Header-Erkennung
def _has_hevc_annexb(buf):
    """Erkennt HEVC Annex-B Video in MPEG-TS / Rohstreams anhand von VPS + SPS + PPS Startcodes."""
    return (
        b"\x00\x00\x01\x40\x01" in buf
        and b"\x00\x00\x01\x42\x01" in buf
        and b"\x00\x00\x01\x44\x01" in buf
    )


def is_hevc_local_file(path):
    """Erkennt in < 5 ms anhand des Datei-Headers (MKV, MP4, MOV, TS, M2TS, MTS), ob H.265/HEVC vorliegt."""
    p = _u8(path)
    if not p or not os.path.isfile(p):
        return False
    low = p.lower()
    try:
        sz = os.path.getsize(p)
        with open(p, "rb") as f:
            head = f.read(524288)
            if low.endswith((".ts", ".m2ts", ".mts", ".m2t", ".trp", ".tp")):
                return _has_hevc_annexb(head)
            if any(t in head for t in (b"V_MPEGH/ISO/HEVC", b"hvc1", b"hev1", b"hvcC")) or _has_hevc_annexb(head):
                return True
            if any(t in head for t in (b"V_MPEG4/ISO/AVC", b"avc1", b"avcC")):
                return False
            if len(head) >= 8 and head[4:8] in (b"ftyp", b"moov", b"mdat", b"free", b"wide"):
                pos = 0
                while pos + 8 <= sz:
                    f.seek(pos)
                    hdr = f.read(16)
                    if len(hdr) < 8:
                        break
                    bsz, btyp = struct.unpack(">I4s", hdr[:8])
                    if bsz == 1 and len(hdr) >= 16:
                        bsz = struct.unpack(">Q", hdr[8:16])[0]
                    elif bsz == 0:
                        bsz = sz - pos
                    if bsz < 8:
                        break
                    if btyp == b"moov":
                        chunk = f.read(min(bsz, 8 * 1024 * 1024))
                        return any(t in chunk for t in (b"hvc1", b"hev1", b"hvcC"))
                    pos += bsz
    except Exception:
        pass
    return False


def probe_media(url, is_live=False, is_audio=False, hint=""):
    u = _u8(url).strip()
    hint_low = ("%s %s" % (_u8(hint), u)).lower()
    hint_hevc = any(k in hint_low for k in ("hevc", "h265", "h.265", "x265", " 4k", "uhd", "2160p"))

    if is_audio:
        return {"kind": "audio", "is_hevc": False, "is_fmp4": False, "is_localhost": False, "has_ap": False}

    if u.startswith("/"):
        low = u.lower()
        if low.endswith((".ts", ".m2ts", ".mts", ".m2t", ".trp", ".tp")):
            has_ap = low.endswith(".ts") and os.path.isfile(u + ".ap")
            return {
                "kind": "local_ts",
                "is_hevc": is_hevc_local_file(u) or hint_hevc,
                "is_fmp4": False,
                "is_localhost": False,
                "has_ap": has_ap,
            }
        if low.endswith(".m3u8"):
            is_fmp4, is_hv = False, hint_hevc
            try:
                with open(u, "rb") as f:
                    txt = f.read(8192).decode("utf-8", "ignore").lower()
                is_fmp4 = ("#ext-x-map:" in txt) or (".m4s" in txt)
                is_hv = is_hv or any(k in txt for k in ("hvc1", "hev1", "hevc", "h265"))
            except Exception:
                pass
            return {"kind": "hls", "is_hevc": is_hv, "is_fmp4": is_fmp4, "is_localhost": True, "has_ap": False}
        return {
            "kind": "local_file",
            "is_hevc": is_hevc_local_file(u) or hint_hevc,
            "is_fmp4": False,
            "is_localhost": False,
            "has_ap": False,
        }

    clean = u.lower().split("?")[0]
    if clean.endswith((".mp3", ".aac", ".ogg", ".flac", ".wav", ".m4a", ".wma")):
        return {"kind": "audio", "is_hevc": False, "is_fmp4": False, "is_localhost": False, "has_ap": False}

    if "127.0.0.1" in clean or "localhost" in clean:
        k = "hls" if (".m3u8" in clean or "/hls" in clean) else ("raw_ts" if "/stream" in clean else "vod_container")
        return {"kind": k, "is_hevc": hint_hevc, "is_fmp4": False, "is_localhost": True, "has_ap": False}

    if not u.lower().startswith(("http://", "https://")):
        return {"kind": "unknown", "is_hevc": hint_hevc, "is_fmp4": False, "is_localhost": False, "has_ap": False}

    with _LOCK:
        cached = _PROBE_CACHE.get(u)
    if cached is not None:
        return dict(cached)

    res = {
        "kind": "hls" if clean.endswith(".m3u8") else (
            "raw_ts" if (is_live and clean.endswith(".ts")) else (
                "vod_container" if clean.endswith((".mp4", ".mkv", ".avi", ".m4v", ".mov", ".webm", ".flv", ".wmv", ".mpg", ".mpeg", ".vob")) else "unknown"
            )
        ),
        "is_hevc": hint_hevc,
        "is_fmp4": False,
        "is_localhost": False,
        "has_ap": False,
        "oversized_mp4": False,
    }

    caps = get_caps()
    need_peek = (
        res["kind"] in ("unknown", "hls")
        or is_live
        or (caps["is_dreamos"] and res["kind"] == "vod_container" and not is_audio)
        or (caps["is_amlogic"] and caps["is_open"] and not res["is_hevc"])
    )
    if need_peek:
        resp = None
        try:
            req = Request(u, headers={
                "User-Agent": PROBE_UA,
                "Range": "bytes=0-8191",
                "Connection": "close",
            })
            ctx = _ssl_ctx()
            resp = urlopen(req, timeout=0.65, context=ctx) if ctx is not None else urlopen(req, timeout=0.65)
            final_u = _u8(getattr(resp, "geturl", lambda: u)() or u).lower().split("?")[0]
            ct = _u8(resp.headers.get("Content-Type") or "").lower()
            cr = _u8(resp.headers.get("Content-Range") or "")
            cl = _u8(resp.headers.get("Content-Length") or "")
            total_sz = 0
            if "/" in cr:
                ts_part = cr.split("/")[-1].strip()
                if ts_part.isdigit():
                    total_sz = int(ts_part)
            elif cl.strip().isdigit():
                total_sz = int(cl.strip())
            icy = resp.headers.get("icy-name") or resp.headers.get("icy-br")
            head = resp.read(8192) or b""
            shead = head.lstrip()

            if ct.startswith("audio/") or icy:
                res["kind"] = "audio"
            elif shead.startswith(b"#EXTM3U") or "mpegurl" in ct or final_u.endswith(".m3u8"):
                res["kind"] = "hls"
                txt = head.decode("utf-8", "ignore").lower()
                if any(k in txt for k in ("hvc1", "hev1", "hevc", "h265")):
                    res["is_hevc"] = True
                if "#ext-x-map:" in txt or ".m4s" in txt or ".cmfv" in txt:
                    res["is_fmp4"] = True
            elif (len(head) >= 377 and _byte_at(head, 0) == 0x47 and _byte_at(head, 188) == 0x47) or "mp2t" in ct:
                res["kind"] = "raw_ts"
                if _has_hevc_annexb(head):
                    res["is_hevc"] = True
            elif (
                (len(head) >= 8 and head[4:8] in (b"ftyp", b"moov", b"mdat"))
                or head.startswith(b"\x1a\x45\xdf\xa3")
                or "mp4" in ct
                or "matroska" in ct
            ):
                res["kind"] = "vod_container"
                if any(t in head for t in (b"V_MPEGH/ISO/HEVC", b"hvc1", b"hev1", b"hvcC")) or _has_hevc_annexb(head):
                    res["is_hevc"] = True
                is_mp4_box = (len(head) >= 8 and head[4:8] in (b"ftyp", b"moov", b"mdat")) or "mp4" in ct or final_u.endswith((".mp4", ".m4v", ".mov"))
                if is_mp4_box:
                    moov_sz = 0
                    try:
                        if len(head) >= 8 and head[4:8] == b"moov":
                            moov_sz = struct.unpack(">I", head[0:4])[0]
                        elif len(head) >= 16 and head[4:8] == b"ftyp":
                            ftyp_sz = struct.unpack(">I", head[0:4])[0]
                            if 8 <= ftyp_sz <= len(head) - 8 and head[ftyp_sz + 4:ftyp_sz + 8] == b"moov":
                                moov_sz = struct.unpack(">I", head[ftyp_sz:ftyp_sz + 4])[0]
                    except Exception:
                        moov_sz = 0
                    # DreamOS GStreamer 1.6 qtdemux bricht bei >2 GB MP4 oder >15 MB moov-Header mit Stream-Error (9) ab
                    if total_sz >= 2000000000 or moov_sz >= 15000000:
                        res["oversized_mp4"] = True
        except Exception:
            pass
        finally:
            if resp is not None:
                try:
                    resp.close()
                except Exception:
                    pass

    with _LOCK:
        if len(_PROBE_CACHE) >= 256:
            _PROBE_CACHE.clear()
        _PROBE_CACHE[u] = dict(res)
    return res


def build_engine_chain(url, is_live=False, is_audio=False, name="", hint="", preferred_engine="auto", hls_ffmpeg_pref=False):
    caps = get_caps()
    info = probe_media(url, is_live=is_live, is_audio=is_audio, hint="%s %s" % (_u8(name), _u8(hint)))
    kind = info["kind"]
    is_hevc = info["is_hevc"]
    is_fmp4 = info["is_fmp4"]
    is_loc_proxy = info["is_localhost"]
    has_ap = info.get("has_ap", False)

    if kind == "audio" or is_audio:
        modes = ["5002", "4097", "5001"] if caps["is_open"] else ["4097", "8193"]
    elif kind == "local_ts":
        if caps["is_open"]:
            if has_ap and not is_hevc:
                modes = ["1_local", "5002", "5001", "4097"]
            elif caps["is_amlogic"] and is_hevc:
                modes = ["5001", "4097", "1_local", "5002"]
            else:
                modes = ["5002", "1_local", "5001", "4097"]
        else:
            # DreamOS: Echte Sat/Kabel-DVB-Aufnahmen (.ts.ap vorhanden) laufen nativ über 1:0:0,
            # IPTV-/FFmpeg-/M2TS-Aufnahmen ohne .ap (z. B. 4K HEVC + ADTS AAC) laufen über GStreamer 4097 sauber & spulbar!
            if has_ap:
                modes = ["1_local", "4097", "8193"]
            else:
                modes = ["4097", "8193", "1_local"]
    elif kind == "local_file":
        if caps["is_open"]:
            if caps["is_amlogic"] and is_hevc:
                modes = ["5001", "4097", "5002"]
            else:
                modes = ["5002", "5001", "4097"]
        else:
            modes = ["4097", "8193"]
    elif is_live:
        if caps["is_open"]:
            if caps["is_amlogic"] and is_hevc:
                modes = ["5001", "4097", "5002"] if is_loc_proxy else ["5001", "4097", "1_ff", "5002"]
            elif kind == "raw_ts":
                modes = ["5002", "1_ts", "5001", "4097", "1_ff"]
            else:
                modes = ["5002", "5001", "4097"] if is_loc_proxy else ["5002", "5001", "4097", "1_ff"]
        else:
            if is_loc_proxy:
                # 1_ff als dritter Kandidat: der Proxy reicht Live-TS ohne +genpts durch,
                # bei Upstream-Reconnects springt der PCR -> Ton laeuft asynchron.
                # 4097 bleibt erst Wahl, FFmpeg-TS ist per GELB umschaltbar.
                modes = ["4097", "8193", "1_ff"]
            elif kind == "raw_ts":
                modes = ["1_ts", "8193", "4097", "1_ff"]
            elif kind == "hls":
                if is_fmp4:
                    modes = ["8193", "1_ff", "4097"]
                elif hls_ffmpeg_pref and not is_hevc:
                    modes = ["1_ff", "8193", "4097"]
                else:
                    modes = ["4097", "8193", "1_ff"]
            else:
                modes = ["4097", "8193", "1_ts", "1_ff"]
    else:
        if caps["is_open"]:
            if caps["is_amlogic"] and is_hevc:
                modes = ["5001", "4097", "5002"] if is_loc_proxy else ["5001", "4097", "5002", "1_ff"]
            else:
                modes = ["5002", "5001", "4097"] if is_loc_proxy else ["5002", "5001", "4097", "1_ff"]
        else:
            if not is_loc_proxy and info.get("oversized_mp4"):
                modes = ["1_ff", "4097", "8193"]
            elif is_loc_proxy:
                modes = ["8193", "4097"] if is_fmp4 else ["4097", "8193"]
            else:
                modes = ["8193", "4097", "1_ff"] if is_fmp4 else ["4097", "8193", "1_ff"]

    valid = []
    for m in modes:
        if is_mode_supported(m) and m not in valid:
            valid.append(m)
    if not valid:
        valid.append("4097")

    sig = stream_signature(url, name=name)
    pref = _u8(preferred_engine or "auto").strip().lower()

    if pref and pref != "auto" and not _u8(url).startswith("/"):
        mapped = pref
        if pref == "1":
            mapped = "1_ts" if kind == "raw_ts" else "1_ff"
        elif pref == "8193" and caps["is_open"] and caps["has_5002"]:
            mapped = "5002"
        if is_mode_supported(mapped):
            if mapped in valid:
                valid.remove(mapped)
            valid.insert(0, mapped)
    else:
        learned = get_learned_mode(sig)
        if learned and learned in valid and valid[0] != learned:
            valid.remove(learned)
            valid.insert(0, learned)

    return [mode_descriptor(m) for m in valid], sig, info


# ================================================================ Stufe 2: Watchdog & Live-Fallback
def _read_vdec_frames():
    try:
        if os.path.exists("/sys/class/vdec/vdec_status"):
            with open("/sys/class/vdec/vdec_status", "r") as fv:
                for ln in fv:
                    if "frame count" in ln:
                        return int(ln.split(":", 1)[1].strip())
    except Exception:
        pass
    return -1


def _read_video_metrics(session):
    """Liest ausschließlich Metriken des AKTIVEN Player-Services (+ echte vdec-Framezähler), niemals alte TV-Reste."""
    svc_w, svc_h, sys_w, sys_h, pos_pts, audio_tracks = 0, 0, 0, 0, 0, 0
    try:
        service = session.nav.getCurrentService()
        if service:
            info = service.info()
            if info:
                svc_w = int(info.getInfo(iServiceInformation.sVideoWidth) or 0)
                svc_h = int(info.getInfo(iServiceInformation.sVideoHeight) or 0)
            sk = service.seek()
            if sk:
                rp = sk.getPlayPosition()
                if rp and rp[0] == 0:
                    pos_pts = int(rp[1] or 0)
            at = service.audioTracks()
            if at:
                audio_tracks = int(at.getNumberOfTracks() or 0)
    except Exception:
        pass

    try:
        with open("/sys/class/video/frame_width", "r") as fw:
            sys_w = int(fw.read().strip() or 0)
        with open("/sys/class/video/frame_height", "r") as fh:
            sys_h = int(fh.read().strip() or 0)
    except Exception:
        try:
            with open("/proc/stb/vmpeg/0/xres", "r") as fx:
                sys_w = int(fx.read().strip(), 16)
            with open("/proc/stb/vmpeg/0/yres", "r") as fy:
                sys_h = int(fy.read().strip(), 16)
        except Exception:
            pass

    v_frames = _read_vdec_frames()
    return svc_w, svc_h, sys_w, sys_h, pos_pts, v_frames, audio_tracks


class SmartPlaybackSession(object):
    """Verwaltet Kandidaten-Kette, Auto-Fallback-Watchdog und GELB-Schnellwechsel für einen laufenden Stream."""

    def __init__(self, url, is_live=False, is_audio=False, name="", hint="", preferred_engine="auto", hls_ffmpeg_pref=False):
        self.url = _u8(url)
        self.is_live = bool(is_live)
        self.is_audio = bool(is_audio)
        self.chain, self.sig, self.media_info = build_engine_chain(
            url=self.url,
            is_live=self.is_live,
            is_audio=self.is_audio,
            name=name,
            hint=hint,
            preferred_engine=preferred_engine,
            hls_ffmpeg_pref=hls_ffmpeg_pref,
        )
        if self.media_info.get("kind") == "audio":
            self.is_audio = True
        self.idx = 0
        self.auto_switches = 0
        self.started_at = time.time()
        self.init_v_frames = _read_vdec_frames()
        self.confirmed_ok = False

    def current(self):
        return self.chain[self.idx]

    def can_auto_fallback(self):
        return (self.idx + 1) < len(self.chain) and self.auto_switches < min(3, len(self.chain) - 1)

    def can_manual_switch(self):
        return len(self.chain) > 1

    def mark_started(self):
        self.started_at = time.time()
        self.init_v_frames = _read_vdec_frames()
        self.confirmed_ok = False

    def advance_auto(self):
        if not self.can_auto_fallback():
            return None
        self.idx += 1
        self.auto_switches += 1
        self.mark_started()
        return self.current()

    def advance_manual(self):
        if len(self.chain) <= 1:
            return None
        self.idx = (self.idx + 1) % len(self.chain)
        self.mark_started()
        cand = self.current()
        save_learned_mode(self.sig, cand["mode"])
        return cand

    def should_fallback_on_eof(self, last_pos_s=0):
        if self.confirmed_ok or not self.can_auto_fallback():
            return False
        elapsed = time.time() - self.started_at
        return elapsed < 6.5 and int(last_pos_s or 0) <= 2

    def check_tick(self, session, is_paused=False, buf_status=None):
        if self.confirmed_ok or is_paused:
            return False, ""

        elapsed = time.time() - self.started_at
        if elapsed < 2.2:
            return False, ""

        svc_w, svc_h, sys_w, sys_h, pos_pts, v_frames, audio_tracks = _read_video_metrics(session)
        caps = get_caps()

        if self.is_audio:
            if pos_pts >= 90000 or (elapsed >= 3.5 and audio_tracks > 0):
                self._confirm_working()
                return False, ""
            if elapsed >= 7.0 and self.can_auto_fallback():
                return True, "Kein Audio-Signal"
            return False, ""

        # Amlogic (Dreambox One/Two): Prüfe, ob vdec WIRKLICH neue Frames seit Stream-Start dekodiert hat!
        if caps["is_amlogic"] and v_frames >= 0:
            # Wenn ein neuer Decoder startet, springt v_frames wieder nahe 0 oder steigt über init_v_frames
            frames_moving = (v_frames != self.init_v_frames and v_frames > 8)
            if frames_moving and (svc_w > 0 or sys_w > 0):
                self._confirm_working()
                return False, ""
            if elapsed >= 4.2 and not frames_moving and (pos_pts >= 135000 or elapsed >= 5.5) and self.can_auto_fallback():
                return True, "Kein Video-Decoding"
            return False, ""

        # Broadcom / HiSilicon Boxen (ohne /sys/class/vdec/vdec_status)
        has_real_video = (svc_w > 0 and svc_h > 0) or (sys_w > 0 and sys_h > 0 and (self.is_live or pos_pts >= 90000))
        if has_real_video and (self.is_live or pos_pts >= 90000 or elapsed >= 4.0):
            self._confirm_working()
            return False, ""

        wait_limit = 5.8
        if buf_status is not None:
            b_mb, _m_mb, kbps, is_hls = buf_status
            if not is_hls and b_mb <= 0.01 and kbps <= 0.5:
                wait_limit = 8.0

        if elapsed >= wait_limit and self.can_auto_fallback():
            if not has_real_video and pos_pts < 90000:
                return True, "Kein Bildsignal"

        return False, ""

    def _confirm_working(self):
        self.confirmed_ok = True
        if self.auto_switches > 0:
            save_learned_mode(self.sig, self.current()["mode"])
