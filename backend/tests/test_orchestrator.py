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
        ("Zeig mir die Struktur.", "builder"),
        ("Gib mir eine Übersicht.", "builder"),
        ("Schließe den Builder.", "builder"),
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


def test_handle_builder_returns_open_action_by_default():
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    result = orch.handle_builder("Öffne den Builder.")
    assert isinstance(result, dict)
    assert result["action"] == "open"
    assert "Builder" in result["chat"]
    assert "Builder" in result["speech"]


@pytest.mark.parametrize(
    "text",
    [
        "Schließe den Builder.",
        "Schliess den Builder",
        "Verlasse den Builder.",
        "Builder schließen.",
    ],
)
def test_handle_builder_detects_close_phrases(text):
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    result = orch.handle_builder(text)
    assert result["action"] == "close"
    assert "Schließe" in result["chat"]


# ----------------------------------------------------------------------
# Zieldatei 8.4 — windows-Aktionen laufen jetzt (wenn übergeben) über
# ControlService statt WindowsAgentService direkt für open_app/switch_window,
# plus zwei neue Aktionen (open_file/open_url). control_service=None (siehe
# Standardwert im Konstruktor) muss weiterhin exakt wie vorher funktionieren
# — Regressionsschutz für Aufrufer, die den Parameter nicht kennen.
# ----------------------------------------------------------------------
def test_handle_windows_open_app_uses_control_service_when_available():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "open_app", "args": {"name": "brave"}}'}
    control = MagicMock()
    control.start_app.return_value = True
    orch = Orchestrator(router, MagicMock(), MagicMock(), control)
    reply = orch.handle_windows("Öffne Brave.")
    control.start_app.assert_called_once_with("brave")
    assert "geöffnet" in reply


def test_handle_windows_switch_window_uses_control_service_when_available():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "switch_window", "args": {"title": "Obsidian"}}'}
    control = MagicMock()
    control.focus_window.return_value = True
    orch = Orchestrator(router, MagicMock(), MagicMock(), control)
    reply = orch.handle_windows("Wechsle zu Obsidian.")
    control.focus_window.assert_called_once_with("Obsidian")
    assert reply == "Gewechselt."


def test_handle_windows_open_file_routes_to_control_service():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "open_file", "args": {"path": "C:\\\\foo.txt"}}'}
    control = MagicMock()
    control.open_file.return_value = True
    orch = Orchestrator(router, MagicMock(), MagicMock(), control)
    reply = orch.handle_windows("Öffne die Datei foo.txt.")
    control.open_file.assert_called_once_with("C:\\foo.txt")
    assert "Geöffnet" in reply


def test_handle_windows_open_url_routes_to_control_service_default_browser():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "open_url", "args": {"url": "example.com"}}'}
    control = MagicMock()
    control.open_browser.return_value = True
    orch = Orchestrator(router, MagicMock(), MagicMock(), control)
    reply = orch.handle_windows("Mach mir example.com im Browser auf.")
    control.open_browser.assert_called_once_with("example.com")
    assert "Standard-Browser" in reply


def test_handle_windows_open_file_without_control_service_reports_unavailable():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "open_file", "args": {"path": "C:\\\\foo.txt"}}'}
    orch = Orchestrator(router, MagicMock(), MagicMock())  # kein control_service
    reply = orch.handle_windows("Öffne foo.txt.")
    assert "nicht" in reply.lower()


def test_stub_handlers_never_crash_and_mention_missing_setup():
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    assert "Gmail" in orch.handle_email("Hast du Mails?")
    assert "Briefing" in orch.handle_briefing("Was steht an?")
    assert "Bildschirm" in orch.handle_stage("Projiziere das.")
