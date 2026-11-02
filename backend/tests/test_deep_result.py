"""Grenztest 2026-11-02 (echt, Fähigkeiten-Lauf j02): „Was ist beim gründlichen Nachdenken über Mieten oder Kaufen
herausgekommen?“ zehn Züge nach dem Ergebnis -> „bisher keine spezifischen Ergebnisse“ — die Antwort war aus den letzten
8 Nachrichten gerutscht. Die Frage nach dem Ergebnis beantwortet jetzt der Code aus dem letzten Ergebnis."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.agents.fugu_coordinator import FuguCoordinator, parse_deep_command, parse_deep_result_query
from backend.main import TrinityCore


@pytest.mark.parametrize("text", [
    "Was ist beim gründlichen Nachdenken über Mieten oder Kaufen herausgekommen?",
    "Was kam beim gründlichen Nachdenken heraus?",
    "Und was ist beim gründlichen Nachdenken über meine Selbstständigkeit herausgekommen?",
    "Was hast du nach dem Nachdenken über das E-Auto rausgefunden?",
    "Was ist das Ergebnis vom gründlichen Nachdenken?",
    "Bist du mit dem gründlichen Nachdenken fertig?",
    "What came out of the deep thinking?",
])
def test_result_questions_are_recognised(text):
    assert parse_deep_result_query(text) is True
    assert parse_deep_command(text) is None          # startet kein neues Nachdenken


@pytest.mark.parametrize("text", [
    "Denk gründlich nach: Ist es besser zu mieten?",
    "Was ist beim Kochen herausgekommen?",
    "Ich habe lange nachgedacht, was ich essen soll.",
    "Wie viele Planeten hat unser Sonnensystem?",
    "",
])
def test_other_messages_are_not_result_questions(text):
    assert parse_deep_result_query(text) is False


def _coordinator():
    coordinator = FuguCoordinator.__new__(FuguCoordinator)
    coordinator.job = None
    coordinator.last_answer = None
    return coordinator


def test_result_reply_quotes_the_last_answer_and_cuts_long_ones():
    coordinator = _coordinator()
    assert "noch nichts gründlich" in coordinator.result_reply()
    sentences = " ".join(f"Satz Nummer {i} erklärt etwas Wichtiges zum Thema." for i in range(30))
    coordinator.last_answer = {"question": "Ist es besser, eine Wohnung zu mieten oder zu kaufen?", "ok": True,
                               "text": "Mieten ist flexibler. " + sentences}
    reply = coordinator.result_reply()
    assert "mieten oder zu kaufen" in reply and "Mieten ist flexibler." in reply
    assert len(reply) < 900 and "weiter oben im Chat" in reply


def test_result_reply_while_still_thinking_and_after_a_failure():
    coordinator = _coordinator()
    coordinator.job = {"question": "Lohnt sich ein E-Auto?"}
    assert "noch" in coordinator.result_reply() and "E-Auto" in coordinator.result_reply()
    coordinator.job = None
    coordinator.last_answer = {"question": "Lohnt sich ein E-Auto?", "ok": False, "text": "hat leider nicht geklappt."}
    assert "nicht geklappt" in coordinator.result_reply()
    coordinator.last_answer = {"question": "Lohnt sich ein E-Auto?", "ok": False, "cancelled": True, "text": ""}
    assert "abgebrochen" in coordinator.result_reply()


def test_english_reply():
    coordinator = _coordinator()
    coordinator.last_answer = {"question": "Rent or buy?", "ok": True, "text": "Renting is more flexible."}
    reply = coordinator.result_reply(english=True)
    assert reply.startswith("When I thought") and "Renting is more flexible." in reply


def test_core_answers_result_questions_without_a_model():
    coordinator = _coordinator()
    coordinator.last_answer = {"question": "Mieten oder kaufen?", "ok": True, "text": "Kaufen lohnt sich erst ab zehn Jahren."}
    core = SimpleNamespace(fugu=coordinator, settings={}, _reply_language=lambda text: "de")
    result = TrinityCore._deep_result_answer(core, "Was ist beim gründlichen Nachdenken herausgekommen?")
    assert result["source"] == "orchestrator" and "zehn Jahren" in result["text"]
    assert TrinityCore._deep_result_answer(core, "Wie spät ist es?") is None
    core.settings = {"fugu": {"result_followup": False}}
    assert TrinityCore._deep_result_answer(core, "Was ist beim gründlichen Nachdenken herausgekommen?") is None


def test_finish_keeps_the_answer(monkeypatch):
    from backend.agents import fugu_coordinator as module

    monkeypatch.setattr(module.self_optimize, "log_interaction", lambda *a, **k: None)
    coordinator = _coordinator()
    coordinator.broadcast_fn = coordinator.speak_fn = coordinator.memory = coordinator.telegram = None
    coordinator._finish({"id": "j1", "mode": "ensemble", "question": "Mieten oder kaufen?"},
                        {"ok": True, "answer": "Kommt auf die Dauer an.", "score": 4.0})
    assert coordinator.last_answer["text"] == "Kommt auf die Dauer an." and coordinator.last_answer["ok"] is True
