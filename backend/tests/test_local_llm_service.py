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
    # seit der Testkampagne 2026-09-25 mit festem num_ctx (sonst lädt Ollama bei der ersten echten Anfrage neu)
    assert sent == {"model": "qwen2.5:14b", "keep_alive": "30m", "options": {"num_ctx": 16384, "use_mmap": False}}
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


# ----------------------------------------------------------------------
# Beta-Vorbereitung 1.3/1.4/1.6 — Fehlerarten, Ollama-Health, RAM-Schutz
# ----------------------------------------------------------------------
from backend.services import memory_guard as _mg  # noqa: E402
from backend.services.local_llm_service import LocalLLMMemoryError, model_installed  # noqa: E402


def _chat_ok(text="Hallo"):
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"message": {"content": text}}
    return resp


def _ps_response(loaded):
    resp = MagicMock(ok=True)
    resp.json.return_value = {"models": [{"name": name} for name in loaded]}
    return resp


@pytest.mark.parametrize(
    "exc, kind",
    [
        (requests.ConnectionError("down"), "unreachable"),
        (requests.ConnectTimeout("Verbindung zu langsam"), "unreachable"),
        (requests.ReadTimeout("Antwort dauert zu lange"), "timeout"),
    ],
)
def test_error_kind_is_classified(exc, kind):
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.post", side_effect=exc):
        with pytest.raises(LocalLLMError) as info:
            svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])
    assert info.value.kind == kind


def test_http_404_is_classified_as_missing_model():
    svc = make_service()
    bad = MagicMock()
    bad.raise_for_status.side_effect = requests.HTTPError("404", response=MagicMock(status_code=404))
    with patch("backend.services.local_llm_service.requests.post", return_value=bad):
        with pytest.raises(LocalLLMError) as info:
            svc.ask("gibt-es-nicht:1b", "system", [{"role": "user", "content": "hi"}])
    assert info.value.kind == "model_missing"


def test_disabled_and_unknown_errors_have_their_own_kind():
    assert make_service(enabled=False)._emit is not None
    with pytest.raises(LocalLLMError) as info:
        make_service(enabled=False).ask("m", "s", [])
    assert info.value.kind == "disabled"
    assert LocalLLMError("egal").kind == "other"


def test_streaming_errors_are_classified_too():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.post", side_effect=requests.ReadTimeout("zu lange")):
        with pytest.raises(LocalLLMError) as info:
            svc.ask("qwen2.5:14b", "s", [{"role": "user", "content": "hi"}], on_chunk=lambda _t: None)
    assert info.value.kind == "timeout"


@pytest.mark.parametrize(
    "name, installed, expected",
    [
        ("qwen2.5:14b", ["qwen2.5:14b", "llava:13b"], True),
        ("qwen2.5:14b", ["qwen2.5:7b"], False),
        ("llava", ["llava:latest"], True),        # Name ohne Tag meint :latest
        ("llava", ["llava:13b"], False),
        ("qwen2.5:14b", [], False),
        ("", ["qwen2.5:14b"], False),
    ],
)
def test_model_installed_matching(name, installed, expected):
    assert model_installed(name, installed) is expected


# ---- health() ----
def test_health_reports_reachable_with_models():
    svc = make_service()
    resp = MagicMock(ok=True)
    resp.json.return_value = {"models": [{"name": "qwen2.5:14b"}, {"name": "llava:13b"}]}
    with patch("backend.services.local_llm_service.requests.get", return_value=resp):
        assert svc.health() == {"enabled": True, "reachable": True, "models": ["qwen2.5:14b", "llava:13b"]}


def test_health_reports_unreachable_without_raising():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.get", side_effect=requests.ConnectionError("aus")):
        assert svc.health() == {"enabled": True, "reachable": False, "models": []}


def test_health_treats_error_status_and_garbage_json_as_unreachable():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.get", return_value=MagicMock(ok=False)):
        assert svc.health()["reachable"] is False
    broken = MagicMock(ok=True)
    broken.json.side_effect = ValueError("kein JSON")
    with patch("backend.services.local_llm_service.requests.get", return_value=broken):
        assert svc.health()["reachable"] is False


def test_health_when_local_llm_disabled_never_calls_ollama():
    svc = make_service(enabled=False)
    with patch("backend.services.local_llm_service.requests.get") as mock_get:
        assert svc.health() == {"enabled": False, "reachable": False, "models": []}
    mock_get.assert_not_called()


# ---- RAM-Schutz (1.6) ----
def make_guarded(free_gb, loaded=(), **guard_settings):
    svc = make_service()
    svc.memory_guard = _mg.MemoryGuard({"memory_guard": {"enabled": True, **guard_settings}})
    svc.memory_guard.available_gb = lambda: free_gb
    events = []
    svc.on_event = lambda code, **details: events.append((code, details))
    return svc, events


def test_guard_aborts_loading_below_2_gb_and_never_calls_chat():
    svc, events = make_guarded(1.2)
    with patch("backend.services.local_llm_service.requests.get", return_value=_ps_response([])), \
         patch("backend.services.local_llm_service.requests.post") as mock_post:
        with pytest.raises(LocalLLMMemoryError) as info:
            svc.ask("qwen2.5:14b", "s", [{"role": "user", "content": "hi"}])
    mock_post.assert_not_called()  # kein Ladeversuch -> kein OOM-Kill
    assert info.value.kind == "memory"
    assert isinstance(info.value, LocalLLMError)  # der ModelRouter fängt LocalLLMError
    assert events == [("ram_critical", {"available_gb": 1.2, "model": "qwen2.5:14b"})]


def test_guard_warns_between_2_and_4_gb_but_still_loads():
    svc, events = make_guarded(3.1)
    with patch("backend.services.local_llm_service.requests.get", return_value=_ps_response([])), \
         patch("backend.services.local_llm_service.requests.post", return_value=_chat_ok("geladen")) as mock_post:
        assert svc.ask("qwen2.5:14b", "s", [{"role": "user", "content": "hi"}]) == "geladen"
    mock_post.assert_called_once()
    assert events == [("ram_low", {"available_gb": 3.1, "model": "qwen2.5:14b"})]


def test_guard_stays_silent_with_plenty_of_ram():
    svc, events = make_guarded(9.0)
    with patch("backend.services.local_llm_service.requests.get", return_value=_ps_response([])), \
         patch("backend.services.local_llm_service.requests.post", return_value=_chat_ok()):
        svc.ask("qwen2.5:14b", "s", [{"role": "user", "content": "hi"}])
    assert events == []


def test_guard_ignores_models_that_are_already_loaded():
    """Ein geladenes Modell kostet keinen zusätzlichen Speicher — auch bei
    0,3 GB frei darf die Anfrage nicht blockiert werden."""
    svc, events = make_guarded(0.3)
    with patch("backend.services.local_llm_service.requests.get", return_value=_ps_response(["qwen2.5:14b"])), \
         patch("backend.services.local_llm_service.requests.post", return_value=_chat_ok("läuft")):
        assert svc.ask("qwen2.5:14b", "s", [{"role": "user", "content": "hi"}]) == "läuft"
    assert events == []


def test_guard_does_not_block_when_ollama_is_unreachable():
    """Antwortet /api/ps nicht, soll der eigentliche Request den echten Fehler
    ("Ollama nicht erreichbar") liefern, nicht der RAM-Guard einen falschen."""
    svc, events = make_guarded(0.3)
    with patch("backend.services.local_llm_service.requests.get", side_effect=requests.ConnectionError("aus")), \
         patch("backend.services.local_llm_service.requests.post", side_effect=requests.ConnectionError("aus")):
        with pytest.raises(LocalLLMError) as info:
            svc.ask("qwen2.5:14b", "s", [{"role": "user", "content": "hi"}])
    assert info.value.kind == "unreachable"
    assert events == []


def test_guard_is_off_by_default_and_never_queries_ps():
    svc = make_service()
    assert svc.memory_guard.enabled is False
    with patch("backend.services.local_llm_service.requests.get") as mock_get, \
         patch("backend.services.local_llm_service.requests.post", return_value=_chat_ok()):
        svc.ask("qwen2.5:14b", "s", [{"role": "user", "content": "hi"}])
    mock_get.assert_not_called()


def test_broken_event_callback_never_breaks_the_request():
    svc, _ = make_guarded(3.0)
    svc.on_event = MagicMock(side_effect=RuntimeError("Callback kaputt"))
    with patch("backend.services.local_llm_service.requests.get", return_value=_ps_response([])), \
         patch("backend.services.local_llm_service.requests.post", return_value=_chat_ok("ok")):
        assert svc.ask("qwen2.5:14b", "s", [{"role": "user", "content": "hi"}]) == "ok"

# ----------------------------------------------------------------------
# Beta 1.6 — RAM-Guard auch fuer ensure_memory_for() und warm_up()
# ----------------------------------------------------------------------
def test_ensure_memory_for_raises_when_critical_and_is_silent_when_fine():
    svc, events = make_guarded(1.0)
    with patch("backend.services.local_llm_service.requests.get", return_value=_ps_response([])):
        with pytest.raises(LocalLLMMemoryError):
            svc.ensure_memory_for("llava:13b")
    assert events[0][0] == "ram_critical"

    ok_svc, ok_events = make_guarded(9.0)
    with patch("backend.services.local_llm_service.requests.get", return_value=_ps_response([])):
        ok_svc.ensure_memory_for("llava:13b")  # kein Fehler
    assert ok_events == []


def test_warm_up_is_skipped_when_memory_is_critical():
    """Nach dem Game Modus lädt warm_up() das Modell vorab — bei knappem RAM
    darf dieses proaktive Laden nie selbst das Problem auslösen."""
    svc, events = make_guarded(0.8)
    with patch("backend.services.local_llm_service.requests.get", return_value=_ps_response([])), \
         patch("backend.services.local_llm_service.requests.post") as mock_post:
        assert svc.warm_up("qwen2.5:14b") is False
    mock_post.assert_not_called()


def test_warm_up_still_works_normally_with_enough_memory():
    svc, _ = make_guarded(9.0)
    with patch("backend.services.local_llm_service.requests.get", return_value=_ps_response([])), \
         patch("backend.services.local_llm_service.requests.post", return_value=MagicMock(ok=True)) as mock_post:
        assert svc.warm_up("qwen2.5:14b") is True
    mock_post.assert_called_once()


# ----------------------------------------------------------------------
# Beta 3.3 — Token-Zahlen der letzten Antwort (last_usage), thread-lokal
# ----------------------------------------------------------------------
def _ollama_reply(text="Hallo!", prompt=42, evaluated=7):
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"message": {"content": text}, "prompt_eval_count": prompt, "eval_count": evaluated}
    return resp


def test_last_usage_reports_the_real_ollama_token_counts():
    svc = make_service()
    assert svc.last_usage() is None   # noch nichts gefragt
    with patch("backend.services.local_llm_service.requests.post", return_value=_ollama_reply()):
        svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])
    assert svc.last_usage() == {"input": 42, "output": 7}


def test_last_usage_works_for_streaming_answers_too():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.iter_lines.return_value = _stream_lines(
        {"message": {"content": "Hi"}, "done": False},
        {"message": {"content": ""}, "done": True, "prompt_eval_count": 30, "eval_count": 9},
    )
    with patch("backend.services.local_llm_service.requests.post", return_value=resp):
        svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], on_chunk=lambda d: None)
    assert svc.last_usage() == {"input": 30, "output": 9}


def test_last_usage_carries_the_generation_time_without_loading():
    # Deep Local (2026-11-25): gemessene Token/s aus Ollamas eval_duration (ns), nicht aus der Gesamtzeit
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.iter_lines.return_value = _stream_lines(
        {"message": {"content": "Hi"}, "done": False},
        {"message": {"content": ""}, "done": True, "prompt_eval_count": 30, "eval_count": 9,
         "eval_duration": 3_000_000_000, "load_duration": 20_000_000_000},
    )
    with patch("backend.services.local_llm_service.requests.post", return_value=resp):
        svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], cancel=lambda: False)
    assert svc.last_usage() == {"input": 30, "output": 9, "eval_seconds": 3.0}


def test_last_usage_is_cleared_when_the_next_call_fails():
    """Sonst würde eine gescheiterte Antwort die Zahlen der vorigen tragen."""
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.post", return_value=_ollama_reply()):
        svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])
    with patch("backend.services.local_llm_service.requests.post", side_effect=requests.ConnectionError("down")):
        with pytest.raises(LocalLLMError):
            svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}])
    assert svc.last_usage() is None


def test_last_usage_missing_or_garbage_counts_become_zero_not_a_crash():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"message": {"content": "Hi"}, "prompt_eval_count": None, "eval_count": "kaputt"}
    with patch("backend.services.local_llm_service.requests.post", return_value=resp):
        assert svc.ask("m", "system", [{"role": "user", "content": "hi"}]) == "Hi"
    assert svc.last_usage() == {"input": 0, "output": 0}


def test_last_usage_belongs_to_the_calling_thread_only():
    """Stufe 1 und Stufe 2 fragen aus verschiedenen Threads gleichzeitig."""
    import threading

    svc = make_service()
    seen = {}

    def other():
        with patch("backend.services.local_llm_service.requests.post", return_value=_ollama_reply(prompt=1, evaluated=1)):
            svc.ask("m", "system", [{"role": "user", "content": "hi"}])
        seen["other"] = svc.last_usage()

    with patch("backend.services.local_llm_service.requests.post", return_value=_ollama_reply(prompt=100, evaluated=50)):
        svc.ask("m", "system", [{"role": "user", "content": "hi"}])
    thread = threading.Thread(target=other)
    thread.start()
    thread.join()
    assert seen["other"] == {"input": 1, "output": 1}
    assert svc.last_usage() == {"input": 100, "output": 50}   # der andere Thread hat sie nicht überschrieben


def test_last_usage_returns_a_copy():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.post", return_value=_ollama_reply()):
        svc.ask("m", "system", [{"role": "user", "content": "hi"}])
    svc.last_usage()["input"] = 999
    assert svc.last_usage()["input"] == 42


# ---- 2026-09-26 (STATUS.md B2): der RAM-Schutz kennt die Modellgröße aus /api/tags ----
def _tags_and_ps(url, **kwargs):
    resp = MagicMock(ok=True)
    if url.endswith("/api/tags"):
        resp.json.return_value = {"models": [{"name": "qwen2.5:0.5b", "size": int(0.4 * 1024 ** 3)},
                                             {"name": "qwen2.5:14b", "size": 9 * 1024 ** 3}]}
    else:
        resp.json.return_value = {"models": []}
    return resp


def test_the_small_reflex_model_loads_with_1_5_gb_free_the_14b_does_not():
    svc, events = make_guarded(1.5)
    ok = MagicMock(ok=True)
    ok.json.return_value = {"message": {"content": "hi"}, "prompt_eval_count": 1, "eval_count": 1}
    with patch("backend.services.local_llm_service.requests.get", side_effect=_tags_and_ps), \
         patch("backend.services.local_llm_service.requests.post", return_value=ok) as mock_post:
        assert svc.ask("qwen2.5:0.5b", "s", [{"role": "user", "content": "hi"}]) == "hi"
        with pytest.raises(LocalLLMMemoryError):
            svc.ask("qwen2.5:14b", "s", [{"role": "user", "content": "hi"}])
    assert mock_post.call_count == 1
    assert svc.model_size_gb("qwen2.5:14b") == pytest.approx(9.0)
    assert svc.model_size_gb("gibt-es-nicht") is None


def test_an_unreachable_model_list_falls_back_to_the_fixed_thresholds():
    svc, _ = make_guarded(1.5)

    def get(url, **kwargs):
        if url.endswith("/api/tags"):
            raise requests.ConnectionError("weg")
        return _ps_response([])
    with patch("backend.services.local_llm_service.requests.get", side_effect=get), \
         patch("backend.services.local_llm_service.requests.post") as mock_post:
        with pytest.raises(LocalLLMMemoryError):
            svc.ask("qwen2.5:0.5b", "s", [{"role": "user", "content": "hi"}])
    mock_post.assert_not_called()


def test_models_load_without_mmap_unless_configured():
    """4.7 (2026-09-27, gemessen): mit mmap belegte ein geladenes 14B-Modell ~9 GB System-RAM, ohne ~1 GB."""
    assert LocalLLMService({})._options() == {"num_ctx": 16384, "use_mmap": False}
    assert LocalLLMService({"local_llm": {"use_mmap": True}})._options({"temperature": 0}) == {
        "num_ctx": 16384, "use_mmap": True, "temperature": 0}


# ----------------------------------------------------------------------
# cancel (2026-09-27): Hintergrundarbeit gibt Ollama sofort frei, wenn der Nutzer kommt
# ----------------------------------------------------------------------
def test_cancel_before_the_call_never_reaches_ollama():
    svc = make_service()
    with patch("backend.services.local_llm_service.requests.post") as post:
        with pytest.raises(LocalLLMError) as info:
            svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], cancel=lambda: True)
    assert info.value.kind == "cancelled"
    post.assert_not_called()


def test_cancel_mid_stream_closes_the_connection():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.iter_lines.return_value = _stream_lines(
        {"message": {"content": "Erst"}, "done": False},
        {"message": {"content": " dann"}, "done": False},
        {"message": {"content": " mehr"}, "done": True},
    )
    seen = []

    def cancel():
        seen.append(1)
        return len(seen) > 2                       # ab dem zweiten Fragment ist der Nutzer da
    with patch("backend.services.local_llm_service.requests.post", return_value=resp) as post:
        with pytest.raises(LocalLLMError) as info:
            svc.ask("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], cancel=cancel)
    assert info.value.kind == "cancelled"
    assert post.call_args.kwargs["json"]["stream"] is True      # auch ohne on_chunk gestreamt
    resp.close.assert_called_once()


def test_an_untriggered_cancel_returns_the_full_answer():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.iter_lines.return_value = _stream_lines({"message": {"content": "Fertig."}, "done": True})
    with patch("backend.services.local_llm_service.requests.post", return_value=resp):
        assert svc.ask("m", "s", [{"role": "user", "content": "x"}], cancel=lambda: False) == "Fertig."


# Grenztest 2026-11-02 (echt): der Ollama-Server hing nach dem Hochfahren — jeder Zug wartete ~10 s auf
# Verbindungsfehler (qwen und llama, je /api/ps und /api/chat), bevor Groq antwortete. Nach einem „nicht erreichbar“
# überspringt der Dienst weitere Versuche für local_llm.unreachable_skip_seconds sofort; ein erfolgreicher
# Health-Check hebt die Sperre auf.
def test_unreachable_ollama_is_skipped_immediately_for_the_next_calls():
    svc = make_service(unreachable_skip_seconds=15)
    msgs = [{"role": "user", "content": "hi"}]
    with patch("backend.services.local_llm_service.requests.post", side_effect=requests.ConnectionError("down")) as post, \
            patch("backend.services.local_llm_service.requests.get", side_effect=requests.ConnectionError("down")):
        with pytest.raises(LocalLLMError) as first:
            svc.ask("qwen2.5:7b", "system", msgs)
        assert first.value.kind == "unreachable"
        with pytest.raises(LocalLLMError) as second:
            svc.ask("llama3.1:8b", "system", msgs)
        assert second.value.kind == "unreachable"
        assert post.call_count == 1          # der zweite Aufruf ging gar nicht mehr hinaus


def test_unreachable_skip_ends_after_the_window_and_after_a_good_health_check():
    svc = make_service(unreachable_skip_seconds=15)
    msgs = [{"role": "user", "content": "hi"}]
    ok = MagicMock(ok=True, status_code=200)
    ok.json.return_value = {"message": {"content": "Hallo"}, "models": [{"name": "qwen2.5:7b"}]}
    with patch("backend.services.local_llm_service.requests.post", side_effect=requests.ConnectionError("down")), \
            patch("backend.services.local_llm_service.requests.get", side_effect=requests.ConnectionError("down")):
        with pytest.raises(LocalLLMError):
            svc.ask("qwen2.5:7b", "system", msgs)
    with patch("backend.services.local_llm_service.requests.get", return_value=ok):
        assert svc.health()["reachable"] is True
    with patch("backend.services.local_llm_service.requests.post", return_value=ok), \
            patch("backend.services.local_llm_service.requests.get", return_value=ok):
        assert svc.ask("qwen2.5:7b", "system", msgs) == "Hallo"
    # Fenster abgelaufen: wieder ein echter Versuch
    with patch("backend.services.local_llm_service.requests.post", side_effect=requests.ConnectionError("down")), \
            patch("backend.services.local_llm_service.requests.get", side_effect=requests.ConnectionError("down")):
        with pytest.raises(LocalLLMError):
            svc.ask("qwen2.5:7b", "system", msgs)
    svc._unreachable_until = 0.0
    with patch("backend.services.local_llm_service.requests.post", return_value=ok) as post, \
            patch("backend.services.local_llm_service.requests.get", return_value=ok):
        assert svc.ask("qwen2.5:7b", "system", msgs) == "Hallo" and post.call_count == 1


def test_unreachable_skip_can_be_switched_off():
    svc = make_service(unreachable_skip_seconds=0)
    msgs = [{"role": "user", "content": "hi"}]
    with patch("backend.services.local_llm_service.requests.post", side_effect=requests.ConnectionError("down")) as post, \
            patch("backend.services.local_llm_service.requests.get", side_effect=requests.ConnectionError("down")):
        for _ in range(2):
            with pytest.raises(LocalLLMError):
                svc.ask("qwen2.5:7b", "system", msgs)
        assert post.call_count == 2
