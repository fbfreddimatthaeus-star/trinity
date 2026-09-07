"""Tests für LocalLLMService (Ollama-Wrapper) — Regel 4: nie eine rohe
Exception, immer LocalLLMError, damit ModelRouter sauber eskalieren kann."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from backend.services.local_llm_service import LocalLLMError, LocalLLMService


def make_service(**overrides):
    settings = {"local_llm": {"base_url": "http://localhost:11434", "enabled": True, "timeout_seconds": 5}}
    settings["local_llm"].update(overrides)
    return LocalLLMService(settings)


def test_ask_raises_local_llm_error_when_disabled():
    svc = make_service(enabled=False)
    with pytest.raises(LocalLLMError):
        svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])


def test_ask_raises_local_llm_error_on_connection_failure():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.post", side_effect=requests.ConnectionError("down")):
        with pytest.raises(LocalLLMError):
            svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])


def test_ask_raises_local_llm_error_on_empty_response_content():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"message": {"content": "   "}}
    with patch("backend.services.local_llm_service.requests.post", return_value=resp):
        with pytest.raises(LocalLLMError):
            svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])


def test_ask_returns_stripped_text_on_success():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"message": {"content": "  Hallo!  "}}
    with patch("backend.services.local_llm_service.requests.post", return_value=resp) as mock_post:
        text = svc.ask("qwen2.5:14b", "system-prompt", [{"role": "user", "content": "hi"}])
    assert text == "Hallo!"
    # system_prompt wird als erste Nachricht mitgeschickt (role=system)
    sent_messages = mock_post.call_args.kwargs["json"]["messages"]
    assert sent_messages[0] == {"role": "system", "content": "system-prompt"}


def test_is_reachable_false_when_disabled():
    svc = make_service(enabled=False)
    assert svc.is_reachable() is False


def test_is_reachable_false_on_request_exception():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.get", side_effect=requests.Timeout("slow")):
        assert svc.is_reachable() is False


def test_is_reachable_true_on_ok_response():
    svc = make_service()
    resp = MagicMock()
    resp.ok = True
    with patch("backend.services.local_llm_service.requests.get", return_value=resp):
        assert svc.is_reachable() is True
