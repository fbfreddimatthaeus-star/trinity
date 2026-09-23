"""Orchestrator: Learn-Mode-Intent (2026-09-23, Aufgabe 4) — Klassifikation
inkl. Kollisionsprüfung mit den bestehenden Intents, handle_learn()-Pfade."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.agents.orchestrator import Orchestrator, classify_intent, classify_task_type


@pytest.mark.parametrize("text", [
    "Trinity, lerne alles über Quantencomputing — du hast 2 Stunden",
    "Trinity, recherchiere Investmentstrategien 2026, 30 Minuten",
    "Lerne Python asyncio in 3 Minuten",
    "welche Skills hast du",
    "vergiss deinen Skill über Quantencomputing",
    "brich das Lernen ab",
    "learn about quantum computing for 2 hours",
])
def test_learn_commands_are_classified_as_learn(text):
    assert classify_intent(text) == "learn"


@pytest.mark.parametrize("text, intent", [
    ("recherchiere die Geschichte Roms", "chat"),                # ohne Zeit: bestehende research-Chatfrage
    ("Recherchiere im Web nach Wetter in Berlin", "research"),  # WebResearchAgent bleibt unberührt
    ("Merk dir, dass ich Spanisch lerne", "remember"),
    ("Vergiss nicht, Milch zu kaufen", "remember"),
    ("Was weißt du über Quantencomputing?", "chat"),
    ("Öffne den Taschenrechner", "windows"),
    ("schreib mir code für eine Fibonacci-Funktion", "code"),
])
def test_existing_intents_are_not_hijacked(text, intent):
    assert classify_intent(text) == intent


def test_research_task_type_unchanged_for_plain_recherchiere():
    assert classify_task_type("recherchiere die Geschichte Roms") == "research"


def make_orchestrator(agent=None):
    return Orchestrator(MagicMock(), MagicMock(), MagicMock(), learn_agent=agent)


def test_handle_learn_without_agent_is_honest():
    reply = make_orchestrator(None).handle_learn("Lerne Rust in 10 Minuten")
    assert "nicht eingerichtet" in reply["chat"]


def test_handle_learn_starts_session_with_parsed_topic_duration_and_depth():
    agent = MagicMock()
    agent.start_threadsafe.return_value = {"ok": True, "message": "Ich starte jetzt mit dem Lernen von Rust."}
    reply = make_orchestrator(agent).handle_learn("Lerne Rust gründlich in 45 Minuten")
    agent.start_threadsafe.assert_called_once_with("Rust", 45.0, "deep")
    assert reply == {"chat": "Ich starte jetzt mit dem Lernen von Rust.", "speech": "Ich starte jetzt mit dem Lernen von Rust."}


def test_handle_learn_lists_skills():
    agent = MagicMock()
    agent.get_available_skills.return_value = [
        {"topic": "Python asyncio", "learned_at": "2026-09-23T10:00:00", "depth": "standard"},
        {"topic": "Rust", "learned_at": "2026-09-22T09:00:00", "depth": "deep"},
    ]
    reply = make_orchestrator(agent).handle_learn("welche skills hast du")
    assert reply["chat"].startswith("Ich habe 2 Skills gelernt: Python asyncio (23.09.2026, Tiefe standard)")
    assert reply["speech"] == "Ich habe 2 Skills gelernt: Python asyncio, Rust."


def test_handle_learn_without_skills_suggests_how_to_start():
    agent = MagicMock()
    agent.get_available_skills.return_value = []
    assert "noch keine Skills" in make_orchestrator(agent).handle_learn("welche skills hast du")["chat"]


def test_handle_learn_delete_and_cancel_and_status():
    agent = MagicMock()
    agent.delete_skill.return_value = {"topic": "Quantencomputing", "slug": "quantencomputing"}
    agent.cancel_session.return_value = False
    agent.status_sentence.return_value = "Ich lerne gerade nichts."
    orchestrator = make_orchestrator(agent)
    assert "vergessen" in orchestrator.handle_learn("vergiss deinen Skill über Quantencomputing")["chat"]
    agent.delete_skill.assert_called_once_with("Quantencomputing")
    assert orchestrator.handle_learn("brich das Lernen ab")["chat"] == "Ich lerne gerade nichts."
    assert orchestrator.handle_learn("wie weit bist du mit dem Lernen?")["chat"] == "Ich lerne gerade nichts."


def test_handle_code_adds_skill_context_only_when_it_is_a_real_string():
    router = MagicMock()
    router.ask.return_value = {"text": "```py\nprint(1)\n```", "source": "ollama-x"}
    router.skill_context_for.return_value = "[SKILL-KONTEXT: Python asyncio — gelernt am 23.09.2026]\nWissen"
    Orchestrator(router, MagicMock(), MagicMock()).handle_code("schreib mir code mit asyncio")
    assert "[SKILL-KONTEXT: Python asyncio" in router.ask.call_args.args[0]

    router.skill_context_for.return_value = MagicMock()  # kein String -> ignorieren
    Orchestrator(router, MagicMock(), MagicMock()).handle_code("schreib mir code")
    assert "SKILL-KONTEXT" not in router.ask.call_args.args[0]
