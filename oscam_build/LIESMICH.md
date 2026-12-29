# Reines OSCam 2 (`oscam-2`) selbst bauen

Baut ein reines `oscam-2` `.deb`-Paket für Dreambox One & Two (`aarch64`, DreamOS OE 2.6 / AIO) inkl. StreamRelay, `/etc/tuxbox/config` als Standard-Konfigurationspfad, `oscam_2.service`, `camd_oscam_2.json` und allen Maintainer-Skripten (`preinst`, `postinst`, `prerm`, `postrm`, `md5sums`). Es gibt keine `dmc-cam-oscam*`-Pakete mehr.

## Inhalt

| Datei | Zweck |
|---|---|
| `Dockerfile.oscam` | Cross-Build-Umgebung: Debian stretch (`x86_64` -> `aarch64-linux-gnu-gcc`, `glibc 2.24`, `libssl1.0-dev`) |
| `in_container.sh` | Klont Streamboard-OSCam, kompiliert `oscam_2` mit StreamRelay & `/etc/tuxbox/config`, packt vollständiges `oscam-2_*_arm64.deb` |
| `build_oscam.sh` | Lokaler Aufruf mit Docker Desktop |
| `oscam_feed.py` | Pflegt `Packages`, `Packages.gz` und `Release` |

## Auf dem PC bauen

```sh
cd oscam_build
sh build_oscam.sh
```

Ergebnis: `out/oscam-2_<version>_arm64.deb` + aktualisierter Feed-Index in `outfeed/`.
