"""Letzter Verbindungstest je Cloud-Anbieter (Zieldatei Anhang E.3: „Zeitpunkt des letzten Verbindungstests“).

Gespeichert wird nur der Zustand — ok, Zeitpunkt, Fehlerart, Modellname, Dauer. Nie die Antwort des Modells, nie ein
Key. Fehlt die Datei oder ist sie kaputt, gilt: noch kein Test bekannt.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime

from backend.services.config import PROJECT_ROOT

logger = logging.getLogger("trinity.provider_tests")

STATE_PATH = PROJECT_ROOT / "memory" / "provider_tests.json"
_FIELDS = ("kind", "model", "latency_ms")


def load() -> dict[str, dict]:
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {name: entry for name, entry in data.items() if isinstance(name, str) and isinstance(entry, dict)}


def record(provider: str, result: dict) -> dict:
    """Merkt sich das Ergebnis eines Test-Knopfs und gibt den gespeicherten Eintrag zurück."""
    entry = {"ok": bool(result.get("ok")), "at": datetime.now().isoformat(timespec="seconds")}
    entry.update({k: result[k] for k in _FIELDS if isinstance(result.get(k), (str, int)) and not isinstance(result.get(k), bool)})
    state = load()
    state[provider] = entry
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        logger.warning("Letzter Test für %s nicht gespeichert: %s", provider, exc)
    return entry


def label(entry: dict | None) -> str:
    """„Test ok · 14.11. 10:32“ bzw. „Test fehlgeschlagen (auth) · …“ — leer ohne Test."""
    if not entry:
        return ""
    try:
        when = datetime.fromisoformat(str(entry.get("at"))).strftime("%d.%m. %H:%M")
    except ValueError:
        when = "?"
    if entry.get("ok"):
        return f"Test ok · {when}"
    kind = entry.get("kind")
    return f"Test fehlgeschlagen{f' ({kind})' if kind else ''} · {when}"
