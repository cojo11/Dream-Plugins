# DMC – DreamMultiMediaCenter (DreamOS OE 2.5 & OE 2.6)
### Beschreibung & Bedienungsanleitung „für Dummies“

---

## 1. Was ist DMC?

**DMC (DreamMultiMediaCenter)** ist die **Alles-in-einem-Medienzentrale** für deine Dreambox (Dreambox One, Two, DM900, DM920 usw.).  
Du installierst **nur eine einzige `.deb`-Datei** und hast alles im einheitlichen Dreambox-Design an einem Ort:

- **Mediatheken:** ARD, ZDF, 3sat, ARTE, KiKA, Phoenix, ORF & SRF (Rubriken, *Sendung verpasst*, *A–Z* & Suche)
- **Filme & Comedy:** Kostenlose Spielfilme bei **Netzkino** & ganze Shows bei **MySpass**
- **Regional & Doku:** BR, WDR, NDR, SWR, MDR, HR, **rbb**, **SR**, DW & funk
- **Gratis Live-TV (mit Live-EPG):** **Pluto TV DE** (200+ Sender), **Samsung TV Plus DE** (220+ Sender) & **Plex Free Live-TV** (International) – inkl. *Jetzt/Danach-EPG*, Restlaufzeit & Fortschrittsbalken
- **Radio & Audiothek (mit eigenem Radio-Hintergrundbild statt Schwarzbild):**
  - **Radio.de komplett wie auf der Webseite:** Suche, Top 100, Podcasts (inkl. Suche & Folgen), Live Sport (1./2./3. Bundesliga & Fanradios), Sender aus deiner Region (Standort + alle 16 Bundesländer), 170+ Musikrichtungen, 50+ Themen & Radio von A–Z
  - **ARD Audiothek** (Hörspiele, Krimis, Dokus) & **Radio-Browser**
- **YouTube (1080p Full-HD):** Suche, Rubriken, MP4-Download auf Festplatte + **Konto-Anmeldung für eigene Abos per Handy-Code ganz ohne PC**
- **Twitch (1080p60 Live):** Suche, Top Deutsch, Top Weltweit & Top-25-Spiele (direkt live ohne 30s-Werbeblock)
- **IPTV (Linea fest eingebaut):** Eigene M3U-Listen & Xtream-Server für Live-TV, Filme (VOD) & Serien inkl. EPG, RAM-Puffer, Aufnahmen & Timer
- **Movieplayer (Festplatte):** Spielt deine Filme aus `/media/hdd/movie/` ab – mit *Weiterschauen*, *Gesehen-Haken*, automatischem **Cover- & Beschreibungs-Download**, *Löschen* & *Papierkorb leeren*
- **MediaPortal-Button:** Startet ein installiertes MediaPortal direkt aus DMC *(fehlt es, erscheint nur der Hinweis: „Bitte erst das MediaPortal installieren!“)*
- **MEINS:** Deine Favoriten & *Zuletzt gesehen* auf Knopfdruck

---

## 2. Installation (in 2 Minuten erledigt)

1. Die `.deb`-Datei per FTP (z. B. FileZilla / WinSCP) auf die Dreambox in den Ordner **`/tmp`** kopieren.
2. Per Telnet/SSH (z. B. PuTTY, Benutzer `root`) diese **3 Befehle** ausführen:

```sh
dpkg -i /tmp/*.deb
apt-get update && apt-get -f install -y
systemctl restart enigma2
```
*(Zeile 2 lädt eventuell fehlende System-Pakete wie `ffmpeg` vollautomatisch vom Feed nach.)*

3. Am TV öffnen über: **MENÜ → Erweiterungen → DMC - DreamMultiMediaCenter**

---

## 3. Grundprinzip in 20 Sekunden

DMC hat immer **3 Bereiche**:
- **Links:** Kategorien *(Mediatheken, Gratis Live-TV, Radio, YouTube, Twitch, IPTV, Movieplayer …)*
- **Mitte:** Sender, Ordner & Videos der gewählten Kategorie
- **Rechts:** Poster / Senderlogo oben + Beschreibung / Live-EPG unten

Mit **Pfeil Rechts (`>`)** oder **OK** gehst du in die Mitte, mit **OK** startest du, mit **ROT** oder **EXIT** gehst du immer einen Schritt zurück, und mit **Pfeil Links (`<`)** springst du zurück auf die Kategorien links.

---

## 4. Alle Tasten der Fernbedienung

### A) Hauptübersicht (Mediatheken, Gratis Live-TV, Radio, Twitch)
- **Hoch / Runter:** Navigieren  |  **CH+ / CH− (Bouquet):** Seitenweise blättern
- **Links / Rechts (`<` / `>`):** Zwischen Kategorien (links) und Inhalt (Mitte) wechseln
- **OK:** Ordner öffnen oder Sendung / Live-TV / Radio / Podcast starten
- **INFO (links auf Kategorien):** **Kategorien ein- & ausblenden** (`OK` = an/aus, `BLAU` = alle an, `GRÜN`/`EXIT` = speichern)
- **INFO (Mitte auf Sendung):** Großes Detail- & EPG-Fenster öffnen
- **GELB:** Globale Suche über alle Mediatheken & Netzkino
- **GRÜN:** Sendung auf Festplatte (`/media/hdd/movie/`) herunterladen *(sofern verfügbar)*
- **BLAU:** Als Favorit (`*`) speichern / entfernen
- **MENÜ:** Schnellmenü (Kategorien-Filter, Suche, Direktstart YouTube / IPTV / MediaPortal)
- **ROT / EXIT:** Einen Ordner zurück bzw. DMC schließen

### B) Movieplayer (Eigene Filme unter `/media/hdd/movie/`)
- **OK:** Film starten *(fragt bei angefangenen Filmen `▶` automatisch nach „Weiterschauen“!)*
- **BLAU:** Film als *„Gesehen“ (`√`)* / *„Ungesehen“* markieren
- **MENÜ** *(oder **INFO** auf einem Film)* öffnet die **Film-Verwaltung**:
  - *Cover & Beschreibung laden* (einzeln, mit eigener Titel-Suche oder für **alle Filme** im Ordner)
  - *Film in Papierkorb verschieben* oder *endgültig löschen*
  - *Papierkorb leeren* (mit Anzeige von Dateianzahl & Speicherplatz)
  - *Ordner wechseln* (z. B. USB-Stick oder NAS)

### C) Während ein Video, Film oder Live-Sender läuft (Player)
- **OK:** Infobar ein-/ausblenden *(Live-EPG Jetzt & Danach, `+Restminuten`, Fortschrittsbalken, Auflösung)*
- **PLAY / PAUSE:** Pausieren / Fortsetzen
- **1 / 3:** 15 Sek. zurück / vor *(bei YouTube: 10 Sek.)*
- **4 / 6:** 1 Min. zurück / vor
- **7 / 9:** 5 Min. zurück / vor
- **Links / Rechts:** 15 Sek. zurück / 30 Sek. vor *(bei VOD & Filmen)*
- **AUDIO:** Tonspur wechseln  |  **GRÜN / SUBTITLE:** Untertitel ein/aus
- **INFO:** Komplette Beschreibung / EPG-Vorschau zum laufenden Programm
- **EXIT / STOP / ROT:** Beenden *(Position wird automatisch fürs Weiterschauen gespeichert!)*

### D) YouTube & Handy-Anmeldung (ohne PC!)
- **OK:** Video bis 1080p starten  |  **GELB:** YouTube-Suche (mit Suchverlauf)
- **GRÜN:** Als MP4 inkl. Poster & Beschreibung auf `/media/hdd/movie/` laden
- **BLAU:** YouTube-Favorit  |  **INFO:** Details öffnen (`ROT` = Kanal abonnieren, `GELB` = Ähnliche Videos)
- **Eigene YouTube-Abos aktivieren:**
  1. In YouTube auf **Meine Abos & Konto → Mit Handy anmelden (TV-Code)**.
  2. Am Handy im Browser **`google.com/device`** öffnen.
  3. Den Code vom TV eintippen und auf **Zulassen** tippen – fertig, deine Abos sind sofort da!

### E) IPTV-Bereich (Linea)
- **ROT:** Server & M3U-Listen verwalten *(Xtream-Login, M3U-URL oder freie Kodinerds-Liste)*
- **OK:** Live-TV, VOD-Film oder Serie starten
- **INFO (links):** IPTV-Kategorien & einzelne Sender (mit `>`) ausblenden
- **INFO (Mitte):** EPG-/Film-Details & Serien-Timer
- **GELB:** IPTV-Suche  |  **BLAU:** IPTV-Favorit
- **REC:** Live-TV aufnehmen / VOD speichern  |  **TIMER:** Aufnahme- & Timer-Manager
- **PVR / VIDEO:** Direkt zu den Aufnahmen auf der Festplatte
- **MENÜ:** IPTV-Einstellungen (RAM-Puffer in MB gegen Ruckler, Aufnahmepfad, Timer-Vor-/Nachlauf)

---

## 5. Gut zu wissen
- **DRM-Hinweis bei Einzelsendern:** Einzelne wenige Samsung-TV-Plus-Sender sind vom Anbieter Widevine-DRM-verschlüsselt. DMC erkennt sie automatisch vorab und zeigt einen Hinweis, statt dass die Box abstürzt.
- **Updatesicher:** Alle Einstellungen, Favoriten, Server & dein YouTube-Login liegen unter `/etc/enigma2/` und bleiben bei Updates erhalten.
