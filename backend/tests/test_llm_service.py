"""Tests für LLMService (Claude-Wrapper, Architektur-Regel 1) — bisher ohne
eigene Testdatei, hier erstmals abgedeckt (Anlass: Block A1 Token-Streaming).
Alle Anthropic-Aufrufe werden gemockt, kein echter API-Call."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from backend.services import token_log
from backend.services.llm_service import FALLBACK_TEXT, LLMService


@pytest.fixture(autouse=True)
def isolated_token_log(tmp_path, monkeypatch):
    monkeypatch.setattr(token_log, "TOKENS_PATH", tmp_path / "tokens.json")
    yield


def make_service(api_key="sk-ant-echt-genug-um-nicht-platzhalter-zu-sein", budget_guard=None):
    settings = {"anthropic": {"api_key": api_key, "model": "claude-sonnet-4-6"},
                "data_gate": {"allow_conversation": True}}   # Verkabelung testen, nicht die Schleuse (test_data_gate.py)
    return LLMService(settings, budget_guard=budget_guard)


def _text_block(text: str):
    block = MagicMock()
    block.type = "text"
    block.text = text
    return block


# ----------------------------------------------------------------------
# Nicht-Streaming (on_chunk=None) — unverändertes Verhalten
# ----------------------------------------------------------------------
def test_ask_returns_fallback_when_not_configured():
    svc = make_service(api_key="sk-ant-DEIN-KEY")  # Platzhalter -> nicht konfiguriert
    assert svc.ask("system", [{"role": "user", "content": "hi"}]) == FALLBACK_TEXT


def test_ask_returns_text_on_success():
    svc = make_service()
    response = MagicMock()
    response.content = [_text_block("Hallo!")]
    response.usage.input_tokens = 10
    response.usage.output_tokens = 3
    svc._client.messages.create = MagicMock(return_value=response)
    assert svc.ask("system", [{"role": "user", "content": "hi"}]) == "Hallo!"


def test_ask_returns_fallback_on_api_error():
    svc = make_service()
    svc._client.messages.create = MagicMock(side_effect=RuntimeError("API down"))
    assert svc.ask("system", [{"role": "user", "content": "hi"}]) == FALLBACK_TEXT


def test_ask_returns_fallback_when_budget_exhausted():
    guard = MagicMock()
    guard.claude_allowed.return_value = False
    svc = make_service(budget_guard=guard)
    svc._client.messages.create = MagicMock()
    assert svc.ask("system", [{"role": "user", "content": "hi"}]) == FALLBACK_TEXT
    svc._client.messages.create.assert_not_called()


# ----------------------------------------------------------------------
# Streaming (on_chunk gesetzt) — Block A1
# ----------------------------------------------------------------------
def _make_stream_context(deltas: list[str], input_tokens=10, output_tokens=3):
    """Baut ein Objekt nach, das `with client.messages.stream(...) as stream:`
    zurückgibt — `text_stream` ist iterierbar, `get_final_message()` liefert
    das Usage-Objekt, exakt wie die echte Anthropic-SDK-Streaming-API."""
    final_message = MagicMock()
    final_message.usage.input_tokens = input_tokens
    final_message.usage.output_tokens = output_tokens

    stream_obj = MagicMock()
    stream_obj.text_stream = iter(deltas)
    stream_obj.get_final_message.return_value = final_message

    ctx = MagicMock()
    ctx.__enter__.return_value = stream_obj
    ctx.__exit__.return_value = False
    return ctx


def test_ask_streams_deltas_to_on_chunk_and_returns_full_text():
    svc = make_service()
    svc._client.messages.stream = MagicMock(return_value=_make_stream_context(["Hall", "o", "!"]))

    received = []
    text = svc.ask("system", [{"role": "user", "content": "hi"}], on_chunk=received.append)

    assert text == "Hallo!"
    assert received == ["Hall", "o", "!"]


def test_ask_streaming_logs_final_usage_tokens():
    svc = make_service()
    svc._client.messages.stream = MagicMock(return_value=_make_stream_context(["Hi"], input_tokens=42, output_tokens=7))

    svc.ask("system", [{"role": "user", "content": "hi"}], on_chunk=lambda d: None)

    logged = token_log._load_entries()
    assert logged[0]["input_tokens"] == 42
    assert logged[0]["output_tokens"] == 7
    assert logged[0]["source"] == "claude"


def test_ask_not_configured_calls_on_chunk_once_with_fallback():
    svc = make_service(api_key="sk-ant-DEIN-KEY")
    received = []
    text = svc.ask("system", [{"role": "user", "content": "hi"}], on_chunk=received.append)
    assert text == FALLBACK_TEXT
    assert received == [FALLBACK_TEXT]


def test_ask_streaming_error_calls_on_chunk_with_fallback_and_returns_it():
    svc = make_service()
    svc._client.messages.stream = MagicMock(side_effect=RuntimeError("connection dropped"))
    received = []
    text = svc.ask("system", [{"role": "user", "content": "hi"}], on_chunk=received.append)
    assert text == FALLBACK_TEXT
    assert received == [FALLBACK_TEXT]


def test_ask_streaming_survives_broken_on_chunk_callback():
    """Regel 4: ein kaputter Callback darf den Stream/die Antwort nicht kippen."""
    svc = make_service()
    svc._client.messages.stream = MagicMock(return_value=_make_stream_context(["Hallo"]))

    def broken(_delta):
        raise RuntimeError("Renderer explodiert")

    text = svc.ask("system", [{"role": "user", "content": "hi"}], on_chunk=broken)
    assert text == "Hallo"


def test_ask_without_on_chunk_never_calls_stream_api():
    """Normalfall bleibt exakt der bisherige, nicht-streamende Aufruf."""
    svc = make_service()
    response = MagicMock()
    response.content = [_text_block("Hallo!")]
    response.usage.input_tokens = 10
    response.usage.output_tokens = 3
    svc._client.messages.create = MagicMock(return_value=response)
    svc._client.messages.stream = MagicMock()

    svc.ask("system", [{"role": "user", "content": "hi"}])

    svc._client.messages.create.assert_called_once()
    svc._client.messages.stream.assert_not_called()


# ----------------------------------------------------------------------
# Beta-Vorbereitung 1.3 — warum kam keine Claude-Antwort? (last_error/on_event)
# ----------------------------------------------------------------------
from backend.services.llm_service import _classify_api_error, is_placeholder_key  # noqa: E402


@pytest.mark.parametrize(
    "key, expected",
    [
        (None, True), ("", True), ("   ", True), ("sk-ant-DEIN-KEY", True),
        ("sk-ant-api03-abcdef", False), ("  sk-ant-api03-abcdef  ", False),
    ],
)
def test_is_placeholder_key(key, expected):
    assert is_placeholder_key(key) is expected


def _named_error(class_name, status_code=None):
    error = type(class_name, (Exception,), {})("Fehler")
    if status_code is not None:
        error.status_code = status_code
    return error


@pytest.mark.parametrize(
    "exc, kind",
    [
        (_named_error("AuthenticationError", 401), "auth"),
        (_named_error("PermissionDeniedError", 403), "auth"),
        (_named_error("SomethingElse", 401), "auth"),
        (_named_error("RateLimitError", 429), "rate_limit"),
        (_named_error("APIConnectionError"), "connection"),
        (_named_error("APITimeoutError"), "timeout"),
        (RuntimeError("unbekannt"), "error"),
    ],
)
def test_classify_api_error(exc, kind):
    assert _classify_api_error(exc) == kind


def _ask(svc):
    return svc.ask("system", [{"role": "user", "content": "hi"}])


def test_last_error_not_configured_for_placeholder_key():
    svc = make_service(api_key="sk-ant-DEIN-KEY")
    assert _ask(svc) == FALLBACK_TEXT
    assert svc.last_error == "not_configured"


def test_last_error_budget_and_event():
    guard = MagicMock()
    guard.claude_allowed.return_value = False
    svc = make_service(budget_guard=guard)
    events = []
    svc.on_event = lambda code, **details: events.append(code)
    _ask(svc)
    assert svc.last_error == "budget"
    assert events == ["budget_exhausted"]


def test_invalid_key_is_reported_as_auth_error_with_event():
    svc = make_service()
    svc._client.messages.create = MagicMock(side_effect=_named_error("AuthenticationError", 401))
    events = []
    svc.on_event = lambda code, **details: events.append(code)
    assert _ask(svc) == FALLBACK_TEXT
    assert svc.last_error == "auth"
    assert events == ["api_key_invalid"]


def test_other_api_errors_do_not_claim_the_key_is_invalid():
    svc = make_service()
    events = []
    svc.on_event = lambda code, **details: events.append(code)
    for exc, kind in ((_named_error("RateLimitError", 429), "rate_limit"),
                      (_named_error("APIConnectionError"), "connection"),
                      (RuntimeError("boom"), "error")):
        svc._client.messages.create = MagicMock(side_effect=exc)
        _ask(svc)
        assert svc.last_error == kind
    assert events == []


def test_successful_call_resets_last_error():
    svc = make_service()
    svc._client.messages.create = MagicMock(side_effect=RuntimeError("kurz weg"))
    _ask(svc)
    assert svc.last_error == "error"
    response = MagicMock()
    response.content = [_text_block("wieder da")]
    response.usage.input_tokens = 1
    response.usage.output_tokens = 1
    svc._client.messages.create = MagicMock(return_value=response)
    assert _ask(svc) == "wieder da"
    assert svc.last_error is None


def test_broken_event_callback_never_breaks_the_fallback():
    svc = make_service()
    svc._client.messages.create = MagicMock(side_effect=_named_error("AuthenticationError", 401))
    svc.on_event = MagicMock(side_effect=RuntimeError("Callback kaputt"))
    assert _ask(svc) == FALLBACK_TEXT


# ----------------------------------------------------------------------
# Beta-Vorbereitung 2.3 — available(): kann Claude JETZT antworten?
# ----------------------------------------------------------------------
def test_available_is_false_without_a_real_key():
    assert make_service(api_key="sk-ant-DEIN-KEY").available() is False


def test_available_is_true_with_a_key_and_no_budget_guard():
    assert make_service().available() is True


def test_available_follows_the_daily_budget():
    guard = MagicMock()
    svc = make_service(budget_guard=guard)
    guard.claude_allowed.return_value = True
    assert svc.available() is True
    guard.claude_allowed.return_value = False
    assert svc.available() is False


def test_available_never_calls_the_api():
    svc = make_service()
    svc._client.messages.create = MagicMock()
    svc.available()
    svc._client.messages.create.assert_not_called()


# ----------------------------------------------------------------------
# Beta 3.3 — Token-Zahlen der letzten Claude-Antwort (last_usage), thread-lokal
# ----------------------------------------------------------------------
def _claude_reply(text="Hallo!", input_tokens=120, output_tokens=30):
    response = MagicMock()
    response.content = [_text_block(text)]
    response.usage.input_tokens = input_tokens
    response.usage.output_tokens = output_tokens
    return response


def test_last_usage_reports_claude_token_counts():
    svc = make_service()
    assert svc.last_usage() is None
    svc._client.messages.create = MagicMock(return_value=_claude_reply())
    svc.ask("system", [{"role": "user", "content": "hi"}])
    assert svc.last_usage() == {"input": 120, "output": 30}


def test_last_usage_is_cleared_by_a_failing_call():
    svc = make_service()
    svc._client.messages.create = MagicMock(return_value=_claude_reply())
    svc.ask("system", [{"role": "user", "content": "hi"}])
    svc._client.messages.create = MagicMock(side_effect=RuntimeError("API down"))
    assert svc.ask("system", [{"role": "user", "content": "hi"}]) == FALLBACK_TEXT
    assert svc.last_usage() is None


def test_last_usage_is_none_without_a_key_or_with_an_exhausted_budget():
    assert make_service(api_key="sk-ant-DEIN-KEY").last_usage() is None
    guard = MagicMock()
    guard.claude_allowed.return_value = False
    svc = make_service(budget_guard=guard)
    svc.ask("system", [{"role": "user", "content": "hi"}])
    assert svc.last_usage() is None


def test_last_usage_works_for_streaming():
    svc = make_service()
    stream_cm = MagicMock()
    stream = stream_cm.__enter__.return_value
    stream.text_stream = iter(["Hal", "lo"])
    stream.get_final_message.return_value = _claude_reply(input_tokens=77, output_tokens=5)
    stream_cm.__exit__.return_value = False
    svc._client.messages.stream = MagicMock(return_value=stream_cm)
    svc.ask("system", [{"role": "user", "content": "hi"}], on_chunk=lambda d: None)
    assert svc.last_usage() == {"input": 77, "output": 5}


def test_last_usage_belongs_to_the_calling_thread_only():
    import threading

    svc = make_service()
    seen = {}
    svc._client.messages.create = MagicMock(return_value=_claude_reply(input_tokens=200, output_tokens=40))
    svc.ask("system", [{"role": "user", "content": "hi"}])

    def other():
        seen["usage"] = svc.last_usage()

    thread = threading.Thread(target=other)
    thread.start()
    thread.join()
    assert seen["usage"] is None                              # ein fremder Thread sieht die Zahlen nicht
    assert svc.last_usage() == {"input": 200, "output": 40}


# ----------------------------------------------------------------------
# B-c (2026-09-26) — Zeitlimit für Claude (vorher SDK-Standard: 600 s je Versuch)
# ----------------------------------------------------------------------
def _ok_response():
    response = MagicMock()
    response.content = [_text_block("Hallo!")]
    response.usage.input_tokens = 1
    response.usage.output_tokens = 1
    return response


def test_every_claude_call_has_a_time_limit_from_the_settings():
    svc = make_service()
    svc._client.messages.create = MagicMock(return_value=_ok_response())
    svc.ask("system", [{"role": "user", "content": "hi"}])
    assert svc._client.messages.create.call_args.kwargs["timeout"] == 60.0
    configured = LLMService({"anthropic": {"api_key": "sk-ant-echt-genug", "timeout_seconds": 25}})
    assert configured.timeout == 25.0
    for broken in ("viel", 0, -5, None):
        assert LLMService({"anthropic": {"api_key": "sk-ant-echt-genug", "timeout_seconds": broken}}).timeout == 60.0


def test_a_deadline_from_the_caller_is_kept_without_sdk_retries():
    svc = make_service()
    once = MagicMock()
    once.messages.create = MagicMock(return_value=_ok_response())
    svc._client.with_options = MagicMock(return_value=once)
    assert svc.ask("system", [{"role": "user", "content": "hi"}], timeout=12.5) == "Hallo!"
    svc._client.with_options.assert_called_once_with(max_retries=0)
    assert once.messages.create.call_args.kwargs["timeout"] == 12.5
    svc.ask("system", [{"role": "user", "content": "hi"}], timeout=500)          # nie länger als eingestellt
    assert once.messages.create.call_args.kwargs["timeout"] == 60.0


def test_the_stream_gets_the_same_time_limit():
    svc = make_service()
    svc._client.messages.stream = MagicMock(return_value=_make_stream_context(["Hi"]))
    svc.ask("system", [{"role": "user", "content": "hi"}], on_chunk=lambda text: None)
    assert svc._client.messages.stream.call_args.kwargs["timeout"] == 60.0


def test_a_claude_timeout_is_reported_as_timeout():
    svc = make_service()
    svc._client.messages.create = MagicMock(side_effect=type("APITimeoutError", (Exception,), {})("zu langsam"))
    assert svc.ask("system", [{"role": "user", "content": "hi"}]) == FALLBACK_TEXT
    assert svc.last_error == "timeout"


def test_list_models_asks_anthropic_without_retries_and_never_without_a_key():
    """B-a (2026-09-26): Vorschläge im Models-Panel, kostet keine Tokens."""
    svc = make_service()
    listing = MagicMock()
    listing.models.list.return_value = MagicMock(data=[MagicMock(id="claude-sonnet-4-6"), MagicMock(id="claude-opus-4-1")])
    svc._client.with_options = MagicMock(return_value=listing)
    assert svc.list_models(timeout=9) == ["claude-sonnet-4-6", "claude-opus-4-1"]
    svc._client.with_options.assert_called_once_with(timeout=9, max_retries=0)
    listing.models.list.assert_called_once_with(limit=100)
    with pytest.raises(RuntimeError):
        make_service(api_key="sk-ant-DEIN-KEY").list_models()
