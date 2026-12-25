#!/bin/sh
# --- DreamMediaCenter ---
if command -v systemctl >/dev/null 2>&1; then
    systemctl stop %(unit)s >/dev/null 2>&1 || true
    systemctl disable %(unit)s >/dev/null 2>&1 || true
fi
# --- Ende DreamMediaCenter ---
exit 0
