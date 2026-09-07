"""Tests für self_optimize.py — Interaktions-Logging + Nightly-Analyse.
Nutzt monkeypatch auf die Modul-Pfade, damit NIE die echten logs/
interactions.json oder memory/optimize_queue.json des Nutzers berührt
werden."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.services import self_optimize


@pytest.fixture(autouse=True)
def isolated_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(self_optimize, "INTERACTIONS_PATH", tmp_path / "interactions.json")
    monkeypatch.setattr(self_optimize, "OPTIMIZE_QUEUE_PATH", tmp_path / "optimize_queue.json")
    yield


def test_log_interaction_round_trip():
    self_optimize.log_interaction("Hallo", "Hi!", intent="chat", source="ollama-qwen2.5:14b")
    entries = self_optimize._read_interactions()
    assert len(entries) == 1
    assert entries[0]["user_text"] == "Hallo"
    assert entries[0]["type"] == "interaction"


def test_log_state_transition_is_excluded_from_last_interaction_time():
    self_optimize.log_state_transition("listening")
    assert self_optimize.get_last_interaction_time() is None  # nur echte Interaktionen zählen
    self_optimize.log_interaction("Hi", "Hallo")
    assert self_optimize.get_last_interaction_time() is not None


def test_run_nightly_analysis_no_interactions_returns_none():
    assert self_optimize.run_nightly_analysis(None) is None


def test_run_nightly_analysis_without_router_uses_fallback_count_heuristic():
    self_optimize.log_interaction("a", "b", source="fallback")
    self_optimize.log_interaction("c", "d", source="ollama-qwen2.5:14b")
    suggestion = self_optimize.run_nightly_analysis(None)
    assert suggestion is not None
    assert "1 von 2" in suggestion
    queue = self_optimize._read_optimize_queue()
    assert len(queue) == 1


def test_run_nightly_analysis_without_router_and_no_fallbacks_returns_none():
    self_optimize.log_interaction("a", "b", source="ollama-qwen2.5:14b")
    assert self_optimize.run_nightly_analysis(None) is None


def test_run_nightly_analysis_with_router_uses_llm_suggestion():
    self_optimize.log_interaction("Frage", "Antwort", source="ollama-qwen2.5:14b")
    router = MagicMock()
    router.ask.return_value = {"text": "Erhöhe den Timeout auf 60s."}
    suggestion = self_optimize.run_nightly_analysis(router)
    assert suggestion == "Erhöhe den Timeout auf 60s."


def test_run_nightly_analysis_with_router_returning_kein_vorschlag():
    self_optimize.log_interaction("Frage", "Antwort")
    router = MagicMock()
    router.ask.return_value = {"text": "KEIN VORSCHLAG"}
    assert self_optimize.run_nightly_analysis(router) is None


def test_get_pending_suggestion_and_mark_mentioned():
    self_optimize.log_interaction("a", "b", source="fallback")
    self_optimize.run_nightly_analysis(None)
    pending = self_optimize.get_pending_suggestion()
    assert pending is not None
    self_optimize.mark_suggestion_mentioned(pending)
    assert self_optimize.get_pending_suggestion() is None  # nichts Unerwähntes mehr übrig
