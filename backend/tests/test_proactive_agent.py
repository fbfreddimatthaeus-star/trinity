"""Tests für proactive_agent.py — insbesondere die neue 48h-Beobachtungsfrage
(Zieldatei Phase 6). Nutzt monkeypatch auf die self_optimize-Modulpfade,
damit nie die echten logs/memory-Dateien des Nutzers berührt werden."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from backend.services import self_optimize
from backend.services.proactive_agent import ProactiveAgent


@pytest.fixture(autouse=True)
def isolated_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(self_optimize, "INTERACTIONS_PATH", tmp_path / "interactions.json")
    monkeypatch.setattr(self_optimize, "OPTIMIZE_QUEUE_PATH", tmp_path / "optimize_queue.json")
    monkeypatch.setattr(self_optimize, "OBSERVATION_MARKER_PATH", tmp_path / "observation.json")
    yield


def _agent() -> ProactiveAgent:
    budget_guard = MagicMock()
    budget_guard.pending_voice_notice = False
    memory_service = MagicMock()
    memory_service.pending_fact_notice = None
    return ProactiveAgent({"proactive": {"enabled": True}}, budget_guard, memory_service)


def test_no_message_without_observation_period():
    assert _agent().maybe_get_message() is None


def test_no_message_before_48h_elapsed():
    self_optimize.start_observation_period()
    assert _agent().maybe_get_message() is None


def test_question_after_48h_elapsed_without_crash():
    self_optimize.start_observation_period()
    state = self_optimize.get_observation_state()
    state["started_at"] = (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat()
    self_optimize.OBSERVATION_MARKER_PATH.write_text(__import__("json").dumps(state), encoding="utf-8")

    message = _agent().maybe_get_message()
    assert message is not None
    assert "48 Stunden" in message
    assert "Absturz" not in message
    assert self_optimize.get_observation_state()["asked"] is True


def test_question_mentions_crash_loop_if_it_happened():
    self_optimize.start_observation_period()
    state = self_optimize.get_observation_state()
    state["started_at"] = (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat()
    state["crash_loop_reverted"] = True
    self_optimize.OBSERVATION_MARKER_PATH.write_text(__import__("json").dumps(state), encoding="utf-8")

    message = _agent().maybe_get_message()
    assert message is not None
    assert "Absturz" in message


def test_question_asked_only_once():
    self_optimize.start_observation_period()
    state = self_optimize.get_observation_state()
    state["started_at"] = (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat()
    self_optimize.OBSERVATION_MARKER_PATH.write_text(__import__("json").dumps(state), encoding="utf-8")

    agent = _agent()
    first = agent.maybe_get_message()
    second = agent.maybe_get_message()
    assert first is not None
    assert second is None  # kein zweites Mal fragen (Regel: max 1x)


def test_disabled_returns_none_even_after_48h():
    self_optimize.start_observation_period()
    state = self_optimize.get_observation_state()
    state["started_at"] = (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat()
    self_optimize.OBSERVATION_MARKER_PATH.write_text(__import__("json").dumps(state), encoding="utf-8")

    budget_guard = MagicMock()
    budget_guard.pending_voice_notice = False
    agent = ProactiveAgent({"proactive": {"enabled": False}}, budget_guard)
    assert agent.maybe_get_message() is None
