# DMC - DreamMultiMediaCenter (DreamOS 2.5 / 2.6)

Standalone Plugin für Dreambox (OE 2.5 & OE 2.6 · `armhf` / `arm64` / `mipsel`) im Shadow-WQHD-Design.
Enthält **Mediatheken** (ARD, ZDF, 3sat, ARTE, KiKA, Phoenix, ORF, SRF, BR, WDR, NDR, SWR, MDR, HR, DW, funk, Netzkino, MySpass), **Webradio**, **YouTube (1080p VISIONOS HLS + Handy-TV-Code Login)**, **IPTV (Linea)** und **HDD-Movieplayer** – inkl. **Kategorien ein-/ausblenden** (INFO auf linker Spalte oder MENÜ).

---

## Pakete im `releases/`-Ordner

| Paket | Version | Beschreibung |
| :--- | :--- | :--- |
| `enigma2-plugin-extensions-dmc_2.3_all.deb` | `2.3` | **Vollversion** inkl. YouTube `1080p`, IPTV, Movieplayer, Mediatheken, Radio & Kategorien-Filter |
| `enigma2-plugin-extensions-dmc_2.1_ohne_yt_all.deb` | `2.1` | Backup-Version **ohne** YouTube |
| `enigma2-plugin-extensions-dmc-mp_1.0_all.deb` | `1.0` | **Optionales Add-on:** MediaPortal-Button direkt in DMC (`Depends: dmc >= 2.3, mediaportal`) |
| `enigma2-plugin-extensions-dmcyt_1.6_all.deb` | `1.6` | Eigenständiges YouTube-Einzelplugin (`DMC YouTube`) |

---

## Installation auf der Dreambox (mit automatischen Abhängigkeiten)

```sh
dpkg -i /tmp/enigma2-plugin-extensions-dmc_2.3_all.deb
apt-get update && apt-get -f install -y
systemctl restart enigma2
```

### Optionales MediaPortal-Add-on für DMC
```sh
dpkg -i /tmp/enigma2-plugin-extensions-dmc-mp_1.0_all.deb
apt-get -f install -y
systemctl restart enigma2
```
*(Hinweis: Erfordert ein installiertes `enigma2-plugin-extensions-mediaportal` bzw. die zugehörige MediaPortal-APT-Quelle.)*

---

## Enthaltene Quelltexte & Build-Skripte
- `DMC-DreamOS/` – Hauptplugin (`DMC`) + `build_deb.py`
- `DMCYouTube-DreamOS/` – Eigenständiges YouTube-Plugin (`DMCYouTube`) + `build_deb.py`
- `DMCMP-DreamOS/` – Optionaler MediaPortal-Launcher für DMC (`dmc-mp`) + `build_deb.py`
