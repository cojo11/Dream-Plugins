# Changelog – DMC (DreamMultiMediaCenter)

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
