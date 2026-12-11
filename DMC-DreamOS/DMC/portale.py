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
    u = mc_store.u8(url).strip()
    if not u:
        return
    if u.startswith("/"):
        if os.path.isfile(u):
            cb(u, u)
        return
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
    {"id": "cat:musik", "name": "Musik", "group": "main"},
    {"id": "cat:social", "name": "Social Media", "group": "main"},
    {"id": "cat:plugins", "name": "Plugins", "group": "main"},
    {"id": "fav", "name": "Favoriten", "group": "pers"},
    {"id": "recent", "name": "Zuletzt gesehen", "group": "pers"},
]

SUB_CATEGORIES = {
    "cat:tv": [
        ("sub:med", "Mediatheken", "cat:med", "Öffentlich-rechtliche Mediatheken: ARD, ZDF, 3sat, ARTE, KiKA, Phoenix, ORF & SRF."),
        ("sub:vod", "Filme & Comedy", "cat:vod", "Kostenlose Spielfilme bei Netzkino & ganze Comedy-Shows bei MySpass."),
        ("sub:reg", "Regional / Doku", "cat:reg", "Dritte Programme & Doku: BR, WDR, NDR, SWR, MDR, HR, rbb, SR, DW & funk."),
        ("sub:fast", "Gratis Live-TV (EPG)", "cat:fast", "Über 400 kostenlose Live-TV-Sender (Pluto TV DE, Samsung TV Plus DE & Plex) mit Live-EPG."),
        ("sub:iptv", "IPTV (Linea)", "cat:iptv", "Eigene M3U-Listen & Xtream-Server für Live-TV, Filme (VOD), Serien, Aufnahmen & EPG-Timer."),
    ],
    "cat:social": [
        ("sub:yt", "YouTube (1080p)", "cat:yt", "YouTube in bis zu 1080p Full-HD inkl. Suche, Konto-Abos per Handy-Code, Playlists & MP4-Download."),
        ("sub:twitch", "Twitch (Live)", "cat:twitch", "Twitch 1080p60 Live-Streams: Suche, Top Deutsch, Top Weltweit & Top-25-Spiele."),
    ],
    "cat:plugins": [
        ("sub:movies", "Movieplayer (Festplatte)", "open_movies", "Eigene Aufnahmen & Filme von /media/hdd/movie/ abspielen, Cover & Beschreibung laden, Löschen & Papierkorb leeren."),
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
    "cat:reg": "Regional / Doku",
    "cat:fast": "Gratis Live-TV (EPG)",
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
    acct_txt = "Konto verbunden" if logged else "Nicht verbunden (per Handy-Code anmelden)"
    return [
        _menu_entry("yt", "YouTube öffnen (1080p · Suche · Abos)", "yt_action", "open_all",
                    plot="Öffnet den kompletten YouTube-Bereich in DMC (1080p H.264/AAC, Live-TV, Suche, Favoriten & MP4-Download auf HDD).",
                    cat_name="YouTube · Übersicht"),
        _menu_entry("yt", "YouTube Suche starten …", "yt_action", "open_search_now",
                    plot="Öffnet sofort die YouTube-Tastatursuche nach Videos, Kanälen, Konzerten & Live-Streams.",
                    cat_name="YouTube · Suche"),
        _menu_entry("yt", "Meine Abos & Konto (%s · %d Kanal-Abos)" % (acct_txt, sub_cnt), "yt_action", "subs",
                    plot="Deine Google-Konto-Abos (einfache Handy-Anmeldung per google.com/device ohne PC), Playlists & direkt am TV abonnierte Kanäle.",
                    cat_name="YouTube · Abos"),
        _menu_entry("yt", "Dokus & Reportagen", "yt_action", "cat:doku",
                    plot="Dokumentationen und Reportagen in Deutsch (1080p/HD).",
                    cat_name="YouTube · Dokus"),
        _menu_entry("yt", "Ganze Filme (Deutsch)", "yt_action", "cat:film",
                    plot="Spielfilme in voller Länge auf YouTube.",
                    cat_name="YouTube · Filme"),
        _menu_entry("yt", "Musik & Konzerte", "yt_action", "cat:musik",
                    plot="Live-Konzerte und Musikvideos.",
                    cat_name="YouTube · Musik"),
        _menu_entry("yt", "Sport & Highlights", "yt_action", "cat:sport",
                    plot="Sport-Highlights und Zusammenfassungen.",
                    cat_name="YouTube · Sport"),
        _menu_entry("yt", "Nachrichten & Live-TV", "yt_action", "cat:live",
                    plot="Aktuelle YouTube Live-Streams & Nachrichten.",
                    cat_name="YouTube · Live-TV"),
        _menu_entry("yt", "Comedy & Kabarett", "yt_action", "cat:comedy",
                    plot="Comedy-Programme und Kabarett.",
                    cat_name="YouTube · Comedy"),
        _menu_entry("yt", "YouTube Favoriten", "yt_action", "fav",
                    plot="Deine gespeicherten YouTube-Favoriten.",
                    cat_name="YouTube · Favoriten"),
        _menu_entry("yt", "YouTube Verlauf", "yt_action", "recent",
                    plot="Zuletzt gesehene YouTube-Videos mit Fortsetzen-Funktion.",
                    cat_name="YouTube · Verlauf"),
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
    if cat_id == "cat:musik":
        return fast_portale.load_radio_menu()

    grp = cat_id.split(":", 1)[1] if ":" in cat_id else cat_id
    if grp == "aud":
        return fast_portale.load_radio_menu()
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


def _menu_entry(portal, name, folder_kind, folder_arg=None, plot="", cat_name="", logo=""):
    if isinstance(folder_arg, dict):
        arg_id = json.dumps(folder_arg, sort_keys=True)
    else:
        arg_id = mc_store.to_unicode(folder_arg or "")
    return {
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


def _ard_teaser_to_item(t, wtitle="", portal="ard_home"):
    href = ((t.get("links") or {}).get("target") or {}).get("href") or ""
    if not href:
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
                score = 0
                if ".mp4" in u.lower():
                    score += 100
                if "1080" in q:
                    score += 50
                elif "720" in q:
                    score += 40
                elif "540" in q or "480" in q:
                    score += 20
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
        sc = 100 if st.get("mainQuality", {}).get("code") == "HD" else 50
        if "de" in (st.get("versions") or [{}])[0].get("code", "").lower():
            sc += 40
        if sc > best_sc:
            best_sc = sc
            best_u = u
    return encode_media_url(best_u)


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


# ================================================================ 5) MySpass (Comedy / Stromberg / Live-Bühne)
def load_myspass_home():
    html = http_get("https://www.myspass.de/")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html)
    if not m:
        return []
    nd = json.loads(m.group(1))
    secs = ((nd.get("props") or {}).get("pageProps") or {}).get("data") or []
    out = []
    for sec in secs:
        attr = sec.get("attributes") or {}
        stitle = (attr.get("title") or "").strip()
        items = attr.get("items") or []
        vids = []
        for it in items:
            vd = (it.get("video") or {}).get("data")
            if not vd:
                continue
            va = vd.get("attributes") or {}
            vurl = (va.get("video_url") or "").strip()
            if not vurl:
                continue
            if not vurl.startswith("http"):
                vurl = "https://1754936693.rsc.cdn77.org" + vurl
            thumb = (va.get("thumbnail_url") or va.get("teaser_image_big") or "").strip()
            if thumb and not thumb.startswith("http"):
                thumb = "https://1403103913.rsc.cdn77.org" + thumb
            fmt_name = ((((va.get("format") or {}).get("data") or {}).get("attributes") or {}).get("name") or "").strip()
            bdate = (va.get("broadcast_date") or "").strip()
            raw_plen = va.get("play_length")
            plen = _fmt_dur(raw_plen) if isinstance(raw_plen, (int, float)) else mc_store.to_unicode(raw_plen or "").strip()
            title = (va.get("title") or va.get("unique_name") or "Video").strip()
            disp = ("%s · %s" % (fmt_name, title)) if (fmt_name and fmt_name.lower() not in title.lower()) else title
            vids.append({
                "portal": "myspass",
                "id": "ms_%s" % vd.get("id", vurl),
                "name": disp,
                "url": encode_media_url(vurl),
                "logo": thumb,
                "cat_name": "MySpass · %s" % (fmt_name or stitle or "Comedy"),
                "duration": plen,
                "date": bdate,
                "plot": (va.get("teaser_text") or va.get("keywords") or fmt_name or "").strip(),
                "is_live": False,
                "is_audio": False,
            })
        if vids:
            if stitle and stitle.lower() != "hero":
                out.append({"name": "── %s ──" % stitle, "is_header": True, "portal": "myspass"})
            out.extend(vids)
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


# ================================================================ Portal Loader & Ordner-Dispatcher
def load_portal(portal_id):
    if portal_id == "fav":
        return mc_store.favorites()
    if portal_id == "recent":
        return mc_store.recent_list()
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
    if fk == "ard_aud_show" and arg:
        return fast_portale.load_ard_audiothek_episodes(arg)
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
    if folder_arg == "twitch":
        return fast_portale.search_twitch(query)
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
    return res
