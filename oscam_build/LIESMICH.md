# Oscam selbst bauen und in den DMC-Feed legen

Alles in diesem Ordner ist auf Automatik ausgelegt: ein Aufruf baut alle Varianten,
ein zweiter schreibt den Feed-Index. Kein Handarbeitsschritt dazwischen.

## Was drin ist

| Datei | Zweck |
|---|---|
| `Dockerfile.oscam` | Build-Umgebung: Debian stretch (glibc 2.24, libssl1.0-dev) — passt zur Box (glibc 2.25, `libcrypto.so.1.0.2`) |
| `in_container.sh` | klont Oscam, baut je Variante, packt `.deb` nach `/out` |
| `build_oscam.sh` | Aufruf auf dem PC: Image bauen, Container laufen lassen, Feed fortschreiben |
| `oscam_feed.py` | `.deb` in `Packages` eintragen, `Packages.gz` und `Release` neu schreiben |
| `oscam.yml` | derselbe Bau auf GitHub Actions, wöchentlich oder per Klick |
| `feed_ref/Packages`, `feed_ref/Release` | der aktuelle Feed-Index als Ausgangspunkt |

## Warum stretch und nicht bookworm

Die Box hat `libcrypto.so.1.0.2` und `libssl.so.1.0.2`, also OpenSSL 1.0.2, und glibc 2.25.
Ein Build auf bookworm linkt gegen `libcrypto.so.3` und glibc 2.36 — das Paket würde auf der
Box sofort mit „cannot open shared object file“ sterben. stretch liefert beides älter,
damit läuft es auf der Box.

## Auf dem PC

```
cd oscam_build
sh build_oscam.sh                       # alle Varianten
sh build_oscam.sh oscam-2               # nur eine
VARIANTEN="oscam-2 oscam-smod" sh build_oscam.sh
```

Ergebnis:
- `out/dmc-cam-oscam-2_2.26.12-12082_arm64.deb` usw.
- `outfeed/Packages`, `outfeed/Packages.gz`, `outfeed/Release`

Voraussetzung: Docker Desktop. Fehlt Docker, bricht das Skript mit einem Hinweis ab und
verweist auf den GitHub-Weg.

## Auf GitHub, ohne eigenen Rechner

`.github/workflows/oscam.yml` nach `.github/workflows/` im Repo legen. Dann:
- Zeitplan: jeden Montag 04:00 UTC
- oder manuell über „Run workflow“, Felder `varianten` und `publish`
- `publish=true` committet `.deb` und Index in den Zweig `feed`

## Feed-Eintrag prüfen, ohne zu schreiben

```
python oscam_feed.py check --packages feed_ref/Packages \
    --deb feed_ref/cams/dmc-cam-oscam-2_2.26.12-12082_arm64.deb --subdir cams
```

Gibt `identisch` oder die abweichenden Felder aus. Getestet gegen das echte Feed-Paket:
`identisch`.

## Was der Feed-Schreiber garantiert

- Bestehende Blöcke behalten ihre Feldreihenfolge und werden nur in den Werten ersetzt.
- Ein neues Paket wird hinten angehängt, nichts wird umsortiert.
- `Packages` endet wie das Original mit einer Leerzeile.
- `Release` bekommt ein neues `Date:` und neue MD5-/SHA256-Zeilen für `Packages` und `Packages.gz`.

Gegenprobe: `sync` über den vorhandenen Feed mit dem vorhandenen Paket erzeugt eine
byte-gleiche `Packages` (geprüft, `diff` leer).

## Grenzen

- Der Container baut nur `arm64`/aarch64. Für andere Boxen wären eigene Toolchains nötig.
- `oscam-smod` und die `-emu`-Varianten kommen aus `oscam-mirror/oscam-emu`, die übrigen aus
  `git.streamboard.tv`. Der Quellstand wird beim Bau fest eingetragen (`GIT <rev>`).
- Ein `.deb` ohne lauffähigen Test auf der Box bleibt ungeprüft; der Feed-Eintrag sagt nur,
  dass die Prüfsummen stimmen.
