# DMC – DreamMultiMediaCenter v2.5
### Beschreibung & Bedienungsanleitung „für Dummies“ (DreamOS OE 2.5 & OE 2.6)

---

## 1. Was ist DMC überhaupt?

**DMC (DreamMultiMediaCenter)** ist die **Alles-in-einem-Medienzentrale** für deine Dreambox (DreamOS OE 2.5 & OE 2.6, z. B. Dreambox One, Two, DM900, DM920).  
Statt zehn verschiedene Einzel-Plugins zu suchen, die halb kaputt sind oder ruckeln, installierst du **nur eine einzige Datei** (`enigma2-plugin-extensions-dmc_2.5_all.deb`) – und hast alles im einheitlichen Dreambox-Design unter einem Dach:

1. **Mediatheken:** ARD, ZDF, 3sat, ARTE, KiKA, Phoenix, ORF & SRF (inkl. Rubriken, *Sendung verpasst*, *A–Z* & übergreifender Suche).
2. **Filme & Comedy:** Kostenlose Spielfilme über **Netzkino** & ganze Shows über **MySpass**.
3. **Regional & Doku:** BR, WDR, NDR, SWR, MDR, HR, **rbb**, **SR**, Deutsche Welle (DW) & funk.
4. **Gratis Live-TV (mit echtem EPG):**
   - **Pluto TV (Deutschland):** über 200 kostenlose Live-Sender nach Kategorien sortiert
   - **Samsung TV Plus (Deutschland):** über 220 kostenlose deutsche Live-Sender
   - **Plex Free Live-TV (International):** kostenlose Kanäle aus UK, USA, Frankreich, Spanien u. v. m.
   - *Alle mit Live-Programmführer („Jetzt“ & „Danach“, Restlaufzeit und Fortschrittsbalken)!*
5. **Radio & Audiothek (mit eigenem Radio-Hintergrundbild statt schwarzem TV-Bild):**
   - **Radio.de komplett wie auf der Webseite:** *Suche*, *Top Sender (Top 100)*, *Podcasts* (inkl. Podcast-Suche & Folgen), *Live Sport* (1./2./3. Bundesliga, Konferenz & Fanradios), *Sender aus deiner Region* (In deiner Nähe + alle 16 Bundesländer), *Musikrichtungen* (über 170 Genres), *Themen* (über 50 Themen) & *Radio von A–Z*.
   - **Zusätzlich:** **ARD Audiothek** (Hörspiele, Krimis, Dokus) & **Radio-Browser** (Webradio-Charts & Genres).
6. **YouTube (stabil in 1080p Full-HD):** Suche, Kategorien, **eigene Konto-Abos ganz ohne PC per Handy-Code**, Playlists & direkter MP4-Download auf die Festplatte.
7. **Twitch (1080p60 Live-Streams):** Eigene Kategorie mit Kanal-Suche, *Top Live-Streams Deutsch*, *Top Weltweit* und *Top-25-Spielen* – direkt der echte Live-Stream ohne 30-Sekunden-Werbeblock.
8. **IPTV (Linea komplett eingebaut):** Eigene M3U-Listen oder Xtream-Codes-Server für Live-TV, Filme (VOD) & Serien – inklusive EPG, RAM-Puffer gegen Ruckler, Aufnahmen & Timer. *(Du musst kein extra LineaIPTV-Plugin installieren!)*
9. **Movieplayer (Festplatte):** Spielt deine eigenen Aufnahmen und Filme von `/media/hdd/movie/` (oder jedem anderen Ordner) ab – inklusive *Weiterschauen*, *Gesehen-Haken*, **automatischem Nachladen von Film-Cover & Beschreibung**, *Löschen* und *Papierkorb leeren*.
10. **MediaPortal-Button:** Startet ein installiertes MediaPortal direkt aus DMC heraus *(ist kein MediaPortal installiert, erscheint einfach ein freundlicher Hinweis: „Bitte erst das MediaPortal installieren!“)*.
11. **MEINS (Favoriten & Zuletzt gesehen):** Deine gespeicherten Lieblingssender/-videos und dein Verlauf auf Knopfdruck.

---

## 2. Installation Schritt für Schritt (in 2 Minuten erledigt)

Du brauchst **nur diese eine Datei** aus dem Ordner `releases/`:
> **`enigma2-plugin-extensions-dmc_2.5_all.deb`**

### Schritt 1: Datei auf die Dreambox kopieren
Verbinde dich mit einem FTP-Programm (z. B. *FileZilla* oder *WinSCP*) mit deiner Dreambox (Benutzer: `root`) und schiebe die Datei **`enigma2-plugin-extensions-dmc_2.5_all.deb`** in den Ordner **`/tmp`**.

### Schritt 2: Drei Befehle ausführen
Öffne *PuTTY* (oder die Windows-Eingabeaufforderung per `ssh root@IP-DEINER-BOX`), kopiere diese **3 Zeilen** nacheinander hinein und drücke jeweils **Enter**:

```sh
dpkg -i /tmp/enigma2-plugin-extensions-dmc_2.5_all.deb
apt-get update && apt-get -f install -y
systemctl restart enigma2
```

> **Warum ist die 2. Zeile wichtig?**  
> Falls auf deinem Image noch System-Bausteine wie `ffmpeg` oder GStreamer-HLS-Pakete fehlen, lädt `apt-get -f install -y` sie vollautomatisch vom Feed nach. Danach startet die Oberfläche neu.

### Schritt 3: DMC öffnen
Drücke auf der Fernbedienung **MENÜ → Erweiterungen** *(oder die **BLAU**-Taste je nach Image)* → wähle **DMC - DreamMultiMediaCenter**.

---

## 3. Das Grundprinzip in 30 Sekunden verstanden

DMC ist immer übersichtlich in **3 Bereiche** aufgeteilt:

| Links (Spalte 1) | Mitte (Spalte 2) | Rechts (Vorschau) |
| :--- | :--- | :--- |
| **Kategorien** *(Mediatheken, Gratis Live-TV, Radio, YouTube, Twitch, IPTV, Movieplayer …)* | **Inhalt** *(Sender, Rubriken, Ordner, Filme, Streams)* | **Poster / Senderlogo** oben + **Beschreibung / Live-EPG** unten |

- Mit **Hoch / Runter** wählst du links eine Kategorie aus – die Mitte lädt sofort passend dazu.
- Mit **Pfeil Rechts (`>`)** oder **OK** springst du rüber in die mittlere Liste.
- Mit **OK** öffnest du einen Ordner (`▸`) oder startest direkt den Stream / Film.
- Mit **ROT** oder **EXIT** gehst du immer genau **einen Schritt zurück** (bzw. ganz raus aus DMC).
- Mit **Pfeil Links (`<`)** springst du aus der Mitte jederzeit schnell zurück auf die linke Kategorienspalte.

---

## 4. Alle Tasten der Fernbedienung erklärt

### A) In der DMC-Hauptübersicht (Mediatheken, Gratis Live-TV, Radio, Twitch)
| Taste | Was passiert? |
| :--- | :--- |
| **Hoch / Runter** | Einen Eintrag hoch oder runter gehen |
| **Links / Rechts (`<` / `>`)** | Zwischen **linker Spalte** (Kategorien) und **mittlerer Spalte** (Inhalt) wechseln |
| **Bouquet + / − (`CH+` / `CH−`)** | Ganze Seite nach oben / unten blättern (ideal bei langen Senderlisten!) |
| **OK** | Ordner öffnen **oder** Sendung / Live-TV / Radio / Podcast abspielen |
| **INFO** *(wenn du **links** auf den Kategorien stehst)* | **Kategorien ein- und ausblenden!** *(Alles, was du nicht brauchst, einfach mit OK abhaken)* |
| **INFO** *(wenn du **in der Mitte** auf einer Sendung stehst)* | Großes **Info-Fenster** mit kompletter Beschreibung, Laufzeit und Live-EPG-Vorschau öffnen |
| **GELB** | **Globale Suche** über alle Mediatheken & Netzkino gleichzeitig |
| **GRÜN** | Sendung als Videodatei auf deine Festplatte (`/media/hdd/movie/`) herunterladen *(erscheint unten grün, sobald ein direkter Download verfügbar ist)* |
| **BLAU** | Sendung oder Radiosender zu deinen **Favoriten** (`*`) hinzufügen / wieder entfernen |
| **MENÜ** | **Schnellmenü** öffnen (Kategorien-Filter, Suche, Direktstart für YouTube / IPTV / MediaPortal) |
| **ROT** oder **EXIT** | Einen Ordner zurückgehen (bzw. auf oberster Ebene DMC schließen) |

---

### B) Kategorien ausblenden („Aufräumen nach deinem Geschmack“)
Du nutzt kein Twitch, kein MediaPortal oder kein Plex? Kein Problem:
1. Gehe mit **Pfeil Links (`<`)** in die **linke Spalte**.
2. Drücke die Taste **INFO** *(alternativ **MENÜ → Kategorien ein- / ausblenden**)*.
3. Mit **OK** schaltest du Kategorien an (**`√`** = sichtbar) oder aus (**`x`** = versteckt).
4. Mit **BLAU** kannst du jederzeit wieder **alle Kategorien einblenden**.
5. Mit **GRÜN** oder **EXIT** wird gespeichert – mit **ROT** brichst du ohne Änderung ab.

---

### C) Im Movieplayer (Eigene Filme & Aufnahmen von der Festplatte)
Wähle links **Movieplayer**, um deine Filme aus `/media/hdd/movie/` zu sehen:

| Taste / Symbol | Bedeutung |
| :--- | :--- |
| **`▶ 12:34 · Filmname`** | Du hast den Film schon angefangen – beim Start fragt DMC automatisch, ob du dort **weiterschauen** willst |
| **`√ Filmname`** | Diesen Film hast du bereits komplett **gesehen** |
| **OK** | Film abspielen *(oder auf `▸ ... [Ordner wählen]` einen anderen Ordner / USB / NAS auswählen)* |
| **BLAU** | Film manuell als **„Gesehen“ (`√`)** / **„Ungesehen“** markieren |
| **MENÜ** *(oder **INFO** auf einem Film)* | Öffnet das **Film-Menü** mit allen Aufräum- und Cover-Funktionen: |
| ↳ *Cover & Beschreibung laden* | Lädt automatisch das passende **Filmposter + deutsche Filmbeschreibung** herunter |
| ↳ *Cover mit Titel-Suche laden* | Falls der Dateiname komisch heißt: Filmtitel selbst eintippen und Poster laden |
| ↳ *Fehlende Cover (alle) laden* | Lädt in einem Rutsch Poster & Texte für **alle Filme** im Ordner nach *(geht auch mit **INFO** auf der obersten Ordner-Zeile)* |
| ↳ *In Papierkorb verschieben* | Verschiebt den Film sicher in den Papierkorb (`.trash`), noch nichts ist verloren |
| ↳ *Film endgültig löschen* | Löscht den Film sofort komplett von der Festplatte |
| ↳ *Papierkorb leeren* | Zeigt genau an, wie viele Dateien/GB im Papierkorb liegen, und gibt den Speicherplatz frei |

---

### D) Während ein Video, Film oder Live-Sender läuft (Im Player)
| Taste | Was passiert? |
| :--- | :--- |
| **OK** | **Infobar** unten ein- oder ausblenden *(zeigt Titel, Live-EPG Jetzt & Danach, Restminuten `+X min`, Fortschrittsbalken, Auflösung & Uhrzeit)* |
| **PLAY / PAUSE** | Film / Mediathek-Video pausieren und weiterlaufen lassen |
| **1** / **3** | Kurz springen: **15 Sek. zurück** / **15 Sek. vor** *(bei YouTube: **10 Sek.**)* |
| **4** / **6** | Mittel springen: **1 Minute zurück** / **1 Minute vor** |
| **7** / **9** | Weit springen: **5 Minuten zurück** / **5 Minuten vor** |
| **Pfeil Links / Rechts** | **15 Sek. zurück** / **30 Sek. vor** *(nur bei Filmen/Mediatheken, nicht bei Live-TV)* |
| **AUDIO** | Andere Tonspur auswählen *(z. B. Deutsch / Originalton)* |
| **GRÜN** oder **SUBTITLE** | Untertitel ein- / ausschalten *(sofern vom Sender mitgesendet)* |
| **INFO** | Großes Beschreibungs- bzw. EPG-Fenster zum laufenden Programm öffnen |
| **EXIT**, **STOP** oder **ROT** | Wiedergabe beenden *(bei Filmen & Serien merkt sich DMC automatisch die Sekunde fürs Weiterschauen!)* |

---

### E) YouTube – Bedienung & Handy-Anmeldung (ganz ohne PC!)
Wenn du links auf **YouTube** gehst und den Bereich öffnest:

| Taste | Funktion in YouTube |
| :--- | :--- |
| **OK** | Video in bis zu **1080p Full-HD** starten |
| **GELB** | **YouTube-Suche** öffnen *(deine letzten Suchbegriffe werden praktisch gemerkt!)* |
| **GRÜN** | Video als **MP4-Datei inkl. Vorschaubild & Beschreibung** direkt auf `/media/hdd/movie/` herunterladen *(erscheint danach automatisch im Movieplayer!)* |
| **BLAU** | Video zu deinen **YouTube-Favoriten** hinzufügen |
| **INFO** | Detail-Ansicht öffnen → dort kannst du mit **ROT den Kanal abonnieren**, mit **GELB ähnliche Videos** zeigen und mit **GRÜN herunterladen** |

#### So holst du deine eigenen YouTube-Abos auf die Box (ohne PC):
1. Öffne in YouTube links **`Meine Abos & Konto`** → klicke auf **`Mit Handy anmelden (einfacher TV-Code)`**.
2. Auf dem Fernseher erscheint ein großer Buchstaben-Code (z. B. `ABCD-EFGH`).
3. Nimm dein **Handy**, öffne den Browser und gehe auf: **`google.com/device`**
4. Tippe den Code vom Fernseher ab und tippe auf **Zulassen**.
5. Fertig! Nach wenigen Sekunden schließt sich das Fenster am TV von allein und alle deine abonnierten Kanäle und Playlists sind da.

---

### F) IPTV-Bereich (Linea – eigene Server & M3U-Listen)
Wähle in DMC links **IPTV**, um deine eigenen IPTV-Listen zu nutzen:

| Taste | Funktion im IPTV |
| :--- | :--- |
| **ROT** | **Server & M3U-Listen verwalten** *(neuen Xtream-Server mit URL/User/Passwort anlegen, M3U-Link eintragen oder die kostenlose Kodinerds-TV-Liste per Klick laden)* |
| **OK** | Live-Sender, VOD-Film oder Serienfolge abspielen *(im Vollbild-Live-TV kannst du mit Hoch/Runter/OK direkt die Senderliste aufrufen)* |
| **INFO** *(linke Spalte)* | **IPTV-Kategorien & einzelne Sender ausblenden** *(mit `>` in eine Kategorie gehen, um einzelne Sender auszublenden)* |
| **INFO** *(mittlere Spalte)* | Ausführliche Sendungs- / Film-Details & Serien-Timer öffnen |
| **GELB** | Suche im gesamten IPTV-Katalog (Live, Filme oder Serien) |
| **BLAU** | Sender, Film oder Serie als IPTV-Favorit speichern |
| **REC (Aufnahmetaste)** | Laufenden Live-Sender **aufnehmen** bzw. VOD-Film auf Festplatte speichern |
| **TIMER** | **Aufnahme- & Timer-Manager** öffnen (laufende Aufnahmen & geplante Timer einsehen/stoppen) |
| **PVR** *(oder VIDEO-Taste)* | Direkt zu deinen **Aufnahmen & Filmen** auf der Festplatte springen |
| **MENÜ** | **IPTV-Einstellungen** (RAM-Puffer in MB gegen Ruckler einstellen, Aufnahmeordner ändern, Vor-/Nachlaufzeit für Timer) |

---

## 5. Häufige Fragen & Tipps („Gut zu wissen“)

- **Warum kommt bei manchen einzelnen Samsung-TV-Plus-Sendern (z. B. *Alarm für Cobra 11*) eine Meldung wegen „DRM“?**  
  Fast alle der über 220 Samsung-Sender laufen frei. Nur ganz wenige Einzelsender sind vom Anbieter mit Google-Widevine-Kopierschutz (`DRM`) verschlüsselt, den Linux-/Enigma2-Receiver grundsätzlich nicht entschlüsseln dürfen. DMC erkennt diese Sender vorab automatisch und zeigt dir einen sauberen Hinweis, statt dass die Box abstürzt.
- **Wo speichert DMC meine Einstellungen, Favoriten und YouTube-Anmeldung?**  
  Sicher auf der Box unter `/etc/enigma2/` (bleibt also auch bei einem DMC-Update komplett erhalten!). Vorschaubilder landen im Cache unter `/data/dmc/thumbs/`, damit dein Flash-Speicher sauber bleibt.
- **Ein Film oder eine Serienfolge wurde mittendrin beendet – muss ich spulen?**  
  Nein! Sobald du mehr als 15 Sekunden geschaut hast, fragt DMC beim nächsten Anklicken automatisch: **„▶ Weiterschauen ab …“** oder **„⏮ Von vorne beginnen“** – sowohl in Mediatheken als auch bei IPTV-VOD/Serien und im Movieplayer.
