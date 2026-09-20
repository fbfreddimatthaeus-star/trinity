"""
Kurze Signaltöne (Aktivierung/Denken) — optional, kein Blocker falls
winsound/Dateien fehlen (Regel 10).
"""
from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger("trinity.audio_cues")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TONES_DIR = PROJECT_ROOT / "backend" / "assets" / "tones"


def play_cue(name: str) -> None:
    """Spielt backend/assets/tones/<name>.wav asynchron ab, falls vorhanden."""
    path = TONES_DIR / f"{name}.wav"
    if not path.exists():
        return
    try:
        import winsound

        winsound.PlaySound(str(path), winsound.SND_ASYNC | winsound.SND_FILENAME)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Signalton '%s' konnte nicht abgespielt werden: %s", name, exc)


def available_cues() -> list[str]:
    """Gibt die Namen aller vorhandenen Töne in TONES_DIR als sortierte Liste zurück."""
    if not TONES_DIR.exists():
        return []
    return sorted([file.stem for file in TONES_DIR.glob("*.wav")])
