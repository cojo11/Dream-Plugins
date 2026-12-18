# Changelog – DMC (DreamMultiMediaCenter)

## 4.13 – YouTube-Auswahlrahmen

- Auswahlrahmen in der Videoliste: 3 px dick, Farbe #3B9EFF, 4 px von der Zeilenkante eingerückt
- Scrollbalken läuft mit, auch wenn die Videospalte den Fokus hat (`_on_sel_change` ohne Fokus-Prüfung, `set_focused` ruft `moveToIndex`)
- `yt/yt_plugin.py` 63347 B, `yt/yt_skin.py` 25591 B, `mc_store.py` auf 4.13
- Alle übrigen 39 Dateien byte-gleich zu 4.12

## 4.12 – Neues Icon
- Neues Plugin-Icon: DMC groß, darunter Dream / Media / Center untereinander, ohne Play-Symbol
- Icon liegt als plugin.png (150x150) im Paket, logo.png bleibt unverändert
- Sonst keine Änderungen: alle übrigen Dateien byte-gleich zu 4.11

## 4.5 – Übersetzung repariert
- Beschreibungen werden wieder ins Deutsche übersetzt; der Übersetzungsblock fehlte im OpenATV-Baum komplett.
- Fix unter Python 3: POST an den Übersetzer schickte Text statt Bytes (TypeError), die Ausnahme wurde still geschluckt.
- Gilt für Filme, Serien und Folgen; RAM-Cache auf 600 Einträge gedeckelt.

## 4.4 – Mediatheken eigene Kategorie, OK-Klapp, Deckel
- Mediatheken sind jetzt eine eigene Kategorie in der Seitenleiste (ARD, ARTE, ZDF, 3sat, KiKA, phoenix, ZDFneo, ZDFinfo, ONE, ORF, SRF) – nicht mehr unter TV.
- OK-Klapp ist wieder Standard: OK auf eine Box klappt sie auf und zu, GRÜN schaltet Fest → Auto → OK-Klapp.
- „Zuletzt gesehen“ auf 15 Einträge gesamt gedeckelt (vorher 15 pro Server, deshalb 67); der Zähler zeigt denselben Deckel.
- Infobar: Engine-Kürzel (GST/FFM/EXT/LOK) in eigener Zeile, Auflösung ohne Abschneiden bei 4K.
- Live-Puffer: 4 MB VOD-Vorlauf, Reconnect ohne Abbruch nach 3 Versuchen, Range-Header bei Live ignoriert.

## 4.3 – YouTube-Abos seitenweise
- Blättern in ältere Beiträge: „» Nächste Seite laden“ am Listenende öffnet eine eigene Seite (Seite 2, 3, 4 …), Zurück = vorherige Seite.
- Pro Kanal bis zu 15 Videos (vorher 3), 30 pro Seite, insgesamt höchstens 400.
- Gilt für Konto-Abos und lokale Kanal-Abos, DreamOS (.deb) und OpenATV (.ipk).
- Der Knopf bleibt beim Sortieren immer ganz unten.

## 4.2 (OpenATV) – Lazy-IPTV
- Live, Filme und Serien laden nur noch Kategorien beim Start (0,7 s, 26 MB RSS statt 79 s / 637 MB).
- Kategorie-Inhalt wird im Hintergrund-Thread geholt, UI haengt nicht mehr.
- Fix: ungeladene Kategorien blieben in der Linksspalte erhalten (vorher leere Ansicht).
- Favoriten-Deckel 20 (IPTV, YouTube).

## 4.2 (OpenATV) – 2026-12-15

### Neu gebaut auf der 4.0-IPK
- Die .ipk wird jetzt aus der 4.0-IPK für OpenATV gebaut, nicht mehr aus der
  DreamOS-.deb. Deren `control` hat die richtigen py3-Namen
  (`Depends: enigma2, python3-core, ffmpeg`), deshalb läuft der opkg-Solver
  nicht mehr auf `nothing provides python-core`.
- 43 Dateien, `e2i_bridge.py` bleibt der Open-Zweig.

### Behoben
- `TypeError: Strings must be encoded before hashing` in `mc_store.item_key()`
  über `get_resume()` – trat beim Durchblättern der Liste auf
  (`plugin.py:2809`). Unter py3 liefert `u8()` einen `str`, `hashlib` will
  `bytes`; der Open-Baum nutzt dafür `as_bytes()`.
- Gelbe Taste → Sortierung: `eLabel_setText` bekam ein `unicode`-Objekt.
  Jetzt geht der Text durch `mc_store.u8()`.

### Übernommen aus 4.1
- Abo-Liste nach Erscheinungsdatum, Verlauf „Zuletzt gesehen" auf 15 begrenzt,
  GELB = Sortierung.

## 4.2 – 2026-12-14

### IPTV-Abfrage beschleunigt
- Der Start einer Xtream-Playlist dauert 0,6 s statt 4,2 s. Beim Start werden nur
  noch die Kategorien geholt (Lazy-On-Demand, wie es XStreamity macht), nicht mehr
  die komplette Senderliste.
- Die Sender einer Live-Kategorie kommen beim Öffnen nach: 0,3 s für eine Kategorie
  mit 34 Sendern, 0,4 s für eine mit 185.
- „Alle Sender" lädt im Hintergrund (`load_all_live`) und verteilt die 39.766 Sender
  zlib-komprimiert auf die Kategorien – rund 1 MB RAM, kein Flash-Write.
- Speicher: nach dem Start 16,7 MB statt 32 MB, nach „Alle Sender" 34,8 MB statt
  65,6 MB. Die Zahl gleichzeitig entpackter Kategorien bleibt auf 20 begrenzt (LRU),
  Live läuft durch dieselbe Bremse wie VOD und Serien.
- VOD und Serien waren schon lazy; daran ändert sich nichts.

### Crash behoben
- Gelbe Taste → Sortierung umstellen stürzte ab: `TypeError: in method
  'eLabel_setText', argument 2 of type 'std::string const &'`. `yt_store.sort_label()`
  liefert durch `unicode_literals` ein `unicode`-Objekt, `eLabel.setText` will aber
  `std::string`. Jetzt geht der Text durch `mc_store.u8()`.

## 4.1 – 2026-12-14

### Abo-Liste
- „Meine Abonnements“ zeigt das neueste Video oben und mischt die Kanäle nach
  Erscheinungsdatum, statt sie blockweise nach Kanal zu sortieren.
- Für jeden abonnierten Kanal wird der RSS-Feed abgefragt; der liefert ein
  exaktes Upload-Datum. Alle Einträge werden gesammelt, dedupliziert und nach
  Alter sortiert. Das gilt für jedes angemeldete Konto, die Kanalliste kommt
  aus dem jeweiligen Konto.
- Das Datum steht in jeder Listenzeile („· vor 9 Tagen“).
- Das Datum wird überall im Text erkannt. YouTube stellt den Kanalnamen direkt
  vor die Zeitangabe („PCB Solder54.515vor 9 Tagen“), vorher wurde dadurch kein
  Datum gefunden und der Eintrag rutschte ans Ende.
- Einträge ohne Datum erben die Position ihres Nachbarn, statt alle ans Ende zu
  fallen.

### Verlauf
- „Zuletzt gesehen“ ist auf 15 Einträge begrenzt – beim Schreiben und beim
  Lesen, damit alte Einträge aus früheren Versionen verschwinden.
- Neuer Menüpunkt zum Leeren des Verlaufs, mit Bestätigung.

### Sortierung
- GELB in der Videoliste öffnet die Sortierung: Neueste zuerst, Älteste
  zuerst, A-Z (Titel). Die Einstellung wird gespeichert.

### Behoben
- Leere Abo-Liste: In der Konto-Abfrage wurde eine Variable gelesen, die je
  nach Weg nie gesetzt war. Die Ausnahme erreichte den Screen und die Liste
  blieb leer.

### Pakete
- `releases/enigma2-plugin-extensions-dmc_4.1_all.deb` (Dream OS, data.tar.xz)
- `open/releases/enigma2-plugin-extensions-dmc_4.1_all.ipk` (opkg, data.tar.gz)

## 4.0
- YouTube-Seitenblättern (30 Videos/Seite + „» Nächste Seite laden“ in Kanälen,
  Playlists, Abos & Suche)
- YouTube- & Mediathek-MP4-Downloads: Umlaut-Fix (Ä/Ö/Ü/ß) + echte
  Live-Prozentanzeige, MB/s & Poster/.txt/.meta
- Bessere 55"+ TV-Lesbarkeit: Schriftgröße global +7 % & Unterkategorien links
  deutlich größer in reinem Weiß
