"""Tests für Orchestrator/classify_intent (siehe CLAUDE.md "Orchestrator +
Intent-Routing" + Zieldatei Block 3)."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.agents.orchestrator import Orchestrator, classify_intent


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Merk dir dass ich Kaffee mag.", "remember"),
        ("Schreib mir eine Python-Funktion die eine Liste sortiert.", "code"),
        ("Kannst du diesen Code debuggen?", "code"),
        ("Programmier mir ein kleines Skript.", "code"),
        ("Öffne den Builder.", "builder"),
        ("Zeig mir den Graphen.", "builder"),
        ("Öffne den Taschenrechner.", "windows"),
        ("Kopiere die Datei nach D:\\Backup.", "windows"),
        ("Was steht heute an?", "briefing"),
        ("Hast du neue E-Mails?", "email"),
        ("Projiziere das Bild auf den zweiten Bildschirm.", "stage"),
        ("Wie ist das Wetter heute?", "chat"),
        ("Was ist die Hauptstadt von Frankreich?", "chat"),
    ],
)
def test_classify_intent(text, expected):
    assert classify_intent(text) == expected


def test_handle_remember_extracts_fact_after_keyword():
    memory = MagicMock()
    orch = Orchestrator(MagicMock(), memory, MagicMock())
    reply = orch.handle_remember("Merk dir dass mein Lieblingsessen Pizza ist.")
    memory.append_fact.assert_called_once()
    saved_fact = memory.append_fact.call_args[0][0]
    assert "Pizza" in saved_fact
    assert "Gemerkt" in reply


def test_handle_remember_without_extractable_fact_does_not_crash():
    memory = MagicMock()
    orch = Orchestrator(MagicMock(), memory, MagicMock())
    reply = orch.handle_remember("merk dir")
    assert "nicht verstanden" in reply
    memory.append_fact.assert_not_called()


def test_handle_windows_degrades_cleanly_on_unparseable_router_json():
    router = MagicMock()
    router.ask.return_value = {"text": "Das ist kein JSON, sorry."}
    orch = Orchestrator(router, MagicMock(), MagicMock())
    reply = orch.handle_windows("Öffne irgendwas Kompliziertes.")
    assert "nicht verstanden" in reply


def test_handle_windows_rejects_unknown_action():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "delete_everything", "args": {}}'}
    orch = Orchestrator(router, MagicMock(), MagicMock())
    reply = orch.handle_windows("Lösch alles.")
    assert "kann ich noch nicht ausführen" in reply


def test_handle_windows_executes_known_action():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "open_app", "args": {"name": "notepad"}}'}
    windows_agent = MagicMock()
    windows_agent.open_app.return_value = True
    orch = Orchestrator(router, MagicMock(), windows_agent)
    reply = orch.handle_windows("Öffne Notepad.")
    windows_agent.open_app.assert_called_once_with("notepad")
    assert "geöffnet" in reply


def test_handle_windows_action_exception_does_not_propagate():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "open_app", "args": {"name": "x"}}'}
    windows_agent = MagicMock()
    windows_agent.open_app.side_effect = RuntimeError("boom")
    orch = Orchestrator(router, MagicMock(), windows_agent)
    reply = orch.handle_windows("Öffne x.")
    assert "schiefgegangen" in reply


def test_handle_code_returns_chat_and_speech_dict_task_type_code():
    router = MagicMock()
    router.ask.return_value = {"text": "```python\ndef f(): pass\n```"}
    orch = Orchestrator(router, MagicMock(), MagicMock())
    result = orch.handle_code("Schreib mir eine leere Funktion.")
    assert isinstance(result, dict)
    assert "```python" in result["chat"]
    assert "Code" in result["speech"]
    assert router.ask.call_args.kwargs.get("task_type") == "code"


def test_handle_builder_returns_confirmation_string():
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    assert "Builder" in orch.handle_builder("Öffne den Builder.")


def test_stub_handlers_never_crash_and_mention_missing_setup():
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    assert "Gmail" in orch.handle_email("Hast du Mails?")
    assert "Briefing" in orch.handle_briefing("Was steht an?")
    assert "Bildschirm" in orch.handle_stage("Projiziere das.")
