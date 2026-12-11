# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import sys

PY2 = (sys.version_info[0] == 2)
CODES = ["", "de", "en", "es", "pt", "tr", "ar"]

EIGENNAMEN = {
    "de": "Deutsch",
    "en": "English",
    "es": "Español",
    "pt": "Português",
    "tr": "Türkçe",
    "ar": "العربية",
}

STRINGS = {
    "de": {
        "app_name": "Linea IPTV",
        "plugin_desc": "Schneller IPTV-Player (M3U & Xtream) mit EPG & RAM-Puffer",
        "cat_recordings": "Aufnahmen & Filme",
        "all_channels": "Alle Sender",
        "favorites": "* Favoriten",
        "recent": "• Zuletzt gesehen",
        "group_live": "LIVE-TV",
        "group_vod": "FILME (VOD)",
        "group_series": "SERIEN",
        "loading": "Lade Senderliste …",
        "epg_loading": "EPG lädt …",
        "epg_none": "Für diesen Sender liegt kein Programm vor.",
        "epg_now": "Jetzt",
        "epg_next": "Danach",
        "no_server_title": "Noch kein Server / M3U eingerichtet",
        "no_server_hint": "Drücke OK oder ROT, um eine Server-Adresse / M3U einzugeben – oder lade die freie Kodinerds-Testliste.",
        "btn_server": "Server",
        "btn_settings": "Einstellungen",
        "btn_search": "Suchen",
        "btn_fav": "* Favorit",
        "btn_watched": "√ Gesehen",
        "btn_cat_filter": "Kategorien",
        "btn_help": "Hilfe",
        "fav_added": "* Zu Favoriten hinzugefügt",
        "fav_removed": "Aus Favoriten entfernt",
        "watched_on": "√ Als gesehen markiert",
        "watched_off": "Markierung „gesehen“ entfernt",
        "search_prompt": "Sender, Film oder Serie suchen",
        "search_header": "Suche: %s (%d)",
        "search_none": "Keine Treffer für „%s“.",
        "series_loading": "Lade Folgen …",
        "series_season": "Staffel %s",
        "series_none": "Keine Folgen gefunden.",
        "series_hint": "OK = Abspielen · GELB = * Favorit · BLAU = √ Gesehen · REC / GRÜN = Download · EXIT = Zurück",
        "settings_title": "Linea IPTV – Einstellungen",
        "set_servers": "Server / M3U verwalten (%d gespeichert)",
        "set_cats": "Kategorien & Sender ein-/ausblenden",
        "set_buffer": "Stream-Puffer (RAM)",
        "set_engine": "Player-Engine",
        "eng_auto": "Auto (TS-Sync für HLS / 4097)",
        "eng_8193": "ExtePlayer3 ServiceApp (5002)",
        "eng_4097": "eServiceMP3 Standard (4097)",
        "eng_1": "Hardware DVB-TS (1:0:1)",
        "set_hls_sync": "HLS-Ton-Sync (FFmpeg -> TS)",
        "set_subs": "Untertitel standardmäßig",
        "set_autostart": "Letzten Sender beim Start spielen",
        "set_boot_autostart": "Plugin beim Systemstart automatisch starten",
        "quickzap_hint": "Hoch / Runter = Sender · BOUQUET+ / - = Bouquet · INFO = Inhalt · OK = Start · EXIT = Zu",
        "set_lang": "Sprache",
        "state_on": "Ein",
        "state_off": "Aus (Direkt)",
        "state_yes": "Ein",
        "state_no": "Aus",
        "lang_auto": "Systemsprache (%s)",
        "buf_0": "Aus (Direkt, schnellstes Zapping)",
        "buf_2": "Kurz · 2 MB (~2–3 s Vorlauf)",
        "buf_4": "Mittel · 4 MB (~5 s Vorlauf, empfohlen)",
        "buf_8": "Hoch · 8 MB (~10 s Vorlauf)",
        "buf_16": "Maximal · 16 MB (~20 s Vorlauf)",
        "srv_title": "Gespeicherte Server / M3U-Listen",
        "srv_add": "+ Neuen Server / M3U manuell hinzufügen",
        "srv_demo": "+ Freie Kodinerds-Liste hinzufügen (Demo)",
        "srv_edit": "Bearbeiten / Umbenennen",
        "srv_del": "Entfernen",
        "srv_act": "Als aktiven Server wählen",
        "srv_name": "Name (optional)",
        "srv_url": "M3U-URL oder Xtream-Server (z. B. host:port)",
        "srv_user": "Benutzername (bei Xtream, sonst leer lassen)",
        "srv_pass": "Passwort (bei Xtream, sonst leer lassen)",
        "srv_saved": "Server gespeichert und aktiviert.",
        "srv_deleted": "Server entfernt.",
        "srv_demo_added": "Kodinerds TV hinzugefügt!",
        "edit_title": "Server / M3U einrichten",
        "edit_sub": "OK = Feld eingeben · < > = Typ wechseln · GRÜN = Speichern · EXIT = Zurück",
        "edit_type": "Verbindungsart",
        "edit_type_xtream": "< Xtream Codes (Server, Benutzer, Passwort) >",
        "edit_type_m3u": "< M3U / M3U8 Playlist-URL >",
        "edit_host": "Server / Host",
        "edit_m3u": "M3U / M3U8 URL",
        "edit_user": "Benutzername",
        "edit_pass": "Passwort",
        "edit_name": "Anzeigename",
        "edit_empty": "(leer – OK zum Eingeben)",
        "edit_auto": "(automatisch)",
        "edit_save_btn": ">>> Speichern & Aktivieren (GRÜN) <<<",
        "edit_need_url": "Bitte zuerst Server / Host bzw. M3U-URL eingeben.",
        "edit_web_hint": "Handy/PC Copy&Paste: http://%s:%d im Browser öffnen · GRÜN = Speichern",
        "cat_filter_title": "Kategorien ein- / ausblenden",
        "cat_filter_sub": "OK = ein/aus · > = einzelne Sender · GRÜN = Übernehmen",
        "cat_chan_title": "Sender in „%s“ ein- / ausblenden",
        "help_title": "Bedienung – Linea IPTV (DreamOS)",
        "help_text": (
            "SPALTEN & LISTEN:\n"
            "• Hoch / Runter = Blättern · < > = Spalte wechseln · CH+/CH- = 10er-Sprung\n"
            "• OK = Sender / Film starten (oder Episoden einer Serie öffnen)\n"
            "• BLAU = * Favorit (Live-TV) bzw. √ Gesehen ein/aus (Filme & Serien)\n"
            "• GELB / TEXT = Suchen · GRÜN = Einstellungen · ROT = Server wechseln\n"
            "• INFO = Sendungs-/Filminfo (Spalte 2) bzw. Kategorien ein-/ausblenden (Spalte 1)\n"
            "• REC = Live-Sofortaufnahme bzw. VOD-Download nach Festplatte\n\n"
            "IM PLAYER:\n"
            "• OK = Infobalken ein-/ausblenden (mit Puffer-Anzeige & Uhrzeit)\n"
            "• INFO = Ausführliche EPG-/Filmbeschreibung & EPG-Timer programmieren\n"
            "• REC = Laufenden Sender sofort aufnehmen / stoppen\n"
            "• PLAY / PAUSE = Pause / Weiter · < > = -15 / +30 Sek.\n"
            "• 1/3 = ±15s · 4/6 = ±1 Min. · 7/9 = ±5 Min. · << / >> = Spulen\n"
            "• GRÜN / TEXT = Untertitel ein-/ausschalten · AUDIO = Tonspur\n"
            "• EXIT / STOP = Zurück zur Liste\n\n"
            "Hinweis: Filme und Serienfolgen werden nach 15 Sek. automatisch als √ gesehen markiert."
        ),
        "buf_label_direct": "Direkt",
        "buf_label_mb": "Puffer: %.1f / %d MB",
        "sub_on": "UT: Ein",
        "sub_off": "UT: Aus",
        "stream_err": "Stream konnte nicht gestartet werden.",
        "footer_live": "OK = Start · REC = Aufnahme · INFO = EPG/Timer · PVR = Aufnahmen · MENÜ = Einst.",
        "footer_vod": "OK = Start · REC = Download · BLAU = √ Gesehen · PVR = Aufnahmen · MENÜ = Einst.",
        "footer_series": "OK = Folgen · BLAU = * Favorit · INFO = Details · PVR = Aufnahmen · MENÜ = Einst.",
        "footer_local": "OK = Start · INFO = Poster & Inhalt · BLAU = √ Gesehen · MENÜ = Einst.",
        "footer_nav_dir": "OK = Ordner wechseln (Ebene höher) · INFO = Fehlende Poster laden · MENÜ = Einst.",
        "cat_dir_switch": "Ordner wechseln",
        "cat_dir_hint": "Aktueller Ordner: %s\n\nOK drücken um eine Ebene höher (HDD / USB / NAS) oder in einen anderen Ordner zu wechseln.",
        "folder_title": "Ordner wählen",
        "folder_hint": "OK = Öffnen / Hoch (..) · GRÜN = Diesen Ordner übernehmen · BLAU = Standard · EXIT = Abbruch",
        "folder_pick_here": "✓ Diesen Ordner übernehmen: %s",
        "folder_up": "...   (eine Ebene höher → %s)",
        "meta_menu_title": "Poster & Inhalt laden – %s",
        "meta_fetch_one": "Poster & Inhalt jetzt laden (automatisch)",
        "meta_fetch_custom": "Titel für Suche anpassen (Tastatur)...",
        "meta_fetch_all": "Für ALLE fehlenden Filme Poster & Inhalt laden",
        "meta_show_info": "Beschreibung / Details anzeigen",
        "act_rec_delete": "Aufnahme / Datei löschen",
        "rec_delete_confirm": "Datei „%s“ inkl. Poster & Info wirklich dauerhaft löschen?",
        "rec_deleted": "Gelöscht: %s",
        "rec_delete_err": "Konnte „%s“ nicht löschen.",
        "meta_prompt_title": "Filmtitel für Poster- & Inhaltssuche",
        "meta_fetching": "Suche Poster & Inhalt für „%s“ …",
        "meta_done_one": "Gespeichert für „%s“:\nPoster: %s · Inhalt: %s",
        "meta_none_found": "Kein Poster und keine Beschreibung gefunden für „%s“.\nTipp: Über „Titel anpassen“ exakten Titel suchen.",
        "meta_done_all": "%d von %d Filmen mit Poster/Inhalt ergänzt.",
        "meta_all_present": "Alle Filme im Ordner haben bereits Poster und Inhalt.",
        "err_load": "Fehler beim Laden der Liste:\n%s",
        "btn_close": "Schließen",
        "btn_save": "Übernehmen",
        "login_choose_type": "Wie möchtest du dich anmelden?",
        "login_xtream": "Xtream-Server (Host, Benutzer, Passwort)",
        "login_m3u": "M3U / M3U8 Playlist-URL eingeben",
        "vod_watched_tag": "√ Gesehen",
        "vod_unwatched_tag": "Ungesehen",
        "set_rec_mgr": "Aufnahmen, Downloads & Timer (%d aktiv / %d Timer)",
        "set_rec_dir": "Aufnahme-Ordner",
        "set_timer_pad": "Timer Vor- / Nachlauf",
        "rec_started": "● Aufnahme gestartet:\n%s",
        "rec_stopped": "Aufnahme gestoppt:\n%s",
        "rec_exists": "Aufnahme / Download läuft bereits.",
        "dl_started": "Download gestartet (%s):\n%s",
        "timer_added": "EPG-Timer programmiert:\n%s (%s)",
        "timer_removed": "EPG-Timer entfernt:\n%s",
        "timer_pick": "Sendung für EPG-Timer wählen:",
        "rec_mgr_title": "Aufnahmen, Downloads & EPG-Timer",
        "rec_mgr_hint": "OK / ROT = Stoppen bzw. Löschen · GELB = Aktualisieren · EXIT = Zurück",
        "rec_mgr_empty": "Keine aktiven Aufnahmen, Downloads oder Timer vorhanden.",
        "rec_sec_active": "AKTIV (Aufnahmen & Downloads)",
        "rec_sec_timers": "PROGRAMMIERTE EPG-TIMER",
        "rec_sec_history": "LETZTE AUFNAHMEN / DOWNLOADS",
        "rec_btn_now": "GRÜN = Sofort aufnehmen",
        "rec_btn_stop_now": "GRÜN = Aufnahme stoppen",
        "rec_btn_dl": "GRÜN = Film herunterladen",
        "rec_btn_timer": "GELB = EPG-Timer",
        "rec_btn_mgr": "BLAU = Timer-Liste",
        "series_hint": "OK = Abspielen · GELB = * Favorit · BLAU = √ Gesehen · REC / GRÜN = Download · EXIT = Zurück",
        "resume_prompt": "„%s“ wurde bei %s gestoppt.\nWo möchtest du weiterschauen?",
        "resume_from": "▶ Weiterschauen ab %s",
        "resume_start": "⏮ Von vorne beginnen",
        "resume_tag": "▶ Ab %s",
    },
    "en": {
        "app_name": "Linea IPTV",
        "plugin_desc": "Fast IPTV player (M3U & Xtream) with EPG & RAM buffer",
        "cat_recordings": "Recordings & Movies",
        "all_channels": "All Channels",
        "favorites": "* Favorites",
        "recent": "• Recently Watched",
        "group_live": "LIVE TV",
        "group_vod": "MOVIES (VOD)",
        "group_series": "SERIES",
        "loading": "Loading playlist …",
        "epg_loading": "Loading EPG …",
        "epg_none": "No program guide available for this channel.",
        "epg_now": "Now",
        "epg_next": "Next",
        "no_server_title": "No server / M3U configured yet",
        "no_server_hint": "Press OK or RED to enter a server / M3U URL — or add the free Kodinerds demo playlist.",
        "btn_server": "Server",
        "btn_settings": "Settings",
        "btn_search": "Search",
        "btn_fav": "* Favorite",
        "btn_watched": "√ Watched",
        "btn_cat_filter": "Categories",
        "btn_help": "Help",
        "fav_added": "* Added to favorites",
        "fav_removed": "Removed from favorites",
        "watched_on": "√ Marked as watched",
        "watched_off": "Watched mark removed",
        "search_prompt": "Search channels, movies or series",
        "search_header": "Search: %s (%d)",
        "search_none": "No matches for \"%s\".",
        "series_loading": "Loading episodes …",
        "series_season": "Season %s",
        "series_none": "No episodes found.",
        "series_hint": "Up/Down select · OK = play · BLUE = √ Watched toggle · EXIT = back",
        "settings_title": "Linea IPTV – Settings",
        "set_servers": "Manage servers / M3U (%d saved)",
        "set_cats": "Show / hide categories & channels",
        "set_buffer": "Stream Buffer (RAM)",
        "set_engine": "Player Engine",
        "eng_auto": "Auto (TS-Sync for HLS / 4097)",
        "eng_8193": "ExtePlayer3 ServiceApp (5002)",
        "eng_4097": "eServiceMP3 Standard (4097)",
        "eng_1": "Hardware DVB-TS (1:0:1)",
        "set_hls_sync": "HLS Audio-Sync (FFmpeg -> TS)",
        "set_subs": "Subtitles by default",
        "set_autostart": "Auto-play last channel on start",
        "set_boot_autostart": "Auto-start plugin at system boot",
        "quickzap_hint": "Up / Down = Channel · BOUQUET+ / - = Bouquet · INFO = Details · OK = Play · EXIT = Close",
        "set_lang": "Language",
        "state_on": "On",
        "state_off": "Off (Direct)",
        "state_yes": "On",
        "state_no": "Off",
        "lang_auto": "System language (%s)",
        "buf_0": "Off (Direct, fastest zapping)",
        "buf_2": "Short · 2 MB (~2–3s buffer)",
        "buf_4": "Medium · 4 MB (~5s buffer, recommended)",
        "buf_8": "High · 8 MB (~10s buffer)",
        "buf_16": "Maximum · 16 MB (~20s buffer)",
        "srv_title": "Saved Servers / M3U Playlists",
        "srv_add": "+ Add new server / M3U manually",
        "srv_demo": "+ Add free Kodinerds playlist (Demo)",
        "srv_edit": "Edit / Rename",
        "srv_del": "Remove",
        "srv_act": "Activate this server",
        "srv_name": "Name (optional)",
        "srv_url": "M3U URL or Xtream server (e.g. host:port)",
        "srv_user": "Username (for Xtream, else leave empty)",
        "srv_pass": "Password (for Xtream, else leave empty)",
        "srv_saved": "Server saved and activated.",
        "srv_deleted": "Server removed.",
        "srv_demo_added": "Kodinerds TV added!",
        "edit_title": "Configure Server / M3U",
        "edit_sub": "OK = Edit field · < > = Switch type · GREEN = Save · EXIT = Back",
        "edit_type": "Connection type",
        "edit_type_xtream": "< Xtream Codes (Host, User, Password) >",
        "edit_type_m3u": "< M3U / M3U8 Playlist URL >",
        "edit_host": "Server / Host",
        "edit_m3u": "M3U / M3U8 URL",
        "edit_user": "Username",
        "edit_pass": "Password",
        "edit_name": "Display name",
        "edit_empty": "(empty – press OK to enter)",
        "edit_auto": "(automatic)",
        "edit_save_btn": ">>> Save & Activate (GREEN) <<<",
        "edit_need_url": "Please enter a Server / Host or M3U URL first.",
        "edit_web_hint": "Phone/PC Copy&Paste: open http://%s:%d in browser · GREEN = Save",
        "cat_filter_title": "Show / Hide Categories",
        "cat_filter_sub": "OK = toggle · > = channels · GREEN = Save",
        "cat_chan_title": "Show / Hide Channels in \"%s\"",
        "help_title": "Controls – Linea IPTV (DreamOS)",
        "help_text": (
            "LISTS & COLUMNS:\n"
            "• Up / Down = Scroll · < > = Switch column · CH+/CH- = Page jump\n"
            "• OK = Start channel / movie (or open series episodes)\n"
            "• BLUE = * Favorite (Live TV) or √ Watched toggle (Movies & Series)\n"
            "• YELLOW / TEXT = Search · GREEN = Settings · RED = Switch Server\n"
            "• INFO = Show/hide categories\n\n"
            "PLAYER:\n"
            "• OK = Toggle Infobar (buffer status & clock)\n"
            "• Up / Down / CH+ CH- = Zap channels · < > = Seek (Movies/Series)\n"
            "• GREEN / TEXT = Toggle subtitles · AUDIO = Audio track\n"
            "• EXIT / STOP = Back to list\n\n"
            "Note: Movies and episodes are automatically marked √ watched after 15s."
        ),
        "buf_label_direct": "Direct",
        "buf_label_mb": "Buffer: %.1f / %d MB",
        "sub_on": "CC: On",
        "sub_off": "CC: Off",
        "stream_err": "Could not start stream.",
        "footer_live": "OK = Play · BLUE = * Fav · < > = Column · YELLOW = Search · PVR = Recordings · MENU = Settings",
        "footer_vod": "OK = Play · BLUE = √ Watched · YELLOW = Search · PVR = Recordings · MENU = Settings",
        "footer_series": "OK = Episodes · BLUE = * Favorite · INFO = Details · PVR = Recordings · MENU = Settings",
        "footer_local": "OK = Play · INFO = Fetch Poster & Plot · BLUE = √ Watched · MENU = Settings",
        "footer_nav_dir": "OK = Change folder (parent level) · INFO = Fetch missing posters · MENU = Settings",
        "cat_dir_switch": "Change folder",
        "cat_dir_hint": "Current folder: %s\n\nPress OK to browse parent folder (HDD / USB / NAS) or pick another folder.",
        "folder_title": "Select Folder",
        "folder_hint": "OK = Open / Up (..) · GREEN = Use this folder · BLUE = Default · EXIT = Cancel",
        "folder_pick_here": "✓ Use this folder: %s",
        "folder_up": "...   (up one level → %s)",
        "meta_menu_title": "Fetch Poster & Plot – %s",
        "meta_fetch_one": "Fetch Poster & Plot now (auto)",
        "meta_fetch_custom": "Edit title for search...",
        "meta_fetch_all": "Fetch Poster & Plot for ALL missing movies",
        "meta_show_info": "Show details / plot",
        "act_rec_delete": "Delete recording / file",
        "rec_delete_confirm": "Permanently delete \"%s\" including poster and info?",
        "rec_deleted": "Deleted: %s",
        "rec_delete_err": "Could not delete \"%s\".",
        "meta_prompt_title": "Movie title for poster & plot search",
        "meta_fetching": "Searching poster & plot for \"%s\" …",
        "meta_done_one": "Saved for \"%s\":\nPoster: %s · Plot: %s",
        "meta_none_found": "No poster or plot found for \"%s\".\nTip: Try editing the search title.",
        "meta_done_all": "Updated %d of %d movies with poster/plot.",
        "meta_all_present": "All movies in this folder already have poster and plot.",
        "err_load": "Failed to load playlist:\n%s",
        "btn_close": "Close",
        "btn_save": "Apply",
        "login_choose_type": "How do you want to sign in?",
        "login_xtream": "Xtream Server (host, user, password)",
        "login_m3u": "Enter M3U / M3U8 Playlist URL",
        "vod_watched_tag": "√ Watched",
        "vod_unwatched_tag": "Unwatched",
        "set_rec_mgr": "Recordings, Downloads & Timers (%d active / %d timers)",
        "set_rec_dir": "Recording folder",
        "set_timer_pad": "Timer lead / tail time",
        "rec_started": "● Recording started:\n%s",
        "rec_stopped": "Recording stopped:\n%s",
        "rec_exists": "Recording / download already active.",
        "dl_started": "Download started (%s):\n%s",
        "timer_added": "EPG timer scheduled:\n%s (%s)",
        "timer_removed": "EPG timer removed:\n%s",
        "timer_pick": "Select show for EPG timer:",
        "rec_mgr_title": "Recordings, Downloads & EPG Timers",
        "rec_mgr_hint": "OK / RED = Stop or Delete · YELLOW = Refresh · EXIT = Back",
        "rec_mgr_empty": "No active recordings, downloads or timers.",
        "rec_sec_active": "ACTIVE (Recordings & Downloads)",
        "rec_sec_timers": "SCHEDULED EPG TIMERS",
        "rec_sec_history": "RECENT RECORDINGS / DOWNLOADS",
        "rec_btn_now": "GREEN = Record Now",
        "rec_btn_stop_now": "GREEN = Stop Recording",
        "rec_btn_dl": "GREEN = Download Movie",
        "rec_btn_timer": "YELLOW = EPG Timer",
        "rec_btn_mgr": "BLUE = Timers",
        "resume_prompt": "\"%s\" was stopped at %s.\nWhere do you want to continue?",
        "resume_from": "▶ Resume from %s",
        "resume_start": "⏮ Start from beginning",
        "resume_tag": "▶ At %s",
    },
}

# Fallback-Übersetzungen für ES / PT / TR / AR (nutzen EN wo nicht explizit übersetzt)
STRINGS["es"] = dict(STRINGS["en"], **{
    "all_channels": "Todos los canales",
    "favorites": "* Favoritos",
    "recent": "• Vistos recientemente",
    "group_live": "TV EN VIVO",
    "group_vod": "PELÍCULAS",
    "group_series": "SERIES",
    "btn_settings": "Ajustes",
    "btn_search": "Buscar",
    "btn_watched": "√ Visto",
    "watched_on": "√ Marcado como visto",
    "watched_off": "Marca «visto» quitada",
    "settings_title": "Linea IPTV – Ajustes",
    "set_buffer": "Búfer de vídeo (RAM)",
    "set_subs": "Subtítulos por defecto",
    "set_lang": "Idioma",
})
STRINGS["pt"] = dict(STRINGS["en"], **{
    "all_channels": "Todos os canais",
    "favorites": "* Favoritos",
    "recent": "• Vistos recentemente",
    "group_live": "TV AO VIVO",
    "group_vod": "FILMES",
    "group_series": "SÉRIES",
    "btn_settings": "Definições",
    "btn_search": "Pesquisar",
    "btn_watched": "√ Visto",
    "watched_on": "√ Marcado como visto",
    "watched_off": "Marca «visto» removida",
    "settings_title": "Linea IPTV – Definições",
    "set_buffer": "Buffer de transmissão (RAM)",
    "set_subs": "Legendas por predefinição",
    "set_lang": "Idioma",
})
STRINGS["tr"] = dict(STRINGS["en"], **{
    "all_channels": "Tüm Kanallar",
    "favorites": "* Favoriler",
    "recent": "• Son İzlenenler",
    "group_live": "CANLI TV",
    "group_vod": "FİLMLER",
    "group_series": "DİZİLER",
    "btn_settings": "Ayarlar",
    "btn_search": "Ara",
    "btn_watched": "√ İzlendi",
    "watched_on": "√ İzlendi olarak işaretlendi",
    "watched_off": "İzlendi işareti kaldırıldı",
    "settings_title": "Linea IPTV – Ayarlar",
    "set_buffer": "Yayın Önbelleği (RAM)",
    "set_subs": "Varsayılan altyazı",
    "set_lang": "Dil",
})
STRINGS["ar"] = dict(STRINGS["en"], **{
    "all_channels": "كل القنوات",
    "favorites": "* المفضلة",
    "recent": "• شوهد مؤخراً",
    "group_live": "بث مباشر",
    "group_vod": "أفلام",
    "group_series": "مسلسلات",
    "btn_settings": "الإعدادات",
    "btn_search": "بحث",
    "btn_watched": "√ تمت المشاهدة",
    "watched_on": "√ تم التحديد كمشاهد",
    "watched_off": "تمت إزالة علامة المشاهدة",
    "settings_title": "Linea IPTV – الإعدادات",
    "set_buffer": "التخزين المؤقت للبث (RAM)",
    "set_subs": "الترجمة النصية افتراضياً",
    "set_lang": "اللغة",
})


def u8(val):
    """Konvertiert unicode sauber nach UTF-8 str für Enigma2 C++-Widgets (Py2 & Py3 sicher)."""
    if val is None:
        return ""
    if PY2:
        if isinstance(val, unicode):
            return val.encode("utf-8", "replace")
        return str(val)
    if isinstance(val, bytes):
        return val.decode("utf-8", "replace")
    return str(val)


def as_bytes(val):
    if val is None:
        return b""
    if isinstance(val, bytes):
        return val
    if PY2 and isinstance(val, unicode):
        return val.encode("utf-8", "replace")
    return str(val).encode("utf-8", "replace")


def to_unicode(val):
    if val is None:
        return ""
    if PY2:
        if isinstance(val, str):
            return val.decode("utf-8", "replace")
        return val
    return str(val)


def system_code():
    try:
        from Components.config import config
        osd = config.osd.language.value or "en_EN"
        short = osd.split("_")[0].lower()
        if short in STRINGS:
            return short
    except Exception:
        pass
    try:
        with open("/etc/enigma2/settings", "rb") as f:
            for line in f:
                s = line.decode("utf-8", "replace").strip()
                if s.startswith("config.osd.language="):
                    short = s.split("=", 1)[1].split("_")[0].lower()
                    if short in STRINGS:
                        return short
    except Exception:
        pass
    return "en"


_lang_override = ""


def set_lang(code):
    global _lang_override
    _lang_override = code or ""


def active_code():
    if _lang_override and _lang_override in STRINGS:
        return _lang_override
    return system_code()


def T(key):
    code = active_code()
    tbl = STRINGS.get(code, STRINGS["en"])
    return u8(tbl.get(key, STRINGS["en"].get(key, key)))


def TU(key):
    code = active_code()
    tbl = STRINGS.get(code, STRINGS["en"])
    return tbl.get(key, STRINGS["en"].get(key, key))
