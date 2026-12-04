"""Tests für Kaltstart-Timeout-Schutz in LocalLLMService."""
from __future__ import annotations

from unittest.mock import MagicMock

from backend.services.local_llm_service import LocalLLMService


def test_cold_start_timeout_extends_during_warmup_and_resets(monkeypatch):
    svc = LocalLLMService({"local_llm": {"enabled": True, "timeout_seconds": 40, "cold_start_timeout_seconds": 150}})
    assert svc.effective_timeout() == 40.0

    observed_timeouts = []

    def fake_post(url, json=None, timeout=None):
        observed_timeouts.append((timeout, svc.is_warming_up))
        resp = MagicMock()
        resp.ok = True
        return resp

    monkeypatch.setattr("backend.services.local_llm_service.requests.post", fake_post)
    monkeypatch.setattr(svc, "ensure_memory_for", lambda model: None)

    assert svc.warm_up("qwen2.5:7b") is True
    assert observed_timeouts == [(150.0, True)]
    assert svc.is_warming_up is False
    assert svc.effective_timeout() == 40.0
