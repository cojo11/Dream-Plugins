# -*- coding: utf-8 -*-
"""
Dynamischer Full-HD / 2K (WQHD) / HD Skin-Builder im Shadow-WQHD-Stil fuer DreamOS 2.5 & 2.6.
Skaliert alle Koordinaten automatisch auf 1280x720, 1920x1080 und 2560x1440.
"""
from __future__ import division
import os
from enigma import getDesktop, gFont, RT_HALIGN_LEFT, RT_HALIGN_RIGHT, RT_VALIGN_CENTER, RT_WRAP
from Components.MultiContent import MultiContentEntryText

from . import i18n

# Shadow-WQHD Farbpalette (DreamOS 32-Bit ARGB: 00 = deckend, FF = transparent)
COL_BG = 0x000E1215
COL_BAR = 0x0028343B
COL_CARD = 0x0013191C
COL_HEADER_ROW = 0x001B2429
COL_ROW_SEL = 0x001E3A5F
COL_ROW_ACT = 0x0028343B
COL_BORDER_DIM = 0x0028343B
COL_BORDER_ACCENT = 0x004D79A8
COL_TEXT = 0x00FFFFFF
COL_TEXT_DIM = 0x00A6B2BA
COL_GOLD = 0x00E5B243
COL_ACCENT = 0x003B9EFF


def desktop_wh():
    sz = getDesktop(0).size()
    return sz.width(), sz.height()


def _scrollbar_attrs():
    base = os.path.dirname(os.path.abspath(__file__))
    parent = os.path.dirname(base)
    if not os.path.isfile(os.path.join(base, "scroll_white.png")) and os.path.isfile(os.path.join(parent, "scroll_white.png")):
        base = parent
    sw = os.path.join(base, "scroll_white.png")
    sb = os.path.join(base, "scroll_bg.png")
    if os.path.isfile(sw) and os.path.isfile(sb):
        return (
            'scrollbarMode="showOnDemand" scrollbarWidth="6" scrollbarSliderBorderWidth="0" '
            'scrollbarSliderPicture="%s" scrollbarValuePicture="%s" scrollbarSliderBackgroundPicture="%s"'
            % (sw, sw, sb)
        )
    return 'scrollbarMode="showOnDemand"'


def sx(val):
    w, _ = desktop_wh()
    return int(round(val * (w / 1920.0)))


def sy(val):
    _, h = desktop_wh()
    return int(round(val * (h / 1080.0)))


def sf(val):
    """Skaliert Schriftgroesse (+7%) sauber auf 720p / 1080p / 1440p."""
    _, h = desktop_wh()
    return max(15, int(round(val * 1.07 * (h / 1080.0))))


def main_layout():
    """Berechnet konsistente Spaltenbreiten fuer LineaMainScreen und MultiContent-Widgets."""
    w, h = desktop_wh()
    top_h = sy(64)
    foot_h = sy(58)
    body_y = top_h + sy(4)
    body_h = h - body_y - foot_h - sy(4)

    c1_x = sx(8)
    c1_w = sx(356)
    c2_x = c1_x + c1_w + sx(10)
    c2_w = sx(764)
    c3_x = c2_x + c2_w + sx(12)
    c3_w = w - c3_x - sx(14)

    return {
        "w": w,
        "h": h,
        "top_h": top_h,
        "foot_h": foot_h,
        "body_y": body_y,
        "body_h": body_h,
        "c1_x": c1_x,
        "c1_w": c1_w,
        "c1_list_w": c1_w - sx(8),
        "c2_x": c2_x,
        "c2_w": c2_w,
        "c2_list_w": c2_w - sx(8),
        "c3_x": c3_x,
        "c3_w": c3_w,
        "c3_list_w": c3_w - sx(24),
        "dl_bar_w": sx(410),
        "dl_bar_h": max(4, sy(10)),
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
    poster_w = min(c3_w - sx(32), sx(480))
    poster_h = sy(316)
    poster_x = c3_x + (c3_w - poster_w) // 2
    poster_y = body_y + sy(12)

    meta_y = body_y + poster_box_h + sy(4)
    meta_h = sy(100)
    epg_y = meta_y + meta_h + sy(8)
    epg_h = sy(200)
    desc_y = epg_y + epg_h + sy(12)
    desc_h = max(sy(120), body_y + body_h - desc_y - sy(10))

    foot_y = h - foot_h
    bar_y_off = foot_y + sy(16)
    bar_h = sy(26)
    sb_attr = _scrollbar_attrs()

    return """
    <screen name="LineaMainScreen" position="0,0" size="%d,%d" flags="wfNoBorder" backgroundColor="#000E1215">
        <eLabel position="0,0" size="%d,%d" backgroundColor="#000E1215" zPosition="-5" />

        <!-- Kopfleiste (Shadow-WQHD Graphite) -->
        <eLabel position="0,0" size="%d,%d" backgroundColor="#0028343B" zPosition="-1" />
        <eLabel position="0,%d" size="%d,2" backgroundColor="#0041535C" zPosition="0" />
        <widget name="brand" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0028343B" valign="center" transparent="1" />
        <widget name="srv_badge" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#0028343B" halign="center" valign="center" transparent="1" />
        <widget name="buf_badge" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00A6B2BA" backgroundColor="#0028343B" halign="center" valign="center" transparent="1" />
        <widget name="dl_badge" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0028343B" halign="center" valign="center" transparent="1" zPosition="2" />
        <widget name="dl_bar_bg" position="%d,%d" size="%d,%d" backgroundColor="#00151C20" zPosition="2" />
        <widget name="dl_bar_fg" position="%d,%d" size="%d,%d" backgroundColor="#003B9EFF" zPosition="3" />
        <widget name="clock" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#0028343B" halign="right" valign="center" transparent="1" />

        <!-- Spalte 1: Kategorien -->
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#0013191C" zPosition="-1" />
        <widget name="cat_list" position="%d,%d" size="%d,%d" backgroundColor="#0013191C" transparent="0" enableWrapAround="0" %s />
        <eLabel position="%d,%d" size="2,%d" backgroundColor="#0041535C" zPosition="0" />

        <!-- Spalte 2: Sender / Filme / Serien (ohne Datum hinter dem Titel) -->
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#0013191C" zPosition="-1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#001B2429" zPosition="0" />
        <widget name="col2_title" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#001B2429" valign="center" transparent="1" zPosition="1" />
        <eLabel position="%d,%d" size="%d,1" backgroundColor="#0041535C" zPosition="0" />
        <widget name="ch_list" position="%d,%d" size="%d,%d" backgroundColor="#0013191C" transparent="0" enableWrapAround="0" %s />
        <eLabel position="%d,%d" size="2,%d" backgroundColor="#0041535C" zPosition="1" />

        <!-- Spalte 3: Rechts grosses Poster (statt TV-Bild) + Details/EPG -->
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#0013191C" zPosition="-1" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#000D1114" zPosition="0" />
        <widget name="logo" position="%d,%d" size="%d,%d" alphatest="blend" transparent="1" zPosition="2" />
        <eLabel position="%d,%d" size="%d,%d" backgroundColor="#001B2429" zPosition="0" />
        <eLabel position="%d,%d" size="%d,1" backgroundColor="#0041535C" zPosition="1" />
        <widget name="epg_cat" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#001B2429" valign="center" transparent="1" zPosition="2" />
        <widget name="epg_chan" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#001B2429" valign="center" transparent="1" zPosition="2" />
        <widget name="epg_list" position="%d,%d" size="%d,%d" backgroundColor="#0013191C" transparent="0" %s />
        <widget name="epg_desc" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00B8C2C8" backgroundColor="#0013191C" transparent="1" />

        <!-- Fusszeile mit Farbstreifen & Tasten -->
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
        sx(20), sy(8), sx(374), sy(48), sf(29),
        sx(400), sy(10), sx(478), sy(44), sf(21),
        sx(882), sy(10), sx(522), sy(44), sf(20),
        sx(882), sy(4), sx(522), sy(34), sf(19),
        sx(938), sy(43), lo["dl_bar_w"], lo["dl_bar_h"],
        sx(938), sy(43), lo["dl_bar_w"], lo["dl_bar_h"],
        w - sx(512), sy(10), sx(494), sy(44), sf(23),

        c1_x, body_y, c1_w, body_h,
        c1_x + sx(4), body_y + sy(6), lo["c1_list_w"], body_h - sy(12), sb_attr,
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
        c3_x + sx(16), meta_y + sy(44), c3_w - sx(32), sy(52), sf(29),
        c3_x + sx(12), epg_y, lo["c3_list_w"], epg_h, sb_attr,
        c3_x + sx(16), desc_y, c3_w - sx(32), desc_h, sf(23),

        foot_y - sy(2), w,
        foot_y, w, foot_h,
        sx(24), bar_y_off, sx(6), bar_h,
        sx(38), foot_y + sy(6), sx(170), foot_h - sy(12), sf(22),
        sx(218), bar_y_off, sx(6), bar_h,
        sx(232), foot_y + sy(6), sx(180), foot_h - sy(12), sf(22),
        sx(422), bar_y_off, sx(6), bar_h,
        sx(436), foot_y + sy(6), sx(160), foot_h - sy(12), sf(22),
        sx(606), bar_y_off, sx(6), bar_h,
        sx(620), foot_y + sy(6), sx(210), foot_h - sy(12), sf(22),
        sx(840), foot_y + sy(6), w - sx(862), foot_h - sy(12), sf(19),
    )


def build_list_skin(name, title_color="#00E5B243"):
    w, h = desktop_wh()
    pad_x = sx(90)
    pad_y = sy(60)
    bw = w - 2 * pad_x
    bh = h - 2 * pad_y
    top_h = sy(108)
    foot_h = sy(52)
    return """
    <screen name="%s" position="%d,%d" size="%d,%d" flags="wfNoBorder" backgroundColor="#000E1215">
        <eLabel position="0,0" size="%d,%d" backgroundColor="#0013191C" zPosition="-2" />
        <eLabel position="0,0" size="%d,%d" backgroundColor="#0028343B" zPosition="-1" />
        <eLabel position="0,%d" size="%d,2" backgroundColor="#0041535C" zPosition="0" />
        <widget name="title" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="%s" backgroundColor="#0028343B" valign="center" transparent="1" />
        <widget name="sub" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00A6B2BA" backgroundColor="#0028343B" valign="center" transparent="1" />
        <widget name="list" position="%d,%d" size="%d,%d" backgroundColor="#0013191C" transparent="0" enableWrapAround="0" %s />
        <eLabel position="0,%d" size="%d,2" backgroundColor="#0041535C" zPosition="0" />
        <eLabel position="0,%d" size="%d,%d" backgroundColor="#0028343B" zPosition="-1" />
        <widget name="hint" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00A6B2BA" backgroundColor="#0028343B" valign="center" transparent="1" />
    </screen>
    """ % (
        name, pad_x, pad_y, bw, bh,
        bw, bh,
        bw, top_h,
        top_h, bw,
        sx(28), sy(12), bw - sx(56), sy(46), sf(30), title_color,
        sx(28), sy(60), bw - sx(56), sy(36), sf(21),
        sx(20), top_h + sy(12), bw - sx(40), bh - top_h - foot_h - sy(24), _scrollbar_attrs(),
        bh - foot_h - sy(2), bw,
        bh - foot_h, bw, foot_h,
        sx(28), bh - foot_h + sy(6), bw - sx(56), foot_h - sy(12), sf(21),
    )


def build_event_info_skin():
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

    right_w = sx(260)
    left_w = bw - right_w - sx(76)
    px = bw - right_w - sx(24)
    pw = sx(236)
    ph = sy(344)

    foot_y = bh - foot_h
    bar_off = foot_y + sy(14)
    btn_w = sx(250)
    return """
    <screen name="LineaEventInfoScreen" position="%d,%d" size="%d,%d" flags="wfNoBorder" backgroundColor="#000E1215">
        <eLabel position="0,0" size="%d,%d" backgroundColor="#0013191C" zPosition="-2" />

        <!-- Kopfleiste: Titel Gold + Uhrzeit/Datum Blau -->
        <eLabel position="0,0" size="%d,%d" backgroundColor="#0028343B" zPosition="-1" />
        <eLabel position="0,%d" size="%d,2" backgroundColor="#0041535C" zPosition="0" />
        <widget name="title" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0028343B" valign="center" transparent="1" />
        <widget name="clock" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#0028343B" halign="right" valign="center" transparent="1" />

        <!-- Sub-Leiste: Zeit (Blau), Dauer (Rot-Orange), Sender/Kategorie (Gold) -->
        <eLabel position="0,%d" size="%d,%d" backgroundColor="#0011161A" zPosition="-1" />
        <eLabel position="%d,%d" size="%d,1" backgroundColor="#006E7B82" zPosition="0" />
        <widget name="info_time" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#0011161A" valign="center" transparent="1" />
        <widget name="info_dur" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E55335" backgroundColor="#0011161A" valign="center" transparent="1" />
        <widget name="info_chan" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0011161A" halign="right" valign="center" transparent="1" />

        <!-- Inhalt links + Poster/Bewertung rechts -->
        <widget name="body" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00EDEFF2" backgroundColor="#0013191C" transparent="1" />
        <widget name="poster" position="%d,%d" size="%d,%d" alphatest="blend" transparent="1" zPosition="2" />
        <widget name="rating_bg" position="%d,%d" size="%d,%d" backgroundColor="#00354852" zPosition="0" />
        <widget name="rating_fg" position="%d,%d" size="%d,%d" backgroundColor="#00E5B243" zPosition="1" />
        <widget name="rating_val" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0013191C" halign="center" valign="center" transparent="1" />

        <!-- Fusszeile mit Farbstreifen -->
        <eLabel position="0,%d" size="%d,2" backgroundColor="#0041535C" zPosition="0" />
        <eLabel position="0,%d" size="%d,%d" backgroundColor="#0028343B" zPosition="-1" />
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
        bw, bh,

        bw, top_h,
        top_h, bw,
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
        sx(42), foot_y + sy(6), btn_w, foot_h - sy(12), sf(22),
        sx(304), bar_off, sx(6), sy(26),
        sx(318), foot_y + sy(6), btn_w, foot_h - sy(12), sf(22),
        sx(580), bar_off, sx(6), sy(26),
        sx(594), foot_y + sy(6), btn_w, foot_h - sy(12), sf(22),
        sx(860), foot_y + sy(6), bw - sx(888), foot_h - sy(12), sf(20),
    )


def build_player_skin():
    w, h = desktop_wh()
    bar_h = sy(156)
    bar_y = h - bar_h
    top_tab_h = sy(44)
    top_tab_y = bar_y - top_tab_h - sy(2)
    top_tab_w = sx(420)

    picon_w = sx(286)
    epg_x = picon_w + sx(18)
    clk_w = sx(224)
    tech_w = sx(436)
    sep3_x = w - tech_w
    sep2_x = sep3_x - clk_w
    epg_w = sep2_x - epg_x - sx(18)
    t_w = sx(118)
    rem_w = sx(144)
    title_w = max(sx(200), epg_w - t_w - rem_w - sx(16))

    tx = sep3_x + sx(16)
    tw = tech_w - sx(30)

    return """
    <screen name="LineaPlayerScreen" position="0,0" size="%d,%d" flags="wfNoBorder" backgroundColor="#FF000000">
        <!-- Obere Sender-Lasche links (Shadow-WQHD Look) -->
        <widget name="bar_top_bg" position="0,%d" size="%d,%d" backgroundColor="#0028343B" zPosition="0" />
        <widget name="ch_name" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#0028343B" valign="center" transparent="1" zPosition="2" />
        <widget name="bar_line" position="0,%d" size="%d,2" backgroundColor="#0041535C" zPosition="2" />

        <!-- Hauptbalken unten -->
        <widget name="bar_bg" position="0,%d" size="%d,%d" backgroundColor="#100B0E11" zPosition="-2" />

        <!-- Box 1: Links Picon / Cover -->
        <widget name="picon_bg" position="0,%d" size="%d,%d" backgroundColor="#001C2226" zPosition="-1" />
        <widget name="player_logo" position="%d,%d" size="%d,%d" alphatest="blend" transparent="1" zPosition="2" />
        <widget name="sep1" position="%d,%d" size="2,%d" backgroundColor="#0041535C" zPosition="2" />

        <!-- Box 2: EPG / VOD Timeline -->
        <widget name="epg_now_time" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="epg_now_title" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="epg_now_rem" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00FFFFFF" backgroundColor="#100B0E11" halign="right" valign="center" transparent="1" />
        <widget name="prog_bg" position="%d,%d" size="%d,%d" backgroundColor="#00354852" zPosition="0" />
        <widget name="prog_fg" position="%d,%d" size="%d,%d" backgroundColor="#002980B9" zPosition="1" />
        <widget name="epg_next_time" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#008A969E" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="epg_next_title" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#008A969E" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="epg_next_dur" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#008A969E" backgroundColor="#100B0E11" halign="right" valign="center" transparent="1" />
        <widget name="sep2" position="%d,%d" size="2,%d" backgroundColor="#0041535C" zPosition="2" />

        <!-- Box 3: Uhrzeit & Datum in Blau -->
        <widget name="clock" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#100B0E11" halign="center" valign="center" transparent="1" />
        <widget name="date_wday" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#100B0E11" halign="center" valign="center" transparent="1" />
        <widget name="date_str" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#003B9EFF" backgroundColor="#100B0E11" halign="center" valign="center" transparent="1" />
        <widget name="sep3" position="%d,%d" size="2,%d" backgroundColor="#0041535C" zPosition="2" />

        <!-- Box 4: Rechts Aufloesung / Status / Puffer -->
        <widget name="ch_res" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#0038BDF8" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="rec_badge" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E53935" backgroundColor="#100B0E11" halign="right" valign="center" transparent="1" />
        <widget name="sub_badge" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00DCE3E8" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="eng_badge" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#008A969E" backgroundColor="#100B0E11" valign="center" transparent="1" />
        <widget name="buf_info" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#00E5B243" backgroundColor="#100B0E11" halign="right" valign="center" transparent="1" />
    </screen>
    """ % (
        w, h,
        top_tab_y, top_tab_w, top_tab_h,
        sx(16), top_tab_y, sx(760), top_tab_h, sf(29),
        bar_y - sy(2), w,

        bar_y, w, bar_h,

        bar_y, picon_w, bar_h,
        sx(14), bar_y + sy(10), picon_w - sx(28), bar_h - sy(20),
        picon_w, bar_y, bar_h,

        epg_x, bar_y + sy(14), t_w, sy(44), sf(30),
        epg_x + t_w + sx(8), bar_y + sy(14), title_w, sy(44), sf(31),
        sep2_x - rem_w - sx(18), bar_y + sy(14), rem_w, sy(44), sf(28),
        epg_x, bar_y + sy(72), epg_w, sy(6),
        epg_x, bar_y + sy(72), sx(10), sy(6),
        epg_x, bar_y + sy(92), t_w, sy(44), sf(28),
        epg_x + t_w + sx(8), bar_y + sy(92), title_w, sy(44), sf(28),
        sep2_x - rem_w - sx(18), bar_y + sy(92), rem_w, sy(44), sf(28),
        sep2_x, bar_y, bar_h,

        sep2_x + sx(4), bar_y + sy(12), clk_w - sx(8), sy(46), sf(34),
        sep2_x + sx(4), bar_y + sy(60), clk_w - sx(8), sy(38), sf(24),
        sep2_x + sx(4), bar_y + sy(102), clk_w - sx(8), sy(38), sf(24),
        sep3_x, bar_y, bar_h,

        tx, bar_y + sy(14), tw - sx(96), sy(40), sf(23),
        sep3_x + tech_w - sx(106), bar_y + sy(14), sx(90), sy(40), sf(22),
        tx, bar_y + sy(58), tw, sy(38), sf(22),
        tx, bar_y + sy(102), sx(170), sy(40), sf(22),
        tx + sx(174), bar_y + sy(102), tw - sx(174), sy(40), sf(23),
    )


def make_row_entry(obj, text, width, height, is_header=False, active=False, focused=False, sub_text="", main_px=0, is_chan=False):
    """Flache Shadow-WQHD Listen-Zeile mit sattem blauen Fokus-Balken & optionaler zweifarbiger (Sendung)-Anzeige."""
    txt = i18n.u8(text)
    sub = i18n.u8(sub_text) if sub_text else ""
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


def make_epg_entry(obj, time_str, title, desc, width, height, is_now=False):
    if not (desc or "").strip():
        return [
            obj,
            MultiContentEntryText(
                pos=(sx(8), sy(4)),
                size=(sx(200), height - sy(8)),
                font=0,
                flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                text=i18n.u8(time_str),
                color=COL_ACCENT if is_now else COL_TEXT_DIM,
                color_sel=COL_ACCENT if is_now else COL_TEXT_DIM,
            ),
            MultiContentEntryText(
                pos=(sx(216), sy(4)),
                size=(width - sx(228), height - sy(8)),
                font=0,
                flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                text=("• " + i18n.u8(title)) if is_now else i18n.u8(title),
                color=COL_TEXT if is_now else COL_TEXT_DIM,
                color_sel=COL_TEXT if is_now else COL_TEXT_DIM,
            ),
        ]
    return [
        obj,
        MultiContentEntryText(
            pos=(sx(8), sy(4)),
            size=(sx(190), sy(38)),
            font=0,
            flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
            text=i18n.u8(time_str),
            color=COL_ACCENT if is_now else COL_TEXT_DIM,
            color_sel=COL_ACCENT if is_now else COL_TEXT_DIM,
        ),
        MultiContentEntryText(
            pos=(sx(206), sy(4)),
            size=(width - sx(218), sy(38)),
            font=0,
            flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
            text=("• " + i18n.u8(title)) if is_now else i18n.u8(title),
            color=COL_TEXT,
            color_sel=COL_TEXT,
        ),
        MultiContentEntryText(
            pos=(sx(192), sy(40)),
            size=(width - sx(204), height - sy(44)),
            font=1,
            flags=RT_HALIGN_LEFT | RT_WRAP,
            text=i18n.u8(desc),
            color=COL_TEXT_DIM,
            color_sel=COL_TEXT_DIM,
        ),
    ]
