#!/bin/sh
# Baut reines OSCam 2 (oscam-2) fuer Dreambox One/Two (aarch64, OE 2.6) in Docker.
# Enthaelt /usr/bin/oscam_2 (mit StreamRelay & /etc/tuxbox/config),
# /lib/systemd/system/oscam_2.service, /etc/enigma2/camd_oscam_2.json und Maintainer-Skripte.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
OUT="$HERE/out"
FEED="$HERE/outfeed"
REF="$HERE/feed_ref"
IMAGE="dmc-oscam-build:stretch"

VARIANTEN="oscam-2"

mkdir -p "$OUT" "$FEED"
rm -f "$OUT"/*.deb

if ! command -v docker >/dev/null 2>&1; then
    echo "Docker fehlt. Entweder Docker Desktop installieren oder in GitHub Actions laufen lassen (.github/workflows/oscam.yml)." >&2
    exit 1
fi

echo "== Image bauen ($IMAGE)"
docker build -t "$IMAGE" -f "$HERE/Dockerfile.oscam" "$HERE"

echo "== Reines OSCam 2 bauen"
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
