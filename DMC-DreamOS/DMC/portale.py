# -*- coding: utf-8 -*-
"""
Legale deutsche & DACH-Mediatheken + Free-VOD-Portale für LineaMediaCenter (DreamOS Py2/Py3):
- ARD Mediathek (Startseiten-Rubriken + Videos)
- ZDF, 3Sat, ARTE.tv (API + MediathekViewWeb)
- Netzkino (Gratis-Spielfilme in 13 Kategorien + Suche)
- MySpass (Comedy, Stromberg, Bühnenprogramme, Klassiker)
- KiKA, Phoenix, ORF, SRF, ZDFneo, ZDFinfo, ONE, BR, WDR, NDR, SWR, MDR, HR, DW, Funk
- Webradio Deutschland (Radio-Browser.info)
- Übergreifende Mediathek-Suche über alle öffentlich-rechtlichen Sender
"""
from __future__ import unicode_literals
import hashlib
import json
import os
import re
import ssl
import threading
import time

try:
    from urllib2 import Request, HTTPError, HTTPRedirectHandler, HTTPSHandler, build_opener
    from urllib import quote as url_quote
    from urlparse import urljoin
except ImportError:
    from urllib.request import Request, HTTPRedirectHandler, HTTPSHandler, build_opener
    from urllib.error import HTTPError
    from urllib.parse import quote as url_quote, urljoin

from . import mc_store
from . import fast_portale

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


def _ssl_ctx():
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    except Exception:
        return None


class _R308(HTTPRedirectHandler):
    def http_error_308(self, req, fp, code, msg, headers):
        loc = headers.get("location") or headers.get("Location")
        if loc:
            new_url = urljoin(req.get_full_url(), loc)
            nreq = Request(new_url, headers=dict(req.headers))
            return self.parent.open(nreq, timeout=12)
        raise HTTPError(req.get_full_url(), code, msg, headers, fp)


def _opener():
    ctx = _ssl_ctx()
    if ctx is not None:
        return build_opener(HTTPSHandler(context=ctx), _R308())
    return build_opener(_R308())


def http_get(url, data=None, headers=None, timeout=12):
    hdr = {"User-Agent": UA}
    if headers:
        hdr.update(headers)
    u = mc_store.u8(url)
    body = mc_store.u8(data) if data is not None else None
    req = Request(u, data=body, headers=hdr)
    resp = _opener().open(req, timeout=timeout)
    try:
        raw = resp.read()
    finally:
        try:
            resp.close()
        except Exception:
            pass
    return raw.decode("utf-8", "replace")


def http_json(url, data=None, headers=None, timeout=12):
    return json.loads(http_get(url, data=data, headers=headers, timeout=timeout))


def encode_media_url(url):
    """Kodiert Leerzeichen/Sonderzeichen im Pfad sauber für DreamOS GStreamer."""
    u = mc_store.u8(url).strip()
    if not u:
        return ""
    if " " not in u:
        return u
    if "://" in u:
        proto, rest = u.split("://", 1)
        if "/" in rest:
            host, path = rest.split("/", 1)
            return "%s://%s/%s" % (proto, host, url_quote(path, safe="/:?&=%+-_.~"))
    return u.replace(" ", "%20")


# ================================================================ Thumbnail Cache
_THUMB_SEM = threading.Semaphore(4)


def fetch_thumb_async(url, cb):
    u_raw = mc_store.to_unicode(url).strip()
    if not u_raw:
        return
    if u_raw.startswith("/"):
        u_fs = mc_store.u8(u_raw)
        if os.path.isfile(u_fs):
            cb(url, u_fs)
        return
    u = mc_store.u8(u_raw)
    mc_store._ensure_dirs()
    ext = ".png" if ".png" in u.lower().split("?")[0] else ".jpg"
    fn = hashlib.md5(u.encode("utf-8") if not isinstance(u, bytes) else u).hexdigest() + ext
    path = os.path.join(mc_store.LOGO_CACHE, fn)
    if os.path.isfile(path) and os.path.getsize(path) > 128:
        cb(u, path)
        return

    def w():
        with _THUMB_SEM:
            try:
                if os.path.isfile(path) and os.path.getsize(path) > 128:
                    cb(u, path)
                    return
                req = Request(encode_media_url(u), headers={"User-Agent": UA})
                resp = _opener().open(req, timeout=8)
                raw = resp.read()
                resp.close()
                if raw and len(raw) > 128:
                    tmp = path + ".tmp"
                    with open(tmp, "wb") as f:
                        f.write(raw)
                    if os.path.exists(path):
                        os.remove(path)
                    os.rename(tmp, path)
                    cb(u, path)
            except Exception:
                pass

    t = threading.Thread(target=w)
    t.daemon = True
    t.start()


# ================================================================ Portal-Definitionen (Linke Spalte)
PORTALS = [
    {"id": "fav", "name": "Favoriten", "group": "pers"},
    {"id": "recent", "name": "Zuletzt gesehen", "group": "pers"},
    {"id": "ard_home", "name": "ARD Mediathek", "group": "med"},
    {"id": "arte_home", "name": "ARTE.tv", "group": "med"},
    {"id": "netzkino", "name": "Netzkino (Gratis-Filme)", "group": "vod"},
    {"id": "myspass", "name": "MySpass (Comedy & Shows)", "group": "vod"},
    {"id": "mvw:ZDF", "name": "ZDF Mediathek", "group": "med"},
    {"id": "mvw:3Sat", "name": "3sat Mediathek", "group": "med"},
    {"id": "mvw:KiKA", "name": "KiKA", "group": "med"},
    {"id": "mvw:PHOENIX", "name": "phoenix", "group": "med"},
    {"id": "mvw:ZDFneo", "name": "ZDFneo", "group": "med"},
    {"id": "mvw:ZDFinfo", "name": "ZDFinfo", "group": "med"},
    {"id": "mvw:ONE", "name": "ONE", "group": "med"},
    {"id": "mvw:ORF", "name": "ORF Mediathek", "group": "med"},
    {"id": "mvw:SRF", "name": "SRF Mediathek", "group": "med"},
    {"id": "mvw:BR", "name": "BR · Bayerischer Rundfunk", "group": "reg"},
    {"id": "mvw:WDR", "name": "WDR", "group": "reg"},
    {"id": "mvw:NDR", "name": "NDR", "group": "reg"},
    {"id": "mvw:SWR", "name": "SWR", "group": "reg"},
    {"id": "mvw:MDR", "name": "MDR", "group": "reg"},
    {"id": "mvw:HR", "name": "HR · Hessischer Rundfunk", "group": "reg"},
    {"id": "mvw:RBB", "name": "rbb · Rundfunk Berlin-Brandenburg", "group": "reg"},
    {"id": "mvw:SR", "name": "SR · Saarländischer Rundfunk", "group": "reg"},
    {"id": "mvw:DW", "name": "DW · Deutsche Welle", "group": "reg"},
    {"id": "mvw:Funk.net", "name": "funk (Jugend / Doku)", "group": "reg"},
    {"id": "radio", "name": "Webradio Deutschland", "group": "aud"},
]

CATEGORIES = [
    {"id": "cat:tv", "name": "TV", "group": "main"},
    {"id": "cat:med", "name": "Mediatheken", "group": "main"},
    {"id": "cat:musik", "name": "Musik", "group": "main"},
    {"id": "cat:social", "name": "Social Media", "group": "main"},
    {"id": "cat:plugins", "name": "Plugins", "group": "main"},
    {"id": "fav", "name": "Favoriten", "group": "pers"},
    {"id": "recent", "name": "Zuletzt gesehen", "group": "pers"},
]

SUB_CATEGORIES = {
    "cat:tv": [
        ("sub:vod", "Filme & Comedy", "cat:vod", "Kostenlose Spielfilme bei Netzkino & ganze Comedy-Shows bei MySpass."),
        ("sub:sport", "Sport", "cat:sport", "Alle kostenlosen Live-Sport-Sender mit EPG, Bundesliga-Radio, ARD Sportschau, ZDF sportstudio & Sport-Highlights."),
        ("sub:reg", "Regional / Doku", "cat:reg", "Dritte Programme & Doku: BR, WDR, NDR, SWR, MDR, HR, rbb, SR, DW & funk."),
        ("sub:fast", "Gratis Live-TV", "cat:fast", "Über 950 kostenlose Live-TV-Sender (Pluto TV, Samsung TV Plus, TCL Channel, Rakuten TV, LG Channels & Plex) mit Live-EPG."),
        ("sub:cams", "Live-Cams & Welt", "cat:cams", "24/7 Live-Webcams weltweit: Häfen, Alpen, Flughäfen, ISS/Weltall, Strände, Tiere & Weltstädte."),
        ("sub:iptv", "IPTV (Linea)", "cat:iptv", "Eigene M3U-Listen & Xtream-Server für Live-TV, Filme (VOD), Serien, Aufnahmen & EPG-Timer."),
    ],
    "cat:musik": [
        ("sub:rde", "Radio.de", "cat:aud_rde", "Radio.de komplett: Suche, Top 100, Podcasts, Live-Bundesliga, Regionen, Musikrichtungen & A–Z."),
        ("sub:podcasts", "Podcasts & Hörbücher", "cat:podcasts", "Top-50 Podcasts Deutschland, True Crime, Comedy, Wissen, freie RSS-Podcast-Suche sowie werbefreie Hörbücher & Hörspiele."),
        ("sub:ard_aud", "ARD Audiothek", "cat:aud_ard", "Kostenlose Hörspiele, Krimis, Wissens-Podcasts & Doku-Reihen der ARD."),
        ("sub:webradio", "Webradio & Genres", "cat:aud_web", "Webradio-Suche, Deutschland-Charts & Musik-Genres."),
    ],
    "cat:social": [
        ("sub:yt", "YouTube (1080p)", "cat:yt", "YouTube in bis zu 1080p Full-HD inkl. Suche, Konto-Abos per Handy-Code, Playlists & MP4-Download."),
        ("sub:twitch", "Twitch (Live)", "cat:twitch", "Twitch 1080p60 Live-Streams: Suche, Top Deutsch, Top Weltweit & Top-25-Spiele."),
    ],
    "cat:plugins": [
        ("sub:movies", "Movieplayer", "open_movies", "Eigene Aufnahmen & Filme von /media/hdd/movie/ abspielen, Cover & Beschreibung laden, Löschen & Papierkorb leeren."),
        ("sub:mp", "MediaPortal", "mp_entry", "Startet ein auf der Dreambox installiertes MediaPortal direkt aus DMC heraus."),
    ],
}

_CAT_NAMES = {
    "cat:tv": "TV",
    "cat:musik": "Musik",
    "cat:social": "Social Media",
    "cat:plugins": "Plugins",
    "cat:med": "Mediatheken",
    "cat:vod": "Filme & Comedy",
    "cat:sport": "Sport",
    "cat:reg": "Regional / Doku",
    "cat:fast": "Gratis Live-TV (EPG)",
    "cat:cams": "Live-Cams & Welt",
    "cat:podcasts": "Podcasts & Hörbücher",
    "cat:aud": "Radio & Audiothek",
    "cat:yt": "YouTube",
    "cat:twitch": "Twitch",
    "cat:iptv": "IPTV",
    "cat:movies": "Movieplayer",
    "cat:mp": "MediaPortal",
    "fav": "Favoriten",
    "recent": "Zuletzt gesehen",
}
_PORTAL_NAMES = dict((p["id"], p["name"]) for p in PORTALS)
_WEEKDAYS_DE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def _load_mp_bridge():
    try:
        from . import mp_bridge
        return mp_bridge
    except Exception:
        return None


def get_categories():
    return [dict(c) for c in CATEGORIES]


def get_sidebar_boxes(hidden_ids=None):
    hid = set(hidden_ids or [])
    boxes = []
    for box_id, box_name in (
        ("cat:tv", "TV"),
        ("cat:med", "Mediatheken"),
        ("cat:musik", "Musik"),
        ("cat:social", "Social Media"),
        ("cat:plugins", "Plugins"),
    ):
        if box_id in hid:
            continue
        subs = []
        if box_id == "cat:med":
            for p in PORTALS:
                if p.get("group") != "med":
                    continue
                if p["id"] in hid:
                    continue
                subs.append({"sid": "sub:" + p["id"], "name": p["name"], "pid": "cat:med"})
        for sid, sname, target, _plot in SUB_CATEGORIES.get(box_id, []):
            if sid in hid or target in hid:
                continue
            pid = "cat:movies" if target == "open_movies" else ("cat:mp" if target == "mp_entry" else target)
            if pid in hid:
                continue
            subs.append({"sid": sid, "name": sname, "pid": pid})
        if subs:
            boxes.append({"id": box_id, "name": box_name, "subs": subs})

    meins_subs = []
    if "fav" not in hid:
        meins_subs.append({"sid": "fav", "name": "Favoriten", "pid": "fav"})
    if "recent" not in hid:
        meins_subs.append({"sid": "recent", "name": "Zuletzt gesehen", "pid": "recent"})
    if meins_subs:
        boxes.append({"id": "cat:meins", "name": "Meins", "subs": meins_subs})

    if not boxes:
        boxes.append({
            "id": "cat:tv",
            "name": "TV",
            "subs": [{"sid": "sub:med", "name": "Mediatheken", "pid": "cat:med"}],
        })
    return boxes


def get_filterable_entries():
    out = []
    for c in CATEGORIES:
        cid = c["id"]
        out.append({"id": cid, "name": c["name"], "is_sub": False})
        for sid, sname, _target, _plot in SUB_CATEGORIES.get(cid, []):
            out.append({"id": sid, "name": "   ↳ %s" % sname, "is_sub": True, "parent": cid})
    return out


def load_mp_menu():
    br = _load_mp_bridge()
    if br:
        try:
            entries = br.menu_entries()
            if entries:
                return entries
        except Exception:
            pass
    return [
        _menu_entry(
            "mp",
            "MediaPortal starten",
            "mp_action",
            "open",
            plot="Startet das installierte MediaPortal-Plugin direkt aus DMC heraus.",
            cat_name="MediaPortal",
        ),
    ]


def load_iptv_menu():
    from .iptv import speicher as iptv_speicher
    srv = iptv_speicher.server_active()
    srvs = iptv_speicher.servers_all()
    if srv:
        srv_txt = "Aktiver Server: %s (%d gespeichert)" % (
            mc_store.to_unicode(srv.get("name") or "Server"),
            len(srvs),
        )
    else:
        srv_txt = "Noch kein IPTV-Server ausgewählt — bitte über „Server / M3U verwalten“ einrichten."
    return [
        _menu_entry("iptv", "IPTV öffnen (Live-TV, VOD & Serien)", "iptv_action", "open_all",
                    plot="%s\n\nÖffnet die komplette Linea-IPTV-Oberfläche (Live-TV, Bouquets, Filme, Serien & EPG)." % srv_txt,
                    cat_name="IPTV · Linea"),
        _menu_entry("iptv", "Live-TV (Bouquets)", "iptv_action", "open_live",
                    plot="%s\n\nDirektstart in die Live-TV-Senderliste." % srv_txt,
                    cat_name="IPTV · Live-TV"),
        _menu_entry("iptv", "Filme (VOD)", "iptv_action", "open_vod",
                    plot="%s\n\nDirektstart in die VOD-Filmbibliothek des IPTV-Servers." % srv_txt,
                    cat_name="IPTV · VOD"),
        _menu_entry("iptv", "Serien", "iptv_action", "open_series",
                    plot="%s\n\nDirektstart in die Serien-Übersicht des IPTV-Servers." % srv_txt,
                    cat_name="IPTV · Serien"),
        _menu_entry("iptv", "Server / M3U-Listen verwalten", "iptv_action", "servers",
                    plot="%s\n\nXtream-Codes-Server oder M3U-Listen hinzufügen, bearbeiten und wechseln." % srv_txt,
                    cat_name="IPTV · Server"),
        _menu_entry("iptv", "Aufnahmen & Timer-Manager", "iptv_action", "timers",
                    plot="Laufende IPTV-Aufnahmen, Downloads und programmierte EPG-Timer verwalten.",
                    cat_name="IPTV · Timer"),
        _menu_entry("iptv", "IPTV-Einstellungen", "iptv_action", "settings",
                    plot="RAM-Puffer, Aufnahmepfad, Boot-Start und Filter konfigurieren.",
                    cat_name="IPTV · Einstellungen"),
    ]


def load_hdd_movies(custom_dir=None):
    from .iptv import aufnahmen as iptv_aufnahmen
    cur_dir = iptv_aufnahmen.get_browse_dir(custom_dir)
    movies = iptv_aufnahmen.scan_local_movies(cur_dir)
    dir_u = mc_store.to_unicode(cur_dir)
    nav = _menu_entry(
        "hdd",
        "...   [%s]" % dir_u,
        "hdd_browse",
        cur_dir,
        plot="Aktueller Ordner: %s\n\nOK = Ordner wechseln (/media/hdd, /media/usb, NAS …)\nINFO = Fehlende Poster & Beschreibungen für alle Filme laden." % dir_u,
        cat_name="Movieplayer · Ordner",
    )
    out = [nav]
    for m in movies:
        it = dict(m)
        it["portal"] = "hdd"
        it["mc_kind"] = "hdd_movie"
        it["no_fav"] = True
        if not it.get("id"):
            it["id"] = "hdd_" + (it.get("url") or it.get("name") or "")
        if not it.get("duration") and it.get("size_mb"):
            it["duration"] = "%.0f MB" % float(it["size_mb"])
        out.append(it)
    return out


def load_youtube_menu():
    from .yt import yt_store
    logged = yt_store.has_account()
    sub_cnt = len(yt_store.subscriptions())
    fav_cnt = len(yt_store.favorites())
    rec_cnt = len(yt_store.recent_list())
    acct_txt = "Konto verbunden" if logged else "Nicht verbunden (einfache Handy-Anmeldung per TV-Code)"
    return [
        _menu_entry("yt", "Meine Abonnements", "yt_action", "subs",
                    plot="Neueste Videos deiner abonnierten Kanäle (%s · %d lokale TV-Abos)." % (acct_txt, sub_cnt),
                    cat_name="YouTube · Abonnements", icon_name="yt_subs.png"),
        _menu_entry("yt", "Empfehlungen", "yt_action", "home",
                    plot="Persönliche YouTube-Startseite & Video-Empfehlungen (%s)." % acct_txt,
                    cat_name="YouTube · Empfehlungen", icon_name="yt_home.png"),
        _menu_entry("yt", "Ähnliche Videos", "yt_action", "related",
                    plot="Passende & ähnliche Videos zu deinem zuletzt angesehenen YouTube-Video.",
                    cat_name="YouTube · Ähnliche Videos", icon_name="yt_related.png"),
        _menu_entry("yt", "Angesagt", "yt_action", "trending",
                    plot="Aktuell angesagte & meistgesehene YouTube-Videos in Deutschland.",
                    cat_name="YouTube · Angesagt", icon_name="yt_trending.png"),
        _menu_entry("yt", "Suchen", "yt_action", "search",
                    plot="YouTube nach Videos, Kanälen, Konzerten & Live-Streams durchsuchen (inkl. Suchverlauf).",
                    cat_name="YouTube · Suche", icon_name="yt_search.png"),
        _menu_entry("yt", "Mein Kanal", "yt_action", "my_channel",
                    plot="Eigene Kanal-Videos, abonnierte Kanäle & Google-Konto per Handy-Code verbinden oder abmelden (%s)." % acct_txt,
                    cat_name="YouTube · Mein Kanal", icon_name="yt_channel.png"),
        _menu_entry("yt", "Später ansehen", "yt_action", "watch_later",
                    plot="Deine gemerkten „Später ansehen“-Videos aus deinem YouTube-Konto.",
                    cat_name="YouTube · Später ansehen", icon_name="yt_watchlater.png"),
        _menu_entry("yt", "Positiv bewertete Videos", "yt_action", "liked",
                    plot="Alle Videos, die du mit „Mag ich“ (👍) positiv bewertet hast.",
                    cat_name="YouTube · Positiv bewertet", icon_name="yt_liked.png"),
        _menu_entry("yt", "Negativ bewertete Videos", "yt_action", "disliked",
                    plot="Am TV mit 👎 negativ bewertete Videos (Bewertung im Video über INFO / MENÜ).",
                    cat_name="YouTube · Negativ bewertet", icon_name="yt_disliked.png"),
        _menu_entry("yt", "Verlauf", "yt_action", "recent",
                    plot="Zuletzt gesehene YouTube-Videos aus Konto & Box (%d lokal gespeichert) inkl. Weiterschauen." % rec_cnt,
                    cat_name="YouTube · Verlauf", icon_name="yt_history.png"),
        _menu_entry("yt", "Wiedergabelisten", "yt_action", "playlists",
                    plot="Alle gespeicherten Playlists aus deiner YouTube-Mediathek.",
                    cat_name="YouTube · Wiedergabelisten", icon_name="yt_playlists.png"),
        _menu_entry("yt", "Favoriten (%d)" % fav_cnt if fav_cnt else "Favoriten", "yt_action", "fav",
                    plot="Deine in DMC gespeicherten YouTube-Favoriten (auch unter Meins → Favoriten sichtbar).",
                    cat_name="YouTube · Favoriten", icon_name="yt_fav.png"),
        _menu_entry("yt", "Themen & Live", "yt_action", "explore",
                    plot="Fertige 1080p-Rubriken: Aktuelle Live-Streams, Sport-Highlights, Video-Podcasts, Live-Konzerte, Dokus & Ganze Filme.",
                    cat_name="YouTube · Themen & Live", icon_name="yt_explore.png"),
    ]


def load_category(cat_id):
    hid = set(mc_store.hidden_cats())
    if cat_id in ("cat:tv", "cat:social", "cat:plugins"):
        out = []
        parent_lbl = _CAT_NAMES.get(cat_id, "DMC")
        for sid, sname, target, plot in SUB_CATEGORIES.get(cat_id, []):
            if sid in hid or target in hid:
                continue
            if target == "open_movies":
                out.append(_menu_entry("hdd", sname, "open_movies", "hdd", plot=plot, cat_name="%s · Movieplayer" % parent_lbl))
            elif target == "mp_entry":
                for mp_it in load_mp_menu():
                    out.append(mp_it)
            else:
                out.append(_menu_entry(target, sname, "sub_cat", target, plot=plot, cat_name="%s · %s" % (parent_lbl, sname)))
        return out
    if cat_id == "cat:med":
        out = []
        parent_lbl = _CAT_NAMES.get(cat_id, "Mediatheken")
        for p in PORTALS:
            if p.get("group") != "med":
                continue
            out.append(_menu_entry(
                p["id"], p["name"], "open_portal", p["id"],
                plot="Öffnet %s (Suche, Rubriken, Sendung verpasst, A-Z)." % p["name"],
                cat_name="%s · Sender" % parent_lbl,
            ))
        return out
    if cat_id == "cat:musik":
        return fast_portale.load_radio_menu()

    grp = cat_id.split(":", 1)[1] if ":" in cat_id else cat_id
    if grp == "aud":
        return fast_portale.load_radio_menu()
    if grp == "aud_rde":
        return fast_portale.load_radiode_root()
    if grp == "podcasts":
        return fast_portale.load_podcasts_menu()
    if grp == "aud_ard":
        return fast_portale.load_ard_audiothek_shows()
    if grp == "aud_web":
        return fast_portale.load_webradio_menu()
    if grp == "sport":
        return fast_portale.load_sport_menu()
    if grp == "cams":
        return fast_portale.load_live_cams_menu()
    if grp == "fast":
        return fast_portale.load_fast_tv_menu()
    if grp == "twitch":
        return fast_portale.load_twitch_menu()
    if grp == "yt":
        return load_youtube_menu()
    if grp == "mp":
        return load_mp_menu()
    if grp == "iptv":
        return load_iptv_menu()
    if grp == "movies":
        return load_hdd_movies()
    cat_title = _CAT_NAMES.get(cat_id, "Sender")
    out = []
    for p in PORTALS:
        if p.get("group") != grp:
            continue
        out.append(_menu_entry(
            p["id"],
            p["name"],
            "open_portal",
            p["id"],
            plot="Öffnet %s (Suche, Rubriken, Sendung verpasst, A-Z)." % p["name"] if grp in ("med", "reg") else "Öffnet %s." % p["name"],
            cat_name="%s · Sender" % cat_title,
        ))
    return out


def _menu_entry(portal, name, folder_kind, folder_arg=None, plot="", cat_name="", logo="", icon_name=""):
    if isinstance(folder_arg, dict):
        arg_id = json.dumps(folder_arg, sort_keys=True)
    else:
        arg_id = mc_store.to_unicode(folder_arg or "")
    d = {
        "portal": portal,
        "id": "menu_%s_%s_%s" % (portal, folder_kind, arg_id),
        "name": name,
        "is_folder": True,
        "no_fav": True,
        "folder_kind": folder_kind,
        "folder_arg": folder_arg,
        "url": "",
        "logo": logo,
        "cat_name": cat_name or _PORTAL_NAMES.get(portal, "Mediathek"),
        "duration": "",
        "date": "",
        "plot": plot or name,
        "is_live": False,
        "is_audio": False,
    }
    if icon_name:
        d["icon_name"] = icon_name
    return d


def _last_7_days():
    out = []
    now = time.time()
    for offset in range(7):
        lt = time.localtime(now - offset * 86400)
        iso = time.strftime("%Y-%m-%d", lt)
        dstr = time.strftime("%d.%m.%Y", lt)
        wd = _WEEKDAYS_DE[lt.tm_wday]
        if offset == 0:
            lbl = "Heute (%s, %s)" % (wd[:2], dstr)
        elif offset == 1:
            lbl = "Gestern (%s, %s)" % (wd[:2], dstr)
        elif offset == 2:
            lbl = "Vorgestern (%s, %s)" % (wd[:2], dstr)
        else:
            lbl = "%s (%s)" % (wd, dstr)
        out.append((iso, lbl))
    return out


def _az_bucket(name):
    s = re.sub(r'^[\s"\'\.,\-–—„“‚‘«»()\[\]:;!?*]+', "", mc_store.to_unicode(name or "")).upper()
    if not s:
        return "0-9"
    ch = s[0]
    uml = {u"Ä": "A", u"Ö": "O", u"Ü": "U", u"Á": "A", u"À": "A", u"É": "E", u"È": "E"}
    ch = uml.get(ch, ch)
    if "A" <= ch <= "Z":
        return ch
    return "0-9"


def _mediathek_root_menu(portal_id, label):
    if portal_id == "ard_home":
        items = [
            _menu_entry(portal_id, "Suche", "search", "ard_home", "Direkt in der ARD Mediathek nach Sendungen, Filmen und Dokus suchen.", "ARD Mediathek · Suche"),
            _menu_entry(portal_id, "Sender", "ard_senders", None, "Alle 17 ARD-Partnerprogramme (Das Erste, BR, WDR, NDR, SWR, MDR, HR, rbb, ONE, 3sat, ARTE, phoenix …).", "ARD Mediathek · Sender"),
            _menu_entry(portal_id, "Rubriken", "ard_rubriken", None, "Filme, Serien, Dokus, tagesschau, Sportschau, Kinder, Comedy, Kultur, Geschichte …", "ARD Mediathek · Rubriken"),
            _menu_entry(portal_id, "Sendung verpasst!?", "ard_verpasst_days", None, "Verpasste TV-Sendungen der letzten 7 Tage nach Datum & Sender direkt abrufen.", "ARD Mediathek · Sendung verpasst"),
            _menu_entry(portal_id, "Sendungen A-Z", "ard_az_letters", None, "Alle ARD-Sendungen alphabetisch von A bis Z.", "ARD Mediathek · A-Z"),
            _menu_entry(portal_id, "Highlights", "ard_page_url", "https://api.ardmediathek.de/page-gateway/pages/ard/home?embedded=true", "Aktuelle Empfehlungen und Startseiten-Highlights der ARD Mediathek.", "ARD Mediathek · Highlights"),
        ]
        return items
    if portal_id == "arte_home":
        return [
            _menu_entry(portal_id, "Suche", "search", "arte_home", "Direkt auf ARTE.tv nach Dokus, Filmen, Serien und Beiträgen suchen.", "ARTE.tv · Suche"),
            _menu_entry(portal_id, "Rubriken", "arte_rubriken", None, "Dokus & Reportagen, Serien & Filme, Kino, Aktuelles & Info, Meistgesehen, Letzte Chance.", "ARTE.tv · Rubriken"),
            _menu_entry(portal_id, "Sendung verpasst!?", "arte_verpasst_days", None, "ARTE TV-Programm und verpasste Sendungen der letzten 7 Tage.", "ARTE.tv · Sendung verpasst"),
            _menu_entry(portal_id, "Sendungen A-Z", "mvw_az_letters", "ARTE.DE", "ARTE-Sendungen alphabetisch von A bis Z.", "ARTE.tv · A-Z"),
            _menu_entry(portal_id, "Highlights", "arte_page", "HOME", "Aktuelle Startseiten-Highlights von ARTE.tv.", "ARTE.tv · Highlights"),
        ]
    ch = portal_id.split(":", 1)[1] if ":" in portal_id else portal_id
    return [
        _menu_entry(portal_id, "Suche", "search", portal_id, "Gezielt in „%s“ nach Sendungen, Filmen und Dokus suchen." % label, "%s · Suche" % label),
        _menu_entry(portal_id, "Rubriken & Sendungsreihen", "mvw_topics", ch, "Alle aktuellen Sendungsreihen und Themen in „%s“." % label, "%s · Rubriken" % label),
        _menu_entry(portal_id, "Sendung verpasst!?", "mvw_verpasst_days", ch, "Sendungen der letzten 7 Tage aus „%s“ nach Datum & Uhrzeit." % label, "%s · Sendung verpasst" % label),
        _menu_entry(portal_id, "Sendungen A-Z", "mvw_az_letters", ch, "Alle Sendungen aus „%s“ alphabetisch von A bis Z." % label, "%s · A-Z" % label),
        _menu_entry(portal_id, "Neueste Beiträge", "mvw_latest", ch, "Die aktuellsten verfügbaren Videos von „%s“ direkt in einer Liste." % label, "%s · Neueste" % label),
    ]


def _fmt_dur(sec):
    s = int(sec or 0)
    if s <= 0:
        return ""
    m = s // 60
    h = m // 60
    if h > 0:
        return "%dh %02d min" % (h, m % 60)
    return "%d min" % max(1, m)


def _fmt_ts(ts):
    t = int(ts or 0)
    if t <= 0:
        return ""
    return time.strftime("%d.%m.%Y · %H:%M", time.localtime(t))


# ================================================================ 1) MediathekViewWeb (ZDF, 3sat, KiKA, ORF, SRF, Dritte...)
_MVW_CACHE = {}


def _mvw_row_to_item(r, fallback_ch="", show_time=False):
    url = r.get("url_video_hd") or r.get("url_video") or r.get("url_video_low") or ""
    if not url:
        return None
    if "audiodeskription" in ((r.get("title") or "") + " " + (r.get("topic") or "")).lower():
        return None
    ch_lbl = r.get("channel") or fallback_ch or "Mediathek"
    topic = (r.get("topic") or "").strip()
    title = (r.get("title") or "").strip()
    disp = ("%s: %s" % (topic, title)) if (topic and topic.lower() not in title.lower()) else (title or topic)
    dur_s = int(r.get("duration") or 0)
    ts = int(r.get("timestamp") or 0)
    if show_time and ts > 0:
        t_hm = time.strftime("%H:%M", time.localtime(ts))
        disp = "%s · %s" % (t_hm, disp)
    return {
        "portal": "mvw:%s" % (fallback_ch or ch_lbl),
        "id": str(r.get("id") or url),
        "name": disp,
        "url": encode_media_url(url),
        "url_hd": encode_media_url(r.get("url_video_hd") or ""),
        "url_sd": encode_media_url(r.get("url_video") or ""),
        "logo": "",
        "cat_name": "%s · %s" % (ch_lbl, topic) if topic else ch_lbl,
        "duration": _fmt_dur(dur_s),
        "duration_s": dur_s,
        "date": _fmt_ts(ts),
        "plot": (r.get("description") or "").strip(),
        "is_live": False,
        "is_audio": False,
    }


def _mvw_pool(channel_name):
    now = time.time()
    hit = _MVW_CACHE.get(channel_name)
    if hit and (now - hit[0]) < 300:
        return hit[1]
    payload = {
        "queries": [{"fields": ["channel"], "query": channel_name}],
        "sortBy": "timestamp",
        "sortOrder": "desc",
        "future": False,
        "offset": 0,
        "size": 1000,
    }
    res = http_json(
        "https://mediathekviewweb.de/api/query",
        data=json.dumps(payload),
        headers={"Content-Type": "text/plain"},
    )
    rows = (res.get("result") or {}).get("results") or []
    _MVW_CACHE[channel_name] = (now, rows)
    return rows


def load_mvw_channel(channel_name, query="", size=80):
    queries = [{"fields": ["channel"], "query": channel_name}]
    if query:
        queries.append({"fields": ["title", "topic", "description"], "query": query})
    payload = {
        "queries": queries,
        "sortBy": "timestamp",
        "sortOrder": "desc",
        "future": False,
        "offset": 0,
        "size": int(size),
    }
    res = http_json(
        "https://mediathekviewweb.de/api/query",
        data=json.dumps(payload),
        headers={"Content-Type": "text/plain"},
    )
    items = []
    for r in (res.get("result") or {}).get("results") or []:
        it = _mvw_row_to_item(r, fallback_ch=channel_name)
        if it:
            items.append(it)
    return items


def load_mvw_topics(channel_name):
    rows = _mvw_pool(channel_name)
    counts = {}
    for r in rows:
        t = (r.get("topic") or "").strip()
        if t:
            counts[t] = counts.get(t, 0) + 1
    out = []
    for topic, cnt in sorted(counts.items(), key=lambda x: (-x[1], x[0].lower())):
        out.append(_menu_entry(
            "mvw:%s" % channel_name,
            "%s (%d)" % (topic, cnt),
            "mvw_topic",
            {"ch": channel_name, "topic": topic},
            plot="Alle aktuellen Folgen & Beiträge zu „%s“ (%s)." % (topic, channel_name),
            cat_name="%s · %s" % (channel_name, topic),
        ))
    return out


def load_mvw_topic(channel_name, topic):
    payload = {
        "queries": [
            {"fields": ["channel"], "query": channel_name},
            {"fields": ["topic"], "query": topic},
        ],
        "sortBy": "timestamp",
        "sortOrder": "desc",
        "future": False,
        "offset": 0,
        "size": 100,
    }
    res = http_json(
        "https://mediathekviewweb.de/api/query",
        data=json.dumps(payload),
        headers={"Content-Type": "text/plain"},
    )
    all_rows = (res.get("result") or {}).get("results") or []
    t_low = topic.strip().lower()
    exact = [r for r in all_rows if (r.get("topic") or "").strip().lower() == t_low]
    use_rows = exact or all_rows
    out = []
    for r in use_rows:
        it = _mvw_row_to_item(r, fallback_ch=channel_name)
        if it:
            out.append(it)
    return out


def load_mvw_az_letters(channel_name):
    rows = _mvw_pool(channel_name)
    buckets = {}
    for r in rows:
        t = (r.get("topic") or "").strip()
        if not t:
            continue
        b = _az_bucket(t)
        buckets.setdefault(b, set()).add(t)
    keys = sorted([k for k in buckets if k != "0-9"])
    if "0-9" in buckets:
        keys.append("0-9")
    out = []
    for k in keys:
        cnt = len(buckets[k])
        out.append(_menu_entry(
            "mvw:%s" % channel_name,
            "%s (%d Sendungen)" % (k, cnt),
            "mvw_az_letter",
            {"ch": channel_name, "letter": k},
            plot="%d Sendungen in „%s“ beginnend mit „%s“." % (cnt, channel_name, k),
            cat_name="%s · A-Z" % channel_name,
        ))
    return out


def load_mvw_az_letter(channel_name, letter):
    rows = _mvw_pool(channel_name)
    counts = {}
    for r in rows:
        t = (r.get("topic") or "").strip()
        if t and _az_bucket(t) == letter:
            counts[t] = counts.get(t, 0) + 1
    out = []
    for topic in sorted(counts.keys(), key=lambda s: s.lower()):
        out.append(_menu_entry(
            "mvw:%s" % channel_name,
            "%s (%d)" % (topic, counts[topic]),
            "mvw_topic",
            {"ch": channel_name, "topic": topic},
            plot="Beiträge zu „%s“ (%s)." % (topic, channel_name),
            cat_name="%s · %s" % (channel_name, letter),
        ))
    return out


def load_mvw_verpasst_days(channel_name):
    out = []
    for iso, lbl in _last_7_days():
        out.append(_menu_entry(
            "mvw:%s" % channel_name,
            lbl,
            "mvw_verpasst_day",
            {"ch": channel_name, "day": iso, "label": lbl},
            plot="Alle Beiträge von „%s“ vom %s." % (channel_name, lbl),
            cat_name="%s · Sendung verpasst" % channel_name,
        ))
    return out


def load_mvw_verpasst_day(channel_name, iso_day):
    rows = _mvw_pool(channel_name)
    out = []
    for r in rows:
        ts = int(r.get("timestamp") or 0)
        if ts <= 0:
            continue
        if time.strftime("%Y-%m-%d", time.localtime(ts)) == iso_day:
            it = _mvw_row_to_item(r, fallback_ch=channel_name, show_time=True)
            if it:
                out.append(it)
    return out


def search_mediathekview(query, size=70):
    payload = {
        "queries": [{"fields": ["title", "topic", "description"], "query": query}],
        "sortBy": "timestamp",
        "sortOrder": "desc",
        "future": False,
        "offset": 0,
        "size": int(size),
    }
    res = http_json(
        "https://mediathekviewweb.de/api/query",
        data=json.dumps(payload),
        headers={"Content-Type": "text/plain"},
    )
    items = []
    for r in (res.get("result") or {}).get("results") or []:
        url = r.get("url_video_hd") or r.get("url_video") or r.get("url_video_low") or ""
        if not url:
            continue
        ch_lbl = r.get("channel") or "Mediathek"
        topic = (r.get("topic") or "").strip()
        title = (r.get("title") or "").strip()
        dur_s = int(r.get("duration") or 0)
        ts = int(r.get("timestamp") or 0)
        if "audiodeskription" in ((r.get("title") or "") + " " + (r.get("topic") or "")).lower():
            continue
        items.append({
            "portal": "mvw:%s" % ch_lbl,
            "id": str(r.get("id") or url),
            "name": "[%s] %s" % (ch_lbl, title or topic),
            "url": encode_media_url(url),
            "logo": "",
            "cat_name": "%s · %s" % (ch_lbl, topic) if topic else ch_lbl,
            "duration": _fmt_dur(dur_s),
            "duration_s": dur_s,
            "date": _fmt_ts(ts),
            "plot": (r.get("description") or "").strip(),
            "is_live": False,
            "is_audio": False,
        })
    return items


# ================================================================ 2) ARD Mediathek Native API (Sender, Rubriken, Verpasst, A-Z, Suche)
_ARD_SENDERS = [
    ("daserste", "Das Erste"),
    ("br", "BR"),
    ("hr", "HR"),
    ("mdr", "MDR"),
    ("ndr", "NDR"),
    ("radiobremen", "Radio Bremen"),
    ("rbb", "rbb"),
    ("sr", "SR"),
    ("swr", "SWR"),
    ("wdr", "WDR"),
    ("one", "ONE"),
    ("ardalpha", "ARD alpha"),
    ("tagesschau24", "tagesschau24"),
    ("kika", "KiKA"),
    ("3sat", "3sat"),
    ("arte", "ARTE"),
    ("phoenix", "phoenix"),
]
_ARD_PROG_CACHE = {}


def _ard_img(teaser):
    imgs = teaser.get("images") or {}
    for k in ("aspect16x9", "aspect16x9_2", "aspect3x4", "aspect1x1"):
        im = imgs.get(k)
        if isinstance(im, dict) and im.get("src"):
            return im["src"].replace("{width}", "640")
    return ""


def _ist_ard_ad(t, href=""):
    """True, wenn der Teaser die Audiodeskription-Fassung ist (Hörfilm)."""
    h = (href or "").lower()
    if "/audiodeskription" in h or "audiodeskription" in h:
        return True
    for _k in ("longTitle", "shortTitle", "title"):
        if "audiodeskription" in (t.get(_k) or "").lower():
            return True
    return False


def _ard_teaser_to_item(t, wtitle="", portal="ard_home"):
    href = ((t.get("links") or {}).get("target") or {}).get("href") or ""
    if not href:
        return None
    if _ist_ard_ad(t, href):
        return None
    ttype = (t.get("type") or "").lower()
    is_folder = (
        "show" in ttype or "grouping" in ttype or "compilation" in ttype
        or "editorial" in ttype or "/grouping/" in href or "/editorial/" in href
        or "/compilation/" in href
    )
    dur_s = int(t.get("duration") or 0)
    show_name = ((t.get("show") or {}).get("title") or "").strip()
    name = (t.get("longTitle") or t.get("shortTitle") or "Video").strip()
    short_t = (t.get("shortTitle") or "").strip()
    plot = (t.get("synopsis") or "").strip()
    if not plot:
        plot = short_t if (short_t and short_t != name) else (show_name or wtitle or "")
    return {
        "portal": portal,
        "id": t.get("id") or href,
        "name": name,
        "url": "",
        "target_href": href,
        "is_folder": is_folder,
        "logo": _ard_img(t),
        "cat_name": "ARD · %s" % (show_name or wtitle or "Mediathek"),
        "duration": _fmt_dur(dur_s),
        "duration_s": dur_s,
        "date": "",
        "plot": plot,
        "is_live": False,
        "is_audio": False,
    }


def load_ard_page(url, limit_per_widget=30):
    data = http_json(url)
    out = []
    widgets = [w for w in (data.get("widgets") or []) if w.get("teasers")]
    multi = len(widgets) > 1
    for w in widgets:
        wtitle = (w.get("title") or "").strip()
        ts = w.get("teasers") or []
        if multi and wtitle:
            out.append({"name": "── %s ──" % wtitle, "is_header": True, "portal": "ard_home"})
        for t in ts[:limit_per_widget]:
            it = _ard_teaser_to_item(t, wtitle=wtitle)
            if it:
                out.append(it)
    return out


def load_ard_home():
    return _mediathek_root_menu("ard_home", "ARD Mediathek")


def load_ard_senders():
    out = []
    for slug, sname in _ARD_SENDERS:
        out.append(_menu_entry(
            "ard_home",
            sname,
            "ard_page_url",
            "https://api.ardmediathek.de/page-gateway/pages/%s/home?embedded=true" % slug,
            plot="Startseite & Mediathek von %s." % sname,
            cat_name="ARD Sender · %s" % sname,
        ))
    return out


def load_ard_rubriken():
    data = http_json("https://api.ardmediathek.de/page-gateway/pages/ard/compilation/alle-rubriken?embedded=true")
    out = []
    for w in data.get("widgets") or []:
        for t in w.get("teasers") or []:
            href = ((t.get("links") or {}).get("target") or {}).get("href") or ""
            if not href:
                continue
            title = (t.get("longTitle") or t.get("shortTitle") or "Rubrik").strip()
            out.append(_menu_entry(
                "ard_home",
                title,
                "ard_page_url",
                href,
                plot=(t.get("shortTitle") or "ARD Rubrik %s" % title),
                cat_name="ARD · Rubriken",
                logo=_ard_img(t),
            ))
    return out


def load_ard_az_letters():
    data = http_json("https://api.ardmediathek.de/page-gateway/pages/ard/editorial/experiment-a-z?embedded=false")
    out = []
    for w in data.get("widgets") or []:
        title = (w.get("title") or "").strip()
        href = ((w.get("links") or {}).get("self") or {}).get("href") or ""
        if not title or not href:
            continue
        cnt = int(((w.get("pagination") or {}).get("totalElements")) or 0)
        lbl = "%s (%d)" % (title, cnt) if cnt > 0 else title
        out.append(_menu_entry(
            "ard_home",
            lbl,
            "ard_az_widget",
            href.replace("embedded=false", "embedded=true"),
            plot="ARD Sendungen mit Buchstabe „%s“." % title,
            cat_name="ARD · Sendungen A-Z",
        ))
    return out


def load_ard_az_widget(url):
    w = http_json(url)
    out = []
    for t in w.get("teasers") or []:
        it = _ard_teaser_to_item(t, wtitle="Sendungen A-Z")
        if it:
            it["is_folder"] = True
            out.append(it)
    return out


def _ard_prog_day(iso_day):
    now = time.time()
    hit = _ARD_PROG_CACHE.get(iso_day)
    if hit and (now - hit[0]) < 300:
        return hit[1]
    data = http_json("https://programm-api.ard.de/program/api/program?day=%s" % iso_day)
    _ARD_PROG_CACHE[iso_day] = (now, data)
    return data


def load_ard_verpasst_days():
    out = []
    for iso, lbl in _last_7_days():
        out.append(_menu_entry(
            "ard_home",
            lbl,
            "ard_verpasst_day",
            {"day": iso, "label": lbl},
            plot="ARD TV-Sendungen vom %s (nach Sender filterbar)." % lbl,
            cat_name="ARD · Sendung verpasst",
        ))
    return out


def load_ard_verpasst_day(iso_day):
    data = _ard_prog_day(iso_day)
    out = []
    for idx, ch in enumerate(data.get("channels") or []):
        cname = ((ch.get("publicationService") or {}).get("name") or "ARD").strip()
        vod_cnt = 0
        for slot in ch.get("timeSlots") or []:
            for e in slot:
                if ((e.get("links") or {}).get("target") or {}).get("urlId"):
                    vod_cnt += 1
        if vod_cnt > 0:
            out.append(_menu_entry(
                "ard_home",
                "%s (%d)" % (cname, vod_cnt),
                "ard_verpasst_ch",
                {"day": iso_day, "ch_idx": idx, "cname": cname},
                plot="%d abrufbare Sendungen von %s am %s." % (vod_cnt, cname, iso_day),
                cat_name="ARD · %s" % iso_day,
            ))
    return out


def load_ard_verpasst_channel(iso_day, ch_idx):
    data = _ard_prog_day(iso_day)
    chs = data.get("channels") or []
    if not (0 <= int(ch_idx) < len(chs)):
        return []
    ch = chs[int(ch_idx)]
    cname = ((ch.get("publicationService") or {}).get("name") or "ARD").strip()
    out = []
    for slot in ch.get("timeSlots") or []:
        for e in slot:
            tgt = (e.get("links") or {}).get("target") or {}
            uid = tgt.get("urlId") or ""
            if not uid:
                continue
            if _ist_ard_ad(e, uid):
                continue
            b_on = (e.get("broadcastedOn") or "")
            hm = b_on[11:16] if len(b_on) >= 16 and "T" in b_on else ""
            raw_title = (e.get("title") or tgt.get("title") or "Sendung").strip()
            disp = ("%s · %s" % (hm, raw_title)) if hm else raw_title
            sub = (e.get("coreSubline") or e.get("subline") or "").strip()
            syn = (e.get("synopsis") or sub or "").strip()
            dur_s = int(e.get("duration") or 0)
            out.append({
                "portal": "ard_home",
                "id": e.get("id") or uid,
                "name": disp,
                "url": "",
                "target_href": "https://api.ardmediathek.de/page-gateway/pages/ard/item/%s?devicetype=pc&embedded=true" % uid,
                "is_folder": False,
                "logo": _ard_img(e),
                "cat_name": "%s · %s" % (cname, hm) if hm else cname,
                "duration": _fmt_dur(dur_s),
                "duration_s": dur_s,
                "date": iso_day,
                "plot": syn,
                "is_live": False,
                "is_audio": False,
            })
    return out


def search_ard(query):
    q = url_quote(mc_store.u8(query))
    data = http_json("https://api.ardmediathek.de/page-gateway/widgets/ard/search/vod?searchString=%s" % q)
    out = []
    for t in data.get("teasers") or []:
        it = _ard_teaser_to_item(t, wtitle="ARD Suche")
        if it:
            out.append(it)
    return out


def resolve_ard_item(item):
    """Löst entweder einen ARD-Ordner (Serie/Sendung -> Episodenliste) oder eine Video-URL auf."""
    href = item.get("target_href") or ""
    if not href:
        return None, item.get("url") or ""
    data = http_json(href)
    ws = data.get("widgets") or []
    # Prüfe zuerst ob mediaCollection vorhanden -> direktes Video
    for w in ws:
        mc = (w.get("mediaCollection") or {}).get("embedded") or {}
        streams = mc.get("streams") or []
        best_url = ""
        best_score = -1
        for sg in streams:
            for m in sg.get("media") or []:
                u = m.get("url") or ""
                if not u:
                    continue
                q = str(m.get("maxHResolutionPx") or m.get("_quality") or "")
                # Punkte aus der Aufloesung: 1080 -> 1080, 720 -> 720, 540 -> 540.
                score = 0
                for _tok in ("2160", "1440", "1080", "720", "540", "480", "360"):
                    if _tok in q:
                        score = int(_tok)
                        break
                if score == 0:
                    score = int(m.get("maxVResolutionPx") or 0) or 1
                ul = u.lower()
                # Audiodeskription (Hoerfilm) hat Vorrang in der Liste, darf
                # aber nie gewinnen: sonst beschreibt eine Stimme das Bild.
                for _a in (m.get("audios") or []):
                    if (_a.get("kind") or "") == "audio-description":
                        score -= 10000
                        break
                if ".m3u8" in ul:
                    # HLS-Master: der Player nimmt daraus die erste/niedrigste
                    # Stufe. Nur als Notloesung, nie gegen ein progressives MP4.
                    score -= 5000
                elif ".mp4" in ul:
                    score += 200
                if score > best_score:
                    best_score = score
                    best_url = u
        if best_url:
            plot = ((w.get("synopsis") or "") or (mc.get("meta") or {}).get("synopsis") or item.get("plot") or "").strip()
            if plot:
                item["plot"] = plot
            return None, encode_media_url(best_url)
    # Sonst: Serie / Gruppierung -> Episodenliste zurückgeben
    sub = []
    for w in ws:
        for t in w.get("teasers") or []:
            th = ((t.get("links") or {}).get("target") or {}).get("href") or ""
            if not th:
                continue
            dur_s = int(t.get("duration") or 0)
            sub.append({
                "portal": "ard_home",
                "id": t.get("id") or th,
                "name": (t.get("longTitle") or t.get("shortTitle") or "Folge").strip(),
                "url": "",
                "target_href": th,
                "is_folder": False,
                "logo": _ard_img(t) or item.get("logo") or "",
                "cat_name": item.get("name") or "ARD",
                "duration": _fmt_dur(dur_s),
                "duration_s": dur_s,
                "date": "",
                "plot": (t.get("shortTitle") or ""),
                "is_live": False,
                "is_audio": False,
            })
    return sub, ""


# ================================================================ 3) ARTE.tv Native API
_ARTE_RUBRIKEN = [
    ("DOR", "Dokus & Reportagen"),
    ("SER", "Serien & Filme"),
    ("CIN", "Kino & Spielfilme"),
    ("ACT", "Aktuelles & Gesellschaft"),
    ("MOST_VIEWED", "Meistgesehene Videos"),
    ("LAST_CHANCE", "Letzte Chance"),
]


def _arte_img(cd):
    imgs = (cd.get("mainImage") or {})
    u = imgs.get("url") or ""
    if u:
        return u.replace("__SIZE__", "640x360")
    return ""


def _arte_parse_page(data, fallback_title="ARTE"):
    out = []
    zones = data.get("zones") or []
    multi = len(zones) > 1
    for z in zones:
        cds = (z.get("content") or {}).get("data") or []
        if not cds:
            continue
        ztitle = (z.get("title") or "").strip()
        added_hdr = False
        for cd in cds[:30]:
            pid = cd.get("programId") or ""
            kind = cd.get("kind") or {}
            kcode = (kind.get("code") or "").upper()
            if not pid or kind.get("isCollection") or kcode == "COLLECTION":
                continue
            if multi and ztitle and not added_hdr:
                out.append({"name": "── %s ──" % ztitle, "is_header": True, "portal": "arte_home"})
                added_hdr = True
            dur_s = int(cd.get("duration") or 0)
            sub_t = (cd.get("subtitle") or "").strip()
            t = (cd.get("title") or fallback_title).strip()
            disp = ("%s · %s" % (t, sub_t)) if sub_t else t
            out.append({
                "portal": "arte_home",
                "id": pid,
                "programId": pid,
                "name": disp,
                "url": "",
                "logo": _arte_img(cd),
                "cat_name": "ARTE · %s" % (ztitle or fallback_title),
                "duration": _fmt_dur(dur_s),
                "duration_s": dur_s,
                "date": "",
                "plot": (cd.get("shortDescription") or sub_t or ztitle or "").strip(),
                "is_live": False,
                "is_audio": False,
            })
    return out


def load_arte_home():
    return _mediathek_root_menu("arte_home", "ARTE.tv")


def load_arte_rubriken():
    return [
        _menu_entry("arte_home", lbl, "arte_page", slug, plot="ARTE.tv Kategorie „%s“." % lbl, cat_name="ARTE.tv · Rubriken")
        for slug, lbl in _ARTE_RUBRIKEN
    ]


def load_arte_page(slug):
    data = http_json("https://api.arte.tv/api/emac/v4/de/web/pages/%s?authorizedCountry=DE" % slug)
    return _arte_parse_page(data, fallback_title=slug)


def load_arte_verpasst_days():
    out = []
    for iso, lbl in _last_7_days():
        out.append(_menu_entry(
            "arte_home",
            lbl,
            "arte_verpasst_day",
            {"day": iso, "label": lbl},
            plot="ARTE.tv Programm vom %s." % lbl,
            cat_name="ARTE.tv · Sendung verpasst",
        ))
    return out


def load_arte_verpasst_day(iso_day):
    data = http_json("https://api.arte.tv/api/emac/v4/de/web/pages/TV_GUIDE?authorizedCountry=DE&day=%s" % iso_day)
    return _arte_parse_page(data, fallback_title="ARTE TV-Programm")


def search_arte(query):
    q = url_quote(mc_store.u8(query))
    data = http_json("https://api.arte.tv/api/emac/v4/de/web/pages/SEARCH?authorizedCountry=DE&query=%s" % q)
    return _arte_parse_page(data, fallback_title="ARTE Suche")


def resolve_arte_stream(item):
    pid = item.get("programId") or ""
    if not pid:
        return item.get("url") or ""
    pa = http_json("https://api.arte.tv/api/player/v2/config/de/" + pid)
    attr = (pa.get("data") or {}).get("attributes") or {}
    meta = attr.get("metadata") or {}
    if meta.get("description") and not item.get("plot"):
        item["plot"] = meta.get("description")
    streams = attr.get("streams") or []
    best_u = ""
    best_sc = -1
    for st in streams:
        u = st.get("url") or ""
        if not u:
            continue
        mq = st.get("mainQuality") or {}
        lbl = str(mq.get("label") or "")
        sc = 0
        for _tok in ("2160", "1440", "1080", "720", "540", "480", "360"):
            if _tok in lbl:
                sc = int(_tok)
                break
        if sc == 0:
            sc = 100 if mq.get("code") in ("HD", "XQ", "EQ") else 50
        _v = (st.get("versions") or [{}])[0]
        if (_v.get("audioLanguage") or "").lower().startswith("de"):
            sc += 60
        elif "de" in (_v.get("code") or "").lower():
            sc += 40
        # Hoerfilm-Fassung nie nehmen, wenn es eine normale gibt.
        if _v.get("audioDescription"):
            sc -= 10000
        if sc > best_sc:
            best_sc = sc
            best_u = u
    if best_u:
        # ARTE liefert nur eine Master-Liste; darin steckt 1080p. Ohne
        # Aufloesen nimmt der Player die erste Stufe (432p).
        best_u = _hls_beste_stufe(best_u) or best_u
    return encode_media_url(best_u)


_HLS_STUFEN_CACHE = {}


def _hls_beste_stufe(master_url):
    """Liest eine HLS-Master-Liste und gibt die hoechste Video-Stufe zurueck."""
    if ".m3u8" not in (master_url or "").lower():
        return ""
    now = time.time()
    c = _HLS_STUFEN_CACHE.get(master_url)
    if c and (now - c[0]) < 1800:
        return c[1]
    try:
        txt = http_get(master_url, timeout=10)
    except Exception:
        return ""
    best_u = ""
    best_px = -1
    zeilen = (txt or "").splitlines()
    i = 0
    while i < len(zeilen):
        ln = zeilen[i].strip()
        if ln.startswith("#EXT-X-STREAM-INF"):
            px = 0
            mm = re.search(r"RESOLUTION=(\d+)x(\d+)", ln)
            if mm:
                try:
                    px = int(mm.group(1)) * int(mm.group(2))
                except Exception:
                    px = 0
            nxt = ""
            j = i + 1
            while j < len(zeilen):
                cand = zeilen[j].strip()
                if cand and not cand.startswith("#"):
                    nxt = cand
                    break
                j += 1
            if nxt and px > best_px:
                best_px = px
                best_u = nxt
            i = j
        i += 1
    if len(_HLS_STUFEN_CACHE) > 60:
        _HLS_STUFEN_CACHE.clear()
    _HLS_STUFEN_CACHE[master_url] = (now, best_u)
    return best_u


# ================================================================ 4) Netzkino (Legale Gratis-Filme)
_NK_CACHE = {"cats": None}


def _clean_html(txt):
    s = re.sub(r"<[^>]+>", " ", txt or "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def load_netzkino_categories():
    if _NK_CACHE["cats"] is None:
        idx = http_json("https://api.netzkino.de.simplecache.net/capi-2.0a/index.json?d=www")
        cats = []
        for c in idx.get("categories") or []:
            if int(c.get("post_count") or 0) > 0:
                cats.append(c)
        _NK_CACHE["cats"] = cats
    out = []
    for c in _NK_CACHE["cats"]:
        out.append({
            "portal": "netzkino",
            "id": "nk_cat_%s" % c["id"],
            "nk_cat_id": c["id"],
            "name": "%s (%d)" % (c.get("title") or "Kategorie", int(c.get("post_count") or 0)),
            "is_folder": True,
            "url": "",
            "logo": "",
            "cat_name": "Netzkino · Gratis-Filme",
            "duration": "",
            "date": "",
            "plot": (c.get("description") or "").strip(),
            "is_live": False,
            "is_audio": False,
        })
    return out


def _nk_post_to_item(p, cat_title="Netzkino"):
    cf = p.get("custom_fields") or {}
    slug_l = cf.get("Streaming") or []
    slug = slug_l[0] if isinstance(slug_l, list) and slug_l else (mc_store.u8(slug_l) if slug_l else "")
    if not slug:
        return None
    mp4 = encode_media_url("https://pmd.netzkino-seite.netzkino.de/%s.mp4" % slug)
    yr = (cf.get("Jahr") or [""])[0] if isinstance(cf.get("Jahr"), list) else ""
    regie = (cf.get("Regisseur") or [""])[0] if isinstance(cf.get("Regisseur"), list) else ""
    stars = (cf.get("Stars") or [""])[0] if isinstance(cf.get("Stars"), list) else ""
    rating = (cf.get("IMDb-Bewertung") or [""])[0] if isinstance(cf.get("IMDb-Bewertung"), list) else ""
    fsk = (cf.get("FSK") or [""])[0] if isinstance(cf.get("FSK"), list) else ""
    meta = [x for x in (yr, ("FSK %s" % fsk) if fsk else "", ("IMDb %s" % rating) if rating else "") if x]
    plot = _clean_html(p.get("content") or "")
    if regie or stars:
        extra = []
        if regie:
            extra.append("Regie: %s" % regie)
        if stars:
            extra.append("Mit: %s" % stars)
        plot = (plot + "\n\n" + " · ".join(extra)).strip()
    return {
        "portal": "netzkino",
        "id": "nk_%s" % p.get("id", slug),
        "name": (p.get("title") or "Film").strip(),
        "url": mp4,
        "logo": p.get("thumbnail") or "",
        "cat_name": ("Netzkino · %s" % cat_title) + ((" · " + " · ".join(meta)) if meta else ""),
        "duration": ("IMDb %s" % rating) if rating else (yr or ""),
        "year": yr,
        "rating": rating,
        "date": yr,
        "plot": plot,
        "is_live": False,
        "is_audio": False,
    }


def load_netzkino_cat(cat_id, cat_title="Netzkino"):
    data = http_json("https://api.netzkino.de.simplecache.net/capi-2.0a/categories/%s.json?d=www" % cat_id)
    out = []
    for p in data.get("posts") or []:
        it = _nk_post_to_item(p, cat_title=cat_title)
        if it:
            out.append(it)
    return out


def search_netzkino(query):
    data = http_json("https://api.netzkino.de.simplecache.net/capi-2.0a/search?q=%s&d=www" % url_quote(mc_store.u8(query)))
    out = []
    for p in data.get("posts") or []:
        it = _nk_post_to_item(p, cat_title="Suche")
        if it:
            it["name"] = "[Netzkino] " + it["name"]
            out.append(it)
    return out


# ================================================================ 5) MySpass (Alle 167 Shows A-Z, Staffeln, Folgen, Rubriken & Suche)
_MS_API = "https://cms-myspass.vanilla-ott.com/api/"
_MS_TOK = (
    "62ff4a5639cf19050b28398e5555659835fdd6dce188dad0484d876fedffcd80a4f54b53892299f298e94021c249383"
    "469d6ffcc9fa9f4762dacfcaf804f775cd1dec714b6c4db67e60238f14b9d2fc2184a0b171f4d7f43edf08254ca7f81"
    "0213bccc37c9f26d1c6934892bb1f1169b5ac295ca3c26aaaaea751dd28be6c9a9"
)
_MS_CDN_VID = "https://1754936693.rsc.cdn77.org"
_MS_CDN_IMG = "https://1403103913.rsc.cdn77.org"
_MS_SHOWS_CACHE = {"ts": 0.0, "shows": None}
_MS_HOME_CACHE = {"ts": 0.0, "secs": None}


def _ms_get(ep):
    return http_json(_MS_API + ep, headers={"Authorization": "Bearer " + _MS_TOK}, timeout=12)


def _ms_img(url_or_obj):
    u = ""
    if isinstance(url_or_obj, dict):
        d = url_or_obj.get("data")
        if isinstance(d, dict):
            u = ((d.get("attributes") or {}).get("url") or "").strip()
        elif "url" in url_or_obj:
            u = (url_or_obj.get("url") or "").strip()
    elif url_or_obj:
        u = mc_store.to_unicode(url_or_obj).strip()
    if u and not u.startswith("http"):
        if not u.startswith("/"):
            u = "/" + u
        u = _MS_CDN_IMG + u
    return u


def _ms_video_to_item(vd, default_fmt="", default_cat="Comedy"):
    if not isinstance(vd, dict):
        return None
    va = vd.get("attributes") or vd
    vurl = (va.get("video_url") or "").strip()
    if not vurl:
        return None
    if not vurl.startswith("http"):
        if not vurl.startswith("/"):
            vurl = "/" + vurl
        vurl = _MS_CDN_VID + vurl
    thumb = _ms_img(va.get("thumbnail_url") or va.get("teaser_image_big") or "")
    fmt_name = (
        ((((va.get("format") or {}).get("data") or {}).get("attributes") or {}).get("name") or "").strip()
        or default_fmt
    )
    sea_name = ((((va.get("season") or {}).get("data") or {}).get("attributes") or {}).get("name") or "").strip()
    ep_num = ((((va.get("episode") or {}).get("data") or {}).get("attributes") or {}).get("number"))
    bdate = (va.get("broadcast_date") or "").strip()
    raw_plen = va.get("play_length")
    try:
        plen = _fmt_dur(int(float(raw_plen))) if raw_plen is not None and str(raw_plen).strip() != "" else ""
    except Exception:
        plen = mc_store.to_unicode(raw_plen or "").strip()
    title = (va.get("title") or va.get("unique_name") or "Folge").strip()
    if ep_num:
        try:
            title = "Folge %d · %s" % (int(ep_num), title)
        except Exception:
            pass
    disp = ("%s · %s" % (fmt_name, title)) if (fmt_name and fmt_name.lower() not in title.lower() and not default_fmt) else title
    plot_parts = []
    if fmt_name:
        plot_parts.append(fmt_name + ((" · " + sea_name) if (sea_name and sea_name != fmt_name) else ""))
    desc = (va.get("teaser_text") or va.get("keywords") or "").strip()
    if desc:
        plot_parts.append(desc)
    return {
        "portal": "myspass",
        "id": "ms_v_%s" % vd.get("id", vurl),
        "name": disp,
        "url": encode_media_url(vurl),
        "logo": thumb,
        "cat_name": "MySpass · %s" % (fmt_name or default_cat),
        "duration": plen,
        "date": bdate,
        "plot": "\n\n".join(plot_parts) if plot_parts else disp,
        "is_live": False,
        "is_audio": False,
    }


def _ms_format_to_folder(fd, cat_label="MySpass · Show"):
    if not isinstance(fd, dict):
        return None
    fid = fd.get("id")
    fa = fd.get("attributes") or {}
    name = (fa.get("name") or "").strip()
    if not fid or not name:
        return None
    n_sea = int(fa.get("number_of_seasons") or 0)
    logo = _ms_img(fa.get("keyvisual_16_9")) or _ms_img(fa.get("logo_16_9"))
    desc = (fa.get("long_description") or fa.get("medium_description") or fa.get("short_description") or name).strip()
    dur = ("%d Staffeln" % n_sea) if n_sea > 1 else ("1 Staffel" if n_sea == 1 else "Show")
    it = _menu_entry(
        "myspass",
        name,
        "ms_format",
        {"id": int(fid), "name": name, "logo": logo, "plot": desc},
        plot=desc,
        cat_name=cat_label,
        logo=logo,
    )
    it["duration"] = dur
    return it


def _ms_all_shows():
    now = time.time()
    if _MS_SHOWS_CACHE["shows"] is not None and (now - _MS_SHOWS_CACHE["ts"]) < 3600:
        return list(_MS_SHOWS_CACHE["shows"])
    shows = []
    seen = set()
    for pg in (1, 2, 3):
        try:
            d = _ms_get(
                "formats?pagination[page]=%d&pagination[pageSize]=100&sort=name:asc"
                "&populate[keyvisual_16_9][fields]=url&populate[logo_16_9][fields]=url" % pg
            )
        except Exception:
            break
        rows = d.get("data") or []
        if not rows:
            break
        for fd in rows:
            fid = fd.get("id")
            if fid in seen:
                continue
            seen.add(fid)
            it = _ms_format_to_folder(fd)
            if it:
                shows.append(it)
        pc = int((((d.get("meta") or {}).get("pagination") or {}).get("pageCount")) or 1)
        if pg >= pc:
            break
    shows.sort(key=lambda x: (x.get("name") or "").lower())
    if shows:
        _MS_SHOWS_CACHE["ts"] = now
        _MS_SHOWS_CACHE["shows"] = shows
    return list(shows)


def _ms_home_sections():
    now = time.time()
    if _MS_HOME_CACHE["secs"] is not None and (now - _MS_HOME_CACHE["ts"]) < 900:
        return list(_MS_HOME_CACHE["secs"])
    html = http_get("https://www.myspass.de/")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html)
    if not m:
        return []
    nd = json.loads(m.group(1))
    secs = ((nd.get("props") or {}).get("pageProps") or {}).get("data") or []
    parsed = []
    for idx, sec in enumerate(secs):
        attr = sec.get("attributes") or {}
        stitle = (attr.get("title") or "").strip()
        if not stitle:
            continue
        if stitle.lower() == "hero":
            stitle = "Top-Highlights"
        entries = []
        for it in (attr.get("items") or []):
            vd = (it.get("video") or {}).get("data")
            fd = (it.get("format") or {}).get("data")
            if vd:
                vi = _ms_video_to_item(vd, default_cat=stitle)
                if vi:
                    entries.append(vi)
            elif fd:
                fi = _ms_format_to_folder(fd, cat_label="MySpass · %s" % stitle)
                if fi:
                    entries.append(fi)
        if entries:
            parsed.append({"idx": idx, "title": stitle, "items": entries})
    if parsed:
        _MS_HOME_CACHE["ts"] = now
        _MS_HOME_CACHE["secs"] = parsed
    return parsed


def load_myspass_home():
    secs = _ms_home_sections()
    shows = _ms_all_shows()
    out = [
        _menu_entry(
            "myspass",
            "Suche in MySpass …",
            "portal_search",
            "myspass",
            plot="Suche nach allen Shows, Comedians, Bühnenprogrammen und ganzen Folgen auf MySpass.",
            cat_name="MySpass · Suche",
        ),
        _menu_entry(
            "myspass",
            "Alle Sendungen von A–Z (%d Shows)" % len(shows) if shows else "Alle Sendungen von A–Z",
            "ms_az_letters",
            "all",
            plot="Alle %d kostenlosen MySpass-Shows, Sitcoms, Klassiker & Live-Bühnenprogramme (TV total, Pastewka, Stromberg, Atze Schröder, Bülent Ceylan, Ladykracher, NightWash, Schlag den Star u. v. m.) mit allen Staffeln & Folgen." % len(shows),
            cat_name="MySpass · A–Z",
        ),
    ]
    for s in secs:
        out.append(_menu_entry(
            "myspass",
            "%s (%d)" % (s["title"], len(s["items"])),
            "ms_sec",
            s["idx"],
            plot="MySpass Rubrik „%s“ (%d Einträge)." % (s["title"], len(s["items"])),
            cat_name="MySpass · Rubrik",
        ))
    return out


def load_myspass_section(sec_idx):
    for s in _ms_home_sections():
        if s["idx"] == sec_idx:
            return list(s["items"])
    return []


def load_myspass_az_letters():
    shows = _ms_all_shows()
    out = [
        _menu_entry(
            "myspass",
            "Alle %d Sendungen komplett (A–Z)" % len(shows),
            "ms_az_letter",
            "__ALL__",
            plot="Komplette alphabetische Liste aller %d MySpass-Sendungen." % len(shows),
            cat_name="MySpass · Alle Shows",
        ),
    ]
    buckets = {}
    for sh in shows:
        nm = (sh.get("name") or "").strip()
        ch0 = nm[0].upper() if nm else "#"
        if not ("A" <= ch0 <= "Z"):
            ch0 = "0-9"
        buckets[ch0] = buckets.get(ch0, 0) + 1
    for ltr in ["0-9"] + [chr(c) for c in range(ord("A"), ord("Z") + 1)]:
        if buckets.get(ltr):
            out.append(_menu_entry(
                "myspass",
                "%s  (%d Sendungen)" % (ltr, buckets[ltr]),
                "ms_az_letter",
                ltr,
                plot="Alle MySpass-Sendungen mit Anfangsbuchstabe %s." % ltr,
                cat_name="MySpass · %s" % ltr,
            ))
    return out


def load_myspass_az_letter(ltr):
    shows = _ms_all_shows()
    if ltr == "__ALL__":
        return shows
    out = []
    for sh in shows:
        nm = (sh.get("name") or "").strip()
        ch0 = nm[0].upper() if nm else "#"
        if not ("A" <= ch0 <= "Z"):
            ch0 = "0-9"
        if ch0 == ltr:
            out.append(sh)
    return out


def load_myspass_format(arg):
    fid = int(arg["id"]) if isinstance(arg, dict) else int(arg)
    fname = (arg.get("name") if isinstance(arg, dict) else "") or "Show"
    flogo = (arg.get("logo") if isinstance(arg, dict) else "") or ""
    fplot = (arg.get("plot") if isinstance(arg, dict) else "") or fname

    d = _ms_get("formats?filters[id][$eq]=%d&populate[seasons]=seasons&populate[keyvisual_16_9][fields]=url&populate[logo_16_9][fields]=url" % fid)
    rows = d.get("data") or []
    if not rows:
        return load_myspass_clips(fid, fname, flogo)
    fa = rows[0].get("attributes") or {}
    fname = (fa.get("name") or fname).strip()
    flogo = _ms_img(fa.get("keyvisual_16_9")) or _ms_img(fa.get("logo_16_9")) or flogo
    seasons = ((fa.get("seasons") or {}).get("data")) or []
    seasons.sort(key=lambda s: (int((s.get("attributes") or {}).get("number") or 0), int(s.get("id") or 0)))

    if len(seasons) == 1:
        eps = load_myspass_season({"fid": fid, "sid": int(seasons[0]["id"]), "fname": fname, "flogo": flogo})
        if eps:
            return eps

    out = []
    for s in seasons:
        sid = int(s.get("id") or 0)
        sa = s.get("attributes") or {}
        sname = (sa.get("name") or ("Staffel %s" % (sa.get("number") or sid))).strip()
        sdesc = (sa.get("description") or fplot).strip()
        out.append(_menu_entry(
            "myspass",
            sname,
            "ms_season",
            {"fid": fid, "sid": sid, "fname": fname, "sname": sname, "flogo": flogo},
            plot=sdesc,
            cat_name="MySpass · %s" % fname,
            logo=flogo,
        ))
    out.append(_menu_entry(
        "myspass",
        "Clips & Highlights zu %s" % fname,
        "ms_clips",
        {"fid": fid, "fname": fname, "flogo": flogo},
        plot="Kurzclips und Highlights aus „%s“." % fname,
        cat_name="MySpass · Clips",
        logo=flogo,
    ))
    return out


def load_myspass_season(arg):
    fid = int(arg["fid"])
    sid = int(arg["sid"])
    fname = arg.get("fname") or "Show"
    flogo = arg.get("flogo") or ""
    d = _ms_get(
        "videos?filters[type][$in]=full_episode&filters[format][id][$eq]=%d&filters[season][id][$eq]=%d"
        "&populate=episode&sort[0]=episode.number:asc&sort[1]=special_number:asc&pagination[page]=1&pagination[pageSize]=150"
        % (fid, sid)
    )
    out = []
    for vd in (d.get("data") or []):
        vi = _ms_video_to_item(vd, default_fmt=fname)
        if vi:
            if not vi.get("logo") and flogo:
                vi["logo"] = flogo
            out.append(vi)
    if not out:
        return load_myspass_clips(fid, fname, flogo)
    return out


def load_myspass_clips(fid, fname="MySpass", flogo=""):
    if isinstance(fid, dict):
        flogo = fid.get("flogo") or ""
        fname = fid.get("fname") or "MySpass"
        fid = int(fid["fid"])
    d = _ms_get(
        "videos?filters[type][$contains]=clip&filters[format][id][$eq]=%d"
        "&sort[createdAt]=desc&populate[episode][fields][0]=number&pagination[page]=1&pagination[pageSize]=100"
        % int(fid)
    )
    out = []
    for vd in (d.get("data") or []):
        vi = _ms_video_to_item(vd, default_fmt=fname, default_cat="Clips")
        if vi:
            if not vi.get("logo") and flogo:
                vi["logo"] = flogo
            out.append(vi)
    return out


def search_myspass(query):
    q = mc_store.u8(query or "").strip()
    if not q:
        return []
    uq = url_quote(q)
    out = []
    try:
        df = _ms_get("formats?filters[name][$containsi]=%s&populate[keyvisual_16_9][fields]=url&populate[logo_16_9][fields]=url&pagination[page]=1&pagination[pageSize]=50" % uq)
        for fd in (df.get("data") or []):
            fi = _ms_format_to_folder(fd, cat_label="MySpass · Sendung")
            if fi:
                out.append(fi)
    except Exception:
        pass
    try:
        dv = _ms_get(
            "videos?filters[type][$contains]=full_episode&filters[title][$containsi]=%s"
            "&populate[season][fields]=name&populate[format][fields]=name&pagination[page]=1&pagination[pageSize]=80"
            % uq
        )
        for vd in (dv.get("data") or []):
            vi = _ms_video_to_item(vd)
            if vi:
                out.append(vi)
    except Exception:
        pass
    return out


# ================================================================ 6) Webradio Deutschland (Radio-Browser.info)
_RADIO_CACHE = {"ts": 0, "items": None}


def _radio_rows_to_items(rows):
    out = []
    for r in rows or []:
        u = (r.get("url_resolved") or r.get("url") or "").strip()
        if not u:
            continue
        tags = (r.get("tags") or "").strip()
        br = int(r.get("bitrate") or 0)
        cat = "Radio · %d kbps" % br if br > 0 else "Webradio DE"
        if tags:
            cat += " · " + tags[:45]
        out.append({
            "portal": "radio",
            "id": r.get("stationuuid") or u,
            "name": (r.get("name") or "Radio").strip(),
            "url": encode_media_url(u),
            "logo": (r.get("favicon") or "").strip(),
            "cat_name": cat,
            "duration": "Live Radio",
            "date": "",
            "plot": "Sender: %s\nQualität: %s (%d kbps)\nTags: %s" % (r.get("name") or "", r.get("codec") or "", br, tags or "—"),
            "is_live": True,
            "is_audio": True,
        })
    return out


def load_radio_top():
    now = time.time()
    if _RADIO_CACHE["items"] is not None and (now - _RADIO_CACHE["ts"]) < 300:
        return list(_RADIO_CACHE["items"])
    rows = http_json("https://de1.api.radio-browser.info/json/stations/bycountrycodeexact/DE?order=votes&reverse=true&limit=80&hidebroken=true")
    stations = _radio_rows_to_items(rows)
    _RADIO_CACHE["ts"] = now
    _RADIO_CACHE["items"] = stations
    return list(stations)


def load_radio_de():
    stations = load_radio_top()
    search_row = _menu_entry(
        "radio",
        "Radiosender suchen",
        "search",
        "radio",
        plot="Beliebige deutsche Webradio-Sender nach Name suchen.",
        cat_name="Radio · Suche",
    )
    return [search_row] + list(stations)


def search_radio_de(query):
    q = url_quote(mc_store.u8(query))
    rows = http_json("https://de1.api.radio-browser.info/json/stations/search?countrycode=DE&name=%s&hidebroken=true&order=votes&reverse=true&limit=60" % q)
    return _radio_rows_to_items(rows)


# ================================================================ Gebündelte Favoriten & Verlauf (Meins: IPTV + Portale + YouTube)
def _unique_iptv_servers():
    try:
        from .iptv import speicher as iptv_speicher
        out = []
        seen = set()
        for srv in (iptv_speicher.servers_all() or []):
            if not isinstance(srv, dict):
                continue
            sid = iptv_speicher.server_id(srv)
            if sid and sid not in seen:
                seen.add(sid)
                out.append(srv)
        return out
    except Exception:
        return []


def combined_favorites_count():
    total = len(mc_store.favorites())
    try:
        from .iptv import speicher as iptv_speicher
        for srv in _unique_iptv_servers():
            total += len(iptv_speicher.favorites(srv))
    except Exception:
        pass
    try:
        from .yt import yt_store
        total += len(yt_store.favorites())
    except Exception:
        pass
    return total


RECENT_GESAMT_MAX = 15


def combined_recent_count():
    total = len(mc_store.recent_list())
    try:
        from .iptv import speicher as iptv_speicher
        for srv in _unique_iptv_servers():
            total += len(iptv_speicher.recent_list(srv))
    except Exception:
        pass
    try:
        from .yt import yt_store
        total += len(yt_store.recent_list())
    except Exception:
        pass
    return min(total, RECENT_GESAMT_MAX)


def _recent_deckeln(gruppen, max_n=RECENT_GESAMT_MAX):
    """Reihum aus jeder Quelle ziehen, damit der Gesamt-Deckel fair bleibt."""
    out = []
    idx = 0
    while len(out) < max_n:
        etwas = False
        for g in gruppen:
            if idx < len(g):
                out.append(g[idx])
                etwas = True
                if len(out) >= max_n:
                    break
        if not etwas:
            break
        idx += 1
    return out


def _build_combined_personal_list(is_fav_mode=True):
    sec_series = []
    sec_vod = []
    sec_live = []

    # 1) IPTV Serien, Filme (VOD) & Live-TV über alle konfigurierten IPTV-Server
    try:
        from .iptv import speicher as iptv_speicher
        from .iptv import iptv_api
        srvs = _unique_iptv_servers()
        multi_srv = len(srvs) > 1
        has_live = False
        for srv in srvs:
            srv_nm = mc_store.to_unicode(srv.get("name") or "IPTV").strip()
            src_rows = iptv_speicher.favorites(srv) if is_fav_mode else iptv_speicher.recent_list(srv)
            for ch in (src_rows or []):
                if not isinstance(ch, dict):
                    continue
                nm = mc_store.to_unicode(ch.get("name") or "").strip() or "Eintrag"
                cat_raw = mc_store.to_unicode(ch.get("cat_name") or "").strip()
                src_tag = ("%s · %s" % (srv_nm, cat_raw)) if (multi_srv and cat_raw) else (cat_raw or srv_nm)
                ctype = ch.get("type") or ("series" if (ch.get("series_id") and not ch.get("url")) else ("vod" if ch.get("movie_id") else "live"))

                if ctype == "series" and ch.get("series_id") and not ch.get("url"):
                    sec_series.append({
                        "portal": "iptv",
                        "mc_kind": "iptv_series",
                        "id": "iptv_ser_%s" % ch.get("series_id"),
                        "is_folder": True,
                        "folder_kind": "iptv_series",
                        "name": nm,
                        "logo": ch.get("logo") or "",
                        "cat_name": "IPTV Serie · %s" % src_tag if src_tag else "IPTV Serie",
                        "duration": "Serie",
                        "year": ch.get("year") or "",
                        "rating": ch.get("rating") or "",
                        "plot": ch.get("plot") or "OK = Staffeln & Folgen öffnen   ·   BLAU = Favorit umschalten",
                        "iptv_srv": srv,
                        "iptv_ch": ch,
                    })
                elif ctype in ("vod", "series") or ch.get("movie_id") or ch.get("ep_id"):
                    lbl_kind = "IPTV Folge" if (ctype == "series" or ch.get("ep_id")) else "IPTV Film"
                    sec_vod.append({
                        "portal": "iptv",
                        "mc_kind": "iptv_vod",
                        "id": "iptv_vod_%s" % (ch.get("movie_id") or ch.get("ep_id") or nm),
                        "name": nm,
                        "url": ch.get("url") or "",
                        "logo": ch.get("logo") or "",
                        "cat_name": "%s · %s" % (lbl_kind, src_tag) if src_tag else lbl_kind,
                        "duration": ch.get("duration") or ("Folge" if lbl_kind == "IPTV Folge" else "Film"),
                        "year": ch.get("year") or "",
                        "rating": ch.get("rating") or "",
                        "plot": ch.get("plot") or "",
                        "is_live": False,
                        "iptv_srv": srv,
                        "iptv_ch": ch,
                    })
                elif ch.get("url"):
                    has_live = True
                    ts_s, now_ttl = "", ""
                    try:
                        ts_s, now_ttl = iptv_api.EPG.peek_now(ch)
                    except Exception:
                        pass
                    plot_txt = ("Jetzt (%s): %s\n%s" % (ts_s, now_ttl, src_tag)).strip() if (now_ttl and ts_s) else (now_ttl or src_tag)
                    sec_live.append({
                        "portal": "iptv",
                        "mc_kind": "iptv_live",
                        "id": "iptv_live_%s" % (ch.get("stream_id") or nm),
                        "name": nm,
                        "ch_name": nm,
                        "epg_now": now_ttl or "",
                        "url": ch.get("url") or "",
                        "logo": ch.get("logo") or "",
                        "cat_name": "IPTV Live · %s" % src_tag if src_tag else "IPTV Live",
                        "duration": "LIVE",
                        "plot": plot_txt,
                        "is_live": True,
                        "iptv_srv": srv,
                        "iptv_ch": ch,
                    })
        if has_live:
            try:
                iptv_api.EPG.ensure_loaded()
            except Exception:
                pass
    except Exception:
        pass

    # 2) DMC Portale (Mediatheken, Netzkino, MySpass, Gratis Live-TV, Radio.de, Audiothek)
    mc_rows = mc_store.favorites() if is_fav_mode else mc_store.recent_list()
    for it in (mc_rows or []):
        if not isinstance(it, dict):
            continue
        row = dict(it)
        if row.get("is_folder"):
            sec_series.append(row)
        elif row.get("is_live"):
            sec_live.append(row)
        else:
            sec_vod.append(row)

    # 3) YouTube Favoriten / Verlauf
    try:
        from .yt import yt_store
        yt_rows = yt_store.favorites() if is_fav_mode else yt_store.recent_list()
        for v in (yt_rows or []):
            if not isinstance(v, dict) or not v.get("videoId"):
                continue
            ch_lbl = mc_store.to_unicode(v.get("channel") or "").strip()
            is_lv = bool(v.get("is_live"))
            y_it = {
                "portal": "yt",
                "mc_kind": "yt_video",
                "id": "yt:%s" % v.get("videoId"),
                "name": v.get("name") or "YouTube Video",
                "logo": v.get("logo") or "",
                "cat_name": ("YouTube · %s" % ch_lbl) if ch_lbl else "YouTube",
                "duration": "LIVE" if is_lv else (v.get("duration") or "YouTube"),
                "plot": v.get("plot") or ch_lbl or "YouTube Video",
                "is_live": is_lv,
                "yt_raw": v,
            }
            if is_lv:
                sec_live.append(y_it)
            else:
                sec_vod.append(y_it)
    except Exception:
        pass

    if not is_fav_mode:
        # "Zuletzt gesehen" bekommt einen Gesamt-Deckel ueber alle Quellen
        sec_series = _recent_deckeln([sec_series, sec_vod, sec_live])
        sec_vod = []
        sec_live = []

    out = []
    if not is_fav_mode:
        if sec_series:
            out.append({"name": "── ZULETZT GESEHEN (%d) ──" % len(sec_series), "is_header": True})
            out.extend(sec_series)
        return out
    if sec_series:
        out.append({"name": "── SERIEN & SENDUNGEN (%d) ──" % len(sec_series), "is_header": True})
        out.extend(sec_series)
    if sec_vod:
        out.append({"name": "── FILME & VIDEOS (%d) ──" % len(sec_vod), "is_header": True})
        out.extend(sec_vod)
    if sec_live:
        out.append({"name": "── LIVE-TV & RADIO (%d) ──" % len(sec_live), "is_header": True})
        out.extend(sec_live)
    return out


# ================================================================ Portal Loader & Ordner-Dispatcher
def load_portal(portal_id):
    if portal_id == "fav":
        return _build_combined_personal_list(is_fav_mode=True)
    if portal_id == "recent":
        return _build_combined_personal_list(is_fav_mode=False)
    if portal_id.startswith("cat:"):
        return load_category(portal_id)
    if portal_id in ("ard_home", "arte_home") or portal_id.startswith("mvw:"):
        return _mediathek_root_menu(portal_id, _PORTAL_NAMES.get(portal_id, portal_id))
    if portal_id == "netzkino":
        return load_netzkino_categories()
    if portal_id == "myspass":
        return load_myspass_home()
    if portal_id == "radio":
        return load_radio_de()
    return []


def load_folder(item):
    fk = item.get("folder_kind") or ""
    arg = item.get("folder_arg")
    if fk == "open_portal" and arg:
        return load_portal(arg)
    if fk == "ard_senders":
        return load_ard_senders()
    if fk == "ard_rubriken":
        return load_ard_rubriken()
    if fk == "ard_page_url" and arg:
        return load_ard_page(arg)
    if fk == "ard_az_letters":
        return load_ard_az_letters()
    if fk == "ard_az_widget" and arg:
        return load_ard_az_widget(arg)
    if fk == "ard_verpasst_days":
        return load_ard_verpasst_days()
    if fk == "ard_verpasst_day" and isinstance(arg, dict):
        return load_ard_verpasst_day(arg["day"])
    if fk == "ard_verpasst_ch" and isinstance(arg, dict):
        return load_ard_verpasst_channel(arg["day"], arg["ch_idx"])
    if fk == "arte_rubriken":
        return load_arte_rubriken()
    if fk == "arte_page" and arg:
        return load_arte_page(arg)
    if fk == "arte_verpasst_days":
        return load_arte_verpasst_days()
    if fk == "arte_verpasst_day" and isinstance(arg, dict):
        return load_arte_verpasst_day(arg["day"])
    if fk == "mvw_topics" and arg:
        return load_mvw_topics(arg)
    if fk == "mvw_topic" and isinstance(arg, dict):
        return load_mvw_topic(arg["ch"], arg["topic"])
    if fk == "mvw_az_letters" and arg:
        return load_mvw_az_letters(arg)
    if fk == "mvw_az_letter" and isinstance(arg, dict):
        return load_mvw_az_letter(arg["ch"], arg["letter"])
    if fk == "mvw_verpasst_days" and arg:
        return load_mvw_verpasst_days(arg)
    if fk == "mvw_verpasst_day" and isinstance(arg, dict):
        return load_mvw_verpasst_day(arg["ch"], arg["day"])
    if fk == "mvw_latest" and arg:
        return load_mvw_channel(arg)
    if fk == "pluto_root":
        return fast_portale.load_pluto_menu()
    if fk == "pluto_cat" and arg:
        return fast_portale.load_pluto_category(arg)
    if fk == "samsung_root":
        return fast_portale.load_samsung_menu()
    if fk == "samsung_cat" and arg:
        return fast_portale.load_samsung_category(arg)
    if fk == "plex_root":
        return fast_portale.load_plex_menu()
    if fk == "plex_cat" and arg:
        return fast_portale.load_plex_category(arg)
    if fk == "tcl_root":
        return fast_portale.load_tcl_menu()
    if fk == "tcl_cat" and arg:
        return fast_portale.load_tcl_category(arg)
    if fk == "rakuten_root":
        return fast_portale.load_rakuten_menu()
    if fk == "rakuten_cat" and arg:
        return fast_portale.load_rakuten_category(arg)
    if fk == "lg_root":
        return fast_portale.load_lg_menu()
    if fk == "lg_cat" and arg:
        return fast_portale.load_lg_category(arg)
    if fk == "twitch_de":
        return fast_portale.load_twitch_streams(de_only=True)
    if fk == "twitch_top":
        return fast_portale.load_twitch_streams(de_only=False)
    if fk == "twitch_games":
        return fast_portale.load_twitch_games()
    if fk == "twitch_game" and arg:
        return fast_portale.load_twitch_streams(game_name=arg)
    if fk == "radio_top":
        return load_radio_top()
    if fk == "sub_cat" and arg:
        return load_category(arg)
    if fk and fk.startswith("rde_"):
        return fast_portale.load_radiode_folder(fk, arg)
    if fk == "radio_genre" and arg:
        return fast_portale.load_radiobrowser_by_tag(arg)
    if fk == "ard_aud":
        return fast_portale.load_ard_audiothek_shows()
    if fk == "ard_aud_cats":
        return fast_portale.load_ard_audiothek_categories()
    if fk == "ard_aud_cat" and arg:
        return fast_portale.load_ard_audiothek_category(arg)
    if fk == "ard_aud_show" and arg:
        return fast_portale.load_ard_audiothek_episodes(arg)
    if fk == "itunes_top":
        return fast_portale.load_itunes_top_podcasts(arg)
    if fk == "itunes_pod_eps" and arg:
        return fast_portale.load_podcast_rss_episodes(arg)
    if fk == "sport_fast_live":
        return fast_portale.load_fast_sport_channels()
    if fk == "sport_mvw" and isinstance(arg, dict):
        ch_f = arg.get("ch") or ""
        q_f = arg.get("q") or "Sport"
        if ch_f == "ORF":
            return load_mvw_channel("ORF", query=q_f, size=50) + load_mvw_channel("SRF", query=q_f, size=50)
        if ch_f:
            return load_mvw_channel(ch_f, query=q_f, size=80)
        return search_mediathekview(q_f, size=80)
    if fk == "yt_inline_query" and arg:
        return fast_portale.load_yt_inline_query(arg)
    if fk == "ms_sec" and arg is not None:
        return load_myspass_section(arg)
    if fk == "ms_az_letters":
        return load_myspass_az_letters()
    if fk == "ms_az_letter" and arg:
        return load_myspass_az_letter(arg)
    if fk == "ms_format" and arg:
        return load_myspass_format(arg)
    if fk == "ms_season" and isinstance(arg, dict):
        return load_myspass_season(arg)
    if fk == "ms_clips" and arg:
        return load_myspass_clips(arg)
    if item.get("nk_cat_id") is not None:
        return load_netzkino_cat(item["nk_cat_id"], cat_title=item.get("name") or "Netzkino")
    return []


def search_portal(folder_arg, query):
    if folder_arg == "ard_home":
        return search_ard(query)
    if folder_arg == "arte_home":
        return search_arte(query)
    if folder_arg == "radio":
        return search_radio_de(query)
    if folder_arg == "radio_de":
        return fast_portale.search_radiode(query)
    if folder_arg == "radio_de_pod":
        return fast_portale.search_radiode_podcasts(query)
    if folder_arg == "itunes_pod":
        return fast_portale.search_itunes_podcasts(query)
    if folder_arg == "sport_mvw":
        return search_mediathekview(query, size=80)
    if folder_arg == "yt_live_cam":
        return fast_portale.search_yt_live_cams(query)
    if folder_arg == "twitch":
        return fast_portale.search_twitch(query)
    if folder_arg == "myspass":
        return search_myspass(query)
    if hasattr(folder_arg, "startswith") and folder_arg.startswith("mvw:"):
        return load_mvw_channel(folder_arg.split(":", 1)[1], query=query, size=100)
    return search_all(query)


def search_all(query):
    """Durchsucht gleichzeitig MediathekView (ARD/ZDF/3sat/ARTE/ORF/SRF/...) & Netzkino."""
    res = []
    try:
        res.extend(search_mediathekview(query, size=60))
    except Exception:
        pass
    try:
        res.extend(search_netzkino(query))
    except Exception:
        pass
    try:
        res.extend(search_myspass(query))
    except Exception:
        pass
    return res
