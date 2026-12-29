#!/bin/sh
if [ "$1" = "remove" ] || [ "$1" = "deconfigure" ]; then
    if command -v systemctl >/dev/null 2>&1; then
        systemctl stop %(unit)s >/dev/null 2>&1 || true
        systemctl disable %(unit)s >/dev/null 2>&1 || true
        systemctl reset-failed %(unit)s >/dev/null 2>&1 || true
    fi
fi
exit 0
