"""Windows-Parser: nur Programme und Seiten, die im Satz vorkommen (2026-10-23, echt im Log und live gemessen).

„starte mal deinen selbstentwicklungszyklus“ wurde zu open_app „Obsidian“ — einem Beispiel aus dem Parser-Prompt.
Live mit qwen2.5:7b wählte der Parser bei 24 Läufen mit Sätzen ohne Programm 8-mal trotzdem etwas: Obsidian, Notepad,
ein YouTube-Video für „Öffne mir die Augen“ und „Trinity schließen“ für „Schließe dein Gedächtnis ab“."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from backend.agents.orchestrator import Orchestrator
from backend.services import user_messages
from backend.services.control_service import ControlService
from backend.services.windows_agent import KNOWN_APPS

UNKNOWN = "Diesen Windows-Befehl kann ich noch nicht ausführen."


def make(command: dict):
    router = MagicMock()
    router.ask.return_value = {"text": json.dumps(command), "source": "ollama-qwen2.5:7b"}
    control = ControlService(MagicMock())                          # echtes config/apps.json für die Namen
    for method in ("start_app", "close_app", "open_browser", "focus_window", "open_file"):
        setattr(control, method, MagicMock(return_value=True))
    control.close_app.return_value = "closed"
    return Orchestrator(router, MagicMock(), MagicMock(), control_service=control), control


# echte Ausgaben von qwen2.5:7b für Sätze ohne Programm (Messung 2026-10-23)
@pytest.mark.parametrize("text, command", [
    ("starte mal deinen selbstentwicklungszyklus", {"action": "open_app", "args": {"name": "Obsidian"}}),
    ("Starte mal deine Analyse", {"action": "open_app", "args": {"name": "Obsidian"}}),
    ("Starte einen neuen Versuch", {"action": "open_app", "args": {"name": "Notepad"}}),
    ("Schließe dein Gedächtnis ab", {"action": "close_app", "args": {"name": "Trinity"}}),
    ("Öffne mir die Augen", {"action": "open_url", "args": {"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}}),
])
def test_programs_and_pages_that_the_user_never_named_are_not_started(text, command):
    orch, control = make(command)
    assert orch.handle_windows(text) == UNKNOWN
    control.start_app.assert_not_called()
    control.close_app.assert_not_called()
    control.open_browser.assert_not_called()


# echte Übersetzungen des Parsers für echte Befehle — sie müssen weiter funktionieren
@pytest.mark.parametrize("text, name", [
    ("Öffne Notepad", "Notepad"),
    ("Öffne den Rechner", "Calculator"),
    ("Starte den Taschenrechner", "Calculator"),
    ("Open the calculator", "calc"),
    ("Öffne den Editor", "Notepad"),
    ("Starte Visual Studio Code", "VS Code"),
    ("Öffne Word", "Microsoft Word"),
    ("Öffne die Einstellungen", "Settings"),
    ("Öffne die Eingabeaufforderung", "cmd"),
    ("Öffne die Eingabeaufforderung", "Command Prompt"),             # live 4 von 6 Läufen
    ("Öffne den Datei-Explorer", "File Explorer"),
    ("Öffne Photoshop", "Adobe Photoshop"),
    ("Öffne Obsidian", "Obsidian"),
    ("Öffne den Browser", "Chrome"),
])
def test_named_programs_still_open_also_under_another_name(text, name):
    orch, control = make({"action": "open_app", "args": {"name": name}})
    reply = orch.handle_windows(text)
    control.start_app.assert_called_once()
    # seit 2026-10-31 öffnen bekannte Programme ohne Parser unter dem Namen aus dem Satz („Rechner“ statt „Calculator“,
    # Tagestest-Befund befehl-einstellungen) — es muss dasselbe Programm sein
    opened = control.start_app.call_args.args[0]
    assert opened == name or control.app_aliases(opened) & control.app_aliases(name), (opened, name)
    assert reply == f"{opened} geöffnet."


def test_closing_a_named_program_still_works():
    orch, control = make({"action": "close_app", "args": {"name": "Browser"}})
    assert orch.handle_windows("Schließe den Browser") == "Browser geschlossen."


@pytest.mark.parametrize("text, url", [
    ("Mach YouTube auf", "https://www.youtube.com"),
    ("Zeig mir das Wetter von morgen", "https://www.wetter.com/"),
    ("Öffne Seite example.com", "example.com"),
    ("Such im Browser nach Katzenvideos", "https://www.google.com/search?q=Katzenvideos"),
])
def test_named_pages_still_open(text, url):
    orch, control = make({"action": "open_url", "args": {"url": url}})
    assert orch.handle_windows(text) == "Im Standard-Browser geöffnet."
    control.open_browser.assert_called_once_with(url)


def test_open_the_browser_with_an_invented_page_just_opens_the_browser():
    """Live: „Öffne den Browser“ wurde zu open_url https://www.example.com."""
    orch, control = make({"action": "open_url", "args": {"url": "https://www.example.com"}})
    assert orch.handle_windows("Öffne den Browser") == "Browser geöffnet."
    control.start_app.assert_called_once_with("Browser")
    control.open_browser.assert_not_called()


def test_the_refusal_is_english_in_an_english_conversation():
    orch, _ = make({"action": "open_app", "args": {"name": "Obsidian"}})
    orch.turn_language = "en"
    assert orch.handle_windows("Start your analysis") == user_messages.to_english(UNKNOWN)


def test_aliases_come_from_apps_json_and_the_built_in_table():
    control = ControlService(MagicMock())
    assert {"rechner", "taschenrechner", "calculator", "calc"} <= control.app_aliases("Calculator")
    assert {"word", "microsoft word"} <= control.app_aliases("Microsoft Word")
    assert control.app_aliases("Gibtsnicht") == {"gibtsnicht"}


def test_settings_and_command_prompt_have_real_targets():
    assert KNOWN_APPS["einstellungen"] == KNOWN_APPS["settings"] == "ms-settings:"
    assert KNOWN_APPS["eingabeaufforderung"] == KNOWN_APPS["cmd"] == "cmd.exe"
