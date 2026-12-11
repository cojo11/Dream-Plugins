# DMC – DreamMultiMediaCenter (Anleitung für Dummies)

**Kurz gesagt:** DMC ist **ein einzelnes Haupt-Plugin** für deine Dreambox (OE 2.5 & OE 2.6).  
Du bekommst damit alles auf einen Blick – ohne zehn verschiedene Plugins öffnen zu müssen:
- **Mediatheken:** ARD, ZDF, 3sat, ARTE, KiKA, Phoenix, ORF, SRF, BR, WDR, NDR, SWR, MDR, HR, DW, funk, Netzkino & MySpass
- **YouTube (1080p):** inklusive Suche, deinen Konto-Abos, Playlists & Download auf Festplatte
- **Webradio:** deutsche Radiosender
- **IPTV (Linea):** Live-TV, Filme (VOD), Serien, EPG & Aufnahmen (alles schon eingebaut!)
- **Movieplayer:** spielt deine Aufnahmen und Filme von `/media/hdd/movie/` direkt ab
- **Optional:** **MediaPortal-Button**, falls du das Zusatzpaket `dmc-mp` installierst

---

## Welche Datei brauche ich?

Im Ordner [`releases/`](releases/) liegen vier Dateien:

1. **`enigma2-plugin-extensions-dmc_2.3_all.deb`** → **Das Hauptpaket (nimm dieses!)**  
   Enthält alles (Mediatheken, Radio, YouTube 1080p, IPTV, Movieplayer).  
   Du musst **kein** LineaIPTV und **kein** YouTube-Einzelplugin extra installieren.
2. **`enigma2-plugin-extensions-dmc-mp_1.0_all.deb`** → **Nur wenn du MediaPortal in DMC als Button willst**  
   Braucht `DMC` (ab 2.3) und ein installiertes `MediaPortal` (bzw. das MediaPortal-Repo).
3. **`enigma2-plugin-extensions-dmc_2.1_ohne_yt_all.deb`** → **Ersatz/Backup ohne YouTube**  
   Nur falls du jemals die ältere Version ohne YouTube zurückspielen willst.
4. **`enigma2-plugin-extensions-dmcyt_1.6_all.deb`** → **Nur YouTube einzeln**  
   Nur zum separaten Testen, falls du kein komplettes DMC willst.

---

## Schritt 1: Auf der Dreambox installieren

Kopiere die gewünschte `.deb`-Datei per FTP (z. B. FileZilla / WinSCP) in den Ordner **`/tmp/`** auf deiner Dreambox und verbinde dich per SSH/Telnet (z. B. PuTTY).

### Komplett-Installation (DMC inkl. YouTube & IPTV)
```sh
dpkg -i /tmp/enigma2-plugin-extensions-dmc_2.3_all.deb
apt-get update && apt-get -f install -y
systemctl restart enigma2
```
*(Wichtig: Die Zeile `apt-get -f install -y` holt automatisch alles nach, was der Box noch fehlt – z. B. `ffmpeg` oder Python-Pakete.)*

### Optional: MediaPortal-Button dazu
```sh
dpkg -i /tmp/enigma2-plugin-extensions-dmc-mp_1.0_all.deb
apt-get -f install -y
systemctl restart enigma2
```
> **Hinweis:** Der Punkt „MediaPortal“ erscheint in DMC nur, wenn MediaPortal auch wirklich auf der Box installiert ist.

---

## Schritt 2: Bedienung mit der Fernbedienung (ganz einfach)

Öffne auf der Dreambox **Menü → Erweiterungen → DMC - DreamMultiMediaCenter**.

- **Links / Rechts (`<` / `>`):** zwischen Kategorien (links) und Inhalt (Mitte) wechseln
- **Hoch / Runter + OK:** auswählen & starten
- **GELB:** Suche (Mediatheken oder YouTube durchsuchen)
- **GRÜN:** Video auf die Festplatte (`/media/hdd/movie/`) herunterladen
- **BLAU:** als Favorit speichern (bzw. im Movieplayer als „Gesehen“ markieren)
- **INFO (auf einem Video/Film):** zeigt Beschreibung, Laufzeit & Bewertung
  - Bei YouTube-Videos kannst du im INFO-Fenster mit **ROT** den **Kanal direkt abonnieren**!
- **EXIT / ROT:** einen Schritt zurück bzw. schließen

### Kategorien ausblenden (z. B. wenn du etwas nicht brauchst)
Du willst z. B. „Sport“ oder „Radio“ ausblenden?
1. Geh mit dem Cursor in die **linke Spalte** und drücke **INFO**  
   *(oder drücke irgendwo **MENÜ** → „Kategorien ein- / ausblenden“)*.
2. Mit **OK** schaltest du jede Kategorie an (`√`) oder aus (`x`).
3. Mit **BLAU** machst du wieder alle sichtbar.
4. Mit **GRÜN** (oder **EXIT**) speichern.

---

## Schritt 3: Bei YouTube mit deinem Konto anmelden (ohne PC!)

1. Öffne in DMC links **„YouTube“** → **„Meine Abos & Konto“** → **„Mit Handy anmelden (einfacher TV-Code)“**.
2. Auf dem Fernseher stehen jetzt eine Adresse (**`google.com/device`**) und ein **Code** (z. B. `ABCD-EFGH`).
3. Öffne **`google.com/device`** im Browser auf deinem **Handy**, tippe den Code ein und tippe auf **„Zulassen“**.
4. Fertig! Nach wenigen Sekunden lädt die Box automatisch deine abonnierten Kanäle, „Später ansehen“ und deine Playlists (und bleibt angemeldet).

---

## Ordner für Entwickler / Selbst-Bauer
- `DMC-DreamOS/` – Hauptplugin (`DMC` + eingebautes `iptv/` + `yt/`)
- `DMCMP-DreamOS/` – Optionales Add-on (`dmc-mp`)
- `DMCYouTube-DreamOS/` – Eigenständiges YouTube-Einzelplugin (`dmcyt`)
