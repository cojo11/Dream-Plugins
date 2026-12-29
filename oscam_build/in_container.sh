#!/bin/sh
# Cross-Build im Container (x86_64 debian:stretch -> aarch64, glibc 2.24, libssl 1.0.2).
# Baut reines oscam-2 inkl. StreamRelay, CONF_DIR=/etc/tuxbox/config,
# oscam_2.service, camd_oscam_2.json und allen Maintainer-Skripten.
set -eu

VARIANTEN=${VARIANTEN:-"oscam-2"}
OUT=${OUT:-/out}
BUILD=${BUILD:-/build}
JOBS=${JOBS:-2}

mkdir -p "$OUT" "$BUILD"

CROSS_PREFIX=aarch64-linux-gnu-
CROSS_LIBDIR=/usr/lib/aarch64-linux-gnu

fetch_repo() {
    REPO=$1
    CACHE=$BUILD/src-$(echo "$REPO" | sed -e 's|.*/||' -e 's|\.git$||')
    if [ ! -d "$CACHE/.git" ]; then
        rm -rf "$CACHE"
        GIT_SSL_NO_VERIFY=true git clone --depth 1 "$REPO" "$CACHE" >&2
    fi
    cd "$CACHE"
    GIT_SSL_NO_VERIFY=true git fetch --depth 1 origin master >&2 2>&1 || GIT_SSL_NO_VERIFY=true git fetch --depth 1 origin main >&2 2>&1 || true
    git reset --hard FETCH_HEAD >&2 2>&1 || true
    cd - >/dev/null
}

build_one() {
    VAR=$1
    REPO="https://git.streamboard.tv/common/oscam.git"
    CFG="-E MODULE_STREAMRELAY"
    FLAGS="USE_LIBUSB=1 USE_PCSC=1 USE_SSL=1 USE_LIBDVBCSA=1 CONF_DIR=/etc/tuxbox/config"
    PKG="oscam-2"

    echo "== $PKG ($REPO)"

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
        return 1
    fi
    BUILTVER=$(basename "$BIN" | sed -e 's/^oscam-//' -e 's/@.*//')
    VER="2.26.12-12098-r5"
    case "$BUILTVER" in
        ""|*"@"*|"oscam") : ;;
        *) VER="${BUILTVER}-r5" ;;
    esac

    ROOT=$BUILD/root-$PKG
    rm -rf "$ROOT"
    mkdir -p "$ROOT/usr/bin" "$ROOT/lib/systemd/system" "$ROOT/etc/enigma2" "$ROOT/DEBIAN"

    cp "$BIN" "$ROOT/usr/bin/oscam_2"
    chmod 755 "$ROOT/usr/bin/oscam_2"
    "${CROSS_PREFIX}strip" "$ROOT/usr/bin/oscam_2" 2>/dev/null || strip "$ROOT/usr/bin/oscam_2" 2>/dev/null || true

    cat > "$ROOT/lib/systemd/system/oscam_2.service" <<'EOF'
[Unit]
Description=OSCam 2 Softcam
After=network.target

[Service]
Type=forking
ExecStart=/usr/bin/oscam_2 -b -c /etc/tuxbox/config
Restart=on-failure
RestartSec=5
KillSignal=SIGTERM
SuccessExitStatus=0 1 15 SIGTERM SIGKILL

[Install]
WantedBy=multi-user.target
EOF
    chmod 644 "$ROOT/lib/systemd/system/oscam_2.service"

    cat > "$ROOT/etc/enigma2/camd_oscam_2.json" <<'EOF'
{
	"name": "OSCam 2",
	"binary": "oscam_2",
	"path": "/usr/bin/oscam_2 -b -c /etc/tuxbox/config",
	"systemdunit": "oscam_2.service"
}
EOF
    chmod 644 "$ROOT/etc/enigma2/camd_oscam_2.json"

    # Installed-Size nach dpkg-Regel (nur Nutzdaten ohne DEBIAN, je Datei auf 1 KiB aufgerundet)
    SIZE=0
    for f in "$ROOT/usr/bin/oscam_2" "$ROOT/lib/systemd/system/oscam_2.service" "$ROOT/etc/enigma2/camd_oscam_2.json"; do
        B=$(stat -c%s "$f")
        SIZE=$((SIZE + (B + 1023) / 1024))
    done

    KONFL="dmc-cam-oscam-2, dmc-cam-oscam-2-emu, dmc-cam-oscam-2-ipv6, dmc-cam-oscam-2-ipv6-emu, dmc-cam-oscam-1.20, dmc-cam-oscam-1.20-ipv6, dmc-cam-oscam-cycecplus, dmc-cam-oscam-modern, dmc-cam-oscam-smod, dmc-cam-oscam-smod-ipv6, gp4-cam-oscam-2"

    cat > "$ROOT/DEBIAN/control" <<EOF
Package: $PKG
Version: $VER
Architecture: arm64
Installed-Size: $SIZE
Depends: enigma2 (>= 4.4), libusb-1.0-0 (>= 1.0.21), libcrypto1.0.2 (>= 1.0.2n), libssl1.0.2 (>= 1.0.2n), libpcsclite1
Conflicts: $KONFL
Replaces: $KONFL
Provides: oscam, $PKG
Section: cam
Priority: optional
Maintainer: DreamMediaCenter
Source: $REPO
Description: OSCam 2 Softcam fuer DreamOS (Dreambox One/Two)
 Reines OSCam 2 ($VER, GIT $REV vom $REVDATE) inkl. StreamRelay, systemd-Service (oscam_2.service) und CamManager-Integration.
EOF

    cat > "$ROOT/DEBIAN/preinst" <<'EOF'
#!/bin/sh
if command -v systemctl >/dev/null 2>&1; then
    for u in /lib/systemd/system/dmc-cam-oscam*.service /etc/systemd/system/dmc-cam-oscam*.service; do
        [ -e "$u" ] || continue
        bn=$(basename "$u")
        systemctl stop "$bn" >/dev/null 2>&1 || true
        systemctl disable "$bn" >/dev/null 2>&1 || true
        systemctl reset-failed "$bn" >/dev/null 2>&1 || true
        rm -f "$u" "/etc/systemd/system/multi-user.target.wants/$bn" 2>/dev/null || true
    done
fi
exit 0
EOF

    cat > "$ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
if [ "$1" = "configure" ] || [ -z "$1" ]; then
    chmod 755 /usr/bin/oscam_2 2>/dev/null || true
    mkdir -p /etc/tuxbox/config 2>/dev/null || true
    if command -v systemctl >/dev/null 2>&1; then
        for u in /lib/systemd/system/dmc-cam-oscam*.service /etc/systemd/system/dmc-cam-oscam*.service; do
            [ -e "$u" ] || continue
            bn=$(basename "$u")
            systemctl stop "$bn" >/dev/null 2>&1 || true
            systemctl disable "$bn" >/dev/null 2>&1 || true
            systemctl reset-failed "$bn" >/dev/null 2>&1 || true
            rm -f "$u" "/etc/systemd/system/multi-user.target.wants/$bn" 2>/dev/null || true
        done
        systemctl daemon-reload >/dev/null 2>&1 || true
        systemctl reset-failed oscam_2.service >/dev/null 2>&1 || true
        systemctl enable oscam_2.service >/dev/null 2>&1 || true
        systemctl restart oscam_2.service >/dev/null 2>&1 || true
    fi
fi
exit 0
EOF

    cat > "$ROOT/DEBIAN/prerm" <<'EOF'
#!/bin/sh
if [ "$1" = "remove" ] || [ "$1" = "deconfigure" ]; then
    if command -v systemctl >/dev/null 2>&1; then
        systemctl stop oscam_2.service >/dev/null 2>&1 || true
        systemctl disable oscam_2.service >/dev/null 2>&1 || true
        systemctl reset-failed oscam_2.service >/dev/null 2>&1 || true
    fi
fi
exit 0
EOF

    cat > "$ROOT/DEBIAN/postrm" <<'EOF'
#!/bin/sh
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
    if command -v systemctl >/dev/null 2>&1; then
        systemctl daemon-reload >/dev/null 2>&1 || true
    fi
fi
exit 0
EOF

    chmod 755 "$ROOT/DEBIAN/preinst" "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/prerm" "$ROOT/DEBIAN/postrm"
    (cd "$ROOT" && md5sum usr/bin/oscam_2 lib/systemd/system/oscam_2.service etc/enigma2/camd_oscam_2.json > DEBIAN/md5sums)
    chmod 644 "$ROOT/DEBIAN/md5sums"

    if dpkg-deb --help 2>/dev/null | grep -q -- "--root-owner-group"; then
        dpkg-deb --build --root-owner-group "$ROOT" "$OUT/${PKG}_${VER}_arm64.deb" >/dev/null
    elif command -v fakeroot >/dev/null 2>&1; then
        fakeroot dpkg-deb --build "$ROOT" "$OUT/${PKG}_${VER}_arm64.deb" >/dev/null
    else
        dpkg-deb --build "$ROOT" "$OUT/${PKG}_${VER}_arm64.deb" >/dev/null
    fi
    echo "   -> $(basename "$OUT/${PKG}_${VER}_arm64.deb")  $(stat -c%s "$OUT/${PKG}_${VER}_arm64.deb") Bytes"
}

build_one "oscam-2"
echo "== fertig"
