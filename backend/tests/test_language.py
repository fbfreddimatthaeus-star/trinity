"""Deutsch/Englisch (2026-10-22, Nutzer: "ich rede auf Englisch") — Erkennung, Antwortsprache, Stimme."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from backend.services import language

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_clear_english_is_english_german_with_english_words_stays_german():
    for text in ("What time is it?", "How are you doing today?", "Tell me a joke", "Can you open Spotify for me?"):
        assert language.detect(text) == "en", text
    for text in ("Wie spät ist es?", "Öffne YouTube", "Lade das Update herunter", "", None, "Thanks!",
                 "Erzähl mir was über die Code University of Applied Science in Berlin."):
        assert language.detect(text) == "de", text


def test_no_german_benchmark_question_is_taken_for_english():
    """Die S2-Fragen (Linie S) sind deutsch — ihre Antworten dürfen sich durch die Erkennung nicht ändern."""
    data = json.loads((PROJECT_ROOT / "tools" / "beta_scenarios" / "linie_s" / "s2_questions.json").read_text(
        encoding="utf-8"))
    texts = [t for t in json.dumps(data, ensure_ascii=False).split('"') if len(t.split()) >= 3]
    assert len(texts) >= 40
    assert [t for t in texts if language.detect(t) == "en"] == []


def test_english_turn_gets_the_english_instruction_german_stays_unchanged():
    from backend.main import STYLE_REMINDER
    from backend.tests.test_main import make_core

    core = make_core()
    core.router.ask = MagicMock(return_value={"text": "Answer", "source": "ollama-qwen2.5:7b"})

    def chat_prompt(text):
        core.router.ask.reset_mock()
        core.handle_user_text(text)
        # der Chat-Aufruf selbst — danach kann eine Sitzungs-Zusammenfassung folgen (geteilte Test-Sitzung)
        return next(c.args[0] for c in core.router.ask.call_args_list
                    if c.args[1] == [{"role": "user", "content": text}])

    assert chat_prompt("What time is it right now?").endswith(language.ENGLISH_REPLY_INSTRUCTION)
    assert chat_prompt("Wie spät ist es?").endswith(STYLE_REMINDER)
    core._heard_language = ("Open YouTube", "en")            # gesprochen: whisper hat Englisch erkannt
    assert chat_prompt("Open YouTube").endswith(language.ENGLISH_REPLY_INSTRUCTION)


def test_sie_from_the_setup_is_not_overruled_by_the_closing_du_sentence():
    """D.5 (2026-11-10): der feste Schluss-Satz sagte „nie mit „Sie““ und überstimmte das Profil „Sie“ aus dem Setup."""
    from backend.main import STYLE_REMINDER, STYLE_REMINDER_SIE
    from backend.tests.test_main import make_core
    from backend.tests.test_setup_profile import bundle_standard

    core = make_core()
    core.router.ask = MagicMock(return_value={"text": "Antwort", "source": "ollama-qwen2.5:7b"})
    core.settings["setup"] = {"behavior": {"address": "sie", "tone": "sachlich", "length": "kurz", "humor": False}}
    bundle_standard()                              # Standardprofil wirkt, die Wahl sind seine Parameter (5b)
    core.handle_user_text("Wie spät ist es?")
    prompt = next(c.args[0] for c in core.router.ask.call_args_list if c.args[1][-1]["content"] == "Wie spät ist es?")
    assert prompt.endswith(STYLE_REMINDER_SIE) and "nie mit „Sie“" not in prompt
    # feste Meldungen: broadcast() siezt Chat-Text und Hinweise, nie die Nachricht des Nutzers
    import asyncio
    from backend import main as main_module
    from backend.services import user_messages
    sent = []

    async def nothing():
        return None

    core._broadcast_async = lambda message: (sent.append(message), nothing())[1]
    core._event_loop = asyncio.new_event_loop()
    original = main_module.asyncio.run_coroutine_threadsafe
    main_module.asyncio.run_coroutine_threadsafe = lambda coro, loop: coro.close()
    try:
        core.broadcast({"type": "system_notice", "code": "x", "text": user_messages.NO_MICROPHONE_SPOKEN})
        core.broadcast({"type": "message", "role": "trinity", "text": user_messages.ONBOARDING_CLOSING})
        core.broadcast({"type": "message", "role": "user", "text": "Sag mir einfach was du brauchst."})
    finally:
        main_module.asyncio.run_coroutine_threadsafe = original
        core._event_loop.close()
    assert [m["text"] for m in sent] == ["Kein Mikrofon gefunden. Bitte prüfen Sie Ihre Audio-Einstellungen.",
                                         "Sagen Sie mir einfach, was Sie brauchen.", "Sag mir einfach was du brauchst."]
    from backend.services.setup_profile import STANDARD_ID
    assert core.extensions.deactivate(STANDARD_ID)[0]          # Profil aus -> wieder die du-Fassung
    assert core._style_reminder() == STYLE_REMINDER
    assert core._for_address(user_messages.ONBOARDING_CLOSING) == user_messages.ONBOARDING_CLOSING


def test_english_commands_only_at_the_start_german_unchanged():
    from backend.agents.orchestrator import classify_intent

    for text, intent in (("Open Spotify", "windows"), ("Could you open YouTube for me?", "windows"),
                         ("Trinity, close Word", "windows"), ("Switch to Chrome", "windows"),
                         ("Remember that I like green tea", "remember"), ("What do you see?", "vision"),
                         # 2026-10-29 (Builder Projection System): „draw“ zeichnet wie „zeichne“ eine Skizze aufs
                         # Display, Bild-Generierung bleibt „paint“/„generate an image“
                         ("Draw me a cat", "project"), ("Paint me a cat", "image_gen"),
                         ("Generate an image of a cat", "image_gen"), ("Is the shop open today?", "chat"),
                         ("How do I open a PDF?", "chat"), ("Tell me about the open source movement", "chat"),
                         ("Öffne YouTube", "windows"), ("Merk dir, dass ich Tee mag", "remember"),
                         ("Wie spät ist es?", "chat")):
        assert classify_intent(text) == intent, text


def test_english_remember_stores_the_fact_without_the_command():
    from backend.agents.orchestrator import Orchestrator

    memory = MagicMock()
    orchestrator = Orchestrator(MagicMock(), memory, MagicMock())
    assert orchestrator.handle_remember("Remember that I like green tea.") == "Got it: I like green tea"
    memory.append_fact.assert_called_with("I like green tea")
    assert orchestrator.handle_remember("Merk dir: Ich trinke gern Tee").startswith("Gemerkt: Ich trinke gern Tee")


def test_two_stage_quick_reply_also_follows_the_language():
    from backend.tests.test_main import make_core

    core = make_core()
    core.reflex_enabled = False
    core.router.ask = MagicMock(return_value={"text": "Ten past nine.", "source": "ollama-qwen2.5:7b"})
    core._generate_quick_reply("What time is it right now, and what should I do next?")
    assert core.router.ask.call_args.args[0].endswith(language.ENGLISH_REPLY_INSTRUCTION)
    core._generate_quick_reply("Wie spät ist es gerade, und was soll ich als Nächstes tun?")
    assert core.router.ask.call_args.args[0] == core._QUICK_REPLY_SYSTEM_PROMPT
    # Probelauf 2026-11-07: Stufe 1 hat keinen Vault-Kontext und stellte sich sonst als „Qwen“ vor
    assert core._QUICK_REPLY_SYSTEM_PROMPT.startswith("Du bist Trinity")


def test_short_answers_take_the_language_of_the_conversation():
    """Live-Test 2026-10-22: qwen antwortete richtig englisch ("A spider has eight legs.", "It's 09:47 on
    Thursday, October 22, 2026."), die Erkennung hielt es für Deutsch — die Stimme wäre deutsch gewesen."""
    assert language.detect("A spider has eight legs.") == "en"
    assert language.detect("It's 09:47 on Thursday, October 22, 2026.") == "en"
    assert language.detect("Eight legs.", default="en") == "en" and language.detect("Eight legs.") == "de"
    assert language.detect("Ich bin noch da. Brauchst du was?", default="en") == "de"     # klar deutsch bleibt deutsch


def test_english_windows_command_gets_an_english_confirmation():
    import json as _json

    from backend.agents.orchestrator import Orchestrator
    from backend.services import user_messages

    router = MagicMock()
    router.ask.return_value = {"text": _json.dumps({"action": "open_app", "args": {"name": "Spotify"}}),
                               "source": "ollama-qwen2.5:7b"}
    control = MagicMock()
    control.start_app.return_value = True
    orchestrator = Orchestrator(router, MagicMock(), MagicMock(), control_service=control)
    assert orchestrator.handle_windows("Öffne Spotify") == "Spotify geöffnet."
    orchestrator.turn_language = "en"
    assert orchestrator.handle_windows("Open Spotify") == "Opened Spotify."
    assert user_messages.to_english(user_messages.close_app_result("protected", "Explorer")) == \
        "I won't close Explorer on my own — I'll leave that to you."
    assert user_messages.to_english("Etwas Unbekanntes.") == "Etwas Unbekanntes."


def test_a_typed_english_command_counts_as_english_and_reaches_voice_and_replies():
    from backend.tests.test_main import make_core

    core = make_core()
    assert core._reply_language("Open Spotify") == "en" and core._reply_language("Öffne Spotify") == "de"
    core.orchestrator.handle_windows = MagicMock(return_value="Opened Spotify.")
    core.process_turn("Open Spotify", speak=False)
    assert core.tts.turn_language == "en" and core.orchestrator.turn_language == "en"


def test_short_general_questions_go_to_groq_first_and_fall_back_locally(monkeypatch):
    from backend import main as main_module
    from backend.tests.test_main import make_core

    core = make_core()
    monkeypatch.setattr(main_module, "load_settings", lambda: {"front_door": {"enabled": False}})   # alter Direktweg (Regel 9)
    core.router.ask = MagicMock(return_value={"text": "lokal", "source": "ollama-qwen2.5:7b"})
    core.cloud.call_sync = MagicMock(return_value={"text": "Acht.", "provider": "groq"})
    monkeypatch.setattr(main_module.SpecialistRouter, "target", lambda self, role: ("groq", "openai/gpt-oss-120b"))
    result = core.handle_user_text("Wie viele Beine hat eine Spinne?", task_type="default")
    assert result["text"] == "Acht." and result["source"] == "cloud-groq"
    assert core.cloud.call_sync.call_args.kwargs["task_type"] == "chat"        # durch die Schleuse als Gespräch
    asked_locally = [c for c in core.router.ask.call_args_list
                     if c.args[1] == [{"role": "user", "content": "Wie viele Beine hat eine Spinne?"}]]
    assert asked_locally == []        # (eine Sitzungs-Zusammenfassung danach darf den Router fragen)
    assert core.handle_user_text("Was esse ich gern?", task_type="default")["text"] == "lokal"
    core.cloud.call_sync.side_effect = RuntimeError("HTTP 429")
    assert core.handle_user_text("Wie hoch ist der Eiffelturm?", task_type="default")["text"] == "lokal"
    monkeypatch.setattr(main_module.SpecialistRouter, "target", lambda self, role: (None, "Spezialist ausgeschaltet"))
    core.cloud.call_sync.reset_mock(side_effect=True)
    assert core.handle_user_text("Wie hoch ist der Eiffelturm?", task_type="default")["text"] == "lokal"
    core.cloud.call_sync.assert_not_called()


def test_personal_questions_classified_as_research_stay_local_with_memory():
    """S2 mit Groq (echt): "Was weißt du über meine Hobbys?" lief als Recherche in die Cloud (llm_routing hybrid)."""
    from backend.tests.test_main import make_core

    core = make_core()
    core.router.ask = MagicMock(return_value={"text": "Sport und Gitarre.", "source": "ollama-qwen2.5:7b"})
    core.cloud.call_sync = MagicMock()
    core.handle_user_text("Was weißt du über meine Hobbys?", task_type="research")
    chat_call = next(c for c in core.router.ask.call_args_list
                     if c.args[1] == [{"role": "user", "content": "Was weißt du über meine Hobbys?"}])
    assert chat_call.kwargs["task_type"] == "default"
    core.cloud.call_sync.assert_not_called()


def test_jev_keeps_personal_questions_without_pronouns_local(monkeypatch):
    """Ziel-Architektur: der lokale Orchestrator entscheidet — "Wann ist der Zahnarzttermin?" hat kein ich/mein."""
    from backend import main as main_module
    from backend.services.decisions import Choice
    from backend.tests.test_main import make_core

    core = make_core()
    monkeypatch.setattr(main_module, "load_settings", lambda: {"front_door": {"enabled": False}})   # alter Direktweg (Regel 9)
    core.router.ask = MagicMock(return_value={"text": "lokal", "source": "ollama-qwen2.5:7b"})
    core.cloud.call_sync = MagicMock(return_value={"text": "Groq", "provider": "groq"})
    monkeypatch.setattr(main_module.SpecialistRouter, "target", lambda self, role: ("groq", "openai/gpt-oss-120b"))
    core.decision_engine = MagicMock(enabled=True)
    core.decision_engine.choose.return_value = Choice(option="persoenlich", confidence=0.9,
                                                      probabilities={"persoenlich": 0.9, "allgemein": 0.1}, method="logprobs")
    assert core.handle_user_text("Wann ist der Zahnarzttermin?", task_type="default")["text"] == "lokal"
    core.decision_engine.choose.return_value = Choice(option="allgemein", confidence=0.95,
                                                      probabilities={"persoenlich": 0.05, "allgemein": 0.95}, method="logprobs")
    assert core.handle_user_text("Wie hoch ist der Mount Everest?", task_type="default")["text"] == "Groq"
    core.decision_engine.choose.return_value = Choice()                     # Jev antwortet nicht: wie die Regeln
    assert core.handle_user_text("Wie hoch ist die Zugspitze?", task_type="default")["text"] == "Groq"
    core.decision_engine.choose.reset_mock()
    core._personal_by_jev = MagicMock(wraps=core._personal_by_jev)
    core.handle_user_text("Was esse ich gern?", task_type="default")            # Regel greift: Jev gar nicht gefragt
    core.decision_engine.choose.assert_not_called()


def test_a_question_with_only_a_pronoun_goes_to_groq_only_when_jev_says_general(monkeypatch):
    """Fähigkeiten-Test 2026-10-28: „unser Sonnensystem“ / „Wie öffne ich …“ — nur ein Pronomen. Groq nur, wenn Jev
    ausdrücklich „allgemein“ sagt; antwortet Jev nicht oder ist er aus, bleibt die Frage lokal wie bisher."""
    from backend import main as main_module
    from backend.services.decisions import Choice
    from backend.tests.test_main import make_core

    core = make_core()
    monkeypatch.setattr(main_module, "load_settings", lambda: {"front_door": {"enabled": False}})   # alter Direktweg (Regel 9)
    core.router.ask = MagicMock(return_value={"text": "lokal", "source": "ollama-qwen2.5:7b"})
    core.cloud.call_sync = MagicMock(return_value={"text": "Groq", "provider": "groq"})
    monkeypatch.setattr(main_module.SpecialistRouter, "target", lambda self, role: ("groq", "openai/gpt-oss-120b"))
    core.decision_engine = MagicMock(enabled=True)
    core.decision_engine.choose.return_value = Choice(option="allgemein", confidence=0.9,
                                                      probabilities={"persoenlich": 0.1, "allgemein": 0.9}, method="logprobs")
    assert core.handle_user_text("Wie viele Planeten hat unser Sonnensystem?", task_type="default")["text"] == "Groq"
    core.decision_engine.choose.return_value = Choice(option="persoenlich", confidence=0.8,
                                                      probabilities={"persoenlich": 0.8, "allgemein": 0.2}, method="logprobs")
    assert core.handle_user_text("Wie öffne ich den Task-Manager?", task_type="default")["text"] == "lokal"
    core.decision_engine.choose.return_value = Choice()                     # Jev antwortet nicht: lokal
    assert core.handle_user_text("Wie koche ich Spaghetti?", task_type="default")["text"] == "lokal"
    core.decision_engine.choose.return_value = Choice(option="allgemein", confidence=0.55,
                                                      probabilities={"persoenlich": 0.45, "allgemein": 0.55}, method="logprobs")
    assert core.handle_user_text("Wie koche ich Spaghetti?", task_type="default")["text"] == "lokal"   # zu unsicher
    core.decision_engine = MagicMock(enabled=False)                         # Jev aus: wie vorher, lokal
    assert core.handle_user_text("Wie koche ich Spaghetti?", task_type="default")["text"] == "lokal"


def test_research_with_only_a_pronoun_still_stays_off_the_cloud_chain():
    """handle_user_text hält research/complex mit persönlichem Bezug lokal — „pronomen“ zählt dort weiter mit."""
    from backend.tests.test_main import make_core

    core = make_core()
    core._fast_answer = MagicMock(return_value=None)
    core._local_answer = MagicMock(return_value={"text": "lokal", "source": "ollama-qwen2.5:7b"})
    core.handle_user_text("Recherchiere, wie wir in Deutschland Strom sparen", task_type="research")
    assert core._local_answer.call_args.args[1] == "default"


def test_short_clear_german_wins_over_the_language_of_the_conversation():
    """2026-10-29 (echt, Grenzfälle g11): „Was steht heute an?“ nach einem englischen Zug kam als englisches Briefing."""
    for text in ("Was steht heute an?", "Danke!", "Wie geht's?", "Wer hat das gemacht?", "Was macht das Wetter?"):
        assert language.detect(text, default="en") == "de", text
    for text in ("Thanks!", "What time is it?", "Hallo Trinity, what's the weather like today?", "Will it rain?"):
        assert language.detect(text, default="en") == "en", text
