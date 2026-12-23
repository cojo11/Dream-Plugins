# -*- coding: utf-8 -*-
"""Baut Oscam-Varianten fuer Dreambox One/Two (aarch64, OE 2.6) in Docker.

Aufruf (PC mit Docker Desktop):
  sh build_oscam.sh                 # alle Varianten
  sh build_oscam.sh oscam-2         # nur eine Variante
  VARIANTEN="oscam-2 oscam-smod" sh build_oscam.sh

Ergebnis:
  out/<paket>_<version>_arm64.deb   fertige Pakete
  outfeed/Packages, Packages.gz, Release   aktualisierter Feed-Index

Warum Debian stretch im Container: die Box hat glibc 2.25 und
libcrypto/libssl 1.0.2. stretch liefert glibc 2.24 und libssl1.0-dev,
also aelter und damit zur Box passend. Ein Buchworm-Build wuerde
libcrypto.so.3 verlangen, die es auf der Box nicht gibt.
"""
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
OUT="$HERE/out"
FEED="$HERE/outfeed"
REF="$HERE/feed_ref"
IMAGE="dmc-oscam-build:stretch"

VARIANTEN=${VARIANTEN:-"oscam-2 oscam-2-ipv6 oscam-2-emu oscam-2-ipv6-emu oscam-smod oscam-smod-ipv6 oscam-1.20 oscam-1.20-ipv6 oscam-modern oscam-cycecplus"}

mkdir -p "$OUT" "$FEED"

if ! command -v docker >/dev/null 2>&1; then
    echo "Docker fehlt. Entweder Docker Desktop installieren oder in GitHub Actions laufen lassen (.github/workflows/oscam.yml)." >&2
    exit 1
fi

echo "== Image bauen ($IMAGE)"
docker build -t "$IMAGE" -f "$HERE/Dockerfile.oscam" "$HERE"

echo "== Varianten bauen: $VARIANTEN"
docker run --rm \
    -v "$OUT:/out" \
    -e VARIANTEN="$VARIANTEN" \
    "$IMAGE" /bin/sh /src/in_container.sh

echo "== Feed-Index fortschreiben"
python "$HERE/oscam_feed.py" sync \
    --packages "$REF/Packages" \
    --debs "$OUT" \
    --out "$FEED" \
    --release "$REF/Release" \
    --subdir cams

echo "== fertig"
ls -l "$OUT"
