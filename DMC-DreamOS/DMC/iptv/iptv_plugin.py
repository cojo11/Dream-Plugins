# -*- coding: utf-8 -*-
from __future__ import division
import os
import threading
import time

from enigma import (
    eLabel,
    eListboxPythonMultiContent,
    ePicLoad,
    ePoint,
    eServiceReference,
    eSize,
    eTimer,
    gFont,
    gPixmapPtr,
    iPlayableService,
    iServiceInformation,
)
from Components.ActionMap import ActionMap, NumberActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from Components.ScrollLabel import ScrollLabel
from Components.ServiceEventTracker import InfoBarBase, ServiceEventTracker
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

from .. import mc_store, smart_player
from . import i18n
from . import iptv_api
from . import puffer
from . import speicher
from . import ui_skin
from . import aufnahmen

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EPG_STORE = iptv_api.EPG_STORE
mc_store.ensure_keymap_loaded()
mc_store.register_stop_streams_cb(puffer.stop_all)


def run_ui(fn, *args, **kwargs):
    """Führt UI-Callbacks sicher im Enigma2/Twisted-Hauptthread aus."""
    if reactor is not None:
        reactor.callFromThread(fn, *args, **kwargs)
    else:
        fn(*args, **kwargs)


def make_timer():
    return eTimer()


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

class LineaList(MenuList):
    """Eigenes MultiContent-Listen-Widget mit exklusivem Fokus-Rahmen und O(1)-Refresh."""

    def __init__(self, width, row_h, font_big=24, font_small=18, render_fn=None):
        MenuList.__init__(self, [], enableWrapAround=False, content=eListboxPythonMultiContent)
        self._w = int(width)
        self._row_h = int(row_h)
        self._font_big_px = ui_skin.sf(font_big)
        self._text_meas = None
        self._w_cache = {}
        self._raw = []
        self._focused = False
        self._active_idx = -1
        self._last_sel = 0
        self._render_fn = render_fn
        self._chunk_timer = make_timer()
        self._chunk_conn = connect_timer(self._chunk_timer, self._step_chunk)
        self._chunk_entries = []
        self._chunk_idx = 0
        self.l.setFont(0, gFont("Regular", self._font_big_px))
        self.l.setFont(1, gFont("Regular", ui_skin.sf(font_small)))
        self.l.setItemHeight(self._row_h)
        self.onSelectionChanged.append(self._on_sel_change)

    def _measure_px(self, txt):
        s = i18n.u8(txt)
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
        u_s = i18n.to_unicode(s)
        return int((len(u_s) + 2) * self._font_big_px * 0.52)

    def _build_entry(self, idx, item):
        is_cur = (idx == self._last_sel)
        if self._render_fn is not None:
            return self._render_fn(idx, item, self._w, self._row_h,
                                   active=(idx == self._active_idx),
                                   focused=(self._focused and is_cur))
        is_dict = isinstance(item, dict)
        lbl = item.get("label", "") if is_dict else item
        is_hdr = is_dict and item.get("header", False)
        is_chan = is_dict and bool(item.get("is_chan"))
        sub_txt = item.get("sub_txt", "") if is_chan else ""
        if is_chan and sub_txt:
            if len(self._raw) <= 1200 or is_cur:
                main_px = self._measure_px(lbl)
            else:
                u_lbl = i18n.to_unicode(lbl)
                main_px = self._w_cache.get(i18n.u8(lbl)) or int((len(u_lbl) + 2) * self._font_big_px * 0.52)
        else:
            main_px = 0
        return ui_skin.make_row_entry(
            item,
            lbl,
            self._w,
            self._row_h,
            is_header=is_hdr,
            active=(idx == self._active_idx),
            focused=(self._focused and is_cur),
            sub_text=sub_txt,
            main_px=main_px,
            is_chan=is_chan,
        )

    def set_items(self, raw_items, keep_index=0):
        self._chunk_timer.stop()
        self._raw = list(raw_items or [])
        if self._raw:
            self._last_sel = max(0, min(len(self._raw) - 1, keep_index))
        else:
            self._last_sel = 0
        n = len(self._raw)
        if n <= 300:
            self._chunk_entries = []
            self._chunk_idx = n
            entries = [self._build_entry(i, it) for i, it in enumerate(self._raw)]
            self.setList(entries)
            if self._raw and self.instance is not None:
                self.moveToIndex(self._last_sel)
            return

        head_cnt = max(150, self._last_sel + 40)
        head_cnt = min(n, head_cnt)
        self._chunk_entries = [self._build_entry(i, self._raw[i]) for i in range(head_cnt)]
        self._chunk_idx = head_cnt
        self.setList(list(self._chunk_entries))
        if self._raw and self.instance is not None:
            self.moveToIndex(self._last_sel)
        if self._chunk_idx < n:
            self._chunk_timer.start(15, True)

    def _step_chunk(self):
        n = len(self._raw)
        if self.instance is None or self._chunk_idx >= n:
            self._chunk_entries = []
            return
        end = min(n, self._chunk_idx + 400)
        for i in range(self._chunk_idx, end):
            self._chunk_entries.append(self._build_entry(i, self._raw[i]))
        self._chunk_idx = end
        if self._chunk_idx >= n:
            cur = self.getSelectedIndex() if self.instance is not None else self._last_sel
            self._last_sel = max(0, min(n - 1, cur))
            self._chunk_entries[self._last_sel] = self._build_entry(self._last_sel, self._raw[self._last_sel])
            self.setList(self._chunk_entries)
            if self.instance is not None:
                self.moveToIndex(self._last_sel)
            self._chunk_entries = []
        else:
            self._chunk_timer.start(15, True)

    def raw_items(self):
        return self._raw

    def current_raw(self):
        if not self._raw:
            return None
        idx = self.getSelectedIndex()
        if 0 <= idx < len(self._raw):
            return self._raw[idx]
        return None

    def postWidgetCreate(self, instance):
        MenuList.postWidgetCreate(self, instance)
        self.selectionEnabled(1 if self._focused else 0)
        try:
            self._text_meas = eLabel(instance)
            self._text_meas.resize(eSize(self._w * 2, self._row_h))
            if hasattr(self._text_meas, "setNoWrap"):
                self._text_meas.setNoWrap(1)
            self._text_meas.setFont(gFont("Regular", self._font_big_px))
            self._text_meas.hide()
        except Exception:
            self._text_meas = None

    def set_focused(self, on):
        self._focused = bool(on)
        self.selectionEnabled(1 if self._focused else 0)
        self._redraw_index(self._last_sel)

    def set_active_index(self, idx):
        old = self._active_idx
        self._active_idx = idx
        self._redraw_index(old)
        self._redraw_index(idx)

    def redraw_index(self, idx):
        self._redraw_index(idx)

    def _redraw_index(self, idx):
        if 0 <= idx < len(self._raw):
            built = None
            if idx < len(self.list):
                built = self._build_entry(idx, self._raw[idx])
                self.list[idx] = built
                try:
                    self.l.invalidateEntry(idx)
                except Exception:
                    self.setList(list(self.list))
            if self._chunk_entries and idx < len(self._chunk_entries):
                self._chunk_entries[idx] = built if built is not None else self._build_entry(idx, self._raw[idx])

    def _on_sel_change(self):
        old = self._last_sel
        new = self.getSelectedIndex()
        if new == old:
            return
        self._last_sel = new
        self._redraw_index(old)
        self._redraw_index(new)


# ================================================================ Schnell-Senderliste / Bouquet-Umschalter im Player
class LineaQuickZapScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, srv, bouquets, cur_bq_idx=0, cur_url=""):
        self.skin = ui_skin.build_list_skin("LineaQuickZapScreen")
        Screen.__init__(self, session)
        self.srv = srv
        self.bouquets = list(bouquets or [])
        self.bq_idx = max(0, min(len(self.bouquets) - 1, int(cur_bq_idx or 0))) if self.bouquets else 0
        self.cur_url = cur_url or ""
        self._render_seq = 0

        self["title"] = Label("")
        self["sub"] = Label("")
        self["hint"] = Label(i18n.T("quickzap_hint"))
        lw = ui_skin.desktop_wh()[0] - ui_skin.sx(228)
        self["list"] = LineaList(lw, ui_skin.sy(54), font_big=24, font_small=18)
        self["list"].set_focused(True)

        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions", "ColorActions", "ChannelSelectBaseActions", "InfobarActions", "InfobarEPGActions"],
            {
                "up": boundFunction(self._move, "up"),
                "down": boundFunction(self._move, "down"),
                "upRepeated": boundFunction(self._move, "up"),
                "downRepeated": boundFunction(self._move, "down"),
                "left": boundFunction(self._move, "pageUp"),
                "right": boundFunction(self._move, "pageDown"),
                "nextBouquet": boundFunction(self._switch_bq, 1),
                "prevBouquet": boundFunction(self._switch_bq, -1),
                "info": self._show_info,
                "showEventInfo": self._show_info,
                "ok": self._pick,
                "cancel": self._close_cancel,
                "red": self._close_cancel,
            },
            -2,
        )
        self.onClose.append(self._bump_seq)
        self.onLayoutFinish.append(self._render)

    def _bump_seq(self):
        self._render_seq += 1

    def _close_cancel(self):
        self._bump_seq()
        self.close(None)

    def _move(self, fn_name):
        try:
            getattr(self["list"], fn_name)()
        except Exception:
            pass
        self._update_epg_sub()

    def _switch_bq(self, delta):
        if len(self.bouquets) <= 1:
            return
        self.bq_idx = (self.bq_idx + delta) % len(self.bouquets)
        self._render()

    def _row_entry_dict(self, ch, idx, fav_keys):
        prefix = ""
        if self.cur_url and ch.get("url") == self.cur_url:
            prefix += "▶ "
        if speicher.item_key(ch) in fav_keys:
            prefix += "* "
        name = i18n.u8(ch.get("name", "")).rstrip()
        is_live = (ch.get("type", "live") == "live")
        sub_txt = ""
        if is_live:
            _now_t, now_title = EPG_STORE.peek_now(ch)
            if now_title:
                sub_txt = "(%s)" % i18n.u8(now_title).strip()
        return {
            "label": i18n.u8(prefix) + name,
            "sub_txt": sub_txt,
            "is_chan": is_live,
            "ch": ch,
            "idx": idx,
        }

    def _render(self):
        self._render_seq += 1
        my_seq = self._render_seq
        if not self.bouquets:
            self["title"].setText(i18n.T("all_channels"))
            self["list"].set_items([])
            self["sub"].setText("")
            return
        bq = self.bouquets[self.bq_idx]
        chs = bq.get("channels") or []
        self["title"].setText("%s  (%d)" % (i18n.u8(bq.get("name", "")), len(chs)))
        fav_keys = set(speicher.item_key(f) for f in speicher.favorites(self.srv)) if self.srv else set()
        rows = []
        keep_idx = 0
        missing_idxs = []
        for idx, ch in enumerate(chs):
            if self.cur_url and ch.get("url") == self.cur_url:
                keep_idx = idx
            rows.append(self._row_entry_dict(ch, idx, fav_keys))
            if ch.get("type", "live") == "live" and not EPG_STORE.peek_now(ch)[1]:
                missing_idxs.append(idx)
        self["list"].set_items(rows, keep_index=keep_idx)
        self._update_epg_sub()

        if missing_idxs and self.srv and not self.srv.get("m3u_url"):
            # Fuer Sender ohne XMLTV-Treffer fehlendes Short-EPG rund um Cursor nachladen
            order = sorted(missing_idxs, key=lambda i: abs(i - keep_idx))[:30]
            def bg_fill():
                for i in order:
                    if my_seq != self._render_seq or mc_store.is_in_standby():
                        return
                    ch = chs[i]
                    try:
                        progs = EPG_STORE.get_programs(ch, self.srv)
                    except Exception:
                        progs = []
                    if progs and my_seq == self._render_seq:
                        def upd(row_i=i, c=ch):
                            if my_seq != self._render_seq:
                                return
                            raw = self["list"].raw_items()
                            if 0 <= row_i < len(raw) and raw[row_i].get("ch") is c:
                                nd = self._row_entry_dict(c, row_i, fav_keys)
                                raw[row_i]["label"] = nd["label"]
                                raw[row_i]["sub_txt"] = nd["sub_txt"]
                                raw[row_i]["is_chan"] = nd["is_chan"]
                                self["list"]._redraw_index(row_i)
                                if self["list"].getSelectedIndex() == row_i:
                                    self._update_epg_sub()
                        run_ui(upd)
            t = threading.Thread(target=bg_fill)
            t.daemon = True
            t.start()

    def _update_epg_sub(self):
        cur = self["list"].current_raw()
        ch = cur.get("ch") if cur else None
        if not ch:
            self["sub"].setText("")
            return
        if ch.get("type", "live") == "live":
            t_s, title = EPG_STORE.peek_now(ch)
            if title:
                self["sub"].setText(i18n.u8("%s · %s" % (t_s, title) if t_s else title))
                return
            self["sub"].setText(i18n.T("epg_none"))
            return
        self["sub"].setText(i18n.u8(ch.get("cat_name") or ""))

    def _show_info(self):
        cur = self["list"].current_raw()
        ch = cur.get("ch") if cur else None
        if not ch:
            return
        progs = EPG_STORE.get_programs(ch, self.srv) if ch.get("type", "live") == "live" else []
        self.session.open(LineaEventInfoScreen, ch, self.srv, progs)

    def _pick(self):
        self._bump_seq()
        cur = self["list"].current_raw()
        if not cur or not self.bouquets:
            return
        bq = self.bouquets[self.bq_idx]
        self.close((bq.get("channels") or [], int(cur.get("idx", 0)), self.bq_idx))


# ================================================================ Player Screen
def ask_resume_and_play(session, ch, start_fn):
    """Fragt bei gespeichertem Fortschritt (>= 15s), ob an der gestoppten Stelle fortgesetzt werden soll."""
    if not ch or ch.get("type", "live") not in ("vod", "series", "local"):
        start_fn(0)
        return
    wk = speicher.watch_key(ch)
    rsec = speicher.get_resume(wk)
    if rsec < 15:
        start_fn(0)
        return
    t_fmt = i18n.u8(speicher.fmt_resume(rsec))
    nm = i18n.u8(ch.get("name") or "")
    opts = [
        (i18n.u8(i18n.T("resume_from") % t_fmt), rsec),
        (i18n.u8(i18n.T("resume_start")), 0),
    ]
    def on_pick(sel):
        if not sel:
            return
        start_fn(int(sel[1] or 0))
    session.openWithCallback(
        on_pick,
        ChoiceBox,
        title=i18n.u8(i18n.T("resume_prompt") % (nm, t_fmt)),
        list=opts,
    )


class LineaPlayerScreen(
    Screen,
    InfoBarBase,
    InfoBarSeek,
    InfoBarAudioSelection,
    InfoBarSubtitleSupport,
    InfoBarNotifications,
):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, channels, pos, srv, buffer_mb=4, on_seen_cb=None, bouquets=None, cur_bq_idx=0, resume_sec=0):
        self.skin = ui_skin.build_player_skin()
        Screen.__init__(self, session)
        _hide_system_infobar()
        InfoBarBase.__init__(self, steal_current_service=True)
        InfoBarSeek.__init__(self)
        InfoBarAudioSelection.__init__(self)
        InfoBarSubtitleSupport.__init__(self)
        InfoBarNotifications.__init__(self)

        self.channels = list(channels or [])
        self.pos = max(0, min(len(self.channels) - 1, int(pos or 0))) if self.channels else 0
        self.srv = srv
        self.buffer_mb = int(buffer_mb or 0)
        self.on_seen_cb = on_seen_cb
        self.bouquets = list(bouquets or [])
        if not self.bouquets and self.channels:
            self.bouquets = [{"name": i18n.T("all_channels"), "channels": self.channels}]
        self.cur_bq_idx = max(0, min(len(self.bouquets) - 1, int(cur_bq_idx or 0))) if self.bouquets else 0
        self.slot_id = None
        self.osd_visible = True
        self.settings = speicher.get_settings()
        self.subs_on = bool(self.settings.get("subtitles", False))
        self.seen_marked = False
        self.is_paused = False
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
        self._last_vod_pos = 0
        self._last_vod_len = 0
        self._pos_tick_cnt = 0
        self._ff_vod_mode = False
        self._ff_base_sec = 0
        self._ff_started_ts = 0.0
        self._player_logo_url = ""
        self._cur_eng_tag = ""
        self.prev_service = self.session.nav.getCurrentlyPlayingServiceReference()
        self.cur_prog = None

        self["bar_top_bg"] = Label("")
        self["bar_bg"] = Label("")
        self["bar_line"] = Label("")
        self["picon_bg"] = Label("")
        self["player_logo"] = Pixmap()
        self["sep1"] = Label("")
        self["sep2"] = Label("")
        self["sep3"] = Label("")
        self["ch_name"] = Label("")
        self["ch_res"] = Label("")
        self["rec_badge"] = Label("")
        self["eng_badge"] = Label("")
        self["epg_now_time"] = Label("")
        self["epg_now_title"] = Label("")
        self["epg_now_rem"] = Label("")
        self["prog_bg"] = Label("")
        self["prog_fg"] = Label("")
        self["epg_next_time"] = Label("")
        self["epg_next_title"] = Label("")
        self["epg_next_dur"] = Label("")
        self["clock"] = Label("")
        self["date_wday"] = Label("")
        self["date_str"] = Label("")
        self["buf_info"] = Label("")
        self["sub_badge"] = Label("")

        self.player_picload = ePicLoad()
        self._player_pic_conn = connect_picload(self.player_picload, self._on_player_logo_decoded)

        self["actions"] = ActionMap(
            ["DMCPlayerActions", "OkCancelActions", "DirectionActions", "ColorActions", "ChannelSelectBaseActions", "MediaPlayerActions", "InfobarActions", "InfobarChannelSelection", "InfobarEPGActions", "InfobarSeekActions", "InfobarAudioSelectionActions", "InfobarSubtitleSelectionActions", "LineaRecActions"],
            {
                "ok": self.toggle_osd,
                "cancel": self.exit_player,
                "stop": self.exit_player,
                "dmc_stop": self.exit_player,
                "up": boundFunction(self.zap, -1),
                "down": boundFunction(self.zap, 1),
                "openServiceList": self.open_channel_list,
                "nextBouquet": self.open_channel_list,
                "prevBouquet": self.open_channel_list,
                "left": self.seek_back,
                "right": self.seek_fwd,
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
                "red": self.exit_player,
                "info": self.show_event_detail,
                "showEventInfo": self.show_event_detail,
                "rec": self.toggle_rec,
                "timers": self.open_timers,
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

        self.__ev_tracker = ServiceEventTracker(
            screen=self,
            eventmap={
                iPlayableService.evStart: self._on_ev_start,
                iPlayableService.evUpdatedInfo: self._on_ev_updated_info,
                iPlayableService.evSeekableStatusChanged: self._on_seekable_changed,
                iPlayableService.evVideoSizeChanged: self._on_video_size,
                iPlayableService.evSubtitleListChanged: self._apply_subtitles,
                iPlayableService.evEOF: self._on_eof,
            },
        )

        self.hide_timer = make_timer()
        self._hide_conn = connect_timer(self.hide_timer, self._hide_osd)

        self.tick_timer = make_timer()
        self._tick_conn = connect_timer(self.tick_timer, self._tick)

        self.seen_timer = make_timer()
        self._seen_conn = connect_timer(self.seen_timer, self._mark_current_seen)
        self._smart_sess = None
        self._smart_url = ""
        self._last_switch_ts = 0.0
        self._stopped_for_standby = False
        mc_store.register_active_player(self)

        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._cleanup)

    def cancel_edit(self):
        self.close(False)

    def _on_ready(self):
        self.tick_timer.start(1000, False)
        self._start_current()

    def _start_current(self, keep_smart=False):
        if not self.channels or self.pos < 0 or self.pos >= len(self.channels):
            return
        ch = self.channels[self.pos]
        self.seen_marked = False
        self.is_paused = False
        self._pending_resume_sec = int(self.resume_sec or 0)
        self.resume_sec = 0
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
        self._last_vod_pos = 0
        self._last_vod_len = 0
        self._pos_tick_cnt = 0
        self._ff_vod_mode = False
        self._ff_base_sec = 0
        self._ff_started_ts = 0.0
        self.seen_timer.stop()
        if ch.get("type") in ("vod", "series", "local"):
            self.seen_timer.start(15000, True)

        # 1-Connection-Schutz: Laufenden Enigma2-Stream & alle Puffer-Verbindungen hart beenden,
        # BEVOR eine neue Anfrage an den IPTV-Server aufgebaut wird!
        try:
            self.session.nav.stopService()
        except Exception:
            pass
        if self.slot_id:
            puffer.stop_slot(self.slot_id)
            self.slot_id = None
        puffer.stop_all()

        raw_url = ch.get("url") or ""
        is_local = (ch.get("type") == "local" or raw_url.startswith("/"))
        st_cfg = speicher.get_settings()
        engine = st_cfg.get("engine", "auto")
        is_live = (ch.get("type", "live") == "live")
        if not keep_smart or self._smart_sess is None or self._smart_url != raw_url:
            self._smart_url = raw_url
            self._smart_sess = smart_player.SmartPlaybackSession(
                url=raw_url,
                is_live=is_live,
                is_audio=False,
                name=ch.get("name", ""),
                hint=ch.get("cat_name", ""),
                preferred_engine=engine,
                hls_ffmpeg_pref=bool(st_cfg.get("hls_ffmpeg", True)),
            )
        cand = self._smart_sess.current()
        self._smart_sess.mark_started()

        if is_local:
            play_url = raw_url
            ext_lbl = os.path.splitext(raw_url)[1].lstrip(".").upper() or "FILE"
            eng_tag = "%s · %s" % (ext_lbl, cand["label"])
        elif not is_live:
            if cand.get("force_ffmpeg"):
                self._ff_vod_mode = True
                self._ff_base_sec = max(0, int(self._pending_resume_sec or 0))
                self._pending_resume_sec = 0
                self._ff_started_ts = time.time()
                self._last_vod_pos = self._ff_base_sec
                play_url, self.slot_id, _is_ts = puffer.registrieren(
                    raw_url, max(4, self.buffer_mb), is_live=False, use_ffmpeg=True, force_ffmpeg=True, start_sec=self._ff_base_sec
                )
            else:
                # VOD/Serien ueber HTTP-Range-faehigen RAM-Ringpuffer abspielen (206 Partial Content + Reconnect)
                play_url, self.slot_id, _is_ts = puffer.registrieren(raw_url, self.buffer_mb, is_live=False, use_ffmpeg=False)
            eng_tag = cand["label"]
        else:
            play_url, self.slot_id, _is_ts = puffer.registrieren(
                raw_url,
                self.buffer_mb,
                is_live=True,
                use_ffmpeg=bool(cand.get("use_ffmpeg")),
                force_ffmpeg=bool(cand.get("force_ffmpeg")),
            )
            eng_tag = cand["label"]

        self._cur_eng_tag = eng_tag + (" · Live" if is_live else (" · Lokal" if is_local else " · VOD"))
        self["ch_name"].setText(i18n.u8(ch.get("name", "")))
        self["ch_res"].setText(self._cur_eng_tag)
        _es, _em = self._eng_short()
        self["eng_badge"].setText(_em or _es)
        self._load_player_logo(ch)
        self._refresh_epg_bar(ch)
        self._update_badges()
        self.show_osd()

        try:
            ref = smart_player.build_service_ref(cand, play_url, ch.get("name", ""))
            self.session.nav.playService(ref)
        except Exception as e:
            self["epg_now_title"].setText(i18n.T("stream_err") + " (%s)" % e)

        if not keep_smart and not is_local and ch.get("type", "live") in ("live", "vod", "series"):
            speicher.remember_recent(self.srv, ch)

    def switch_player_manual(self):
        if not self._smart_sess or not self._smart_sess.can_manual_switch():
            self.show_osd()
            return
        ch = self.channels[self.pos] if (self.channels and 0 <= self.pos < len(self.channels)) else {}
        if ch.get("type", "live") != "live" and self._last_vod_pos >= 5:
            self.resume_sec = int(self._last_vod_pos)
        cand = self._smart_sess.advance_manual()
        if not cand:
            return
        self._last_switch_ts = time.time()
        self._start_current(keep_smart=True)
        self["ch_res"].setText("» " + cand["label"])
        self.show_osd()

    def _switch_smart_player_auto(self, reason=""):
        if time.time() - getattr(self, "_last_switch_ts", 0.0) < 0.9:
            return False
        if not self._smart_sess or not self._smart_sess.can_auto_fallback():
            return False
        ch = self.channels[self.pos] if (self.channels and 0 <= self.pos < len(self.channels)) else {}
        if ch.get("type", "live") != "live" and self._last_vod_pos >= 5:
            self.resume_sec = int(self._last_vod_pos)
        cand = self._smart_sess.advance_auto()
        if not cand:
            return False
        self._last_switch_ts = time.time()
        self._start_current(keep_smart=True)
        self["ch_res"].setText("Auto » " + cand["label"])
        self.show_osd()
        return True

    def _load_player_logo(self, ch):
        lurl = (ch.get("logo") or "") if ch else ""
        if lurl == self._player_logo_url:
            return
        self._player_logo_url = lurl
        try:
            if self["player_logo"].instance is not None:
                self["player_logo"].instance.setPixmap(gPixmapPtr())
        except Exception:
            pass
        if lurl:
            iptv_api.fetch_logo_async(lurl, lambda u, path: run_ui(self._show_player_logo_if_match, u, path))

    def _show_player_logo_if_match(self, url, path):
        if url != self._player_logo_url or not os.path.exists(path):
            return
        try:
            sz = self["player_logo"].instance.size()
            self.player_picload.setPara((sz.width(), sz.height(), 1, 1, False, 1, "#001C2226"))
            self.player_picload.startDecode(i18n.u8(path))
        except Exception:
            pass

    def _on_player_logo_decoded(self, picInfo=None):
        try:
            ptr = self.player_picload.getData()
            if ptr is not None and self["player_logo"].instance is not None:
                self["player_logo"].instance.setPixmap(ptr)
        except Exception:
            pass

    def _refresh_epg_bar(self, ch):
        self["epg_now_time"].setText("")
        self["epg_now_title"].setText("—")
        self["epg_now_rem"].setText("")
        self["epg_next_time"].setText("")
        self["epg_next_title"].setText("")
        self["epg_next_dur"].setText("")
        self.cur_prog = None
        self.cur_progs = []
        if ch.get("type", "live") != "live":
            plot = (ch.get("plot") or "").strip()
            self["epg_now_title"].setText(i18n.u8(ch.get("name", "")) or (i18n.u8(plot[:75]) if plot else "VOD / Video"))
            if plot:
                self["epg_next_title"].setText(i18n.u8(plot[:80]))
            self._set_progress(0)
            return

        def worker():
            progs = EPG_STORE.get_programs(ch, self.srv)
            def apply():
                if not progs:
                    return
                self.cur_progs = progs
                self.cur_prog = progs[0]
                st, sp, t_str, title, _ = progs[0]
                self["epg_now_time"].setText(i18n.u8(t_str.split("-")[0].strip() if "-" in t_str else t_str))
                self["epg_now_title"].setText(i18n.u8(title))
                now = int(time.time())
                rem_m = max(0, int((sp - now) // 60))
                self["epg_now_rem"].setText("+%d min" % rem_m)
                pct = int(max(0, min(100, (now - st) * 100 / max(1, sp - st))))
                self._set_progress(pct)
                if len(progs) > 1:
                    st2, sp2, t2, title2, _ = progs[1]
                    self["epg_next_time"].setText(i18n.u8(t2.split("-")[0].strip() if "-" in t2 else t2))
                    self["epg_next_title"].setText(i18n.u8(title2))
                    dur2 = max(1, int((sp2 - st2) // 60))
                    self["epg_next_dur"].setText("%d min" % dur2)
            run_ui(apply)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _set_progress(self, pct):
        try:
            full_w = self["prog_bg"].instance.size().width()
            cur_h = self["prog_fg"].instance.size().height()
            w = max(2, int(full_w * max(0, min(100, pct)) / 100))
            self["prog_fg"].instance.resize(eSize(w, cur_h))
        except Exception:
            pass

    def _fmt_sec(self, sec):
        sec = max(0, int(sec))
        h = sec // 3600
        m = (sec % 3600) // 60
        s = sec % 60
        if h > 0:
            return "%d:%02d:%02d" % (h, m, s)
        return "%02d:%02d" % (m, s)

    def _update_vod_progress(self):
        try:
            ch = self.channels[self.pos] if self.channels else {}
            if ch.get("type", "live") == "live":
                return
            service = self.session.nav.getCurrentService()
            sk = service and service.seek()
            pos_s = 0
            len_s = 0
            if sk:
                rp = sk.getPlayPosition()
                rl = sk.getLength()
                if rp and rp[0] == 0:
                    pos_s = int(rp[1] // 90000)
                if rl and rl[0] == 0:
                    len_s = int(rl[1] // 90000)
            if pos_s > 0:
                self._last_vod_pos = pos_s
            if len_s > 0:
                self._last_vod_len = len_s
            t_txt = self._fmt_sec(pos_s)
            if self.is_paused:
                t_txt = "❚❚ " + t_txt
            self["epg_now_time"].setText(t_txt)
            self["epg_now_rem"].setText(self._fmt_sec(len_s) if len_s > 0 else "")
            pct = int(max(0, min(100, pos_s * 100 / max(1, len_s)))) if len_s > 0 else 0
            self._set_progress(pct)
        except Exception:
            pass

    def _tick(self):
        if mc_store.is_in_standby() or getattr(self, "_stopped_for_standby", False):
            return
        lt = time.localtime()
        self["clock"].setText(time.strftime("%H:%M", lt))
        if i18n.active_code() == "de":
            _wdays = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
            self["date_wday"].setText(_wdays[lt.tm_wday])
        else:
            self["date_wday"].setText(time.strftime("%A", lt))
        self["date_str"].setText(time.strftime("%d.%m.%Y", lt))
        self._update_badges()
        if self._smart_sess:
            sw, rsn = self._smart_sess.check_tick(
                self.session,
                is_paused=self.is_paused,
                buf_status=puffer.status(self.slot_id),
            )
            if sw and self._switch_smart_player_auto(rsn):
                return
        self._on_video_size()
        if self._pending_resume_sec > 0:
            self._try_apply_resume()
        elif self._resume_verify_ticks > 0:
            self._verify_resume_pos()
        if self.cur_prog:
            st, sp = self.cur_prog[0], self.cur_prog[1]
            now = int(time.time())
            rem_m = max(0, int((sp - now) // 60))
            self["epg_now_rem"].setText("+%d min" % rem_m)
            pct = int(max(0, min(100, (now - st) * 100 / max(1, sp - st))))
            self._set_progress(pct)
        else:
            self._update_vod_progress()
            self._check_vdec_freeze()
            self._pos_tick_cnt += 1
            if self._pos_tick_cnt >= 5:
                self._pos_tick_cnt = 0
                self._save_cur_pos(force=False)

    def _read_vdec_sample(self):
        v_frames = -1
        v_pts = ""
        pcr_pts = -1
        try:
            with open("/sys/class/vdec/vdec_status", "r") as f:
                for line in f:
                    if "frame count" in line:
                        parts = line.split(":", 1)
                        if len(parts) == 2:
                            v_frames = int(parts[1].strip())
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
        try:
            now = time.time()
            if (
                self.is_paused
                or self._pending_resume_sec > 0
                or self._resume_verify_ticks > 0
                or now < self._seek_grace_until
                or now < self._vdec_recover_until
                or self._last_vod_pos < 3
            ):
                self._vdec_stuck_ticks = 0
                self._vdec_last_pcr = -1
                return
            v_frames, v_pts, pcr_pts = self._read_vdec_sample()
            if pcr_pts < 0 or (v_frames < 0 and not v_pts):
                return
            same_video = ((v_frames >= 0 and v_frames == self._vdec_last_frames) and (not v_pts or v_pts == self._vdec_last_pts))
            if v_frames < 0 and v_pts:
                same_video = (v_pts == self._vdec_last_pts)
            pcr_moving = (self._vdec_last_pcr >= 0 and abs(pcr_pts - self._vdec_last_pcr) >= 22500)
            self._vdec_last_frames = v_frames
            self._vdec_last_pts = v_pts
            self._vdec_last_pcr = pcr_pts
            if same_video and pcr_moving:
                self._vdec_stuck_ticks += 1
                if self._vdec_stuck_ticks >= 3:
                    self._vdec_stuck_ticks = 0
                    self._vdec_recover_until = now + 12.0
                    self._vdec_last_pcr = -1
                    cur_pos = int(self._last_vod_pos or 0)
                    if abs(cur_pos - self._vdec_stuck_pos) <= 12 and (now - self._vdec_stuck_at) <= 45.0:
                        # Selber defekter HEVC-Frame erneut: kurz drueberspringen
                        self._vdec_stuck_pos = -999
                        self.seek_rel(6)
                    else:
                        self._vdec_stuck_pos = cur_pos
                        self._vdec_stuck_at = now
                        self.seek_rel(-5)
            else:
                self._vdec_stuck_ticks = 0
        except Exception:
            pass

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
            # Erst springen, wenn eAlsaOutput/Decoder nach Start stabil laufen (>= 2.5 Sek.)
            ready = bool(has_len and (can_seek or self._ev_info_ready) and cur_pts >= 225000)
            if not ready:
                if self._resume_tries >= 20:
                    self._pending_resume_sec = 0
                return
            target_s = int(self._pending_resume_sec)
            target_pts = target_s * 90000
            if has_len and target_pts >= rl[1]:
                self._pending_resume_sec = 0
                return
            delta = int(target_pts - cur_pts)
            ret = -1
            if delta > 0:
                ret = sk.seekRelative(1, delta)
            if ret != 0:
                ret = sk.seekTo(target_pts)
            if ret == 0 or self._resume_tries >= 12:
                self._pending_resume_sec = 0
                self._resume_verify_target = target_s
                self._resume_verify_ticks = 6
                self._resume_attempts += 1
                self._seek_grace_until = time.time() + 6.0
                self._last_vod_pos = target_s
                self._update_vod_progress()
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
            if not self.channels or self.pos < 0 or self.pos >= len(self.channels):
                return
            ch = self.channels[self.pos]
            if ch.get("type", "live") not in ("vod", "series", "local"):
                return
            if self._pending_resume_sec > 0 or self._resume_verify_ticks > 0:
                return
            if (not force) and time.time() < getattr(self, "_seek_grace_until", 0.0):
                return
            wk = speicher.watch_key(ch)
            if not wk:
                return
            pos_s = self._last_vod_pos
            len_s = self._last_vod_len
            if getattr(self, "_ff_vod_mode", False):
                pos_s = int(self._ff_base_sec + max(0.0, time.time() - self._ff_started_ts))
            else:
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
                self._last_vod_pos = pos_s
            if len_s > 0:
                self._last_vod_len = len_s
            speicher.set_resume(wk, pos_s, len_s, force=force)
        except Exception:
            pass

    def _eng_short(self):
        try:
            q = (self._cur_eng_tag or "").split(" ")
            num = q[0] if q else ""
            name = q[2] if len(q) > 2 else ""
            kurz = {"GStreamer": "GST", "FFmpeg": "FFM", "ExtePlayer": "EXT",
                    "eServiceMP3": "GST", "Lokal": "LOK"}.get(name, name[:3].upper())
            return (num, kurz)
        except Exception:
            return ("", "")

    def _update_badges(self):
        st = puffer.status(self.slot_id)
        if st and not st[3]:
            b_mb, m_mb, kbps, _ = st
            pct = int(min(100, round((b_mb * 100.0) / max(1, m_mb))))
            txt = "%d %% · %d MB" % (pct, int(m_mb))
            if kbps > 1:
                txt = "%d %% · %d KB/s" % (pct, int(kbps))
            self["buf_info"].setText(txt)
        else:
            self["buf_info"].setText(i18n.T("buf_label_direct"))
        sub_txt = i18n.T("sub_on" if self.subs_on else "sub_off")
        ch = self.channels[self.pos] if (self.channels and 0 <= self.pos < len(self.channels)) else None
        cur_rec = aufnahmen.is_recording_channel(ch) if ch else None
        if cur_rec:
            el = max(0, int(time.time() - cur_rec["started_at"]))
            mb = cur_rec.get("bytes", 0) / (1024.0 * 1024.0)
            self["rec_badge"].setText("● REC")
            self["sub_badge"].setText("● REC %02d:%02d (%.0f MB) · %s" % (el // 60, el % 60, mb, sub_txt))
        else:
            ac = aufnahmen.active_count()
            if ac > 0:
                self["rec_badge"].setText("● REC (%d)" % ac)
                self["sub_badge"].setText("● REC (%d) · %s" % (ac, sub_txt))
            else:
                self["rec_badge"].setText("")
                self["sub_badge"].setText(sub_txt)

    def toggle_rec(self):
        if not self.channels or self.pos < 0 or self.pos >= len(self.channels):
            return
        ch = self.channels[self.pos]
        if ch.get("type", "live") == "live":
            title = self.cur_prog[3] if self.cur_prog else ""
            desc = self.cur_prog[4] if self.cur_prog else ""
            job, state = aufnahmen.toggle_live_recording(ch, title=title, desc=desc)
            self._update_badges()
            self.show_osd()
            if state == "started" and job:
                self.session.open(MessageBox, i18n.T("rec_started") % os.path.basename(job["path"]), MessageBox.TYPE_INFO, timeout=2)
            elif state == "stopped" and job:
                self.session.open(MessageBox, i18n.T("rec_stopped") % os.path.basename(job["path"]), MessageBox.TYPE_INFO, timeout=2)
        elif ch.get("type") == "local" or (ch.get("url") or "").startswith("/"):
            return
        else:
            job, state = aufnahmen.start_vod_download(ch, srv=self.srv, info=ch.get("_vod_info"))
            self._update_badges()
            self.show_osd()
            if state == "started" and job:
                self.session.open(MessageBox, i18n.T("dl_started") % (os.path.dirname(job["path"]), os.path.basename(job["path"])), MessageBox.TYPE_INFO, timeout=2)
            else:
                self.session.open(MessageBox, i18n.T("rec_exists"), MessageBox.TYPE_INFO, timeout=2)

    def open_timers(self):
        self.session.open(LineaTimerManagerScreen)

    def show_event_detail(self):
        if not self.channels or self.pos < 0 or self.pos >= len(self.channels):
            return
        ch = self.channels[self.pos]
        self.session.open(LineaEventInfoScreen, ch, self.srv, self.cur_progs)

    def _on_ev_start(self):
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
        try:
            w = 0
            h = 0
            fr = 0
            service = self.session.nav.getCurrentService()
            info = service and service.info()
            if info:
                w = int(info.getInfo(iServiceInformation.sVideoWidth) or 0)
                h = int(info.getInfo(iServiceInformation.sVideoHeight) or 0)
                fr = int(info.getInfo(iServiceInformation.sFrameRate) or 0)
            if w <= 0 or h <= 0:
                try:
                    with open("/sys/class/video/frame_width", "r") as fw:
                        w = int(fw.read().strip() or 0)
                    with open("/sys/class/video/frame_height", "r") as fh:
                        h = int(fh.read().strip() or 0)
                except Exception:
                    pass
            if w <= 0 or h <= 0:
                try:
                    with open("/proc/stb/vmpeg/0/xres", "r") as fx:
                        w = int(fx.read().strip(), 16)
                    with open("/proc/stb/vmpeg/0/yres", "r") as fy:
                        h = int(fy.read().strip(), 16)
                except Exception:
                    pass
            if fr <= 0:
                try:
                    with open("/proc/stb/vmpeg/0/frame_rate", "r") as ffr:
                        fr = int(ffr.read().strip() or 0)
                except Exception:
                    pass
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
            cnt = sub.getNumberOfSubtitleTracks() or 0
            if not self.subs_on or cnt <= 0:
                self.setSubtitlesEnable(False)
            else:
                self.selected_subtitle = 0
                self.setSubtitlesEnable(True)
        except Exception:
            pass

    def toggle_subtitles(self):
        self.subs_on = not self.subs_on
        s = speicher.get_settings()
        s["subtitles"] = self.subs_on
        speicher.save_settings(s)
        self._apply_subtitles()
        self._update_badges()
        self.show_osd()

    def _mark_current_seen(self):
        if self.seen_marked or not self.channels:
            return
        ch = self.channels[self.pos]
        wk = speicher.watch_key(ch)
        if wk:
            speicher.mark_seen(wk, True)
            if ch.get("series_id"):
                speicher.mark_seen("ser_%s" % ch["series_id"], True)
            self.seen_marked = True
            if self.on_seen_cb:
                try:
                    self.on_seen_cb()
                except Exception:
                    pass

    def lockShow(self):
        self._show_locked = getattr(self, "_show_locked", 0) + 1
        self.show_osd()
        try:
            self.hide_timer.stop()
        except Exception:
            pass

    def unlockShow(self):
        self._show_locked = max(0, getattr(self, "_show_locked", 0) - 1)
        if self._show_locked == 0 and self.osd_visible:
            try:
                self.hide_timer.stop()
                self.hide_timer.start(5000, True)
            except Exception:
                pass

    def doShow(self):
        self.show_osd()

    def doEofInternal(self, playing):
        if mc_store.is_in_standby() or getattr(self, "_stopped_for_standby", False):
            return
        try:
            if self._smart_sess and self._smart_sess.should_fallback_on_eof(self._last_vod_pos):
                if self._switch_smart_player_auto("EOF"):
                    return
            ch = self.channels[self.pos] if (self.channels and 0 <= self.pos < len(self.channels)) else {}
            if ch.get("type", "live") == "live":
                if time.time() - getattr(self, "_last_switch_ts", 0.0) >= 1.2:
                    self._last_switch_ts = time.time()
                    self._start_current(keep_smart=True)
            else:
                if self._last_vod_len > 90 and self._last_vod_pos < self._last_vod_len - 45:
                    self._save_cur_pos(force=True)
                else:
                    wk = speicher.watch_key(ch)
                    if wk:
                        speicher.clear_resume(wk)
                    self._on_eof()
                    if ch.get("type") == "local" and aufnahmen.is_nondefault_browse_dir(os.path.dirname(i18n.to_unicode(ch.get("url") or ""))):
                        self.close(self.pos)
                        return
                self.show_osd()
                self.hide_timer.stop()
        except Exception:
            pass

    def _on_eof(self):
        self._mark_current_seen()

    def zap(self, delta):
        if not self.channels:
            return
        ch = self.channels[self.pos]
        if ch.get("type", "live") != "live":
            return
        self.pos = (self.pos + delta) % len(self.channels)
        self._start_current()

    def open_channel_list(self, *_args):
        if not self.bouquets:
            return
        ch = self.channels[self.pos] if (self.channels and 0 <= self.pos < len(self.channels)) else None
        cur_url = ch.get("url", "") if ch else ""
        def on_picked(res):
            if not res:
                return
            new_chs, new_pos, new_bq_idx = res
            if not new_chs:
                return
            self.channels = list(new_chs)
            self.pos = max(0, min(len(self.channels) - 1, int(new_pos)))
            self.cur_bq_idx = new_bq_idx
            self._start_current()
        self.session.openWithCallback(
            on_picked,
            LineaQuickZapScreen,
            self.srv,
            self.bouquets,
            self.cur_bq_idx,
            cur_url,
        )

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
        self._save_cur_pos(force=True)
        self._update_vod_progress()
        self.show_osd()
        if self.is_paused:
            try:
                self.hide_timer.stop()
            except Exception:
                pass

    def resume_play(self):
        if self.is_paused:
            self.toggle_pause()

    def seek_rel(self, sec, *_args):
        ch = self.channels[self.pos] if self.channels else {}
        if ch.get("type", "live") == "live":
            self.show_osd()
            return
        if getattr(self, "_ff_vod_mode", False):
            cur_p = int(self._ff_base_sec + max(0.0, time.time() - self._ff_started_ts))
            self.resume_sec = max(0, cur_p + int(sec))
            self._last_switch_ts = time.time()
            self._start_current(keep_smart=True)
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
            try:
                self.doSeekRelative(int(sec) * 90000)
            except Exception:
                pass
        self._seek_grace_until = time.time() + 2.0
        self._vdec_stuck_ticks = 0
        self._vdec_last_pcr = -1
        self._update_vod_progress()
        self.show_osd()

    def seek_back(self):
        self.seek_rel(-15)

    def seek_fwd(self):
        self.seek_rel(30)

    _OSD_WIDGETS = (
        "bar_top_bg", "bar_bg", "bar_line", "picon_bg", "player_logo", "sep1", "sep2", "sep3",
        "ch_name", "ch_res", "rec_badge", "eng_badge",
        "epg_now_time", "epg_now_title", "epg_now_rem", "prog_bg", "prog_fg",
        "epg_next_time", "epg_next_title", "epg_next_dur",
        "clock", "date_wday", "date_str", "buf_info", "sub_badge",
    )

    def show_osd(self):
        _hide_system_infobar()
        self.osd_visible = True
        for k in self._OSD_WIDGETS:
            self[k].show()
        self.hide_timer.stop()
        self.hide_timer.start(5000, True)

    def _hide_osd(self):
        _hide_system_infobar()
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
        self.close(self.pos)

    def _on_enter_standby(self):
        self._stopped_for_standby = True
        self._save_cur_pos(force=True)
        try:
            self.hide_timer.stop()
            self.tick_timer.stop()
            self.seen_timer.stop()
        except Exception:
            pass
        try:
            if self.slot_id:
                puffer.stop_slot(self.slot_id)
                self.slot_id = None
            puffer.stop_all()
            self.session.nav.stopService()
        except Exception:
            pass

    def _cleanup(self):
        mc_store.unregister_active_player(self)
        self._save_cur_pos(force=True)
        try:
            self.hide_timer.stop()
            self.tick_timer.stop()
            self.seen_timer.stop()
        except Exception:
            pass
        if self.slot_id:
            puffer.stop_slot(self.slot_id)
            self.slot_id = None
        puffer.stop_all()
        try:
            self.session.nav.stopService()
            if self.prev_service and not mc_store.is_in_standby():
                ps = ""
                try:
                    ps = (self.prev_service.toString() or "").lower()
                except Exception:
                    ps = ""
                # Keinen HTTP/IPTV-Hintergrundstream reaktivieren (verhindert Doppel-Connection!)
                if "http%3a" not in ps and "https%3a" not in ps and "http:" not in ps and "https:" not in ps:
                    self.session.nav.playService(self.prev_service)
        except Exception:
            pass


# ================================================================ Serien-Folgen Screen
class LineaSeriesScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, srv, serie, buffer_mb=4, on_change_cb=None):
        self.skin = ui_skin.build_list_skin("LineaSeriesScreen")
        Screen.__init__(self, session)
        self.srv = srv
        self.serie = serie
        self.buffer_mb = buffer_mb
        self.on_change_cb = on_change_cb
        self.episodes = []

        s_title = i18n.u8(serie.get("name", "Serie"))
        if self.srv and speicher.is_fav(self.srv, self.serie):
            s_title = "* " + s_title
        self["title"] = Label(s_title)
        self["sub"] = Label(i18n.T("series_loading"))
        self["hint"] = Label(i18n.T("series_hint"))
        lw = ui_skin.desktop_wh()[0] - ui_skin.sx(228)
        self["list"] = LineaList(lw, ui_skin.sy(54), font_big=24, font_small=18)
        self["list"].set_focused(True)
        self["list"].onSelectionChanged.append(self._schedule_ep_detail)
        self.ep_timer = make_timer()
        self._ep_tconn = connect_timer(self.ep_timer, self._update_ep_detail)

        self["actions"] = ActionMap(
            ["OkCancelActions", "ColorActions", "DirectionActions", "LineaRecActions", "EPGSelectActions"],
            {
                "ok": self.play_selected,
                "cancel": self.close,
                "red": self.close,
                "green": self.download_selected,
                "rec": self.download_selected,
                "timers": self.open_timers,
                "yellow": self.toggle_series_fav,
                "blue": self.toggle_seen,
                "info": self.show_ep_info,
                "up": self["list"].up,
                "down": self["list"].down,
                "left": self["list"].pageUp,
                "right": self["list"].pageDown,
            },
            -1,
        )
        self.onLayoutFinish.append(self._load)
        self.onClose.append(lambda: self.ep_timer.stop())

    def _load(self):
        def worker():
            try:
                eps = iptv_api.load_series_episodes(self.srv, self.serie.get("series_id", ""))
                # Serien-Hauptbeschreibung ebenfalls auf Deutsch sicherstellen
                iptv_api.ensure_item_plot_de(self.serie, srv=self.srv)
            except Exception:
                eps = []
            def done():
                self.episodes = eps
                if not eps:
                    self["sub"].setText(i18n.T("series_none"))
                    self["list"].set_items([])
                    return
                self["sub"].setText("%d Folgen" % len(eps))
                self._refresh_list(0)
                self._schedule_ep_detail()
            run_ui(done)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _schedule_ep_detail(self):
        self.ep_timer.stop()
        self.ep_timer.start(160, True)

    def _format_ep_sub(self, ep):
        cnt_s = "%d Folgen" % len(self.episodes)
        if not ep:
            return cnt_s
        parts = [cnt_s]
        if ep.get("duration"):
            parts.append(i18n.to_unicode(ep["duration"]))
        p_txt = i18n.to_unicode(ep.get("plot") or self.serie.get("plot") or "").replace("\n", " ").strip()
        if p_txt:
            if len(p_txt) > 105:
                p_txt = p_txt[:105].rsplit(" ", 1)[0] + " …"
            parts.append(p_txt)
        return i18n.u8("  ·  ".join(parts))

    def _update_ep_detail(self):
        cur = self["list"].current_raw()
        ep = (cur or {}).get("ep")
        if not ep:
            return
        self["sub"].setText(self._format_ep_sub(ep))
        if ep.get("_plot_de_done"):
            return

        def _w_ep():
            iptv_api.ensure_item_plot_de(ep, srv=self.srv)

            def _apply_ep():
                now_c = self["list"].current_raw()
                if now_c and now_c.get("ep") is ep:
                    self["sub"].setText(self._format_ep_sub(ep))

            run_ui(_apply_ep)

        th = threading.Thread(target=_w_ep)
        th.daemon = True
        th.start()

    def show_ep_info(self):
        cur = self["list"].current_raw()
        ep = (cur or {}).get("ep")
        if not ep:
            return
        iptv_api.ensure_item_plot_de(ep, srv=self.srv)
        p_txt = i18n.to_unicode(ep.get("plot") or self.serie.get("plot") or "Keine Beschreibung vorhanden.").strip()
        hdr = i18n.to_unicode(ep.get("name") or self.serie.get("name") or "Folge")
        if ep.get("duration"):
            hdr = "%s  (%s)" % (hdr, i18n.to_unicode(ep["duration"]))
        self.session.open(MessageBox, i18n.u8("%s\n\n%s" % (hdr, p_txt)), MessageBox.TYPE_INFO)

    def _refresh_list(self, keep_idx=None):
        if keep_idx is None:
            keep_idx = self["list"].getSelectedIndex()
        res_map = speicher.all_resumes()
        rows = []
        for ep in self.episodes:
            wk = speicher.watch_key(ep)
            seen = speicher.is_seen(wk)
            rsec = res_map.get(wk, 0)
            if rsec >= 15:
                pref = "▶ %s · " % i18n.u8(speicher.fmt_resume(rsec))
            elif seen:
                pref = "√  "
            else:
                pref = "     "
            rows.append({"label": i18n.u8(pref) + i18n.u8(ep.get("name", "")), "ep": ep})
        self["list"].set_items(rows, keep_index=max(0, keep_idx))

    def play_selected(self):
        cur = self["list"].current_raw()
        if not cur:
            return
        idx = self["list"].getSelectedIndex()
        ep = cur.get("ep") or (self.episodes[idx] if idx < len(self.episodes) else {})
        def _launch(rsec):
            self.session.openWithCallback(
                self._after_play,
                LineaPlayerScreen,
                self.episodes,
                idx,
                self.srv,
                self.buffer_mb,
                self._on_seen,
                resume_sec=rsec,
            )
        ask_resume_and_play(self.session, ep, _launch)

    def _on_seen(self):
        if self.on_change_cb:
            self.on_change_cb()

    def _after_play(self, _res=None):
        self._refresh_list()
        if self.on_change_cb:
            self.on_change_cb()

    def toggle_seen(self):
        cur = self["list"].current_raw()
        if not cur:
            return
        ep = cur["ep"]
        wk = speicher.watch_key(ep)
        an = speicher.toggle_seen(wk)
        if an and ep.get("series_id"):
            speicher.mark_seen("ser_%s" % ep["series_id"], True)
        self._refresh_list()
        if self.on_change_cb:
            self.on_change_cb()
        self.session.open(
            MessageBox,
            i18n.T("watched_on" if an else "watched_off"),
            MessageBox.TYPE_INFO,
            timeout=2,
        )

    def toggle_series_fav(self):
        if not self.srv or not self.serie:
            return
        an = speicher.toggle_fav(self.srv, self.serie)
        sname = i18n.u8(self.serie.get("name", "Serie"))
        self["title"].setText(("* " + sname) if an else sname)
        if self.on_change_cb:
            self.on_change_cb()
        self.session.open(MessageBox, i18n.T("fav_added" if an else "fav_removed"), MessageBox.TYPE_INFO, timeout=2)

    def download_selected(self):
        cur = self["list"].current_raw()
        if not cur:
            return
        ep = cur["ep"]
        if not ep.get("url"):
            return
        ep_dl = dict(ep)
        sname = self.serie.get("name") or ""
        if sname and sname not in (ep.get("name") or ""):
            ep_dl["name"] = "%s - %s" % (sname, ep.get("name") or "")
        if not ep_dl.get("logo") and self.serie.get("logo"):
            ep_dl["logo"] = self.serie["logo"]
        if not ep_dl.get("plot") and self.serie.get("plot"):
            ep_dl["plot"] = self.serie["plot"]
        job, state = aufnahmen.start_vod_download(ep_dl, srv=self.srv)
        if state == "started" and job:
            self.session.open(MessageBox, i18n.T("dl_started") % (os.path.dirname(job["path"]), os.path.basename(job["path"])), MessageBox.TYPE_INFO, timeout=2)
        else:
            self.session.open(MessageBox, i18n.T("rec_exists"), MessageBox.TYPE_INFO, timeout=2)

    def open_timers(self):
        self.session.open(LineaTimerManagerScreen)

    def _load_local_recordings(self, focus_col1=True, keep_idx=None):
        self.viewing_rec = True
        self._tick_clock()
        self._cur_view_is_vod_series = False
        self._cur_raw_vod_items = None
        self.search_filter = ""
        cur_dir = aufnahmen.get_browse_dir()
        movies = aufnahmen.scan_local_movies(cur_dir)
        nav_entry = {
            "name": "...   [%s]" % i18n.to_unicode(cur_dir),
            "type": "nav_dir",
            "url": "",
            "logo": "",
            "epg_id": "",
            "cat_name": i18n.T("cat_dir_switch"),
            "plot": i18n.T("cat_dir_hint") % i18n.to_unicode(cur_dir),
            "_dir": cur_dir,
        }
        self.channels = [nav_entry] + movies
        self["col2_title"].setText("%s (%d)" % (i18n.T("cat_recordings"), len(movies)))
        default_keep = (1 if movies else 0) if keep_idx is None else keep_idx
        self._refresh_channel_rows(keep_index_override=default_keep)
        if focus_col1:
            self._set_focus_col(1)
        self._schedule_detail()

    def open_recordings(self):
        self._load_local_recordings(focus_col1=True)


# ================================================================ Kategorien-Filter Screen
class LineaCatFilterScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, srv, all_cats, on_save_cb=None):
        self.skin = ui_skin.build_list_skin("LineaCatFilterScreen")
        Screen.__init__(self, session)
        self.srv = srv
        self.all_cats = list(all_cats or [])
        self.on_save_cb = on_save_cb
        self.h_cats = set(speicher.hidden_cats(srv))
        self.h_ch = set(speicher.hidden_channels(srv))
        self.cur_cat = None  # None = Kategorien-Ebene, dict = Sender in dieser Kategorie
        self.dirty = False
        self._cat_cursor = 0

        self["title"] = Label(i18n.T("cat_filter_title"))
        self["sub"] = Label("BLAU = Alle abwählen / anwählen   ·   GELB = Auswahl umkehren   ·   OK = Ein/Aus")
        self["hint"] = Label("OK=Ein/Aus · GELB=Umkehren · BLAU=Alle ab-/anwählen · >=Sender · GRÜN=Speichern")
        lw = ui_skin.desktop_wh()[0] - ui_skin.sx(228)
        self["list"] = LineaList(lw, ui_skin.sy(54), font_big=24, font_small=18)
        self["list"].set_focused(True)

        self["actions"] = ActionMap(
            ["OkCancelActions", "ColorActions", "DirectionActions", "ChannelSelectBaseActions"],
            {
                "ok": self.toggle_item,
                "green": self.save_and_close,
                "yellow": self.invert_selection,
                "blue": self.toggle_all_selection,
                "cancel": self.go_back,
                "red": self.discard_and_close,
                "up": self["list"].up,
                "down": self["list"].down,
                "nextBouquet": self["list"].pageUp,
                "prevBouquet": self["list"].pageDown,
                "right": self.enter_channels,
                "left": self.go_back,
            },
            -1,
        )
        self.onLayoutFinish.append(self._render)

    def invert_selection(self):
        idx = self["list"].getSelectedIndex()
        self.dirty = True
        if self.cur_cat is None:
            for c in self.all_cats:
                nm = c["name"]
                if nm in self.h_cats:
                    self.h_cats.remove(nm)
                else:
                    self.h_cats.add(nm)
        else:
            for ch in self.cur_cat["items"]:
                k = speicher.item_key(ch)
                if k in self.h_ch:
                    self.h_ch.remove(k)
                else:
                    self.h_ch.add(k)
        self._render(keep=idx)

    def toggle_all_selection(self):
        """Wählt mit 1 Klick ALLE ab (damit man schnell nur seine Wunsch-Kategorien anhaken kann) bzw. wieder alle an."""
        idx = self["list"].getSelectedIndex()
        self.dirty = True
        if self.cur_cat is None:
            all_names = set(c["name"] for c in self.all_cats)
            if len(self.h_cats) >= len(all_names):
                self.h_cats.clear()
            else:
                self.h_cats = set(all_names)
        else:
            cat_keys = set(speicher.item_key(ch) for ch in self.cur_cat["items"])
            if cat_keys and cat_keys.issubset(self.h_ch):
                self.h_ch.difference_update(cat_keys)
            else:
                self.h_ch.update(cat_keys)
        self._render(keep=idx)

    def _render(self, keep=0):
        rows = []
        if self.cur_cat is None:
            self["title"].setText(i18n.T("cat_filter_title"))
            for c in self.all_cats:
                off = c["name"] in self.h_cats
                if c.get("lazy") and not c.get("loaded"):
                    lbl = "%s  %s" % ("x" if off else "√", c["name"])
                else:
                    lbl = "%s  %s (%d)" % ("x" if off else "√", c["name"], len(c["items"]))
                rows.append({"label": lbl, "cat": c})
        else:
            self["title"].setText(i18n.T("cat_chan_title") % i18n.u8(self.cur_cat["name"]))
            for ch in self.cur_cat["items"]:
                k = speicher.item_key(ch)
                off = k in self.h_ch
                lbl = "%s  %s" % ("x" if off else "√", ch["name"])
                rows.append({"label": lbl, "ch": ch, "key": k})
        self["list"].set_items(rows, keep_index=keep)

    def toggle_item(self):
        cur = self["list"].current_raw()
        if not cur:
            return
        idx = self["list"].getSelectedIndex()
        self.dirty = True
        if self.cur_cat is None:
            nm = cur["cat"]["name"]
            if nm in self.h_cats:
                self.h_cats.remove(nm)
            else:
                self.h_cats.add(nm)
        else:
            k = cur["key"]
            if k in self.h_ch:
                self.h_ch.remove(k)
            else:
                self.h_ch.add(k)
        self._render(keep=idx)

    def enter_channels(self):
        if self.cur_cat is not None:
            return
        cur = self["list"].current_raw()
        if cur and cur.get("cat"):
            cat = cur["cat"]
            self._cat_cursor = self["list"].getSelectedIndex()
            if cat.get("lazy") and not cat.get("loaded"):
                self["title"].setText("%s · Lade …" % i18n.u8(cat["name"]))
                self["list"].set_items([])
                srv_ref = self.srv

                def _w_ec():
                    iptv_api.ensure_category_loaded(srv_ref, cat)

                    def _d_ec():
                        self.cur_cat = cat
                        self._render(keep=0)

                    run_ui(_d_ec)

                th = threading.Thread(target=_w_ec)
                th.daemon = True
                th.start()
                return
            self.cur_cat = cat
            self._render(keep=0)

    def go_back(self):
        if self.cur_cat is not None:
            self.cur_cat = None
            self._render(keep=self._cat_cursor)
        elif self.dirty:
            self.save_and_close()
        else:
            self.close(False)

    def discard_and_close(self):
        if self.cur_cat is not None:
            self.cur_cat = None
            self._render(keep=self._cat_cursor)
        else:
            self.close(False)

    def save_and_close(self):
        speicher.save_hidden(self.srv, self.h_cats, self.h_ch)
        if self.on_save_cb:
            try:
                self.on_save_cb()
            except Exception:
                pass
        self.close(True)


# ================================================================ Server-Verwaltung Screen
class LineaServerScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, on_changed_cb):
        self.skin = ui_skin.build_list_skin("LineaServerScreen")
        Screen.__init__(self, session)
        self.on_changed_cb = on_changed_cb

        self["title"] = Label(i18n.T("srv_title"))
        self["sub"] = Label("OK = Aktivieren / Aktionen   ·   EXIT = Zurück")
        self["hint"] = Label("ROT = Bearbeiten / Löschen   ·   OK = Auswählen")
        lw = ui_skin.desktop_wh()[0] - ui_skin.sx(228)
        self["list"] = LineaList(lw, ui_skin.sy(54), font_big=24, font_small=18)
        self["list"].set_focused(True)

        self["actions"] = ActionMap(
            ["OkCancelActions", "ColorActions", "DirectionActions"],
            {
                "ok": self.select_item,
                "cancel": self.close,
                "up": self["list"].up,
                "down": self["list"].down,
                "red": self.context_item,
            },
            -1,
        )
        self.onLayoutFinish.append(self._render)

    def _render(self):
        srvs = speicher.servers_all()
        act = speicher.server_active_index()
        rows = []
        for i, s in enumerate(srvs):
            prefix = "√  " if i == act else "     "
            detail = s.get("m3u_url") or ("%s (%s)" % (s.get("server", ""), s.get("username", "")))
            rows.append({"label": "%s%s  ·  %s" % (prefix, s.get("name", "Server"), detail), "idx": i, "srv": s})
        rows.append({"label": i18n.TU("srv_add"), "idx": -1})
        rows.append({"label": i18n.TU("srv_demo"), "idx": -2})
        self["list"].set_items(rows, keep_index=0)

    def select_item(self):
        cur = self["list"].current_raw()
        if not cur:
            return
        idx = cur["idx"]
        if idx == -2:
            speicher.server_add_or_update({"name": "Kodinerds TV", "m3u_url": speicher.KODINERDS_URL})
            self._finish_change()
            return
        if idx == -1:
            self._add_or_edit(-1, {})
            return
        # Server aktivieren
        speicher.server_activate(idx)
        self._finish_change()

    def context_item(self):
        cur = self["list"].current_raw()
        if not cur or cur["idx"] < 0:
            return
        idx = cur["idx"]
        srv = cur["srv"]
        opts = [
            (i18n.T("srv_act"), "act"),
            (i18n.T("srv_edit"), "edit"),
            (i18n.T("srv_del"), "del"),
        ]
        def picked(choice):
            if not choice:
                return
            act = choice[1]
            if act == "act":
                speicher.server_activate(idx)
                self._finish_change()
            elif act == "edit":
                self._add_or_edit(idx, srv)
            elif act == "del":
                speicher.server_delete(idx)
                self._render()
                if self.on_changed_cb:
                    self.on_changed_cb()
        self.session.openWithCallback(picked, ChoiceBox, title=i18n.u8(srv.get("name", "Server")), list=opts)

    def _add_or_edit(self, edit_idx, old):
        def done(saved=False):
            if saved:
                self._after_edit_saved()

        self.session.openWithCallback(done, LineaServerEditScreen, edit_idx, old)

    def _after_edit_saved(self):
        self._render()
        self._finish_change()

    def _finish_change(self):
        if self.on_changed_cb:
            self.on_changed_cb()
        self.close()


# ================================================================ Server Formular + Handy/PC Web-Eingabe
def _lan_ip():
    import socket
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


def _html_esc(txt):
    s = txt or ""
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


class LineaServerEditScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, edit_idx, old):
        self.skin = ui_skin.build_list_skin("LineaServerEditScreen")
        Screen.__init__(self, session)
        self.edit_idx = edit_idx
        old = dict(old or {})
        self.mode = "m3u" if old.get("m3u_url") else "xtream"
        self.data = {
            "server": old.get("server") or ("http://" if self.mode == "xtream" and edit_idx < 0 else ""),
            "m3u_url": old.get("m3u_url") or ("https://" if self.mode == "m3u" and edit_idx < 0 else ""),
            "username": old.get("username") or "",
            "password": old.get("password") or "",
            "name": old.get("name") or "",
        }

        self["title"] = Label(i18n.T("edit_title"))
        self["sub"] = Label(i18n.T("edit_sub"))
        self["hint"] = Label("GRÜN = Speichern   ·   EXIT = Abbrechen")
        lw = ui_skin.desktop_wh()[0] - ui_skin.sx(228)
        self["list"] = LineaList(lw, ui_skin.sy(54), font_big=24, font_small=18)
        self["list"].set_focused(True)

        self["actions"] = ActionMap(
            ["OkCancelActions", "ColorActions", "DirectionActions"],
            {
                "ok": self.activate,
                "cancel": self.cancel_edit,
                "up": self["list"].up,
                "down": self["list"].down,
                "left": self.toggle_mode_if_row0,
                "right": self.toggle_mode_if_row0,
                "green": self.save_server,
                "red": self.cancel_edit,
            },
            -1,
        )

        self._web_srv = None
        self._web_port = 0
        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._stop_web_helper)

    def cancel_edit(self):
        self.close(False)

    def _on_ready(self):
        self._start_web_helper()
        if self._web_port:
            self["hint"].setText(i18n.T("edit_web_hint") % (_lan_ip(), self._web_port))
        self._render(keep=1 if self.edit_idx >= 0 else 0)

    def _start_web_helper(self):
        try:
            try:
                from BaseHTTPServer import BaseHTTPRequestHandler, HTTPServer
                from SocketServer import ThreadingMixIn
                from urlparse import parse_qs
            except ImportError:
                from http.server import BaseHTTPRequestHandler, HTTPServer
                from socketserver import ThreadingMixIn
                from urllib.parse import parse_qs

            parent = self

            class _WebSrv(ThreadingMixIn, HTTPServer):
                daemon_threads = True
                allow_reuse_address = True

            class _WebH(BaseHTTPRequestHandler):
                def log_message(self, *a):
                    return

                def do_GET(self):
                    url_val = parent.data["m3u_url"] if parent.mode == "m3u" else parent.data["server"]
                    html = (
                        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
                        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                        "<title>Linea IPTV - Server</title>"
                        "<style>body{background:#070B14;color:#EDEFF2;font-family:sans-serif;max-width:520px;margin:24px auto;padding:16px}"
                        "h2{color:#3B82F6}label{display:block;margin:14px 0 4px;font-size:14px;color:#9CA3AF}"
                        "input,select{width:100%%;box-sizing:border-box;padding:12px;border-radius:8px;border:1px solid #1E293B;background:#0F172A;color:#fff;font-size:16px}"
                        "button{margin-top:18px;width:100%%;padding:14px;border:0;border-radius:8px;background:#3B82F6;color:#fff;font-size:17px;font-weight:bold;cursor:pointer}"
                        ".ok{background:#064E3B;border:1px solid #10B981;padding:12px;border-radius:8px;margin-bottom:14px}"
                        "</style></head><body>"
                        "<h2>Linea IPTV – Server einrichten</h2>"
                        "<form method='POST' action='/save'>"
                        "<label>Verbindungsart</label>"
                        "<select name='mode' onchange=\"document.getElementById('xtr').style.display=(this.value=='xtream'?'block':'none')\">"
                        "<option value='xtream' %s>Xtream Codes (Server, Benutzer, Passwort)</option>"
                        "<option value='m3u' %s>M3U / M3U8 Playlist-URL</option>"
                        "</select>"
                        "<label>Server / M3U URL</label>"
                        "<input name='url' value=\"%s\" placeholder='http://server:port oder https://.../liste.m3u' required>"
                        "<div id='xtr' style='display:%s'>"
                        "<label>Benutzername</label>"
                        "<input name='user' value=\"%s\" placeholder='Benutzername'>"
                        "<label>Passwort</label>"
                        "<input name='pass' value=\"%s\" placeholder='Passwort'>"
                        "</div>"
                        "<label>Anzeigename (optional)</label>"
                        "<input name='name' value=\"%s\" placeholder='z. B. Mein IPTV'>"
                        "<button type='submit'>Auf Dreambox speichern &amp; starten</button>"
                        "</form></body></html>"
                    ) % (
                        "selected" if parent.mode == "xtream" else "",
                        "selected" if parent.mode == "m3u" else "",
                        _html_esc(i18n.u8(url_val)),
                        "block" if parent.mode == "xtream" else "none",
                        _html_esc(i18n.u8(parent.data["username"])),
                        _html_esc(i18n.u8(parent.data["password"])),
                        _html_esc(i18n.u8(parent.data["name"])),
                    )
                    raw = i18n.u8(html)
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)

                def do_POST(self):
                    ln = int(self.headers.get("Content-Length") or "0")
                    body = self.rfile.read(min(ln, 16384)).decode("utf-8", "replace")
                    qs = parse_qs(body, keep_blank_values=True)
                    m = (qs.get("mode") or ["xtream"])[0]
                    u = (qs.get("url") or [""])[0].strip()
                    usr = (qs.get("user") or [""])[0].strip()
                    pwd = (qs.get("pass") or [""])[0].strip()
                    nm = (qs.get("name") or [""])[0].strip()

                    def apply_from_web():
                        parent.mode = "m3u" if m == "m3u" else "xtream"
                        if parent.mode == "m3u":
                            parent.data["m3u_url"] = u
                            parent.data["server"] = ""
                            parent.data["username"] = ""
                            parent.data["password"] = ""
                        else:
                            parent.data["server"] = u
                            parent.data["m3u_url"] = ""
                            parent.data["username"] = usr
                            parent.data["password"] = pwd
                        parent.data["name"] = nm
                        parent.save_server()

                    run_ui(apply_from_web)
                    raw_msg = i18n.u8(
                        "<!DOCTYPE html><html><head><meta charset='utf-8'></head>"
                        "<body style='background:#070B14;color:#4ADE80;font-family:sans-serif;text-align:center;padding:40px'>"
                        "<h2>Gespeichert!</h2><p style='color:#EDEFF2'>Die Liste wird jetzt auf der Dreambox geladen.</p>"
                        "</body></html>"
                    )
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw_msg)))
                    self.end_headers()
                    self.wfile.write(raw_msg)

            try:
                srv = _WebSrv(("0.0.0.0", 8989), _WebH)
            except Exception:
                srv = _WebSrv(("0.0.0.0", 0), _WebH)
            self._web_srv = srv
            self._web_port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever)
            t.daemon = True
            t.start()
        except Exception:
            self._web_srv = None
            self._web_port = 0

    def _stop_web_helper(self):
        srv = self._web_srv
        self._web_srv = None
        if srv is not None:
            def bye():
                try:
                    srv.shutdown()
                    srv.server_close()
                except Exception:
                    pass
            t = threading.Thread(target=bye)
            t.daemon = True
            t.start()

    def _rows_spec(self):
        rows = [
            {"id": "mode", "label": "%s:   %s" % (i18n.TU("edit_type"), i18n.TU("edit_type_m3u" if self.mode == "m3u" else "edit_type_xtream"))},
        ]
        if self.mode == "m3u":
            u = self.data["m3u_url"] or i18n.TU("edit_empty")
            rows.append({"id": "m3u_url", "label": "%s:   %s" % (i18n.TU("edit_m3u"), u)})
        else:
            s = self.data["server"] or i18n.TU("edit_empty")
            usr = self.data["username"] or i18n.TU("edit_empty")
            pwd = self.data["password"] or i18n.TU("edit_empty")
            rows.append({"id": "server", "label": "%s:   %s" % (i18n.TU("edit_host"), s)})
            rows.append({"id": "username", "label": "%s:   %s" % (i18n.TU("edit_user"), usr)})
            rows.append({"id": "password", "label": "%s:   %s" % (i18n.TU("edit_pass"), pwd)})
        nm = self.data["name"] or i18n.TU("edit_auto")
        rows.append({"id": "name", "label": "%s:   %s" % (i18n.TU("edit_name"), nm)})
        rows.append({"id": "save", "label": i18n.TU("edit_save_btn"), "active": True})
        return rows

    def _render(self, keep=0):
        rows = self._rows_spec()
        self["list"].set_active_index(len(rows) - 1)
        self["list"].set_items(rows, keep_index=max(0, min(keep, len(rows) - 1)))

    def toggle_mode_if_row0(self):
        cur = self["list"].current_raw()
        if not cur or cur.get("id") != "mode":
            return
        self.mode = "m3u" if self.mode == "xtream" else "xtream"
        if self.mode == "xtream" and not self.data["server"]:
            self.data["server"] = "http://"
        elif self.mode == "m3u" and not self.data["m3u_url"]:
            self.data["m3u_url"] = "https://"
        self._render(keep=0)

    def activate(self):
        cur = self["list"].current_raw()
        if not cur:
            return
        idx = self["list"].getSelectedIndex()
        fid = cur["id"]
        if fid == "mode":
            self.toggle_mode_if_row0()
            return
        if fid == "save":
            self.save_server()
            return

        titles = {
            "server": i18n.T("srv_url"),
            "m3u_url": i18n.T("srv_url"),
            "username": i18n.T("srv_user"),
            "password": i18n.T("srv_pass"),
            "name": i18n.T("srv_name"),
        }
        init_txt = self.data.get(fid, "")

        def done_kb(val):
            if val is not None:
                self.data[fid] = i18n.to_unicode(val).strip()
                self._render(keep=idx + 1)
            else:
                self._render(keep=idx)

        self.session.openWithCallback(done_kb, VirtualKeyBoard, title=titles.get(fid, ""), text=i18n.u8(init_txt))

    def save_server(self):
        if self.mode == "m3u":
            url = (self.data.get("m3u_url") or "").strip()
            if not url or url in ("http://", "https://"):
                self.session.open(MessageBox, i18n.T("edit_need_url"), MessageBox.TYPE_INFO)
                return
            prof = {
                "name": self.data.get("name", ""),
                "m3u_url": url,
                "server": "",
                "username": "",
                "password": "",
            }
        else:
            host = (self.data.get("server") or "").strip()
            if not host or host in ("http://", "https://"):
                self.session.open(MessageBox, i18n.T("edit_need_url"), MessageBox.TYPE_INFO)
                return
            prof = {
                "name": self.data.get("name", ""),
                "server": host,
                "username": self.data.get("username", ""),
                "password": self.data.get("password", ""),
                "m3u_url": "",
            }
        speicher.server_add_or_update(prof, edit_idx=self.edit_idx)
        self.close(True)


# ================================================================ Ordner-Explorer (DreamOS)
class LineaFolderScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, start_dir="/media", on_pick_cb=None, allow_default=True):
        self.skin = ui_skin.build_list_skin("LineaFolderScreen")
        Screen.__init__(self, session)
        self.cur_dir = i18n.u8(start_dir or "/media")
        if not os.path.isdir(self.cur_dir):
            self.cur_dir = i18n.u8("/media" if os.path.isdir("/media") else "/")
        self.on_pick_cb = on_pick_cb
        self.allow_default = allow_default

        self["title"] = Label(i18n.T("folder_title"))
        self["sub"] = Label(i18n.u8(self.cur_dir))
        self["hint"] = Label(i18n.T("folder_hint"))
        lw = ui_skin.desktop_wh()[0] - ui_skin.sx(228)
        self["list"] = LineaList(lw, ui_skin.sy(52), font_big=24, font_small=17)
        self["list"].set_focused(True)

        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions", "ColorActions", "ChannelSelectBaseActions"],
            {
                "up": self["list"].up,
                "down": self["list"].down,
                "upRepeated": self["list"].up,
                "downRepeated": self["list"].down,
                "nextBouquet": self["list"].pageUp,
                "prevBouquet": self["list"].pageDown,
                "ok": self._on_ok,
                "green": self._pick_current,
                "blue": self._pick_default,
                "cancel": lambda: self.close(None),
                "red": lambda: self.close(None),
            },
            -1,
        )
        self.onLayoutFinish.append(self._render)

    def _render(self):
        cur_u = i18n.to_unicode(self.cur_dir)
        self["sub"].setText(i18n.u8(cur_u))
        rows = [{"label": i18n.T("folder_pick_here") % i18n.u8(cur_u), "kind": "pick", "path": self.cur_dir}]
        norm = self.cur_dir.rstrip(i18n.u8("/")) or i18n.u8("/")
        if norm != i18n.u8("/"):
            parent = os.path.dirname(norm) or i18n.u8("/")
            rows.append({"label": i18n.T("folder_up") % i18n.u8(parent), "kind": "up", "path": parent})
        try:
            subdirs = []
            for fn in os.listdir(self.cur_dir):
                if fn in (".", ".."):
                    continue
                fp = os.path.join(self.cur_dir, fn)
                if os.path.isdir(fp):
                    subdirs.append(fn)
            subdirs.sort(key=lambda x: i18n.to_unicode(x).lower())
            for fn in subdirs:
                fp = os.path.join(self.cur_dir, fn)
                rows.append({"label": "📁  %s" % i18n.to_unicode(fn), "kind": "dir", "path": fp})
        except Exception:
            pass
        self["list"].set_items(rows, keep_index=1 if len(rows) > 1 and rows[1].get("kind") == "up" else 0)

    def _on_ok(self):
        cur = self["list"].current_raw()
        if not cur:
            return
        k = cur.get("kind")
        if k == "pick":
            self._pick_current()
        elif k in ("up", "dir"):
            np = cur.get("path")
            if np and os.path.isdir(np):
                self.cur_dir = np
                self._render()

    def _pick_current(self):
        chosen = self.cur_dir
        if self.on_pick_cb:
            self.on_pick_cb(chosen)
        self.close(chosen)

    def _pick_default(self):
        if not self.allow_default:
            return
        dflt = aufnahmen.ensure_rec_dir()
        if self.on_pick_cb:
            self.on_pick_cb(dflt)
        self.close(dflt)


# ================================================================ Einstellungen Screen
class LineaSettingsScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, srv, all_cats, on_reload_cb):
        self.skin = ui_skin.build_list_skin("LineaSettingsScreen")
        Screen.__init__(self, session)
        self.srv = srv
        self.all_cats = all_cats
        self.on_reload_cb = on_reload_cb

        self["title"] = Label(i18n.T("settings_title"))
        self["sub"] = Label("OK = Ändern / Öffnen   ·   EXIT = Zurück")
        self["hint"] = Label("Hoch / Runter = Wählen   ·   OK = Aktion")
        lw = ui_skin.desktop_wh()[0] - ui_skin.sx(228)
        self["list"] = LineaList(lw, ui_skin.sy(54), font_big=24, font_small=18)
        self["list"].set_focused(True)

        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions"],
            {
                "ok": self.activate,
                "cancel": self.close,
                "up": self["list"].up,
                "down": self["list"].down,
            },
            -1,
        )
        self.onLayoutFinish.append(self._render)

    def _render(self, keep=0):
        st = speicher.get_settings()
        mb = int(st.get("buffer_mb", 4))
        buf_label = i18n.TU("buf_%d" % mb) if ("buf_%d" % mb) in i18n.STRINGS["de"] else ("%d MB" % mb)
        eng = st.get("engine", "auto")
        eng_key = "eng_%s" % eng if ("eng_%s" % eng) in i18n.STRINGS["de"] else "eng_auto"
        lang_code = st.get("lang", "")
        lang_disp = i18n.TU("lang_auto") % i18n.EIGENNAMEN.get(i18n.system_code(), "DE") if not lang_code else i18n.EIGENNAMEN.get(lang_code, lang_code)
        rec_dir = aufnahmen.ensure_rec_dir(st.get("rec_dir"))
        pre_m = int(st.get("timer_pre_min", 2))
        post_m = int(st.get("timer_post_min", 5))
        act_c = aufnahmen.active_count()
        tm_c = len([t for t in aufnahmen.list_timers() if t.get("status") in ("pending", "recording")])

        rows = [
            {"label": i18n.TU("set_servers") % len(speicher.servers_all()), "id": "servers"},
            {"label": i18n.TU("set_cats"), "id": "cats"},
            {"label": "VOD & Serien Sortierung   ·   %s" % iptv_api.vod_sort_long(st.get("vod_sort", "added")), "id": "vod_sort"},
            {"label": i18n.TU("set_rec_mgr") % (act_c, tm_c), "id": "rec_mgr"},
            {"label": "%s   ·   %s" % (i18n.TU("set_rec_dir"), i18n.to_unicode(rec_dir)), "id": "rec_dir"},
            {"label": "%s   ·   %d / %d Min." % (i18n.TU("set_timer_pad"), pre_m, post_m), "id": "timer_pad"},
            {"label": "%s   ·   %s" % (i18n.TU("set_buffer"), buf_label), "id": "buffer"},
            {"label": "%s   ·   %s" % (i18n.TU("set_engine"), i18n.TU(eng_key)), "id": "engine"},
            {"label": "%s   ·   %s" % (i18n.TU("set_hls_sync"), i18n.TU("state_yes" if st.get("hls_ffmpeg", True) else "state_no")), "id": "hls_ffmpeg"},
            {"label": "%s   ·   %s" % (i18n.TU("set_subs"), i18n.TU("state_yes" if st.get("subtitles") else "state_no")), "id": "subs"},
            {"label": "%s   ·   %s" % (i18n.TU("set_boot_autostart"), i18n.TU("state_yes" if mc_store.get_dmc_settings().get("boot_open") else "state_no")), "id": "boot_autostart"},
            {"label": "%s   ·   %s" % (i18n.TU("set_autostart"), i18n.TU("state_yes" if st.get("autostart") else "state_no")), "id": "autostart"},
            {"label": "%s   ·   %s" % (i18n.TU("set_lang"), lang_disp), "id": "lang"},
            {"label": i18n.TU("btn_help"), "id": "help"},
        ]
        self["list"].set_items(rows, keep_index=keep)

    def activate(self):
        cur = self["list"].current_raw()
        if not cur:
            return
        idx = self["list"].getSelectedIndex()
        aid = cur["id"]
        if aid == "servers":
            self.session.open(LineaServerScreen, self._after_srv_change)
        elif aid == "rec_mgr":
            def after_mgr(_res=None):
                self._render(keep=idx)
            self.session.openWithCallback(after_mgr, LineaTimerManagerScreen)
        elif aid == "rec_dir":
            opts = aufnahmen.rec_dir_choices()
            opts.append((i18n.u8("Ordner auf Box durchsuchen..."), "__BROWSE__"))
            opts.append((i18n.u8("Frei wählbar (Pfad eingeben)..."), "__CUSTOM__"))
            def _save_rec_path(path_val):
                st = speicher.get_settings()
                st["rec_dir"] = path_val
                speicher.save_settings(st)
                aufnahmen.set_browse_dir("")
                aufnahmen.ensure_rec_dir(path_val)
                self._render(keep=idx)
                if self.on_reload_cb:
                    self.on_reload_cb(reparse_only=True)
            def picked_dir(ch):
                if not ch:
                    return
                if ch[1] == "__BROWSE__":
                    cur_dir = aufnahmen.ensure_rec_dir(speicher.get_settings().get("rec_dir"))
                    parent = os.path.dirname(cur_dir.rstrip(i18n.u8("/"))) or i18n.u8("/")
                    self.session.open(LineaFolderScreen, start_dir=parent, on_pick_cb=_save_rec_path, allow_default=True)
                elif ch[1] == "__CUSTOM__":
                    cur_dir = aufnahmen.ensure_rec_dir(speicher.get_settings().get("rec_dir"))
                    def typed_dir(txt):
                        if txt is not None and txt.strip():
                            _save_rec_path(txt.strip())
                    self.session.openWithCallback(typed_dir, VirtualKeyBoard, title=i18n.T("set_rec_dir"), text=i18n.u8(cur_dir))
                else:
                    _save_rec_path(ch[1])
            self.session.openWithCallback(picked_dir, ChoiceBox, title=i18n.T("set_rec_dir"), list=opts)
        elif aid == "timer_pad":
            opts = [
                ("0 Min. Vorlauf / 0 Min. Nachlauf", (0, 0)),
                ("2 Min. Vorlauf / 5 Min. Nachlauf (Empfohlen)", (2, 5)),
                ("5 Min. Vorlauf / 10 Min. Nachlauf", (5, 10)),
                ("5 Min. Vorlauf / 15 Min. Nachlauf", (5, 15)),
            ]
            def picked_pad(ch):
                if ch:
                    st = speicher.get_settings()
                    st["timer_pre_min"] = ch[1][0]
                    st["timer_post_min"] = ch[1][1]
                    speicher.save_settings(st)
                    self._render(keep=idx)
            self.session.openWithCallback(picked_pad, ChoiceBox, title=i18n.T("set_timer_pad"), list=opts)
        elif aid == "cats":
            if self.srv and self.all_cats:
                def on_cats_done(saved=False):
                    if saved and self.on_reload_cb:
                        self.on_reload_cb(reparse_only=True)
                self.session.openWithCallback(on_cats_done, LineaCatFilterScreen, self.srv, self.all_cats)
        elif aid == "vod_sort":
            def picked_sort(ch):
                if ch:
                    st = speicher.get_settings()
                    st["vod_sort"] = ch[1]
                    speicher.save_settings(st)
                    self._render(keep=idx)
                    if self.on_reload_cb:
                        self.on_reload_cb(reparse_only=True)
            self.session.openWithCallback(picked_sort, ChoiceBox, title="VOD & Serien Sortierung:", list=iptv_api.vod_sort_choices())
        elif aid == "buffer":
            opts = [
                (i18n.T("buf_0"), 0),
                (i18n.T("buf_2"), 2),
                (i18n.T("buf_4"), 4),
                (i18n.T("buf_8"), 8),
                (i18n.T("buf_16"), 16),
            ]
            def picked(ch):
                if ch:
                    st = speicher.get_settings()
                    st["buffer_mb"] = ch[1]
                    speicher.save_settings(st)
                    self._render(keep=idx)
                    if self.on_reload_cb:
                        self.on_reload_cb(reparse_only=True)
            self.session.openWithCallback(picked, ChoiceBox, title=i18n.T("set_buffer"), list=opts)
        elif aid == "engine":
            opts = [
                (i18n.T("eng_auto"), "auto"),
                (i18n.T("eng_8193"), "8193"),
                (i18n.T("eng_4097"), "4097"),
                (i18n.T("eng_1"), "1"),
            ]
            def picked(ch):
                if ch:
                    st = speicher.get_settings()
                    st["engine"] = ch[1]
                    speicher.save_settings(st)
                    self._render(keep=idx)
            self.session.openWithCallback(picked, ChoiceBox, title=i18n.T("set_engine"), list=opts)
        elif aid == "hls_ffmpeg":
            st = speicher.get_settings()
            st["hls_ffmpeg"] = not bool(st.get("hls_ffmpeg", True))
            speicher.save_settings(st)
            self._render(keep=idx)
        elif aid == "subs":
            st = speicher.get_settings()
            st["subtitles"] = not bool(st.get("subtitles", False))
            speicher.save_settings(st)
            self._render(keep=idx)
        elif aid == "boot_autostart":
            dcfg = mc_store.get_dmc_settings()
            dcfg["boot_open"] = not bool(dcfg.get("boot_open", False))
            mc_store.save_dmc_settings(dcfg)
            self._render(keep=idx)
        elif aid == "autostart":
            st = speicher.get_settings()
            st["autostart"] = not bool(st.get("autostart", False))
            speicher.save_settings(st)
            self._render(keep=idx)
        elif aid == "lang":
            opts = [(i18n.T("lang_auto") % i18n.EIGENNAMEN.get(i18n.system_code(), "DE"), "")]
            for c in ("de", "en", "es", "pt", "tr", "ar"):
                opts.append((i18n.u8(i18n.EIGENNAMEN[c]), c))
            def picked(ch):
                if ch is not None:
                    st = speicher.get_settings()
                    st["lang"] = ch[1]
                    speicher.save_settings(st)
                    self["title"].setText(i18n.T("settings_title"))
                    self._render(keep=idx)
                    if self.on_reload_cb:
                        self.on_reload_cb(reparse_only=True)
            self.session.openWithCallback(picked, ChoiceBox, title=i18n.T("set_lang"), list=opts)
        elif aid == "help":
            self.session.open(MessageBox, i18n.T("help_text"), MessageBox.TYPE_INFO)

    def _after_srv_change(self):
        self.srv = speicher.server_active()
        self._render(keep=0)
        if self.on_reload_cb:
            self.on_reload_cb(reparse_only=False)


# ================================================================ Hauptbildschirm (3 Spalten)
class LineaMainScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, start_mode=None):
        mc_store.ensure_standby_hook()
        self.skin = ui_skin.build_main_skin()
        Screen.__init__(self, session)
        speicher.get_settings()
        aufnahmen.set_browse_dir("")
        self.start_mode = start_mode

        self.srv = speicher.server_active()
        self.all_cats = []
        self.visible_cats = []
        self.channels = []
        self.focus_col = 0  # 0 = Kategorien, 1 = Senderliste
        self.active_cat_row = 0
        self.search_filter = ""
        self.autostart_done = False
        self.cur_logo_url = ""
        self._load_seq = 0
        self._epg_pref_seq = 0
        self._epg_short_tried = set()
        self.viewing_rec = False
        self._cur_view_is_vod_series = False
        self._cur_view_base_title = ""
        self._cur_raw_vod_items = None

        self["brand"] = Label(i18n.T("app_name") + " v1.24")
        _lo = ui_skin.main_layout()
        self._dl_bar_w = _lo["dl_bar_w"]
        self._dl_bar_h = _lo["dl_bar_h"]
        self["srv_badge"] = Label("")
        self["buf_badge"] = Label("")
        self["dl_badge"] = Label("")
        self["dl_bar_bg"] = Label("")
        self["dl_bar_fg"] = Label("")
        self["clock"] = Label("")
        self["cat_list"] = LineaList(_lo["c1_list_w"], ui_skin.sy(54), font_big=24, font_small=21)
        self["col2_title"] = Label(i18n.T("all_channels"))
        self["ch_list"] = LineaList(_lo["c2_list_w"], ui_skin.sy(54), font_big=24, font_small=21)

        self["logo"] = Pixmap()
        self["epg_chan"] = Label("")
        self["epg_cat"] = Label("")
        self["epg_list"] = LineaList(_lo["c3_list_w"], ui_skin.sy(175), font_big=23, font_small=19)
        self["epg_desc"] = Label("")

        self["key_red"] = Label(i18n.T("btn_server"))
        self["key_green"] = Label("")
        self["key_yellow"] = Label(i18n.T("btn_search"))
        self["key_blue"] = Label(i18n.T("btn_fav"))
        self["hint"] = Label(i18n.T("footer_live"))

        self["cat_list"].set_focused(True)
        self["ch_list"].set_focused(False)
        self["epg_list"].set_focused(False)

        self.picload = ePicLoad()
        self._pic_conn = connect_picload(self.picload, self._on_logo_decoded)

        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions", "ColorActions", "ChannelSelectBaseActions", "MenuActions", "InfobarActions", "InfobarEPGActions", "LineaRecActions"],
            {
                "up": self.move_up,
                "down": self.move_down,
                "upRepeated": self.move_up,
                "downRepeated": self.move_down,
                "left": self.move_left,
                "right": self.move_right,
                "nextBouquet": self.page_up,
                "prevBouquet": self.page_down,
                "ok": self.press_ok,
                "cancel": self.press_exit,
                "red": self.open_servers,
                "green": self.cycle_vod_sort,
                "menu": self.open_settings,
                "yellow": self.open_search,
                "blue": self.press_blue,
                "info": self.open_cat_filter,
                "showEventInfo": self.open_cat_filter,
                "rec": self.press_rec,
                "timers": self.open_timers,
                "pvr": self.open_recordings,
                "showMovies": self.open_recordings,
            },
            -2,
        )

        self.clock_timer = make_timer()
        self._clock_conn = connect_timer(self.clock_timer, self._tick_clock)

        self.epg_timer = make_timer()
        self._epg_conn = connect_timer(self.epg_timer, self._load_channel_detail)

        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._on_close)

    def cancel_edit(self):
        self.close(False)

    def _on_ready(self):
        aufnahmen.ensure_scheduler_started()
        self._tick_clock()
        self.clock_timer.start(1000, False)
        self._update_top_badges()
        if self.srv is None:
            self._show_empty_welcome()
            self.open_servers()
        else:
            self.reload_playlist()

    def _on_close(self):
        self._epg_pref_seq += 1
        aufnahmen.reset_browse_dir()
        try:
            self.clock_timer.stop()
            self.epg_timer.stop()
        except Exception:
            pass
        self.all_cats = []
        self.visible_cats = []
        self.channels = []
        self._cur_raw_vod_items = None
        EPG_STORE.reset()
        iptv_api.clear_playlist_work()

    def _tick_clock(self):
        if i18n.active_code() == "de":
            _wdays = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
            wd = _wdays[time.localtime().tm_wday]
            self["clock"].setText("%s, %s" % (wd, time.strftime("%d.%m.%Y  %H:%M:%S")))
        else:
            self["clock"].setText(time.strftime("%a, %d.%m.%Y  %H:%M:%S"))
        mb = int(speicher.get_settings().get("buffer_mb", 4))
        buf_txt = "RAM-%s: %s" % ("Puffer", ("%d MB" % mb) if mb > 0 else i18n.T("buf_label_direct"))
        snap = aufnahmen.top_bar_progress_snapshot()
        disk_txt = aufnahmen.disk_space_info()[2] if getattr(self, "viewing_rec", False) else ""
        if snap.get("active"):
            self["buf_badge"].setText("")
            self["dl_badge"].setText(i18n.u8(snap["text"]))
            self["dl_bar_bg"].show()
            fw = max(4, min(self._dl_bar_w, int(round(self._dl_bar_w * float(snap.get("ratio") or 0.05)))))
            if self["dl_bar_fg"].instance is not None:
                self["dl_bar_fg"].instance.resize(eSize(fw, self._dl_bar_h))
            self["dl_bar_fg"].show()
        else:
            self["dl_badge"].setText("")
            self["dl_bar_bg"].hide()
            self["dl_bar_fg"].hide()
            self["buf_badge"].setText(i18n.u8(disk_txt) if disk_txt else buf_txt)
        if not self.viewing_rec and not self._cur_view_is_vod_series and int(time.time()) % 60 == 2:
            self._sync_live_row_epg()

    def _update_top_badges(self):
        srvs = speicher.servers_all()
        if srvs and self.srv:
            self["srv_badge"].setText("%s: %s (%d)" % (i18n.T("btn_server"), i18n.u8(self.srv.get("name", "Server")), len(srvs)))
        else:
            self["srv_badge"].setText("")
        self._tick_clock()
        self["key_red"].setText(i18n.T("btn_server"))
        self["key_yellow"].setText(i18n.T("btn_search"))

    def _show_empty_welcome(self):
        self["epg_chan"].setText(i18n.T("no_server_title"))
        self["epg_cat"].setText("")
        self["epg_desc"].setText(i18n.T("no_server_hint"))
        self["cat_list"].set_items([])
        self["ch_list"].set_items([])

    def reload_playlist(self, reparse_only=False):
        self.srv = speicher.server_active()
        self._update_top_badges()
        if self.srv is None:
            self._show_empty_welcome()
            return
        if reparse_only and self.all_cats:
            old_rows = self["cat_list"].raw_items()
            prev_kind, prev_name = "all", ""
            if 0 <= self.active_cat_row < len(old_rows):
                pe = old_rows[self.active_cat_row]
                prev_kind = pe.get("kind", "all")
                if pe.get("cat"):
                    prev_name = pe["cat"].get("name", "")
            self._rebuild_cat_column()
            new_rows = self["cat_list"].raw_items()
            target_idx = 0
            for idx, r in enumerate(new_rows):
                if prev_kind == "cat" and r.get("kind") == "cat" and r.get("cat") and r["cat"].get("name") == prev_name:
                    target_idx = idx
                    break
                elif prev_kind != "cat" and r.get("kind") == prev_kind:
                    target_idx = idx
                    break
            if self["cat_list"].instance is not None and new_rows:
                self["cat_list"].moveToIndex(target_idx)
            self._apply_cat(target_idx)
            return

        self._load_seq += 1
        self._epg_pref_seq += 1
        self._epg_short_tried = set()
        my_seq = self._load_seq
        target_srv = self.srv
        self["epg_chan"].setText(i18n.T("loading"))
        self["epg_desc"].setText("")
        EPG_STORE.reset()

        def worker():
            try:
                cats, epg_urls = iptv_api.load_playlist(target_srv)
                EPG_STORE.index_channels(cats)
                err = None
            except Exception as e:
                cats, epg_urls, err = [], [], str(e)

            def done():
                if my_seq != self._load_seq:
                    return
                if err:
                    self["epg_chan"].setText("Fehler")
                    self["epg_desc"].setText(i18n.T("err_load") % i18n.u8(err))
                    return
                self.all_cats = cats
                self._rebuild_cat_column()
                rows_now = self["cat_list"].raw_items()
                tot_live = sum(len(c.get("items") or []) for c in cats if c.get("type") == "live")
                n_lazy_live = sum(1 for c in cats if c.get("type") == "live" and c.get("lazy") and not c.get("loaded"))
                start_row = 1 if len(rows_now) > 1 and rows_now[1].get("kind") == "all" else 0
                if self.start_mode in ("vod", "series"):
                    has_lazy_vs = any(c.get("lazy") and c.get("type") == self.start_mode for c in cats)
                    for ri, rr in enumerate(rows_now):
                        if (not has_lazy_vs) and rr.get("kind") == ("all_" + self.start_mode):
                            start_row = ri
                            break
                        cobj = rr.get("cat")
                        if cobj and cobj.get("type") == self.start_mode:
                            start_row = ri
                            break
                elif tot_live > 3000 or n_lazy_live > 40:
                    first_live_ri = None
                    de_live_ri = None
                    for ri, rr in enumerate(rows_now):
                        cobj = rr.get("cat")
                        if cobj and cobj.get("type") == "live":
                            if first_live_ri is None:
                                first_live_ri = ri
                            cn_up = i18n.to_unicode(cobj.get("name") or "").upper()
                            if any(k in cn_up for k in ("GERMAN", "DEUTSCH", "DE -", "DE:", "DE|", "+++GERMANY")):
                                de_live_ri = ri
                                break
                    if de_live_ri is not None:
                        start_row = de_live_ri
                    elif first_live_ri is not None:
                        start_row = first_live_ri
                elif self.start_mode == "live":
                    for ri, rr in enumerate(rows_now):
                        if rr.get("kind") == "all":
                            start_row = ri
                            break
                if self["cat_list"].instance is not None and rows_now:
                    self["cat_list"].moveToIndex(start_row)
                if self.start_mode == "rec":
                    self._load_local_recordings(focus_col1=True)
                else:
                    self._apply_cat(start_row)
                if epg_urls:
                    EPG_STORE.load_xmltv_async(epg_urls, lambda: run_ui(self._on_epg_progress, my_seq))
                # Optional Auto-Start des letzten Senders
                if not self.autostart_done and speicher.get_settings().get("autostart"):
                    self.autostart_done = True
                    last = speicher.last_channel(self.srv)
                    if last and last.get("url"):
                        mb = int(speicher.get_settings().get("buffer_mb", 4))
                        bqs, bqi = self._build_player_bouquets()
                        self.session.open(LineaPlayerScreen, [last], 0, self.srv, mb, self._refresh_channel_rows, bqs, bqi)

            run_ui(done)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _rebuild_cat_column(self):
        h_cats = speicher.hidden_cats(self.srv)
        h_ch = speicher.hidden_channels(self.srv)
        rows = [
            {"label": i18n.TU("all_channels"), "kind": "all"},
            {"label": "%s (%d)" % (i18n.TU("favorites"), len(speicher.favorites(self.srv))), "kind": "fav"},
            {"label": "%s (%d)" % (i18n.TU("recent"), len(speicher.recent_list(self.srv))), "kind": "recent"},
        ]

        self.visible_cats = []
        by_type = {"live": [], "vod": [], "series": []}
        for c in self.all_cats:
            if c["name"] in h_cats:
                continue
            is_lazy = bool(c.get("lazy") and not c.get("loaded"))
            if is_lazy:
                vis_items = []
            elif not h_ch:
                vis_items = c["items"]
            else:
                vis_items = [ch for ch in c["items"] if speicher.item_key(ch) not in h_ch]
            if not vis_items and not is_lazy:
                continue
            vc = c if (not h_ch) else {"id": c["id"], "name": c["name"], "type": c["type"], "items": vis_items, "lazy": c.get("lazy"), "loaded": c.get("loaded"), "raw_cid": c.get("raw_cid")}
            self.visible_cats.append(vc)
            by_type.setdefault(c["type"], []).append(vc)

        for tkey, header_key in (("live", "group_live"), ("vod", "group_vod"), ("series", "group_series")):
            grp = by_type.get(tkey) or []
            if grp:
                rows.append({"label": i18n.TU(header_key), "header": True, "kind": "hdr"})
                any_lazy = any(c.get("lazy") and not c.get("loaded") for c in grp)
                if tkey == "vod" and len(grp) >= 2:
                    tot_v = sum(len(c["items"]) for c in grp)
                    rows.append({"label": "★ Neueste Filme" if any_lazy else ("★ Alle Filme (%d)" % tot_v), "kind": "all_vod"})
                elif tkey == "series" and len(grp) >= 2:
                    tot_s = sum(len(c["items"]) for c in grp)
                    rows.append({"label": "★ Neueste Serien" if any_lazy else ("★ Alle Serien (%d)" % tot_s), "kind": "all_series"})
                for c in grp:
                    if c.get("lazy") and not c.get("loaded"):
                        lbl_c = c["name"]
                    else:
                        lbl_c = "%s (%d)" % (c["name"], len(c["items"]))
                    rows.append({"label": lbl_c, "kind": "cat", "cat": c})

        self["cat_list"].set_items(rows, keep_index=max(0, min(self.active_cat_row, len(rows) - 1)))

    def _apply_cat(self, cat_idx):
        self.viewing_rec = False
        self._tick_clock()
        self._cur_view_is_vod_series = False
        self._cur_raw_vod_items = None
        aufnahmen.reset_browse_dir()
        self.search_filter = ""
        rows = self["cat_list"].raw_items()
        if not rows or cat_idx < 0 or cat_idx >= len(rows):
            self.channels = []
            self["ch_list"].set_items([])
            return
        entry = rows[cat_idx]
        if entry.get("header"):
            return
        self.active_cat_row = cat_idx
        self["cat_list"].set_active_index(cat_idx)
        self._cat_fetch_seq = getattr(self, "_cat_fetch_seq", 0) + 1
        my_cseq = self._cat_fetch_seq

        kind = entry.get("kind")
        default_keep = 0
        sm = speicher.get_settings().get("vod_sort", "added")
        if kind == "all":
            lazy_live = [c for c in self.visible_cats if c["type"] == "live" and c.get("lazy") and not c.get("loaded")]
            if lazy_live:
                self["col2_title"].setText("%s \u00b7 Lade Sender \u2026" % i18n.T("all_channels"))
                self.channels = []
                self["ch_list"].set_items([])
                srv_ref = self.srv
                cats_ref = list(self.visible_cats)

                def _w_live():
                    shards = iptv_api.load_all_live(srv_ref, cats=cats_ref)
                    items_l = []
                    tot_l = 0
                    for sh in shards:
                        tot_l += len(sh)
                        if len(items_l) < 4000:
                            items_l.extend(sh[:4000 - len(items_l)])

                    def _d_live():
                        if my_cseq != getattr(self, "_cat_fetch_seq", 0):
                            return
                        EPG_STORE.index_channels(cats_ref)
                        if tot_l > len(items_l):
                            self["col2_title"].setText("%s (%d / %d \u00b7 GELB=Suche)" % (i18n.T("all_channels"), len(items_l), tot_l))
                        else:
                            self["col2_title"].setText("%s (%d)" % (i18n.T("all_channels"), len(items_l)))
                        self.channels = items_l
                        self._refresh_channel_rows(keep_index_override=0)
                        self._schedule_detail()
                        self._rebuild_cat_column()

                    run_ui(_d_live)

                t_l = threading.Thread(target=_w_live)
                t_l.daemon = True
                t_l.start()
                return
            items = []
            tot_all = 0
            for c in self.visible_cats:
                if c["type"] == "live":
                    c_it = c["items"]
                    tot_all += len(c_it)
                    if len(items) < 4000:
                        items.extend(c_it[:4000 - len(items)])
            if tot_all > len(items):
                self["col2_title"].setText("%s (%d / %d · GELB=Suche)" % (i18n.T("all_channels"), len(items), tot_all))
            else:
                self["col2_title"].setText("%s (%d)" % (i18n.T("all_channels"), len(items)))
        elif kind in ("all_vod", "all_series"):
            vtype = "vod" if kind == "all_vod" else "series"
            btitle = "Alle Filme" if vtype == "vod" else "Alle Serien"
            any_lazy = any(c.get("lazy") and not c.get("loaded") for c in self.visible_cats if c.get("type") == vtype)
            if any_lazy:
                self["col2_title"].setText("%s · Lade neueste Einträge …" % btitle)
                self.channels = []
                self["ch_list"].set_items([])
                srv_ref = self.srv
                cats_ref = list(self.visible_cats)

                def _w_all():
                    loaded = iptv_api.load_all_vod_or_series(srv_ref, kind=vtype, limit=2500, cats=cats_ref)
                    sorted_it = iptv_api.sort_vod_series(loaded, sm)

                    def _d_all():
                        if my_cseq != getattr(self, "_cat_fetch_seq", 0):
                            return
                        self._cur_view_is_vod_series = True
                        self._cur_view_base_title = btitle
                        self._cur_raw_vod_items = loaded
                        self.channels = sorted_it
                        self["col2_title"].setText("%s (Top %d)  ·  %s" % (btitle, len(sorted_it), i18n.u8(iptv_api.vod_sort_short(sm))))
                        self._refresh_channel_rows(keep_index_override=0)
                        self._schedule_detail()

                    run_ui(_d_all)

                t_a = threading.Thread(target=_w_all)
                t_a.daemon = True
                t_a.start()
                return
            raw_items = []
            for c in self.visible_cats:
                if c["type"] == vtype:
                    raw_items.extend(c["items"])
            self._cur_view_is_vod_series = True
            self._cur_view_base_title = btitle
            self._cur_raw_vod_items = raw_items
            items = iptv_api.sort_vod_series(raw_items, sm)
            self["col2_title"].setText("%s (%d)  ·  %s" % (btitle, len(items), i18n.u8(iptv_api.vod_sort_short(sm))))
        elif kind == "fav":
            items = speicher.favorites(self.srv)
            self["col2_title"].setText(i18n.T("favorites"))
        elif kind == "recent":
            items = speicher.recent_list(self.srv)
            self["col2_title"].setText(i18n.T("recent"))
        else:
            cat = entry["cat"]
            if cat.get("lazy") and not cat.get("loaded"):
                cname_u8 = i18n.u8(cat["name"])
                self["col2_title"].setText("%s · Lade …" % cname_u8)
                self.channels = []
                self["ch_list"].set_items([])
                srv_ref = self.srv
                h_ch = speicher.hidden_channels(self.srv)

                def _w_cat():
                    loaded = iptv_api.ensure_category_loaded(srv_ref, cat)
                    vis = loaded if not h_ch else [ch for ch in loaded if speicher.item_key(ch) not in h_ch]
                    sorted_it = iptv_api.sort_vod_series(vis, sm) if cat.get("type") in ("vod", "series") else list(vis)

                    def _d_cat():
                        if my_cseq != getattr(self, "_cat_fetch_seq", 0):
                            return
                        entry["label"] = "%s (%d)" % (cat["name"], len(vis))
                        if cat.get("type") == "live":
                            EPG_STORE.index_channels(self.visible_cats)
                        self["cat_list"].redraw_index(cat_idx)
                        if cat.get("type") in ("vod", "series"):
                            self._cur_view_is_vod_series = True
                            self._cur_view_base_title = cname_u8
                            self._cur_raw_vod_items = list(vis)
                            self["col2_title"].setText("%s (%d)  ·  %s" % (cname_u8, len(sorted_it), i18n.u8(iptv_api.vod_sort_short(sm))))
                        else:
                            self["col2_title"].setText("%s (%d)" % (cname_u8, len(sorted_it)))
                        self.channels = sorted_it
                        self._refresh_channel_rows(keep_index_override=0)
                        self._schedule_detail()

                    run_ui(_d_cat)

                t_c = threading.Thread(target=_w_cat)
                t_c.daemon = True
                t_c.start()
                return
            raw_items = list(cat["items"])
            if cat.get("type") in ("vod", "series"):
                self._cur_view_is_vod_series = True
                self._cur_view_base_title = i18n.u8(cat["name"])
                self._cur_raw_vod_items = raw_items
                items = iptv_api.sort_vod_series(raw_items, sm)
                self["col2_title"].setText("%s (%d)  ·  %s" % (self._cur_view_base_title, len(items), i18n.u8(iptv_api.vod_sort_short(sm))))
            else:
                items = raw_items
                self["col2_title"].setText("%s (%d)" % (i18n.u8(cat["name"]), len(items)))

        self.channels = items
        self._refresh_channel_rows(keep_index_override=default_keep)
        self._schedule_detail()

    def cycle_vod_sort(self):
        if not self._cur_view_is_vod_series or self._cur_raw_vod_items is None:
            def picked_s(ch):
                if ch:
                    st2 = speicher.get_settings()
                    st2["vod_sort"] = ch[1]
                    speicher.save_settings(st2)
            self.session.openWithCallback(picked_s, ChoiceBox, title="VOD & Serien Sortierung:", list=iptv_api.vod_sort_choices())
            return
        st = speicher.get_settings()
        cur_m = st.get("vod_sort", "added")
        order = iptv_api.VOD_SORT_ORDER
        nxt_m = order[(order.index(cur_m) + 1) % len(order)] if cur_m in order else "added"
        st["vod_sort"] = nxt_m
        speicher.save_settings(st)
        self.channels = iptv_api.sort_vod_series(self._cur_raw_vod_items, nxt_m)
        self["col2_title"].setText("%s (%d)  ·  %s" % (self._cur_view_base_title, len(self.channels), i18n.u8(iptv_api.vod_sort_short(nxt_m))))
        self._refresh_channel_rows(keep_index_override=0)
        self._schedule_detail()

    def _on_epg_progress(self, seq):
        if seq == self._load_seq:
            if not self.viewing_rec and not self._cur_view_is_vod_series:
                self._sync_live_row_epg()
                self._prefetch_nearby_live_epg()
            self._schedule_detail()

    def _sync_live_row_epg(self):
        raw = self["ch_list"].raw_items()
        if not raw:
            return
        for i, r in enumerate(raw):
            if not r.get("is_chan"):
                continue
            c = r.get("ch")
            if not c:
                continue
            _nt, now_title = EPG_STORE.peek_now(c)
            new_sub = ("(%s)" % i18n.u8(now_title).strip()) if now_title else ""
            if new_sub != r.get("sub_txt", ""):
                r["sub_txt"] = new_sub
                self["ch_list"].redraw_index(i)

    def _prefetch_nearby_live_epg(self):
        if self.viewing_rec or self._cur_view_is_vod_series or not self.srv or self.srv.get("m3u_url"):
            return
        raw = self["ch_list"].raw_items()
        if not raw:
            return
        sel = max(0, self["ch_list"].getSelectedIndex())
        lo_i = max(0, sel - 25)
        hi_i = min(len(raw), sel + 26)
        cands = []
        for i in range(lo_i, hi_i):
            r = raw[i]
            if not r.get("is_chan") or r.get("sub_txt"):
                continue
            c = r.get("ch")
            sid = c.get("stream_id") if c else None
            if sid and sid not in self._epg_short_tried:
                cands.append((abs(i - sel), i, c, sid))
        if not cands:
            return
        cands.sort(key=lambda x: x[0])
        batch = cands[:18]
        self._epg_pref_seq += 1
        my_pseq = self._epg_pref_seq
        my_lseq = self._load_seq
        target_srv = self.srv

        def bg_pref():
            for _dist, row_i, c, sid in batch:
                if my_pseq != self._epg_pref_seq or my_lseq != self._load_seq or mc_store.is_in_standby():
                    return
                self._epg_short_tried.add(sid)
                try:
                    progs = EPG_STORE.get_programs(c, target_srv)
                except Exception:
                    progs = []
                if progs and my_lseq == self._load_seq:
                    def upd(ri=row_i, ch_obj=c):
                        if my_lseq != self._load_seq:
                            return
                        cur_raw = self["ch_list"].raw_items()
                        if 0 <= ri < len(cur_raw) and cur_raw[ri].get("ch") is ch_obj:
                            _t_s, nt = EPG_STORE.peek_now(ch_obj)
                            nsub = ("(%s)" % i18n.u8(nt).strip()) if nt else ""
                            if nsub and nsub != cur_raw[ri].get("sub_txt", ""):
                                cur_raw[ri]["sub_txt"] = nsub
                                self["ch_list"].redraw_index(ri)
                    run_ui(upd)

        t = threading.Thread(target=bg_pref)
        t.daemon = True
        t.start()

    def _refresh_channel_rows(self, keep_idx=None, keep_index_override=None):
        if keep_index_override is not None:
            keep_idx = keep_index_override
        elif keep_idx is None:
            keep_idx = self["ch_list"].getSelectedIndex()
        fav_keys = set(speicher.item_key(f) for f in speicher.favorites(self.srv))
        seen_keys = speicher.seen_set()
        res_map = speicher.all_resumes()
        rows = []
        for ch in self.channels:
            prefix = ""
            ctype = ch.get("type", "live")
            if ctype != "nav_dir":
                if speicher.item_key(ch) in fav_keys:
                    prefix += "* "
                if ctype in ("vod", "series", "local"):
                    wk = speicher.watch_key(ch)
                    rsec = res_map.get(wk, 0) if wk else 0
                    if rsec >= 15:
                        prefix += "▶ %s · " % i18n.u8(speicher.fmt_resume(rsec))
                    elif wk and wk in seen_keys:
                        prefix += "√ "
            if ctype == "live":
                base_lbl = i18n.u8(prefix) + i18n.u8(ch.get("name", "")).rstrip()
                _now_t, now_title = EPG_STORE.peek_now(ch)
                sub_txt = ("(%s)" % i18n.u8(now_title).strip()) if now_title else ""
                rows.append({"label": base_lbl, "sub_txt": sub_txt, "is_chan": True, "ch": ch})
            else:
                rows.append({"label": i18n.u8(prefix) + i18n.u8(ch.get("name", "")), "ch": ch})
        self["ch_list"].set_items(rows, keep_index=max(0, keep_idx))
        self._update_context_footer()
        if not self.viewing_rec and not self._cur_view_is_vod_series:
            self._prefetch_nearby_live_epg()

    def _update_context_footer(self):
        if self._cur_view_is_vod_series:
            sm = speicher.get_settings().get("vod_sort", "added")
            self["key_green"].setText("Sort: " + i18n.u8(iptv_api.vod_sort_short(sm)))
        else:
            self["key_green"].setText("")
        cur = self["ch_list"].current_raw()
        ch = cur.get("ch") if cur else None
        if ch and ch.get("type") == "nav_dir":
            self["key_blue"].setText("")
            self["hint"].setText(i18n.T("footer_nav_dir"))
        elif ch and ch.get("type") == "local":
            self["key_blue"].setText(i18n.T("btn_watched"))
            self["hint"].setText(i18n.T("footer_local"))
        elif ch and ch.get("type") == "series":
            self["key_blue"].setText(i18n.T("btn_fav"))
            self["hint"].setText(i18n.T("footer_series"))
        elif ch and ch.get("type") == "vod":
            self["key_blue"].setText(i18n.T("btn_watched"))
            self["hint"].setText(i18n.T("footer_vod"))
        else:
            self["key_blue"].setText(i18n.T("btn_fav"))
            self["hint"].setText(i18n.T("footer_live"))

    def _schedule_detail(self):
        self.epg_timer.stop()
        self.epg_timer.start(160, True)

    def _load_channel_detail(self):
        cur = self["ch_list"].current_raw()
        if not cur or not cur.get("ch"):
            self["epg_chan"].setText("")
            self["epg_cat"].setText("")
            self["epg_desc"].setText("")
            self["epg_list"].set_items([])
            return
        ch = cur["ch"]
        self["epg_chan"].setText(i18n.u8(ch.get("name", "")))
        cat_txt = ch.get("cat_name", "")
        if ch.get("type") == "local":
            sz_s = ch.get("size_str") or ""
            rt_s = ch.get("runtime_str") or ""
            parts_l = []
            if sz_s:
                parts_l.append("Größe: %s" % i18n.to_unicode(sz_s))
            if rt_s:
                parts_l.append("Spielzeit: %s" % i18n.to_unicode(rt_s))
            cat_txt = "  ·  ".join(parts_l) if parts_l else i18n.to_unicode(cat_txt)
        if ch.get("type") in ("vod", "series", "local"):
            wk = speicher.watch_key(ch)
            rsec = speicher.get_resume(wk)
            seen = speicher.is_seen(wk)
            if rsec >= 15:
                tag = i18n.TU("resume_tag") % speicher.fmt_resume(rsec)
            else:
                tag = i18n.TU("vod_watched_tag" if seen else "vod_unwatched_tag")
            cat_txt = ("%s  ·  %s" % (cat_txt, tag)) if cat_txt else tag
        self["epg_cat"].setText(i18n.u8(cat_txt))
        self._update_context_footer()

        # Logo / Cover
        lurl = ch.get("logo") or ""
        if lurl != self.cur_logo_url:
            self.cur_logo_url = lurl
            if lurl:
                iptv_api.fetch_logo_async(lurl, lambda u, path: run_ui(self._show_logo_if_match, u, path))
            else:
                try:
                    if self["logo"].instance is not None:
                        self["logo"].instance.setPixmap(gPixmapPtr())
                except Exception:
                    pass

        if ch.get("type") != "live":
            self._show_media_detail(ch)
            return

        def worker():
            sid = ch.get("stream_id")
            if sid:
                self._epg_short_tried.add(sid)
            progs = EPG_STORE.get_programs(ch, self.srv)
            def apply():
                if progs:
                    _t_s, nt = EPG_STORE.peek_now(ch)
                    nsub = ("(%s)" % i18n.u8(nt).strip()) if nt else ""
                    if nsub:
                        raw_l = self["ch_list"].raw_items()
                        for ri, rr in enumerate(raw_l):
                            if rr.get("ch") is ch and rr.get("sub_txt", "") != nsub:
                                rr["sub_txt"] = nsub
                                self["ch_list"].redraw_index(ri)
                                break
                self._prefetch_nearby_live_epg()
                cur_now = self["ch_list"].current_raw()
                if not cur_now or cur_now.get("ch") is not ch:
                    return
                if not progs:
                    self["epg_list"].set_items([])
                    self["epg_desc"].setText(i18n.T("epg_none"))
                    return
                ew = ui_skin.main_layout()["c3_list_w"]
                eh = ui_skin.sy(48)
                try:
                    self["epg_list"].l.setItemHeight(eh)
                except Exception:
                    pass
                entries = [
                    ui_skin.make_epg_entry(p, p[2], p[3], "", ew, eh, is_now=(idx == 0))
                    for idx, p in enumerate(progs)
                ]
                self["epg_list"].setList(entries)
                self["epg_desc"].setText(i18n.u8(progs[0][4] or ""))
            run_ui(apply)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _render_media_info(self, ch, info):
        cur_now = self["ch_list"].current_raw()
        if not cur_now or cur_now.get("ch") is not ch:
            return
        plot = i18n.u8((info.get("plot") or ch.get("plot") or "").strip())
        if plot:
            ch["plot"] = info.get("plot") or ch.get("plot") or ""
        if info.get("cover") and not ch.get("logo"):
            ch["logo"] = info["cover"]
            self.cur_logo_url = info["cover"]
            iptv_api.fetch_logo_async(info["cover"], lambda u, path: run_ui(self._show_logo_if_match, u, path))
        meta = []
        if info.get("year"):
            meta.append(i18n.u8(info["year"]))
        if info.get("duration"):
            meta.append(i18n.u8(info["duration"]))
        if info.get("rating"):
            meta.append("Bewertung %s" % i18n.u8(info["rating"]))
        if info.get("genre"):
            meta.append(i18n.u8(info["genre"]))

        director = i18n.u8(info.get("director") or "")
        cast = i18n.u8(info.get("cast") or "")
        ew = ui_skin.main_layout()["c3_list_w"]
        rows = []
        if meta:
            rows.append(("Daten", "  ·  ".join(meta), ("Regie: " + director) if director else ""))
        elif director:
            rows.append(("Regie", director, ""))
        if cast:
            rows.append(("Besetzung", cast, ""))
        eh = ui_skin.sy(96 if any(r[2] for r in rows) else 48)
        try:
            self["epg_list"].l.setItemHeight(eh)
        except Exception:
            pass
        if rows:
            entries = [
                ui_skin.make_epg_entry(r, r[0], r[1], r[2], ew, eh, is_now=(idx == 0))
                for idx, r in enumerate(rows)
            ]
            self["epg_list"].setList(entries)
        else:
            self["epg_list"].set_items([])
        self["epg_desc"].setText(plot or i18n.u8(ch.get("cat_name") or ""))

    def _show_media_detail(self, ch):
        cached = ch.get("_vod_info")
        if cached is not None and ch.get("_plot_de_done"):
            self._render_media_info(ch, cached)
            return
        # Sofort vorhandenen Text anzeigen, während im Hintergrund Deutsch geladen/übersetzt wird
        init_info = dict(cached) if isinstance(cached, dict) else {
            "plot": ch.get("plot") or "",
            "genre": ch.get("genre") or "",
            "year": ch.get("year") or "",
            "rating": ch.get("rating") or "",
            "director": ch.get("director") or "",
            "cast": ch.get("cast") or "",
        }
        self._render_media_info(ch, init_info)
        ctype = ch.get("type")
        if ctype == "nav_dir":
            return
        if ctype == "local" and iptv_api.is_german_text(init_info.get("plot") or ""):
            ch["_plot_de_done"] = True
            return

        def worker():
            if ctype == "vod" and ch.get("movie_id"):
                info = iptv_api.load_vod_info(self.srv, ch["movie_id"], title_hint=ch.get("name") or "")
            elif ctype == "series" and ch.get("series_id") and not ch.get("ep_id"):
                info = iptv_api.load_series_info(self.srv, ch)
            else:
                de_p = iptv_api.ensure_item_plot_de(ch, srv=self.srv)
                info = dict(init_info)
                if de_p:
                    info["plot"] = de_p
                if info.get("genre"):
                    info["genre"] = iptv_api.translate_genre_de(info["genre"])
            ch["_vod_info"] = info
            ch["_plot_de_done"] = iptv_api.is_german_text(info.get("plot") or "")
            run_ui(self._render_media_info, ch, info)

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _show_logo_if_match(self, url, path):
        if url != self.cur_logo_url or not os.path.exists(path):
            return
        try:
            sz = self["logo"].instance.size()
            self.picload.setPara((sz.width(), sz.height(), 1, 1, False, 1, "#000D1114"))
            self.picload.startDecode(i18n.u8(path))
        except Exception:
            pass

    def _on_logo_decoded(self, picInfo=None):
        try:
            ptr = self.picload.getData()
            if ptr is not None and self["logo"].instance is not None:
                self["logo"].instance.setPixmap(ptr)
        except Exception:
            pass

    def _set_focus_col(self, col):
        self.focus_col = col
        self["cat_list"].set_focused(col == 0)
        self["ch_list"].set_focused(col == 1)

    # ------------------------------------------------------------ Navigation
    def move_up(self):
        if self.focus_col == 0:
            rows = self["cat_list"].raw_items()
            cur = self["cat_list"].getSelectedIndex()
            nxt = cur - 1
            while nxt > 0 and rows[nxt].get("header"):
                nxt -= 1
            if 0 <= nxt < len(rows) and not rows[nxt].get("header"):
                self["cat_list"].moveToIndex(nxt)
                self._apply_cat(nxt)
        else:
            self["ch_list"].up()
            self._schedule_detail()

    def move_down(self):
        if self.focus_col == 0:
            rows = self["cat_list"].raw_items()
            cur = self["cat_list"].getSelectedIndex()
            nxt = cur + 1
            while nxt < len(rows) and rows[nxt].get("header"):
                nxt += 1
            if nxt < len(rows) and not rows[nxt].get("header"):
                self["cat_list"].moveToIndex(nxt)
                self._apply_cat(nxt)
        else:
            self["ch_list"].down()
            self._schedule_detail()

    def _cat_page_step(self, direction):
        rows = self["cat_list"].raw_items()
        if not rows:
            return
        if direction < 0:
            self["cat_list"].pageUp()
        else:
            self["cat_list"].pageDown()
        nxt = self["cat_list"].getSelectedIndex()
        while 0 <= nxt < len(rows) and rows[nxt].get("header"):
            nxt += (1 if direction > 0 else -1)
        if not (0 <= nxt < len(rows)) or rows[nxt].get("header"):
            nxt = 0
        self["cat_list"].moveToIndex(nxt)
        self._apply_cat(nxt)

    def page_up(self):
        if self.focus_col == 1:
            self["ch_list"].pageUp()
            self._schedule_detail()
        else:
            self._cat_page_step(-1)

    def page_down(self):
        if self.focus_col == 1:
            self["ch_list"].pageDown()
            self._schedule_detail()
        else:
            self._cat_page_step(1)

    def move_right(self):
        if self.focus_col == 0 and self.channels:
            self._set_focus_col(1)
        elif self.focus_col == 1:
            self["ch_list"].pageDown()
            self._schedule_detail()

    def move_left(self):
        if self.focus_col == 1:
            self._set_focus_col(0)

    def _build_player_bouquets(self):
        rows = self["cat_list"].raw_items()
        bqs = []
        cur_bq_idx = 0
        for row_idx, entry in enumerate(rows):
            if entry.get("header"):
                continue
            kind = entry.get("kind")
            if kind == "all":
                if any(c["type"] == "live" and c.get("lazy") and not c.get("loaded") for c in self.visible_cats):
                    continue
                tot_l = sum(len(c["items"]) for c in self.visible_cats if c["type"] == "live")
                if tot_l > 5000:
                    continue
                chs = []
                for c in self.visible_cats:
                    if c["type"] == "live":
                        chs.extend(c["items"])
                lbl = i18n.T("all_channels")
            elif kind == "fav":
                chs = [x for x in speicher.favorites(self.srv) if x.get("url")]
                lbl = i18n.T("favorites")
            elif kind == "recent":
                chs = [x for x in speicher.recent_list(self.srv) if x.get("url")]
                lbl = i18n.T("recent")
            elif kind == "cat" and entry.get("cat"):
                cobj = entry["cat"]
                if cobj.get("type") != "live" and row_idx != self.active_cat_row:
                    continue
                src_items = self.channels if row_idx == self.active_cat_row else cobj["items"]
                if isinstance(src_items, iptv_api.DiskShardList):
                    chs = src_items
                else:
                    chs = [x for x in src_items if x.get("url")]
                lbl = cobj["name"]
            else:
                continue
            if not chs:
                continue
            if (not self.viewing_rec) and row_idx == self.active_cat_row:
                cur_bq_idx = len(bqs)
            bqs.append({"name": lbl, "channels": chs})
        if self.viewing_rec:
            rec_chs = [x for x in self.channels if x.get("url")]
            if rec_chs:
                cur_bq_idx = len(bqs)
                bqs.append({"name": i18n.T("cat_recordings"), "channels": rec_chs})
        return bqs, cur_bq_idx

    def _on_series_changed(self):
        self._rebuild_cat_column()
        self._refresh_channel_rows()

    def press_ok(self):
        if self.srv is None:
            self.open_servers()
            return
        if self.focus_col == 0:
            if self.channels:
                self._set_focus_col(1)
            return
        cur = self["ch_list"].current_raw()
        if not cur or not cur.get("ch"):
            return
        ch = cur["ch"]
        if ch.get("type") == "nav_dir":
            self._open_rec_folder_browser(ch.get("_dir"))
            return
        if ch.get("type") == "series" and ch.get("series_id") and not ch.get("url"):
            mb = int(speicher.get_settings().get("buffer_mb", 4))
            self.session.open(LineaSeriesScreen, self.srv, ch, mb, self._on_series_changed)
            return
        if ch.get("url"):
            idx = self["ch_list"].getSelectedIndex()
            mb = int(speicher.get_settings().get("buffer_mb", 4))
            bqs, bqi = self._build_player_bouquets()
            play_list = self.channels
            play_idx = idx
            if play_list and play_list[0].get("type") == "nav_dir":
                play_list = [x for x in play_list if x.get("type") != "nav_dir"]
                play_idx = max(0, idx - 1)
            was_nondefault_local = bool(
                self.viewing_rec and (
                    aufnahmen.is_nondefault_browse_dir()
                    or aufnahmen.is_nondefault_browse_dir(os.path.dirname(i18n.to_unicode(ch.get("url") or "")))
                )
            )
            live_cb = None if was_nondefault_local else (lambda: run_ui(self._refresh_channel_rows))
            def _launch(rsec):
                self.session.openWithCallback(
                    lambda last_pos=None: self._after_player(last_pos, reset_local=was_nondefault_local),
                    LineaPlayerScreen,
                    play_list,
                    play_idx,
                    self.srv,
                    mb,
                    live_cb,
                    bqs,
                    bqi,
                    resume_sec=rsec,
                )
            ask_resume_and_play(self.session, ch, _launch)

    def _after_player(self, last_pos=None, reset_local=False):
        if self.viewing_rec and (reset_local or aufnahmen.is_nondefault_browse_dir()):
            aufnahmen.reset_browse_dir()
            self.cur_logo_url = ""
            try:
                if self["logo"].instance is not None:
                    self["logo"].instance.setPixmap(gPixmapPtr())
            except Exception:
                pass
            self._load_local_recordings(focus_col1=True)
            return
        if isinstance(last_pos, int) and 0 <= last_pos < len(self.channels):
            self._refresh_channel_rows(keep_idx=last_pos)
        else:
            self._refresh_channel_rows()
        self._schedule_detail()

    def press_blue(self):
        cur = self["ch_list"].current_raw()
        if not cur or not cur.get("ch") or self.srv is None:
            return
        ch = cur["ch"]
        if ch.get("type") == "nav_dir":
            return
        if ch.get("type") in ("vod", "local"):
            an = speicher.toggle_seen(speicher.watch_key(ch))
            self._refresh_channel_rows()
            self._load_channel_detail()
            self.session.open(MessageBox, i18n.T("watched_on" if an else "watched_off"), MessageBox.TYPE_INFO, timeout=2)
        else:
            an = speicher.toggle_fav(self.srv, ch)
            rows = self["cat_list"].raw_items()
            cur_row_kind = rows[self.active_cat_row].get("kind") if 0 <= self.active_cat_row < len(rows) else ""
            self._rebuild_cat_column()
            if cur_row_kind == "fav":
                for idx, r in enumerate(self["cat_list"].raw_items()):
                    if r.get("kind") == "fav":
                        self._apply_cat(idx)
                        break
                else:
                    self._refresh_channel_rows()
            else:
                self._refresh_channel_rows()
            self.session.open(MessageBox, i18n.T("fav_added" if an else "fav_removed"), MessageBox.TYPE_INFO, timeout=2)

    def open_search(self):
        if self.srv is None:
            return
        def on_query(q):
            if not q:
                return
            q_u = i18n.to_unicode(q).strip()
            if not q_u:
                return
            self["col2_title"].setText("Suche nach „%s“ …" % i18n.u8(q_u))
            self.channels = []
            self["ch_list"].set_items([])
            self._cat_fetch_seq = getattr(self, "_cat_fetch_seq", 0) + 1
            my_sseq = self._cat_fetch_seq
            srv_ref = self.srv
            cats_ref = list(self.visible_cats)

            def _w_search():
                found = iptv_api.search_server_items(srv_ref, cats_ref, q_u, limit=800)
                has_vs = any(x.get("type") in ("vod", "series") for x in found)
                sm = speicher.get_settings().get("vod_sort", "added")
                sorted_f = iptv_api.sort_vod_series(found, sm) if has_vs else found

                def _d_search():
                    if my_sseq != getattr(self, "_cat_fetch_seq", 0):
                        return
                    self.viewing_rec = False
                    self._cur_view_is_vod_series = has_vs
                    if has_vs:
                        self._cur_view_base_title = "Suche: %s" % i18n.u8(q_u)
                        self._cur_raw_vod_items = list(found)
                        self.channels = sorted_f
                        self["col2_title"].setText("%s (%d)  ·  %s" % (self._cur_view_base_title, len(found), i18n.u8(iptv_api.vod_sort_short(sm))))
                    else:
                        self._cur_raw_vod_items = None
                        self.channels = sorted_f
                        self["col2_title"].setText(i18n.T("search_header") % (i18n.u8(q_u), len(found)))
                    self._refresh_channel_rows(keep_idx=0)
                    self._set_focus_col(1 if found else 0)
                    self._schedule_detail()
                    if not found:
                        self.session.open(MessageBox, i18n.T("search_none") % i18n.u8(q_u), MessageBox.TYPE_INFO, timeout=2)

                run_ui(_d_search)

            t_s = threading.Thread(target=_w_search)
            t_s.daemon = True
            t_s.start()

        self.session.openWithCallback(on_query, VirtualKeyBoard, title=i18n.T("search_prompt"), text="")

    def open_servers(self):
        self.session.open(LineaServerScreen, self._on_server_or_settings_changed)

    def open_settings(self):
        self.session.open(LineaSettingsScreen, self.srv, self.all_cats, self._on_server_or_settings_changed)

    def open_timers(self):
        self.session.open(LineaTimerManagerScreen)

    def _load_local_recordings(self, focus_col1=True, keep_idx=None):
        self.viewing_rec = True
        self._cur_view_is_vod_series = False
        self._cur_raw_vod_items = None
        self.search_filter = ""
        cur_dir = aufnahmen.get_browse_dir()
        movies = aufnahmen.scan_local_movies(cur_dir)
        nav_entry = {
            "name": "...   [%s]" % i18n.to_unicode(cur_dir),
            "type": "nav_dir",
            "url": "",
            "logo": "",
            "epg_id": "",
            "cat_name": i18n.T("cat_dir_switch"),
            "plot": i18n.T("cat_dir_hint") % i18n.to_unicode(cur_dir),
            "_dir": cur_dir,
        }
        self.channels = [nav_entry] + movies
        self["col2_title"].setText("%s (%d)" % (i18n.T("cat_recordings"), len(movies)))
        default_keep = (1 if movies else 0) if keep_idx is None else keep_idx
        self._refresh_channel_rows(keep_index_override=default_keep)
        if focus_col1:
            self._set_focus_col(1)
        self._schedule_detail()

    def open_recordings(self):
        self._load_local_recordings(focus_col1=True)

    def press_rec(self):
        if self.srv is None:
            return
        if self.focus_col != 1:
            self.open_timers()
            return
        cur = self["ch_list"].current_raw()
        ch = cur.get("ch") if cur else None
        if not ch:
            return
        ctype = ch.get("type", "live")
        if ctype == "series" and ch.get("series_id") and not ch.get("url"):
            mb = int(speicher.get_settings().get("buffer_mb", 4))
            self.session.open(LineaSeriesScreen, self.srv, ch, mb, self._on_series_changed)
            return
        if not ch.get("url"):
            return
        if ctype == "nav_dir":
            return
        if ctype == "local" or (ch.get("url") or "").startswith("/"):
            self.open_timers()
            return
        if ctype == "live":
            progs = EPG_STORE.get_programs(ch, self.srv)
            t_str = progs[0][3] if progs else ""
            d_str = progs[0][4] if progs else ""
            job, state = aufnahmen.toggle_live_recording(ch, title=t_str, desc=d_str)
            self._tick_clock()
            if state == "started" and job:
                self.session.open(MessageBox, i18n.T("rec_started") % os.path.basename(job["path"]), MessageBox.TYPE_INFO, timeout=2)
            elif state == "stopped" and job:
                self.session.open(MessageBox, i18n.T("rec_stopped") % os.path.basename(job["path"]), MessageBox.TYPE_INFO, timeout=2)
        else:
            info = ch.get("_vod_info") or {}
            desc = (info.get("plot") or ch.get("plot") or "")
            job, state = aufnahmen.start_vod_download(ch, desc=desc, srv=self.srv, info=info or None)
            self._tick_clock()
            if state == "started" and job:
                self.session.open(MessageBox, i18n.T("dl_started") % (os.path.dirname(job["path"]), os.path.basename(job["path"])), MessageBox.TYPE_INFO, timeout=2)
            else:
                self.session.open(MessageBox, i18n.T("rec_exists"), MessageBox.TYPE_INFO, timeout=2)

    def open_cat_filter(self):
        if self.focus_col == 0:
            row = self["cat_list"].current_raw()
            if row and row.get("kind") == "rec":
                self._run_enrich_all()
                return
        if self.focus_col == 1:
            cur = self["ch_list"].current_raw()
            ch = cur.get("ch") if cur else None
            if ch and ch.get("type") == "nav_dir":
                self._run_enrich_all()
                return
            if ch and ch.get("type") == "local":
                self._open_local_meta_menu(ch)
                return
            if ch:
                progs = EPG_STORE.get_programs(ch, self.srv) if ch.get("type", "live") == "live" else []
                self.session.open(LineaEventInfoScreen, ch, self.srv, progs)
                return
        if self.srv and self.all_cats:
            def on_cats_done(saved=False):
                if saved:
                    self.reload_playlist(reparse_only=True)
            self.session.openWithCallback(on_cats_done, LineaCatFilterScreen, self.srv, self.all_cats)

    def _open_rec_folder_browser(self, cur_dir=None):
        base = i18n.u8(cur_dir or aufnahmen.get_browse_dir())
        norm = base.rstrip(i18n.u8("/")) or i18n.u8("/")
        start = os.path.dirname(norm) or i18n.u8("/")
        if not os.path.isdir(start):
            start = base
        def on_picked(new_dir):
            if not new_dir:
                return
            aufnahmen.set_browse_dir(new_dir)
            self._load_local_recordings(focus_col1=True)
        self.session.open(LineaFolderScreen, start_dir=start, on_pick_cb=on_picked, allow_default=True)

    def _open_local_meta_menu(self, ch):
        opts = [
            (i18n.T("meta_fetch_one"), "one"),
            (i18n.T("meta_fetch_custom"), "custom"),
            (i18n.T("meta_fetch_all"), "all"),
            (i18n.T("meta_show_info"), "info"),
            (i18n.T("act_rec_delete"), "delete"),
        ]
        def on_pick(sel):
            if not sel:
                return
            act = sel[1]
            if act == "one":
                self._run_enrich_one(ch)
            elif act == "custom":
                q_def, _yr = aufnahmen.clean_movie_query(ch.get("name") or "")
                def on_kb(txt):
                    if txt is not None and txt.strip():
                        self._run_enrich_one(ch, custom_title=txt.strip())
                self.session.openWithCallback(on_kb, VirtualKeyBoard, title=i18n.T("meta_prompt_title"), text=i18n.u8(q_def))
            elif act == "all":
                self._run_enrich_all()
            elif act == "info":
                self.session.open(LineaEventInfoScreen, ch, self.srv, [])
            elif act == "delete":
                nm = i18n.u8(ch.get("name") or os.path.basename(ch.get("url") or ""))
                def on_conf(ok):
                    if not ok:
                        return
                    res = aufnahmen.delete_local_movie(ch)
                    if res:
                        self._load_local_recordings(focus_col1=True, keep_idx=self["ch_list"].getSelectedIndex())
                        self.session.open(MessageBox, i18n.T("rec_deleted") % nm, MessageBox.TYPE_INFO, timeout=2)
                    else:
                        self.session.open(MessageBox, i18n.T("rec_delete_err") % nm, MessageBox.TYPE_ERROR, timeout=3)
                self.session.openWithCallback(on_conf, MessageBox, i18n.T("rec_delete_confirm") % nm, MessageBox.TYPE_YESNO)
        self.session.openWithCallback(on_pick, ChoiceBox, title=i18n.T("meta_menu_title") % i18n.u8(ch.get("name") or ""), list=opts)

    def _run_enrich_one(self, ch, custom_title=None):
        q_show = custom_title or (aufnahmen.clean_movie_query(ch.get("name") or "")[0])
        self["epg_desc"].setText(i18n.T("meta_fetching") % i18n.u8(q_show))
        def worker():
            ok, gp, gd, q_used = aufnahmen.enrich_local_movie(ch, custom_query=custom_title, srv=self.srv, all_cats=self.all_cats, force=True)
            def done():
                self.cur_logo_url = ""
                self._load_channel_detail()
                self._refresh_channel_rows()
                if ok:
                    msg = i18n.T("meta_done_one") % (i18n.u8(q_used), "Ja" if gp else "Nein", "Ja" if gd else "Nein")
                else:
                    msg = i18n.T("meta_none_found") % i18n.u8(q_used)
                self.session.open(MessageBox, msg, MessageBox.TYPE_INFO, timeout=3)
            run_ui(done)
        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _run_enrich_all(self):
        self["epg_desc"].setText("Lade fehlende Poster & Beschreibungen …")
        def on_prog(idx, total, nm):
            run_ui(lambda: self["epg_desc"].setText("Lade (%d/%d): %s" % (idx, total, i18n.u8(nm))))
        def worker():
            updated, total = aufnahmen.enrich_missing_local_movies(srv=self.srv, all_cats=self.all_cats, progress_cb=on_prog)
            def done():
                self.cur_logo_url = ""
                if self.viewing_rec:
                    self._load_local_recordings(focus_col1=(self.focus_col == 1), keep_idx=self["ch_list"].getSelectedIndex())
                else:
                    self._load_channel_detail()
                msg = i18n.T("meta_all_present") if total == 0 else (i18n.T("meta_done_all") % (updated, total))
                self.session.open(MessageBox, msg, MessageBox.TYPE_INFO, timeout=3)
            run_ui(done)
        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def _on_server_or_settings_changed(self, reparse_only=False):
        self.reload_playlist(reparse_only=reparse_only)

    def press_exit(self):
        if self.viewing_rec and aufnahmen.is_nondefault_browse_dir():
            aufnahmen.reset_browse_dir()
            self.cur_logo_url = ""
            try:
                if self["logo"].instance is not None:
                    self["logo"].instance.setPixmap(gPixmapPtr())
            except Exception:
                pass
            self._load_local_recordings(focus_col1=True)
            return
        if self.focus_col == 1:
            if self.viewing_rec:
                self._apply_cat(self.active_cat_row)
            self._set_focus_col(0)
            return
        if self.viewing_rec:
            self._apply_cat(self.active_cat_row)
            self._set_focus_col(0)
            return
        aufnahmen.reset_browse_dir()
        self.close()


# ================================================================ EPG / Film Info Detail Screen (INFO-Taste)
class LineaEventInfoScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session, ch, srv=None, progs=None):
        self.skin = ui_skin.build_event_info_skin()
        Screen.__init__(self, session)
        self.ch = ch or {}
        self.srv = srv
        self.progs = list(progs or [])
        self.vod_info = {}
        self._poster_url = ""

        self["title"] = Label(i18n.u8(self.ch.get("name", "Info")))
        self["clock"] = Label("")
        self["info_time"] = Label("")
        self["info_dur"] = Label("")
        self["info_chan"] = Label("")
        self["body"] = ScrollLabel("")
        self["poster"] = Pixmap()
        self["rating_bg"] = Label("")
        self["rating_fg"] = Label("")
        self["rating_val"] = Label("")
        self["key_green"] = Label("")
        self["key_yellow"] = Label("")
        self["key_blue"] = Label(i18n.T("rec_btn_mgr"))
        self["hint"] = Label("Hoch / Runter = Scrollen   ·   OK / INFO / EXIT = Schließen")

        self.picload = ePicLoad()
        self._pic_conn = connect_picload(self.picload, self._on_poster_decoded)
        self.clock_timer = make_timer()
        self._clock_conn = connect_timer(self.clock_timer, self._tick_clock)

        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions", "ColorActions", "InfobarActions", "InfobarEPGActions", "LineaRecActions"],
            {
                "ok": self.close,
                "cancel": self.close,
                "info": self.close,
                "showEventInfo": self.close,
                "green": self.press_green,
                "rec": self.press_green,
                "yellow": self.press_yellow,
                "blue": self.open_timers,
                "timers": self.open_timers,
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
        self._set_rating(0)
        self._load_poster(self.ch.get("logo") or "")
        self._load_content()

    def _on_close(self):
        try:
            self.clock_timer.stop()
        except Exception:
            pass

    def _tick_clock(self):
        lt = time.localtime()
        if i18n.active_code() == "de":
            _wdays = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
            self["clock"].setText("%s, %s" % (_wdays[lt.tm_wday], time.strftime("%d.%m.%Y  %H:%M:%S", lt)))
        else:
            self["clock"].setText(time.strftime("%a, %d.%m.%Y  %H:%M:%S", lt))

    def _load_poster(self, url):
        u = (url or "").strip()
        if not u or u == self._poster_url:
            return
        self._poster_url = u
        iptv_api.fetch_logo_async(u, lambda uu, path: run_ui(self._show_poster_if_match, uu, path))

    def _show_poster_if_match(self, url, path):
        if url != self._poster_url or not os.path.exists(path) or self.instance is None:
            return
        try:
            sz = self["poster"].instance.size()
            self.picload.setPara((sz.width(), sz.height(), 1, 1, False, 1, "#0013191C"))
            self.picload.startDecode(i18n.u8(path))
        except Exception:
            pass

    def _on_poster_decoded(self, picInfo=None):
        try:
            ptr = self.picload.getData()
            if ptr is not None and self["poster"].instance is not None:
                self["poster"].instance.setPixmap(ptr)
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
        if val > 10.0:
            val = 10.0
        self["rating_bg"].show()
        self["rating_fg"].show()
        try:
            full_w = self["rating_bg"].instance.size().width()
            cur_h = self["rating_fg"].instance.size().height()
            w = max(2, int(full_w * (val / 10.0)))
            self["rating_fg"].instance.resize(eSize(w, cur_h))
        except Exception:
            pass
        self["rating_val"].setText("%.1f / 10" % val)

    def _update_action_labels(self):
        if self.ch.get("type", "live") == "live":
            rec = aufnahmen.is_recording_channel(self.ch)
            self["key_green"].setText(i18n.T("rec_btn_stop_now" if rec else "rec_btn_now"))
            self["key_yellow"].setText(i18n.T("rec_btn_timer") if self.progs else "")
        elif self.ch.get("url"):
            self["key_green"].setText(i18n.T("rec_btn_dl"))
            self["key_yellow"].setText("")
        else:
            self["key_green"].setText("")
            self["key_yellow"].setText("")

    def press_green(self):
        ctype = self.ch.get("type", "live")
        if not self.ch.get("url"):
            return
        if ctype == "nav_dir":
            return
        if ctype == "local" or (self.ch.get("url") or "").startswith("/"):
            self.open_timers()
            return
        if ctype == "live":
            title = self.progs[0][3] if self.progs else ""
            desc = self.progs[0][4] if self.progs else ""
            job, state = aufnahmen.toggle_live_recording(self.ch, title=title, desc=desc)
            self._update_action_labels()
            if state == "started" and job:
                self.session.open(MessageBox, i18n.T("rec_started") % os.path.basename(job["path"]), MessageBox.TYPE_INFO, timeout=2)
            elif state == "stopped" and job:
                self.session.open(MessageBox, i18n.T("rec_stopped") % os.path.basename(job["path"]), MessageBox.TYPE_INFO, timeout=2)
        else:
            desc = (self.vod_info.get("plot") or self.ch.get("plot") or "")
            job, state = aufnahmen.start_vod_download(self.ch, desc=desc, srv=self.srv, info=self.vod_info or None)
            if state == "started" and job:
                self.session.open(MessageBox, i18n.T("dl_started") % (os.path.dirname(job["path"]), os.path.basename(job["path"])), MessageBox.TYPE_INFO, timeout=2)
            else:
                self.session.open(MessageBox, i18n.T("rec_exists"), MessageBox.TYPE_INFO, timeout=2)

    def press_yellow(self):
        if self.ch.get("type", "live") != "live" or not self.progs:
            return
        opts = []
        for p in self.progs[:6]:
            st_ts, _sp_ts, t_str, title, _desc = p
            existing = aufnahmen.has_timer_for(self.ch, st_ts)
            tag = "[TIMER √] " if existing else ""
            lbl = "%s%s · %s" % (tag, i18n.u8(t_str), i18n.u8(title))
            opts.append((lbl, p))
        def picked(sel):
            if not sel:
                return
            p = sel[1]
            existing = aufnahmen.has_timer_for(self.ch, p[0])
            if existing:
                aufnahmen.remove_timer(existing["id"])
                self.session.open(MessageBox, i18n.T("timer_removed") % i18n.u8(p[3]), MessageBox.TYPE_INFO, timeout=2)
            else:
                _t, st = aufnahmen.add_epg_timer(self.ch, p)
                if st == "added":
                    self.session.open(MessageBox, i18n.T("timer_added") % (i18n.u8(p[3]), i18n.u8(p[2])), MessageBox.TYPE_INFO, timeout=2)
        self.session.openWithCallback(picked, ChoiceBox, title=i18n.T("timer_pick"), list=opts)

    def open_timers(self):
        self.session.open(LineaTimerManagerScreen)

    def _load_content(self):
        self._update_action_labels()
        ch = self.ch
        if ch.get("type", "live") != "live":
            info = ch.get("_vod_info")
            if info is None and ch.get("type") == "vod" and ch.get("movie_id") and self.srv:
                self._render_vod(info or {})
                def w():
                    res = iptv_api.load_vod_info(self.srv, ch["movie_id"])
                    ch["_vod_info"] = res
                    run_ui(self._render_vod, res)
                t = threading.Thread(target=w)
                t.daemon = True
                t.start()
            else:
                self._render_vod(info or {})
            return

        if not self.progs and self.srv:
            self["info_time"].setText(i18n.T("epg_loading"))
            def w():
                ps = EPG_STORE.get_programs(ch, self.srv)
                run_ui(self._render_live, ps)
            t = threading.Thread(target=w)
            t.daemon = True
            t.start()
        else:
            self._render_live(self.progs)

    def _render_live(self, progs):
        if self.instance is None:
            return
        self.progs = list(progs or [])
        self._update_action_labels()
        ch_name = i18n.u8(self.ch.get("name", ""))
        self["info_chan"].setText(ch_name)
        if not progs:
            self["title"].setText(ch_name)
            self["info_time"].setText("")
            self["info_dur"].setText("")
            self["body"].setText(i18n.T("epg_none"))
            return
        st_ts, sp_ts, _t_str, title, desc = progs[0]
        self["title"].setText(i18n.u8(title) or ch_name)
        _wd_s = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
        lt_s = time.localtime(st_ts)
        self["info_time"].setText("%s %s" % (_wd_s[lt_s.tm_wday], time.strftime("%d.%m.  %H:%M", lt_s)))
        dur_m = max(1, int((sp_ts - st_ts) // 60))
        self["info_dur"].setText("%d min" % dur_m)

        parts = [i18n.u8(title), i18n.u8(desc or "").strip() or i18n.T("epg_none")]
        if len(progs) > 1:
            parts.append("Danach:")
            for p in progs[1:4]:
                line = "%s · %s" % (i18n.u8(p[2]), i18n.u8(p[3]))
                if p[4]:
                    line += "\n%s" % i18n.u8(p[4])
                parts.append(line)
        self["body"].setText("\n\n".join(parts))

    def _render_vod(self, info):
        if self.instance is None:
            return
        self.vod_info = dict(info or {})
        self._update_action_labels()
        ch = self.ch
        nm = i18n.u8(ch.get("name", ""))
        self["title"].setText(nm)
        self["info_time"].setText(i18n.u8(info.get("year") or ""))
        self["info_dur"].setText(i18n.u8(info.get("duration") or ""))
        self["info_chan"].setText(i18n.u8(ch.get("cat_name") or ""))
        if info.get("cover"):
            self._load_poster(info.get("cover"))
        self._set_rating(info.get("rating"))

        parts = [nm]
        if info.get("genre"):
            parts.append(i18n.u8(info["genre"]))
        plot = i18n.u8((info.get("plot") or ch.get("plot") or "").strip())
        if plot:
            parts.append(plot)
        credits = []
        if info.get("director"):
            credits.append("Regie: %s" % i18n.u8(info["director"]))
        if info.get("cast"):
            credits.append("Mit: %s" % i18n.u8(info["cast"]))
        if credits:
            parts.append("\n".join(credits))
        self["body"].setText("\n\n".join(parts) if parts else i18n.u8(ch.get("cat_name") or ""))


# ================================================================ Aufnahmen & EPG-Timer Manager
class LineaTimerManagerScreen(Screen):
    ALLOW_SUSPEND = getattr(Screen, "SUSPEND_STOPS", True)

    def __init__(self, session):
        self.skin = ui_skin.build_list_skin("LineaTimerManagerScreen", title_color="#00E5B243")
        Screen.__init__(self, session)
        self["title"] = Label(i18n.T("rec_mgr_title"))
        self["sub"] = Label(i18n.u8(aufnahmen.ensure_rec_dir()))
        self["hint"] = Label(i18n.T("rec_mgr_hint"))
        lw = ui_skin.desktop_wh()[0] - ui_skin.sx(228)
        self["list"] = LineaList(lw, ui_skin.sy(54), font_big=23, font_small=18)
        self["list"].set_focused(True)

        self["actions"] = ActionMap(
            ["OkCancelActions", "ColorActions", "DirectionActions", "LineaRecActions"],
            {
                "ok": self.press_stop_or_del,
                "red": self.press_stop_or_del,
                "yellow": self._render,
                "cancel": self.close,
                "timers": self.close,
                "up": self["list"].up,
                "down": self["list"].down,
                "left": self["list"].pageUp,
                "right": self["list"].pageDown,
            },
            -1,
        )
        self.refresh_timer = make_timer()
        self._ref_conn = connect_timer(self.refresh_timer, self._render)
        self.onLayoutFinish.append(self._start)
        self.onClose.append(self._stop)

    def _start(self):
        self._render()
        self.refresh_timer.start(2000, False)

    def _stop(self):
        try:
            self.refresh_timer.stop()
        except Exception:
            pass

    def _render(self):
        keep = max(0, self["list"].getSelectedIndex())
        rows = []
        act = aufnahmen.active_jobs()
        if act:
            rows.append({"header": True, "label": i18n.TU("rec_sec_active")})
            for j in act:
                el = max(0, int(time.time() - j["started_at"]))
                mb = j.get("bytes", 0) / (1024.0 * 1024.0)
                if j["kind"] == "live":
                    lbl = "● REC  %s — %s  [%02d:%02d · %.1f MB]" % (
                        i18n.to_unicode(j["ch_name"]),
                        i18n.to_unicode(j["title"]),
                        el // 60, el % 60, mb,
                    )
                else:
                    tot = j.get("total_bytes", 0)
                    pct = (" (%d%%)" % int(j["bytes"] * 100 / tot)) if tot > 0 else ""
                    lbl = "↓ DL  %s  [%.1f MB%s · %d KB/s]" % (
                        i18n.to_unicode(j["title"]), mb, pct, int(j.get("kbps", 0)),
                    )
                rows.append({"label": lbl, "kind": "job", "id": j["id"], "title": j["title"]})

        timers = aufnahmen.list_timers()
        if timers:
            rows.append({"header": True, "label": i18n.TU("rec_sec_timers")})
            for t in timers:
                st_str = time.strftime("%d.%m %H:%M", time.localtime(int(t.get("start", 0))))
                sp_str = time.strftime("%H:%M", time.localtime(int(t.get("stop", 0))))
                status_map = {"pending": "Geplant", "recording": "● Läuft", "done": "√ Fertig", "missed": "Verpasst", "error": "Fehler"}
                st_lbl = status_map.get(t.get("status", "pending"), t.get("status", ""))
                lbl = "[%s]  %s–%s  ·  %s — %s" % (
                    st_lbl, st_str, sp_str,
                    i18n.to_unicode((t.get("ch") or {}).get("name", "")),
                    i18n.to_unicode(t.get("title", "")),
                )
                rows.append({"label": lbl, "kind": "timer", "id": t["id"], "title": t.get("title", "")})

        hist = aufnahmen.history_jobs()
        if hist:
            rows.append({"header": True, "label": i18n.TU("rec_sec_history")})
            for h in hist[:10]:
                mb = h.get("bytes", 0) / (1024.0 * 1024.0)
                tag = "√" if h.get("status") == "done" else "×"
                lbl = "%s  %s  (%.1f MB)" % (tag, i18n.to_unicode(os.path.basename(h.get("path", ""))), mb)
                rows.append({"label": lbl, "kind": "hist", "id": h["id"]})

        if not rows:
            rows.append({"label": i18n.TU("rec_mgr_empty"), "kind": "none"})
        self["list"].set_items(rows, keep_index=keep)

    def press_stop_or_del(self):
        cur = self["list"].current_raw()
        if not cur or cur.get("header"):
            return
        k = cur.get("kind")
        if k == "job":
            aufnahmen.stop_job(cur["id"])
            self._render()
        elif k == "timer":
            aufnahmen.remove_timer(cur["id"])
            self._render()


# Embedded inside DMC (PluginDescriptor & autostart werden über DMC\plugin.py gesteuert)
