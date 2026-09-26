"""Tests für token_log.py — bisher ungetestet. Fokus auf weekly_report()
(Zieldatei 9.4), das erste, das reale Rechenlogik statt reinem
Datei-I/O enthält."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from backend.services import token_log


@pytest.fixture(autouse=True)
def isolated_tokens_path(tmp_path, monkeypatch):
    monkeypatch.setattr(token_log, "TOKENS_PATH", tmp_path / "tokens.json")
    yield


def _write_entries(entries: list[dict]) -> None:
    token_log.TOKENS_PATH.parent.mkdir(parents=True, exist_ok=True)
    token_log.TOKENS_PATH.write_text(json.dumps(entries), encoding="utf-8")


def _ts(days_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


# ----------------------------------------------------------------------
# log_usage() / today_cost_usd() — bestehendes Verhalten, bisher ungetestet
# ----------------------------------------------------------------------
def test_log_usage_claude_computes_real_cost():
    entry = token_log.log_usage(model="claude-sonnet-4-6", input_tokens=1_000_000, output_tokens=1_000_000, source="claude")
    assert entry["cost_usd"] == pytest.approx(3.0 + 15.0)


def test_log_usage_local_source_is_always_free():
    entry = token_log.log_usage(model="qwen2.5:14b", input_tokens=1_000_000, output_tokens=1_000_000, source="ollama-qwen2.5:14b")
    assert entry["cost_usd"] == 0.0


def test_log_usage_never_crashes_when_file_unwritable(monkeypatch):
    monkeypatch.setattr(token_log, "TOKENS_PATH", token_log.TOKENS_PATH.parent / "does" / "not" / "exist" / "tokens.json")
    monkeypatch.setattr(token_log.Path, "mkdir", lambda *a, **k: (_ for _ in ()).throw(OSError("no permission")))
    entry = token_log.log_usage(model="x", input_tokens=1, output_tokens=1, source="claude")
    assert "cost_usd" in entry  # kein Absturz (Regel 4), Rückgabe trotzdem korrekt


def test_today_cost_usd_zero_when_file_missing():
    assert token_log.today_cost_usd() == 0.0


def test_today_cost_usd_sums_only_todays_claude_entries():
    _write_entries([
        {"timestamp": datetime.now(timezone.utc).isoformat(), "cost_usd": 1.5},
        {"timestamp": _ts(2), "cost_usd": 99.0},  # zu alt, zählt nicht
    ])
    assert token_log.today_cost_usd() == 1.5


# ----------------------------------------------------------------------
# weekly_report() — Zieldatei 9.4
# ----------------------------------------------------------------------
def test_weekly_report_all_zero_when_no_log_file():
    report = token_log.weekly_report()
    assert report["total_requests"] == 0
    assert report["local_requests"] == 0
    assert report["api_requests"] == 0
    assert report["saved_eur"] == 0.0
    assert "0 Anfragen lokal (0%)" in report["message"]
    assert "0 API-Calls" in report["message"]


def test_weekly_report_counts_local_and_api_separately():
    _write_entries([
        {"timestamp": _ts(1), "source": "ollama-qwen2.5:14b", "input_tokens": 100, "output_tokens": 50},
        {"timestamp": _ts(2), "source": "ollama-deepseek-r1:14b", "input_tokens": 100, "output_tokens": 50},
        {"timestamp": _ts(3), "source": "ollama-qwen2.5-coder:14b", "input_tokens": 100, "output_tokens": 50},
        {"timestamp": _ts(1), "source": "claude", "input_tokens": 500, "output_tokens": 200},
    ])
    report = token_log.weekly_report()
    assert report["total_requests"] == 4
    assert report["local_requests"] == 3
    assert report["api_requests"] == 1
    assert report["local_pct"] == 75.0


def test_weekly_report_excludes_entries_older_than_window():
    _write_entries([
        {"timestamp": _ts(1), "source": "ollama-qwen2.5:14b", "input_tokens": 0, "output_tokens": 0},
        {"timestamp": _ts(10), "source": "ollama-qwen2.5:14b", "input_tokens": 0, "output_tokens": 0},  # außerhalb 7 Tage
    ])
    report = token_log.weekly_report()
    assert report["total_requests"] == 1


def test_weekly_report_estimates_savings_using_claude_pricing(monkeypatch):
    monkeypatch.setattr(token_log, "load_settings", lambda: {"budget": {"usd_to_eur_rate": 1.0}})
    _write_entries([
        {"timestamp": _ts(1), "source": "ollama-qwen2.5:14b", "input_tokens": 1_000_000, "output_tokens": 1_000_000},
    ])
    report = token_log.weekly_report()
    # Dieselbe Rechnung wie estimate_cost_usd(1_000_000, 1_000_000) = 3+15=18 USD
    assert report["saved_usd"] == pytest.approx(18.0)
    assert report["saved_eur"] == pytest.approx(18.0)  # Kurs 1.0 im Test


def test_weekly_report_applies_configured_eur_rate(monkeypatch):
    monkeypatch.setattr(token_log, "load_settings", lambda: {"budget": {"usd_to_eur_rate": 0.5}})
    _write_entries([
        {"timestamp": _ts(1), "source": "ollama-qwen2.5:14b", "input_tokens": 1_000_000, "output_tokens": 0},
    ])
    report = token_log.weekly_report()
    assert report["saved_usd"] == pytest.approx(3.0)
    assert report["saved_eur"] == pytest.approx(1.5)


def test_weekly_report_message_format_matches_zieldatei():
    _write_entries([
        {"timestamp": _ts(1), "source": "ollama-qwen2.5:14b", "input_tokens": 0, "output_tokens": 0},
        {"timestamp": _ts(1), "source": "ollama-qwen2.5:14b", "input_tokens": 0, "output_tokens": 0},
        {"timestamp": _ts(1), "source": "ollama-qwen2.5:14b", "input_tokens": 0, "output_tokens": 0},
        {"timestamp": _ts(1), "source": "claude", "input_tokens": 0, "output_tokens": 0},
    ])
    report = token_log.weekly_report()
    assert report["message"] == "Diese Woche: 3 Anfragen lokal (75%), 1 API-Calls, ~€0.00 gespart."


def test_weekly_report_ignores_malformed_entries_without_crashing():
    _write_entries([
        {"timestamp": "nicht-mal-ein-datum", "source": "ollama-qwen2.5:14b"},
        "kein dict, nur ein String",
        {"timestamp": _ts(1), "source": "ollama-qwen2.5:14b", "input_tokens": 10, "output_tokens": 5},
    ])
    report = token_log.weekly_report()  # darf nicht crashen (Regel 4)
    assert report["total_requests"] == 1


def test_weekly_report_broken_json_file_returns_all_zero():
    token_log.TOKENS_PATH.parent.mkdir(parents=True, exist_ok=True)
    token_log.TOKENS_PATH.write_text("{not valid json", encoding="utf-8")
    report = token_log.weekly_report()
    assert report["total_requests"] == 0


def test_weekly_report_custom_days_window():
    _write_entries([
        {"timestamp": _ts(5), "source": "ollama-qwen2.5:14b", "input_tokens": 0, "output_tokens": 0},
    ])
    assert token_log.weekly_report(days=7)["total_requests"] == 1
    assert token_log.weekly_report(days=1)["total_requests"] == 0


# ----------------------------------------------------------------------
# B-d (2026-09-26) — Kosten auch für Cloud-Provider, aus budget.prices
# ----------------------------------------------------------------------
def test_price_lookup_prefers_the_model_then_the_provider_and_never_guesses():
    prices = {"gemini": {"input_per_m": 0.3, "output_per_m": 2.5}, "openai/gpt-4o": {"input_per_m": 2.5, "output_per_m": 10}}
    assert token_log.price_for(prices, "openai", "gpt-4o") == (2.5, 10.0)
    assert token_log.price_for(prices, "gemini", "gemini-3.8-flash") == (0.3, 2.5)
    assert token_log.price_for(prices, "openai", "gpt-6-luna") is None          # kein Preis -> keine Kosten
    assert token_log.price_for({}, "groq", "x") is None and token_log.price_for(None, "groq", "x") is None
    assert token_log.price_for({"groq": {"input_per_m": "teuer"}}, "groq", "x") is None
    assert token_log.cost_with_price((0.3, 2.5), 1_000_000, 200_000) == pytest.approx(0.8)
    assert token_log.cost_with_price(None, 1_000_000, 1_000_000) == 0.0


def test_log_usage_takes_the_cost_from_the_caller():
    entry = token_log.log_usage(model="gemini-3.8-flash", input_tokens=10, output_tokens=5, source="cloud-gemini",
                                cost_usd=0.0123456789)
    assert entry["cost_usd"] == 0.012346
    assert token_log.log_usage(model="m", input_tokens=10, output_tokens=5, source="cloud-groq")["cost_usd"] == 0.0


def test_weekly_report_shows_tokens_and_costs_per_provider(monkeypatch):
    monkeypatch.setattr(token_log, "load_settings", lambda: {"budget": {"usd_to_eur_rate": 1.0,
                                                                       "prices": {"gemini": {"input_per_m": 1}}}})
    _write_entries([
        {"timestamp": _ts(1), "source": "ollama-qwen2.5:14b", "input_tokens": 0, "output_tokens": 0},
        {"timestamp": _ts(1), "source": "claude", "input_tokens": 1000, "output_tokens": 200, "cost_usd": 0.006},
        {"timestamp": _ts(1), "source": "cloud-gemini", "input_tokens": 3000, "output_tokens": 400, "cost_usd": 0.5},
        {"timestamp": _ts(2), "source": "cloud-gemini", "input_tokens": 100, "output_tokens": 0, "cost_usd": 0.25},
        {"timestamp": _ts(1), "source": "cloud-groq", "input_tokens": 50, "output_tokens": 50, "cost_usd": 0.0},
    ])
    report = token_log.weekly_report()
    assert report["api_requests"] == 4                                     # Claude + Cloud, nicht nur Claude
    assert report["providers"]["gemini"] == {"requests": 2, "input_tokens": 3100, "output_tokens": 400, "cost_usd": 0.75}
    assert report["cost_usd"] == pytest.approx(0.756) and report["cost_eur"] == pytest.approx(0.76)
    assert report["message"].endswith(
        "Kosten: Claude ~€0.01 (1200 Tokens), Gemini ~€0.75 (3500 Tokens), Groq 100 Tokens (ohne Preis).")
