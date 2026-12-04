"""Tests für das produktive Observability-Panel (Backend-Snapshot ohne Geheimnisse)."""
from __future__ import annotations

from types import SimpleNamespace

from backend.main import PANEL_WS_HANDLERS, TrinityCore


def test_observability_handler_registered():
    assert PANEL_WS_HANDLERS["observability_get"] == "_ws_observability_get"


def test_observability_snapshot_returns_live_data_without_secrets(monkeypatch):
    core = TrinityCore.__new__(TrinityCore)
    core.settings = {
        "budget": {"daily_limit_usd": 5.0},
        "local_llm": {"primary_model": "qwen2.5:7b"},
        "websocket": {"port": 8765},
        "dashboard": {"port": 8090},
        "anthropic": {"api_key": "sk-ant-SUPER-SECRET"},
    }
    core.budget_guard = SimpleNamespace(
        spent_today=lambda: 0.42,
        spent_pct=lambda: 8.4,
        claude_allowed=lambda: True,
    )
    core._answer_traces = [
        {"turn_id": "t1", "at": "12:00", "intent": "chat", "model": "qwen2.5:7b", "where": "lokal", "ms": 320},
        {"turn_id": "t2", "at": "12:01", "intent": "research", "model": "claude", "where": "cloud", "ms": 1100},
    ]
    core.task_manager = SimpleNamespace(list_tasks=lambda: [{"status": "running"}, {"status": "done"}])
    core._hardware_cache = {"ram_total_gb": 32, "ram_free_gb": 18, "vram_gb": 8, "gpu_name": "TestGPU"}

    snap = core._observability_snapshot()
    assert snap["type"] == "observability_info"
    assert snap["budget"]["daily_limit_usd"] == 5.0
    assert snap["budget"]["spent_today_usd"] == 0.42
    assert snap["routing"]["local_count"] == 1
    assert snap["routing"]["cloud_count"] == 1
    assert snap["runtime"]["active_tasks"] == 1
    assert snap["runtime"]["ram_total_gb"] == 32
    assert "sk-ant-SUPER-SECRET" not in str(snap)
