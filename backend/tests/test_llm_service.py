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
    settings = {"anthropic": {"api_key": api_key, "model": "claude-sonnet-4-6"}}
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
