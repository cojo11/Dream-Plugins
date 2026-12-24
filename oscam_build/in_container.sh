#!/bin/sh
# Laeuft im Container (aarch64). Baut die gewuenschten Oscam-Varianten und legt .deb nach /out.
set -eu

VARIANTEN=${VARIANTEN:-"oscam-2"}
OUT=${OUT:-/out}
BUILD=${BUILD:-/build}
# QEMU-emuliertes ld segfaultet bei parallelem Linken, deshalb standardmaessig 1 Job.
JOBS=${JOBS:-1}

mkdir -p "$OUT" "$BUILD"

# ---------------------------------------------------------------- Quellen
# Je Variante: Repo, Bauart (make|config) und Schalter.
variant_repo() {
    case "$1" in
        oscam-smod*)   echo "https://github.com/Schimmelreiter-E2/oscam-smod.git" ;;
        oscam-*-emu*)  echo "https://github.com/oscam-mirror/oscam-emu.git" ;;
        *)             echo "https://git.streamboard.tv/common/oscam.git" ;;
    esac
}

# Zusatzoptionen fuer config.sh (leer = reines make)
variant_config() {
    case "$1" in
        oscam-smod)      echo "-E all -D WEBIF_WIKI WITH_SIGNING" ;;
        oscam-smod-ipv6) echo "-E all IPV6SUPPORT -D WEBIF_WIKI WITH_SIGNING" ;;
        oscam-*-emu)     echo "-E all WITH_EMU -D WEBIF_WIKI WITH_SIGNING WITH_SOFTCAM" ;;
        *-ipv6-emu)      echo "-E all WITH_EMU IPV6SUPPORT -D WEBIF_WIKI WITH_SIGNING" ;;
        oscam-2-ipv6)    echo "-E MODULE_STREAMRELAY IPV6SUPPORT" ;;
        oscam-2)         echo "-E MODULE_STREAMRELAY" ;;
        *-ipv6)          echo "" ;;
        *)               echo "" ;;
    esac
}

variant_flags() {
    case "$1" in
        *-ipv6*) echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1 USE_LIBDVBCSA=1 IPV6SUPPORT=1" ;;
        *)       echo "USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1 USE_LIBDVBCSA=1" ;;
    esac
}

# Cross-Linker: Bibliotheken der arm64-Pakete liegen unter /usr/lib/aarch64-linux-gnu
CROSS_PREFIX=aarch64-linux-gnu-
CROSS_LIBDIR=/usr/lib/aarch64-linux-gnu

deb_version() {
    case "$1" in
        oscam-smod*) echo "2398-r798" ;;
        *)           echo "2.26.12-12082" ;;
    esac
}

fetch_repo() {
    REPO=$1
    CACHE=$BUILD/src-$(echo "$REPO" | sed -e 's|.*/||' -e 's|\.git$||')
    if [ ! -d "$CACHE/.git" ]; then
        rm -rf "$CACHE"
        git clone --depth 1 "$REPO" "$CACHE" >&2
    fi
    cd "$CACHE"
    git fetch --depth 1 origin master >&2 2>&1 || git fetch --depth 1 origin main >&2 2>&1 || true
    git reset --hard FETCH_HEAD >&2 2>&1 || true
    cd - >/dev/null
}

build_one() {
    VAR=$1
    REPO=$(variant_repo "$VAR")
    CFG=$(variant_config "$VAR")
    FLAGS=$(variant_flags "$VAR")
    VER=$(deb_version "$VAR")
    PKG="dmc-cam-$VAR"

    echo "== $PKG  ($REPO)"

    fetch_repo "$REPO"
    REV=$(cd "$CACHE" && git rev-parse --short HEAD)
    REVDATE=$(cd "$CACHE" && git log -1 --format=%cd --date=short)

    WORK=$BUILD/$VAR
    rm -rf "$WORK"
    cp -a "$CACHE" "$WORK"
    cd "$WORK"
    make clean >/dev/null 2>&1 || true

    if [ -n "$CFG" ]; then
        echo "   config.sh $CFG"
        # shellcheck disable=SC2086
        if ! ./config.sh $CFG > "/tmp/cfg-$VAR.log" 2>&1; then
            echo "FEHLER: config.sh fuer $VAR" >&2
            tail -n 20 "/tmp/cfg-$VAR.log" >&2
            return 1
        fi
    fi

    # shellcheck disable=SC2086
    if ! make -j"$JOBS" $FLAGS \
        CROSS="$CROSS_PREFIX" \
        LIBUSB_LIB="-L$CROSS_LIBDIR -lusb-1.0" \
        PCSC_LIB="-L$CROSS_LIBDIR -lpcsclite" \
        SSL_LIB="-L$CROSS_LIBDIR -lssl" \
        LIBCRYPTO_LIB="-L$CROSS_LIBDIR -lcrypto" \
        ZLIB_LIB="-L$CROSS_LIBDIR -lz" \
        DVBAPI_LIB="-L$CROSS_LIBDIR -ldvbcsa" \
        LIBDVBCSA_LIB="$CROSS_LIBDIR/libdvbcsa.a" \
        EXTRA_LDFLAGS="-Wl,--no-gc-sections" \
        > "/tmp/make-$VAR.log" 2>&1; then
        echo "FEHLER: make fuer $VAR" >&2
        tail -n 25 "/tmp/make-$VAR.log" >&2
        return 1
    fi
    tail -n 3 "/tmp/make-$VAR.log"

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
    BINNAME="oscam_${VAR#oscam-}"
    cp "$BIN" "$ROOT/usr/bin/$BINNAME"
    chmod 755 "$ROOT/usr/bin/$BINNAME"
    strip "$ROOT/usr/bin/$BINNAME" 2>/dev/null || true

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
 Aus dem Oscam-Quellstand $REV vom $REVDATE gebaut, aarch64, OE 2.6.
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

echo "== fertig"
