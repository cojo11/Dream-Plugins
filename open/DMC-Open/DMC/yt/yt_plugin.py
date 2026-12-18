# -*- coding: utf-8 -*-
"""
DMC YouTube – Eigenständiges DreamOS 2.5 / 2.6 Test-Plugin im Shadow-WQHD-Design.
Nutzt InnerTube-API + lokalen 512-KB-Range-Proxy + FFmpeg-MPEGTS-Muxer (1080p/720p H.264 + AAC).
"""
from __future__ import division
import os
import re
import threading
import time

from enigma import (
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
from Components.ServiceEventTracker import InfoBarBase, ServiceEventTracker
from Plugins.Plugin import PluginDescriptor
from Screens.InfoBarGenerics import (
    InfoBarAudioSelection,
    InfoBarNotifications,
    InfoBarSubtitleSupport,
)
from Screens.ChoiceBox import ChoiceBox
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Screens.VirtualKeyBoard import VirtualKeyBoard
from Tools.BoundFunction import boundFunction

try:
    from twisted.internet import reactor
except Exception:
    reactor = None

from .. import mc_store
from . import yt_api, yt_skin, yt_store

mc_store.register_stop_streams_cb(yt_api.PROXY.stop_active_streams)


def run_ui(fn, *args, **kwargs):
    if reactor is not None:
        reactor.callFromThread(fn, *args, **kwargs)
    else:
        fn(*args, **kwargs)


def make_timer():
    return eTimer()


def best_open_service_id():
    try:
        from .. import plugin as dmc_main
        return dmc_main.best_open_service_id()
    except Exception:
        pass
    if os.path.exists("/usr/bin/exteplayer3") and os.path.exists("/usr/lib/enigma2/python/Plugins/SystemPlugins/ServiceApp"):
        return 5002
    return 4097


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

class YTList(MenuList):
    def __init__(self, width, row_h, font_big=22, font_small=17):
        MenuList.__init__(self, [], enableWrapAround=False, content=eListboxPythonMultiContent)
        self._w = int(width)
        self._row_h = int(row_h)
        self._raw = []
        self._focused = False
        self._active_idx = -1
        self._last_sel = 0
        self.l.setFont(0, gFont("Regular", yt_skin.sf(font_big)))
        self.l.setFont(1, gFont("Regular", yt_skin.sf(font_small)))
        self.l.setItemHeight(self._row_h)
        self.onSelectionChanged.append(self._on_sel_change)

    def _on_sel_change(self):
        new_idx = self.getSelectedIndex()
        old_idx = self._last_sel
        self._last_sel = new_idx
        # 4.13: auch ohne Fokus neu zeichnen, sonst bleibt der Balken stehen
        if 0 <= old_idx < len(self._raw) and 0 <= new_idx < len(self._raw):
            self._update_entry(old_idx)
            self._update_entry(new_idx)

    def _update_entry(self, idx):
        if 0 <= idx < len(self._raw):
            self.l.invalidateEntry(idx)

    def set_items(self, items, keep_index=0):
        self._raw = list(items or [])
        self._last_sel = max(0, min(len(self._raw) - 1, int(keep_index))) if self._raw else 0
        built = [
            yt_skin.make_row_entry(
                it,
                it.get("label", ""),
                self._w,
                self._row_h,
                is_header=bool(it.get("is_header")),
                active=(i == self._active_idx),
                focused=(self._focused and i == self._last_sel),
                icon_name=it.get("icon_name", "") if isinstance(it, dict) else "",
            )
            for i, it in enumerate(self._raw)
        ]
        self.l.setList(built)
        if self._raw and self.instance is not None:
            self.moveToIndex(self._last_sel)

    def set_focused(self, focused):
        self._focused = bool(focused)
        self._refresh_visuals()
        # 4.13: Slider mitziehen, sonst steht der Scrollbalken oben fest
        if self._raw:
            self._last_sel = max(0, min(len(self._raw) - 1, self.getSelectedIndex()))
            if self.instance is not None:
                self.moveToIndex(self._last_sel)
            self.l.invalidate()

    def set_active_index(self, idx):
        self._active_idx = idx
        self._refresh_visuals()

    def _refresh_visuals(self):
        if not self._raw:
            return
        self._last_sel = max(0, min(len(self._raw) - 1, self.getSelectedIndex()))
        self.set_items(self._raw, keep_index=self._last_sel)

    def current_raw(self):
        idx = self.getSelectedIndex()
        if 0 <= idx < len(self._raw):
            return self._raw[idx]
        return None

    def raw_items(self):
        return self._raw


# ================================================================ Resume-Abfrage
def ask_resume_and_play(session, item, start_fn):
    if not item or item.get("is_live"):
        start_fn(0)
        return
    rsec = yt_store.get_resume(item)
    if rsec < 15:
        start_fn(0)
        return
    t_fmt = yt_store.u8(yt_store.fmt_sec(rsec))

    def on_ans(ans):
        start_fn(rsec if ans else 0)

    session.openWithCallback(
        on_ans,
        MessageBox,
        "Video bei %s fortsetzen?\n\nJa = Weiter ab %s   ·   Nein = Von Anfang" % (t_fmt, t_fmt),
        MessageBox.TYPE_YESNO,
    )


# ================================================================ YouTube Player (Infobar + Seek via FFmpeg-Proxy)
class DMCYTPlayerScreen(
    Screen,
    InfoBarBase,
    InfoBarAudioSelection,
    InfoBarSubtitleSupport,
    InfoBarNotifications,
):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)
    _OSD_WIDGETS = (
        "bar_top_bg", "ch_name", "bar_line", "bar_bg", "picon_bg", "player_logo",
        "sep1", "epg_now_time", "epg_now_title", "epg_now_rem", "prog_bg", "prog_fg",
        "epg_next_title", "sep2", "clock", "date_wday", "date_str", "sep3",
        "ch_res", "portal_info", "seek_hint", "dl_info",
    )

    def __init__(self, session, item, on_close_cb=None, resume_sec=0):
        self.skin = yt_skin.build_player_skin()
        Screen.__init__(self, session)

        self.item = dict(item or {})
        self.on_close_cb = on_close_cb
        self.prev_service = self.session.nav.getCurrentlyPlayingServiceReference()
        self.osd_visible = True
        self.is_paused = False
        self._show_locked = 0
        self._base_ss = max(0, int(resume_sec or 0))
        self._play_seq = 0
        self._stream_info = None
        self._last_pos = self._base_ss
        self._total_len = int(self.item.get("duration_s") or 0)
        self._logo_url = ""
        self._closing = False
        self._stopped_for_standby = False
        mc_store.register_active_player(self)

        for wname in self._OSD_WIDGETS:
            self[wname] = Pixmap() if wname == "player_logo" else Label("")

        self.hide_timer = make_timer()
        self._hide_conn = connect_timer(self.hide_timer, self._hide_osd)

        _hide_system_infobar()
        InfoBarBase.__init__(self, steal_current_service=True)
        InfoBarAudioSelection.__init__(self)
        InfoBarSubtitleSupport.__init__(self)
        InfoBarNotifications.__init__(self)

        self.picload = ePicLoad()
        self._pic_conn = connect_picload(self.picload, self._on_logo_decoded)

        self["actions"] = ActionMap(
            ["DMCPlayerActions", "OkCancelActions", "DirectionActions", "ColorActions", "MediaPlayerActions", "InfobarActions", "InfoActions", "InfobarEPGActions", "InfobarSeekActions", "InfobarAudioSelectionActions"],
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
                "audioSelection": self.audioSelection,
                "info": self.show_detail,
                "EPGPressed": self.show_detail,
            },
            -2,
        )
        self["num_actions"] = ActionMap(
            ["NumberActions"],
            {
                "1": boundFunction(self.seek_rel, -10),
                "3": boundFunction(self.seek_rel, 10),
                "4": boundFunction(self.seek_rel, -60),
                "6": boundFunction(self.seek_rel, 60),
                "7": boundFunction(self.seek_rel, -300),
                "9": boundFunction(self.seek_rel, 300),
            },
            -3,
        )

        self.__ev_tracker = ServiceEventTracker(
            screen=self,
            eventmap={
                iPlayableService.evStart: self._on_ev_start,
                iPlayableService.evUpdatedInfo: self._on_ev_info,
                iPlayableService.evVideoSizeChanged: self._on_video_size,
                iPlayableService.evEOF: self._on_eof,
            },
        )

        self.tick_timer = make_timer()
        self._tick_conn = connect_timer(self.tick_timer, self._tick)

        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._cleanup)

    def _on_ready(self):
        self.tick_timer.start(1000, False)
        self._resolve_and_play()

    def _resolve_and_play(self):
        it = self.item
        self["ch_name"].setText(yt_store.u8(it.get("name") or "YouTube"))
        self["epg_now_title"].setText("Löse YouTube-Stream auf …")
        self["epg_next_title"].setText(yt_store.u8(it.get("channel") or ""))
        self["portal_info"].setText(yt_store.u8(it.get("cat_name") or "YouTube"))
        self["ch_res"].setText("YouTube · Verbinde…")
        self["seek_hint"].setText("1/3 ±10s · 4/6 ±1m")
        self._update_dl_badge()
        self._load_logo(it.get("logo") or "")
        self.show_osd()

        def worker():
            try:
                max_h = int(mc_store.get_dmc_settings().get("yt_max_h") or 1080)
                res = yt_api.resolve_stream(self.item, max_h=max_h)
                err = None
            except Exception as e:
                res, err = None, str(e)

            def done():
                if self._closing or self.instance is None or mc_store.is_in_standby() or self._stopped_for_standby:
                    yt_api.PROXY.stop_active_streams()
                    return
                if err or not res:
                    self["epg_now_title"].setText("Fehler: %s" % yt_store.u8(err or "Unbekannt"))
                    self["ch_res"].setText("Fehler")
                    self.show_osd()
                    return
                self._stream_info = res
                if res.get("duration_s"):
                    self._total_len = int(res["duration_s"])
                if res.get("is_live"):
                    self.item["is_live"] = True
                    self._base_ss = 0
                self["epg_now_title"].setText(yt_store.u8(self.item.get("name") or ""))
                self["epg_next_title"].setText(yt_store.u8((self.item.get("plot") or "").replace("\n", " ")[:95]))
                self["ch_res"].setText("YT %s · Starte…" % yt_store.u8(res.get("quality") or "HD"))
                yt_store.remember_recent(self.item)
                self._start_proxy_stream(self._base_ss)

            run_ui(done)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _start_proxy_stream(self, start_sec):
        if not self._stream_info or self._closing:
            return
        self._base_ss = max(0, int(start_sec or 0))
        self._last_pos = self._base_ss
        self.is_paused = False
        self._play_seq += 1
        my_seq = self._play_seq
        self["ch_res"].setText("Puffere HLS …")
        self.show_osd()
        try:
            self.session.nav.stopService()
        except Exception:
            pass

        def worker():
            try:
                hls_u = yt_api.PROXY.prepare_hls(self._stream_info["token"], ss=self._base_ss)
                err = None
            except Exception as e:
                hls_u, err = "", str(e)
                if not self._closing and self._stream_info.get("mode") in ("hls_mux", "hls") and not self.item.get("is_live"):
                    try:
                        max_h = int(mc_store.get_dmc_settings().get("yt_max_h") or 1080)
                        alt = yt_api.resolve_stream(self.item, max_h=max_h, skip_visionos=True)
                        if alt and alt.get("token"):
                            self._stream_info = alt
                            hls_u = yt_api.PROXY.prepare_hls(alt["token"], ss=self._base_ss)
                            err = None
                    except Exception:
                        pass

            def apply():
                if self._closing or self.instance is None or my_seq != self._play_seq or mc_store.is_in_standby() or self._stopped_for_standby:
                    if mc_store.is_in_standby() or self._stopped_for_standby:
                        yt_api.PROXY.stop_active_streams()
                    return
                if err or not hls_u:
                    self["epg_now_title"].setText("Puffer-Fehler: %s" % yt_store.u8(err or ""))
                    self["ch_res"].setText("Fehler")
                    self.show_osd()
                    return
                try:
                    sid = best_open_service_id()
                    ref = eServiceReference(sid, 0, yt_store.u8(hls_u))
                    ref.setName(yt_store.u8(self.item.get("name") or "YouTube"))
                    self.session.nav.playService(ref)
                    self["ch_res"].setText("YT %s" % yt_store.u8(self._stream_info.get("quality") or "HD"))
                except Exception as e:
                    self["epg_now_title"].setText("Player-Fehler: %s" % e)
                self._update_progress()
                self.show_osd()

            run_ui(apply)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _load_logo(self, url):
        if not url or url == self._logo_url:
            return
        self._logo_url = url
        yt_api.fetch_thumb_async(url, lambda u, path: run_ui(self._show_logo_if_match, u, path))

    def _show_logo_if_match(self, url, path):
        if url != self._logo_url or not os.path.exists(path) or self.instance is None:
            return
        try:
            sz = self["player_logo"].instance.size()
            self.picload.setPara((sz.width(), sz.height(), 1, 1, False, 1, "#001C2226"))
            self.picload.startDecode(yt_store.u8(path))
        except Exception:
            pass

    def _on_logo_decoded(self, picInfo=None):
        try:
            ptr = self.picload.getData()
            if ptr is not None:
                _set_widget_pixmap(self["player_logo"], ptr)
        except Exception:
            pass

    def _gst_rel_pos(self):
        try:
            service = self.session.nav.getCurrentService()
            sk = service and service.seek()
            if sk:
                rp = sk.getPlayPosition()
                if rp and rp[0] == 0:
                    return max(0, int(rp[1] // 90000))
        except Exception:
            pass
        return 0

    def _abs_pos(self):
        pos = self._base_ss + self._gst_rel_pos()
        if self._total_len > 0:
            pos = min(pos, self._total_len)
        return max(0, pos)

    def _update_dl_badge(self):
        cnt = yt_api.active_dl_count()
        self["dl_info"].setText(("DL: %d aktiv" % cnt) if cnt > 0 else (yt_store.u8(self.item.get("duration") or "") or "YouTube"))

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
            self["epg_now_time"].setText("LIVE")
            self["epg_now_rem"].setText("")
            self._set_progress(0)
            return
        pos_s = self._abs_pos()
        if pos_s > 0:
            self._last_pos = pos_s
        len_s = self._total_len
        t_txt = ("❚❚ " if self.is_paused else "") + yt_store.u8(yt_store.fmt_sec(pos_s))
        self["epg_now_time"].setText(yt_store.u8(t_txt))
        self["epg_now_rem"].setText(yt_store.u8(yt_store.fmt_sec(len_s)) if len_s > 0 else "")
        pct = int(max(0, min(100, pos_s * 100 / max(1, len_s)))) if len_s > 0 else 0
        self._set_progress(pct)

    def _tick(self):
        if mc_store.is_in_standby() or getattr(self, "_stopped_for_standby", False):
            return
        lt = time.localtime()
        _wd = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
        self["clock"].setText(time.strftime("%H:%M", lt))
        self["date_wday"].setText(_wd[lt.tm_wday])
        self["date_str"].setText(time.strftime("%d.%m.%Y", lt))
        self._update_dl_badge()
        self._on_video_size()
        self._update_progress()
        if (self._last_pos % 5) == 0 and self._last_pos >= 15:
            yt_store.set_resume(self.item, self._last_pos, self._total_len, force=False)

    def _on_ev_start(self):
        self._on_video_size()

    def _on_ev_info(self):
        self._on_video_size()

    def _on_video_size(self):
        try:
            service = self.session.nav.getCurrentService()
            info = service and service.info()
            if info:
                w = int(info.getInfo(iServiceInformation.sVideoWidth) or 0)
                h = int(info.getInfo(iServiceInformation.sVideoHeight) or 0)
                fr = int(info.getInfo(iServiceInformation.sFrameRate) or 0)
                if w > 0 and h > 0:
                    tag = "FHD" if h >= 1000 else ("HD" if h >= 700 else "SD")
                    fps_txt = ""
                    if fr > 0:
                        fv = int(round(fr / 1000.0)) if fr > 1000 else int(fr)
                        if 10 <= fv <= 120:
                            fps_txt = "p%d" % fv
                    self["ch_res"].setText("%s  %dx%d%s" % (tag, w, h, fps_txt))
        except Exception:
            pass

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

    def _on_eof(self):
        if mc_store.is_in_standby() or getattr(self, "_stopped_for_standby", False):
            return
        pos_s = self._abs_pos()
        if self._total_len > 90 and pos_s < self._total_len - 45:
            yt_store.set_resume(self.item, pos_s, self._total_len, force=True)
        else:
            yt_store.clear_resume(self.item)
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
                else:
                    p.pause()
                    self.is_paused = True
        except Exception:
            pass
        yt_store.set_resume(self.item, self._abs_pos(), self._total_len, force=True)
        self._update_progress()
        self.show_osd()
        if self.is_paused:
            self.hide_timer.stop()

    def resume_play(self):
        if self.is_paused:
            self.toggle_pause()

    def seek_rel(self, sec, *_args):
        if self.item.get("is_live") or not self._stream_info:
            self.show_osd()
            return
        cur = self._abs_pos()
        tgt = max(0, cur + int(sec))
        if self._total_len > 10:
            tgt = min(tgt, self._total_len - 5)
        self._start_proxy_stream(tgt)

    def show_detail(self):
        self.session.open(DMCYTDetailScreen, self.item)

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
        yt_store.set_resume(self.item, self._abs_pos(), self._total_len, force=True)
        self.close()

    def _on_enter_standby(self):
        self._stopped_for_standby = True
        yt_store.set_resume(self.item, self._abs_pos(), self._total_len, force=True)
        try:
            self.hide_timer.stop()
            self.tick_timer.stop()
        except Exception:
            pass
        yt_api.PROXY.stop_active_streams()
        try:
            self.session.nav.stopService()
        except Exception:
            pass

    def _cleanup(self):
        mc_store.unregister_active_player(self)
        self._closing = True
        yt_store.set_resume(self.item, self._last_pos, self._total_len, force=True)
        try:
            self.hide_timer.stop()
            self.tick_timer.stop()
        except Exception:
            pass
        yt_api.PROXY.stop_active_streams()
        try:
            self.session.nav.stopService()
            if self.prev_service and not mc_store.is_in_standby():
                ps = ""
                try:
                    ps = (self.prev_service.toString() or "").lower()
                except Exception:
                    ps = ""
                if "http%3a" not in ps and "https%3a" not in ps and "http:" not in ps and "https:" not in ps:
                    self.session.nav.playService(self.prev_service)
        except Exception:
            pass
        if self.on_close_cb:
            try:
                self.on_close_cb()
            except Exception:
                pass


# ================================================================ Detail-Dialog (INFO)
class DMCYTDetailScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, item, on_related_cb=None, on_dl_cb=None, on_sub_cb=None):
        self.skin = yt_skin.build_detail_skin()
        Screen.__init__(self, session)
        self.item = dict(item or {})
        self.on_related_cb = on_related_cb
        self.on_dl_cb = on_dl_cb
        self.on_sub_cb = on_sub_cb
        self._poster_url = ""

        self["title"] = Label(yt_store.u8(self.item.get("name") or "YouTube Info"))
        self["clock"] = Label("")
        self["info_dur"] = Label(yt_store.u8(self.item.get("duration") or ""))
        self["info_chan"] = Label(yt_store.u8(self.item.get("cat_name") or self.item.get("channel") or "YouTube"))
        self["body"] = ScrollLabel(yt_store.u8(self.item.get("plot") or self.item.get("name") or ""))
        self["poster"] = Pixmap()
        can_dl = bool(self.item.get("videoId") and not self.item.get("is_live"))
        cid = self.item.get("channelId") or ""
        self["key_red"] = Label(("− Abo beenden" if yt_store.is_subscribed(cid) else "+ Kanal abonnieren") if cid else "")
        self["key_green"] = Label("MP4 auf HDD laden" if can_dl else "")
        self["key_yellow"] = Label("Ähnliche Videos" if self.on_related_cb else "")
        self["key_blue"] = Label("− Favorit" if yt_store.is_fav(self.item) else "+ Favorit")
        self["hint"] = Label("Hoch/Runter = Scrollen   ·   ROT = Kanal abonnieren   ·   OK / EXIT = Schließen")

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
                "red": self._toggle_sub,
                "green": self._do_dl,
                "yellow": self._do_related,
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
        self._tick_clock()
        self.clock_timer.start(1000, False)
        lurl = self.item.get("logo") or ""
        if lurl:
            self._poster_url = lurl
            yt_api.fetch_thumb_async(lurl, lambda u, path: run_ui(self._show_poster, u, path))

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
            self.picload.startDecode(yt_store.u8(path))
        except Exception:
            pass

    def _on_poster_decoded(self, picInfo=None):
        try:
            ptr = self.picload.getData()
            if ptr is not None:
                _set_widget_pixmap(self["poster"], ptr)
        except Exception:
            pass

    def _do_dl(self):
        if not self.item.get("videoId") or self.item.get("is_live"):
            return
        job, st = yt_api.start_download(self.item, on_done=self.on_dl_cb)
        if st == "started" and job:
            self.session.open(MessageBox, "MP4-Download gestartet:\n%s" % yt_store.u8(job["path"]), MessageBox.TYPE_INFO, timeout=2)
        elif st == "exists":
            self.session.open(MessageBox, "Download läuft bereits.", MessageBox.TYPE_INFO, timeout=2)

    def _do_related(self):
        if not self.on_related_cb or not self.item.get("videoId"):
            return
        cb = self.on_related_cb
        it = dict(self.item)
        self.close()
        cb(it)

    def _toggle_fav(self):
        on = yt_store.toggle_fav(self.item)
        self["key_blue"].setText("− Favorit" if on else "+ Favorit")
        self.session.open(MessageBox, "Zu Favoriten hinzugefügt." if on else "Aus Favoriten entfernt.", MessageBox.TYPE_INFO, timeout=2)

    def _toggle_sub(self):
        cid = yt_store.u8(self.item.get("channelId") or "").strip()
        cname = yt_store.u8(self.item.get("channel") or cid).strip()
        if not cid:
            self.session.open(MessageBox, "Für dieses Video ist keine Kanal-ID bekannt.", MessageBox.TYPE_INFO, timeout=2)
            return
        on = yt_store.toggle_subscription(cid, cname)
        self["key_red"].setText("− Abo beenden" if on else "+ Kanal abonnieren")
        if self.on_sub_cb:
            try:
                self.on_sub_cb()
            except Exception:
                pass
        self.session.open(
            MessageBox,
            ("Kanal abonniert:\n%s" % cname) if on else ("Abo entfernt:\n%s" % cname),
            MessageBox.TYPE_INFO,
            timeout=2,
        )


# ================================================================ Handy-/TV-Code Anmeldung
class DMCYTOAuthScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session):
        self.skin = yt_skin.build_oauth_skin()
        Screen.__init__(self, session)
        self._oauth_sess = None
        self._polling = False
        self._closed = False
        self._seq = 0
        self._poll_timer = make_timer()
        self._poll_conn = connect_timer(self._poll_timer, self._on_poll_tick)

        self["title"] = Label("YouTube Konto verbinden (Ohne PC)")
        self["step1"] = Label("1. Auf dem Handy im Browser öffnen:")
        self["url_lbl"] = Label("google.com/device")
        self["step2"] = Label("2. Diesen Code dort eingeben und ‚Zulassen‘ drücken:")
        self["code_lbl"] = Label("Lade Code …")
        self["status_lbl"] = Label("Verbinde mit Google … bitte kurz warten")
        self["key_yellow"] = Label("Neuer Code")
        self["hint"] = Label("EXIT = Abbrechen")

        self["actions"] = ActionMap(
            ["OkCancelActions", "ColorActions"],
            {
                "cancel": self._cancel,
                "yellow": self._start_code,
            },
            -1,
        )
        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._on_close)

    def _on_ready(self):
        self._start_code()

    def _on_close(self):
        self._closed = True
        try:
            self._poll_timer.stop()
        except Exception:
            pass

    def _cancel(self):
        self.close(False)

    def _start_code(self):
        try:
            self._poll_timer.stop()
        except Exception:
            pass
        self._seq += 1
        my_seq = self._seq
        self._oauth_sess = None
        self._polling = False
        self["code_lbl"].setText("Lade Code …")
        self["status_lbl"].setText("Code wird bei Google angefordert …")

        def worker():
            try:
                sess = yt_api.start_device_login()
                err = None
            except Exception as e:
                sess, err = None, str(e)

            def done():
                if self._closed or my_seq != self._seq:
                    return
                if err or not sess:
                    self["code_lbl"].setText("Fehler")
                    self["status_lbl"].setText("Code-Abruf fehlgeschlagen: %s" % yt_store.u8(err or ""))
                    return
                self._oauth_sess = sess
                vurl = yt_store.u8(sess.get("verification_url") or "google.com/device")
                vurl = vurl.replace("https://", "").replace("http://", "").replace("www.", "")
                self["url_lbl"].setText(vurl)
                self["code_lbl"].setText(yt_store.u8(sess.get("user_code") or ""))
                iv = max(4, int(sess.get("interval") or 5))
                self["status_lbl"].setText("Warte auf Bestätigung am Handy (Prüfung alle %d Sek.) …" % iv)
                self._poll_timer.start(iv * 1000, False)

            run_ui(done)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _on_poll_tick(self):
        if self._closed or not self._oauth_sess or self._polling:
            return
        self._polling = True
        sess = self._oauth_sess
        my_seq = self._seq

        def worker():
            try:
                st, info = yt_api.poll_device_token(sess)
            except Exception as e:
                st, info = "pending", None

            def done():
                self._polling = False
                if self._closed or my_seq != self._seq:
                    return
                if st == "ok":
                    try:
                        self._poll_timer.stop()
                    except Exception:
                        pass
                    self["status_lbl"].setText("Erfolgreich verbunden! Abos werden geladen …")
                    self.close(True)
                elif st == "slow_down":
                    iv = max(6, int(sess.get("interval") or 5) + 5)
                    sess["interval"] = iv
                    try:
                        self._poll_timer.stop()
                        self._poll_timer.start(iv * 1000, False)
                    except Exception:
                        pass
                elif st == "error":
                    try:
                        self._poll_timer.stop()
                    except Exception:
                        pass
                    self["status_lbl"].setText("Abgelaufen/Fehler (%s) — GELB für neuen Code" % yt_store.u8(info or ""))

            run_ui(done)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()


# ================================================================ Hauptscreen
class DMCYTMainScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, start_cat=None):
        mc_store.ensure_standby_hook()
        self.skin = yt_skin.build_main_skin()
        Screen.__init__(self, session)
        lo = yt_skin.main_layout()

        self._start_cat = start_cat
        self.focus_col = 0
        self.active_cat_row = 0
        self.current_cat_id = ""
        self.entries = []
        self.nav_stack = []
        self._load_seq = 0
        self._logo_url = ""

        self["brand"] = Label("DMC · YouTube (1080p)")
        self["cat_badge"] = Label("")
        self["dl_badge"] = Label("")
        self["dl_bar_bg"] = Label("")
        self["dl_bar_fg"] = Label("")
        self._dl_bar_w = lo["dl_bar_w"]
        self._dl_bar_h = lo["dl_bar_h"]
        self["clock"] = Label("")

        self["cat_list"] = YTList(lo["c1_list_w"], yt_skin.sy(50), font_big=24, font_small=21)
        self["col2_title"] = Label("YouTube")
        self["video_list"] = YTList(lo["c2_list_w"], yt_skin.sy(54), font_big=24, font_small=21)

        self["thumb"] = Pixmap()
        self["det_meta"] = Label("")
        self["det_title"] = Label("")
        self["det_desc"] = Label("")

        self["key_red"] = Label("Zurück")
        self["key_green"] = Label("Download")
        self["key_yellow"] = Label("Sortierung")
        self["key_blue"] = Label("Favorit")
        self["hint"] = Label("OK = Start · MENÜ = Bewerten / Optionen · INFO = Details · EXIT")

        self["cat_list"].set_focused(True)
        self["video_list"].set_focused(False)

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
                "yellow": self.open_sort,
                "blue": self.press_blue,
                "info": self.open_info,
                "EPGPressed": self.open_info,
                "menu": self.open_video_menu,
            },
            -2,
        )

        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._on_close)

    def _on_ready(self):
        self._tick_clock()
        self.clock_timer.start(1000, False)
        self._build_cats()
        start_idx = 0
        want_cid = "search" if self._start_cat == "open_search_now" else self._start_cat
        if want_cid:
            for i, r in enumerate(self["cat_list"].raw_items()):
                if r.get("cid") == want_cid:
                    start_idx = i
                    break
        if self["cat_list"].instance is not None:
            self["cat_list"].moveToIndex(start_idx)
        self._auto_focus_first = bool(want_cid)
        self._open_cat_row(start_idx)
        if self._start_cat == "open_search_now" or (self._start_cat == "search" and not yt_store.search_history()):
            self.open_search()

    def _on_close(self):
        try:
            self.clock_timer.stop()
            self.det_timer.stop()
        except Exception:
            pass
        yt_api.PROXY.stop_active_streams()

    def _tick_clock(self):
        lt = time.localtime()
        _wd = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
        self["clock"].setText("%s, %s" % (_wd[lt.tm_wday], time.strftime("%d.%m.%Y  %H:%M:%S", lt)))
        try:
            from ..iptv import aufnahmen as _iptv_auf
            snap = _iptv_auf.top_bar_progress_snapshot(yt_api.active_dl_jobs())
        except Exception:
            snap = {"active": False}
        if snap.get("active"):
            self["dl_badge"].setText(yt_store.u8(snap["text"]))
            self["dl_bar_bg"].show()
            fw = max(4, min(self._dl_bar_w, int(round(self._dl_bar_w * float(snap.get("ratio") or 0.05)))))
            if self["dl_bar_fg"].instance is not None:
                self["dl_bar_fg"].instance.resize(eSize(fw, self._dl_bar_h))
            self["dl_bar_fg"].show()
        else:
            self["dl_badge"].setText("")
            self["dl_bar_bg"].hide()
            self["dl_bar_fg"].hide()

    def _build_cats(self):
        rows = []
        fav_n = len(yt_store.favorites())
        for c in yt_api.CATEGORIES:
            lbl = c["name"]
            if c["id"] == "fav" and fav_n > 0:
                lbl = "Favoriten (%d)" % fav_n
            rows.append({
                "label": lbl,
                "cid": c["id"],
                "cname": c["name"],
                "icon_name": c.get("icon") or "",
            })
        self["cat_list"].set_items(rows, keep_index=max(0, min(self.active_cat_row, len(rows) - 1)))

    def _set_focus_col(self, col):
        self.focus_col = col
        self["cat_list"].set_focused(col == 0)
        self["video_list"].set_focused(col == 1)

    def _move_list(self, lst, direction):
        if lst.instance is None:
            return
        getattr(lst, direction)()

    def move_up(self):
        if self.focus_col == 0:
            self._move_list(self["cat_list"], "up")
            cur = self["cat_list"].current_raw()
            if cur and cur.get("is_header"):
                self._move_list(self["cat_list"], "up")
            self._open_cat_row(self["cat_list"].getSelectedIndex())
        else:
            self._move_list(self["video_list"], "up")
            self._schedule_detail()

    def move_down(self):
        if self.focus_col == 0:
            self._move_list(self["cat_list"], "down")
            cur = self["cat_list"].current_raw()
            if cur and cur.get("is_header"):
                self._move_list(self["cat_list"], "down")
            self._open_cat_row(self["cat_list"].getSelectedIndex())
        else:
            self._move_list(self["video_list"], "down")
            self._schedule_detail()

    def page_up(self):
        lst = self["cat_list"] if self.focus_col == 0 else self["video_list"]
        self._move_list(lst, "pageUp")
        if self.focus_col == 0:
            self._open_cat_row(self["cat_list"].getSelectedIndex())
        else:
            self._schedule_detail()

    def page_down(self):
        if self.focus_col == 1 and self.entries:
            prev_idx = self["video_list"].getSelectedIndex()
            last_idx = len(self.entries) - 1
            if prev_idx == last_idx and self.entries[last_idx].get("is_action") == "load_more":
                self._append_more(self.entries[last_idx])
                return
        lst = self["cat_list"] if self.focus_col == 0 else self["video_list"]
        self._move_list(lst, "pageDown")
        if self.focus_col == 0:
            self._open_cat_row(self["cat_list"].getSelectedIndex())
        else:
            self._schedule_detail()

    def move_left(self):
        if self.focus_col == 1:
            self._set_focus_col(0)

    def move_right(self):
        if self.focus_col == 0 and self.entries:
            self._set_focus_col(1)
            self._schedule_detail()
        elif self.focus_col == 1 and self.entries:
            cur = self["video_list"].current_raw()
            it = cur.get("it") if cur else None
            if it and it.get("is_action") == "load_more":
                self._append_more(it)
            else:
                self.page_down()

    def _open_cat_row(self, idx):
        rows = self["cat_list"].raw_items()
        if not (0 <= idx < len(rows)):
            return
        row = rows[idx]
        if row.get("is_header") or not row.get("cid"):
            return
        self.active_cat_row = idx
        self["cat_list"].set_active_index(idx)
        cid = row["cid"]
        cname = row["cname"]
        self.current_cat_id = cid
        self.nav_stack = []
        self._load_seq += 1
        my_seq = self._load_seq
        self["cat_badge"].setText(yt_store.u8(cname))
        self["col2_title"].setText("Lade %s …" % yt_store.u8(cname))

        def worker():
            try:
                loaded = yt_api.load_category(cid)
                err = None
            except Exception as e:
                loaded, err = [], str(e)

            def apply():
                if my_seq != self._load_seq:
                    return
                if err:
                    self["col2_title"].setText("%s · Fehler" % yt_store.u8(cname))
                    self["det_title"].setText("Ladefehler")
                    self["det_desc"].setText(yt_store.u8(err))
                    self.entries = []
                    self["video_list"].set_items([])
                    return
                self.entries = loaded
                self["col2_title"].setText("%s (%d)" % (yt_store.u8(cname), len(loaded)))
                self._refresh_rows(keep_idx=0)
                if getattr(self, "_auto_focus_first", False):
                    self._auto_focus_first = False
                    if loaded:
                        self._set_focus_col(1)
                self._schedule_detail()

            run_ui(apply)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _refresh_rows(self, keep_idx=None):
        if keep_idx is None:
            keep_idx = self["video_list"].getSelectedIndex()
        fav_keys = set(yt_store.item_key(x) for x in yt_store.favorites())
        res_map = yt_store.all_resumes()
        rows = []
        for it in yt_api.sort_rows(list(self.entries), yt_store.get_sort()):
            ic_nm = it.get("icon_name") or ""
            pref = ""
            if it.get("is_back"):
                pref = "↩ "
            elif it.get("is_action"):
                pref = "" if ic_nm else "» "
            else:
                k = yt_store.item_key(it)
                if k in fav_keys:
                    pref += "* "
                rsec = res_map.get(k, 0)
                if rsec >= 15:
                    pref += "▶ %s · " % yt_store.u8(yt_store.fmt_sec(rsec))
                elif it.get("duration"):
                    pref += "[%s] " % yt_store.u8(it["duration"])
            lbl = yt_store.u8(pref) + yt_store.u8(it.get("name") or "")
            _pub = yt_store.to_unicode(it.get("published") or "").strip()
            if _pub and not it.get("is_action") and not it.get("is_back"):
                lbl += "  ·  " + yt_store.u8(_pub)
            r_obj = {"label": lbl, "it": it}
            if ic_nm:
                r_obj["icon_name"] = ic_nm
            rows.append(r_obj)
        self["video_list"].set_items(rows, keep_index=max(0, keep_idx))

    def _schedule_detail(self):
        self.det_timer.stop()
        self.det_timer.start(140, True)

    def _load_detail(self):
        cur = self["video_list"].current_raw()
        it = cur.get("it") if cur else None
        if not it:
            self["det_meta"].setText("")
            self["det_title"].setText("")
            self["det_desc"].setText("")
            return
        meta = []
        if it.get("cat_name"):
            meta.append(yt_store.u8(it["cat_name"]))
        if it.get("duration"):
            meta.append(yt_store.u8(it["duration"]))
        rsec = yt_store.get_resume(it)
        if rsec >= 15:
            meta.append("▶ Ab %s" % yt_store.u8(yt_store.fmt_sec(rsec)))
        self["det_meta"].setText("  ·  ".join(meta))
        self["det_title"].setText(yt_store.u8(it.get("name") or ""))
        self["det_desc"].setText(yt_store.u8(it.get("plot") or ""))

        can_dl = bool(it.get("videoId") and not it.get("is_live"))
        self["key_green"].setText("Download" if can_dl else "")
        self["key_red"].setText("Ordner hoch" if self.nav_stack else "Zurück")

        lurl = it.get("logo") or ""
        if lurl != self._logo_url:
            self._logo_url = lurl
            _set_widget_pixmap(self["thumb"], None)
            if lurl:
                yt_api.fetch_thumb_async(lurl, lambda u, path: run_ui(self._show_logo, u, path))

    def _show_logo(self, url, path):
        if url != self._logo_url or not os.path.exists(path) or self.instance is None:
            return
        try:
            sz = self["thumb"].instance.size()
            self.picload.setPara((sz.width(), sz.height(), 1, 1, False, 1, "#000D1114"))
            self.picload.startDecode(yt_store.u8(path))
        except Exception:
            pass

    def _on_logo_decoded(self, picInfo=None):
        try:
            ptr = self.picload.getData()
            if ptr is not None:
                _set_widget_pixmap(self["thumb"], ptr)
        except Exception:
            pass

    def press_ok(self):
        if self.focus_col == 0:
            if self.entries:
                self._set_focus_col(1)
                self._schedule_detail()
            return
        cur = self["video_list"].current_raw()
        it = cur.get("it") if cur else None
        if not it:
            return
        if it.get("is_back"):
            self.press_back()
            return
        act = it.get("is_action")
        if act == "noop_info":
            return
        if act == "load_more":
            self._append_more(it)
            return
        if act == "new_search":
            self.open_search()
            return
        if act == "run_search":
            self._run_search_query(it.get("query") or "")
            return
        if act == "run_topic":
            qt = it.get("query") or "deutschland"
            pt = it.get("params") or ""
            lt = it.get("name") or "Themen"
            self._push_and_load(lt, lambda q=qt, p=pt, l=lt: yt_api.search_youtube(q, params=p, cat_label=l))
            return
        if act == "clear_search_hist":
            yt_store.clear_search_history()
            self._open_cat_row(self.active_cat_row)
            return
        if act == "open_local_favs":
            self._push_and_load("Favoriten", yt_store.favorites)
            return
        if act == "acct_feed":
            self._push_and_load("Meine Konto-Abos", yt_api.load_account_feed)
            return
        if act == "refresh_now":
            self._refresh_now()
            return
        if act == "acct_channels":
            self._push_and_load("Abonnierte Kanäle", yt_api.load_account_channels)
            return
        if act == "acct_library":
            self._push_and_load("Playlists & Mediathek", yt_api.load_account_library)
            return
        if act == "open_browse":
            bid = it.get("browseId") or ""
            if bid:
                lbl = it.get("name") or bid
                self._push_and_load(lbl, lambda b=bid, l=lbl: yt_api.load_browse_videos(b, label=l))
            return
        if act == "local_subs_all":
            self._push_and_load("Lokale Kanal-Abos", yt_api.load_local_subs_feed, force=True)
            return
        if act == "open_channel":
            cid = it.get("channelId") or ""
            if cid:
                cname = it.get("channel") or it.get("name") or cid
                self._push_and_load(cname, lambda c=cid, cn=cname: yt_api.load_channel_videos(c, cn))
            return
        if act == "acct_oauth" or act == "acct_login":
            self._open_account_oauth()
            return
        if act == "acct_logout":
            yt_store.clear_account()
            self.session.open(MessageBox, "YouTube-Konto wurde abgemeldet.", MessageBox.TYPE_INFO, timeout=2)
            self._open_cat_row(self.active_cat_row)
            return
        if it.get("videoId"):
            self._play_item(it)

    def _play_item(self, it):
        def _launch(rsec):
            self.session.openWithCallback(
                self._after_play,
                DMCYTPlayerScreen,
                it,
                lambda: run_ui(self._refresh_rows),
                resume_sec=rsec,
            )

        ask_resume_and_play(self.session, it, _launch)

    def _after_play(self, *_args):
        self._build_cats()
        self._refresh_rows()
        self._schedule_detail()

    def _real_entry_count(self, items):
        return len([x for x in (items or []) if not x.get("is_back") and x.get("is_action") != "load_more"])

    def _append_more(self, cont_item):
        if getattr(self, "_loading_more", False):
            return
        self._loading_more = True
        pnum = int(cont_item.get("cont_page") or 2)
        prev_hdr = self["col2_title"].getText()
        base_hdr = re.sub(r"\s*\(\d+\)\s*$", "", yt_store.to_unicode(prev_hdr)).strip()
        base_hdr = re.sub(r"\s*\S\s*(Lade )?Seite \d+.*$", "", base_hdr).strip()
        self["col2_title"].setText(yt_store.u8("%s · Lade Seite %d …" % (base_hdr, pnum)))
        my_seq = self._load_seq
        existing_ids = set(x.get("videoId") for x in (self.entries or []) if x.get("videoId"))

        def worker():
            try:
                more = yt_api.load_continuation(cont_item, existing_ids=existing_ids)
                err = None
            except Exception as e:
                more, err = [], str(e)

            def done():
                self._loading_more = False
                if my_seq != self._load_seq:
                    return
                if err or not more:
                    self["col2_title"].setText(prev_hdr)
                    msg = ("Fehler beim Nachladen: %s" % yt_store.u8(err)) if err else "Keine weiteren Videos auf diesem Kanal / in dieser Liste."
                    self.session.open(MessageBox, msg, MessageBox.TYPE_INFO, timeout=2)
                    return
                # Neue Seite statt Anhaengen: alte Seite auf den Stapel, Zurueck = vorherige Seite
                self.nav_stack.append((prev_hdr, self.entries, self["video_list"].getSelectedIndex()))
                self.entries = [{"name": "... Zurück (Seite %d)" % (pnum - 1), "is_back": True}] + list(more)
                self["col2_title"].setText(yt_store.u8("%s · Seite %d (%d)" % (base_hdr, pnum, self._real_entry_count(self.entries))))
                self._refresh_rows(keep_idx=1 if len(self.entries) > 1 else 0)
                self._schedule_detail()

            run_ui(done)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _push_and_load(self, title, loader_fn, force=False):
        self.nav_stack.append((self["col2_title"].getText(), self.entries, self["video_list"].getSelectedIndex()))
        self._load_seq += 1
        my_seq = self._load_seq
        self["col2_title"].setText("Lade %s …" % yt_store.u8(title))

        def worker():
            try:
                res = loader_fn(True) if force else loader_fn()
                err = None
            except Exception as e:
                res, err = [], str(e)

            def done():
                if my_seq != self._load_seq:
                    return
                if err:
                    self.press_back()
                    self.session.open(MessageBox, "Ladefehler: %s" % yt_store.u8(err), MessageBox.TYPE_ERROR, timeout=3)
                    return
                back_it = {"name": "... Zurück", "is_back": True}
                self.entries = [back_it] + res
                self["col2_title"].setText("%s (%d)" % (yt_store.u8(title), self._real_entry_count(res)))
                self._refresh_rows(keep_idx=1 if res else 0)
                self._set_focus_col(1)
                self._schedule_detail()

            run_ui(done)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def press_back(self):
        if self.nav_stack:
            prev_title, prev_items, prev_idx = self.nav_stack.pop()
            self.entries = prev_items
            self["col2_title"].setText(prev_title)
            self._refresh_rows(keep_idx=prev_idx)
            self._schedule_detail()
            return
        self.press_exit()

    def press_exit(self):
        if self.focus_col == 1:
            if self.nav_stack:
                self.press_back()
                return
            self._set_focus_col(0)
            return
        self.close()

    def press_download(self):
        cur = self["video_list"].current_raw()
        it = cur.get("it") if cur else None
        if not it or it.get("is_back") or it.get("is_action") or not it.get("videoId"):
            return
        if it.get("is_live"):
            self.session.open(MessageBox, "Live-Streams können nicht als MP4 gespeichert werden.", MessageBox.TYPE_INFO, timeout=2)
            return
        job, st = yt_api.start_download(it, on_done=lambda: run_ui(self._tick_clock))
        self._tick_clock()
        if st == "started" and job:
            self.session.open(MessageBox, "MP4-Download gestartet:\n%s" % yt_store.u8(job["path"]), MessageBox.TYPE_INFO, timeout=2)
        else:
            self.session.open(MessageBox, "Download läuft bereits.", MessageBox.TYPE_INFO, timeout=2)

    def press_blue(self):
        cur = self["video_list"].current_raw()
        it = cur.get("it") if cur else None
        if not it or it.get("is_back") or it.get("is_action") or not it.get("videoId"):
            return
        on = yt_store.toggle_fav(it)
        self._build_cats()
        self._refresh_rows()
        self.session.open(MessageBox, "Zu Favoriten hinzugefügt." if on else "Aus Favoriten entfernt.", MessageBox.TYPE_INFO, timeout=2)

    def _open_related(self, it):
        vid = it.get("videoId") or ""
        if not vid:
            return
        self._push_and_load("Ähnlich: %s" % yt_store.u8(it.get("name") or vid)[:28], lambda: yt_api.load_related(vid))

    def open_info(self):
        cur = self["video_list"].current_raw()
        it = cur.get("it") if cur else None
        if not it or it.get("is_back") or it.get("is_action"):
            return
        self.session.open(
            DMCYTDetailScreen,
            it,
            on_related_cb=self._open_related,
            on_dl_cb=lambda: run_ui(self._tick_clock),
            on_sub_cb=lambda: run_ui(self._on_sub_changed),
        )

    def _on_sub_changed(self):
        if self.current_cat_id in ("subs", "my_channel") and not self.nav_stack:
            self._open_cat_row(self.active_cat_row)

    def _refresh_subs_cat(self):
        if not self.nav_stack:
            self._open_cat_row(self.active_cat_row)

    def _refresh_now(self):
        """Holt die aktuelle Ansicht frisch, ohne den Cache zu benutzen."""
        yt_api._CH_CACHE.clear()
        if self.nav_stack:
            self.press_back()
            return
        self._open_cat_row(self.active_cat_row)

    def open_video_menu(self):
        cur = self["video_list"].current_raw()
        it = cur.get("it") if cur else None
        if not it or it.get("is_back") or it.get("is_action") or not it.get("videoId"):
            if not yt_store.has_account():
                self._open_account_oauth()
            return
        vid = it.get("videoId") or ""
        cur_r = yt_store.get_video_rating(it)
        is_fv = yt_store.is_fav(it)
        cid = yt_store.u8(it.get("channelId") or "").strip()
        cname = yt_store.u8(it.get("channel") or cid).strip()
        opts = [
            ("Positiv bewerten (👍)" if cur_r != "like" else "Positive Bewertung aufheben", "rate_like"),
            ("Negativ bewerten (👎)" if cur_r != "dislike" else "Negative Bewertung aufheben", "rate_dislike"),
            ("Zu „Später ansehen“ hinzufügen", "watch_later"),
            ("Aus Favoriten entfernen" if is_fv else "Zu Favoriten hinzufügen (*)", "toggle_fav"),
            ("Ähnliche Videos anzeigen", "related"),
        ]
        if cid:
            opts.append(("Kanal öffnen: %s" % cname, "open_ch"))
            opts.append(("Kanal-Abo beenden: %s" % cname if yt_store.is_subscribed(cid) else "Kanal am TV abonnieren: %s" % cname, "sub_ch"))
        if not it.get("is_live"):
            opts.append(("Als MP4 auf HDD herunterladen", "dl"))

        def _picked(sel):
            if not sel:
                return
            a = sel[1]
            if a == "rate_like":
                nr = "none" if cur_r == "like" else "like"
                yt_store.set_video_rating(it, nr)
                threading.Thread(target=yt_api.rate_video_remote, args=(vid, nr)).start()
                if self.current_cat_id in ("liked", "disliked") and not self.nav_stack:
                    self._open_cat_row(self.active_cat_row)
                self.session.open(MessageBox, "Video positiv bewertet (👍)." if nr == "like" else "Bewertung entfernt.", MessageBox.TYPE_INFO, timeout=2)
            elif a == "rate_dislike":
                nr = "none" if cur_r == "dislike" else "dislike"
                yt_store.set_video_rating(it, nr)
                threading.Thread(target=yt_api.rate_video_remote, args=(vid, nr)).start()
                if self.current_cat_id in ("liked", "disliked") and not self.nav_stack:
                    self._open_cat_row(self.active_cat_row)
                self.session.open(MessageBox, "Video negativ bewertet (👎)." if nr == "dislike" else "Bewertung entfernt.", MessageBox.TYPE_INFO, timeout=2)
            elif a == "watch_later":
                if yt_store.has_account():
                    threading.Thread(target=yt_api.add_watch_later_remote, args=(vid,)).start()
                    self.session.open(MessageBox, "Zu „Später ansehen“ hinzugefügt.", MessageBox.TYPE_INFO, timeout=2)
                else:
                    yt_store.toggle_fav(it)
                    self._build_cats()
                    self._refresh_rows()
                    self.session.open(MessageBox, "In Favoriten gespeichert (für YouTube-„Später ansehen“ bitte Konto anmelden).", MessageBox.TYPE_INFO, timeout=3)
            elif a == "toggle_fav":
                self.press_blue()
            elif a == "related":
                self._open_related(it)
            elif a == "open_ch" and cid:
                self._push_and_load(cname, lambda c=cid, cn=cname: yt_api.load_channel_videos(c, cn))
            elif a == "sub_ch" and cid:
                on_s = yt_store.toggle_subscription(cid, cname)
                self.session.open(MessageBox, ("Kanal abonniert:\n%s" % cname) if on_s else ("Abo entfernt:\n%s" % cname), MessageBox.TYPE_INFO, timeout=2)
                self._on_sub_changed()
            elif a == "dl":
                self.press_download()

        self.session.openWithCallback(_picked, ChoiceBox, title=yt_store.u8(it.get("name") or "YouTube Optionen"), list=opts)

    def _open_account_oauth(self):
        def _after_auth(ok=False):
            if ok:
                self._refresh_subs_cat()

        self.session.openWithCallback(_after_auth, DMCYTOAuthScreen)

    def _run_search_query(self, q_s):
        q_s = yt_store.u8(q_s).strip()
        if not q_s:
            return
        yt_store.remember_search(q_s)
        self._push_and_load("Suche „%s“" % q_s, lambda: yt_api.search_youtube(q_s, cat_label="Suche: %s" % q_s))

    def open_sort(self):
        cur = yt_store.get_sort()
        opts = [
            ("Neueste zuerst", "new"),
            ("Aelteste zuerst", "old"),
            ("A-Z (Titel)", "az"),
        ]
        idx = [o[1] for o in opts].index(cur) if cur in [o[1] for o in opts] else 0
        opts2 = []
        for i, o in enumerate(opts):
            opts2.append((("● " if i == idx else "   ") + o[0], o[1]))

        def _picked(res):
            if not res:
                return
            yt_store.set_sort(res[1])
            self["key_yellow"].setText(mc_store.u8("Sortierung: %s" % yt_store.sort_label(res[1])))
            self._refresh_rows(keep_idx=0)

        self.session.openWithCallback(_picked, ChoiceBox,
            title="Sortierung (gilt fuer alle Listen):", list=opts2)

    def open_search(self):
        def on_q(q):
            if q and q.strip():
                self._run_search_query(q.strip())

        self.session.openWithCallback(on_q, VirtualKeyBoard, title="YouTube durchsuchen:", text="")
