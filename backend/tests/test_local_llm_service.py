"""Tests für LocalLLMService (Ollama-Wrapper) — Regel 4: nie eine rohe
Exception, immer LocalLLMError, damit ModelRouter sauber eskalieren kann."""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
import requests

from backend.services import token_log
from backend.services.local_llm_service import LocalLLMError, LocalLLMService


@pytest.fixture(autouse=True)
def isolated_token_log(tmp_path, monkeypatch):
    """ask() loggt seit Zieldatei 9.2.9 jeden erfolgreichen lokalen Aufruf
    über token_log.log_usage() — ohne diese Isolierung würde JEDER Testlauf
    echte Einträge in logs/tokens.json schreiben und damit den echten
    Wochenbericht verfälschen (real so passiert, siehe STATUS.md Phase 9,
    bevor dieser Fixture ergänzt wurde)."""
    monkeypatch.setattr(token_log, "TOKENS_PATH", tmp_path / "tokens.json")
    yield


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


# ----------------------------------------------------------------------
# ask() loggt seit Zieldatei 9.2.9 jeden erfolgreichen Aufruf nach
# logs/tokens.json (echte Ollama-Token-Zahlen, Grundlage für den
# Wochenbericht) — und Zieldatei 9.3.11 loaded_vram_bytes() fürs
# Code-Modell-VRAM-Gate im ModelRouter.
# ----------------------------------------------------------------------
def test_ask_logs_real_token_counts_from_ollama_response():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {
        "message": {"content": "Hallo!"},
        "prompt_eval_count": 42,
        "eval_count": 7,
    }
    with patch("backend.services.local_llm_service.requests.post", return_value=resp):
        svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], task_type="reasoning")

    logged = token_log._load_entries()
    assert len(logged) == 1
    assert logged[0]["model"] == "qwen2.5:14b"
    assert logged[0]["source"] == "ollama-qwen2.5:14b"
    assert logged[0]["task_type"] == "reasoning"
    assert logged[0]["input_tokens"] == 42
    assert logged[0]["output_tokens"] == 7
    assert logged[0]["cost_usd"] == 0.0  # lokal ist immer kostenlos


def test_ask_logs_zero_tokens_when_ollama_response_lacks_counts():
    """Ollama liefert die Zählfelder nicht IMMER (z.B. ältere Versionen) —
    darf das Logging/die Antwort nicht kaputt machen (Regel 4)."""
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"message": {"content": "Hallo!"}}
    with patch("backend.services.local_llm_service.requests.post", return_value=resp):
        text = svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])
    assert text == "Hallo!"
    logged = token_log._load_entries()
    assert logged[0]["input_tokens"] == 0
    assert logged[0]["output_tokens"] == 0


def test_ask_default_task_type_is_chat_when_not_specified():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"message": {"content": "Hallo!"}}
    with patch("backend.services.local_llm_service.requests.post", return_value=resp):
        svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])
    assert token_log._load_entries()[0]["task_type"] == "chat"


def test_ask_failure_does_not_log_anything():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.post", side_effect=requests.ConnectionError("down")):
        with pytest.raises(LocalLLMError):
            svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])
    assert token_log._load_entries() == []


def test_ask_still_returns_text_even_if_logging_itself_raises():
    """Regel 4: ein Logging-Fehler darf nie die eigentliche Antwort verhindern."""
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"message": {"content": "Hallo!"}}
    with patch("backend.services.local_llm_service.requests.post", return_value=resp):
        with patch("backend.services.local_llm_service.token_log.log_usage", side_effect=RuntimeError("disk voll")):
            text = svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])
    assert text == "Hallo!"


# ----------------------------------------------------------------------
# loaded_vram_bytes()
# ----------------------------------------------------------------------
def test_loaded_vram_bytes_false_when_disabled():
    svc = make_service(enabled=False)
    assert svc.loaded_vram_bytes() == 0


def test_loaded_vram_bytes_sums_all_loaded_models():
    svc = make_service()
    resp = MagicMock()
    resp.ok = True
    resp.json.return_value = {"models": [{"size_vram": 15_000_000_000}, {"size_vram": 500_000_000}]}
    with patch("backend.services.local_llm_service.requests.get", return_value=resp):
        assert svc.loaded_vram_bytes() == 15_500_000_000


def test_loaded_vram_bytes_zero_on_request_exception():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.get", side_effect=requests.Timeout("slow")):
        assert svc.loaded_vram_bytes() == 0


def test_loaded_vram_bytes_zero_when_nothing_loaded():
    svc = make_service()
    resp = MagicMock()
    resp.ok = True
    resp.json.return_value = {"models": []}
    with patch("backend.services.local_llm_service.requests.get", return_value=resp):
        assert svc.loaded_vram_bytes() == 0


# ----------------------------------------------------------------------
# unload_model() — Block C1 Vision: LLaVA gezielt entladen, ohne wie
# unload_all() ALLE geladenen Modelle mitzureißen.
# ----------------------------------------------------------------------
def test_unload_model_false_when_disabled():
    svc = make_service(enabled=False)
    assert svc.unload_model("llava:13b") is False


def test_unload_model_stops_only_the_named_model():
    svc = make_service()
    with patch("subprocess.run") as mock_run:
        assert svc.unload_model("llava:13b") is True
    mock_run.assert_called_once_with(["ollama", "stop", "llava:13b"], capture_output=True, timeout=15, check=False)


def test_unload_model_returns_false_on_failure_without_crashing():
    svc = make_service()
    with patch("subprocess.run", side_effect=OSError("boom")):
        assert svc.unload_model("llava:13b") is False


# ----------------------------------------------------------------------
# ask() Streaming (on_chunk) — Block A1
# ----------------------------------------------------------------------
def _stream_lines(*objs) -> list[bytes]:
    return [json.dumps(o).encode("utf-8") for o in objs]


def test_ask_streaming_calls_on_chunk_per_fragment_and_returns_full_text():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.iter_lines.return_value = _stream_lines(
        {"message": {"content": "Hall"}, "done": False},
        {"message": {"content": "o"}, "done": False},
        {"message": {"content": "!"}, "done": True, "prompt_eval_count": 5, "eval_count": 2},
    )
    received = []
    with patch("backend.services.local_llm_service.requests.post", return_value=resp) as mock_post:
        text = svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], on_chunk=received.append)

    assert text == "Hallo!"
    assert received == ["Hall", "o", "!"]
    assert mock_post.call_args.kwargs["json"]["stream"] is True
    assert mock_post.call_args.kwargs["stream"] is True


def test_ask_streaming_logs_tokens_from_final_line():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.iter_lines.return_value = _stream_lines(
        {"message": {"content": "Hi"}, "done": False},
        {"message": {"content": ""}, "done": True, "prompt_eval_count": 42, "eval_count": 7},
    )
    with patch("backend.services.local_llm_service.requests.post", return_value=resp):
        svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], on_chunk=lambda d: None)

    logged = token_log._load_entries()
    assert logged[0]["input_tokens"] == 42
    assert logged[0]["output_tokens"] == 7


def test_ask_streaming_raises_local_llm_error_when_no_content_received():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.iter_lines.return_value = _stream_lines({"message": {"content": ""}, "done": True})
    with patch("backend.services.local_llm_service.requests.post", return_value=resp):
        with pytest.raises(LocalLLMError):
            svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], on_chunk=lambda d: None)


def test_ask_streaming_raises_local_llm_error_on_connection_failure():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.post", side_effect=requests.ConnectionError("down")):
        with pytest.raises(LocalLLMError):
            svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], on_chunk=lambda d: None)


def test_ask_streaming_survives_broken_on_chunk_callback():
    """Regel 4: ein kaputter Callback darf den Stream nicht abwürgen."""
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.iter_lines.return_value = _stream_lines(
        {"message": {"content": "Hallo"}, "done": True, "prompt_eval_count": 1, "eval_count": 1}
    )

    def broken(_delta):
        raise RuntimeError("Renderer explodiert")

    with patch("backend.services.local_llm_service.requests.post", return_value=resp):
        text = svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], on_chunk=broken)
    assert text == "Hallo"


def test_ask_without_on_chunk_sends_stream_false_unchanged():
    """Normalfall bleibt exakt der bisherige, nicht-streamende Request."""
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"message": {"content": "Hallo!"}}
    with patch("backend.services.local_llm_service.requests.post", return_value=resp) as mock_post:
        svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])
    assert mock_post.call_args.kwargs["json"]["stream"] is False
    assert "stream" not in mock_post.call_args.kwargs


# ----------------------------------------------------------------------
# ask() `timeout`-Override (STATUS.md "Bekannte Probleme": lokaler 40s-
# Standard ist für Selbstentwicklungs-Prompts real zu knapp) — nur für
# diesen einen Aufruf, überschreibt nicht den konfigurierten Standard.
# ----------------------------------------------------------------------
def test_ask_uses_configured_timeout_by_default():
    svc = make_service(timeout_seconds=5)
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"message": {"content": "Hallo!"}}
    with patch("backend.services.local_llm_service.requests.post", return_value=resp) as mock_post:
        svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])
    assert mock_post.call_args.kwargs["timeout"] == 5


def test_ask_timeout_override_replaces_configured_value_for_this_call_only():
    svc = make_service(timeout_seconds=5)
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"message": {"content": "Hallo!"}}
    with patch("backend.services.local_llm_service.requests.post", return_value=resp) as mock_post:
        svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], timeout=180)
    assert mock_post.call_args.kwargs["timeout"] == 180
    assert svc.timeout == 5  # der konfigurierte Standard selbst bleibt unverändert
