"""
SelfOptimizeService — Interaktions-/State-Logging + nächtlicher Optimize-Job
(03:30 via APScheduler, siehe backend/main.py).

Architektur-Regel 3: alle Interaktionen werden geloggt. Zustandswechsel des
Voice Loops bekommen einen eigenen type='state_transition', damit die
nächtliche Analyse (die nur echte Gespräche lesen soll) sie sauber
herausfiltern kann.

Der Nightly Job liest die Interaktionen des Tages, lässt sie (falls ein
ModelRouter übergeben wird) von einem LLM auf 1-2 knappe, konkrete
Verbesserungsvorschläge zusammenfassen, und hängt sie an
memory/optimize_queue.json an. Trinity SCHLÄGT das nur vor — sie setzt nie
selbst etwas um (Regel: "Selbst-Optimierungen immer zuerst vorschlagen, nie
direkt ausführen", identity.md).
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("trinity.self_optimize")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
INTERACTIONS_PATH = PROJECT_ROOT / "logs" / "interactions.json"
OPTIMIZE_QUEUE_PATH = PROJECT_ROOT / "memory" / "optimize_queue.json"

_lock = threading.Lock()


def _append(entry: dict[str, Any]) -> None:
    try:
        with _lock:
            INTERACTIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
            data: list[dict[str, Any]] = []
            if INTERACTIONS_PATH.exists():
                try:
                    data = json.loads(INTERACTIONS_PATH.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    data = []
            data.append(entry)
            INTERACTIONS_PATH.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
    except OSError as exc:
        # Regel 4/10: ein Logging-Fehler darf Trinity nie zum Absturz bringen
        logger.warning("Konnte Interaktion nicht loggen: %s", exc)


def log_interaction(
    user_text: str,
    trinity_text: str,
    intent: str = "chat",
    source: str = "local",
    meta: dict[str, Any] | None = None,
) -> None:
    _append(
        {
            "type": "interaction",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "user_text": user_text,
            "trinity_text": trinity_text,
            "intent": intent,
            "source": source,
            "meta": meta or {},
        }
    )


def log_state_transition(state: str) -> None:
    """state: idle | listening | thinking | speaking"""
    _append(
        {
            "type": "state_transition",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "state": state,
        }
    )


def _read_interactions() -> list[dict[str, Any]]:
    if not INTERACTIONS_PATH.exists():
        return []
    try:
        return json.loads(INTERACTIONS_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []


def get_last_interaction_time() -> datetime | None:
    """Für ProactiveAgent: Zeitpunkt der letzten ECHTEN Interaktion (nicht
    State-Transitions) — Basis für die "seit >4h nichts mehr gehört"-Regel."""
    interactions = [e for e in _read_interactions() if e.get("type") == "interaction"]
    if not interactions:
        return None
    try:
        return datetime.fromisoformat(interactions[-1]["timestamp"])
    except (KeyError, ValueError):
        return None


# ----------------------------------------------------------------------
# Nightly Job (03:30) — analysiert den Tag, schlägt vor, setzt nie um
# ----------------------------------------------------------------------
def _read_optimize_queue() -> list[dict[str, Any]]:
    if not OPTIMIZE_QUEUE_PATH.exists():
        return []
    try:
        return json.loads(OPTIMIZE_QUEUE_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []


def get_pending_suggestion() -> dict[str, Any] | None:
    """Für ProactiveAgent: die neueste, noch nicht erwähnte Verbesserungs-
    Idee aus der Warteschlange (falls vorhanden)."""
    queue = _read_optimize_queue()
    pending = [s for s in queue if not s.get("mentioned")]
    return pending[-1] if pending else None


def mark_suggestion_mentioned(suggestion: dict[str, Any]) -> None:
    queue = _read_optimize_queue()
    for entry in queue:
        if entry.get("timestamp") == suggestion.get("timestamp"):
            entry["mentioned"] = True
    try:
        OPTIMIZE_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
        OPTIMIZE_QUEUE_PATH.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        logger.warning("Konnte optimize_queue.json nicht aktualisieren: %s", exc)


def run_nightly_analysis(model_router=None) -> str | None:
    """
    Analysiert die Interaktionen der letzten 24h. Mit `model_router`: echte
    LLM-Zusammenfassung zu 1-2 konkreten Vorschlägen. Ohne: einfache
    Heuristik (Anzahl Fallback-Antworten als Hinweis) — kein Absturz ohne
    Router (Regel 4). Gibt den Vorschlagstext zurück (oder None, wenn nichts
    Auffälliges vorliegt).
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    interactions = []
    for e in _read_interactions():
        if e.get("type") != "interaction":
            continue
        try:
            ts = datetime.fromisoformat(e["timestamp"])
        except (KeyError, ValueError):
            continue
        if ts >= cutoff:
            interactions.append(e)

    if not interactions:
        logger.info("Nightly Analysis: keine Interaktionen in den letzten 24h, kein Vorschlag")
        return None

    fallback_count = sum(1 for e in interactions if e.get("source") == "fallback")

    if model_router is not None:
        transcript = "\n".join(f"{e['user_text']} -> {e['trinity_text']}" for e in interactions[-30:])
        prompt = (
            "Hier sind Trinitys Interaktionen der letzten 24h. Schlage EINE "
            "konkrete, kurze Verbesserung vor (max. 2 Sätze) — oder antworte "
            "exakt mit 'KEIN VORSCHLAG', wenn nichts Auffälliges dabei ist:\n\n"
            + transcript
        )
        result = model_router.ask(
            "Du analysierst Interaktions-Logs eines Sprachassistenten auf Verbesserungspotential.",
            [{"role": "user", "content": prompt}],
            task_type="chat",
        )
        suggestion_text = result["text"].strip()
        if "KEIN VORSCHLAG" in suggestion_text.upper():
            return None
    elif fallback_count > 0:
        suggestion_text = (
            f"{fallback_count} von {len(interactions)} Antworten liefen heute über den "
            "Fallback-Pfad — lohnt sich ein Blick auf Ollama/Claude-Verbindung."
        )
    else:
        return None

    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "suggestion": suggestion_text,
        "based_on_interactions": len(interactions),
        "mentioned": False,
    }
    queue = _read_optimize_queue()
    queue.append(entry)
    try:
        OPTIMIZE_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
        OPTIMIZE_QUEUE_PATH.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        logger.warning("Konnte optimize_queue.json nicht schreiben: %s", exc)
    logger.info("Nightly Analysis: neuer Vorschlag gespeichert: %s", suggestion_text)
    return suggestion_text
