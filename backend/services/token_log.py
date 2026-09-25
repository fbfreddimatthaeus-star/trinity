"""
Token-/Kosten-Log für Claude-API-Aufrufe.

Schreibt append-only nach logs/tokens.json. Nie ein harter Absturz, falls das
Log nicht geschrieben werden kann (Regel 4/10) — ein Logging-Fehler darf
Trinity nie zum Schweigen bringen.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from backend.services.config import get as cfg_get
from backend.services.config import load_settings

logger = logging.getLogger("trinity.token_log")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TOKENS_PATH = PROJECT_ROOT / "logs" / "tokens.json"

_lock = threading.Lock()

# Claude Sonnet 4.6 Preise (USD pro Million Tokens) — grobe Kosten-Schätzung,
# reicht für den Budget-Guard, keine exakte Abrechnung.
PRICE_PER_M_INPUT = 3.0
PRICE_PER_M_OUTPUT = 15.0


def as_count(value) -> int:
    """Token-Zahl aus einer API-Antwort als nicht-negative ganze Zahl (0 bei allem Unbrauchbaren)."""
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def estimate_cost_usd(input_tokens: int, output_tokens: int) -> float:
    return (input_tokens / 1_000_000) * PRICE_PER_M_INPUT + (
        output_tokens / 1_000_000
    ) * PRICE_PER_M_OUTPUT


def log_usage(
    model: str,
    input_tokens: int,
    output_tokens: int,
    task_type: str = "chat",
    source: str = "claude",
) -> dict[str, Any]:
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "source": source,
        "task_type": task_type,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": round(estimate_cost_usd(input_tokens, output_tokens), 6)
        if source == "claude"
        else 0.0,
    }
    # Pfad genau EINMAL lesen (siehe self_optimize._append, 2026-09-25): Lesen und
    # Schreiben dürfen nie in verschiedenen Dateien landen.
    path = TOKENS_PATH
    try:
        with _lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            data: list[dict[str, Any]] = []
            unreadable = False
            if path.exists():
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    unreadable = True
            if unreadable or not isinstance(data, list):
                # Unlesbar/kein Array: aufbewahren statt überschreiben.
                try:
                    path.replace(path.with_name(f"{path.name}.unreadable-{datetime.now().strftime('%Y%m%d-%H%M%S')}"))
                except OSError:
                    pass
                data = []
            data.append(entry)
            path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
    except OSError as exc:
        logger.warning("Konnte Token-Log nicht schreiben: %s", exc)
    return entry


def today_cost_usd() -> float:
    if not TOKENS_PATH.exists():
        return 0.0
    try:
        data = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return 0.0
    today = datetime.now(timezone.utc).date().isoformat()
    return round(
        sum(
            e.get("cost_usd", 0.0)
            for e in data
            if isinstance(e, dict) and str(e.get("timestamp", "")).startswith(today)
        ),
        6,
    )


def _load_entries() -> list[dict[str, Any]]:
    if not TOKENS_PATH.exists():
        return []
    try:
        data = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def weekly_report(days: int = 7) -> dict[str, Any]:
    """
    Zieldatei 9.4 — Wochenbericht über lokale vs. API-Nutzung der letzten
    `days` Tage (Standard 7, für den Freitags-Job siehe main.py).

    'saved_usd'/'saved_eur': was die LOKAL beantworteten Anfragen bei
    Claude-Preisen gekostet hätten — eine Schätzung auf Basis der echten
    Ollama-Token-Zahlen (siehe local_llm_service.ask()) × Claude-Preistabelle
    oben, keine exakte Rechnung. EUR-Umrechnung über einen festen, in
    settings.json konfigurierbaren Kurs (budget.usd_to_eur_rate) — keine
    Live-Wechselkurs-Abfrage für eine grobe Schätzung.

    Kein Absturz bei kaputtem/fehlendem Log (Regel 4) — dann einfach ein
    Bericht mit lauter Nullen.
    """
    entries = _load_entries()
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    def _in_window(e: dict) -> bool:
        try:
            ts = datetime.fromisoformat(str(e.get("timestamp", "")))
        except ValueError:
            return False
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return ts >= cutoff

    recent = [e for e in entries if isinstance(e, dict) and _in_window(e)]
    local_entries = [e for e in recent if str(e.get("source", "")).startswith("ollama-")]
    claude_entries = [e for e in recent if e.get("source") == "claude"]

    total = len(recent)
    local_count = len(local_entries)
    api_count = len(claude_entries)
    local_pct = (local_count / total * 100) if total else 0.0

    saved_usd = round(
        sum(estimate_cost_usd(e.get("input_tokens", 0), e.get("output_tokens", 0)) for e in local_entries),
        4,
    )
    eur_rate = cfg_get(load_settings(), "budget.usd_to_eur_rate", 0.92)
    saved_eur = round(saved_usd * eur_rate, 2)

    message = (
        f"Diese Woche: {local_count} Anfragen lokal ({local_pct:.0f}%), "
        f"{api_count} API-Calls, ~€{saved_eur:.2f} gespart."
    )

    return {
        "total_requests": total,
        "local_requests": local_count,
        "local_pct": round(local_pct, 1),
        "api_requests": api_count,
        "saved_usd": saved_usd,
        "saved_eur": saved_eur,
        "message": message,
    }
