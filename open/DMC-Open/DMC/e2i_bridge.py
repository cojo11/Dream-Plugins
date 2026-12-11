# -*- coding: utf-8 -*-
"""Fest integrierte E2iPlayer-Brücke für DMC Open (OpenATV 7.5 / 8.0 / 8.1)."""
import os

E2I_DIR = "/usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer"


def is_available():
    if not os.path.isdir(E2I_DIR):
        return False
    for fn in ("plugin.py", "plugin.pyc", "plugin.pyo"):
        if os.path.isfile(os.path.join(E2I_DIR, fn)):
            return True
    if os.path.isdir(os.path.join(E2I_DIR, "__pycache__")):
        return True
    return False


def menu_entries():
    avail = is_available()
    if avail:
        plot = "Startet den installierten E2iPlayer direkt über den DMC-Button.\nMit EXIT kehrst du wieder in DMC zurück."
    else:
        plot = (
            "E2iPlayer ist aktuell nicht auf der Box installiert.\n"
            "Bitte erst den E2iPlayer über den OpenATV-Feed installieren!\n"
            "(Tipp: Du kannst diesen Eintrag mit INFO in der linken Spalte jederzeit ausblenden.)"
        )
    return [
        {
            "portal": "mp",
            "id": "mp_open",
            "name": "E2iPlayer starten" if avail else "E2iPlayer starten (nicht installiert)",
            "folder_kind": "mp_action",
            "folder_arg": "open",
            "cat_name": "E2iPlayer",
            "duration": "Bereit" if avail else "Fehlt",
            "logo": "",
            "plot": plot,
            "no_fav": True,
            "is_live": False,
        },
    ]


def launch(session, act="open"):
    if not is_available():
        raise RuntimeError(
            "Bitte erst den E2iPlayer installieren!\n"
            "(Erweiterungen -> GRÜN / Plugins herunterladen -> extensions -> e2iplayer)"
        )
    try:
        from Components.PluginComponent import plugins
        from Plugins.Plugin import PluginDescriptor

        for p in plugins.getPlugins(PluginDescriptor.WHERE_PLUGINMENU):
            pth = (getattr(p, "path", "") or "").lower()
            nm = (getattr(p, "name", "") or "").lower()
            if "iptvplayer" in pth or "e2iplayer" in nm:
                p(session)
                return
    except Exception:
        pass
    from Plugins.Extensions.IPTVPlayer import plugin as e2i_plugin
    e2i_plugin.main(session)
