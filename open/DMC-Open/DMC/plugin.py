# -*- coding: utf-8 -*-
"""
LineaMediaCenter – Eigenständiges DreamOS 2.5 / 2.6 Plugin für legale Mediatheken & Free-VOD
im Shadow-WQHD-Design (ARD, ZDF, 3sat, ARTE, Netzkino, MySpass, KiKA, Phoenix, ORF, SRF, Radio DE).
"""
from __future__ import division
import os
import struct
import threading
import time

from enigma import (
    eLabel,
    eListboxPythonMultiContent,
    ePicLoad,
    eServiceReference,
    eSize,
    eTimer,
    gFont,
    iPlayableService,
    iServiceInformation,
)
try:
    from enigma import gPixmapPtr
except Exception:
    gPixmapPtr = None
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from Components.ScrollLabel import ScrollLabel
from Components.ServiceEventTracker import ServiceEventTracker, InfoBarBase
from Plugins.Plugin import PluginDescriptor
from Screens.ChoiceBox import ChoiceBox
from Screens.InfoBarGenerics import (
    InfoBarAudioSelection,
    InfoBarNotifications,
    InfoBarSeek,
    InfoBarSubtitleSupport,
)
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Screens.VirtualKeyBoard import VirtualKeyBoard
from Tools.BoundFunction import boundFunction

try:
    from twisted.internet import reactor
except Exception:
    reactor = None

from . import fast_portale, mc_skin, mc_store, portale, smart_player, updater
from .iptv import (
    aufnahmen as iptv_aufnahmen,
    i18n as iptv_i18n,
    iptv_api,
    iptv_plugin,
    puffer as iptv_puffer,
    speicher as iptv_speicher,
    ui_skin as iptv_ui_skin,
)
from .yt import yt_api, yt_plugin, yt_store


def _is_http_service_ref(ref):
    if not ref:
        return False
    try:
        s = (ref.toString() or "").lower()
    except Exception:
        return False
    return ("http%3a" in s or "https%3a" in s or "http:" in s or "https:" in s)


def _hint_duration_sec(it):
    if not isinstance(it, dict):
        return 0
    try:
        ds = int(it.get("duration_s") or 0)
        if ds > 0:
            return ds
    except Exception:
        pass
    s = mc_store.u8(it.get("duration") or "").strip().lower()
    if not s:
        return 0
    if ":" in s:
        parts = s.split(" ")[0].split(":")
        try:
            nums = [int(p) for p in parts]
            if len(nums) == 3:
                return nums[0] * 3600 + nums[1] * 60 + nums[2]
            if len(nums) == 2:
                return nums[0] * 60 + nums[1]
        except Exception:
            pass
    if "min" in s:
        num = ""
        for ch in s:
            if ch.isdigit():
                num += ch
            elif num:
                break
        if num:
            return int(num) * 60
    return 0

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
mc_store.ensure_keymap_loaded()


def _stop_all_dmc_streams():
    try:
        iptv_puffer.stop_all()
    except Exception:
        pass
    try:
        yt_api.PROXY.stop_active_streams()
    except Exception:
        pass


mc_store.register_stop_streams_cb(_stop_all_dmc_streams)


def show_radio_mvi():
    """Zeigt das DMC Radio-Hintergrundbild (radio.mvi) über showiframe an."""
    mvi = os.path.join(PLUGIN_DIR, "radio.mvi")
    if not os.path.isfile(mvi):
        mvi = "/usr/share/enigma2/radio.mvi"
    if os.path.isfile(mvi) and os.path.exists("/usr/bin/showiframe"):
        try:
            os.system("/usr/bin/showiframe '%s' >/dev/null 2>&1" % mvi.replace("'", ""))
        except Exception:
            pass


def run_ui(fn, *args, **kwargs):
    if reactor is not None:
        reactor.callFromThread(fn, *args, **kwargs)
    else:
        fn(*args, **kwargs)


def make_timer():
    return eTimer()


_SAPP_TUNED = False


def best_open_service_id():
    global _SAPP_TUNED
    if os.path.exists("/usr/bin/exteplayer3") and os.path.exists("/usr/lib/enigma2/python/Plugins/SystemPlugins/ServiceApp"):
        if not _SAPP_TUNED:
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
        return 5002
    return 4097


def is_hevc_local_file(path):
    """Erkennt in < 5 ms anhand des MKV/MP4-Headers, ob eine lokale Datei H.265/HEVC-kodiert ist."""
    if not path or not os.path.isfile(path):
        return False
    low = path.lower()
    if low.endswith((".ts", ".m2ts")):
        return False
    try:
        sz = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(524288)
            if any(t in head for t in (b"V_MPEGH/ISO/HEVC", b"hvc1", b"hev1", b"hvcC")):
                return True
            if any(t in head for t in (b"V_MPEG4/ISO/AVC", b"avc1", b"avcC")):
                return False
            if head[4:8] in (b"ftyp", b"moov", b"mdat", b"free", b"wide"):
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


def best_open_file_service_id(path=""):
    """Auf Amlogic/OpenATV brauchen nur HEVC-MKV/MP4 den GstPlayer (5001, AMLV); H.264/sonstige laufen stabiler über ExtePlayer3 (5002)."""
    if path and path.lower().endswith((".ts", ".m2ts")):
        return 1
    is_amlogic = os.path.exists("/sys/class/vdec/vdec_status")
    if is_amlogic and path and is_hevc_local_file(path):
        if (
            os.path.exists("/usr/lib/enigma2/python/Plugins/SystemPlugins/ServiceApp")
            and (os.path.exists("/usr/bin/gstplayer2") or os.path.exists("/usr/bin/gstplayer"))
        ):
            return 5001
        return 4097
    return best_open_service_id()


_UPDATE_CHECKED_SESSION = False
_UPDATE_BUSY = False


def run_online_update_flow(session, silent_if_current=False, auto_install=False):
    """Prüft im Hintergrund auf ein neues DMC-Release auf GitHub und installiert es je nach Modus."""
    global _UPDATE_BUSY
    if _UPDATE_BUSY:
        if not silent_if_current:
            session.open(MessageBox, "Update-Prüfung oder Download läuft bereits im Hintergrund …", MessageBox.TYPE_INFO, timeout=3)
        return
    _UPDATE_BUSY = True

    def _ask_restart(new_ver_s, was_auto):
        prefix = (
            "DMC wurde automatisch auf v%s aktualisiert!" % new_ver_s
            if was_auto
            else "DMC v%s wurde erfolgreich installiert!" % new_ver_s
        )
        busy_note = ""
        try:
            if active_dl_count() > 0 or iptv_aufnahmen.active_count() > 0:
                busy_note = "\n(Achtung: Es läuft aktuell noch eine Aufnahme / ein Download!)"
        except Exception:
            pass
        msg = "%s%s\n\nEnigma2-Oberfläche jetzt neu starten, um die neue Version zu laden?" % (prefix, busy_note)

        def _on_restart_ans(yes):
            if yes:
                try:
                    from Screens.Standby import TryQuitMainloop
                    session.open(TryQuitMainloop, 3)
                except Exception:
                    pass

        session.openWithCallback(_on_restart_ans, MessageBox, msg, MessageBox.TYPE_YESNO)

    def _start_install(deb_url, new_ver_s, was_auto):
        global _UPDATE_BUSY
        _UPDATE_BUSY = True
        if not was_auto:
            session.open(
                MessageBox,
                "DMC v%s wird heruntergeladen und installiert …\nBitte einen Moment warten." % new_ver_s,
                MessageBox.TYPE_INFO,
                timeout=3,
            )

        def _inst_worker():
            global _UPDATE_BUSY
            try:
                updater.download_and_install_deb(deb_url)
            except Exception as e:
                _UPDATE_BUSY = False
                err_s = mc_store.u8(str(e))
                run_ui(
                    lambda: session.open(
                        MessageBox,
                        "Update-Installation fehlgeschlagen:\n%s" % err_s,
                        MessageBox.TYPE_ERROR,
                        timeout=8,
                    )
                )
                return
            _UPDATE_BUSY = False
            run_ui(lambda: _ask_restart(new_ver_s, was_auto))

        t2 = threading.Thread(target=_inst_worker)
        t2.daemon = True
        t2.start()

    def _check_worker():
        global _UPDATE_BUSY
        try:
            info = updater.check_github_update()
        except Exception as e:
            _UPDATE_BUSY = False
            if not silent_if_current:
                err_s = mc_store.u8(str(e))
                run_ui(
                    lambda: session.open(
                        MessageBox,
                        "Online-Update-Prüfung fehlgeschlagen:\n%s" % err_s,
                        MessageBox.TYPE_ERROR,
                        timeout=6,
                    )
                )
            return

        _UPDATE_BUSY = False
        loc_v = mc_store.u8(info.get("local_ver") or mc_store.DMC_VERSION)
        rem_v = mc_store.u8(info.get("remote_ver") or loc_v)
        deb_u = mc_store.u8(info.get("deb_url") or "")
        chg = mc_store.u8(info.get("changelog") or "").strip()

        if not info.get("has_update"):
            if not silent_if_current:
                run_ui(
                    lambda: session.open(
                        MessageBox,
                        "DMC ist auf dem neuesten Stand!\n\nInstalliert: v%s   ·   Auf GitHub: v%s" % (loc_v, rem_v),
                        MessageBox.TYPE_INFO,
                        timeout=5,
                    )
                )
            return

        if auto_install:
            run_ui(lambda: _start_install(deb_u, rem_v, True))
            return

        chg_block = ("\n\nNeu in v%s:\n%s" % (rem_v, chg[:380])) if chg else ""
        q_msg = (
            "Neues DMC-Update auf GitHub verfügbar!\n\n"
            "Installiert: v%s   ->   Neu: v%s%s\n\n"
            "Jetzt herunterladen und installieren?"
            % (loc_v, rem_v, chg_block)
        )

        def _on_confirm(yes):
            if yes:
                _start_install(deb_u, rem_v, False)

        run_ui(lambda: session.openWithCallback(_on_confirm, MessageBox, q_msg, MessageBox.TYPE_YESNO))

    t = threading.Thread(target=_check_worker)
    t.daemon = True
    t.start()


def connect_timer(timer, fn):
    try:
        return timer.timeout.connect(fn)
    except Exception:
        timer.callback.append(fn)
        return None


def connect_picload(picload, fn):
    try:
        return picload.PictureData.connect(fn)
    except Exception:
        picload.PictureData.get().append(fn)
        return None


def _set_widget_pixmap(widget, ptr):
    if widget is None or widget.instance is None:
        return
    if ptr is None:
        try:
            widget.instance.setPixmap(None)
            return
        except Exception:
            pass
        try:
            if gPixmapPtr is not None:
                widget.instance.setPixmap(gPixmapPtr())
                return
        except Exception:
            pass
        try:
            widget.hide()
        except Exception:
            pass
        return
    try:
        widget.show()
    except Exception:
        pass
    try:
        widget.instance.setPixmap(ptr)
        return
    except Exception:
        pass
    try:
        if hasattr(ptr, "__deref__"):
            widget.instance.setPixmap(ptr.__deref__())
    except Exception:
        pass


# ================================================================ Hintergrund-Downloads
_DL_LOCK = threading.Lock()
_DL_ACTIVE = {}


def start_download(item, on_done=None):
    url = item.get("url") or ""
    if not url or ".m3u8" in url.lower() or item.get("is_live"):
        return None, "no_direct"
    key = mc_store.item_key(item)
    with _DL_LOCK:
        if key in _DL_ACTIVE:
            return _DL_ACTIVE[key], "exists"
        rec_dir = mc_store.u8(mc_store.default_rec_dir())
        base_u = mc_store.safe_filename(item.get("name") or "Video")
        out_path = os.path.join(rec_dir, mc_store.u8(base_u + ".mp4"))
        i = 2
        while os.path.exists(out_path):
            out_path = os.path.join(rec_dir, mc_store.u8("%s (%d).mp4" % (base_u, i)))
            i += 1
        job = {"key": key, "name": item.get("name") or base_u, "path": out_path, "bytes": 0, "total_bytes": 0, "kbps": 0.0, "started_at": time.time()}
        _DL_ACTIVE[key] = job

    def worker():
        try:
            stem = os.path.splitext(out_path)[0]
            plot_u = mc_store.to_unicode(item.get("plot") or "").strip()
            if plot_u:
                try:
                    with open(stem + mc_store.u8(".txt"), "wb") as tf:
                        tf.write(plot_u.encode("utf-8", "replace"))
                except Exception:
                    pass
            logo = item.get("logo") or ""
            if logo:
                try:
                    req_l = portale.Request(portale.encode_media_url(logo), headers={"User-Agent": portale.UA})
                    rl = portale._opener().open(req_l, timeout=10)
                    raw_l = rl.read()
                    rl.close()
                    if raw_l and len(raw_l) > 128:
                        with open(stem + mc_store.u8(".jpg"), "wb") as lf:
                            lf.write(raw_l)
                except Exception:
                    pass
            req = portale.Request(mc_store.u8(url), headers={"User-Agent": portale.UA})
            resp = portale._opener().open(req, timeout=20)
            cl_hdr = resp.headers.get("Content-Length") if hasattr(resp, "headers") and resp.headers else None
            if cl_hdr and str(cl_hdr).isdigit():
                job["total_bytes"] = int(cl_hdr)
            last_t = time.time()
            last_b = 0
            with open(out_path, "wb") as f:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    f.write(chunk)
                    job["bytes"] += len(chunk)
                    now_dl = time.time()
                    if now_dl - last_t >= 0.8:
                        job["kbps"] = ((job["bytes"] - last_b) / 1024.0) / max(0.1, now_dl - last_t)
                        last_t = now_dl
                        last_b = job["bytes"]
            resp.close()
        except Exception:
            pass
        finally:
            with _DL_LOCK:
                _DL_ACTIVE.pop(key, None)
            if on_done:
                try:
                    run_ui(on_done)
                except Exception:
                    pass

    t = threading.Thread(target=worker)
    t.daemon = True
    t.start()
    return job, "started"


def active_dl_count():
    with _DL_LOCK:
        return len(_DL_ACTIVE)


def active_dl_jobs():
    with _DL_LOCK:
        return [dict(j) for j in _DL_ACTIVE.values()]


def _all_dmc_extra_dl_jobs():
    out = active_dl_jobs()
    try:
        out.extend(yt_api.active_dl_jobs())
    except Exception:
        pass
    return out


# ================================================================ Listen-Widget

def _hide_system_infobar():
    """Blendet eine evtl. noch sichtbare/gesperrte DreamOS-System-InfoBar im Hintergrund sofort aus."""
    try:
        from Screens.InfoBar import InfoBar
        ib = InfoBar.instance
        if ib is not None:
            if hasattr(ib, "hideTimer"):
                try:
                    ib.hideTimer.stop()
                except Exception:
                    pass
            try:
                ib._InfoBarShowHide__locked = 0
            except Exception:
                pass
            try:
                ib.hide()
            except Exception:
                pass
    except Exception:
        pass

class MCList(MenuList):
    def __init__(self, width, row_h, font_big=23, font_small=17):
        MenuList.__init__(self, [], enableWrapAround=False, content=eListboxPythonMultiContent)
        self._w = int(width)
        self._row_h = int(row_h)
        self._font_big_px = mc_skin.sf(font_big)
        self._text_meas = None
        self._w_cache = {}
        self._raw = []
        self._focused = False
        self._active_idx = -1
        self._last_sel = 0
        self.l.setFont(0, gFont("Regular", self._font_big_px))
        self.l.setFont(1, gFont("Regular", mc_skin.sf(font_small)))
        self.l.setItemHeight(self._row_h)
        self.onSelectionChanged.append(self._on_sel_change)

    def postWidgetCreate(self, instance):
        MenuList.postWidgetCreate(self, instance)
        try:
            self._text_meas = eLabel(instance)
            self._text_meas.resize(eSize(self._w * 2, self._row_h))
            if hasattr(self._text_meas, "setNoWrap"):
                self._text_meas.setNoWrap(1)
            self._text_meas.setFont(gFont("Regular", self._font_big_px))
            self._text_meas.hide()
        except Exception:
            self._text_meas = None

    def _measure_px(self, txt):
        s = mc_store.u8(txt)
        if not s:
            return 0
        cached = self._w_cache.get(s)
        if cached is not None:
            return cached
        if self._text_meas is not None:
            try:
                self._text_meas.setText("  " + s)
                px = int(self._text_meas.calculateSize().width())
                if px > 0:
                    if len(self._w_cache) > 4000:
                        self._w_cache.clear()
                    self._w_cache[s] = px
                    return px
            except Exception:
                pass
        u_s = mc_store.to_unicode(s)
        return int((len(u_s) + 2) * self._font_big_px * 0.52)

    def _build(self, idx, item):
        is_cur = (idx == self._last_sel)
        is_dict = isinstance(item, dict)
        lbl = item.get("label", "") if is_dict else item
        is_hdr = is_dict and bool(item.get("is_header"))
        is_box = is_dict and bool(item.get("is_box"))
        is_sub = is_dict and bool(item.get("is_sub"))
        is_act = (idx == self._active_idx) or (is_dict and bool(item.get("box_active")))
        is_chan = is_dict and bool(item.get("is_chan"))
        sub_txt = item.get("sub_txt", "") if is_chan else ""
        main_px = self._measure_px(lbl) if (is_chan and sub_txt) else 0
        ic_nm = item.get("icon_name", "") if is_dict else ""
        return mc_skin.make_row_entry(
            item, lbl, self._w, self._row_h,
            is_header=is_hdr,
            active=is_act,
            focused=(self._focused and is_cur),
            sub_text=sub_txt,
            main_px=main_px,
            is_chan=is_chan,
            is_box=is_box,
            is_sub=is_sub,
            icon_name=ic_nm,
        )

    def set_items(self, raw_items, keep_index=0):
        self._raw = list(raw_items or [])
        n = len(self._raw)
        sel = max(0, min(n - 1, int(keep_index))) if n else 0
        self._last_sel = sel
        entries = [self._build(i, it) for i, it in enumerate(self._raw)]
        self.setList(entries)
        if self.instance is not None and entries:
            self.moveToIndex(sel)

    def raw_items(self):
        return self._raw

    def current_raw(self):
        idx = self.getSelectedIndex()
        if 0 <= idx < len(self._raw):
            return self._raw[idx]
        return None

    def set_focused(self, val):
        if self._focused == bool(val):
            return
        self._focused = bool(val)
        idx = self.getSelectedIndex()
        self._redraw(idx)

    def set_active_index(self, idx):
        old = self._active_idx
        self._active_idx = idx
        self._redraw(old)
        self._redraw(idx)

    def _redraw(self, idx):
        if 0 <= idx < len(self._raw) and idx < len(self.list):
            self.list[idx] = self._build(idx, self._raw[idx])
            try:
                self.l.invalidateEntry(idx)
            except Exception:
                pass

    def _on_sel_change(self):
        new = self.getSelectedIndex()
        old = self._last_sel
        if new == old:
            return
        self._last_sel = new
        self._redraw(old)
        self._redraw(new)


# ================================================================ Weiterschauen-Dialog
def ask_resume_and_play(session, item, start_fn):
    if not item or item.get("is_live") or item.get("is_audio"):
        start_fn(0)
        return
    rsec = mc_store.get_resume(item)
    if rsec < 15:
        start_fn(0)
        return
    t_fmt = mc_store.u8(mc_store.fmt_sec(rsec))
    nm = mc_store.u8(item.get("name") or "")
    opts = [
        (mc_store.u8("▶ Weiterschauen ab %s" % t_fmt), rsec),
        (mc_store.u8("⏮ Von vorne beginnen"), 0),
    ]

    def on_pick(sel):
        if not sel:
            return
        start_fn(int(sel[1] or 0))

    session.openWithCallback(
        on_pick,
        ChoiceBox,
        title=mc_store.u8("„%s“ wurde bei %s gestoppt.\nWo möchtest du weiterschauen?" % (nm, t_fmt)),
        list=opts,
    )


# ================================================================ Player Screen (Shadow-WQHD Infobar)
class LineaMCPlayerScreen(
    Screen,
    InfoBarBase,
    InfoBarSeek,
    InfoBarAudioSelection,
    InfoBarSubtitleSupport,
    InfoBarNotifications,
):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)
    _OSD_WIDGETS = (
        "bar_top_bg", "bar_bg", "bar_line", "picon_bg", "player_logo", "sep1", "sep2", "sep3",
        "ch_name", "ch_res", "portal_info", "sub_badge", "dl_info",
        "epg_now_time", "epg_now_title", "epg_now_rem", "prog_bg", "prog_fg", "epg_next_title",
        "clock", "date_wday", "date_str",
    )

    def __init__(self, session, item, on_close_cb=None, resume_sec=0):
        self.skin = mc_skin.build_player_skin()
        Screen.__init__(self, session)

        self.item = item or {}
        self.on_close_cb = on_close_cb
        self.prev_service = self.session.nav.getCurrentlyPlayingServiceReference()
        self.osd_visible = True
        self.is_paused = False
        self.subs_on = False
        self._show_locked = 0
        self.resume_sec = int(resume_sec or 0)
        self._pending_resume_sec = 0
        self._resume_tries = 0
        self._resume_attempts = 0
        self._resume_verify_target = 0
        self._resume_verify_ticks = 0
        self._ev_info_ready = False
        self._seek_grace_until = 0.0
        self._vdec_last_frames = -1
        self._vdec_last_pts = ""
        self._vdec_last_pcr = -1
        self._vdec_stuck_ticks = 0
        self._vdec_recover_until = 0.0
        self._vdec_stuck_pos = -999
        self._vdec_stuck_at = 0.0
        self._last_pos = 0
        self._last_len = 0
        self._pos_tick_cnt = 0
        self._logo_url = ""

        self["radio_bg"] = Pixmap()
        for wname in self._OSD_WIDGETS:
            self[wname] = Pixmap() if wname == "player_logo" else Label("")

        self.bg_picload = ePicLoad()
        self._bg_pic_conn = connect_picload(self.bg_picload, self._on_radio_bg_decoded)

        self.hide_timer = make_timer()
        self._hide_conn = connect_timer(self.hide_timer, self._hide_osd)
        self.tick_timer = make_timer()
        self._tick_conn = connect_timer(self.tick_timer, self._tick)
        self.radio_mvi_timer = make_timer()
        self._radio_mvi_conn = connect_timer(self.radio_mvi_timer, self._show_radio_backdrop)

        _hide_system_infobar()
        InfoBarBase.__init__(self, steal_current_service=True)
        InfoBarSeek.__init__(self)
        InfoBarAudioSelection.__init__(self)
        InfoBarSubtitleSupport.__init__(self)
        InfoBarNotifications.__init__(self)

        self.picload = ePicLoad()
        self._pic_conn = connect_picload(self.picload, self._on_logo_decoded)

        self["actions"] = ActionMap(
            ["DMCPlayerActions", "OkCancelActions", "DirectionActions", "ColorActions", "MediaPlayerActions", "InfobarActions", "InfoActions", "InfobarEPGActions", "InfobarSeekActions", "InfobarAudioSelectionActions", "InfobarSubtitleSelectionActions"],
            {
                "ok": self.toggle_osd,
                "cancel": self.exit_player,
                "stop": self.exit_player,
                "dmc_stop": self.exit_player,
                "red": self.exit_player,
                "left": boundFunction(self.seek_rel, -15),
                "right": boundFunction(self.seek_rel, 30),
                "seekBack": boundFunction(self.seek_rel, -15),
                "seekFwd": boundFunction(self.seek_rel, 30),
                "dmc_rew": boundFunction(self.seek_rel, -15),
                "dmc_ffwd": boundFunction(self.seek_rel, 30),
                "seekBackManual": boundFunction(self.seek_rel, -60),
                "seekFwdManual": boundFunction(self.seek_rel, 60),
                "dmc_playpause": self.toggle_pause,
                "pause": self.toggle_pause,
                "play": self.toggle_pause,
                "playpauseService": self.toggle_pause,
                "pauseService": self.toggle_pause,
                "unpauseService": self.toggle_pause,
                "unPauseService": self.resume_play,
                "green": self.toggle_subtitles,
                "yellow": self.switch_player_manual,
                "subtitleSelection": self.toggle_subtitles,
                "audioSelection": self.audioSelection,
                "info": self.show_detail,
                "EPGPressed": self.show_detail,
            },
            -2,
        )
        self["num_actions"] = ActionMap(
            ["NumberActions"],
            {
                "1": boundFunction(self.seek_rel, -15),
                "3": boundFunction(self.seek_rel, 15),
                "4": boundFunction(self.seek_rel, -60),
                "6": boundFunction(self.seek_rel, 60),
                "7": boundFunction(self.seek_rel, -300),
                "9": boundFunction(self.seek_rel, 300),
            },
            -3,
        )

        _ev_map = {
            iPlayableService.evStart: self._on_ev_start,
            iPlayableService.evUpdatedInfo: self._on_ev_updated_info,
            iPlayableService.evSeekableStatusChanged: self._on_seekable_changed,
            iPlayableService.evVideoSizeChanged: self._on_video_size,
            iPlayableService.evEOF: self._on_eof,
        }
        if hasattr(iPlayableService, "evSubtitleListChanged"):
            _ev_map[iPlayableService.evSubtitleListChanged] = self._apply_subtitles
        self.__ev_tracker = ServiceEventTracker(screen=self, eventmap=_ev_map)

        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._cleanup)
        self._smart_sess = None
        self._mc_slot_id = None
        self._last_switch_ts = 0.0
        self._stopped_for_standby = False
        mc_store.register_active_player(self)

    def _on_ready(self):
        self.tick_timer.start(1000, False)
        self._start_playback()

    def _start_playback(self, keep_smart=False):
        it = self.item
        self.is_paused = False
        self._pending_resume_sec = int(self.resume_sec or 0)
        self.resume_sec = 0
        self._resume_tries = 0
        self._resume_attempts = 0
        self._resume_verify_target = 0
        self._resume_verify_ticks = 0
        self._ev_info_ready = False
        self._seek_grace_until = 0.0
        self._last_pos = 0
        self._last_len = _hint_duration_sec(it)
        self._ff_vod_mode = False
        self._ff_base_sec = 0
        self._ff_started_ts = 0.0
        self._ff_paused_acc = 0.0
        self._ff_pause_begin = 0.0

        try:
            self.session.nav.stopService()
        except Exception:
            pass
        if self._mc_slot_id:
            iptv_puffer.stop_slot(self._mc_slot_id)
            self._mc_slot_id = None
        iptv_puffer.stop_all()

        self["ch_name"].setText(mc_store.u8(it.get("ch_name") or it.get("name") or "Video"))
        self["epg_now_title"].setText(mc_store.u8(it.get("epg_now") or it.get("name") or ""))
        if it.get("epg_next"):
            if it.get("epg_next_start"):
                nxt_line = "Danach (%s): %s" % (time.strftime("%H:%M", time.localtime(int(it["epg_next_start"]))), mc_store.u8(it["epg_next"]))
            else:
                nxt_line = mc_store.u8(it["epg_next"])
            self["epg_next_title"].setText(nxt_line)
        else:
            self["epg_next_title"].setText(mc_store.u8((it.get("plot") or "").replace("\n", " ")[:95]))
        url = mc_store.u8(it.get("url") or "")
        if not keep_smart or self._smart_sess is None:
            pref_eng = iptv_speicher.get_settings().get("engine", "auto")
            self._smart_sess = smart_player.SmartPlaybackSession(
                url=url,
                is_live=bool(it.get("is_live")),
                is_audio=bool(it.get("is_audio")),
                name=it.get("ch_name") or it.get("name") or "",
                hint=it.get("cat_name") or "",
                preferred_engine=pref_eng,
                hls_ffmpeg_pref=False,
            )
        cand = self._smart_sess.current()
        self._smart_sess.mark_started()

        self["portal_info"].setText(mc_store.u8(it.get("cat_name") or "MediaCenter"))
        self["ch_res"].setText(cand["label"])
        self["sub_badge"].setText("UT: Aus")
        self._update_dl_badge()
        self._load_logo(it.get("logo") or "")
        self.show_osd()

        play_url = url
        if cand.get("force_ffmpeg") and not it.get("is_audio"):
            if it.get("is_live"):
                play_url, self._mc_slot_id, _ = iptv_puffer.registrieren(url, 6, is_live=True, use_ffmpeg=True, force_ffmpeg=True)
            else:
                self._ff_vod_mode = True
                self._ff_base_sec = max(0, int(self._pending_resume_sec or 0))
                self._pending_resume_sec = 0
                self._ff_started_ts = time.time()
                self._last_pos = self._ff_base_sec
                play_url, self._mc_slot_id, _ = iptv_puffer.registrieren(
                    url, 6, is_live=False, use_ffmpeg=True, force_ffmpeg=True, start_sec=self._ff_base_sec
                )

        try:
            if it.get("is_audio"):
                try:
                    self.session.nav.stopService()
                except Exception:
                    pass
                self._show_radio_backdrop()
            else:
                try:
                    self["radio_bg"].hide()
                except Exception:
                    pass
            ref = smart_player.build_service_ref(cand, play_url, it.get("name") or "Video")
            self.session.nav.playService(ref)
            if it.get("is_audio"):
                self.radio_mvi_timer.start(400, True)
        except Exception as e:
            self["epg_now_title"].setText("Fehler: %s" % e)
        if not keep_smart:
            mc_store.remember_recent(it)

    def switch_player_manual(self):
        if not self._smart_sess or not self._smart_sess.can_manual_switch():
            self.show_osd()
            return
        if not self.item.get("is_live") and not self.item.get("is_audio") and self._last_pos >= 5:
            self.resume_sec = int(self._last_pos)
        cand = self._smart_sess.advance_manual()
        if not cand:
            return
        self._last_switch_ts = time.time()
        self._start_playback(keep_smart=True)
        self["ch_res"].setText("» " + cand["label"])
        self.show_osd()

    def _switch_smart_player_auto(self, reason=""):
        if time.time() - getattr(self, "_last_switch_ts", 0.0) < 0.9:
            return False
        if not self._smart_sess or not self._smart_sess.can_auto_fallback():
            return False
        if not self.item.get("is_live") and not self.item.get("is_audio") and self._last_pos >= 5:
            self.resume_sec = int(self._last_pos)
        cand = self._smart_sess.advance_auto()
        if not cand:
            return False
        self._last_switch_ts = time.time()
        self._start_playback(keep_smart=True)
        self["ch_res"].setText("Auto » " + cand["label"])
        self.show_osd()
        return True

    def _show_radio_backdrop(self):
        show_radio_mvi()
        bg_jpg = os.path.join(PLUGIN_DIR, "radio_bg.jpg")
        if os.path.isfile(bg_jpg) and self["radio_bg"].instance is not None:
            try:
                self["radio_bg"].show()
                sz = self["radio_bg"].instance.size()
                self.bg_picload.setPara((sz.width(), sz.height(), 1, 1, False, 1, "#00000000"))
                self.bg_picload.startDecode(mc_store.u8(bg_jpg))
            except Exception:
                pass

    def _on_radio_bg_decoded(self, picInfo=None):
        try:
            ptr = self.bg_picload.getData()
            if ptr is not None:
                _set_widget_pixmap(self["radio_bg"], ptr)
        except Exception:
            pass

    def _load_logo(self, url):
        if not url or url == self._logo_url:
            return
        self._logo_url = url
        portale.fetch_thumb_async(url, lambda u, path: run_ui(self._show_logo_if_match, u, path))

    def _show_logo_if_match(self, url, path):
        if url != self._logo_url or not os.path.exists(path) or self.instance is None:
            return
        try:
            sz = self["player_logo"].instance.size()
            self.picload.setPara((sz.width(), sz.height(), 1, 1, False, 1, "#001C2226"))
            self.picload.startDecode(mc_store.u8(path))
        except Exception:
            pass

    def _on_logo_decoded(self, picInfo=None):
        try:
            ptr = self.picload.getData()
            if ptr is not None:
                _set_widget_pixmap(self["player_logo"], ptr)
        except Exception:
            pass

    def _update_dl_badge(self):
        snap = iptv_aufnahmen.top_bar_progress_snapshot(_all_dmc_extra_dl_jobs())
        if snap.get("active"):
            self["dl_info"].setText(mc_store.u8(snap["text"].split("·")[0].strip()))
        else:
            self["dl_info"].setText(mc_store.u8(self.item.get("duration") or "") or "VOD")

    def _set_progress(self, pct):
        try:
            full_w = self["prog_bg"].instance.size().width()
            cur_h = self["prog_fg"].instance.size().height()
            w = max(2, int(full_w * max(0, min(100, pct)) / 100))
            self["prog_fg"].instance.resize(eSize(w, cur_h))
        except Exception:
            pass

    def _update_progress(self):
        if self.item.get("is_live"):
            it = self.item
            now_ep = int(time.time())
            el = it.get("epg_list") or []
            if el:
                cur_e, nxt_e = None, None
                for row in el:
                    if len(row) >= 3 and row[0] <= now_ep < row[1]:
                        cur_e = row
                    elif len(row) >= 3 and row[0] >= now_ep:
                        if cur_e is not None and nxt_e is None and row[0] >= cur_e[1]:
                            nxt_e = row
                if cur_e:
                    it["epg_start"], it["epg_stop"], it["epg_now"] = cur_e[0], cur_e[1], cur_e[2]
                if nxt_e:
                    it["epg_next_start"], it["epg_next_stop"], it["epg_next"] = nxt_e[0], nxt_e[1], nxt_e[2]
            est = int(it.get("epg_start") or 0)
            een = int(it.get("epg_stop") or 0)
            if est > 0 and een > est:
                self["epg_now_time"].setText(time.strftime("%H:%M", time.localtime(est)))
                rem_m = max(0, (een - now_ep + 59) // 60)
                self["epg_now_rem"].setText("+%d min" % rem_m)
                if it.get("epg_now"):
                    self["epg_now_title"].setText(mc_store.u8(it["epg_now"]))
                if it.get("epg_next"):
                    nst = int(it.get("epg_next_start") or 0)
                    pref_n = ("Danach %s: " % time.strftime("%H:%M", time.localtime(nst))) if nst > 0 else "Danach: "
                    self["epg_next_title"].setText(pref_n + mc_store.u8(it["epg_next"]))
                pct = int(max(0, min(100, (now_ep - est) * 100 / max(1, een - est))))
                self._set_progress(pct)
            else:
                self["epg_now_time"].setText("LIVE")
                self["epg_now_rem"].setText(mc_store.u8(it.get("duration") or ""))
                if it.get("epg_now"):
                    self["epg_now_title"].setText(mc_store.u8(it["epg_now"]))
                if it.get("epg_next"):
                    self["epg_next_title"].setText(mc_store.u8(it["epg_next"]))
                self._set_progress(0)
            return
        try:
            service = self.session.nav.getCurrentService()
            sk = service and service.seek()
            pos_s, len_s = 0, 0
            if getattr(self, "_ff_vod_mode", False):
                if self.is_paused:
                    el = max(0.0, self._ff_pause_begin - self._ff_started_ts - self._ff_paused_acc) if self._ff_pause_begin > 0 else 0.0
                else:
                    el = max(0.0, time.time() - self._ff_started_ts - self._ff_paused_acc)
                pos_s = int(self._ff_base_sec + el)
                len_s = self._last_len or _hint_duration_sec(self.item)
            elif sk:
                rp = sk.getPlayPosition()
                rl = sk.getLength()
                if rp and rp[0] == 0:
                    pos_s = int(rp[1] // 90000)
                if rl and rl[0] == 0:
                    len_s = int(rl[1] // 90000)
            if len_s <= 0:
                len_s = _hint_duration_sec(self.item)
            if pos_s > 0:
                self._last_pos = pos_s
            if len_s > 0:
                self._last_len = len_s
            t_txt = ("❚❚ " if self.is_paused else "") + mc_store.fmt_sec(pos_s)
            self["epg_now_time"].setText(t_txt)
            self["epg_now_rem"].setText(mc_store.fmt_sec(len_s) if len_s > 0 else "")
            pct = int(max(0, min(100, pos_s * 100 / max(1, len_s)))) if len_s > 0 else 0
            self._set_progress(pct)
        except Exception:
            pass

    def _tick(self):
        if mc_store.is_in_standby() or getattr(self, "_stopped_for_standby", False):
            return
        lt = time.localtime()
        _wd = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
        self["clock"].setText(time.strftime("%H:%M", lt))
        self["date_wday"].setText(_wd[lt.tm_wday])
        self["date_str"].setText(time.strftime("%d.%m.%Y", lt))
        self._update_dl_badge()
        if self._smart_sess:
            sw, rsn = self._smart_sess.check_tick(
                self.session,
                is_paused=self.is_paused,
                buf_status=iptv_puffer.status(self._mc_slot_id),
            )
            if sw and self._switch_smart_player_auto(rsn):
                return
        self._on_video_size()
        if self._pending_resume_sec > 0:
            self._try_apply_resume()
        elif self._resume_verify_ticks > 0:
            self._verify_resume_pos()
        self._update_progress()
        self._check_vdec_freeze()
        self._pos_tick_cnt += 1
        if self._pos_tick_cnt >= 5:
            self._pos_tick_cnt = 0
            self._save_cur_pos(force=False)

    def _read_vdec_sample(self):
        v_frames, v_pts, pcr_pts = -1, "", -1
        try:
            with open("/sys/class/vdec/vdec_status", "r") as f:
                for ln in f:
                    if "frame count" in ln:
                        v_frames = int(ln.split(":", 1)[1].strip())
                        break
        except Exception:
            pass
        try:
            with open("/sys/class/tsync/pts_video", "r") as f:
                v_pts = f.read().strip()
        except Exception:
            pass
        try:
            with open("/sys/class/tsync/pts_pcrscr", "r") as f:
                raw = f.read().strip()
                if raw:
                    pcr_pts = int(raw, 16)
        except Exception:
            pass
        return v_frames, v_pts, pcr_pts

    def _check_vdec_freeze(self):
        # Nur fuer DreamOS relevant; unter OpenATV nicht ausfuehren (verhindert Fehl-Seeks).
        return

    def _try_apply_resume(self):
        if self._pending_resume_sec <= 0:
            return
        try:
            service = self.session.nav.getCurrentService()
            sk = service and service.seek()
            if not sk:
                return
            self._resume_tries += 1
            rl = sk.getLength()
            has_len = bool(rl and rl[0] == 0 and rl[1] > 0)
            try:
                can_seek = bool(sk.isCurrentlySeekable())
            except Exception:
                can_seek = has_len
            rp = sk.getPlayPosition()
            cur_pts = rp[1] if (rp and rp[0] == 0) else 0
            if not (has_len and (can_seek or self._ev_info_ready) and cur_pts >= 225000):
                if self._resume_tries >= 20:
                    self._pending_resume_sec = 0
                return
            target_s = int(self._pending_resume_sec)
            target_pts = target_s * 90000
            if has_len and target_pts >= rl[1]:
                self._pending_resume_sec = 0
                return
            delta = int(target_pts - cur_pts)
            ret = sk.seekRelative(1, delta) if delta > 0 else -1
            if ret != 0:
                ret = sk.seekTo(target_pts)
            if ret == 0 or self._resume_tries >= 12:
                self._pending_resume_sec = 0
                self._resume_verify_target = target_s
                self._resume_verify_ticks = 6
                self._resume_attempts += 1
                self._seek_grace_until = time.time() + 6.0
                self._last_pos = target_s
                self._update_progress()
                self.show_osd()
        except Exception:
            pass

    def _verify_resume_pos(self):
        try:
            self._resume_verify_ticks = max(0, self._resume_verify_ticks - 1)
            target_s = int(self._resume_verify_target or 0)
            if target_s < 15:
                self._resume_verify_ticks = 0
                return
            service = self.session.nav.getCurrentService()
            sk = service and service.seek()
            if not sk:
                return
            rp = sk.getPlayPosition()
            if rp and rp[0] == 0:
                cur_s = int(rp[1] // 90000)
                if cur_s >= max(10, target_s - 25):
                    self._resume_verify_ticks = 0
                    self._resume_verify_target = 0
                    return
                if self._resume_verify_ticks == 0 and self._resume_attempts < 2:
                    sk.seekTo(target_s * 90000)
                    self._resume_attempts += 1
                    self._resume_verify_ticks = 3
                    self._seek_grace_until = time.time() + 3.0
        except Exception:
            pass

    def _save_cur_pos(self, force=False):
        try:
            if self._pending_resume_sec > 0 or self._resume_verify_ticks > 0:
                return
            if (not force) and time.time() < getattr(self, "_seek_grace_until", 0.0):
                return
            pos_s, len_s = self._last_pos, self._last_len
            if not getattr(self, "_ff_vod_mode", False):
                service = self.session.nav.getCurrentService()
                sk = service and service.seek()
                if sk:
                    rp = sk.getPlayPosition()
                    rl = sk.getLength()
                    if rp and rp[0] == 0:
                        pos_s = int(rp[1] // 90000)
                    if rl and rl[0] == 0:
                        len_s = int(rl[1] // 90000)
            if pos_s > 0:
                self._last_pos = pos_s
            if len_s > 0:
                self._last_len = len_s
            mc_store.set_resume(self.item, pos_s, len_s, force=force)
        except Exception:
            pass

    def _on_ev_start(self):
        if self.item.get("is_audio"):
            self._show_radio_backdrop()
        self._apply_subtitles()
        self._on_video_size()

    def _on_ev_updated_info(self):
        self._ev_info_ready = True
        self._apply_subtitles()
        self._on_video_size()
        if self._pending_resume_sec > 0:
            self._try_apply_resume()

    def _on_seekable_changed(self):
        self._ev_info_ready = True
        if self._pending_resume_sec > 0:
            self._try_apply_resume()

    def _on_video_size(self):
        if self.item.get("is_audio"):
            self["ch_res"].setText("Audio / Radio")
            return
        try:
            w, h, fr = 0, 0, 0
            service = self.session.nav.getCurrentService()
            info = service and service.info()
            if info:
                w = int(info.getInfo(iServiceInformation.sVideoWidth) or 0)
                h = int(info.getInfo(iServiceInformation.sVideoHeight) or 0)
                fr = int(info.getInfo(iServiceInformation.sFrameRate) or 0)
            if w > 0 and h > 0:
                tag = "4K" if h >= 2000 else ("FHD" if h >= 1000 else ("HD" if h >= 700 else "SD"))
                fps_txt = ""
                if fr > 0:
                    fps_val = int(round(fr / 1000.0)) if fr > 1000 else int(fr)
                    if 10 <= fps_val <= 120:
                        fps_txt = "p%d" % fps_val
                self["ch_res"].setText("%s  %dx%d%s" % (tag, w, h, fps_txt))
        except Exception:
            pass

    def _apply_subtitles(self):
        try:
            sub = self.getCurrentServiceSubtitle()
            if not sub:
                return
            if hasattr(self, "setSubtitlesEnable"):
                cnt = sub.getNumberOfSubtitleTracks() or 0
                if not self.subs_on or cnt <= 0:
                    self.setSubtitlesEnable(False)
                else:
                    self.selected_subtitle = 0
                    self.setSubtitlesEnable(True)
            elif hasattr(self, "enableSubtitle"):
                slist = sub.getSubtitleList() if hasattr(sub, "getSubtitleList") else []
                if not self.subs_on or not slist:
                    self.enableSubtitle(None)
                else:
                    self.enableSubtitle(slist[0])
        except Exception:
            pass

    def toggle_subtitles(self):
        self.subs_on = not self.subs_on
        self["sub_badge"].setText("UT: Ein" if self.subs_on else "UT: Aus")
        self._apply_subtitles()
        self.show_osd()

    def lockShow(self):
        self._show_locked = getattr(self, "_show_locked", 0) + 1
        self.show_osd()
        try:
            if hasattr(self, "hide_timer"):
                self.hide_timer.stop()
        except Exception:
            pass

    def unlockShow(self):
        self._show_locked = max(0, getattr(self, "_show_locked", 0) - 1)
        if self._show_locked == 0 and getattr(self, "osd_visible", True):
            try:
                if hasattr(self, "hide_timer"):
                    self.hide_timer.stop()
                    self.hide_timer.start(5000, True)
            except Exception:
                pass

    def doShow(self):
        self.show_osd()

    def doEofInternal(self, playing):
        self._on_eof()

    def _on_eof(self):
        if mc_store.is_in_standby() or getattr(self, "_stopped_for_standby", False):
            return
        if self._smart_sess and self._smart_sess.should_fallback_on_eof(self._last_pos):
            if self._switch_smart_player_auto("EOF"):
                return
        if self.item.get("is_live") and self._smart_sess and self._smart_sess.confirmed_ok:
            if time.time() - getattr(self, "_last_switch_ts", 0.0) >= 1.2:
                self._last_switch_ts = time.time()
                self._start_playback(keep_smart=True)
            return
        if self._last_len > 90 and self._last_pos < self._last_len - 45:
            self._save_cur_pos(force=True)
        else:
            mc_store.clear_resume(self.item)
        self.show_osd()

    def toggle_pause(self):
        now = time.time()
        if now - getattr(self, "_last_pause_ts", 0.0) < 0.35:
            return
        self._last_pause_ts = now
        try:
            service = self.session.nav.getCurrentService()
            p = service and service.pause()
            if p:
                if self.is_paused:
                    p.unpause()
                    self.is_paused = False
                    if getattr(self, "_ff_pause_begin", 0.0) > 0:
                        self._ff_paused_acc += max(0.0, time.time() - self._ff_pause_begin)
                        self._ff_pause_begin = 0.0
                else:
                    p.pause()
                    self.is_paused = True
                    self._ff_pause_begin = time.time()
        except Exception:
            pass
        self._save_cur_pos(force=True)
        self._update_progress()
        self.show_osd()
        if self.is_paused:
            self.hide_timer.stop()

    def resume_play(self):
        if self.is_paused:
            self.toggle_pause()

    def seek_rel(self, sec, *_args):
        if self.item.get("is_live"):
            self.show_osd()
            return
        if getattr(self, "_ff_vod_mode", False):
            self._update_progress()
            target_s = max(0, int(self._last_pos or self._ff_base_sec) + int(sec))
            if self._last_len > 0:
                target_s = min(target_s, max(0, self._last_len - 5))
            self.resume_sec = target_s
            self._last_switch_ts = time.time()
            self._start_playback(keep_smart=True)
            return
        try:
            service = self.session.nav.getCurrentService()
            sk = service and service.seek()
            if sk:
                delta = int(sec) * 90000
                ret = sk.seekRelative(1 if sec > 0 else -1, abs(delta))
                if ret != 0:
                    rp = sk.getPlayPosition()
                    if rp and rp[0] == 0:
                        target = max(0, int(rp[1]) + delta)
                        rl = sk.getLength()
                        if rl and rl[0] == 0 and rl[1] > 0:
                            target = min(target, max(0, int(rl[1]) - 90000))
                        sk.seekTo(target)
            else:
                self.doSeekRelative(int(sec) * 90000)
        except Exception:
            pass
        self._seek_grace_until = time.time() + 2.0
        self._vdec_stuck_ticks = 0
        self._vdec_last_pcr = -1
        self._update_progress()
        self.show_osd()

    def show_detail(self):
        self.session.open(LineaMCDetailScreen, self.item)

    def show_osd(self):
        self.osd_visible = True
        for k in self._OSD_WIDGETS:
            self[k].show()
        self.hide_timer.stop()
        self.hide_timer.start(5000, True)

    def _hide_osd(self):
        self.osd_visible = False
        for k in self._OSD_WIDGETS:
            self[k].hide()

    def toggle_osd(self):
        if self.osd_visible:
            self._hide_osd()
        else:
            self.show_osd()

    def exit_player(self):
        self._save_cur_pos(force=True)
        self.close()

    def _on_enter_standby(self):
        self._stopped_for_standby = True
        self._save_cur_pos(force=True)
        try:
            self.hide_timer.stop()
            self.tick_timer.stop()
            self.radio_mvi_timer.stop()
        except Exception:
            pass
        try:
            if self._mc_slot_id:
                iptv_puffer.stop_slot(self._mc_slot_id)
                self._mc_slot_id = None
            iptv_puffer.stop_all()
            yt_api.PROXY.stop_active_streams()
            self.session.nav.stopService()
        except Exception:
            pass

    def _cleanup(self):
        mc_store.unregister_active_player(self)
        self._save_cur_pos(force=True)
        try:
            self.hide_timer.stop()
            self.tick_timer.stop()
            self.radio_mvi_timer.stop()
        except Exception:
            pass
        try:
            if self._mc_slot_id:
                iptv_puffer.stop_slot(self._mc_slot_id)
                self._mc_slot_id = None
            iptv_puffer.stop_all()
            self.session.nav.stopService()
            yt_api.PROXY.stop_active_streams()
            if self.prev_service and not mc_store.is_in_standby() and not _is_http_service_ref(self.prev_service):
                self.session.nav.playService(self.prev_service)
        except Exception:
            pass
        if self.on_close_cb:
            try:
                self.on_close_cb()
            except Exception:
                pass


# ================================================================ Detail-Dialog (INFO)
class LineaMCDetailScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, item, on_dl_cb=None, on_fav_cb=None):
        self.skin = mc_skin.build_detail_skin()
        Screen.__init__(self, session)
        self.item = dict(item or {})
        self.on_dl_cb = on_dl_cb
        self.on_fav_cb = on_fav_cb
        self._poster_url = ""

        self["title"] = Label(mc_store.u8(self.item.get("name") or "Info"))
        self["clock"] = Label("")
        self["info_time"] = Label(mc_store.u8(self.item.get("date") or self.item.get("year") or ""))
        self["info_dur"] = Label(mc_store.u8(self.item.get("duration") or ""))
        self["info_chan"] = Label(mc_store.u8(self.item.get("cat_name") or ""))
        self["body"] = ScrollLabel(mc_store.u8(self.item.get("plot") or self.item.get("cat_name") or ""))
        self["poster"] = Pixmap()
        self["rating_bg"] = Label("")
        self["rating_fg"] = Label("")
        self["rating_val"] = Label("")
        can_dl = bool(self.item.get("url") and not (self.item.get("url") or "").startswith("/") and ".m3u8" not in (self.item.get("url") or "").lower() and not self.item.get("is_live"))
        self["key_green"] = Label("Download auf HDD" if can_dl else "")
        self["key_blue"] = Label("− Favorit entfernen" if self._is_item_fav() else "+ Zu Favoriten")
        self["hint"] = Label("Hoch / Runter = Scrollen   ·   OK / INFO / EXIT = Schließen")

        self.picload = ePicLoad()
        self._pic_conn = connect_picload(self.picload, self._on_poster_decoded)
        self.clock_timer = make_timer()
        self._clock_conn = connect_timer(self.clock_timer, self._tick_clock)

        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions", "ColorActions", "InfobarActions", "InfoActions", "InfobarEPGActions"],
            {
                "ok": self.close,
                "cancel": self.close,
                "info": self.close,
                "EPGPressed": self.close,
                "green": self._do_dl,
                "blue": self._toggle_fav,
                "up": self["body"].pageUp,
                "down": self["body"].pageDown,
                "left": self["body"].pageUp,
                "right": self["body"].pageDown,
            },
            -1,
        )
        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._on_close)

    def _on_ready(self):
        _hide_system_infobar()
        iptv_aufnahmen.reset_browse_dir()
        # 1-Connection-Schutz: Falls vor dem Start von DMC ein HTTP/IPTV-Bouquet-Sender lief,
        # diesen sofort trennen, damit niemals 2 IPTV-Verbindungen gleichzeitig offen sind!
        try:
            cur_ref = self.session.nav.getCurrentlyPlayingServiceReference()
            if _is_http_service_ref(cur_ref):
                self._suspended_http_service = cur_ref
                self.session.nav.stopService()
            iptv_puffer.stop_all()
        except Exception:
            pass
        self._tick_clock()
        self.clock_timer.start(1000, False)
        self._set_rating(self.item.get("rating") or 0)
        lurl = self.item.get("logo") or ""
        if lurl:
            self._poster_url = lurl
            portale.fetch_thumb_async(lurl, lambda u, path: run_ui(self._show_poster, u, path))

    def _on_close(self):
        try:
            self.clock_timer.stop()
        except Exception:
            pass

    def _tick_clock(self):
        lt = time.localtime()
        _wd = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
        self["clock"].setText("%s, %s" % (_wd[lt.tm_wday], time.strftime("%d.%m.%Y  %H:%M:%S", lt)))

    def _show_poster(self, url, path):
        if url != self._poster_url or not os.path.exists(path) or self.instance is None:
            return
        try:
            sz = self["poster"].instance.size()
            self.picload.setPara((sz.width(), sz.height(), 1, 1, False, 1, "#0013191C"))
            self.picload.startDecode(mc_store.u8(path))
        except Exception:
            pass

    def _on_poster_decoded(self, picInfo=None):
        try:
            ptr = self.picload.getData()
            if ptr is not None:
                _set_widget_pixmap(self["poster"], ptr)
        except Exception:
            pass

    def _set_rating(self, score):
        try:
            val = float(str(score or "0").replace(",", "."))
        except Exception:
            val = 0.0
        if val <= 0.0:
            self["rating_bg"].hide()
            self["rating_fg"].hide()
            self["rating_val"].setText("")
            return
        val = min(10.0, val)
        self["rating_bg"].show()
        self["rating_fg"].show()
        try:
            full_w = self["rating_bg"].instance.size().width()
            cur_h = self["rating_fg"].instance.size().height()
            self["rating_fg"].instance.resize(eSize(max(2, int(full_w * (val / 10.0))), cur_h))
        except Exception:
            pass
        self["rating_val"].setText("%.1f / 10" % val)

    def _do_dl(self):
        if not self.item.get("url") or (self.item.get("url") or "").startswith("/") or ".m3u8" in (self.item.get("url") or "").lower() or self.item.get("is_live"):
            return
        job, st = start_download(self.item, on_done=self.on_dl_cb)
        if st == "started" and job:
            self.session.open(MessageBox, "Download gestartet:\n%s" % mc_store.u8(job["path"]), MessageBox.TYPE_INFO, timeout=2)
        elif st == "exists":
            self.session.open(MessageBox, "Dieser Download läuft bereits.", MessageBox.TYPE_INFO, timeout=2)

    def _is_item_fav(self):
        if self.item.get("iptv_srv") and self.item.get("iptv_ch"):
            return iptv_speicher.is_fav(self.item["iptv_srv"], self.item["iptv_ch"])
        if self.item.get("yt_raw"):
            return yt_store.is_fav(self.item["yt_raw"])
        return mc_store.is_fav(self.item)

    def _toggle_fav(self):
        if self.item.get("iptv_srv") and self.item.get("iptv_ch"):
            on = iptv_speicher.toggle_fav(self.item["iptv_srv"], self.item["iptv_ch"])
        elif self.item.get("yt_raw"):
            on = yt_store.toggle_fav(self.item["yt_raw"])
        else:
            on = mc_store.toggle_fav(self.item)
        self["key_blue"].setText("− Favorit entfernen" if on else "+ Zu Favoriten")
        if self.on_fav_cb:
            try:
                self.on_fav_cb()
            except Exception:
                pass
        self.session.open(MessageBox, "Zu Favoriten hinzugefügt." if on else "Aus Favoriten entfernt.", MessageBox.TYPE_INFO, timeout=2)


# ================================================================ Kategorien ein-/ausblenden
class DMCCatFilterScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, all_cats, on_save_cb=None):
        self.skin = iptv_ui_skin.build_list_skin("DMCCatFilterScreen")
        Screen.__init__(self, session)
        self._all_cats = list(all_cats or [])
        self._hidden = set(mc_store.hidden_cats())
        self._on_save_cb = on_save_cb
        self._dirty = False

        self["title"] = Label("%s · Kategorien" % mc_store.u8(mc_store.DMC_TITLE))
        self["sub"] = Label("OK = Ein-/Ausblenden   ·   BLAU = Alle einblenden   ·   GRÜN / EXIT = Speichern")
        self["hint"] = Label("OK = Umschalten   ·   BLAU = Alle an   ·   GRÜN = Speichern   ·   ROT = Abbruch")
        lw = iptv_ui_skin.desktop_wh()[0] - iptv_ui_skin.sx(228)
        self["list"] = MCList(lw, mc_skin.sy(54), font_big=24, font_small=18)
        self["list"].set_focused(True)

        self["actions"] = ActionMap(
            ["OkCancelActions", "ColorActions", "DirectionActions"],
            {
                "ok": self._toggle_row,
                "green": self._save_close,
                "cancel": self._back_or_save,
                "red": self._discard_close,
                "blue": self._show_all,
                "yellow": self._show_all,
                "up": self["list"].up,
                "down": self["list"].down,
            },
            -1,
        )
        self.onLayoutFinish.append(self._render)

    def _render(self, keep=0):
        rows = []
        for c in self._all_cats:
            cid = c.get("id") or ""
            off = cid in self._hidden
            lbl = "%s  %s" % ("x" if off else "√", mc_store.u8(c.get("name") or cid))
            rows.append({"label": lbl, "cid": cid})
        self["list"].set_items(rows, keep_index=keep)

    def _toggle_row(self):
        cur = self["list"].current_raw()
        if not cur or not cur.get("cid"):
            return
        cid = cur["cid"]
        idx = self["list"].getSelectedIndex()
        vis_left = 0
        for c in self._all_cats:
            if not c.get("is_sub") and c.get("id") not in self._hidden and c.get("id") != cid:
                vis_left += 1
        if cid in self._hidden:
            self._hidden.remove(cid)
            self._dirty = True
        else:
            is_sub = any(c.get("id") == cid and c.get("is_sub") for c in self._all_cats)
            if (not is_sub) and vis_left < 1:
                self.session.open(MessageBox, "Mindestens eine Hauptkategorie muss sichtbar bleiben.", MessageBox.TYPE_INFO, timeout=2)
                return
            self._hidden.add(cid)
            self._dirty = True
        self._render(keep=idx)

    def _show_all(self):
        self._hidden.clear()
        self._dirty = True
        self._render(keep=self["list"].getSelectedIndex())

    def _back_or_save(self):
        if self._dirty:
            self._save_close()
        else:
            self.close(False)

    def _save_close(self):
        mc_store.set_hidden_cats(sorted(self._hidden))
        if self._on_save_cb:
            try:
                self._on_save_cb()
            except Exception:
                pass
        self.close(True)

    def _discard_close(self):
        self.close(False)


# ================================================================ DMC Einstellungen (MENÜ-Taste)
class DMCSettingsScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, main_scr=None, sel_movie=None, in_movies=False):
        self.skin = iptv_ui_skin.build_list_skin("DMCSettingsScreen")
        Screen.__init__(self, session)
        self._main_scr = main_scr
        self._sel_movie = sel_movie
        self._in_movies = bool(in_movies)

        self["title"] = Label("%s · Einstellungen" % mc_store.u8(mc_store.DMC_TITLE))
        self["sub"] = Label("OK = Ändern / Öffnen   ·   EXIT = Zurück")
        self["hint"] = Label("Hoch / Runter = Wählen   ·   OK = Umschalten / Öffnen   ·   EXIT = Schließen")
        lw = iptv_ui_skin.desktop_wh()[0] - iptv_ui_skin.sx(228)
        self["list"] = MCList(lw, mc_skin.sy(52), font_big=23, font_small=18)
        self["list"].set_focused(True)

        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions", "MenuActions"],
            {
                "ok": self._activate,
                "cancel": self.close,
                "menu": self.close,
                "up": self._up,
                "down": self._down,
            },
            -1,
        )
        self.onLayoutFinish.append(self._render)

    def _up(self):
        if self["list"].instance is None:
            return
        self["list"].up()
        cur = self["list"].current_raw()
        if cur and cur.get("is_header"):
            self["list"].up()
            cur2 = self["list"].current_raw()
            if cur2 and cur2.get("is_header"):
                self["list"].down()

    def _down(self):
        if self["list"].instance is None:
            return
        self["list"].down()
        cur = self["list"].current_raw()
        if cur and cur.get("is_header"):
            self["list"].down()

    def _render(self, keep=None):
        if keep is None:
            keep = self["list"].getSelectedIndex() if self["list"].raw_items() else 1
        dcfg = mc_store.get_dmc_settings()
        ist = iptv_speicher.get_settings()

        boot_on = bool(dcfg.get("boot_open"))
        ext_on = bool(dcfg.get("ext_menu", True))
        start_cat = mc_store.u8(dcfg.get("start_cat") or "cat:tv")
        start_names = {
            "cat:tv": "TV",
            "cat:musik": "Musik",
            "cat:social": "Social Media",
            "cat:plugins": "Plugins",
            "fav": "Favoriten",
            "recent": "Zuletzt gesehen",
        }
        start_lbl = start_names.get(start_cat, "TV")
        yt_h = int(dcfg.get("yt_max_h") or 1080)
        au_mode = mc_store.u8(dcfg.get("autoupdate_mode") or "manual")
        au_labels = {
            "yes": "Ja (automatisch)",
            "no": "Nein (aus)",
            "manual": "Manuell (auf Rückfrage)",
        }
        au_lbl = au_labels.get(au_mode, "Manuell (auf Rückfrage)")

        mb = int(ist.get("buffer_mb", 4))
        buf_lbl = mc_store.u8(iptv_i18n.TU("buf_%d" % mb)) if ("buf_%d" % mb) in iptv_i18n.STRINGS["de"] else ("%d MB" % mb)
        eng = mc_store.u8(ist.get("engine") or "auto")
        eng_key = "eng_%s" % eng if ("eng_%s" % eng) in iptv_i18n.STRINGS["de"] else "eng_auto"
        eng_lbl = mc_store.u8(iptv_i18n.TU(eng_key))
        rec_dir = mc_store.u8(iptv_aufnahmen.ensure_rec_dir(ist.get("rec_dir")))
        pre_m = int(ist.get("timer_pre_min", 2))
        post_m = int(ist.get("timer_post_min", 5))
        act_c = iptv_aufnahmen.active_count()
        tm_c = len([t for t in iptv_aufnahmen.list_timers() if t.get("status") in ("pending", "recording")])
        lang_code = mc_store.u8(ist.get("lang") or "")
        lang_disp = mc_store.u8(iptv_i18n.TU("lang_auto") % iptv_i18n.EIGENNAMEN.get(iptv_i18n.system_code(), "DE")) if not lang_code else mc_store.u8(iptv_i18n.EIGENNAMEN.get(lang_code, lang_code))
        c_cnt, c_mb = mc_store.thumbs_cache_info()
        sb_mode = mc_store.u8(dcfg.get("sidebar_mode") or "fixed")
        sb_labels = {
            "fixed": "Fest (alle Bereiche aufgeklappt)",
            "auto": "Auto-Aufklappen (aktiver Kasten offen)",
            "ok": "Zum Aufklappen (per OK-Taste)",
        }
        sb_lbl = sb_labels.get(sb_mode, sb_labels["fixed"])

        rows = []
        if self._in_movies:
            rows.append({"label": "── MOVIEPLAYER ──", "is_header": True})
            rows.append({"label": "» Movieplayer: Film löschen / Cover & Beschreibung / Papierkorb …", "act": "movie_tools"})

        rows.extend([
            {"label": "── ONLINE-UPDATE & VERSION ──", "is_header": True},
            {"label": "Autoupdate   ·   %s" % au_lbl, "act": "autoupdate_mode"},
            {"label": "» Jetzt auf DMC-Update prüfen (installiert: v%s) …" % mc_store.u8(mc_store.DMC_VERSION), "act": "check_update"},
            {"label": "── ALLGEMEIN & STARTVERHALTEN ──", "is_header": True},
            {"label": "Seitenleiste (Links)   ·   %s" % sb_lbl, "act": "sidebar_mode"},
            {"label": "DMC direkt beim Enigma2-Start öffnen   ·   %s" % ("Ja" if boot_on else "Nein"), "act": "boot_open"},
            {"label": "Start-Kategorie beim Öffnen   ·   %s" % start_lbl, "act": "start_cat"},
            {"label": "Im Erweiterungsmenü (BLAU-Taste) zeigen   ·   %s" % ("Ja (nach Neustart)" if ext_on else "Nein (nach Neustart)"), "act": "ext_menu"},
            {"label": "» Kategorien & Bereiche ein- / ausblenden …", "act": "cats"},
            {"label": "YouTube Max. Videoqualität   ·   %s" % ("1080p Full-HD" if yt_h >= 1080 else "720p HD"), "act": "yt_max_h"},
            {"label": "── AUFNAHMEN, DOWNLOADS & SPEICHER ──", "is_header": True},
            {"label": "Aufnahme- & Download-Ordner   ·   %s" % rec_dir, "act": "rec_dir"},
            {"label": "» Aufnahme- & Timer-Manager (%d aktiv · %d Timer) …" % (act_c, tm_c), "act": "rec_mgr"},
            {"label": "Timer Vorlauf / Nachlauf   ·   %d / %d Min." % (pre_m, post_m), "act": "timer_pad"},
            {"label": "Temporären Cache (/tmp: Bilder & EPG) leeren   ·   %d Dateien (%.1f MB)" % (c_cnt, c_mb), "act": "clear_cache"},
            {"label": "▸ Verlauf „Zuletzt gesehen“ leeren (%d Einträge) …" % portale.combined_recent_count(), "act": "clear_recent"},
            {"label": "── PLAYER & IPTV (LINEA) ──", "is_header": True},
            {"label": "» IPTV Server & M3U-Listen verwalten (%d gespeichert) …" % len(iptv_speicher.servers_all()), "act": "servers"},
            {"label": "VOD & Serien Sortierung   ·   %s" % mc_store.u8(iptv_api.vod_sort_long(ist.get("vod_sort", "added"))), "act": "vod_sort"},
            {"label": "Stream RAM-Puffer   ·   %s" % buf_lbl, "act": "buffer"},
            {"label": "IPTV Wiedergabe-Engine   ·   %s" % eng_lbl, "act": "engine"},
            {"label": "HLS Audio/Video-Sync via FFmpeg   ·   %s" % ("Ja" if ist.get("hls_ffmpeg", True) else "Nein"), "act": "hls_ffmpeg"},
            {"label": "Untertitel standardmäßig aktiv   ·   %s" % ("Ja" if ist.get("subtitles") else "Nein"), "act": "subs"},
            {"label": "Im IPTV letzten Live-Sender sofort starten   ·   %s" % ("Ja" if ist.get("autostart") else "Nein"), "act": "iptv_autostart"},
            {"label": "Sprache (IPTV-Menüs)   ·   %s" % lang_disp, "act": "lang"},
            {"label": "── HILFE, CHANGELOG & ÜBER DMC ──", "is_header": True},
            {"label": "» Hilfe & Tastenbelegung anzeigen …", "act": "info_help"},
            {"label": "» Changelog / Neuerungen (v%s) …" % mc_store.u8(mc_store.DMC_VERSION), "act": "info_changelog"},
            {"label": "» Über DMC (About)   ·   Ersteller: cojo_jr  |  Support: boxpirates.to", "act": "info_about"},
        ])
        if 0 <= keep < len(rows) and rows[keep].get("is_header"):
            keep = min(len(rows) - 1, keep + 1)
        self["list"].set_items(rows, keep_index=max(1, keep))

    def _activate(self):
        cur = self["list"].current_raw()
        if not cur or cur.get("is_header"):
            return
        idx = self["list"].getSelectedIndex()
        act = cur.get("act")
        dcfg = mc_store.get_dmc_settings()
        ist = iptv_speicher.get_settings()

        if act == "movie_tools" and self._main_scr is not None:
            self.close()
            self._main_scr.open_movie_tools_menu(self._sel_movie)
            return

        if act == "autoupdate_mode":
            opts = [
                ("Ja  (beim Öffnen automatisch prüfen & installieren)", "yes"),
                ("Nein  (kein automatisches Update)", "no"),
                ("Manuell  (nur auf Rückfrage / manuell installieren)", "manual"),
                ("» Jetzt sofort auf Update prüfen …", "__CHECK_NOW__"),
            ]
            def _picked_au(sel):
                if not sel:
                    return
                if sel[1] == "__CHECK_NOW__":
                    run_online_update_flow(self.session, silent_if_current=False, auto_install=False)
                    return
                cfg = mc_store.get_dmc_settings()
                cfg["autoupdate_mode"] = sel[1]
                mc_store.save_dmc_settings(cfg)
                self._render(keep=idx)
            self.session.openWithCallback(_picked_au, ChoiceBox, title="DMC Autoupdate-Einstellung:", list=opts)
            return
        elif act == "check_update":
            run_online_update_flow(self.session, silent_if_current=False, auto_install=False)
            return

        if act == "sidebar_mode":
            opts = [
                ("Fest  (alle Hauptkästen & Unterpunkte dauerhaft sichtbar)", "fixed"),
                ("Auto-Aufklappen  (aktueller Hauptkasten klappt automatisch auf)", "auto"),
                ("Zum Aufklappen per OK  (Kästen öffnen/schließen erst mit OK)", "ok"),
            ]
            def _picked_sb(sel):
                if sel:
                    cfg = mc_store.get_dmc_settings()
                    cfg["sidebar_mode"] = sel[1]
                    mc_store.save_dmc_settings(cfg)
                    if self._main_scr is not None:
                        self._main_scr.apply_sidebar_mode_change()
                    self._render(keep=idx)
            self.session.openWithCallback(_picked_sb, ChoiceBox, title="Seitenleiste (Linke Spalte) wählen:", list=opts)
            return

        if act == "boot_open":
            new_v = not bool(dcfg.get("boot_open"))
            dcfg["boot_open"] = new_v
            mc_store.save_dmc_settings(dcfg)
            self._render(keep=idx)
        elif act == "ext_menu":
            dcfg["ext_menu"] = not bool(dcfg.get("ext_menu", True))
            mc_store.save_dmc_settings(dcfg)
            self._render(keep=idx)
        elif act == "start_cat":
            opts = [
                ("TV (Mediatheken, Gratis Live-TV, IPTV …)", "cat:tv"),
                ("Musik (Radio.de, ARD Audiothek, Webradio)", "cat:musik"),
                ("Social Media (YouTube & Twitch)", "cat:social"),
                ("Plugins (Movieplayer & E2iPlayer)", "cat:plugins"),
                ("Favoriten", "fav"),
                ("Zuletzt gesehen", "recent"),
            ]
            def _picked_sc(sel):
                if sel:
                    cfg = mc_store.get_dmc_settings()
                    cfg["start_cat"] = sel[1]
                    mc_store.save_dmc_settings(cfg)
                    self._render(keep=idx)
            self.session.openWithCallback(_picked_sc, ChoiceBox, title="Start-Kategorie beim Öffnen von DMC:", list=opts)
        elif act == "yt_max_h":
            cur_h = int(dcfg.get("yt_max_h") or 1080)
            dcfg["yt_max_h"] = 720 if cur_h >= 1080 else 1080
            mc_store.save_dmc_settings(dcfg)
            self._render(keep=idx)
        elif act == "cats":
            if self._main_scr is not None:
                self._main_scr.open_cat_filter(after_cb=lambda: self._render(keep=idx))
            else:
                self.session.openWithCallback(lambda *_a: self._render(keep=idx), DMCCatFilterScreen, portale.get_filterable_entries())
        elif act == "servers":
            self.session.open(iptv_plugin.LineaServerScreen, lambda *_a: self._render(keep=idx))
        elif act == "vod_sort":
            def _picked_vs(ch):
                if ch:
                    s = iptv_speicher.get_settings()
                    s["vod_sort"] = ch[1]
                    iptv_speicher.save_settings(s)
                    self._render(keep=idx)
            self.session.openWithCallback(_picked_vs, ChoiceBox, title="VOD & Serien Sortierung:", list=iptv_api.vod_sort_choices())
        elif act == "rec_mgr":
            self.session.openWithCallback(lambda *_a: self._render(keep=idx), iptv_plugin.LineaTimerManagerScreen)
        elif act == "rec_dir":
            opts = iptv_aufnahmen.rec_dir_choices()
            opts.append(("Ordner auf Box durchsuchen …", "__BROWSE__"))
            opts.append(("Pfad manuell eingeben …", "__CUSTOM__"))
            def _save_rd(pval):
                s = iptv_speicher.get_settings()
                s["rec_dir"] = pval
                iptv_speicher.save_settings(s)
                iptv_aufnahmen.set_browse_dir("")
                iptv_aufnahmen.ensure_rec_dir(pval)
                if self._main_scr is not None:
                    self._main_scr._tick_clock()
                    if self._main_scr._is_movies_view():
                        self._main_scr._reload_hdd_movies()
                self._render(keep=idx)
            def _picked_rd(ch):
                if not ch:
                    return
                if ch[1] == "__BROWSE__":
                    cdir = mc_store.u8(iptv_aufnahmen.ensure_rec_dir(iptv_speicher.get_settings().get("rec_dir")))
                    par = os.path.dirname(cdir.rstrip("/")) or "/"
                    self.session.open(iptv_plugin.LineaFolderScreen, start_dir=par, on_pick_cb=_save_rd, allow_default=True)
                elif ch[1] == "__CUSTOM__":
                    cdir = mc_store.u8(iptv_aufnahmen.ensure_rec_dir(iptv_speicher.get_settings().get("rec_dir")))
                    def _typed(txt):
                        if txt is not None and txt.strip():
                            _save_rd(txt.strip())
                    self.session.openWithCallback(_typed, VirtualKeyBoard, title="Aufnahme- & Download-Ordner:", text=cdir)
                else:
                    _save_rd(ch[1])
            self.session.openWithCallback(_picked_rd, ChoiceBox, title="Aufnahme- & Download-Ordner wählen:", list=opts)
        elif act == "timer_pad":
            opts = [
                ("0 Min. Vorlauf / 0 Min. Nachlauf", (0, 0)),
                ("2 Min. Vorlauf / 5 Min. Nachlauf (Empfohlen)", (2, 5)),
                ("5 Min. Vorlauf / 10 Min. Nachlauf", (5, 10)),
                ("5 Min. Vorlauf / 15 Min. Nachlauf", (5, 15)),
            ]
            def _picked_pad(ch):
                if ch:
                    s = iptv_speicher.get_settings()
                    s["timer_pre_min"], s["timer_post_min"] = ch[1][0], ch[1][1]
                    iptv_speicher.save_settings(s)
                    self._render(keep=idx)
            self.session.openWithCallback(_picked_pad, ChoiceBox, title="Timer Vor- und Nachlaufzeit:", list=opts)
        elif act == "buffer":
            opts = [
                (iptv_i18n.T("buf_0"), 0),
                (iptv_i18n.T("buf_2"), 2),
                (iptv_i18n.T("buf_4"), 4),
                (iptv_i18n.T("buf_8"), 8),
                (iptv_i18n.T("buf_16"), 16),
            ]
            def _picked_buf(ch):
                if ch:
                    s = iptv_speicher.get_settings()
                    s["buffer_mb"] = ch[1]
                    iptv_speicher.save_settings(s)
                    self._render(keep=idx)
            self.session.openWithCallback(_picked_buf, ChoiceBox, title="Stream RAM-Puffer:", list=opts)
        elif act == "engine":
            opts = [
                ("Auto (Smart-Erkennung & Fallback – Empfohlen)", "auto"),
                ("5002 · ExtePlayer3 (ServiceApp)", "5002"),
                ("5001 · GstPlayer (ServiceApp / HEVC)", "5001"),
                ("4097 · GStreamer (System)", "4097"),
                ("1:0:1 · DVB-TS / FFmpeg-Sync", "1"),
            ]
            def _picked_eng(ch):
                if ch:
                    s = iptv_speicher.get_settings()
                    s["engine"] = ch[1]
                    iptv_speicher.save_settings(s)
                    self._render(keep=idx)
            self.session.openWithCallback(_picked_eng, ChoiceBox, title="IPTV Wiedergabe-Engine:", list=opts)
        elif act == "hls_ffmpeg":
            ist["hls_ffmpeg"] = not bool(ist.get("hls_ffmpeg", True))
            iptv_speicher.save_settings(ist)
            self._render(keep=idx)
        elif act == "subs":
            ist["subtitles"] = not bool(ist.get("subtitles", False))
            iptv_speicher.save_settings(ist)
            self._render(keep=idx)
        elif act == "iptv_autostart":
            ist["autostart"] = not bool(ist.get("autostart", False))
            iptv_speicher.save_settings(ist)
            self._render(keep=idx)
        elif act == "lang":
            opts = [(iptv_i18n.T("lang_auto") % iptv_i18n.EIGENNAMEN.get(iptv_i18n.system_code(), "DE"), "")]
            for c in ("de", "en", "es", "pt", "tr", "ar"):
                opts.append((mc_store.u8(iptv_i18n.EIGENNAMEN[c]), c))
            def _picked_lang(ch):
                if ch is not None:
                    s = iptv_speicher.get_settings()
                    s["lang"] = ch[1]
                    iptv_speicher.save_settings(s)
                    self._render(keep=idx)
            self.session.openWithCallback(_picked_lang, ChoiceBox, title="Sprache für IPTV-Menüs:", list=opts)
        elif act == "clear_recent":
            def _on_clear(ans):
                if not ans:
                    return
                n = portale.combined_recent_count()
                mc_store.clear_recent()
                try:
                    yt_store.clear_recent()
                except Exception:
                    pass
                try:
                    for _srv in portale._unique_iptv_servers():
                        iptv_speicher.clear_recent()
                        break
                except Exception:
                    pass
                self._render(keep=idx)
                self.session.open(MessageBox, "Verlauf geleert (%d Einträge entfernt)." % n, MessageBox.TYPE_INFO, timeout=2)
            self.session.openWithCallback(_on_clear, MessageBox,
                "Verlauf „Zuletzt gesehen“ wirklich leeren?\n\nEs werden alle Einträge aus DMC-Portalen, YouTube und IPTV entfernt. Favoriten bleiben erhalten.",
                MessageBox.TYPE_YESNO)
        elif act == "clear_cache":
            rem = mc_store.clear_thumbs_cache()
            self._render(keep=idx)
            self.session.open(MessageBox, "Temporärer Cache in /tmp geleert (%d Dateien entfernt)." % rem, MessageBox.TYPE_INFO, timeout=2)
        elif act == "info_help":
            self.session.open(DMCTextInfoScreen, start_tab="help", edition="open")
        elif act == "info_changelog":
            self.session.open(DMCTextInfoScreen, start_tab="changelog", edition="open")
        elif act == "info_about":
            self.session.open(DMCTextInfoScreen, start_tab="about", edition="open")


# ================================================================ Hilfe / Changelog / Über DMC (About)
class DMCTextInfoScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, start_tab="about", edition="open"):
        self.skin = mc_skin.build_text_info_skin()
        Screen.__init__(self, session)
        self._tab = start_tab or "about"
        self._edition = edition

        self["title"] = Label("")
        self["sub_left"] = Label("Ersteller: cojo_jr")
        self["sub_right"] = Label("Offizieller Support: www.boxpirates.to")
        self["body"] = ScrollLabel("")
        self["key_red"] = Label("Über DMC")
        self["key_green"] = Label("Hilfe & Tasten")
        self["key_yellow"] = Label("Changelog")
        self["key_blue"] = Label("Schließen")
        self["hint"] = Label("Hoch / Runter / CH+ / CH- = Blättern   ·   OK / EXIT = Zurück")

        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions", "ColorActions", "ChannelSelectBaseActions"],
            {
                "ok": self.close,
                "cancel": self.close,
                "blue": self.close,
                "red": self._tab_about,
                "green": self._tab_help,
                "yellow": self._tab_changelog,
                "up": self["body"].pageUp,
                "down": self["body"].pageDown,
                "left": self["body"].pageUp,
                "right": self["body"].pageDown,
                "nextBouquet": self["body"].pageUp,
                "prevBouquet": self["body"].pageDown,
            },
            -1,
        )
        self.onLayoutFinish.append(self._on_ready)

    def _on_ready(self):
        self._set_tab(self._tab)

    def _tab_about(self):
        self._set_tab("about")

    def _tab_help(self):
        self._set_tab("help")

    def _tab_changelog(self):
        self._set_tab("changelog")

    def _set_tab(self, tab):
        self._tab = tab
        ver = mc_store.u8(mc_store.DMC_VERSION)
        ed_lbl = "Open-Edition (OpenATV 7.5 / 8.0 / 8.1 · .ipk)" if self._edition == "open" else "DreamOS-Edition (OE 2.5 & OE 2.6 · .deb)"
        ext_plug = "E2iPlayer" if self._edition == "open" else "MediaPortal"

        if tab == "help":
            self["title"].setText("DMC v%s · Hilfe & Tastenbelegung" % ver)
            txt = (
                "GRUNDPRINZIP (3 SPALTEN)\n"
                "• Links: Hauptkategorien (TV, Musik, Social Media, Plugins, Favoriten & Zuletzt gesehen)\n"
                "• Mitte: Bereiche, Sender, Rubriken, Ordner & Streams\n"
                "• Rechts: Poster / Senderlogo + Beschreibung & Live-EPG\n"
                "Mit Rechts (>) oder OK in die Mitte wechseln, mit Links (<) zurück auf die Kategorien.\n\n"
                "HAUPTÜBERSICHT\n"
                "• OK: Ordner öffnen oder Stream / Film / Radio starten\n"
                "• MENÜ: Komplettes Einstellungsmenü (Autoupdate, Autostart, Kategorien, IPTV, Cache, Hilfe, About)\n"
                "• INFO (links auf Kategorien): Hauptkategorien & einzelne Unterbereiche ein-/ausblenden\n"
                "• INFO (Mitte auf Eintrag): Großes Detail- & EPG-Fenster (bzw. Film-Verwaltung im Movieplayer)\n"
                "• GELB: Globale Suche über alle Mediatheken & Netzkino\n"
                "• GRÜN: MP4-Download nach /media/hdd/movie/ (sofern verfügbar)\n"
                "• BLAU: Favorit (*) speichern / entfernen (im Movieplayer: Gesehen markieren)\n"
                "• CH+ / CH-: Seitenweise blättern   |   ROT / EXIT: Zurück / Beenden\n\n"
                "MOVIEPLAYER (PLUGINS -> MOVIEPLAYER)\n"
                "• OK: Film starten (mit automatischer Weiterschauen-Abfrage)\n"
                "• INFO oder MENÜ: Cover & Beschreibung laden, Papierkorb, Löschen, Ordner wechseln\n"
                "• Privatsphäre-Schutz: Beim Beenden eines Films aus einem anderen Ordner springt DMC sofort automatisch nach /media/hdd/movie zurück!\n\n"
                "IM VIDEO- & LIVE-PLAYER\n"
                "• OK: Infobar ein-/ausblenden (Live-EPG Jetzt/Danach, Restlaufzeit, Fortschritt)\n"
                "• GELB: Player-Engine live wechseln (z. B. 5002 ExtePlayer3 <-> 5001 GstPlayer <-> 4097 <-> 1:0:1)\n"
                "• PLAY / PAUSE: Pause   |   1 / 3: -/+15 Sek. (YT: 10s)   |   4 / 6: -/+1 Min.   |   7 / 9: -/+5 Min.\n"
                "• AUDIO: Tonspur wählen   |   GRÜN / SUBTITLE: Untertitel   |   EXIT / STOP: Beenden\n\n"
                "YOUTUBE HANDY-LOGIN (SOCIAL MEDIA -> YOUTUBE)\n"
                "• „Meine Abos & Konto“ -> „Mit Handy anmelden“, am Smartphone google.com/device öffnen und den TV-Code eingeben.\n\n"
                "IPTV-BEREICH (TV -> IPTV)\n"
                "• ROT: Server & M3U-Listen   |   GRÜN (bei VOD/Serien): Sortierung (Hinzugefügt / A–Z / Z–A)   |   GELB: Suche   |   BLAU: Favorit   |   REC: Aufnahme"
            )
        elif tab == "changelog":
            self["title"].setText("DMC v%s · Changelog & Neuerungen" % ver)
            txt = (
                "VERSION 4.0\n"
                "• YouTube-Seitenblättern (Kanäle, Playlists, Abos & Suche): Statt des bisherigen 15-Videos-Limits laden Kanäle sofort 30 Videos pro Seite inkl. Spielzeit – unten über „» Nächste Seite laden (Seite 2, 3, …)“ per OK oder CH- / Bouquet- beliebig weit blättern\n"
                "• YouTube- & Mediathek-MP4-Downloads optimiert: Umlaut-Sicherheit (Ä/Ö/Ü/ß) + echte Live-Prozentanzeige, MB/s & automatisches Speichern von Poster (.jpg), Beschreibung (.txt) und .meta für den Movieplayer\n"
                "• Bessere TV-Lesbarkeit (auch auf großen 55\"+ TVs): Schriftgröße im gesamten Plugin um 7 % vergrößert und alle Unterkategorien links (Mediatheken, Filme & Comedy, Sport, IPTV, Movieplayer …) deutlich größer in reinem Weiß dargestellt\n\n"
                "VERSION 3.9\n"
                "• Live-Download-Status-Balken in der oberen Kopfleiste: Grafischer Fortschrittsbalken mit Prozentanzeige, geladenen MB/GB & Geschwindigkeit für alle laufenden Downloads & Aufnahmen\n"
                "• Movieplayer-Infos erweitert: Direkt unter dem Film-Poster werden Dateigröße und echte Spielzeit angezeigt; ganz oben in der Kopfleiste stehen (exklusiv im Movieplayer) Gesamtgröße und freier Speicherplatz des Laufwerks\n\n"
                "VERSION 3.8\n"
                "• EPG-Priorität auf GitHub-Cloud-EPG gedreht (DE, AT, CH, NL, BE & TR): Echte Live-Sendezeiten & volle deutsche Beschreibungen in 0 ms direkt aus dem RAM – fehlerhaftes/veraltetes Anbieter-EPG überschreibt keine Sender mehr (bleibt als Fallback für weitere Sprachen aktiv)\n"
                "• InfoBar-Fix unter DreamOS: Verhindert, dass eine beim Box-Start noch offene DreamOS-System-InfoBar leer im Hintergrund unter dem DMC-/IPTV-Player stehen bleibt\n\n"
                "VERSION 3.7\n"
                "• Neues Kasten-Design der linken Seitenleiste (TV, Musik, Social Media, Plugins, Meins) – komplett auf einer Seite sichtbar + 3 Ansichtsmodi (Fest / Auto-Klapp / OK-Klapp auf GRÜN & in den Einstellungen)\n"
                "• Gebündelte Favoriten & Verlauf unter „Meins“: IPTV-Serien, IPTV-Filme, IPTV-Live-Sender, Mediatheken, Radio, Podcasts & YouTube an einem Ort vereint\n"
                "• YouTube komplett im übersichtlichen Kodi-Stil mit Icons (Meine Abonnements, Empfehlungen, Ähnliche Videos, Angesagt, Suchen, Mein Kanal, Später ansehen, Positiv/Negativ bewertet, Verlauf, Wiedergabelisten, Favoriten & Themen/Live)\n"
                "• Neue Bereiche: „TV → Sport“ (80+ kostenlose Live-Sport-Sender mit EPG, Bundesliga-Radio, Sportschau & sportstudio), „Musik → Podcasts & Hörbücher“ (freie RSS-Podcasts, Top-50-Charts & ARD-Hörbücher) sowie „TV → Live-Cams & Welt“ (24/7 Live-Streams)\n"
                "• Strikter 1-Connection-IPTV-Schutz (sofortiges hartes Schließen alter Streams/Sockets vor jedem neuen Stream) + automatische FFmpeg-TS-Wiedergabe inkl. Spulen für riesige >2-GB-MP4-Sendungen\n\n"
                "VERSION 3.6\n"
                "• Gratis Live-TV stark erweitert (~1.000 Sender inkl. Live-EPG): Neu direkt unter „TV → Gratis Live-TV“ eingebaut sind TCL Channel / TCL TV+ (Deutschland & Int.), Rakuten TV Deutschland & LG Channels Deutschland – alle 6 Std. automatisch auf aktive Streams geprüft (tote Links fliegen automatisch raus)\n"
                "• Turbo-Cloud-EPG über eigenes GitHub-Repo (cojo11/epg, alle 6 Std. automatisch aktualisiert): Vorverarbeitete Kompakt-Feeds (.tsv.gz) laden das komplette EPG für DE, AT, CH, NL, BE & TR in unter 1 Sekunde statt 20–30 s XML-Parsing – inkl. automatischem XMLTV-Fallback\n"
                "• Erweiterte Sender-Erkennung & FAST-TV-EPG: Volles EPG für alle Sky Premieren (SD/HD/FHD/+24), Warner TV Film/Comedy/Serie, Film Gold, Top Filme, Universal, 13th Street, Kinowelt, History, National Geographic, Sky Bundesliga & alle Regional-Dritten\n\n"
                "VERSION 3.5\n"
                "• Laufende Sendung direkt hinter dem Sendernamen: In IPTV-Live-TV, Schnell-Senderliste & Gratis Live-TV wird der Sendername in Gold und dahinter „(Laufende Sendung)“ in Weiß angezeigt (inkl. Live-EPG-Nachladen)\n"
                "• Fester Pluginname „DMC“ + neues großes Kachel-Logo: Verschwindet bei Updates nicht mehr aus Hotkey-/Panel-Menüs und wird ohne abgeschnittene Schrift sauber dargestellt\n"
                "• Volle Standby-Unterstützung bei geöffnetem DMC: Box geht jederzeit direkt in den Standby, laufende Streams werden sofort gestoppt und geplante Timer starten lautlos im Hintergrund, ohne TV oder Box einzuschalten\n\n"
                "VERSION 3.4\n"
                "• VOD- & Serien-Sortierung im IPTV (auf der GRÜN-Taste & in den Einstellungen): Direktes Umschalten zwischen „Hinzugefügt (Neueste zuerst)“, „Alphabetisch (A–Z)“, „Z–A“ und „Server-Standard“ – inkl. Gesamtübersicht „★ Alle Filme“ & „★ Alle Serien“\n\n"
                "VERSION 3.3\n"
                "• YouTube-Turbostart, 1080p60-Ruckelfix & Live-Fix: Hardware-VP9/Matroska-Engine für butterweiche 60fps ohne Frame-Drops unter OpenATV, halbierte Startzeit (<1–4s), Direkt-Fallback & sauberer 1080p-Livestream\n\n"
                "VERSION 3.2\n"
                "• Bluetooth-Fernbedienung & Play/Pause-Fix: Volle Unterstützung für die neue Dreambox Bluetooth-LE-Fernbedienung (KEY_PLAY / KEY_PLAYPAUSE / Spultasten) in Movieplayer, Mediatheken, YouTube & IPTV unter OpenATV und DreamOS\n\n"
                "VERSION 3.1\n"
                "• Smart-Auto-Player (2-Stufen-Autoerkennung): Prüft vor dem Start blitzschnell Datei- & Stream-Header (HLS/fMP4/MPEG-TS/MP4/MKV & H.264 vs. HEVC) und wählt automatisch den optimalen Player (5002 ExtePlayer3 / 5001 GstPlayer / 4097 / 1:0:1)\n"
                "• Automatischer Player-Fallback + RAM-Gedächtnis (/tmp): Schaltet bei Schwarzbild, Standbild oder vorzeitigem Abbruch vollautomatisch auf den nächsten kompatiblen Player um und merkt sich den Treffer\n"
                "• Direkt-Wechsel auf GELB im Player: Während der Wiedergabe per 1 Klick live die Player-Engine durchschalten\n\n"
                "VERSION 3.0\n"
                "• Neu unter Einstellungen: Hilfe & Tastenbelegung, Changelog sowie „Über DMC (About)“ (cojo_jr / Support exklusiv auf boxpirates.to)\n"
                "• MySpass komplett über neue API: Über 167 Shows von A–Z, alle Staffeln, ganze Folgen, Clips, Startseiten-Rubriken & Suche\n"
                "• Movieplayer-Privatsphäre: Sofortiger automatischer Rücksprung nach /media/hdd/movie nach dem Beenden von Filmen aus anderen Ordnern\n"
                "• Open-Edition (.ipk für OpenATV 7.5, 8.0 & 8.1): E2iPlayer-Integration, YouTube/Twitch/Pluto MPEG-TS-Stream-Engine, automatische H.264/HEVC-Erkennung (ExtePlayer3 5002 & GstPlayer 5001) & Fullscreen-Radio-Hintergrund\n\n"
                "VERSION 2.9 / 2.8\n"
                "• 0 MB Flash-Speicherverbrauch: Kompletter EPG-Cache (Gzip-komprimiert) & alle Vorschaubilder/Senderlogos liegen komplett in /tmp (RAM)\n"
                "• Automatische Bereinigung alter Cache-Reste beim Update\n"
                "• Autostart von DMC und LineaIPTV-Einzelplugin sauber getrennt\n\n"
                "VERSION 2.7\n"
                "• 1-Klick Online-Updater direkt über GitHub integriert\n"
                "• Autoupdate-Einstellung: Ja (automatisch) / Nein (aus) / Manuell (auf Rückfrage)\n"
                "• Versionsnummer direkt in der Kopfzeile & Plugin-Übersicht\n\n"
                "VERSION 2.6\n"
                "• Alles in 1 Komplettpaket mit 4 Hauptkategorien (TV / Musik / Social Media / Plugins)\n"
                "• Zentrales Einstellungsmenü auf der MENÜ-Taste inkl. Enigma2-Autostart\n"
                "• Gratis Live-TV inkl. Live-EPG: Pluto TV DE, Samsung TV Plus DE & Plex\n"
                "• Twitch (1080p60 werbefrei) & Radio.de komplett wie auf der Webseite + 1080p Radio-Hintergrundbild „Hamburger Hafen“"
            )
        else:
            self["title"].setText("Über %s" % mc_store.u8(mc_store.DMC_TITLE))
            txt = (
                "DMC – DreamMultiMediaCenter v%s\n"
                "Edition: %s\n"
                "────────────────────────────────────────────────────────────\n"
                "Ersteller / Entwickler:   cojo_jr\n"
                "Heimatboard & Support:    https://www.boxpirates.to\n"
                "────────────────────────────────────────────────────────────\n\n"
                "WICHTIGER SUPPORT-HINWEIS:\n"
                "Offiziellen Support, Updates, Hilfe, Fehlermeldungen und Diskussionen zu DMC gibt es AUSSCHLIESSLICH im BoxPirates-Board unter:\n\n"
                "    »  https://www.boxpirates.to  «\n\n"
                "In anderen Foren oder Boards wird kein Support geleistet!\n\n"
                "────────────────────────────────────────────────────────────\n"
                "URHEBERRECHT & LIZENZBEDINGUNGEN:\n"
                "Copyright (c) cojo_jr – Alleinige Rechte beim Ersteller (All Rights Reserved).\n"
                "Sämtliche und alleinigen Rechte an diesem Plugin und Quellcode liegen ausschließlich bei cojo_jr.\n"
                "Die private Nutzung ist kostenlos. Jegliche Veränderung, Modifikation, Weiterentwicklung, Umbenennung oder Wiederveröffentlichung (auch in Teilen) ist NUR mit ausdrücklicher vorheriger Genehmigung von cojo_jr (www.boxpirates.to) gestattet!\n\n"
                "────────────────────────────────────────────────────────────\n"
                "ENTHALTENE MODULE IN EINEM KOMPLETTPAKET:\n"
                "• TV: Mediatheken (ARD, ZDF, 3sat, ARTE, KiKA, Phoenix, ORF, SRF, Regionale, DW, funk), Netzkino, MySpass (167+ Shows), Gratis Live-TV mit EPG (Pluto TV, Samsung TV Plus, Plex) & fest integriertes LineaIPTV\n"
                "• Musik: Radio.de komplett (Top 100, Podcasts, Live-Bundesliga, Regionen, Genres, A–Z), ARD Audiothek & Webradio mit eigenem Hamburger-Hafen-Hintergrund\n"
                "• Social Media: YouTube (bis 1080p Full-HD, MP4-Download & Handy-Login) & Twitch (1080p60 Live)\n"
                "• Plugins: Eigener HDD-Movieplayer (inkl. Cover-Download, Papierkorb & Ordner-Rücksprung) + %s-Schnellstart\n"
                "• Speicherfreundlich: 0 MB Flash-Verbrauch durch komprimierten RAM-Cache in /tmp"
            ) % (ver, ed_lbl, ext_plug)

        self["body"].setText(mc_store.u8(txt))


# ================================================================ Hauptscreen
class LineaMCMainScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session):
        mc_store.ensure_standby_hook()
        self.skin = mc_skin.build_main_skin()
        Screen.__init__(self, session)
        lo = mc_skin.main_layout()
        iptv_aufnahmen.set_browse_dir("")

        self.focus_col = 0
        self.active_portal_row = 0
        self.current_portal_id = ""
        self.active_box_id = "cat:tv"
        self.open_boxes = set(["cat:tv"])
        self.entries = []
        self.nav_stack = []
        self._load_seq = 0
        self._logo_url = ""
        self._suspended_http_service = None

        self._dl_bar_w = lo["dl_bar_w"]
        self._dl_bar_h = lo["dl_bar_h"]
        self._base_portal_badge = ""
        self["brand"] = Label(mc_store.u8(mc_store.DMC_TITLE))
        self["portal_badge"] = Label("")
        self["hdd_badge"] = Label("")
        self["dl_badge"] = Label("")
        self["dl_bar_bg"] = Label("")
        self["dl_bar_fg"] = Label("")
        self["clock"] = Label("")

        self["portal_list"] = MCList(lo["c1_list_w"], mc_skin.sy(43), font_big=25, font_small=24)
        self["col2_title"] = Label("Sender")
        self["item_list"] = MCList(lo["c2_list_w"], mc_skin.sy(54), font_big=24, font_small=21)

        self["logo"] = Pixmap()
        self["det_meta"] = Label("")
        self["det_title"] = Label("")
        self["det_desc"] = Label("")

        self["key_red"] = Label("Zurück")
        self["key_green"] = Label("Download")
        self["key_yellow"] = Label("Suche")
        self["key_blue"] = Label("Favorit *")
        self["hint"] = Label("OK = Start · INFO = Details / Kategorien · MENÜ = Optionen · EXIT")

        self["portal_list"].set_focused(True)
        self["item_list"].set_focused(False)

        self.picload = ePicLoad()
        self._pic_conn = connect_picload(self.picload, self._on_logo_decoded)
        self.clock_timer = make_timer()
        self._clock_conn = connect_timer(self.clock_timer, self._tick_clock)
        self.det_timer = make_timer()
        self._det_conn = connect_timer(self.det_timer, self._load_detail)

        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions", "ColorActions", "ChannelSelectBaseActions", "InfobarActions", "InfoActions", "InfobarEPGActions", "MenuActions"],
            {
                "up": self.move_up,
                "down": self.move_down,
                "left": self.move_left,
                "right": self.move_right,
                "chplus": self.page_up,
                "chminus": self.page_down,
                "nextBouquet": self.page_up,
                "prevBouquet": self.page_down,
                "ok": self.press_ok,
                "cancel": self.press_exit,
                "red": self.press_back,
                "green": self.press_download,
                "yellow": self.open_search,
                "blue": self.press_blue,
                "info": self.open_info,
                "EPGPressed": self.open_info,
                "menu": self.open_menu,
            },
            -2,
        )

        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._on_close)

    def _on_ready(self):
        iptv_aufnahmen.reset_browse_dir()
        # 1-Connection-Schutz: Falls vor dem Start von DMC ein HTTP/IPTV-Bouquet-Sender lief,
        # diesen sofort trennen, damit niemals 2 IPTV-Verbindungen gleichzeitig offen sind!
        try:
            cur_ref = self.session.nav.getCurrentlyPlayingServiceReference()
            if _is_http_service_ref(cur_ref):
                self._suspended_http_service = cur_ref
                self.session.nav.stopService()
            iptv_puffer.stop_all()
        except Exception:
            pass
        self._tick_clock()
        self.clock_timer.start(1000, False)
        want_cat = mc_store.to_unicode(mc_store.get_dmc_settings().get("start_cat") or "cat:tv")
        init_box = "cat:meins" if want_cat in ("fav", "recent") else want_cat
        self.active_box_id = init_box
        self.open_boxes = set([init_box]) if self._sidebar_mode() != "ok" else set()
        self._build_portals()
        rows = self["portal_list"].raw_items()
        start_idx = 0
        want_key = ("sub:" + want_cat) if want_cat in ("fav", "recent") else ("box:" + init_box)
        for i, r in enumerate(rows):
            if r.get("row_key") == want_key:
                start_idx = i
                break
        if self["portal_list"].instance is not None:
            self["portal_list"].moveToIndex(start_idx)
        self._open_portal_row(start_idx)

        global _UPDATE_CHECKED_SESSION
        if not _UPDATE_CHECKED_SESSION:
            _UPDATE_CHECKED_SESSION = True
            au_m = mc_store.u8(mc_store.get_dmc_settings().get("autoupdate_mode") or "manual")
            if au_m == "yes":
                run_online_update_flow(self.session, silent_if_current=True, auto_install=True)
            elif au_m == "manual":
                run_online_update_flow(self.session, silent_if_current=True, auto_install=False)

    def _on_close(self):
        iptv_aufnahmen.reset_browse_dir()
        try:
            self.clock_timer.stop()
            self.det_timer.stop()
        except Exception:
            pass
        _stop_all_dmc_streams()
        if self._suspended_http_service and not mc_store.is_in_standby():
            try:
                if not self.session.nav.getCurrentlyPlayingServiceReference():
                    self.session.nav.playService(self._suspended_http_service)
            except Exception:
                pass
            self._suspended_http_service = None

    def _set_portal_badge(self, txt):
        self._base_portal_badge = mc_store.to_unicode(txt or "")
        self._update_top_status()

    def _update_top_status(self):
        in_movies = self._is_movies_view()
        disk_txt = iptv_aufnahmen.disk_space_info()[2] if in_movies else ""
        snap = iptv_aufnahmen.top_bar_progress_snapshot(_all_dmc_extra_dl_jobs())
        if snap.get("active"):
            self["hdd_badge"].setText("")
            self["dl_badge"].setText(mc_store.u8(snap["text"]))
            self["dl_bar_bg"].show()
            fw = max(4, min(self._dl_bar_w, int(round(self._dl_bar_w * float(snap.get("ratio") or 0.05)))))
            if self["dl_bar_fg"].instance is not None:
                self["dl_bar_fg"].instance.resize(eSize(fw, self._dl_bar_h))
            self["dl_bar_fg"].show()
            if in_movies and disk_txt:
                compact_disk = disk_txt.replace("Gesamt: ", "").replace("Verfügbar: ", "Frei: ")
                self["portal_badge"].setText(mc_store.u8(compact_disk))
            else:
                self["portal_badge"].setText(mc_store.u8(self._base_portal_badge))
        else:
            self["dl_badge"].setText("")
            self["dl_bar_bg"].hide()
            self["dl_bar_fg"].hide()
            self["portal_badge"].setText(mc_store.u8(self._base_portal_badge))
            self["hdd_badge"].setText(mc_store.u8(disk_txt) if in_movies else "")

    def _tick_clock(self):
        lt = time.localtime()
        _wd = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
        self["clock"].setText("%s, %s" % (_wd[lt.tm_wday], time.strftime("%d.%m.%Y  %H:%M:%S", lt)))
        self._update_top_status()

    def _sidebar_mode(self):
        m = mc_store.u8(mc_store.get_dmc_settings().get("sidebar_mode") or "fixed")
        return m if m in ("fixed", "auto", "ok") else "fixed"

    def _sidebar_green_label(self):
        m = self._sidebar_mode()
        return {"fixed": "Ansicht: Fest", "auto": "Ansicht: Auto", "ok": "Ansicht: OK-Klapp"}[m]

    def apply_sidebar_mode_change(self):
        cur = self["portal_list"].current_raw() or {}
        rk = cur.get("row_key")
        b_id = cur.get("box_id") or self.active_box_id or "cat:tv"
        self.active_box_id = b_id
        m = self._sidebar_mode()
        if m == "ok":
            self.open_boxes = set([b_id]) if self.current_portal_id else set()
        else:
            self.open_boxes = set([b_id])
        self._build_portals(keep_row_key=rk)
        self._open_portal_row(self["portal_list"].getSelectedIndex())

    def cycle_sidebar_mode(self):
        order = ("fixed", "auto", "ok")
        cur_m = self._sidebar_mode()
        nxt_m = order[(order.index(cur_m) + 1) % len(order)]
        cfg = mc_store.get_dmc_settings()
        cfg["sidebar_mode"] = nxt_m
        mc_store.save_dmc_settings(cfg)
        self.apply_sidebar_mode_change()

    def _build_portals(self, keep_row_key=None):
        boxes = portale.get_sidebar_boxes(mc_store.hidden_cats())
        mode = self._sidebar_mode()
        box_ids = [b["id"] for b in boxes]
        if self.active_box_id not in box_ids and box_ids:
            self.active_box_id = box_ids[0]
        fav_cnt = portale.combined_favorites_count()
        rec_cnt = portale.combined_recent_count()

        rows = []
        for b in boxes:
            bid = b["id"]
            if mode == "fixed":
                expanded = True
                blbl = b["name"]
            elif mode == "auto":
                expanded = (bid == self.active_box_id)
                blbl = "%s  %s" % (b["name"], "▾" if expanded else "▸")
            else:
                expanded = (bid in self.open_boxes)
                blbl = "%s  %s" % (b["name"], "▾" if expanded else "▸")
            has_active_child = any(s["pid"] == self.current_portal_id for s in b["subs"])
            rows.append({
                "label": blbl,
                "is_box": True,
                "box_id": bid,
                "pname": b["name"],
                "box_active": bool(has_active_child),
                "row_key": "box:" + bid,
            })
            if expanded:
                for s in b["subs"]:
                    slbl = s["name"]
                    if s["pid"] == "fav":
                        slbl = "Favoriten (%d)" % fav_cnt
                    elif s["pid"] == "recent":
                        slbl = "Zuletzt gesehen (%d)" % rec_cnt
                    rows.append({
                        "label": slbl,
                        "is_sub": True,
                        "pid": s["pid"],
                        "pname": s["name"],
                        "box_id": bid,
                        "row_key": "sub:" + s["pid"],
                    })

        keep_idx = 0
        target_rk = keep_row_key
        if not target_rk:
            if self.current_portal_id:
                target_rk = "sub:" + self.current_portal_id
            elif self.active_box_id:
                target_rk = "box:" + self.active_box_id
        if target_rk:
            for i, r in enumerate(rows):
                if r.get("row_key") == target_rk:
                    keep_idx = i
                    break
            else:
                for i, r in enumerate(rows):
                    if r.get("box_id") == self.active_box_id and r.get("is_box"):
                        keep_idx = i
                        break
        self.active_portal_row = keep_idx
        self["portal_list"].set_items(rows, keep_index=keep_idx)
        act_idx = -1
        if self.current_portal_id:
            for i, r in enumerate(rows):
                if r.get("pid") == self.current_portal_id:
                    act_idx = i
                    break
        self["portal_list"].set_active_index(act_idx)

    def _set_focus_col(self, col):
        self.focus_col = col
        self["portal_list"].set_focused(col == 0)
        self["item_list"].set_focused(col == 1)
        if col == 0:
            self["key_green"].setText(self._sidebar_green_label())
        else:
            self._load_detail()

    def _move_list(self, lst, direction):
        if lst.instance is None:
            return
        if direction == "up":
            lst.up()
        elif direction == "down":
            lst.down()
        elif direction == "pageUp":
            lst.pageUp()
        elif direction == "pageDown":
            lst.pageDown()

    def move_up(self):
        if self.focus_col == 0:
            self._move_list(self["portal_list"], "up")
            cur = self["portal_list"].current_raw()
            if cur and cur.get("is_header"):
                self._move_list(self["portal_list"], "up")
                cur2 = self["portal_list"].current_raw()
                if cur2 and cur2.get("is_header"):
                    self._move_list(self["portal_list"], "down")
            self._open_portal_row(self["portal_list"].getSelectedIndex())
        else:
            self._move_list(self["item_list"], "up")
            cur = self["item_list"].current_raw()
            if cur and cur.get("is_header"):
                self._move_list(self["item_list"], "up")
                cur2 = self["item_list"].current_raw()
                if cur2 and cur2.get("is_header"):
                    self._move_list(self["item_list"], "down")
            self._schedule_detail()

    def move_down(self):
        if self.focus_col == 0:
            self._move_list(self["portal_list"], "down")
            cur = self["portal_list"].current_raw()
            if cur and cur.get("is_header"):
                self._move_list(self["portal_list"], "down")
                cur2 = self["portal_list"].current_raw()
                if cur2 and cur2.get("is_header"):
                    self._move_list(self["portal_list"], "up")
            self._open_portal_row(self["portal_list"].getSelectedIndex())
        else:
            self._move_list(self["item_list"], "down")
            cur = self["item_list"].current_raw()
            if cur and cur.get("is_header"):
                self._move_list(self["item_list"], "down")
                cur2 = self["item_list"].current_raw()
                if cur2 and cur2.get("is_header"):
                    self._move_list(self["item_list"], "up")
            self._schedule_detail()

    def page_up(self):
        lst = self["portal_list"] if self.focus_col == 0 else self["item_list"]
        self._move_list(lst, "pageUp")
        cur = lst.current_raw()
        if cur and cur.get("is_header"):
            self._move_list(lst, "down")
        if self.focus_col == 0:
            self._open_portal_row(lst.getSelectedIndex())
        else:
            self._schedule_detail()

    def page_down(self):
        lst = self["portal_list"] if self.focus_col == 0 else self["item_list"]
        self._move_list(lst, "pageDown")
        cur = lst.current_raw()
        if cur and cur.get("is_header"):
            self._move_list(lst, "up")
        if self.focus_col == 0:
            self._open_portal_row(lst.getSelectedIndex())
        else:
            self._schedule_detail()

    def move_left(self):
        if self.focus_col == 1:
            self._set_focus_col(0)

    def move_right(self):
        if self.focus_col == 0 and self.entries:
            self._set_focus_col(1)
            self._schedule_detail()

    def _clear_middle_and_detail(self, badge_txt=""):
        self.det_timer.stop()
        self.entries = []
        self.nav_stack = []
        self["item_list"].set_items([])
        self["col2_title"].setText("")
        self._set_portal_badge(badge_txt)
        self["det_meta"].setText("")
        self["det_title"].setText("")
        self["det_desc"].setText("")
        self._logo_url = ""
        _set_widget_pixmap(self["logo"], None)
        self["key_green"].setText(self._sidebar_green_label() if self.focus_col == 0 else "")
        self["key_blue"].setText("")
        self["key_red"].setText("Zurück")

    def _open_portal_row(self, idx):
        rows = self["portal_list"].raw_items()
        if not (0 <= idx < len(rows)):
            return
        row = rows[idx]
        if row.get("is_header"):
            return
        iptv_aufnahmen.reset_browse_dir()
        self.active_portal_row = idx
        if row.get("is_box"):
            self._load_seq += 1
            self.current_portal_id = ""
            bid = row.get("box_id") or ""
            mode = self._sidebar_mode()
            if mode == "auto" and bid and bid != self.active_box_id:
                self.active_box_id = bid
                self._build_portals(keep_row_key="box:" + bid)
            else:
                self.active_box_id = bid or self.active_box_id
                self["portal_list"].set_active_index(-1)
            self._clear_middle_and_detail(row.get("pname") or "")
            return
        if not row.get("pid"):
            return
        if row.get("box_id"):
            self.active_box_id = row["box_id"]
        self["portal_list"].set_active_index(idx)
        for i in range(len(rows)):
            r_i = rows[i]
            if r_i.get("is_box"):
                want_ba = (r_i.get("box_id") == self.active_box_id)
                if bool(r_i.get("box_active")) != want_ba:
                    r_i["box_active"] = want_ba
                    self["portal_list"]._redraw(i)
        if self.focus_col == 0:
            self["key_green"].setText(self._sidebar_green_label())
        pid = row["pid"]
        pname = row["pname"]
        self.current_portal_id = pid
        self.nav_stack = []
        self._load_seq += 1
        my_seq = self._load_seq
        self._set_portal_badge(pname)
        self["col2_title"].setText("Lade %s …" % mc_store.u8(pname))

        def worker():
            try:
                loaded = portale.load_portal(pid)
                err = None
            except Exception as e:
                loaded, err = [], str(e)

            def apply():
                if my_seq != self._load_seq:
                    return
                if err:
                    self["col2_title"].setText("%s · Fehler" % mc_store.u8(pname))
                    self["det_title"].setText("Ladefehler")
                    self["det_desc"].setText(mc_store.u8(err))
                    self.entries = []
                    self["item_list"].set_items([])
                    return
                self.entries = loaded
                self._update_top_status()
                cnt = len([x for x in loaded if not x.get("is_header") and not x.get("no_fav")])
                keep_pos = 0
                if pid == "cat:tv":
                    self["col2_title"].setText("TV · Bereiche (%d)" % len(loaded))
                elif pid == "cat:musik":
                    self["col2_title"].setText("Musik · Radio.de, Audiothek & Webradio")
                elif pid == "cat:social":
                    self["col2_title"].setText("Social Media (%d)" % len(loaded))
                elif pid == "cat:plugins":
                    self["col2_title"].setText("Plugins (%d)" % len(loaded))
                elif pid == "cat:movies":
                    m_cnt = len([x for x in loaded if x.get("mc_kind") == "hdd_movie"])
                    self["col2_title"].setText("Movieplayer · %s (%d)" % (mc_store.u8(iptv_aufnahmen.get_browse_dir()), m_cnt))
                    keep_pos = 1 if m_cnt > 0 else 0
                else:
                    self["col2_title"].setText("%s (%d)" % (mc_store.u8(pname), cnt if cnt else len(loaded)))
                    while keep_pos < len(loaded) and loaded[keep_pos].get("is_header"):
                        keep_pos += 1
                    if keep_pos >= len(loaded):
                        keep_pos = 0
                self._refresh_item_rows(keep_idx=keep_pos)
                self._schedule_detail()

            run_ui(apply)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _refresh_item_rows(self, keep_idx=None):
        if keep_idx is None:
            keep_idx = self["item_list"].getSelectedIndex()
        fav_keys = set(mc_store.item_key(x) for x in mc_store.favorites())
        res_map = mc_store.all_resumes()
        iptv_seen = iptv_speicher.seen_set()
        iptv_res = iptv_speicher.all_resumes()
        iptv_fav_keys = set()
        try:
            for _srv in portale._unique_iptv_servers():
                _sid = iptv_speicher.server_id(_srv)
                for _fch in iptv_speicher.favorites(_srv):
                    iptv_fav_keys.add((_sid, iptv_speicher.item_key(_fch)))
        except Exception:
            pass
        yt_fav_keys = set(yt_store.item_key(x) for x in yt_store.favorites())
        yt_res_map = yt_store.all_resumes()
        rows = []
        for it in self.entries:
            if it.get("is_header"):
                rows.append({"label": it.get("name", ""), "is_header": True, "it": it})
                continue
            ic_nm = it.get("icon_name") or ""
            mk = it.get("mc_kind") or ""
            pref = ""
            if it.get("is_back"):
                pref = "↩ "
            elif mk == "iptv_series" and it.get("iptv_srv") and it.get("iptv_ch"):
                pref = "» "
                _fk = (iptv_speicher.server_id(it["iptv_srv"]), iptv_speicher.item_key(it["iptv_ch"]))
                if _fk in iptv_fav_keys:
                    pref += "* "
                if iptv_speicher.watch_key(it["iptv_ch"]) in iptv_seen:
                    pref += "√ "
            elif it.get("is_folder"):
                pref = "" if ic_nm else "» "
            elif mk in ("iptv_vod", "iptv_live") and it.get("iptv_srv") and it.get("iptv_ch"):
                _ch = it["iptv_ch"]
                _fk = (iptv_speicher.server_id(it["iptv_srv"]), iptv_speicher.item_key(_ch))
                if _fk in iptv_fav_keys:
                    pref += "* "
                _wk = iptv_speicher.watch_key(_ch)
                rsec = iptv_res.get(_wk, 0)
                if rsec >= 15:
                    pref += "▶ %s · " % mc_store.u8(iptv_speicher.fmt_resume(rsec))
                elif _wk and _wk in iptv_seen and mk == "iptv_vod":
                    pref += "√ "
            elif mk == "yt_video" and it.get("yt_raw"):
                _yk = yt_store.item_key(it["yt_raw"])
                if _yk in yt_fav_keys:
                    pref += "* "
                rsec = yt_res_map.get(_yk, 0)
                if rsec >= 15:
                    pref += "▶ %s · " % mc_store.u8(yt_store.fmt_sec(rsec))
            elif mk == "hdd_movie":
                rsec = iptv_res.get(iptv_speicher.watch_key(it), 0)
                if rsec >= 15:
                    pref += "▶ %s · " % mc_store.u8(iptv_speicher.fmt_resume(rsec))
                elif iptv_speicher.watch_key(it) in iptv_seen:
                    pref += "√ "
            else:
                k = mc_store.item_key(it)
                if k in fav_keys:
                    pref += "* "
                rsec = res_map.get(k, 0)
                if rsec >= 15:
                    pref += "▶ %s · " % mc_store.u8(mc_store.fmt_sec(rsec))
            if it.get("is_live") and not it.get("is_audio") and it.get("ch_name"):
                ch_nm = mc_store.u8(it["ch_name"]).rstrip()
                base_nm = mc_store.u8(pref) + ch_nm
                epg_n = mc_store.u8(it.get("epg_now") or "").strip()
                if not epg_n and mk == "iptv_live" and it.get("iptv_ch"):
                    try:
                        _ts, _nt = iptv_api.EPG.peek_now(it["iptv_ch"])
                        epg_n = mc_store.u8(_nt or "").strip()
                    except Exception:
                        epg_n = ""
                if epg_n == ch_nm:
                    epg_n = ""
                rows.append({
                    "label": base_nm,
                    "sub_txt": ("(%s)" % epg_n) if epg_n else "",
                    "is_chan": True,
                    "it": it,
                })
            else:
                r_obj = {"label": mc_store.u8(pref) + mc_store.u8(it.get("name") or ""), "it": it}
                if ic_nm:
                    r_obj["icon_name"] = ic_nm
                rows.append(r_obj)
        self["item_list"].set_items(rows, keep_index=max(0, keep_idx))

    def _schedule_detail(self):
        self.det_timer.stop()
        self.det_timer.start(140, True)

    def _load_detail(self):
        cur = self["item_list"].current_raw()
        it = cur.get("it") if cur else None
        if not it or it.get("is_header"):
            self["det_meta"].setText("")
            self["det_title"].setText("")
            self["det_desc"].setText("")
            return
        meta = []
        if it.get("mc_kind") == "hdd_movie":
            fp_m = mc_store.u8(it.get("url") or "")
            sz_s = mc_store.u8(it.get("size_str") or "")
            rt_s = mc_store.u8(it.get("runtime_str") or "")
            if fp_m and os.path.isfile(fp_m):
                try:
                    cur_sz = os.path.getsize(fp_m)
                    sz_s = mc_store.u8(iptv_aufnahmen.format_size(cur_sz))
                    if not rt_s:
                        d_s = iptv_aufnahmen.probe_video_duration_sec(fp_m, cur_sz, os.path.getmtime(fp_m))
                        rt_s = mc_store.u8(iptv_aufnahmen.format_duration_de(d_s))
                except Exception:
                    pass
            if sz_s:
                meta.append("Größe: %s" % sz_s)
            if rt_s:
                meta.append("Spielzeit: %s" % rt_s)
            rsec = iptv_speicher.get_resume(iptv_speicher.watch_key(it))
        elif it.get("folder_kind") == "hdd_browse":
            d_txt = iptv_aufnahmen.disk_space_info()[2]
            meta.append(mc_store.u8(d_txt if d_txt else (it.get("cat_name") or "Movieplayer")))
            rsec = 0
        else:
            if it.get("cat_name"):
                meta.append(mc_store.u8(it["cat_name"]))
            if it.get("duration"):
                meta.append(mc_store.u8(it["duration"]))
            if it.get("mc_kind") in ("iptv_vod", "iptv_live") and it.get("iptv_ch"):
                rsec = iptv_speicher.get_resume(iptv_speicher.watch_key(it["iptv_ch"]))
            elif it.get("mc_kind") == "yt_video" and it.get("yt_raw"):
                rsec = yt_store.get_resume(it["yt_raw"])
            else:
                rsec = mc_store.get_resume(it)
        if rsec >= 15:
            meta.append("▶ Ab %s" % mc_store.u8(mc_store.fmt_sec(rsec)))
        self["det_meta"].setText("  ·  ".join(meta))
        self["det_title"].setText(mc_store.u8(it.get("name") or ""))
        self["det_desc"].setText(mc_store.u8(it.get("plot") or it.get("cat_name") or ""))

        if it.get("mc_kind") == "iptv_vod" and not it.get("_vod_info_loaded") and it.get("iptv_srv") and (it.get("iptv_ch") or {}).get("movie_id"):
            it["_vod_info_loaded"] = True
            _srv_v = it["iptv_srv"]
            _mid_v = it["iptv_ch"]["movie_id"]

            def _fetch_vi():
                try:
                    vi = iptv_api.load_vod_info(_srv_v, _mid_v)
                except Exception:
                    vi = {}
                if not vi:
                    return
                parts = []
                if vi.get("genre"):
                    parts.append(vi["genre"])
                if vi.get("year"):
                    it["year"] = vi["year"]
                    parts.append(str(vi["year"]))
                if vi.get("rating"):
                    it["rating"] = vi["rating"]
                    parts.append("★ %s" % vi["rating"])
                body_lines = []
                if parts:
                    body_lines.append(" · ".join(parts))
                if vi.get("plot"):
                    body_lines.append(vi["plot"])
                if vi.get("director"):
                    body_lines.append("Regie: %s" % vi["director"])
                if vi.get("cast"):
                    body_lines.append("Darsteller: %s" % vi["cast"])
                if body_lines:
                    it["plot"] = "\n\n".join(body_lines)
                if vi.get("duration") and it.get("duration") in ("", "Film", "VOD"):
                    it["duration"] = vi["duration"]
                if vi.get("cover") and not it.get("logo"):
                    it["logo"] = vi["cover"]

                def _apply_vi():
                    cur2 = self["item_list"].current_raw()
                    if cur2 and cur2.get("it") is it:
                        self._load_detail()

                run_ui(_apply_vi)

            t_vi = threading.Thread(target=_fetch_vi)
            t_vi.daemon = True
            t_vi.start()

        can_dl = bool(
            (it.get("mc_kind") == "yt_video" and not it.get("is_live"))
            or (it.get("url") and not (it.get("url") or "").startswith("/") and ".m3u8" not in (it.get("url") or "").lower() and not it.get("is_live") and not it.get("iptv_ch"))
        )
        self["key_green"].setText(self._sidebar_green_label() if self.focus_col == 0 else ("Download" if can_dl else ""))
        self["key_blue"].setText("Gesehen" if it.get("mc_kind") == "hdd_movie" else ("Favorit" if not it.get("no_fav") else ""))
        self["key_red"].setText("Ordner hoch" if self.nav_stack else "Zurück")

        lurl = it.get("logo") or ""
        if lurl != self._logo_url:
            self._logo_url = lurl
            _set_widget_pixmap(self["logo"], None)
            if lurl:
                portale.fetch_thumb_async(lurl, lambda u, path: run_ui(self._show_logo, u, path))

    def _show_logo(self, url, path):
        if url != self._logo_url or not os.path.exists(path) or self.instance is None:
            return
        try:
            sz = self["logo"].instance.size()
            self.picload.setPara((sz.width(), sz.height(), 1, 1, False, 1, "#000D1114"))
            self.picload.startDecode(mc_store.u8(path))
        except Exception:
            pass

    def _on_logo_decoded(self, picInfo=None):
        try:
            ptr = self.picload.getData()
            if ptr is not None:
                _set_widget_pixmap(self["logo"], ptr)
        except Exception:
            pass

    def press_ok(self):
        if self.focus_col == 0:
            cur_row = self["portal_list"].current_raw()
            if cur_row and cur_row.get("is_box"):
                bid = cur_row.get("box_id") or ""
                if self._sidebar_mode() == "ok":
                    if bid in self.open_boxes:
                        self.open_boxes.discard(bid)
                    else:
                        self.open_boxes = set([bid])
                    self.active_box_id = bid
                    self._build_portals(keep_row_key="box:" + bid)
                    self._clear_middle_and_detail(cur_row.get("pname") or "")
                else:
                    nxt_idx = self["portal_list"].getSelectedIndex() + 1
                    rows = self["portal_list"].raw_items()
                    if 0 <= nxt_idx < len(rows) and rows[nxt_idx].get("is_sub"):
                        self["portal_list"].moveToIndex(nxt_idx)
                        self._open_portal_row(nxt_idx)
                return
            if self.entries:
                self._set_focus_col(1)
                self._schedule_detail()
            return
        cur = self["item_list"].current_raw()
        it = cur.get("it") if cur else None
        if not it or it.get("is_header"):
            return
        if it.get("is_back"):
            self.press_back()
            return

        # Generischer Ordner / IPTV / HDD Movieplayer / Mediathek-Suche
        fk = it.get("folder_kind")
        if fk == "iptv_series" and it.get("iptv_ch"):
            self._open_iptv_personal_series(it)
            return
        if it.get("mc_kind") in ("iptv_vod", "iptv_live") and it.get("iptv_ch"):
            self._play_iptv_personal_item(it)
            return
        if it.get("mc_kind") == "yt_video" and it.get("yt_raw"):
            self._play_yt_personal_item(it)
            return
        if fk == "yt_action":
            self._run_yt_action(it.get("folder_arg"))
            return
        if fk == "mp_action":
            self._run_mp_action(it.get("folder_arg"))
            return
        if fk == "iptv_action":
            self._run_iptv_action(it.get("folder_arg"))
            return
        if fk == "open_movies":
            self.nav_stack.append((self["col2_title"].getText(), self.entries, self["item_list"].getSelectedIndex()))
            self._reload_hdd_movies()
            return
        if fk == "hdd_browse":
            self._open_hdd_folder_browser(it.get("folder_arg"))
            return
        if it.get("mc_kind") == "hdd_movie":
            self._play_hdd_movie(it)
            return
        if fk == "search":
            self._prompt_portal_search(it.get("folder_arg"), it.get("cat_name") or "Mediathek")
            return
        if fk or it.get("nk_cat_id") is not None:
            self._push_and_load(
                it.get("name") or "Ordner",
                lambda item=it: portale.load_folder(item),
            )
            return

        # Bereits aufgelöste Stream-URL vorhanden (außer dynamisch zu erneuernde Live-Quellen)
        if it.get("url") and not it.get("needs_resolve"):
            self._play_item(it)
            return

        # Dynamisch auflösen (ARD / ARTE / Pluto / Twitch / Redirect)
        prev_col2 = self["col2_title"].getText()
        self["col2_title"].setText("Löse Stream auf …")
        my_seq = self._load_seq

        def worker():
            try:
                if it.get("needs_resolve"):
                    u = fast_portale.resolve_live_stream(it)
                    sub = None
                elif it.get("portal") == "arte_home":
                    u = portale.resolve_arte_stream(it)
                    sub = None
                elif it.get("portal") == "ard_home":
                    sub, u = portale.resolve_ard_item(it)
                else:
                    sub, u = None, ""
                err = None
            except Exception as e:
                sub, u, err = None, "", str(e)

            def done():
                if my_seq != self._load_seq or mc_store.is_in_standby():
                    return
                if err or (not u and not sub):
                    self["col2_title"].setText(prev_col2)
                    self.session.open(MessageBox, "Stream konnte nicht aufgelöst werden.\n%s" % mc_store.u8(err or ""), MessageBox.TYPE_ERROR, timeout=3)
                    return
                if sub:
                    self.nav_stack.append((prev_col2, self.entries, self["item_list"].getSelectedIndex()))
                    back_it = {"name": "... Zurück", "is_back": True, "portal": it.get("portal")}
                    self.entries = [back_it] + sub
                    self["col2_title"].setText(mc_store.u8(it.get("name") or "Beiträge"))
                    self._refresh_item_rows(keep_idx=1 if sub else 0)
                    self._schedule_detail()
                elif u:
                    self["col2_title"].setText(prev_col2)
                    play_it = dict(it)
                    play_it["url"] = u
                    self._play_item(play_it)

            run_ui(done)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _push_and_load(self, title, loader_fn):
        self.nav_stack.append((self["col2_title"].getText(), self.entries, self["item_list"].getSelectedIndex()))
        self._load_seq += 1
        my_seq = self._load_seq
        self["col2_title"].setText("Lade %s …" % mc_store.u8(title))

        def worker():
            try:
                res = loader_fn()
                err = None
            except Exception as e:
                res, err = [], str(e)

            def done():
                if my_seq != self._load_seq or mc_store.is_in_standby():
                    return
                if err:
                    self.press_back()
                    self.session.open(MessageBox, "Ladefehler: %s" % mc_store.u8(err), MessageBox.TYPE_ERROR, timeout=3)
                    return
                back_it = {"name": "... Zurück", "is_back": True}
                self.entries = [back_it] + res
                cnt_r = len([x for x in res if not x.get("is_header")])
                self["col2_title"].setText("%s (%d)" % (mc_store.u8(title), cnt_r if cnt_r else len(res)))
                kp = 1 if res else 0
                while kp < len(self.entries) and self.entries[kp].get("is_header"):
                    kp += 1
                if kp >= len(self.entries):
                    kp = 1 if res else 0
                self._refresh_item_rows(keep_idx=kp)
                self._schedule_detail()

            run_ui(done)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _play_item(self, it):
        def _launch(rsec):
            self.session.openWithCallback(
                self._after_play,
                LineaMCPlayerScreen,
                it,
                lambda: run_ui(self._refresh_item_rows),
                resume_sec=rsec,
            )

        ask_resume_and_play(self.session, it, _launch)

    def _reload_personal_if_active(self, *_args):
        self._build_portals()
        if self.current_portal_id in ("fav", "recent") and not self.nav_stack:
            cur_idx = self["item_list"].getSelectedIndex()
            loaded = portale.load_portal(self.current_portal_id)
            self.entries = loaded
            cnt = len([x for x in loaded if not x.get("is_header") and not x.get("no_fav")])
            pname = "Favoriten" if self.current_portal_id == "fav" else "Zuletzt gesehen"
            self["col2_title"].setText("%s (%d)" % (pname, cnt))
            keep_pos = min(max(0, cur_idx), max(0, len(loaded) - 1)) if loaded else 0
            while keep_pos < len(loaded) and loaded[keep_pos].get("is_header"):
                keep_pos += 1
            if keep_pos >= len(loaded):
                keep_pos = max(0, len(loaded) - 1)
                while keep_pos > 0 and loaded[keep_pos].get("is_header"):
                    keep_pos -= 1
            self._refresh_item_rows(keep_idx=keep_pos)
            self._schedule_detail()
        else:
            self._refresh_item_rows()
            self._schedule_detail()

    def _ensure_single_iptv_connection(self):
        """Beendet vor jedem IPTV-Start garantiert alle laufenden HTTP/Puffer-Verbindungen."""
        try:
            self.session.nav.stopService()
        except Exception:
            pass
        _stop_all_dmc_streams()

    def _open_iptv_personal_series(self, it):
        srv = it.get("iptv_srv") or iptv_speicher.server_active()
        ch = it.get("iptv_ch")
        if not srv or not ch:
            return
        self._ensure_single_iptv_connection()
        mb = int(iptv_speicher.get_settings().get("buffer_mb", 4))
        self.session.openWithCallback(
            self._reload_personal_if_active,
            iptv_plugin.LineaSeriesScreen,
            srv,
            ch,
            mb,
            self._reload_personal_if_active,
        )

    def _play_iptv_personal_item(self, it):
        srv = it.get("iptv_srv") or iptv_speicher.server_active()
        ch = it.get("iptv_ch")
        if not srv or not ch or not ch.get("url"):
            return
        self._ensure_single_iptv_connection()
        mb = int(iptv_speicher.get_settings().get("buffer_mb", 4))
        if it.get("mc_kind") == "iptv_live":
            sid = iptv_speicher.server_id(srv)
            play_list = [
                x["iptv_ch"] for x in (self.entries or [])
                if x.get("mc_kind") == "iptv_live"
                and x.get("iptv_ch")
                and iptv_speicher.server_id(x.get("iptv_srv")) == sid
            ]
            play_idx = 0
            ck = iptv_speicher.item_key(ch)
            for idx_c, cand_c in enumerate(play_list):
                if iptv_speicher.item_key(cand_c) == ck:
                    play_idx = idx_c
                    break
            if not play_list:
                play_list = [ch]
            self.session.openWithCallback(
                self._reload_personal_if_active,
                iptv_plugin.LineaPlayerScreen,
                play_list,
                play_idx,
                srv,
                mb,
                lambda: run_ui(self._refresh_item_rows),
                resume_sec=0,
            )
            return

        def _launch_vod(rsec):
            self._ensure_single_iptv_connection()
            self.session.openWithCallback(
                self._reload_personal_if_active,
                iptv_plugin.LineaPlayerScreen,
                [ch],
                0,
                srv,
                mb,
                lambda: run_ui(self._refresh_item_rows),
                resume_sec=rsec,
            )

        iptv_plugin.ask_resume_and_play(self.session, ch, _launch_vod)

    def _play_yt_personal_item(self, it):
        yraw = it.get("yt_raw")
        if not yraw or not yraw.get("videoId"):
            return
        self._ensure_single_iptv_connection()

        def _launch_yt(rsec):
            self.session.openWithCallback(
                self._reload_personal_if_active,
                yt_plugin.DMCYTPlayerScreen,
                yraw,
                lambda: run_ui(self._refresh_item_rows),
                resume_sec=rsec,
            )

        yt_plugin.ask_resume_and_play(self.session, yraw, _launch_yt)

    def _after_play(self, *_args):
        self._reload_personal_if_active()

    def press_back(self):
        if self._is_movies_view() and iptv_aufnahmen.is_nondefault_browse_dir():
            iptv_aufnahmen.reset_browse_dir()
            self._logo_url = ""
            _set_widget_pixmap(self["logo"], None)
            self._reload_hdd_movies()
            return
        if self.nav_stack:
            iptv_aufnahmen.reset_browse_dir()
            prev_title, prev_items, prev_idx = self.nav_stack.pop()
            self.entries = prev_items
            self["col2_title"].setText(prev_title)
            self._update_top_status()
            self._refresh_item_rows(keep_idx=prev_idx)
            self._schedule_detail()
            return
        self.press_exit()

    def press_exit(self):
        if self.focus_col == 1:
            if self._is_movies_view() and iptv_aufnahmen.is_nondefault_browse_dir():
                iptv_aufnahmen.reset_browse_dir()
                self._logo_url = ""
                _set_widget_pixmap(self["logo"], None)
                self._reload_hdd_movies()
                return
            if self.nav_stack:
                self.press_back()
                return
            self._set_focus_col(0)
            return
        iptv_aufnahmen.reset_browse_dir()
        self.close()

    def press_download(self):
        if self.focus_col == 0:
            self.cycle_sidebar_mode()
            return
        cur = self["item_list"].current_raw()
        it = cur.get("it") if cur else None
        if not it or it.get("is_header") or it.get("is_folder") or it.get("is_back"):
            return
        if it.get("mc_kind") == "yt_video" and it.get("yt_raw") and not it.get("is_live"):
            job, st = yt_api.start_download(it["yt_raw"], on_done=self._tick_clock)
            self._tick_clock()
            if st == "started" and job:
                self.session.open(MessageBox, "MP4-Download gestartet:\n%s" % mc_store.u8(job["path"]), MessageBox.TYPE_INFO, timeout=2)
            else:
                self.session.open(MessageBox, "Download läuft bereits.", MessageBox.TYPE_INFO, timeout=2)
            return
        if not it.get("url") or (it.get("url") or "").startswith("/"):
            return
        if ".m3u8" in it["url"].lower() or it.get("is_live"):
            self.session.open(MessageBox, "Direkter Download wird bei MP4-Mediathek-Beiträgen & Netzkino unterstützt.", MessageBox.TYPE_INFO, timeout=2)
            return
        job, st = start_download(it, on_done=self._tick_clock)
        self._tick_clock()
        if st == "started" and job:
            self.session.open(MessageBox, "Download gestartet:\n%s" % mc_store.u8(job["path"]), MessageBox.TYPE_INFO, timeout=2)
        else:
            self.session.open(MessageBox, "Download läuft bereits.", MessageBox.TYPE_INFO, timeout=2)

    def press_blue(self):
        cur = self["item_list"].current_raw()
        it = cur.get("it") if cur else None
        if not it or it.get("is_header") or it.get("is_back"):
            return
        if it.get("mc_kind") == "hdd_movie":
            an = iptv_speicher.toggle_seen(iptv_speicher.watch_key(it))
            self._refresh_item_rows()
            self._load_detail()
            self.session.open(MessageBox, "Als gesehen markiert." if an else "Gesehen-Markierung entfernt.", MessageBox.TYPE_INFO, timeout=2)
            return
        if it.get("no_fav"):
            return
        if it.get("iptv_srv") and it.get("iptv_ch"):
            on = iptv_speicher.toggle_fav(it["iptv_srv"], it["iptv_ch"])
        elif it.get("mc_kind") == "yt_video" and it.get("yt_raw"):
            on = yt_store.toggle_fav(it["yt_raw"])
        else:
            on = mc_store.toggle_fav(it)
        self._reload_personal_if_active()
        self.session.open(MessageBox, "Zu Favoriten hinzugefügt." if on else "Aus Favoriten entfernt.", MessageBox.TYPE_INFO, timeout=2)

    def open_info(self):
        if self.focus_col == 0:
            self.open_cat_filter()
            return
        cur = self["item_list"].current_raw()
        it = cur.get("it") if cur else None
        if not it or it.get("is_header") or it.get("is_back"):
            return
        if it.get("folder_kind") == "hdd_browse":
            self._hdd_enrich_all()
            return
        if it.get("mc_kind") == "hdd_movie":
            self._open_hdd_meta_menu(it)
            return
        self.session.open(LineaMCDetailScreen, it, on_dl_cb=self._tick_clock, on_fav_cb=self._reload_personal_if_active)

    def _is_movies_view(self):
        return (self.current_portal_id == "cat:movies") or any(
            x.get("mc_kind") == "hdd_movie" or x.get("folder_kind") == "hdd_browse"
            for x in (self.entries or [])
        )

    def open_cat_filter(self, after_cb=None):
        def _after_cats(saved=False):
            if saved:
                prev_pid = self.current_portal_id
                self._build_portals()
                rows = self["portal_list"].raw_items()
                if prev_pid in set(mc_store.hidden_cats()):
                    idx = 0
                    for i, r in enumerate(rows):
                        if not r.get("is_header") and r.get("pid"):
                            idx = i
                            break
                    if self["portal_list"].instance is not None:
                        self["portal_list"].moveToIndex(idx)
                    self._set_focus_col(0)
                    self._open_portal_row(idx)
                elif not self.nav_stack:
                    self._open_portal_row(self["portal_list"].getSelectedIndex())
            if after_cb:
                after_cb()

        self.session.openWithCallback(_after_cats, DMCCatFilterScreen, portale.get_filterable_entries())

    def open_menu(self):
        cur = self["item_list"].current_raw()
        it = cur.get("it") if cur else None
        in_movies = self._is_movies_view()
        sel_movie = it if (in_movies and it and it.get("mc_kind") == "hdd_movie") else None
        self.session.open(DMCSettingsScreen, main_scr=self, sel_movie=sel_movie, in_movies=in_movies)

    def open_movie_tools_menu(self, sel_movie=None):
        opts = []
        if sel_movie:
            m_name = mc_store.u8(sel_movie.get("name") or os.path.basename(sel_movie.get("url") or "Film"))
            opts.append(("Film in Papierkorb verschieben: %s" % m_name, "mv_trash"))
            opts.append(("Film endgültig löschen: %s" % m_name, "mv_delete"))
            opts.append(("Cover & Beschreibung laden: %s" % m_name, "mv_enrich_one"))
            opts.append(("Cover & Beschreibung mit Titel-Suche laden", "mv_enrich_custom"))

        opts.append(("Fehlende Cover & Beschreibungen (alle) laden", "mv_enrich_all"))
        _td, _mcnt, tfiles, tmb = iptv_aufnahmen.trash_info()
        if tfiles > 0:
            t_lbl = ("%.1f GB" % (tmb / 1024.0)) if tmb >= 1024.0 else ("%.0f MB" % tmb)
            opts.append(("Papierkorb leeren (%d Dateien · %s)" % (tfiles, t_lbl), "mv_empty_trash"))
        else:
            opts.append(("Papierkorb leeren (leer)", "mv_empty_trash"))
        opts.append(("Ordner wechseln (%s)" % mc_store.u8(iptv_aufnahmen.get_browse_dir()), "mv_folder"))

        def _on_pick(sel):
            if not sel:
                return
            act = sel[1]
            if act == "mv_trash" and sel_movie:
                self._trash_hdd_movie(sel_movie)
            elif act == "mv_delete" and sel_movie:
                self._delete_hdd_movie(sel_movie)
            elif act == "mv_enrich_one" and sel_movie:
                self._hdd_enrich_one(sel_movie)
            elif act == "mv_enrich_custom" and sel_movie:
                self._prompt_hdd_enrich(sel_movie)
            elif act == "mv_enrich_all":
                self._hdd_enrich_all()
            elif act == "mv_empty_trash":
                self._empty_hdd_trash()
            elif act == "mv_folder":
                self._open_hdd_folder_browser()

        self.session.openWithCallback(_on_pick, ChoiceBox, title="Movieplayer · Film-Verwaltung", list=opts)

    def _run_mp_action(self, act):
        br = portale._load_mp_bridge()
        if not br or not br.is_available():
            self.session.open(MessageBox, "Bitte erst das MediaPortal installieren!", MessageBox.TYPE_INFO, timeout=4)
            return
        try:
            br.launch(self.session, act or "open")
        except Exception as e:
            self.session.open(MessageBox, "MediaPortal konnte nicht gestartet werden:\n%s" % mc_store.u8(str(e)), MessageBox.TYPE_ERROR, timeout=4)

    # ---------------- YouTube, IPTV & HDD Movieplayer Integration ----------------
    def _run_yt_action(self, act):
        self._ensure_single_iptv_connection()

        def _after_yt(*_args):
            self._build_portals()
            if any(x.get("folder_kind") == "yt_action" for x in (self.entries or [])):
                has_back = bool(self.nav_stack)
                items = portale.load_youtube_menu()
                self.entries = ([{"name": "... Zurück", "is_back": True}] + items) if has_back else items
                self._refresh_item_rows(keep_idx=self["item_list"].getSelectedIndex())
                self._schedule_detail()
            elif self.current_portal_id in ("fav", "recent") and not self.nav_stack:
                self._reload_personal_if_active()
            self._tick_clock()

        sc = None if (not act or act == "open_all") else act
        self.session.openWithCallback(_after_yt, yt_plugin.DMCYTMainScreen, start_cat=sc)

    def _run_iptv_action(self, act):
        if act in ("open_all", "open_live", "open_vod", "open_series"):
            self._ensure_single_iptv_connection()

        def _after_iptv(*_args):
            self._build_portals()
            if any(x.get("folder_kind") == "iptv_action" for x in (self.entries or [])):
                has_back = bool(self.nav_stack)
                items = portale.load_iptv_menu()
                self.entries = ([{"name": "... Zurück", "is_back": True}] + items) if has_back else items
                self._refresh_item_rows(keep_idx=self["item_list"].getSelectedIndex())
                self._schedule_detail()
            elif self.current_portal_id in ("fav", "recent") and not self.nav_stack:
                self._reload_personal_if_active()

        if act == "open_all":
            self.session.openWithCallback(_after_iptv, iptv_plugin.LineaMainScreen)
        elif act == "open_live":
            self.session.openWithCallback(_after_iptv, iptv_plugin.LineaMainScreen, start_mode="live")
        elif act == "open_vod":
            self.session.openWithCallback(_after_iptv, iptv_plugin.LineaMainScreen, start_mode="vod")
        elif act == "open_series":
            self.session.openWithCallback(_after_iptv, iptv_plugin.LineaMainScreen, start_mode="series")
        elif act == "servers":
            self.session.open(iptv_plugin.LineaServerScreen, _after_iptv)
        elif act == "timers":
            self.session.open(iptv_plugin.LineaTimerManagerScreen)
        elif act == "settings":
            self.open_menu()

    def _reload_hdd_movies(self, keep_idx=None):
        loaded = portale.load_hdd_movies()
        has_back = bool(self.nav_stack)
        if has_back:
            loaded = [{"name": "... Zurück", "is_back": True}] + loaded
        self.entries = loaded
        self._update_top_status()
        m_cnt = len([x for x in loaded if x.get("mc_kind") == "hdd_movie"])
        self["col2_title"].setText("Movieplayer · %s (%d)" % (mc_store.u8(iptv_aufnahmen.get_browse_dir()), m_cnt))
        if keep_idx is None:
            off = 1 if has_back else 0
            keep_idx = (off + 1) if m_cnt > 0 else off
        self._refresh_item_rows(keep_idx=keep_idx)
        self._schedule_detail()

    def _open_hdd_folder_browser(self, cur_dir=None):
        base = mc_store.u8(cur_dir or iptv_aufnahmen.get_browse_dir())
        norm = base.rstrip("/") or "/"
        start = os.path.dirname(norm) or "/"
        if not os.path.isdir(start):
            start = base

        def on_picked(new_dir):
            if not new_dir:
                return
            iptv_aufnahmen.set_browse_dir(new_dir)
            self._reload_hdd_movies()

        self.session.open(iptv_plugin.LineaFolderScreen, start_dir=start, on_pick_cb=on_picked, allow_default=True)

    def _play_hdd_movie(self, it):
        movies = [x for x in self.entries if x.get("mc_kind") == "hdd_movie"]
        idx = 0
        for i, m in enumerate(movies):
            if m.get("url") == it.get("url"):
                idx = i
                break
        srv = iptv_speicher.server_active()
        mb = int(iptv_speicher.get_settings().get("buffer_mb", 4))
        movie_dir = os.path.dirname(mc_store.to_unicode(it.get("url") or ""))
        was_nondefault = iptv_aufnahmen.is_nondefault_browse_dir() or iptv_aufnahmen.is_nondefault_browse_dir(movie_dir)

        def _after_hdd_play(*_args):
            if was_nondefault or iptv_aufnahmen.is_nondefault_browse_dir():
                iptv_aufnahmen.reset_browse_dir()
                self._logo_url = ""
                _set_widget_pixmap(self["logo"], None)
                self._build_portals()
                self._reload_hdd_movies()
                return
            self._after_play()

        live_cb = None if was_nondefault else (lambda: run_ui(self._refresh_item_rows))

        def _launch(rsec):
            self.session.openWithCallback(
                _after_hdd_play,
                iptv_plugin.LineaPlayerScreen,
                movies,
                idx,
                srv,
                mb,
                live_cb,
                resume_sec=rsec,
            )

        iptv_plugin.ask_resume_and_play(self.session, it, _launch)

    def _prompt_hdd_enrich(self, ch):
        q_def, _yr = iptv_aufnahmen.clean_movie_query(ch.get("name") or "")

        def on_kb(txt):
            if txt is not None and txt.strip():
                self._hdd_enrich_one(ch, custom_title=txt.strip())

        self.session.openWithCallback(on_kb, VirtualKeyBoard, title=iptv_i18n.T("meta_prompt_title"), text=mc_store.u8(q_def))

    def _trash_hdd_movie(self, ch):
        nm = mc_store.u8(ch.get("name") or os.path.basename(ch.get("url") or ""))

        def on_conf(ok):
            if not ok:
                return
            if iptv_aufnahmen.move_to_trash(ch):
                self._reload_hdd_movies(keep_idx=self["item_list"].getSelectedIndex())
                self.session.open(MessageBox, "In den Papierkorb verschoben:\n%s" % nm, MessageBox.TYPE_INFO, timeout=2)
            else:
                self.session.open(MessageBox, "Fehler beim Verschieben in den Papierkorb:\n%s" % nm, MessageBox.TYPE_ERROR, timeout=3)

        self.session.openWithCallback(on_conf, MessageBox, "Film in den Papierkorb verschieben?\n\n%s" % nm, MessageBox.TYPE_YESNO)

    def _delete_hdd_movie(self, ch):
        nm = mc_store.u8(ch.get("name") or os.path.basename(ch.get("url") or ""))

        def on_conf(ok):
            if not ok:
                return
            if iptv_aufnahmen.delete_local_movie(ch):
                self._reload_hdd_movies(keep_idx=self["item_list"].getSelectedIndex())
                self.session.open(MessageBox, iptv_i18n.T("rec_deleted") % nm, MessageBox.TYPE_INFO, timeout=2)
            else:
                self.session.open(MessageBox, iptv_i18n.T("rec_delete_err") % nm, MessageBox.TYPE_ERROR, timeout=3)

        self.session.openWithCallback(on_conf, MessageBox, iptv_i18n.T("rec_delete_confirm") % nm, MessageBox.TYPE_YESNO)

    def _empty_hdd_trash(self):
        tdir, mcnt, fcnt, tmb = iptv_aufnahmen.trash_info()
        if fcnt <= 0:
            self.session.open(MessageBox, "Der Papierkorb ist bereits leer:\n%s" % mc_store.u8(tdir), MessageBox.TYPE_INFO, timeout=2)
            return
        sz_txt = ("%.1f GB" % (tmb / 1024.0)) if tmb >= 1024.0 else ("%.0f MB" % tmb)

        def on_conf(ok):
            if not ok:
                return
            rem, freed_mb = iptv_aufnahmen.empty_trash()
            f_txt = ("%.1f GB" % (freed_mb / 1024.0)) if freed_mb >= 1024.0 else ("%.0f MB" % freed_mb)
            self._reload_hdd_movies(keep_idx=self["item_list"].getSelectedIndex())
            self.session.open(MessageBox, "Papierkorb geleert!\n%d Dateien gelöscht (%s frei)." % (rem, f_txt), MessageBox.TYPE_INFO, timeout=3)

        self.session.openWithCallback(
            on_conf,
            MessageBox,
            "Papierkorb jetzt endgültig leeren?\n\nOrdner: %s\nFilme: %d  ·  Dateien gesamt: %d (%s)" % (mc_store.u8(tdir), mcnt, fcnt, sz_txt),
            MessageBox.TYPE_YESNO,
        )

    def _open_hdd_meta_menu(self, ch):
        _td, _mc, fcnt, _tmb = iptv_aufnahmen.trash_info()
        opts = [
            (iptv_i18n.T("meta_fetch_one"), "one"),
            (iptv_i18n.T("meta_fetch_custom"), "custom"),
            (iptv_i18n.T("meta_fetch_all"), "all"),
            (iptv_i18n.T("meta_show_info"), "info"),
            ("In Papierkorb verschieben", "trash"),
            (iptv_i18n.T("act_rec_delete"), "delete"),
            ("Papierkorb leeren (%d)" % fcnt, "empty_trash"),
        ]

        def on_pick(sel):
            if not sel:
                return
            act = sel[1]
            if act == "one":
                self._hdd_enrich_one(ch)
            elif act == "custom":
                self._prompt_hdd_enrich(ch)
            elif act == "all":
                self._hdd_enrich_all()
            elif act == "info":
                self.session.open(iptv_plugin.LineaEventInfoScreen, ch, iptv_speicher.server_active(), [])
            elif act == "trash":
                self._trash_hdd_movie(ch)
            elif act == "delete":
                self._delete_hdd_movie(ch)
            elif act == "empty_trash":
                self._empty_hdd_trash()

        self.session.openWithCallback(on_pick, ChoiceBox, title=iptv_i18n.T("meta_menu_title") % mc_store.u8(ch.get("name") or ""), list=opts)

    def _hdd_enrich_one(self, ch, custom_title=None):
        q_show = custom_title or (iptv_aufnahmen.clean_movie_query(ch.get("name") or "")[0])
        self["det_desc"].setText(iptv_i18n.T("meta_fetching") % mc_store.u8(q_show))

        def worker():
            ok, gp, gd, q_used = iptv_aufnahmen.enrich_local_movie(ch, custom_query=custom_title, srv=iptv_speicher.server_active(), all_cats=[], force=True)

            def done():
                self._logo_url = ""
                self._reload_hdd_movies(keep_idx=self["item_list"].getSelectedIndex())
                if ok:
                    msg = iptv_i18n.T("meta_done_one") % (mc_store.u8(q_used), "Ja" if gp else "Nein", "Ja" if gd else "Nein")
                else:
                    msg = iptv_i18n.T("meta_none_found") % mc_store.u8(q_used)
                self.session.open(MessageBox, msg, MessageBox.TYPE_INFO, timeout=3)

            run_ui(done)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _hdd_enrich_all(self):
        self["det_desc"].setText("Lade fehlende Poster & Beschreibungen …")

        def on_prog(idx, total, nm):
            run_ui(lambda: self["det_desc"].setText("Lade (%d/%d): %s" % (idx, total, mc_store.u8(nm))))

        def worker():
            updated, total = iptv_aufnahmen.enrich_missing_local_movies(srv=iptv_speicher.server_active(), all_cats=[], progress_cb=on_prog)

            def done():
                self._logo_url = ""
                self._reload_hdd_movies(keep_idx=self["item_list"].getSelectedIndex())
                msg = iptv_i18n.T("meta_all_present") if total == 0 else (iptv_i18n.T("meta_done_all") % (updated, total))
                self.session.open(MessageBox, msg, MessageBox.TYPE_INFO, timeout=3)

            run_ui(done)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _prompt_portal_search(self, target_arg, title_hint="Mediathek"):
        def on_q(q):
            if not q or not q.strip():
                return
            q_s = mc_store.u8(q.strip())
            self._push_and_load(
                "Suche „%s“" % q_s,
                lambda: portale.search_portal(target_arg, q_s),
            )

        self.session.openWithCallback(
            on_q,
            VirtualKeyBoard,
            title="%s:" % mc_store.u8(title_hint),
            text="",
        )

    def open_search(self):
        def on_q(q):
            if not q or not q.strip():
                return
            q_s = mc_store.u8(q.strip())
            self.nav_stack = []
            self._load_seq += 1
            my_seq = self._load_seq
            self._set_portal_badge("Suche: %s" % q_s)
            self["col2_title"].setText("Durchsuche Mediatheken & Netzkino …")

            def worker():
                try:
                    res = portale.search_all(q_s)
                    err = None
                except Exception as e:
                    res, err = [], str(e)

                def done():
                    if my_seq != self._load_seq:
                        return
                    if err:
                        self["col2_title"].setText("Suchfehler")
                        return
                    self.entries = res
                    self["col2_title"].setText("Suche „%s“ (%d)" % (q_s, len(res)))
                    self._refresh_item_rows(keep_idx=0)
                    self._set_focus_col(1 if res else 0)
                    self._schedule_detail()
                    if not res:
                        self.session.open(MessageBox, "Keine Treffer für „%s“." % q_s, MessageBox.TYPE_INFO, timeout=2)

                run_ui(done)

            t = threading.Thread(target=worker)
            t.daemon = True
            t.start()

        self.session.openWithCallback(on_q, VirtualKeyBoard, title="Mediatheken & Netzkino durchsuchen:", text="")


_BOOT_TIMER = None
_BOOT_CONN = None
_BOOT_DONE = False
_BOOT_TRIES = 0


def main(session, **kwargs):
    session.open(LineaMCMainScreen)


def sessionstart(reason, **kwargs):
    global _BOOT_TIMER, _BOOT_CONN, _BOOT_DONE, _BOOT_TRIES
    mc_store.ensure_standby_hook()
    if reason == 0 and not _BOOT_DONE and "session" in kwargs:
        _BOOT_DONE = True
        sess = kwargs["session"]
        try:
            boot_on = bool(mc_store.get_dmc_settings().get("boot_open"))
        except Exception:
            boot_on = False
        if boot_on and not mc_store.was_timer_wakeup():
            _BOOT_TRIES = 0

            def _try_open():
                global _BOOT_TRIES
                if mc_store.was_timer_wakeup() or mc_store.is_in_standby():
                    return
                _BOOT_TRIES += 1
                try:
                    from Screens.InfoBar import InfoBar
                    if InfoBar.instance is None and _BOOT_TRIES < 15:
                        _BOOT_TIMER.start(1000, True)
                        return
                except Exception:
                    pass
                try:
                    sess.open(LineaMCMainScreen)
                except Exception:
                    pass

            _BOOT_TIMER = make_timer()
            _BOOT_CONN = connect_timer(_BOOT_TIMER, _try_open)
            _BOOT_TIMER.start(2500, True)


def autostart(reason, **kwargs):
    if reason == 0:
        iptv_aufnahmen.ensure_scheduler_started()
        def _bg_housekeeping():
            try:
                mc_store.migrate_bluepanel_entry()
                mc_store.cleanup_legacy_caches()
                mc_store.prune_tmp_caches()
            except Exception:
                pass
        th = threading.Thread(target=_bg_housekeeping)
        th.daemon = True
        th.start()
    elif reason == 1:
        iptv_aufnahmen.shutdown_all()
        yt_api.PROXY.stop_active_streams()


def Plugins(**kwargs):
    where_ui = [PluginDescriptor.WHERE_PLUGINMENU]
    try:
        if mc_store.get_dmc_settings().get("ext_menu", True):
            where_ui.append(PluginDescriptor.WHERE_EXTENSIONSMENU)
    except Exception:
        where_ui.append(PluginDescriptor.WHERE_EXTENSIONSMENU)
    return [
        PluginDescriptor(
            where=PluginDescriptor.WHERE_AUTOSTART,
            fnc=autostart,
            needsRestart=False,
        ),
        PluginDescriptor(
            where=PluginDescriptor.WHERE_SESSIONSTART,
            fnc=sessionstart,
            needsRestart=False,
        ),
        PluginDescriptor(
            name=mc_store.u8(mc_store.DMC_PLUGIN_NAME),
            description="DreamMultiMediaCenter · TV, Musik, Social Media & Plugins",
            where=where_ui,
            icon="plugin.png",
            fnc=main,
        ),
    ]
