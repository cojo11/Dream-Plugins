#!/bin/sh
if [ "$1" = "configure" ] || [ -z "$1" ]; then
    chmod 755 %(binary)s 2>/dev/null || true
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
        systemctl reset-failed %(unit)s >/dev/null 2>&1 || true
        systemctl enable %(unit)s >/dev/null 2>&1 || true
        systemctl restart %(unit)s >/dev/null 2>&1 || true
    fi
fi
exit 0
