"""Grenztest 2026-11-02 (echt): „Kannst du mir den Explorer aufmachen?“ war kein Befehl — Groq antwortete im Chat.
Die Frageform „Kannst du (mir) X aufmachen/starten?“ ist jetzt ein Windows-Befehl wie „Mach X auf“."""
from __future__ import annotations

import pytest

from backend.agents.orchestrator import classify_intent


@pytest.mark.parametrize("text", [
    "Kannst du mir den Explorer aufmachen?",
    "Kannst du mir Spotify aufmachen?",
    "Könntest du bitte den Rechner starten?",
    "Trinity, kannst du mal den Editor aufmachen?",
    "Kannst du Spotify auf machen?",
])
def test_question_form_is_a_windows_command(text):
    assert classify_intent(text) == "windows"


@pytest.mark.parametrize("text", [
    "Kannst du mir erklären, wie ich den Explorer aufmache?",
    "Kannst du mir sagen, wann der Laden aufmacht?",
])                                     # „Wie kann ich … starten?“ fängt später _HOW_TO_RE ab (Gespräch statt Auftrag)
def test_other_questions_stay_chat(text):
    assert classify_intent(text) != "windows"


@pytest.mark.parametrize("text, name", [
    ("Kannst du mir den Explorer aufmachen?", "Explorer"),
    ("Könntest du bitte den Rechner starten?", "Rechner"),
])
def test_known_program_opens_without_the_parser(text, name):
    from backend.tests.test_orchestrator import make_windows_orchestrator

    orch, control = make_windows_orchestrator('{"action": "unknown"}')
    control.knows_app.side_effect = lambda n: n.lower() in {"explorer", "rechner"}
    control.start_app.return_value = True
    orch.handle_windows(text)
    control.start_app.assert_called_once_with(name)
    orch.router.ask.assert_not_called()
