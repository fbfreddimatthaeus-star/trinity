"""Layout aus dem Panel Settings (Zieldatei Anhang D.6 Stufe 2, D.10 Schritt 5; Nutzer-Entscheidung 2026-11-09:
zuerst nur feste Stellen, frei anordnen vielleicht später).

Die Auswahl im Panel (`layout.*` in settings.json) wird wie das Verhalten aus der Einrichtung (setup_profile.py) zu einer
deklarativen Erweiterung vom Typ „layout“ (`extensions/einstellung-layout/layout.json`), geprüft wie jede Erweiterung
und im Panel Add-ons sichtbar und abschaltbar. Die Wahl im Panel ist die Freigabe des Nutzers — deshalb wird sie direkt
aktiviert. Kein CSS, keine Pfade: nur feste Schlüssel und Werte (extensions.LAYOUT_OPTIONS / LAYOUT_SECTIONS).
"""
from __future__ import annotations

import json
import logging
import os

from backend.services import config, extensions

logger = logging.getLogger("trinity.layout_profile")

EXT_ID = "einstellung-layout"
DEFAULTS = {"right_column": True, "right_width": "normal", "density": "normal", "font": "geist",
            "show_relevant": True, "show_activity": True, "show_memory": True, "show_models": True}


def content_from(layout: dict) -> dict:
    """settings.layout -> Inhalt von layout.json; unbekannte oder falsche Werte werden Standard."""
    layout = layout if isinstance(layout, dict) else {}
    value = {key: layout.get(key, default) for key, default in DEFAULTS.items()}
    content = {"right_column": value["right_column"] is not False}
    for key, options in extensions.LAYOUT_OPTIONS.items():
        content[key] = value[key] if value[key] in options else DEFAULTS[key]
    content["hide_sections"] = [s for s in extensions.LAYOUT_SECTIONS if value.get(f"show_{s}") is False]
    return content


def apply(settings: dict, manager: extensions.ExtensionManager) -> bool:
    """Schreibt die Layout-Erweiterung aus settings.layout und aktiviert sie. False, wenn nichts eingestellt ist oder
    etwas schiefging (dann bleibt das HUD wie es ist)."""
    layout = config.get(settings, "layout", None)
    if not isinstance(layout, dict) or not layout:
        return False
    folder = extensions.EXTENSIONS_DIR / EXT_ID
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {
        "id": EXT_ID, "name": "Layout aus den Einstellungen", "version": "1.0.0", "origin": "self", "type": "layout",
        "description": "Rechte Spalte, Breite, Abschnitte, Dichte und Schrift, wie im Panel Settings gewählt.",
        "permissions": ["ui.layout"], "data_access": [], "network": [], "depends": [],
    }
    for name, text in (("layout.json", json.dumps(content_from(layout), ensure_ascii=False, indent=2)),
                       ("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))):
        tmp = folder / f"{name}.tmp"
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, folder / name)
    ext = extensions.load_extension(folder)
    if not ext.valid:
        logger.warning("Layout aus den Einstellungen abgelehnt: %s", "; ".join(ext.errors))
        return False
    ok, message = manager.activate(EXT_ID, ext.fingerprint, choose=True)   # die Einrichtung ist die Wahl des Nutzers
    if not ok:
        logger.warning("Layout konnte nicht aktiviert werden: %s", message)
    return ok
