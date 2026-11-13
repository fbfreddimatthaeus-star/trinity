"""Audio-Mute (Zieldatei Anhang E.1, Nutzer-Entscheidung 2026-11-13): Mikrofon und Stimme getrennt stumm.

Der Zustand überlebt einen Neustart — ein stummgeschaltetes Mikrofon darf nach einem Absturz (der Supervisor startet
neu) nicht still wieder zuhören. Gespeichert wird nur der Zustand, kein Inhalt.
"""
from __future__ import annotations

import json
import logging

from backend.services.config import PROJECT_ROOT

logger = logging.getLogger("trinity.audio_mute")

STATE_PATH = PROJECT_ROOT / "memory" / "audio_mute.json"
CHANNELS = ("mic", "voice")


def load() -> dict:
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {channel: data.get(channel) is True for channel in CHANNELS}


def save(state: dict) -> None:
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps({c: bool(state.get(c)) for c in CHANNELS}), encoding="utf-8")
    except OSError as exc:  # Regel 4: ein Schreibfehler darf das Stummschalten selbst nie verhindern
        logger.warning("Audio-Mute-Zustand konnte nicht gespeichert werden: %s", exc)
