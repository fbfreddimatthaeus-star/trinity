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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("trinity.token_log")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TOKENS_PATH = PROJECT_ROOT / "logs" / "tokens.json"

_lock = threading.Lock()

# Claude Sonnet 4.6 Preise (USD pro Million Tokens) — grobe Kosten-Schätzung,
# reicht für den Budget-Guard, keine exakte Abrechnung.
PRICE_PER_M_INPUT = 3.0
PRICE_PER_M_OUTPUT = 15.0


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
    try:
        with _lock:
            TOKENS_PATH.parent.mkdir(parents=True, exist_ok=True)
            data: list[dict[str, Any]] = []
            if TOKENS_PATH.exists():
                try:
                    data = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    data = []
            data.append(entry)
            TOKENS_PATH.write_text(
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
