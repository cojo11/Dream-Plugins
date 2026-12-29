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
