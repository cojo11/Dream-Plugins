# DMC – DreamMultiMediaCenter (Anleitung & Tastenbelegung für Dummies)

**Kurz gesagt:** DMC ist **ein einzelnes Haupt-Plugin** für deine Dreambox (OE 2.5 & OE 2.6).  
Alles steckt sauber an einem Ort:
- **Mediatheken:** ARD, ZDF, 3sat, ARTE, KiKA, Phoenix, ORF, SRF, BR, WDR, NDR, SWR, MDR, HR, DW, funk, Netzkino & MySpass
- **YouTube (1080p):** inklusive Suche, deinen Konto-Abos (ohne PC per Handy-Code), Playlists & MP4-Download auf Festplatte
- **Webradio:** deutsche Radiosender (mit eigenem Radio-Hintergrund)
- **IPTV (Linea):** Live-TV, Filme (VOD), Serien, EPG, Aufnahmen & Timer – **alles fest eingebaut** (kein separates `LineaIPTV` nötig)
- **Movieplayer:** spielt deine Aufnahmen & Filme von `/media/hdd/movie/` ab (inkl. Cover/Beschreibung laden, Löschen & Papierkorb leeren)
- **Optional:** **MediaPortal-Button**, wenn zusätzlich `dmc-mp` + `MediaPortal` installiert sind

---

## Welche Datei brauche ich? (`releases/`)

1. **`enigma2-plugin-extensions-dmc_2.4_all.deb`** → **Das Hauptpaket (nimm dieses!)**  
   Enthält alles (Mediatheken, Radio, YouTube 1080p, IPTV, Movieplayer, Kategorien-Filter, Papierkorb & Cover-Downloader).
2. **`enigma2-plugin-extensions-dmc-mp_1.0_all.deb`** → **Optionales Add-on für MediaPortal-Button**  
   Erfordert `DMC` (`>= 2.3`) und ein installiertes `MediaPortal` (bzw. das MediaPortal-Repo).
3. **`enigma2-plugin-extensions-dmc_2.1_ohne_yt_all.deb`** → **Backup ohne YouTube**
4. **`enigma2-plugin-extensions-dmcyt_1.6_all.deb`** → **YouTube als reines Einzelplugin (falls jemand kein DMC möchte)**

---

## Installation auf der Dreambox (3 Befehle)

`.deb`-Datei per FTP nach `/tmp/` kopieren, per SSH/Telnet verbinden:

```sh
dpkg -i /tmp/enigma2-plugin-extensions-dmc_2.4_all.deb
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

### 1. DMC Hauptübersicht (Mediatheken, Radio, Movieplayer & Startmenü)
| Taste | Funktion |
| :--- | :--- |
| **Hoch / Runter** | In der Liste navigieren |
| **Links / Rechts (`<` / `>`)** | Zwischen **linker Spalte** (Kategorien) und **mittlerer Spalte** (Inhalt) wechseln |
| **Bouquet + / − (`CH+` / `CH−`)** | Seitenweise hoch / runter blättern |
| **OK** | Kategorie / Ordner / Portal öffnen oder Video / Radio direkt abspielen |
| **INFO** *(auf linker Spalte)* | **Kategorien ein- / ausblenden** (wie beim IPTV!) |
| **INFO** *(auf Video / Beitrag)* | **Detail-Fenster** mit vollständiger Beschreibung, Dauer & Bewertung öffnen |
| **INFO** *(im Movieplayer auf einem Film)* | Film-Aktionen öffnen (**Cover & Beschreibung laden**, In Papierkorb, Endgültig löschen, Papierkorb leeren) |
| **INFO** *(im Movieplayer auf `... [Ordner]`)* | Fehlende Cover & Beschreibungen für **alle Filme** im Ordner laden |
| **MENÜ** | **Optionen öffnen** *(im Movieplayer: Film in Papierkorb, Film endgültig löschen, Cover & Beschreibung laden, **Papierkorb leeren**, Ordner wechseln; sonst: Kategorien-Filter, Suche, YouTube, IPTV, MediaPortal)* |
| **GELB** | **Suche** über alle Mediatheken & Netzkino |
| **GRÜN** | MP4-Download auf Festplatte (`/media/hdd/movie/`) |
| **BLAU** | **Favorit** speichern/entfernen *(im Movieplayer: Film als **„Gesehen“** markieren)* |
| **ROT / EXIT** | Einen Ordner zurück bzw. DMC beenden |

---

### 2. Im Video-Player (Mediatheken, Movieplayer, IPTV & YouTube)
| Taste | Funktion |
| :--- | :--- |
| **OK** | **Infobar** (Laufzeit, Auflösung, Restzeit, Fortschritt) ein-/ausblenden |
| **PLAY / PAUSE** | Wiedergabe pausieren / fortsetzen |
| **Links / Rechts** *(bzw. `<</>>`)* | **15 Sek. zurück** / **30 Sek. vor** springen *(manuell ±60 Sek.)* |
| **1 / 3** | **15 Sek. zurück / vor** *(bei YouTube: **10 Sek. zurück / vor**)* |
| **4 / 6** | **1 Min. zurück / vor** |
| **7 / 9** | **5 Min. zurück / vor** |
| **AUDIO** | Tonspur wählen |
| **GRÜN / UNTERTITEL** | Untertitel umschalten *(in Mediatheken & IPTV)* |
| **INFO** | Ausführliche Beschreibung zum laufenden Video / Film anzeigen |
| **EXIT / ROT / STOP** | Wiedergabe beenden (Fortschritt wird automatisch für *„Weiterschauen“* gemerkt) |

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
