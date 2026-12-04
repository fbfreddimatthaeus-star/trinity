"""Tests für neue Settings-UI-Schlüssel, Budget-Preise und RAM-Fallback."""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from backend.main import PANEL_SETTINGS, PANEL_WS_HANDLERS, TrinityCore, panel_setting_value
from backend.services.memory_guard import MemoryGuard


@pytest.mark.parametrize(
    "key,value,expected_ok,expected_val",
    [
        ("local_llm.model_profile", "compact_7b", True, "compact_7b"),
        ("local_llm.model_profile", "standard_14b", True, "standard_14b"),
        ("local_llm.model_profile", "invalid_99b", False, "invalid_99b"),
        ("memory_guard.auto_fallback", True, True, True),
        ("budget.daily_limit_usd", 12.5, True, 12.5),
        ("budget.daily_limit_usd", -1.0, False, -1.0),
        ("budget.daily_limit_usd", 9999.0, False, 9999.0),
        ("budget.daily_limit_usd", True, False, True),
        ("apps.search_url", "https://duckduckgo.com/?q={query}", True, "https://duckduckgo.com/?q={query}"),
        ("apps.search_url", "http://insecure.example/?q={query}", False, "http://insecure.example/?q={query}"),
        ("apps.search_url", "https://example.com/noplaceholder", False, "https://example.com/noplaceholder"),
        ("attachments.max_file_mb", 25, True, 25),
        ("attachments.max_file_mb", 0, False, 0),
        ("attachments.max_total_mb", 100, True, 100),
        ("deep_local.enabled", False, True, False),
        ("colibri.enabled", True, True, True),
        ("fugu.ensemble.number_check", True, True, True),
        ("code_agent.enabled", True, True, True),
        ("tour.enabled", False, True, False),
        ("learn.contact", "test@example.com", True, "test@example.com"),
        ("memory_explorer.enabled", True, True, True),
        ("agents.run_log_enabled", True, True, True),
        ("logs.retention_days", 30, True, 30),
    ],
)
def test_panel_setting_validation(key, value, expected_ok, expected_val):
    assert key in PANEL_SETTINGS
    ok, cleaned = panel_setting_value(key, value)
    assert ok is expected_ok
    if ok:
        assert cleaned == expected_val


def test_memory_guard_auto_fallback_emits_callback(monkeypatch):
    guard = MemoryGuard({"memory_guard": {"enabled": True, "auto_fallback": True, "warn_free_gb": 4, "abort_free_gb": 2}})
    monkeypatch.setattr(guard, "available_gb", lambda: 2.5)
    events = []
    chosen, downgraded = guard.choose_model_for_ram(
        "qwen2.5:14b", fallback_model="qwen2.5:7b", model_gb=9.0,
        on_fallback=lambda req, fb, avail: events.append((req, fb, avail)),
    )
    assert downgraded is True
    assert chosen == "qwen2.5:7b"
    assert len(events) == 1
    assert events[0][:2] == ("qwen2.5:14b", "qwen2.5:7b")


def test_budget_prices_ws_handlers(monkeypatch):
    assert PANEL_WS_HANDLERS["budget_prices_get"] == "_ws_budget_prices_get"
    assert PANEL_WS_HANDLERS["budget_prices_update"] == "_ws_budget_prices_update"

    core = TrinityCore.__new__(TrinityCore)
    core.settings = {"budget": {"daily_limit_usd": 3.0, "prices": {}}}
    replies = []

    async def fake_reply(ws, payload):
        replies.append(payload)

    core._reply = fake_reply

    async def fake_exec(fn, *args):
        return fn(*args)

    core._in_executor = fake_exec

    import backend.main as main_mod
    monkeypatch.setattr(main_mod, "update_settings", lambda patch: True)

    asyncio.run(core._ws_budget_prices_update(None, {"prices": {"openai": {"input_per_1m": 2.5, "output_per_1m": 10.0}}}))
    assert replies[-1]["ok"] is True
    assert core.settings["budget"]["prices"]["openai"]["input_per_1m"] == 2.5

    asyncio.run(core._ws_budget_prices_update(None, {"prices": {"bad provider!": {"input_per_1m": 1, "output_per_1m": 1}}}))
    assert replies[-1]["ok"] is False
