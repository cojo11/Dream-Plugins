#!/bin/sh
# --- DreamMediaCenter ---
if command -v systemctl >/dev/null 2>&1; then
    systemctl daemon-reload || true
    systemctl enable %(unit)s >/dev/null 2>&1 || true
    systemctl restart %(unit)s >/dev/null 2>&1 || true
fi
# --- Ende DreamMediaCenter ---
exit 0
