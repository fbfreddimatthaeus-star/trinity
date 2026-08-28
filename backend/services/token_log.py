"""
token_log — gemeinsames Nutzungs-Log fuer LLMService (Claude) UND LocalLLMService
(Ollama), damit CostReportService lokale vs. API-Nutzung vergleichen kann.
Schema pro Eintrag: {timestamp, provider, model, input_tokens, output_tokens, cost_eur}
provider ist "claude" oder "local". Lokale Calls haben cost_eur=0 (real kostenlos),
werden aber mitgeloggt, um die Ersparnis zu berechnen (was haette es bei Claude gekostet).
"""
import json
import time
from pathlib import Path
from typing import Optional

from .config import get_root_dir
from .logger import get_logger

logger = get_logger("token_log")

TOKENS_LOG_PATH = get_root_dir() / "logs" / "tokens.json"


def log_usage(
    provider: str, model: str, input_tokens: int, output_tokens: int,
    cost_eur: float = 0.0,
):
    """Haengt einen Nutzungs-Eintrag an logs/tokens.json an."""
    try:
        TOKENS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "timestamp": time.time(),
            "provider": provider,
            "model": model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_eur": round(cost_eur, 6),
        }
        entries = read_all()
        entries.append(entry)
        TOKENS_LOG_PATH.write_text(
            json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as e:
        logger.warning(f"Konnte Token-Log nicht schreiben: {e}")


def read_all() -> list:
    if not TOKENS_LOG_PATH.exists():
        return []
    try:
        return json.loads(TOKENS_LOG_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, ValueError):
        return []


def read_since(timestamp: float) -> list:
    return [e for e in read_all() if e.get("timestamp", 0) >= timestamp]
