"""
Zentraler Settings-Loader.

Liest config/settings.json (nicht in Git). Fehlt die Datei, wird
config/settings.example.json als Fallback geladen, damit das Backend nie
wegen einer fehlenden lokalen Config abstürzt (Architektur-Regel 4/9/10).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger("trinity.config")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.json"
SETTINGS_EXAMPLE_PATH = PROJECT_ROOT / "config" / "settings.example.json"


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_settings() -> dict[str, Any]:
    if SETTINGS_PATH.exists():
        try:
            return _load_json(SETTINGS_PATH)
        except (json.JSONDecodeError, OSError) as exc:
            logger.error("config/settings.json ungültig (%s) — falle auf example zurück", exc)
    if SETTINGS_EXAMPLE_PATH.exists():
        logger.warning(
            "config/settings.json fehlt — nutze settings.example.json (Platzhalter-Keys, "
            "externe Dienste laufen im Fallback-Modus)"
        )
        return _load_json(SETTINGS_EXAMPLE_PATH)
    logger.error("Weder settings.json noch settings.example.json gefunden — nutze Leer-Config")
    return {}


def get(settings: dict[str, Any], dotted_key: str, default: Any = None) -> Any:
    """Liest einen verschachtelten Wert, z.B. get(settings, 'tts.language')."""
    node: Any = settings
    for part in dotted_key.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node
