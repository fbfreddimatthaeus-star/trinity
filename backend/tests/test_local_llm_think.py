"""Denkmodus lokaler Modelle (2026-10-23, Qwen3 14B als Kandidat): Qwen3 denkt sonst vor JEDER Antwort — Sekunden
mehr im Sprachdialog, und Jevs Ein-Token-Entscheidungen bekämen Denktext statt der Antwort. Kein Ollama, kein Netz."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.services.local_llm_service import LocalLLMService


@pytest.fixture
def sent(monkeypatch):
    calls = []

    def post(url, json=None, **kwargs):
        calls.append(json)
        response = MagicMock()
        response.json.return_value = {"message": {"content": "Antwort"},
                                      "logprobs": [{"token": "A", "logprob": -0.1, "top_logprobs": []}]}
        return response
    monkeypatch.setattr("backend.services.local_llm_service.requests.post", post)
    monkeypatch.setattr(LocalLLMService, "_guard_before_load", lambda self, model: None)
    return calls


@pytest.mark.parametrize("model", ["qwen3:14b", "qwen3:8b", "deepseek-r1:14b"])
def test_thinking_models_answer_without_thinking_by_default(sent, model):
    service = LocalLLMService({})
    service.ask(model, "System", [{"role": "user", "content": "Hallo"}])
    service.first_token_distribution(model, "System", [{"role": "user", "content": "Ja oder nein?"}])
    assert [call["think"] for call in sent] == [False, False]


def test_other_models_never_get_the_field(sent):
    LocalLLMService({}).ask("qwen2.5:7b", "System", [{"role": "user", "content": "Hallo"}])
    assert "think" not in sent[0]


def test_thinking_can_be_switched_on(sent):
    LocalLLMService({"local_llm": {"think": True}}).ask("qwen3:14b", "System", [{"role": "user", "content": "Hallo"}])
    assert sent[0]["think"] is True
