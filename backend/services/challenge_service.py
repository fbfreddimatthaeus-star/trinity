"""
Trainingslager auf Befehl („Fordere dich heraus“) und Wirkungsprüfung nach einem Deploy (2026-10-23).

Nutzer-Auftrag: „trainieren, testen und herausfordern, sodass es weiter lernt“ — Entscheidung: Sandkasten + eigene
Belegdatei, Kreislauf bis zum Telegram-Vorschlag. Ein Lauf ist tools/beta_scenarios/challenge/run.py als EIGENER
Prozess (eigener Sandkasten, eigener Port, Windows-Aktionen nur aufgezeichnet); das laufende Trinity wartet nur
auf die Zusammenfassung. Geschrieben wird dabei nur, was der Lauf schreibt: logs/challenges.json (Fehlschläge des
offenen Satzes, Belege für die Selbstentwicklung) und die Berichte.

Teil der Wirkungsprüfung — für die Selbstentwicklung gesperrt (SELF_DEV_PROTECTED_PATHS, Zieldatei Z. 441).
`challenge.enabled: false` schaltet das Trainingslager ab (Regel 9).
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

from backend.services.config import PROJECT_ROOT
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.challenge_service")

RUN_TIMEOUT_SECONDS = 1800          # 52 Herausforderungen ~5 min, Start des Sandkastens ~1 min — reichlich Luft
_AREAS = {"befehle": "Befehle", "ehrlichkeit": "Ehrlichkeit", "sprache_gedaechtnis": "Sprache/Gedächtnis",
          "alltag": "Alltag"}


class ChallengeService:
    def __init__(self, settings: dict):
        self.enabled = bool(cfg_get(settings, "challenge.enabled", True))
        self._lock = threading.Lock()

    def run(self, only: list[str] | None = None) -> dict[str, Any] | None:
        """Ein Lauf (blockiert bis zum Ende — aus einem Hintergrund-Thread aufrufen). `only`: nur diese offenen
        Herausforderungen (Wirkungsprüfung). None bei Fehler oder wenn schon ein Lauf läuft — nie eine Exception."""
        if not self._lock.acquire(blocking=False):
            logger.info("Trainingslager läuft schon — kein zweiter Lauf")
            return None
        try:
            with tempfile.TemporaryDirectory(prefix="trinity-challenge-") as tmp:
                summary_file = Path(tmp) / "summary.json"
                cmd = [sys.executable, "-m", "tools.beta_scenarios.challenge.run",
                       "--set", "open" if only else "all", "--summary-json", str(summary_file)]
                if only:
                    cmd += ["--only", ",".join(only)]
                flags = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                # Echt 2026-10-23 19:34: ohne UTF-8 schreibt ein Unterprozess unter Windows cp1252 — „‑“ in
                # einer Antwort brach den ersten Lauf auf Befehl ab, im Log stand nur „Code 1“
                env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
                proc = subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, timeout=RUN_TIMEOUT_SECONDS,
                                      creationflags=flags, env=env)
                if proc.returncode != 0 or not summary_file.is_file():
                    tail = (proc.stdout or b"")[-300:].decode("utf-8", errors="replace")
                    error = (proc.stderr or b"")[-900:].decode("utf-8", errors="replace")
                    logger.warning("Trainingslager-Lauf fehlgeschlagen (Code %s): %s | Fehler: %s", proc.returncode,
                                   tail, error)
                    return None
                return json.loads(summary_file.read_text(encoding="utf-8"))
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            logger.warning("Trainingslager-Lauf nicht möglich: %s", exc)
            return None
        finally:
            self._lock.release()


def describe(summary: dict[str, Any]) -> str:
    """Ein kurzer Bericht für Telegram und HUD."""
    parts = []
    open_part, hidden = summary.get("open") or {}, summary.get("hidden") or {}
    if open_part:
        parts.append(f"offen {open_part.get('bestanden')} von {open_part.get('gesamt')} bestanden")
    if hidden:
        parts.append(f"verdeckt {hidden.get('bestanden')} von {hidden.get('gesamt')}")
    text = "Trainingslager: " + ", ".join(parts) + "."
    failed = summary.get("failed") or []
    if failed:
        areas = {}
        for area, counts in (open_part.get("bereiche") or {}).items():
            missing = counts.get("gesamt", 0) - counts.get("bestanden", 0)
            if missing:
                areas[_AREAS.get(area, area)] = missing
        where = ", ".join(f"{name} {count}" for name, count in areas.items())
        text += f" {len(failed)} Schwächen" + (f" ({where})" if where else "") + " — ich suche einen Vorschlag dazu."
    else:
        text += " Keine Schwäche im offenen Satz."
    return text
