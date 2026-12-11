# -*- coding: utf-8 -*-
"""Fest integrierte MediaPortal-Brücke für DMC (DreamOS 2.5 / 2.6)."""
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
    avail = is_available()
    if avail:
        plot = "Startet das installierte MediaPortal-Plugin direkt über den DMC-Button.\nMit EXIT kehrst du wieder in DMC zurück."
    else:
        plot = "MediaPortal ist aktuell nicht auf der Box installiert.\nBitte erst das MediaPortal installieren! (Tipp: Du kannst diese Kategorie mit INFO in der linken Spalte jederzeit ausblenden.)"
    return [
        {
            "portal": "mp",
            "id": "mp_open",
            "name": "MediaPortal starten" if avail else "MediaPortal starten (nicht installiert)",
            "folder_kind": "mp_action",
            "folder_arg": "open",
            "cat_name": "MediaPortal",
            "duration": "Bereit" if avail else "Fehlt",
            "logo": "",
            "plot": plot,
            "no_fav": True,
            "is_live": False,
        },
    ]


def launch(session, act="open"):
    if not is_available():
        raise RuntimeError("Bitte erst das MediaPortal installieren!")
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
