# DMC – DreamMultiMediaCenter v3.1 · Open-Edition (OpenATV 7.5 / 8.0 / 8.1)
### Beschreibung & Bedienungsanleitung „für Dummies“ (`.ipk`)

---

## 1. Was ist DMC (Open-Edition)?

**DMC (DreamMultiMediaCenter)** ist die **Alles-in-einem-Medienzentrale** für Enigma2-Receiver mit **OpenATV 7.5, 8.0 und 8.1** (alle Architekturen: ARM64, ARM, MIPS – Python 3).  
Du installierst **nur eine einzige `.ipk`-Datei** und hast alles sauber geordnet in **4 Hauptkategorien** an einem Ort:

1. **TV:**
   - **Mediatheken:** ARD, ZDF, 3sat, ARTE, KiKA, Phoenix, ORF & SRF (Rubriken, *Sendung verpasst*, *A–Z* & Suche)
   - **Filme & Comedy:** Kostenlose Spielfilme bei **Netzkino** & ganze Shows bei **MySpass**
   - **Regional / Doku:** BR, WDR, NDR, SWR, MDR, HR, **rbb**, **SR**, DW & funk
   - **Gratis Live-TV (EPG):** **Pluto TV DE** (200+ Sender), **Samsung TV Plus DE** (220+ Sender) & **Plex Free Live-TV** (International) – mit *Jetzt/Danach-EPG*, Restlaufzeit & Fortschrittsbalken
   - **IPTV (Linea fest eingebaut):** Eigene M3U-Listen & Xtream-Server für Live-TV, Filme (VOD) & Serien inkl. EPG, RAM-Puffer, ExtePlayer3/GStreamer-Unterstützung, Aufnahmen & Timer
2. **Musik (mit eigenem 1080p Hamburger-Hafen-Hintergrundbild statt Schwarzbild):**
   - **Radio.de komplett wie auf der Webseite:** Suche, Top 100, Podcasts (inkl. Suche & Folgen), Live Sport (1./2./3. Bundesliga & Fanradios), Sender aus deiner Region (Standort + alle 16 Bundesländer), 170+ Musikrichtungen, 50+ Themen & Radio von A–Z
   - **ARD Audiothek** (Hörspiele, Krimis, Dokus) & **Radio-Browser**
3. **Social Media:**
   - **YouTube (1080p Full-HD):** Suche, Rubriken, MP4-Download auf Festplatte + **Konto-Anmeldung für eigene Abos per Handy-Code ganz ohne PC**
   - **Twitch (1080p60 Live):** Suche, Top Deutsch, Top Weltweit & Top-25-Spiele (direkt live ohne 30s-Werbeblock)
4. **Plugins:**
   - **Movieplayer (Festplatte):** Spielt deine Filme aus `/media/hdd/movie/` ab – mit *Weiterschauen*, *Gesehen-Haken*, automatischem **Cover- & Beschreibungs-Download**, *Löschen* & *Papierkorb leeren*
   - **E2iPlayer:** Startet einen installierten **E2iPlayer** direkt aus DMC *(fehlt er, erscheint ein kurzer Hinweis zur Feed-Installation)*
5. **MEINS:** Deine **Favoriten** & **Zuletzt gesehen** auf Knopfdruck

---

## 2. Installation unter OpenATV 7.5 / 8.0 / 8.1

1. Die `.ipk`-Datei per FTP (z. B. FileZilla / WinSCP) auf die Box in den Ordner **`/tmp`** kopieren.
2. Per Telnet/SSH (z. B. PuTTY, Benutzer `root`) ausführen:

```sh
opkg update
opkg install --force-reinstall /tmp/*.ipk
init 4 && sleep 2 && init 3
```

3. Am TV öffnen über: **MENÜ → Erweiterungen → DMC - DreamMultiMediaCenter v3.1** *(oder direkt über die **BLAU**-Taste)*.
4. Künftige Updates bequem direkt am TV über **MENÜ → Autoupdate (Ja / Nein / Manuell)** von GitHub laden!

---

## 3. Alle Tasten der Fernbedienung

### A) Hauptübersicht (TV, Musik, Social Media, Plugins)
- **Hoch / Runter:** Navigieren  |  **CH+ / CH− (Bouquet):** Seitenweise blättern
- **Links / Rechts (`<` / `>`):** Zwischen Kategorien (links) und Inhalt (Mitte) wechseln
- **OK:** Bereich / Ordner öffnen oder Sendung / Live-TV / Radio / Podcast starten
- **MENÜ:** **DMC-Einstellungen** öffnen *(1-Klick Online-Update / Autoupdate: Ja, Nein oder Manuell, Autostart beim Enigma2-Start, Start-Kategorie, BLAU-Menü, Kategorien-Filter, Aufnahmepfad, IPTV-Server, ExtePlayer3/GStreamer, RAM-Puffer, Timer-Manager, `/tmp`-Cache leeren)*
- **INFO (links auf Kategorien):** **Hauptkategorien & einzelne Unterbereiche ein-/ausblenden** (`OK` = an/aus, `BLAU` = alle an, `GRÜN`/`EXIT` = speichern)
- **INFO (Mitte auf Sendung):** Großes Detail- & Live-EPG-Fenster öffnen
- **GELB:** Globale Suche über alle Mediatheken & Netzkino
- **GRÜN:** Sendung auf Festplatte (`/media/hdd/movie/`) herunterladen *(sofern verfügbar)*
- **BLAU:** Als Favorit (`*`) speichern / entfernen
- **ROT / EXIT:** Einen Ordner zurück bzw. DMC schließen

### B) Movieplayer (`Plugins → Movieplayer`)
- **OK:** Film starten *(fragt bei angefangenen Filmen `▶` automatisch nach „Weiterschauen“!)*
- **BLAU:** Film als *„Gesehen“ (`√`)* / *„Ungesehen“* markieren
- **INFO** *(auf einem Film – oder über **MENÜ → Movieplayer**)* öffnet die **Film-Verwaltung**: Cover & Beschreibung laden, Papierkorb, endgültig löschen & Ordner wechseln.

### C) Während ein Video, Film oder Live-Sender läuft (Player)
- **OK:** Infobar ein-/ausblenden *(Live-EPG Jetzt & Danach, `+Restminuten`, Fortschrittsbalken, Auflösung)*
- **GELB:** Player-Engine live wechseln *(zusätzlich zur vollautomatischen 2-Stufen-Stream- & Format-Erkennung)*
- **PLAY / PAUSE:** Pausieren / Fortsetzen
- **1 / 3:** 15 Sek. zurück / vor *(bei YouTube: 10 Sek.)*  |  **4 / 6:** ±1 Min.  |  **7 / 9:** ±5 Min.
- **AUDIO:** Tonspur wechseln  |  **GRÜN / SUBTITLE:** Untertitel ein/aus  |  **INFO:** Programmbeschreibung
- **EXIT / STOP / ROT:** Beenden *(Position wird automatisch fürs Weiterschauen gespeichert!)*

### D) YouTube & Handy-Anmeldung (`Social Media → YouTube`)
- **GRÜN:** Als MP4 inkl. Poster & Beschreibung auf `/media/hdd/movie/` laden
- **Eigene YouTube-Abos ohne PC aktivieren:** In YouTube auf **Meine Abos & Konto → Mit Handy anmelden (TV-Code)**, am Handy **`google.com/device`** öffnen, Code eintippen & bestätigen!

---

## 4. Gut zu wissen
- **Flash-Speicher-schonend:** Sämtliche EPG-Caches (Gzip-komprimiert) sowie alle Vorschaubilder & Senderlogos liegen komplett in `/tmp` (RAM) – 0 MB Flash-Müll.
- **Settings-Backup-kompatibel:** Deine Einstellungen, Favoriten, IPTV-Server & dein YouTube-Login liegen unter `/etc/enigma2/{dmc,dmc_yt,lineaiptv}` und bleiben bei Updates & OpenATV-Settings-Backups erhalten.

---

## Urheberrecht, Lizenz & Support
- **Ersteller:** `cojo_jr` (sämtliche und alleinigen Rechte liegen ausschließlich bei `cojo_jr`)
- **Lizenz:** Kostenlose private Nutzung. **Jegliche Veränderung, Modifikation, Weiterentwicklung oder Wiederveröffentlichung ist NUR mit ausdrücklicher vorheriger Genehmigung von `cojo_jr` gestattet!**
- **Offizieller Support:** Ausschließlich im BoxPirates-Board unter **https://www.boxpirates.to**
