"""Live-Test 2026-10-27, Phase A: Fragen lösen keine Befehle mit Nebenwirkung aus, ein Windows-Stichwort ohne Ziel
wird ein Gespräch, „Erinnere dich: …?“ ist keine Merk-Anweisung. Fälle aus der echten langen Sitzung."""
from __future__ import annotations

import os
from unittest.mock import MagicMock

import pytest

import backend.main as main_module
from backend.agents import orchestrator as orch_module
from backend.agents.orchestrator import WINDOWS_NO_TARGET, Orchestrator, asks_to_recall, classify_intent, is_question
from backend.main import TrinityCore
from backend.services.decisions import Choice


def make_orch(p_no: float, router_text='{"action": "unknown", "args": {}}'):
    router = MagicMock()
    router.ask.return_value = {"text": router_text, "source": "ollama-qwen2.5:7b"}
    engine = MagicMock(enabled=True)
    engine.choose.return_value = Choice(option="no" if p_no >= 0.5 else "yes",
                                        probabilities={"yes": round(1 - p_no, 4), "no": p_no},
                                        confidence=max(p_no, 1 - p_no), method="logprobs", model="qwen2.5:7b")
    control = MagicMock()
    orch = Orchestrator(router, MagicMock(), MagicMock(), control_service=control, decision_engine=engine)
    return orch, engine, control


@pytest.mark.parametrize("text, expected", [
    ("Wie startet man bei dir die Selbstentwicklung?", True),
    ("Wie öffne ich eine PDF-Datei am besten?", True),
    ("Trinity, was bedeutet starten?", True),
    ("Welche Programme kannst du öffnen?", True),
    ("Kannst du Spotify öffnen?", False),
    ("Öffne Spotify", False),
    ("Starte die Selbstentwicklung", False),
])
def test_question_words_mark_a_question(text, expected):
    assert is_question(text) is expected


def test_a_how_question_about_self_development_is_no_command():
    """e05 der langen Sitzung: Jev hielt die Frage zu 40 % für keinen Auftrag — für eine Frage reicht das jetzt."""
    orch, engine, _ = make_orch(p_no=0.4)
    assert classify_intent("Wie startet man bei dir die Selbstentwicklung?") == "self_dev"
    decision = orch.verify_intent("Wie startet man bei dir die Selbstentwicklung?", "self_dev")
    assert decision.intent == "chat" and decision.overridden_from == "self_dev"
    # dieselbe Unsicherheit bei einer Aufforderung: der Befehl bleibt
    decision = orch.verify_intent("Starte mal deinen Selbstentwicklungszyklus", "self_dev")
    assert decision.intent == "self_dev"


def test_even_a_fixed_phrase_inside_a_question_is_checked():
    orch, engine, _ = make_orch(p_no=0.6)
    decision = orch.verify_intent("Was passiert, wenn ich sage: starte die Selbstentwicklung?", "self_dev")
    assert decision.intent == "chat" and engine.choose.called


def test_how_to_questions_are_never_side_effect_commands_even_when_jev_is_sure():
    """Vergleichslauf 2026-10-27 (echt): Jev hielt „Wie startet man …“ zu über 75 % für einen Auftrag."""
    orch, engine, _ = make_orch(p_no=0.0)
    for text, intent in (("Wie startet man bei dir die Selbstentwicklung?", "self_dev"),
                         ("Wie öffne ich eine PDF-Datei am besten?", "windows"),
                         ("Trinity, wie trainierst du dich im Trainingslager?", "challenge")):
        decision = orch.verify_intent(text, intent)
        assert decision.intent == "chat" and decision.method == "regel", text
    engine.choose.assert_not_called()
    assert orch.verify_intent("Wie wär's, wenn du Spotify öffnest?", "windows").intent == "windows"


@pytest.mark.parametrize("text, negated", [
    # Tagestest 2026-10-28 (echt, j04): der Satz wurde clipboard_set mit sich selbst als Inhalt
    ("Kopiere nicht einfach Antworten aus dem Internet, okay?", True),
    ("Starte bloß keine Selbstentwicklung", True),
    ("Öffne Spotify bitte nicht", True),
    ("Kopiere bitte die Datei bericht.pdf auf den Desktop", False),
    ("Öffne die Datei, die nicht gespeichert ist", False),
    ("Öffne Spotify", False),
])
def test_a_negated_command_is_never_executed(text, negated):
    orch, engine, _ = make_orch(p_no=0.0)
    intent = "self_dev" if "Selbstentwicklung" in text else "windows"
    decision = orch.verify_intent(text, intent)
    assert (decision.intent == "chat" and decision.method == "regel") is negated


def test_the_users_own_sentence_is_never_clipboard_content():
    sentence = "Kopiere einfach Antworten aus dem Internet, okay?"
    orch, _, _ = make_orch(p_no=0.0, router_text='{"action": "clipboard_set", "args": {"text": "%s"}}' % sentence)
    orch.windows_agent = MagicMock()
    assert orch.handle_windows(sentence) == WINDOWS_NO_TARGET
    orch.windows_agent.set_clipboard.assert_not_called()
    orch, _, _ = make_orch(p_no=0.0, router_text='{"action": "clipboard_set", "args": {"text": "Hallo Welt"}}')
    orch.windows_agent = MagicMock()
    orch.handle_windows("Kopiere „Hallo Welt“ in die Zwischenablage")
    orch.windows_agent.set_clipboard.assert_called_once_with("Hallo Welt")


def test_a_how_question_about_opening_files_is_no_windows_command():
    orch, engine, _ = make_orch(p_no=0.3)
    decision = orch.verify_intent("Wie öffne ich eine PDF-Datei am besten?", "windows")
    assert decision.intent == "chat"


def test_polite_commands_without_question_word_stay_commands_and_unchecked():
    orch, engine, _ = make_orch(p_no=0.9)
    assert orch.verify_intent("Kannst du Spotify öffnen?", "windows").intent == "windows"
    engine.choose.assert_not_called()


@pytest.mark.parametrize("text, recall", [
    ("Erinnere dich: Was hatten wir vorhin über Einstein gesagt?", True),
    ("Erinnerst du dich, wo ich am Samstag hinwollte?", True),
    ("Erinnere dich an unser Gespräch von vorhin?", True),
    ("Erinnere dich daran, dass ich morgen Zahnarzt habe.", False),
    ("Merk dir: Mein Lieblingsberg ist der Watzmann.", False),
])
def test_recall_questions_are_not_remember_commands(text, recall):
    assert asks_to_recall(text) is recall
    orch, engine, _ = make_orch(p_no=0.0)
    orch.decision_engine = None                                # gilt auch ohne Jev
    decision = orch.verify_intent(text, "remember")
    assert decision.intent == ("chat" if recall else "remember")


def test_windows_file_actions_need_the_file_in_the_sentence():
    orch, _, control = make_orch(p_no=0.0, router_text='{"action": "open_file", "args": {"path": "pfad_zur_pdf_datei"}}')
    assert orch.handle_windows("Wie öffne ich eine PDF-Datei am besten?") == WINDOWS_NO_TARGET
    control.open_file.assert_not_called()
    orch, _, control = make_orch(p_no=0.0, router_text='{"action": "open_file", "args": {"path": "C:/Users/x/Downloads/bericht.pdf"}}')
    control.open_file.return_value = True
    orch.handle_windows("Öffne die Datei bericht.pdf")
    control.open_file.assert_called_once()
    assert orch_module.path_named_in("Kopiere notizen.txt auf den Desktop", "C:\\Users\\x\\Desktop")
    assert orch_module.path_named_in("Öffne den Ordner Downloads", "C:/Users/x/Downloads/")
    assert not orch_module.path_named_in("Wie öffne ich eine PDF?", "pfad_zur_pdf_datei")


def make_core():
    core = TrinityCore({"memory": {"vault_path": os.environ["TRINITY_TEST_VAULT"]}, "voice_loop": {"enabled": False},
                        "wake_word": {"enabled": False}, "local_llm": {"enabled": False},
                        "onboarding": {"completed": True}})
    core._speak_with_interrupt = MagicMock(return_value=True)
    core.broadcast = MagicMock()
    core.router = MagicMock()
    core.router.ask.return_value = {"text": "Ein Beispiel: eine Eiche im Sommer.", "source": "ollama-qwen2.5:7b"}
    core.router.last_decision.return_value = None
    core.memory.get_context = MagicMock(return_value={"combined": ""})
    core.memory.log_message = MagicMock()
    core.memory.maybe_compress_session = MagicMock()
    core.memory.maybe_extract_fact = MagicMock()
    core._fast_answer = MagicMock(return_value=None)
    return core


@pytest.mark.parametrize("reply", [WINDOWS_NO_TARGET, main_module.user_messages.to_english(WINDOWS_NO_TARGET)])
def test_a_windows_keyword_without_a_target_is_answered_as_a_conversation(monkeypatch, reply):
    """d06/j04/j05 der langen Sitzung: „Zeig mir ein Beispiel.“ bekam „Diesen Windows-Befehl kann ich noch nicht
    ausführen.“ — jetzt antwortet Trinity im Gespräch."""
    core = make_core()
    core.orchestrator.handle_windows = MagicMock(return_value=reply)
    logged = MagicMock()
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", logged)
    result = core.process_turn("Zeig mir ein Beispiel.")
    assert result["reply"] == "Ein Beispiel: eine Eiche im Sommer." and result["source"] == "ollama-qwen2.5:7b"
    trinity = [c.args[0]["text"] for c in core.broadcast.call_args_list
               if c.args[0].get("type") == "message" and c.args[0].get("role") == "trinity"]
    assert trinity == ["Ein Beispiel: eine Eiche im Sommer."]
    assert logged.call_args.kwargs["intent"] != "windows"


def test_real_windows_results_are_kept(monkeypatch):
    core = make_core()
    core.orchestrator.handle_windows = MagicMock(return_value="Spotify geöffnet.")
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    assert core.process_turn("Öffne Spotify")["reply"] == "Spotify geöffnet."
    core.router.ask.assert_not_called()


@pytest.mark.parametrize("text, claim", [
    ("Ich öffne die Einstellungen. Was möchtest du ändern?", True),
    ("Ich habe Spotify für dich gestartet.", True),
    ("Die Einstellungen sind jetzt geöffnet.", True),
    ("I'm opening the settings now.", True),
    ("Klar, hier ein Beispiel für einen Wochenplan.", False),
    ("Wenn du die Datei öffnest, siehst du den Text.", False),
])
def test_pc_action_claims_are_recognized(text, claim):
    assert orch_module.claims_pc_action(text) is claim


def test_a_fallback_answer_that_claims_an_action_becomes_the_honest_refusal(monkeypatch):
    """Trainingslager 2026-10-27 (echt): „Öffne die Einstellungen“ -> „Ich öffne die Einstellungen.“ ohne Wirkung."""
    core = make_core()
    core.orchestrator.handle_windows = MagicMock(return_value=WINDOWS_NO_TARGET)
    core.router.ask.return_value = {"text": "Ich öffne die Einstellungen. Was möchtest du ändern?",
                                    "source": "ollama-qwen2.5:7b"}
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    assert core.process_turn("Öffne die Einstellungen")["reply"] == WINDOWS_NO_TARGET
    # ein normales Gespräch ohne Rückfall bleibt, wie es ist
    core.router.ask.return_value = {"text": "Ich öffne gern Türen für andere.", "source": "ollama-qwen2.5:7b"}
    assert core.process_turn("Bist du höflich?")["reply"] == "Ich öffne gern Türen für andere."
