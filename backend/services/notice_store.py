"""Verlauf der Meldungen über Neustarts (Zieldatei Anhang E.7: Prioritäten, Verlauf, Nutzerpräferenzen).

Gespeichert werden nur Systemtexte: Zeitpunkt, Code, Stufe, Priorität, Kategorie, Text (gekürzt). Nie die Knöpfe
einer Freigabe — eine Rückfrage lässt sich nur dort beantworten, wo sie gestellt wird, nie aus dem Verlauf heraus.
Fehlt die Datei oder ist sie kaputt, gilt: noch kein Verlauf.

Zieldatei 38.3 (Trinity Personal, Schritt 4, 2026-11-21) — PROTOTYP: ein proaktiver Hinweis (Kategorie `hinweis`) trägt
zusätzlich `id`, `reason` (wodurch ausgelöst), `basis` (auf welchen Daten), `expires` (danach gilt er als veraltet und
wird im Verlauf gekennzeichnet). Wiederholt sich derselbe Hinweis innerhalb von BUNDLE_WINDOW, wird er gebündelt
(`count` steigt) statt neu angehängt. Die Rückmeldung (hilfreich/unnötig/falsch) ist nur ein Präferenzsignal am
Eintrag — sie ändert nie eine Einstellung.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone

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
    "hinweis": "Proaktive Hinweise",
}
FEEDBACK = ("hilfreich", "unnötig", "falsch")
BUNDLE_WINDOW = timedelta(hours=24)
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


def _parse(value) -> datetime | None:
    try:
        stamp = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _save(entries: list[dict]) -> None:
    tmp = STATE_PATH.with_name(STATE_PATH.name + ".tmp")
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, STATE_PATH)
    except OSError as exc:
        logger.warning("Meldung nicht im Verlauf gespeichert: %s", exc)


def add(text: str, *, level: str = "info", code: str = "", priority: str | None = None,
        category: str | None = None, reason: str = "", basis: str = "", expires: str = "",
        bundle: bool = False) -> dict:
    """Hängt eine Meldung an (höchstens MAX_ENTRIES, älteste fallen weg) und gibt den Eintrag zurück.
    `bundle=True`: gleicher Code und Text innerhalb von BUNDLE_WINDOW zählt den alten Eintrag hoch (38.3)."""
    now = datetime.now(timezone.utc)
    entry = {
        "id": uuid.uuid4().hex[:12],
        "timestamp": now.isoformat(timespec="seconds"),
        "code": str(code or "")[:80],
        "level": level if level in ("info", "ok", "warning", "error", "critical") else "info",
        "priority": priority if priority in PRIORITIES else priority_for(level),
        "category": category if category in CATEGORY_LABELS else category_for(code),
        "text": str(text or "")[:500],
    }
    extra = {"reason": str(reason or "")[:200], "basis": str(basis or "")[:200], "expires": str(expires or "")[:40]}
    entry.update({k: v for k, v in extra.items() if v})
    with _lock:
        entries = load()
        if bundle:
            for i in range(len(entries) - 1, -1, -1):
                old = entries[i]
                if old.get("code") == entry["code"] and old.get("text") == entry["text"]:
                    stamp = _parse(old.get("timestamp"))
                    if stamp is not None and now - stamp <= BUNDLE_WINDOW:
                        entry["id"] = old.get("id") or entry["id"]
                        entry["count"] = int(old.get("count", 1) or 1) + 1
                        entry["first"] = old.get("first") or old.get("timestamp")
                        if old.get("feedback"):
                            entry["feedback"] = old["feedback"]
                        del entries[i]           # ans Ende: der gebündelte Hinweis ist wieder der neueste
                    break
        _save((entries + [entry])[-MAX_ENTRIES:])
    return entry


def set_feedback(entry_id: str, value: str) -> dict | None:
    """38.3: hilfreich / unnötig / falsch an einen Eintrag hängen. Nur ein Signal — ändert keine Einstellung."""
    if value not in FEEDBACK or not entry_id:
        return None
    with _lock:
        entries = load()
        for entry in entries:
            if entry.get("id") == entry_id:
                entry["feedback"] = value
                _save(entries)
                return entry
    return None


def recent(limit: int = MAX_ENTRIES) -> list[dict]:
    """Neueste zuerst. Abgelaufene Hinweise tragen `expired: True` (38.3: veraltet gekennzeichnet, nicht gelöscht)."""
    now = datetime.now(timezone.utc)
    with _lock:
        entries = load()[::-1][:max(0, limit)]
    for entry in entries:
        until = _parse(entry.get("expires")) if entry.get("expires") else None
        if until is not None and until <= now:
            entry["expired"] = True
    return entries
