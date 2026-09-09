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


# ----------------------------------------------------------------------
# has_loaded_models() / unload_all() / warm_up() — Phase 7.2.8/7.3 VRAM-
# Management + Game Modus.
# ----------------------------------------------------------------------
def test_has_loaded_models_false_when_disabled():
    svc = make_service(enabled=False)
    assert svc.has_loaded_models() is False


def test_has_loaded_models_false_on_request_exception():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.get", side_effect=requests.Timeout("slow")):
        assert svc.has_loaded_models() is False


def test_has_loaded_models_false_when_ps_empty():
    svc = make_service()
    resp = MagicMock()
    resp.ok = True
    resp.json.return_value = {"models": []}
    with patch("backend.services.local_llm_service.requests.get", return_value=resp):
        assert svc.has_loaded_models() is False


def test_has_loaded_models_true_when_ps_nonempty():
    svc = make_service()
    resp = MagicMock()
    resp.ok = True
    resp.json.return_value = {"models": [{"name": "qwen2.5:14b"}]}
    with patch("backend.services.local_llm_service.requests.get", return_value=resp):
        assert svc.has_loaded_models() is True


def test_unload_all_returns_empty_list_when_disabled():
    svc = make_service(enabled=False)
    assert svc.unload_all() == []


def test_unload_all_returns_empty_list_on_ps_failure():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.get", side_effect=requests.ConnectionError("down")):
        assert svc.unload_all() == []


def test_unload_all_stops_every_loaded_model():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"models": [{"name": "qwen2.5:14b"}, {"name": "deepseek-r1:14b"}]}
    with patch("backend.services.local_llm_service.requests.get", return_value=resp):
        with patch("subprocess.run") as mock_run:
            names = svc.unload_all()
    assert names == ["qwen2.5:14b", "deepseek-r1:14b"]
    assert mock_run.call_count == 2
    mock_run.assert_any_call(["ollama", "stop", "qwen2.5:14b"], capture_output=True, timeout=15, check=False)
    mock_run.assert_any_call(["ollama", "stop", "deepseek-r1:14b"], capture_output=True, timeout=15, check=False)


def test_unload_all_continues_after_one_stop_fails():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"models": [{"name": "a"}, {"name": "b"}]}
    with patch("backend.services.local_llm_service.requests.get", return_value=resp):
        with patch("subprocess.run", side_effect=[OSError("boom"), MagicMock()]) as mock_run:
            names = svc.unload_all()  # darf nicht crashen (Regel 4)
    assert names == ["a", "b"]
    assert mock_run.call_count == 2


def test_warm_up_false_when_disabled():
    svc = make_service(enabled=False)
    assert svc.warm_up("qwen2.5:14b") is False


def test_warm_up_false_on_request_exception():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.post", side_effect=requests.Timeout("slow")):
        assert svc.warm_up("qwen2.5:14b") is False


def test_warm_up_sends_keep_alive_without_prompt():
    svc = make_service()
    resp = MagicMock()
    resp.ok = True
    with patch("backend.services.local_llm_service.requests.post", return_value=resp) as mock_post:
        assert svc.warm_up("qwen2.5:14b") is True
    sent = mock_post.call_args.kwargs["json"]
    assert sent == {"model": "qwen2.5:14b", "keep_alive": "5m"}
    assert "prompt" not in sent
