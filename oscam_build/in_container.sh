#!/bin/sh
# Laeuft im Container. Baut die gewuenschten Oscam-Varianten und legt .deb nach /out.
set -eu

VARIANTEN=${VARIANTEN:-"oscam-2"}
SRC=${SRC:-/build/oscam}
OUT=${OUT:-/out}
BUILD=${BUILD:-/build}
JOBS=$(nproc 2>/dev/null || echo 2)

mkdir -p "$OUT" "$BUILD"

# ---------------------------------------------------------------- Quellen
if [ ! -d "$SRC/.git" ]; then
    git clone --depth 1 https://git.streamboard.tv/common/oscam.git "$SRC"
fi
cd "$SRC"
git fetch --depth 1 origin master || true
git reset --hard FETCH_HEAD 2>/dev/null || git reset --hard origin/master || true
GITREV=$(git rev-parse --short HEAD)
GITDATE=$(git log -1 --format=%cd --date=short)

# ---------------------------------------------------------------- Varianten
# Jede Variante: Name|Make-Flags|Zusatzbinaries|Beschreibung
variant_flags() {
    case "$1" in
        oscam-2)            echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1" ;;
        oscam-2-ipv6)       echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1 IPV6SUPPORT=1" ;;
        oscam-2-emu)        echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1" ;;
        oscam-2-ipv6-emu)   echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1 IPV6SUPPORT=1" ;;
        oscam-smod)         echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1" ;;
        oscam-smod-ipv6)    echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1 IPV6SUPPORT=1" ;;
        oscam-1.20)         echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1" ;;
        oscam-1.20-ipv6)    echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1 IPV6SUPPORT=1" ;;
        oscam-modern)       echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1" ;;
        oscam-cycecplus)    echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1" ;;
        *)                  echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1" ;;
    esac
}

variant_repo() {
    # Welche Quelle fuer welche Variante
    case "$1" in
        oscam-smod*)      echo "https://github.com/oscam-mirror/oscam-emu.git" ;;
        oscam-*-emu*)     echo "https://github.com/oscam-mirror/oscam-emu.git" ;;
        *)                echo "https://git.streamboard.tv/common/oscam.git" ;;
    esac
}

deb_version() {
    case "$1" in
        oscam-smod*)      echo "2398-r798" ;;
        *)                echo "2.26.12-12082" ;;
    esac
}

build_one() {
    VAR=$1
    FLAGS=$(variant_flags "$VAR")
    REPO=$(variant_repo "$VAR")
    VER=$(deb_version "$VAR")
    PKG="dmc-cam-$VAR"

    echo "== $PKG  ($FLAGS)"

    WORK=$BUILD/$VAR
    rm -rf "$WORK"
    if [ ! -d $BUILD/src-cache/.git ]; then
        mkdir -p $BUILD/src-cache
        git clone --depth 1 "$REPO" $BUILD/src-cache
    fi
    cd $BUILD/src-cache
    git fetch --depth 1 origin master || true
    git reset --hard FETCH_HEAD 2>/dev/null || true
    REV=$(git rev-parse --short HEAD)
    cp -a $BUILD/src-cache "$WORK"
    cd "$WORK"
    make clean >/dev/null 2>&1 || true
    if ! make -j"$JOBS" $FLAGS > /tmp/make-$VAR.log 2>&1; then
        echo "FEHLER: make fuer $VAR" >&2
        tail -n 25 /tmp/make-$VAR.log >&2
        return 1
    fi
    tail -n 3 /tmp/make-$VAR.log
    BIN=""
    if [ -x "$WORK/oscam" ]; then
        BIN="$WORK/oscam"
    else
        BIN=$(ls -1 "$WORK"/Distribution/oscam-* 2>/dev/null | grep -v '\.debug$' | head -n 1)
    fi
    if [ -z "$BIN" ] || [ ! -f "$BIN" ]; then
        echo "FEHLER: $VAR wurde nicht gebaut (kein Binary gefunden)" >&2
        ls -1 "$WORK/Distribution" 2>/dev/null | head -n 10 >&2
        return 1
    fi
    BUILTVER=$(basename "$BIN" | sed -e 's/^oscam-//' -e 's/@.*//')
    echo "   Binary: $(basename "$BIN")  ($(stat -c%s "$BIN") Bytes)"

    ROOT=$BUILD/root-$VAR
    rm -rf "$ROOT"
    mkdir -p "$ROOT/usr/bin" "$ROOT/DEBIAN"
    cp "$BIN" "$ROOT/usr/bin/oscam_${VAR#oscam-}"
    chmod 755 "$ROOT/usr/bin/oscam_${VAR#oscam-}"
    strip "$ROOT/usr/bin/oscam_${VAR#oscam-}" 2>/dev/null || true

    case "$BUILTVER" in
        ""|*"@"*) : ;;
        *) VER="$BUILTVER" ;;
    esac

    SIZE=$(du -sk "$ROOT" | awk '{print $1}')
    cat > "$ROOT/DEBIAN/control" <<EOF
Package: $PKG
Version: $VER
Architecture: arm64
Section: cam
Priority: optional
Maintainer: cojo11 <https://sourceforge.net/projects/dmc/>
Depends: enigma2 (>=4.4), libusb-1.0-0 (>= 1.0.21), libcrypto1.0.2 (>= 1.0.2n), libssl1.0.2 (>= 1.0.2n)
Source: $REPO
HomePage: https://sourceforge.net/projects/dmc/
Installed-Size: $SIZE
Description: Oscam $VAR ($VER, GIT $REV) fuer Dreambox One/Two, ohne GP4
 Aus dem Oscam-Quellstand $REV vom $GITDATE gebaut, aarch64, OE 2.6.
 Keine Konfiguration enthalten.
EOF

    if dpkg-deb --help 2>/dev/null | grep -q -- "--root-owner-group"; then
        dpkg-deb --build --root-owner-group "$ROOT" "$OUT/${PKG}_${VER}_arm64.deb" >/dev/null
    elif command -v fakeroot >/dev/null 2>&1; then
        fakeroot dpkg-deb --build "$ROOT" "$OUT/${PKG}_${VER}_arm64.deb" >/dev/null
    else
        dpkg-deb --build "$ROOT" "$OUT/${PKG}_${VER}_arm64.deb" >/dev/null
    fi
    echo "   -> $(basename "$OUT/${PKG}_${VER}_arm64.deb")  $(stat -c%s "$OUT/${PKG}_${VER}_arm64.deb") Bytes"
}

FAILED=0
for v in $VARIANTEN; do
    build_one "$v" || { echo "uebersprungen: $v" >&2; FAILED=1; }
done

if [ "$FAILED" -ne 0 ]; then
    echo "== mindestens eine Variante fehlgeschlagen" >&2
    exit 1
fi

echo "== fertig, Quelle $GITREV vom $GITDATE"
