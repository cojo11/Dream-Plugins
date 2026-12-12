# -*- coding: utf-8 -*-
"""Shadow-WQHD Skin-Builder für LineaMediaCenter (1280x720, 1920x1080, 2560x1440)."""
from __future__ import division
import os
from enigma import getDesktop, gFont, RT_HALIGN_LEFT, RT_HALIGN_CENTER, RT_VALIGN_CENTER
from Components.MultiContent import MultiContentEntryText, MultiContentEntryPixmapAlphaBlend
from Tools.LoadPixmap import LoadPixmap

from . import mc_store

_YT_ICON_CACHE = {}


def _load_row_icon(icon_name):
    if not icon_name:
        return None
    if icon_name in _YT_ICON_CACHE:
        return _YT_ICON_CACHE[icon_name]
    base = os.path.dirname(os.path.abspath(__file__))
    p = os.path.join(base, "yt", "icons", icon_name)
    px = None
    if os.path.isfile(p):
        try:
            px = LoadPixmap(p)
        except Exception:
            px = None
    _YT_ICON_CACHE[icon_name] = px
    return px

COL_BG = 0x000E1215
COL_CARD = 0x0013191C
COL_HEADER_ROW = 0x001B2429
COL_ROW_SEL = 0x001E3A5F
COL_ROW_ACT = 0x0028343B
COL_BORDER_ACCENT = 0x004D79A8
COL_TEXT = 0x00FFFFFF
COL_TEXT_DIM = 0x00A6B2BA
COL_GOLD = 0x00E5B243


def desktop_wh():
    sz = getDesktop(0).size()
    return sz.width(), sz.height()


def sx(val):
    w, _ = desktop_wh()
    return int(round(val * (w / 1920.0)))


def sy(val):
    _, h = desktop_wh()
    return int(round(val * (h / 1080.0)))


def sf(val):
    _, h = desktop_wh()
    return max(15, int(round(val * 1.07 * (h / 1080.0))))


def _scrollbar_attrs():
    base = os.path.dirname(os.path.abspath(__file__))
    sw = os.path.join(base, "scroll_blue.png")
    sb = os.path.join(base, "scroll_bg.png")
    if os.path.isfile(sw) and os.path.isfile(sb):
        return (
            'scrollbarMode="showOnDemand" scrollbarWidth="6" scrollbarSliderBorderWidth="0" '
            'scrollbarSliderPicture="%s" scrollbarValuePicture="%s" scrollbarSliderBackgroundPicture="%s"'
            % (sw, sw, sb)
        )
    return 'scrollbarMode="showOnDemand"'


def main_layout():
    w, h = desktop_wh()
    top_h = sy(64)
    foot_h = sy(58)
    body_y = top_h + sy(4)
    body_h = h - body_y - foot_h - sy(4)

    c1_x = sx(8)
    c1_w = sx(394)
    c2_x = c1_x + c1_w + sx(10)
    c2_w = sx(768)
    c3_x = c2_x + c2_w + sx(12)
    c3_w = w - c3_x - sx(14)

    return {
        "w": w, "h": h,
        "top_h": top_h, "foot_h": foot_h,
        "body_y": body_y, "body_h": body_h,
        "c1_x": c1_x, "c1_w": c1_w, "c1_list_w": c1_w - sx(8),
        "c2_x": c2_x, "c2_w": c2_w, "c2_list_w": c2_w - sx(8),
        "c3_x": c3_x, "c3_w": c3_w,
        "dl_bar_w": sx(446), "dl_bar_h": max(4, sy(10)),
    }


def build_main_skin():
    lo = main_layout()
    w, h = lo["w"], lo["h"]
    top_h, foot_h = lo["top_h"], lo["foot_h"]
    body_y, body_h = lo["body_y"], lo["body_h"]
    c1_x, c1_w = lo["c1_x"], lo["c1_w"]
    c2_x, c2_w = lo["c2_x"], lo["c2_w"]
    c3_x, c3_w = lo["c3_x"], lo["c3_w"]

    sep1_x = c1_x + c1_w + sx(4)
    sep2_x = c2_x + c2_w + sx(5)

    poster_box_h = sy(340)
    poster_w = min(c3_w - sx(32), sx(540))
    poster_h = sy(316)
    poster_x = c3_x + (c3_w - poster_w) // 2
    poster_y = body_y + sy(12)

    meta_y = body_y + poster_box_h + sy(4)
    meta_h = sy(114)
    desc_y = meta_y + meta_h + sy(12)
    desc_h = max(sy(180), body_y + body_h - desc_y - sy(10))

    foot_y = h - foot_h
    bar_off = foot_y + sy(16)
    bar_h = sy(26)
    sb_attr = _scrollbar_attrs()

    return """
    <screen name="LineaMCMainScreen" position="0,0" size="%d,%d" flags="wfNoBorder" backgroundColor="#000E1215">
        <eLabel position="0,0" size="%d,%d" backgroundColor="#000E1215" zPosition="-5" />

        <!-- Kopfleiste -->
        <eLabel position="0,0" size="%d,%d" backgroundColor="#0028343B" zPosition="-1" />
        <eLabel position="0,%d" size="%d,2" backgroundColor="#0041535C" zPosition="0" />
        <widget name="brand" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0028343B" valign="center" transparent="1" />
        <widget name="portal_badge" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#0028343B" halign="center" valign="center" transparent="1" />
        <widget name="hdd_badge" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00A6B2BA" backgroundColor="#0028343B" halign="center" valign="center" transparent="1" />
        <widget name="dl_badge" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0028343B" halign="center" valign="center" transparent="1" zPosition="2" />
        <widget name="dl_bar_bg" position="%d,%d" size="%d,%d" backgroundColor="#00151C20" zPosition="2" />
        <widget name="dl_bar_fg" position="%d,%d" size="%d,%d" backgroundColor="#003B9EFF" zPosition="3" />
        <widget name="clock" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#0028343B" halign="right" valign="center" transparent="1" />

        <!-- Spalte 1: Portale -->
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#0013191C" zPosition="-1" />
        <widget name="portal_list" position="%d,%d" size="%d,%d" backgroundColor="#0013191C" transparent="0" enableWrapAround="0" %s />
        <eLabel position="%d,%d" size="2,%d" backgroundColor="#0041535C" zPosition="0" />

        <!-- Spalte 2: Sendungen / Filme -->
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#0013191C" zPosition="-1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#001B2429" zPosition="0" />
        <widget name="col2_title" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#001B2429" valign="center" transparent="1" zPosition="1" />
        <eLabel position="%d,%d" size="%d,1" backgroundColor="#0041535C" zPosition="0" />
        <widget name="item_list" position="%d,%d" size="%d,%d" backgroundColor="#0013191C" transparent="0" enableWrapAround="0" %s />
        <eLabel position="%d,%d" size="2,%d" backgroundColor="#0041535C" zPosition="1" />

        <!-- Spalte 3: Rechts Poster (ohne TV-Bild) + Details -->
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#0013191C" zPosition="-1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#000D1114" zPosition="0" />
        <widget name="logo" position="%d,%d" size="%d,%d" alphatest="blend" transparent="1" zPosition="2" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#001B2429" zPosition="0" />
        <eLabel position="%d,%d" size="%d,1" backgroundColor="#0041535C" zPosition="1" />
        <widget name="det_meta" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#001B2429" valign="center" transparent="1" zPosition="2" />
        <widget name="det_title" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#001B2429" valign="center" transparent="1" zPosition="2" />
        <widget name="det_desc" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00B8C2C8" backgroundColor="#0013191C" transparent="1" />

        <!-- Fusszeile mit Farbstreifen -->
        <eLabel position="0,%d" size="%d,2" backgroundColor="#0041535C" zPosition="0" />
        <eLabel position="0,%d" size="%d,%d" backgroundColor="#0028343B" zPosition="-1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#00E53935" zPosition="1" />
        <widget name="key_red" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#0028343B" halign="left" valign="center" transparent="1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#00669900" zPosition="1" />
        <widget name="key_green" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#0028343B" halign="left" valign="center" transparent="1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#00E5B243" zPosition="1" />
        <widget name="key_yellow" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#0028343B" halign="left" valign="center" transparent="1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#003B9EFF" zPosition="1" />
        <widget name="key_blue" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#0028343B" halign="left" valign="center" transparent="1" />
        <widget name="hint" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00A6B2BA" backgroundColor="#0028343B" halign="right" valign="center" transparent="1" />
    </screen>
    """ % (
        w, h,
        w, h,
        w, top_h,
        top_h, w,
        sx(18), sy(8), sx(524), sy(48), sf(26),
        sx(546), sy(10), sx(342), sy(44), sf(21),
        sx(892), sy(10), sx(512), sy(44), sf(20),
        sx(892), sy(4), sx(512), sy(34), sf(19),
        sx(925), sy(43), lo["dl_bar_w"], lo["dl_bar_h"],
        sx(925), sy(43), lo["dl_bar_w"], lo["dl_bar_h"],
        w - sx(512), sy(10), sx(494), sy(44), sf(23),

        c1_x, body_y, c1_w, body_h,
        c1_x + sx(4), body_y + sy(2), lo["c1_list_w"], body_h - sy(4), sb_attr,
        sep1_x, body_y, body_h,

        c2_x, body_y, c2_w, body_h,
        c2_x, body_y, c2_w, sy(46),
        c2_x + sx(14), body_y, c2_w - sx(24), sy(46), sf(25),
        c2_x, body_y + sy(46), c2_w,
        c2_x + sx(4), body_y + sy(50), lo["c2_list_w"], body_h - sy(56), sb_attr,
        sep2_x, body_y, body_h,

        c3_x, body_y, c3_w, body_h,
        c3_x, body_y, c3_w, poster_box_h,
        poster_x, poster_y, poster_w, poster_h,
        c3_x, meta_y, c3_w, meta_h,
        c3_x, meta_y, c3_w,
        c3_x + sx(16), meta_y + sy(5), c3_w - sx(32), sy(38), sf(22),
        c3_x + sx(16), meta_y + sy(45), c3_w - sx(32), sy(64), sf(27),
        c3_x + sx(16), desc_y, c3_w - sx(32), desc_h, sf(24),

        foot_y - sy(2), w,
        foot_y, w, foot_h,
        sx(24), bar_off, sx(6), bar_h,
        sx(38), foot_y + sy(6), sx(170), foot_h - sy(12), sf(22),
        sx(218), bar_off, sx(6), bar_h,
        sx(232), foot_y + sy(6), sx(214), foot_h - sy(12), sf(22),
        sx(456), bar_off, sx(6), bar_h,
        sx(470), foot_y + sy(6), sx(165), foot_h - sy(12), sf(22),
        sx(645), bar_off, sx(6), bar_h,
        sx(659), foot_y + sy(6), sx(215), foot_h - sy(12), sf(22),
        sx(880), foot_y + sy(6), w - sx(902), foot_h - sy(12), sf(19),
    )


def build_detail_skin():
    w, h = desktop_wh()
    pad_x = sx(140)
    pad_y = sy(72)
    bw = w - 2 * pad_x
    bh = h - 2 * pad_y
    top_h = sy(58)
    sub_h = sy(48)
    foot_h = sy(54)
    body_y = top_h + sub_h + sy(14)
    body_h = bh - body_y - foot_h - sy(14)

    right_w = sx(280)
    left_w = bw - right_w - sx(76)
    px = bw - right_w - sx(20)
    pw = sx(256)
    ph = sy(340)

    foot_y = bh - foot_h
    bar_off = foot_y + sy(14)
    return """
    <screen name="LineaMCDetailScreen" position="%d,%d" size="%d,%d" flags="wfNoBorder" backgroundColor="#000E1215">
        <eLabel position="0,0" size="%d,%d" backgroundColor="#0013191C" zPosition="-2" />
        <eLabel position="0,0" size="%d,%d" backgroundColor="#0028343B" zPosition="-1" />
        <eLabel position="0,%d" size="%d,2" backgroundColor="#0041535C" zPosition="0" />
        <widget name="title" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0028343B" valign="center" transparent="1" />
        <widget name="clock" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#0028343B" halign="right" valign="center" transparent="1" />

        <eLabel position="0,%d" size="%d,%d" backgroundColor="#0011161A" zPosition="-1" />
        <eLabel position="%d,%d" size="%d,1" backgroundColor="#006E7B82" zPosition="0" />
        <widget name="info_time" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#0011161A" valign="center" transparent="1" />
        <widget name="info_dur" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E55335" backgroundColor="#0011161A" valign="center" transparent="1" />
        <widget name="info_chan" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0011161A" halign="right" valign="center" transparent="1" />

        <widget name="body" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00EDEFF2" backgroundColor="#0013191C" transparent="1" />
        <widget name="poster" position="%d,%d" size="%d,%d" alphatest="blend" transparent="1" zPosition="2" />
        <widget name="rating_bg" position="%d,%d" size="%d,%d" backgroundColor="#00354852" zPosition="0" />
        <widget name="rating_fg" position="%d,%d" size="%d,%d" backgroundColor="#00E5B243" zPosition="1" />
        <widget name="rating_val" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0013191C" halign="center" valign="center" transparent="1" />

        <eLabel position="0,%d" size="%d,2" backgroundColor="#0041535C" zPosition="0" />
        <eLabel position="0,%d" size="%d,%d" backgroundColor="#0028343B" zPosition="-1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#00669900" zPosition="1" />
        <widget name="key_green" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#0028343B" halign="left" valign="center" transparent="1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#003B9EFF" zPosition="1" />
        <widget name="key_blue" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#0028343B" halign="left" valign="center" transparent="1" />
        <widget name="hint" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00A6B2BA" backgroundColor="#0028343B" halign="right" valign="center" transparent="1" />
    </screen>
    """ % (
        pad_x, pad_y, bw, bh,
        bw, bh, bw, top_h, top_h, bw,
        sx(28), sy(6), bw - sx(460), sy(46), sf(29),
        bw - sx(420), sy(8), sx(392), sy(42), sf(23),

        top_h + sy(2), bw, sub_h,
        sx(24), top_h + sub_h + sy(2), bw - sx(48),
        sx(28), top_h + sy(6), sx(280), sy(38), sf(24),
        sx(320), top_h + sy(6), sx(260), sy(38), sf(24),
        sx(590), top_h + sy(6), bw - sx(618), sy(38), sf(24),

        sx(28), body_y, left_w, body_h, sf(25),
        px, body_y + sy(6), pw, ph,
        px + sx(18), body_y + ph + sy(24), pw - sx(36), sy(10),
        px + sx(18), body_y + ph + sy(24), sx(10), sy(10),
        px, body_y + ph + sy(42), pw, sy(40), sf(24),

        foot_y - sy(2), bw,
        foot_y, bw, foot_h,
        sx(28), bar_off, sx(6), sy(26),
        sx(42), foot_y + sy(6), sx(280), foot_h - sy(12), sf(22),
        sx(340), bar_off, sx(6), sy(26),
        sx(354), foot_y + sy(6), sx(280), foot_h - sy(12), sf(22),
        sx(650), foot_y + sy(6), bw - sx(678), foot_h - sy(12), sf(20),
    )


def build_player_skin():
    w, h = desktop_wh()
    bar_h = sy(156)
    bar_y = h - bar_h
    top_tab_h = sy(44)
    top_tab_y = bar_y - top_tab_h - sy(2)
    top_tab_w = sx(440)

    picon_w = sx(286)
    epg_x = picon_w + sx(18)
    clk_w = sx(224)
    tech_w = sx(436)
    sep3_x = w - tech_w
    sep2_x = sep3_x - clk_w
    epg_w = sep2_x - epg_x - sx(18)
    t_w = sx(130)
    rem_w = sx(144)
    title_w = max(sx(200), epg_w - t_w - rem_w - sx(16))

    tx = sep3_x + sx(16)
    tw = tech_w - sx(30)

    return """
    <screen name="LineaMCPlayerScreen" position="0,0" size="%d,%d" flags="wfNoBorder" backgroundColor="#FF000000">
        <widget name="bar_top_bg" position="0,%d" size="%d,%d" backgroundColor="#0028343B" zPosition="0" />
        <widget name="ch_name" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0028343B" valign="center" transparent="1" zPosition="2" />
        <widget name="bar_line" position="0,%d" size="%d,2" backgroundColor="#0041535C" zPosition="2" />

        <widget name="bar_bg" position="0,%d" size="%d,%d" backgroundColor="#100B0E11" zPosition="-2" />
        <widget name="picon_bg" position="0,%d" size="%d,%d" backgroundColor="#001C2226" zPosition="-1" />
        <widget name="player_logo" position="%d,%d" size="%d,%d" alphatest="blend" transparent="1" zPosition="2" />
        <widget name="sep1" position="%d,%d" size="2,%d" backgroundColor="#0041535C" zPosition="2" />

        <widget name="epg_now_time" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="epg_now_title" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="epg_now_rem" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#100B0E11" halign="right" valign="center" transparent="1" />
        <widget name="prog_bg" position="%d,%d" size="%d,%d" backgroundColor="#00354852" zPosition="0" />
        <widget name="prog_fg" position="%d,%d" size="%d,%d" backgroundColor="#002980B9" zPosition="1" />
        <widget name="epg_next_title" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#008A969E" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="sep2" position="%d,%d" size="2,%d" backgroundColor="#0041535C" zPosition="2" />

        <widget name="clock" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#100B0E11" halign="center" valign="center" transparent="1" />
        <widget name="date_wday" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#100B0E11" halign="center" valign="center" transparent="1" />
        <widget name="date_str" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#100B0E11" halign="center" valign="center" transparent="1" />
        <widget name="sep3" position="%d,%d" size="2,%d" backgroundColor="#0041535C" zPosition="2" />

        <widget name="ch_res" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#0038BDF8" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="portal_info" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00DCE3E8" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="sub_badge" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#008A969E" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="dl_info" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#100B0E11" halign="right" valign="center" transparent="1" />
    </screen>
    """ % (
        w, h,
        top_tab_y, top_tab_w, top_tab_h,
        sx(16), top_tab_y, sx(820), top_tab_h, sf(29),
        bar_y - sy(2), w,

        bar_y, w, bar_h,
        bar_y, picon_w, bar_h,
        sx(14), bar_y + sy(10), picon_w - sx(28), bar_h - sy(20),
        picon_w, bar_y, bar_h,

        epg_x, bar_y + sy(14), t_w, sy(44), sf(30),
        epg_x + t_w + sx(8), bar_y + sy(14), title_w, sy(44), sf(30),
        sep2_x - rem_w - sx(18), bar_y + sy(14), rem_w, sy(44), sf(28),
        epg_x, bar_y + sy(72), epg_w, sy(6),
        epg_x, bar_y + sy(72), sx(10), sy(6),
        epg_x, bar_y + sy(92), epg_w - sx(10), sy(44), sf(25),
        sep2_x, bar_y, bar_h,

        sep2_x + sx(4), bar_y + sy(12), clk_w - sx(8), sy(46), sf(34),
        sep2_x + sx(4), bar_y + sy(60), clk_w - sx(8), sy(38), sf(24),
        sep2_x + sx(4), bar_y + sy(102), clk_w - sx(8), sy(38), sf(24),
        sep3_x, bar_y, bar_h,

        tx, bar_y + sy(14), tw, sy(40), sf(24),
        tx, bar_y + sy(58), tw, sy(38), sf(22),
        tx, bar_y + sy(102), sx(170), sy(40), sf(22),
        tx + sx(174), bar_y + sy(102), tw - sx(174), sy(40), sf(22),
    )


def build_text_info_skin():
    w, h = desktop_wh()
    pad_x = sx(120)
    pad_y = sy(64)
    bw = w - 2 * pad_x
    bh = h - 2 * pad_y
    top_h = sy(58)
    sub_h = sy(46)
    foot_h = sy(54)
    body_y = top_h + sub_h + sy(14)
    body_h = bh - body_y - foot_h - sy(14)
    foot_y = bh - foot_h
    bar_off = foot_y + sy(14)
    bar_h = foot_h - sy(28)
    return """
    <screen name="DMCTextInfoScreen" position="%d,%d" size="%d,%d" flags="wfNoBorder" backgroundColor="#000E1215">
        <eLabel position="0,0" size="%d,%d" backgroundColor="#0013191C" zPosition="-2" />
        <eLabel position="0,0" size="%d,%d" backgroundColor="#0028343B" zPosition="-1" />
        <eLabel position="0,%d" size="%d,2" backgroundColor="#004D79A8" zPosition="0" />
        <widget name="title" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0028343B" valign="center" transparent="1" />

        <eLabel position="0,%d" size="%d,%d" backgroundColor="#0011161A" zPosition="-1" />
        <eLabel position="%d,%d" size="%d,1" backgroundColor="#0041535C" zPosition="0" />
        <widget name="sub_left" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#0011161A" valign="center" transparent="1" />
        <widget name="sub_right" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0011161A" halign="right" valign="center" transparent="1" />

        <widget name="body" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00EDEFF2" backgroundColor="#0013191C" transparent="1" />

        <eLabel position="0,%d" size="%d,2" backgroundColor="#0041535C" zPosition="0" />
        <eLabel position="0,%d" size="%d,%d" backgroundColor="#0028343B" zPosition="-1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#00CC3333" zPosition="1" />
        <widget name="key_red" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#0028343B" halign="left" valign="center" transparent="1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#00669900" zPosition="1" />
        <widget name="key_green" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#0028343B" halign="left" valign="center" transparent="1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#00E5B243" zPosition="1" />
        <widget name="key_yellow" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#0028343B" halign="left" valign="center" transparent="1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#003B9EFF" zPosition="1" />
        <widget name="key_blue" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#0028343B" halign="left" valign="center" transparent="1" />
        <widget name="hint" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00A6B2BA" backgroundColor="#0028343B" halign="right" valign="center" transparent="1" />
    </screen>
    """ % (
        pad_x, pad_y, bw, bh,
        bw, bh, bw, top_h, top_h, bw,
        sx(28), sy(6), bw - sx(56), sy(46), sf(28),

        top_h + sy(2), bw, sub_h,
        sx(24), top_h + sub_h + sy(2), bw - sx(48),
        sx(28), top_h + sy(5), sx(560), sy(36), sf(22),
        sx(600), top_h + sy(5), bw - sx(628), sy(36), sf(22),

        sx(28), body_y, bw - sx(56), body_h, sf(23),

        foot_y - sy(2), bw,
        foot_y, bw, foot_h,
        sx(24), bar_off, sx(6), bar_h,
        sx(38), foot_y + sy(6), sx(175), foot_h - sy(12), sf(21),
        sx(224), bar_off, sx(6), bar_h,
        sx(238), foot_y + sy(6), sx(195), foot_h - sy(12), sf(21),
        sx(444), bar_off, sx(6), bar_h,
        sx(458), foot_y + sy(6), sx(175), foot_h - sy(12), sf(21),
        sx(644), bar_off, sx(6), bar_h,
        sx(658), foot_y + sy(6), sx(165), foot_h - sy(12), sf(21),
        sx(830), foot_y + sy(6), bw - sx(858), foot_h - sy(12), sf(19),
    )


def make_row_entry(obj, text, width, height, is_header=False, active=False, focused=False, sub_text="", main_px=0, is_chan=False, is_box=False, is_sub=False, icon_name=""):
    txt = mc_store.u8(text)
    sub = mc_store.u8(sub_text) if sub_text else ""
    if is_box:
        # Umrahmter Hauptkategorie-Kasten (wie in der Skizze: zentriert, deutlicher Rahmen & Luft rundherum)
        if focused:
            box_bg = COL_ROW_SEL
            box_border = 0x0052ACFF
            box_col = COL_TEXT
        elif active:
            box_bg = 0x001D2930
            box_border = COL_GOLD
            box_col = COL_GOLD
        else:
            box_bg = 0x00182228
            box_border = 0x006A89A7
            box_col = COL_TEXT
        pad_x = sx(12)
        pad_top = sy(2)
        box_h = max(sy(32), height - sy(4))
        return [
            obj,
            MultiContentEntryText(
                pos=(0, 0),
                size=(width, height),
                font=0,
                flags=RT_HALIGN_CENTER | RT_VALIGN_CENTER,
                text="",
                color=COL_CARD,
                color_sel=COL_CARD,
                backcolor=COL_CARD,
                backcolor_sel=COL_CARD,
            ),
            MultiContentEntryText(
                pos=(pad_x, pad_top),
                size=(width - 2 * pad_x, box_h),
                font=0,
                flags=RT_HALIGN_CENTER | RT_VALIGN_CENTER,
                text=txt,
                color=box_col,
                color_sel=box_col,
                backcolor=box_bg,
                backcolor_sel=box_bg,
                border_width=max(2, sx(2)),
                border_color=box_border,
            ),
        ]

    if is_sub:
        # Rahmenloser, zentrierter Unterpunkt direkt unter dem Hauptkasten
        if focused:
            scol = 0x0052ACFF
            sbg = COL_ROW_SEL
            sb_w = max(1, sx(1))
            sb_c = COL_BORDER_ACCENT
        elif active:
            scol = COL_GOLD
            sbg = COL_ROW_ACT
            sb_w = 0
            sb_c = COL_CARD
        else:
            scol = COL_TEXT
            sbg = COL_CARD
            sb_w = 0
            sb_c = COL_CARD
        return [
            obj,
            MultiContentEntryText(
                pos=(0, 0),
                size=(width, height),
                font=1,
                flags=RT_HALIGN_CENTER | RT_VALIGN_CENTER,
                text="",
                color=COL_CARD,
                color_sel=COL_CARD,
                backcolor=COL_CARD,
                backcolor_sel=COL_CARD,
            ),
            MultiContentEntryText(
                pos=(sx(6), sy(1)),
                size=(width - sx(12), height - sy(2)),
                font=1,
                flags=RT_HALIGN_CENTER | RT_VALIGN_CENTER,
                text=txt,
                color=scol,
                color_sel=scol,
                backcolor=sbg,
                backcolor_sel=sbg,
                border_width=sb_w,
                border_color=sb_c,
            ),
        ]

    if is_header:
        return [
            obj,
            MultiContentEntryText(
                pos=(sx(4), sy(2)),
                size=(width - sx(8), height - sy(4)),
                font=1,
                flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                text="  " + txt,
                color=COL_GOLD,
                color_sel=COL_GOLD,
                backcolor=COL_HEADER_ROW,
                backcolor_sel=COL_HEADER_ROW,
            ),
        ]

    col_sel_blue = 0x0052ACFF
    if focused:
        col = col_sel_blue if is_chan else COL_TEXT
        sub_col = col_sel_blue
        back = COL_ROW_SEL
        b_col = COL_BORDER_ACCENT
        b_w = max(1, sx(1))
    elif active:
        col = COL_GOLD
        sub_col = COL_TEXT
        back = COL_ROW_ACT
        b_col = COL_CARD
        b_w = 0
    else:
        col = COL_GOLD if is_chan else COL_TEXT
        sub_col = COL_TEXT
        back = COL_CARD
        b_col = COL_CARD
        b_w = 0

    if sub and main_px > 0:
        sub_x = sx(2) + int(main_px) + sx(12)
        sub_w = width - sub_x - sx(8)
        if sub_w >= sx(55):
            return [
                obj,
                MultiContentEntryText(
                    pos=(sx(2), sy(1)),
                    size=(width - sx(4), height - sy(2)),
                    font=0,
                    flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                    text="  " + txt,
                    color=col,
                    color_sel=col,
                    backcolor=back,
                    backcolor_sel=back,
                    border_width=b_w,
                    border_color=b_col,
                ),
                MultiContentEntryText(
                    pos=(sub_x, sy(2)),
                    size=(sub_w, height - sy(4)),
                    font=0,
                    flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                    text=sub,
                    color=sub_col,
                    color_sel=sub_col,
                    backcolor=back,
                    backcolor_sel=back,
                ),
            ]
    elif sub:
        txt = txt + "  " + sub

    ic_px = _load_row_icon(icon_name) if icon_name else None
    if ic_px is not None:
        ic_w = sx(36)
        ic_h = sy(36)
        ic_x = sx(10)
        ic_y = max(sy(1), (height - ic_h) // 2)
        tx = ic_x + ic_w + sx(14)
        return [
            obj,
            MultiContentEntryText(
                pos=(sx(2), sy(1)),
                size=(width - sx(4), height - sy(2)),
                font=0,
                flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                text="",
                color=col,
                color_sel=col,
                backcolor=back,
                backcolor_sel=back,
                border_width=b_w,
                border_color=b_col,
            ),
            MultiContentEntryPixmapAlphaBlend(
                pos=(ic_x, ic_y),
                size=(ic_w, ic_h),
                png=ic_px,
            ),
            MultiContentEntryText(
                pos=(tx, sy(2)),
                size=(max(sx(40), width - tx - sx(8)), height - sy(4)),
                font=0,
                flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                text=txt,
                color=col,
                color_sel=col,
                backcolor=back,
                backcolor_sel=back,
            ),
        ]

    return [
        obj,
        MultiContentEntryText(
            pos=(sx(2), sy(1)),
            size=(width - sx(4), height - sy(2)),
            font=0,
            flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
            text="  " + txt,
            color=col,
            color_sel=col,
            backcolor=back,
            backcolor_sel=back,
            border_width=b_w,
            border_color=b_col,
        ),
    ]
