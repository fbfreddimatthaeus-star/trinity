"""Verlauf der Meldungen über Neustarts (Zieldatei Anhang E.7: Prioritäten, Verlauf, Nutzerpräferenzen).

Gespeichert werden nur Systemtexte: Zeitpunkt, Code, Stufe, Priorität, Kategorie, Text (gekürzt). Nie die Knöpfe
einer Freigabe — eine Rückfrage lässt sich nur dort beantworten, wo sie gestellt wird, nie aus dem Verlauf heraus.
Fehlt die Datei oder ist sie kaputt, gilt: noch kein Verlauf.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timezone

from backend.services.config import PROJECT_ROOT

logger = logging.getLogger("trinity.notice_store")

STATE_PATH = PROJECT_ROOT / "memory" / "notices.json"
MAX_ENTRIES = 200
PRIORITIES = ("niedrig", "normal", "hoch")
TELEGRAM_CHOICES = ("aus",) + PRIORITIES
CATEGORY_LABELS = {
    "system": "Hardware & Anbieter",
    "aufgabe": "Aufgaben",
    "ziel": "Ziel-Erinnerungen",
    "freigabe": "Freigaben",
    "sicherheit": "Sicherheit",
}
_lock = threading.Lock()


def rank(priority: str | None) -> int:
    return PRIORITIES.index(priority) if priority in PRIORITIES else 1


def priority_for(level: str, has_choices: bool = False) -> str:
    """Rückfragen (Freigaben) und Fehler sind hoch, Warnungen normal, Hinweise niedrig."""
    if has_choices or level in ("error", "critical"):
        return "hoch"
    return "normal" if level == "warning" else "niedrig"


def category_for(code: str) -> str:
    code = str(code or "")
    if code.startswith(("payment", "budget-")):
        return "freigabe"
    if code.startswith("goal"):
        return "ziel"
    if code.startswith("task"):
        return "aufgabe"
    if code.startswith("security"):
        return "sicherheit"
    return "system"


def load() -> list[dict]:
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []


def add(text: str, *, level: str = "info", code: str = "", priority: str | None = None,
        category: str | None = None) -> dict:
    """Hängt eine Meldung an (höchstens MAX_ENTRIES, älteste fallen weg) und gibt den Eintrag zurück."""
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code": str(code or "")[:80],
        "level": level if level in ("info", "ok", "warning", "error", "critical") else "info",
        "priority": priority if priority in PRIORITIES else priority_for(level),
        "category": category if category in CATEGORY_LABELS else category_for(code),
        "text": str(text or "")[:500],
    }
    with _lock:
        entries = (load() + [entry])[-MAX_ENTRIES:]
        tmp = STATE_PATH.with_name(STATE_PATH.name + ".tmp")
        try:
            STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, STATE_PATH)
        except OSError as exc:
            logger.warning("Meldung nicht im Verlauf gespeichert: %s", exc)
    return entry


def recent(limit: int = MAX_ENTRIES) -> list[dict]:
    """Neueste zuerst."""
    with _lock:
        return load()[::-1][:max(0, limit)]
