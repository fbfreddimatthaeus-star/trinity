"""Orchestrator + Jev (2026-09-25): Intent-Prüfung mit echten Wahrscheinlichkeiten,
Stichwörter am Wortanfang, WindowsCommand/StageCommand mit JSON-Schema, neue
Intents goal/deep ohne Kollision mit den bestehenden."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from backend.agents import orchestrator as orch_module
from backend.agents.orchestrator import Orchestrator, StageCommand, classify_intent
from backend.services import self_optimize
from backend.services.decisions import Choice, WindowsCommand

INFRA = ("Okay, hier ist was du machen musst. Du musst die Infrastruktur um die API Keys ein bisschen "
         "verändern bzw. ergänzen, sodass ich die API Keys von Gemini auch reinmachen kann.")


def make_orch(choice=None, router_text='{"action": "open_app", "args": {"name": "Notepad"}}'):
    router = MagicMock()
    router.ask.return_value = {"text": router_text, "source": "ollama-qwen2.5-coder:14b"}
    engine = MagicMock(enabled=True)
    engine.choose.return_value = choice or Choice(option="no", probabilities={"yes": 0.02, "no": 0.98},
                                                  confidence=0.98, method="logprobs", model="qwen2.5:14b")
    control = MagicMock()
    control.start_app.return_value = True
    orch = Orchestrator(router, MagicMock(), MagicMock(), control_service=control, decision_engine=engine)
    return orch, router, engine, control


# ---------------------------------------------------------------------------
# Stichwörter am Wortanfang (der reale Fehlgriff aus dem Log)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text, intent", [
    ("Du musst die Infrastruktur um die API Keys erweitern", "chat"),
    ("Mein Fotograf kommt morgen", "chat"),
    ("Schick mir die Kostenübersicht", "chat"),
    ("Zeig mir die Struktur", "builder"),
    ("Öffne die Strukturansicht", "builder"),
    ("Gib mir eine Übersicht", "builder"),
    ("Öffne den Graph", "builder"),
])
def test_generic_builder_words_only_match_at_word_start(text, intent):
    assert classify_intent(text) == intent


# ---------------------------------------------------------------------------
# verify_intent
# ---------------------------------------------------------------------------
def test_short_commands_are_never_checked():
    orch, _, engine, _ = make_orch()
    decision = orch.verify_intent("Öffne den Builder.", "builder")
    assert decision.intent == "builder" and decision.method == "keyword"
    engine.choose.assert_not_called()


def test_a_long_non_command_becomes_chat_and_is_logged():
    orch, _, engine, _ = make_orch()
    decision = orch.verify_intent(INFRA, "windows")
    assert decision.intent == "chat" and decision.overridden_from == "windows"
    assert decision.probabilities == {"windows": 0.02, "chat": 0.98} and decision.method == "logprobs"
    question = engine.choose.call_args.args[0]
    assert "JETZT eine Aktion am PC ausführen: ein Programm starten oder beenden (schließen)" in question
    # beide Reihenfolgen (Positions-Verzerrung, Testkampagne 2026-09-25)
    assert engine.choose.call_count == 2
    first, second = (list(call.args[1]) for call in engine.choose.call_args_list)
    assert first == ["yes", "no"] and second == ["no", "yes"]
    assert "Infrastruktur" in engine.choose.call_args.kwargs["context"]
    events = [e for e in self_optimize._read_interactions() if e.get("type") == "intent_override"]
    assert events and events[-1]["overridden_from"] == "windows"


def test_a_long_real_command_stays():
    choice = Choice(option="yes", probabilities={"yes": 0.97, "no": 0.03}, confidence=0.97, method="logprobs")
    orch, _, _, _ = make_orch(choice)
    text = "Kopiere bitte die Datei bericht.pdf aus meinen Downloads auf den Desktop, ich brauch die gleich"
    decision = orch.verify_intent(text, "windows")
    assert decision.intent == "windows" and decision.confidence == pytest.approx(0.97)


def test_both_orders_are_averaged():
    orch, _, engine, _ = make_orch()
    engine.choose.side_effect = [
        Choice(option="no", probabilities={"yes": 0.0, "no": 1.0}, confidence=1.0, method="logprobs"),
        Choice(option="yes", probabilities={"no": 0.0, "yes": 1.0}, confidence=1.0, method="logprobs"),
    ]
    decision = orch.verify_intent(INFRA, "stage")                   # 1,0 und 0,0 -> 0,5 < 0,75
    assert decision.intent == "stage" and decision.probabilities == {"stage": 0.5, "chat": 0.5}


def test_unsure_checks_keep_the_keyword_intent():
    choice = Choice(option="no", probabilities={"yes": 0.4, "no": 0.6}, confidence=0.6, method="logprobs")
    orch, _, _, _ = make_orch(choice)
    assert orch.verify_intent(INFRA, "builder").intent == "builder"          # 0.6 < Schwelle 0.75


def test_failed_or_missing_engine_keeps_the_keyword_intent():
    orch, _, engine, _ = make_orch(Choice(option=None, probabilities={"yes": 0.5, "no": 0.5}, method="fallback"))
    assert orch.verify_intent(INFRA, "builder").intent == "builder"
    engine.choose.side_effect = RuntimeError("kaputt")
    assert orch.verify_intent(INFRA, "builder").intent == "builder"
    plain = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    assert plain.verify_intent(INFRA, "builder").intent == "builder"
    engine.enabled = False
    assert orch.verify_intent(INFRA, "builder").method == "keyword"


# self_dev: siehe test_self_dev_intent.py — seit 2026-10-23 prüft Jev Treffer, die keine feste Phrase sind
@pytest.mark.parametrize("intent", ["remember", "learn", "goal", "deep"])
def test_explicit_phrase_intents_are_not_second_guessed(intent):
    orch, _, engine, _ = make_orch()
    assert orch.verify_intent(INFRA, intent).intent == intent
    engine.choose.assert_not_called()


# ---------------------------------------------------------------------------
# 4.3 (2026-09-27): UND-Gruppen und selbst gelernte Intents
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text, intent", [
    ("Wie hoch ist der Pegel am Rhein?", "rhein_pegel"),
    ("Rheinpegel bitte", "rhein_pegel"),                       # Teile dürfen im selben Wort stehen
    ("Ich wandere morgen am Rhein", "chat"),
    ("Wie ist der Pegel der Mosel?", "chat"),
    ("Pegel in Koeln?", "rhein_pegel"),                        # ö/oe gilt auch in UND-Gruppen
])
def test_and_groups_need_every_part(builtin_intents_only, text, intent):
    builtin_intents_only["rhein_pegel"] = ["rhein+pegel", "köln + pegel"]
    assert classify_intent(text) == intent


def test_builtin_intents_are_all_in_the_table_with_a_handler():
    assert orch_module.BUILTIN_INTENTS <= set(orch_module.INTENT_KEYWORDS)
    assert all(callable(getattr(Orchestrator, f"handle_{intent}", None)) for intent in orch_module.BUILTIN_INTENTS)


def _learned(table, examples=None, status="deployed"):
    table["rhein_pegel"] = ["pegel"]
    if examples:
        self_optimize.OPTIMIZE_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
        entry = {"id": "sd-1", "category": "new_intent", "intent_name": "rhein_pegel", "status": status,
                 "examples": examples}
        self_optimize.OPTIMIZE_QUEUE_PATH.write_text(json.dumps([entry]), encoding="utf-8")


def test_learned_intents_are_checked_even_when_short_against_their_examples(builtin_intents_only):
    _learned(builtin_intents_only, ["Wie hoch ist der Pegel am Rhein in Köln?", "Pegel Rhein Köln bitte"])
    choice = Choice(option="no", probabilities={"yes": 0.4, "no": 0.6}, confidence=0.6, method="logprobs")
    orch, _, engine, _ = make_orch(choice)
    decision = orch.verify_intent("Blutzucker-Pegel senken?", "rhein_pegel")   # 3 Wörter, 0,6 ≥ 0,5
    assert decision.intent == "chat" and decision.overridden_from == "rhein_pegel"
    assert engine.choose.call_count == 2
    context = engine.choose.call_args.kwargs["context"]
    assert "- Pegel Rhein Köln bitte" in context and "Blutzucker-Pegel" in context
    assert "dieselbe Art Anfrage" in engine.choose.call_args.args[0]
    # dieselbe Unsicherheit bei einem eingebauten Intent behält den Treffer (Schwelle 0,75)
    assert orch.verify_intent(INFRA, "builder").intent == "builder"


def test_a_learned_intent_stays_when_jev_agrees(builtin_intents_only):
    _learned(builtin_intents_only, ["Wie hoch ist der Pegel am Rhein in Köln?"])
    choice = Choice(option="yes", probabilities={"yes": 0.9, "no": 0.1}, confidence=0.9, method="logprobs")
    orch, _, _, _ = make_orch(choice)
    assert orch.verify_intent("Pegel?", "rhein_pegel").intent == "rhein_pegel"


def test_a_learned_intent_without_stored_examples_is_asked_by_name(builtin_intents_only):
    _learned(builtin_intents_only)
    orch, _, engine, _ = make_orch()
    assert orch.verify_intent("Pegel?", "rhein_pegel").intent == "chat"
    assert "den Befehl „rhein pegel“ auszuführen" in engine.choose.call_args.args[0]


def test_a_learned_intent_keeps_the_keyword_when_jev_fails(builtin_intents_only):
    _learned(builtin_intents_only, ["Pegel Rhein Köln bitte"])
    orch, _, engine, _ = make_orch()
    engine.choose.side_effect = RuntimeError("kaputt")
    assert orch.verify_intent("Pegel?", "rhein_pegel").intent == "rhein_pegel"          # Regel 4


# ---------------------------------------------------------------------------
# Strukturierte Befehle
# ---------------------------------------------------------------------------
def test_windows_parse_uses_the_json_schema_and_the_typed_command():
    orch, router, _, control = make_orch(router_text='Klar: {"action": "open_app", "args": {"name": "Notepad", "x": null}}')
    assert orch.handle_windows("öffne notepad") == "Notepad geöffnet."
    assert router.ask.call_args.kwargs["response_format"] == WindowsCommand.llm_json_schema()
    control.start_app.assert_called_once_with("Notepad")


@pytest.mark.parametrize("text, reply", [
    ("kein json", "Den Befehl habe ich nicht verstanden."),
    ('{"action": "format_c", "args": {}}', "Diesen Windows-Befehl kann ich noch nicht ausführen."),
])
def test_windows_parse_failures_stay_honest(text, reply):
    orch, _, _, _ = make_orch(router_text=text)
    assert orch.handle_windows("mach was") == reply


def test_stage_parse_uses_the_json_schema():
    orch, router, _, _ = make_orch(router_text='{"action":"show","kind":"url","src":"https://example.com","title":"Bsp"}')
    result = orch.handle_stage("zeig mir example.com auf bildschirm 2")
    assert result["stage"] == {"action": "show", "kind": "url", "src": "https://example.com", "title": "Bsp"}
    assert router.ask.call_args.kwargs["response_format"] == StageCommand.llm_json_schema()
    assert orch_module.StageCommand is StageCommand                              # alter Importpfad gilt weiter


# ---------------------------------------------------------------------------
# goal / deep
# ---------------------------------------------------------------------------
def test_goal_and_deep_handlers_without_services_are_honest():
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    assert "nicht eingerichtet" in orch.handle_goal("Neues Ziel: Marathon")["chat"]
    assert "nicht eingerichtet" in orch.handle_deep("Denk gründlich nach: x")["chat"]


def test_goal_and_deep_handlers_delegate():
    goal_agent = MagicMock(enabled=True)
    goal_agent.handle_command.return_value = {"chat": "ok", "speech": "ok"}
    fugu = MagicMock()
    fugu.start_threadsafe.return_value = {"chat": "läuft", "speech": "läuft"}
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), goal_agent=goal_agent, fugu_coordinator=fugu)
    assert orch.handle_goal("Neues Ziel: Marathon laufen")["chat"] == "ok"
    goal_agent.handle_command.assert_called_once_with({"action": "create", "topic": "Marathon laufen", "milestone": ""})
    orch.handle_deep("Denk gründlich nach: Soll ich umziehen?")
    fugu.start_threadsafe.assert_called_once_with({"mode": "ensemble", "question": "Soll ich umziehen?"})
    goal_agent.handle_command.side_effect = RuntimeError("x")
    assert "schiefgegangen" in orch.handle_goal("Welche Ziele habe ich?")["chat"]


@pytest.mark.parametrize("text, intent", [
    ("Merk dir dass ich Tee mag", "remember"),
    ("Öffne den Taschenrechner", "windows"),
    ("Starte selbstentwicklung", "self_dev"),
    ("Lerne alles über Rust in 30 Minuten", "learn"),
    ("Zeig mir meine Ziele", "goal"),
    ("Zeig mir das Wetter von morgen", "weather"),            # seit 2026-10-29 (Open-Meteo)
    ("Denk gründlich nach: soll ich kündigen?", "deep"),
    ("Wie geht es dir?", "chat"),
])
def test_new_intents_do_not_collide_with_existing_ones(text, intent):
    assert classify_intent(text) == intent


# ---------------------------------------------------------------------------
# Testplan 2026-09-27: „in meinem Browser“ = Standard-Browser, nicht der Playwright-Testbrowser
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text, own", [
    ("Mach YouTube in meinem Browser auf", False),
    ("Öffne YouTube im Browser", False),
    ("Öffne YouTube in deinem Browser", True),
    ("Starte den Automatisierungs-Browser mit youtube.com", True),
])
def test_open_browser_only_when_trinitys_own_browser_is_asked_for(text, own):
    orch, _, _, control = make_orch(router_text='{"action": "open_browser", "args": {"url": "https://www.youtube.com"}}')
    control.open_browser.return_value = True
    orch.windows_agent.open_browser.return_value = True
    reply = orch.handle_windows(text)
    if own:
        orch.windows_agent.open_browser.assert_called_once_with("https://www.youtube.com")
        control.open_browser.assert_not_called()
        assert reply == "Browser geöffnet."
    else:
        control.open_browser.assert_called_once_with("https://www.youtube.com")
        orch.windows_agent.open_browser.assert_not_called()
        assert reply == "Im Standard-Browser geöffnet."
