"""
ProjectMapService — liefert die reale Projektstruktur fürs Dashboard-
Sternensystem (Core-Ansicht, electron/renderer/star-system.js). Ordnet
echte Dateien aus trinity/ den drei Hubs Gehirn/Hand/Stimme zu, nach den
Regeln aus config/dashboard_groups.json (Architektur-Regel 5/9: Mapping
konfigurierbar in config/, kein Hardcoding im Code).

Jeder Eintrag wird gegen die echte Datei geprüft (Path.exists()) —
verschwindet eine Datei oder wird sie umbenannt, verschwindet sie beim
nächsten Snapshot automatisch aus dem Sternensystem statt eine tote
Referenz zu zeigen. Kein Crash bei fehlender/kaputter Config-Datei
(Regel 4/10) — dann einfach eine leere Satelliten-Liste, die drei Hubs
(mit eingebauter Default-Beschreibung) bleiben trotzdem stehen, damit das
Frontend nie ganz leer dasteht.

Bewusst reine Lese-Funktion ohne Zustand (wie GraphStateService) — wird
pro Anfrage frisch aufgebaut, keine eigene Caching-Schicht nötig, die
Config-Datei ist klein und wird selten geändert.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from .config import PROJECT_ROOT

logger = logging.getLogger("trinity.project_map")

DASHBOARD_GROUPS_PATH = PROJECT_ROOT / "config" / "dashboard_groups.json"

DEFAULT_HUBS = {
    "Gehirn": "Denken, Routing, Gedächtnis",
    "Hand": "Ausführen, Steuern, Bauen",
    "Stimme": "Sprache & Kanäle",
}


def _load_mapping() -> dict[str, Any]:
    try:
        with DASHBOARD_GROUPS_PATH.open("r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "config/dashboard_groups.json fehlt oder ungültig (%s) — "
            "Sternensystem zeigt nur die drei Hubs ohne Satelliten", exc,
        )
        return {}


def _name_for(rel: str) -> str:
    trimmed = rel.rstrip("/")
    name = trimmed.rsplit("/", 1)[-1] if "/" in trimmed else trimmed
    return name + "/" if rel.endswith("/") else name


def get_project_map() -> dict[str, Any]:
    """Gibt {"hubs": {name: beschreibung}, "files": [{"name","path","group"}, ...]}
    zurück. `path` ist projekt-relativ mit 'trinity/' vorangestellt (für den
    Tooltip im Frontend), nur Einträge deren Datei/Ordner wirklich existiert
    werden aufgenommen. Doppelte Regeln auf denselben Pfad werden ignoriert
    (die erste gewinnt)."""
    raw = _load_mapping()
    hubs = raw.get("hubs") or DEFAULT_HUBS
    rules = raw.get("rules") or []
    files: list[dict[str, str]] = []
    seen: set[str] = set()
    for rule in rules:
        rel = rule.get("path")
        group = rule.get("group")
        if not rel or not group or group not in hubs or rel in seen:
            continue
        seen.add(rel)
        try:
            exists = (PROJECT_ROOT / rel).exists()
        except OSError:
            exists = False
        if not exists:
            continue
        files.append({"name": _name_for(rel), "path": "trinity/" + rel, "group": group})
    return {"hubs": hubs, "files": files}
