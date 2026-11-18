"""
Token-/Kosten-Log für Claude-, Cloud- und lokale Aufrufe.

B-d (2026-09-26): Cloud-Provider (source "cloud-<name>") kosten nur dann Geld im
Log, wenn in settings.json unter budget.prices ein Preis steht — Standard leer,
also 0 $ wie bisher; Preise werden nie geraten (sie ändern sich, Gratis-Kontingente
kosten nichts).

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
from backend.services import task_manager

logger = logging.getLogger("trinity.token_log")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TOKENS_PATH = PROJECT_ROOT / "logs" / "tokens.json"

_lock = threading.Lock()

# Claude Sonnet 4.6 Preise (USD pro Million Tokens) — grobe Kosten-Schätzung,
# reicht für den Budget-Guard, keine exakte Abrechnung.
PRICE_PER_M_INPUT = 3.0
PRICE_PER_M_OUTPUT = 15.0

_PROVIDER_LABELS = {
    "claude": "Claude", "openai": "OpenAI", "groq": "Groq", "mistral": "Mistral", "perplexity": "Perplexity",
    "cohere": "Cohere", "together_ai": "Together AI", "gemini": "Gemini", "openrouter": "OpenRouter",
}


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


def price_for(prices: Any, provider: str, model: str) -> tuple[float, float] | None:
    """B-d: (USD je 1 Mio. Eingabe-Tokens, je 1 Mio. Ausgabe-Tokens) aus budget.prices —
    "provider/modell" vor "provider". None = für diesen Provider steht kein Preis drin.
    Beispiel: {"gemini": {"input_per_m": 0.3, "output_per_m": 2.5},
               "openai/gpt-4o": {"input_per_m": 2.5, "output_per_m": 10}}"""
    if not isinstance(prices, dict):
        return None
    for key in (f"{provider}/{model}", provider):
        entry = prices.get(key)
        if isinstance(entry, dict):
            try:
                return (max(0.0, float(entry.get("input_per_m") or 0)), max(0.0, float(entry.get("output_per_m") or 0)))
            except (TypeError, ValueError):
                logger.warning("budget.prices.%s ist keine Zahl — Kosten 0", key)
                return None
    return None


def cost_with_price(price: tuple[float, float] | None, input_tokens: int, output_tokens: int) -> float:
    if not price:
        return 0.0
    return (as_count(input_tokens) * price[0] + as_count(output_tokens) * price[1]) / 1_000_000


def _has_price(prices: Any, provider: str) -> bool:
    return isinstance(prices, dict) and any(k == provider or str(k).startswith(provider + "/") for k in prices)


def log_usage(
    model: str,
    input_tokens: int,
    output_tokens: int,
    task_type: str = "chat",
    source: str = "claude",
    cost_usd: float | None = None,
) -> dict[str, Any]:
    """`cost_usd` (B-d): vom Aufrufer berechnete Kosten (Cloud-Provider mit Preis aus
    budget.prices). None = wie bisher: Claude nach Preistabelle oben, alles andere 0."""
    if cost_usd is None:
        cost_usd = estimate_cost_usd(input_tokens, output_tokens) if source == "claude" else 0.0
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "source": source,
        "task_type": task_type,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": round(max(0.0, float(cost_usd)), 6),
    }
    try:  # Kosten je Aufgabe (27.4) — vor _lock, ein Fehler stört das Log nie (Regel 4)
        task_id = task_manager.record_usage(input_tokens + output_tokens, entry["cost_usd"], model)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Verbrauch nicht der Aufgabe zugeordnet: %s", exc)
        task_id = None
    if task_id:
        entry["task_id"] = task_id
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
    # B-d: API-Calls = Claude UND Cloud-Provider (vorher nur Claude).
    api_entries = [e for e in recent if e.get("source") == "claude" or str(e.get("source", "")).startswith("cloud-")]

    total = len(recent)
    local_count = len(local_entries)
    api_count = len(api_entries)
    local_pct = (local_count / total * 100) if total else 0.0

    saved_usd = round(
        sum(estimate_cost_usd(e.get("input_tokens", 0), e.get("output_tokens", 0)) for e in local_entries),
        4,
    )
    settings = load_settings()
    eur_rate = cfg_get(settings, "budget.usd_to_eur_rate", 0.92)
    saved_eur = round(saved_usd * eur_rate, 2)

    providers: dict[str, dict[str, Any]] = {}
    for e in api_entries:
        source = str(e.get("source"))
        name = "claude" if source == "claude" else source[len("cloud-"):]
        row = providers.setdefault(name, {"requests": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0})
        row["requests"] += 1
        row["input_tokens"] += as_count(e.get("input_tokens"))
        row["output_tokens"] += as_count(e.get("output_tokens"))
        try:
            row["cost_usd"] += max(0.0, float(e.get("cost_usd") or 0))
        except (TypeError, ValueError):
            pass
    for row in providers.values():
        row["cost_usd"] = round(row["cost_usd"], 4)
    cost_usd = round(sum(row["cost_usd"] for row in providers.values()), 4)

    message = (
        f"Diese Woche: {local_count} Anfragen lokal ({local_pct:.0f}%), "
        f"{api_count} API-Calls, ~€{saved_eur:.2f} gespart."
    )
    prices = cfg_get(settings, "budget.prices", {})
    parts = []
    for name, row in sorted(providers.items()):
        tokens = row["input_tokens"] + row["output_tokens"]
        if not tokens:
            continue
        label = _PROVIDER_LABELS.get(name, name)
        if name == "claude" or _has_price(prices, name):
            parts.append(f"{label} ~€{row['cost_usd'] * eur_rate:.2f} ({tokens} Tokens)")
        else:
            parts.append(f"{label} {tokens} Tokens (ohne Preis)")
    if parts:
        message += " Kosten: " + ", ".join(parts) + "."

    return {
        "total_requests": total,
        "local_requests": local_count,
        "local_pct": round(local_pct, 1),
        "api_requests": api_count,
        "saved_usd": saved_usd,
        "saved_eur": saved_eur,
        "cost_usd": cost_usd,
        "cost_eur": round(cost_usd * eur_rate, 2),
        "providers": providers,
        "message": message,
    }
