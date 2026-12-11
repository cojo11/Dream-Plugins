# DMC – DreamMultiMediaCenter v2.5 (Anleitung & Tastenbelegung für Dummies)

**Kurz gesagt:** DMC ist **ein einzelnes Haupt-Plugin** für deine Dreambox (OE 2.5 & OE 2.6).  
Alles steckt sauber an einem Ort:
- **Mediatheken & Regional:** ARD, ZDF, 3sat, ARTE, KiKA, Phoenix, ORF, SRF, BR, WDR, NDR, SWR, MDR, HR, **rbb**, **SR**, DW, funk, Netzkino & MySpass
- **Gratis Live-TV (mit Live-EPG):** **Pluto TV (DE, 200+ Sender)**, **Samsung TV Plus (DE, 220+ Sender)** & **Plex Free Live-TV (International: UK, US, FR, ES …)** – mit **Jetzt/Danach-EPG** in der Senderliste und in der Player-Infobar *(DRM-geschützte Einzelsender werden automatisch abgefangen, kein Box-Absturz)*
- **Twitch (1080p60):** eigene Kategorie mit Suche, Top Live-Streams (Deutsch & Weltweit) und Top-25-Spielen/Kategorien *(direkter Live-Stream ohne 30s „Commercial break in progress“-Vorspann)*
- **Radio & Audiothek (inkl. Radio.de wie auf der Homepage):**
  - **Radio.de:** Suche, **Top Sender (Top 100)**, **Podcasts** (inkl. Podcast-Suche & Folgen), **Live Sport** (1./2./3. Bundesliga, Konferenz & Fanradios), **Sender aus deiner Region** (In deiner Nähe + alle 16 Bundesländer), **Musikrichtungen** (170+ Genres), **Themen** (50+ Themen) & **Radio von A–Z**
  - **Außerdem:** **ARD Audiothek** (Hörspiele, Dokus & Podcasts) + **Radio-Browser** (Charts & Genres) – alles mit eigenem Radio-Hintergrundbild
- **YouTube (1080p):** inklusive Suche, deinen Konto-Abos (ohne PC per Handy-Code), Playlists & MP4-Download auf Festplatte
- **IPTV (Linea):** Live-TV, Filme (VOD), Serien, EPG, Aufnahmen & Timer – **alles fest eingebaut** (kein separates `LineaIPTV` nötig)
- **Movieplayer:** spielt deine Aufnahmen & Filme von `/media/hdd/movie/` ab (inkl. Cover/Beschreibung laden, Löschen & Papierkorb leeren)
- **Optional:** **MediaPortal-Button**, wenn zusätzlich `dmc-mp` + `MediaPortal` installiert sind

---

## Welche Datei brauche ich? (`releases/`)

1. **`enigma2-plugin-extensions-dmc_2.5_all.deb`** → **Das Hauptpaket (nimm dieses!)**  
   Enthält alles (Mediatheken, Gratis Live-TV mit EPG, Twitch, Radio.de komplett + ARD Audiothek, YouTube 1080p, IPTV, Movieplayer, Kategorien-Filter, Papierkorb & Cover-Downloader).
2. **`enigma2-plugin-extensions-dmc-mp_1.0_all.deb`** → **Optionales Add-on für MediaPortal-Button**  
   Erfordert `DMC` (`>= 2.3`) und ein installiertes `MediaPortal` (bzw. das MediaPortal-Repo).
3. **`enigma2-plugin-extensions-dmc_2.1_ohne_yt_all.deb`** → **Backup ohne YouTube**
4. **`enigma2-plugin-extensions-dmcyt_1.6_all.deb`** → **YouTube als reines Einzelplugin (falls jemand kein DMC möchte)**

---

## Installation auf der Dreambox (3 Befehle)

`.deb`-Datei per FTP nach `/tmp/` kopieren, per SSH/Telnet verbinden:

```sh
dpkg -i /tmp/enigma2-plugin-extensions-dmc_2.5_all.deb
apt-get update && apt-get -f install -y
systemctl restart enigma2
```
*(Der zweite Befehl installiert automatisch alle fehlenden Abhängigkeiten wie `ffmpeg`, `gstreamer1.0-plugins-*` und Python-Module mit.)*

Optionales MediaPortal-Add-on danach (falls gewünscht):
```sh
dpkg -i /tmp/enigma2-plugin-extensions-dmc-mp_1.0_all.deb
apt-get -f install -y
systemctl restart enigma2
```
*(Der Punkt „MediaPortal“ erscheint nur dann in DMC, wenn MediaPortal unter `/usr/lib/enigma2/python/Plugins/Extensions/MediaPortal/` wirklich vorhanden ist.)*

---

## Alle Tastenbelegungen auf einen Blick

### 1. DMC Hauptübersicht (Mediatheken, Gratis Live-TV, Twitch, Radio, Movieplayer)
| Taste | Funktion |
| :--- | :--- |
| **Hoch / Runter** | In der Liste navigieren |
| **Links / Rechts (`<` / `>`)** | Zwischen **linker Spalte** (Kategorien) und **mittlerer Spalte** (Inhalt) wechseln |
| **Bouquet + / − (`CH+` / `CH−`)** | Seitenweise hoch / runter blättern |
| **OK** | Kategorie / Ordner / Portal öffnen oder Video / Live-TV / Radio / Podcast direkt abspielen |
| **INFO** *(auf linker Spalte)* | **Kategorien ein- / ausblenden** (wie beim IPTV!) |
| **INFO** *(auf Video / Live-Sender / Beitrag)* | **Detail-Fenster** mit vollständiger Beschreibung, Live-EPG (Jetzt / Danach / Weitere Sendungen) & Dauer öffnen |
| **INFO** *(im Movieplayer auf einem Film)* | Film-Aktionen öffnen (**Cover & Beschreibung laden**, In Papierkorb, Endgültig löschen, Papierkorb leeren) |
| **INFO** *(im Movieplayer auf `... [Ordner]`)* | Fehlende Cover & Beschreibungen für **alle Filme** im Ordner laden |
| **MENÜ** | **Optionen öffnen** *(im Movieplayer: Film in Papierkorb, Film endgültig löschen, Cover & Beschreibung laden, **Papierkorb leeren**, Ordner wechseln; sonst: Kategorien-Filter, Suche, YouTube, IPTV, MediaPortal)* |
| **GELB** | **Suche** über alle Mediatheken & Netzkino |
| **GRÜN** | Direkt-Download auf Festplatte (`/media/hdd/movie/`, sofern für VOD verfügbar) |
| **BLAU** | **Favorit** speichern/entfernen *(im Movieplayer: Film als **„Gesehen“** markieren)* |
| **ROT / EXIT** | Einen Ordner zurück bzw. DMC beenden |

---

### 2. Im Video- & Live-Player (Mediatheken, Gratis Live-TV, Twitch, Movieplayer, IPTV & YouTube)
| Taste | Funktion |
| :--- | :--- |
| **OK** | **Infobar** (Live-EPG Jetzt & Danach, Fortschrittsbalken, Restzeit `+X min`, Auflösung) ein-/ausblenden |
| **PLAY / PAUSE** | Wiedergabe pausieren / fortsetzen *(bei VOD & Aufnahmen)* |
| **Links / Rechts** *(bzw. `<</>>`)* | **15 Sek. zurück** / **30 Sek. vor** springen *(manuell ±60 Sek., bei VOD)* |
| **1 / 3** | **15 Sek. zurück / vor** *(bei YouTube: **10 Sek. zurück / vor**)* |
| **4 / 6** | **1 Min. zurück / vor** |
| **7 / 9** | **5 Min. zurück / vor** |
| **AUDIO** | Tonspur wählen |
| **GRÜN / UNTERTITEL** | Untertitel umschalten *(in Mediatheken & IPTV)* |
| **INFO** | Ausführliche Beschreibung / EPG-Vorschau zum laufenden Programm anzeigen |
| **EXIT / ROT / STOP** | Wiedergabe beenden *(bei VOD/Filmen wird die Position automatisch für „Weiterschauen“ gemerkt)* |

---

### 3. Im YouTube-Bereich
| Taste | Funktion |
| :--- | :--- |
| **OK** | Video abspielen / Kategorie bzw. Suche öffnen / Konto verbinden |
| **GELB** | **YouTube durchsuchen** (mit gespeichertem Suchverlauf) |
| **GRÜN** | Video als **MP4 (1080p) inkl. Poster & Beschreibung auf HDD** (`/media/hdd/movie/`) speichern |
| **BLAU** | Zu **YouTube-Favoriten** hinzufügen / entfernen |
| **INFO** | Detail-Fenster öffnen → dort: **ROT = Kanal direkt abonnieren**, **GELB = Ähnliche Videos**, **GRÜN = MP4 laden**, **BLAU = Favorit** |
| **ROT / EXIT** | Ordner hoch / zurück zu DMC |

#### YouTube-Konto anmelden (ganz ohne PC!)
1. In DMC auf **YouTube → Meine Abos & Konto → Mit Handy anmelden (einfacher TV-Code)**.
2. Auf dem **Handy** im Browser **`google.com/device`** öffnen, den am TV gezeigten Code eintippen und **„Zulassen“** drücken.
3. Kurz warten — deine abonnierten Kanäle, „Später ansehen“ und Playlists erscheinen automatisch.

---

### 4. Im IPTV-Bereich (Linea)
| Taste | Funktion |
| :--- | :--- |
| **OK** | Sender / Film / Serie starten *(in Server-Verwaltung: Server wählen)* |
| **INFO** *(linke Spalte)* | **IPTV-Kategorien & Sender ein-/ausblenden** |
| **INFO** *(mittlere Spalte)* | Sendungs- / EPG- / VOD-Details öffnen |
| **GELB** | IPTV-Suche |
| **BLAU** | Sender / VOD / Serie zu IPTV-Favoriten hinzufügen |
| **REC** | Aufnahme starten / VOD-Download auf HDD |
| **PVR** | **Aufnahmen & Filme** auf der Festplatte öffnen |
| **MENÜ** | **IPTV-Einstellungen** (RAM-Puffer, Aufnahmepfad, Boot-Start usw.) |
| **ROT** | **Server / M3U-Listen** verwalten |
| **TIMER** | Aufnahme- & Timer-Manager |

---

### 5. Im Fenster „Kategorien ein- / ausblenden“
| Taste | Funktion |
| :--- | :--- |
| **OK** | Kategorie an (`√`) oder aus (`x`) schalten |
| **BLAU** *(oder GELB)* | **Alle Kategorien** wieder einblenden |
| **GRÜN / EXIT** | Auswahl **speichern** und zurück |
| **ROT** | Änderungen **verwerfen** |
