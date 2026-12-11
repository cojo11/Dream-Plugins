# -*- coding: utf-8 -*-
"""Optionale DMC-Erweiterung: Button & Schnellstart für ein auf der Box installiertes MediaPortal."""
import os

MP_DIR = "/usr/lib/enigma2/python/Plugins/Extensions/MediaPortal"


def is_available():
    if not os.path.isdir(MP_DIR):
        return False
    for fn in ("plugin.py", "plugin.pyc", "plugin.pyo"):
        if os.path.isfile(os.path.join(MP_DIR, fn)):
            return True
    return False


def menu_entries():
    return [
        {
            "portal": "mp",
            "id": "mp_open",
            "name": "MediaPortal starten",
            "subtitle": "Erweiterung direkt öffnen",
            "folder_kind": "mp_action",
            "folder_arg": "open",
            "cat_name": "MediaPortal",
            "duration": "",
            "logo": "",
            "plot": "Startet das installierte MediaPortal-Plugin direkt über den DMC-Button. Mit EXIT kehrst du wieder in DMC zurück.",
            "no_fav": True,
            "is_live": False,
        },
    ]


def launch(session, act="open"):
    if not is_available():
        raise RuntimeError("MediaPortal ist unter %s nicht installiert." % MP_DIR)
    try:
        from Components.PluginComponent import plugins
        from Plugins.Plugin import PluginDescriptor

        for p in plugins.getPlugins(PluginDescriptor.WHERE_PLUGINMENU):
            pth = (getattr(p, "path", "") or "").lower()
            nm = (getattr(p, "name", "") or "").lower()
            if "mediaportal" in pth or nm == "mediaportal":
                p(session)
                return
    except Exception:
        pass
    from Plugins.Extensions.MediaPortal import plugin as mp_plugin
    mp_plugin.main(session)
