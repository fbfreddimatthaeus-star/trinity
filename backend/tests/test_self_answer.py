"""1.0, Schritt 6 (2026-11-17): feste Ich-Antworten auf Fragen nach Trinity selbst (ModelRouter.self_answer) und der
Weg über TrinityCore.handle_user_text. Keine echten Modelle."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.services.model_router import ModelRouter


def _router(**overrides):
    settings = {"stt": {"model": "medium", "silence_seconds": 1.5}, "tts": {"engine": "piper"},
                "local_llm": {"primary_model": "qwen2.5:7b", "fallback_model": "llama3.1:8b",
                              "code_model": "qwen2.5:7b"},
                "wake_word": {"enabled": True, "model": "hey_jarvis"}, "self_dev": {"enabled": False}}
    for key, value in overrides.items():
        settings.setdefault(key, {}).update(value)
    return ModelRouter(settings, MagicMock(), MagicMock())


@pytest.mark.parametrize("question, expected", [
    ("Welches Sprachmodell beantwortet gerade meine Fragen?", "Hauptmodell qwen2.5:7b, Rückfall llama3.1:8b"),
    ("Welche Modelle kennt dein Routing?", "Ich laufe lokal über Ollama"),
    ("Welches Modell nutzt du?", "Hauptmodell qwen2.5:7b"),
    ("Wie funktioniert deine Spracherkennung?", "faster-whisper (medium)"),
    ("Wie funktioniert dein TTS-Service?", "Deutsch spreche ich mit piper, Englisch mit kokoro"),
    ("Mit welcher Stimme sprichst du, wenn ich Englisch rede?", "Englisch mit kokoro"),
    ("Wie lange wartest du nach meinem letzten Wort, bevor du antwortest?", "1,5 Sekunden Stille"),
    ("Nach wie vielen Sekunden Stille hörst du auf zuzuhören?", "1,5 Sekunden"),
    ("Welches Wake-Word hast du?", "„hey jarvis“"),
    ("Wie weckt man dich auf?", "Win+J"),
    ("Veränderst du deinen eigenen Code, um dich zu verbessern?", "Telegram"),
    ("Wie startet man bei dir die Selbstentwicklung?", "„Starte Selbstentwicklung“"),
])
def test_self_questions_get_the_fixed_answer_in_first_person(question, expected):
    answer = _router().self_answer(question)
    assert answer is not None and expected in answer, (question, answer)
    assert not answer.startswith("Du ")


@pytest.mark.parametrize("question", [
    "Welches Modell empfiehlst du mir für mein Projekt?",      # nicht Trinitys Modell
    "Warum nutzt du qwen?",                                     # warum -> Modell mit Steckbrief
    "Kann man dein Wake-Word ändern?",                          # Änderungswunsch
    "Welches Modell nutzt du für Bilder?",                      # Bilder laufen über Vision
    "Magst du Stille?",
    "Was sind deine vordefinierten Fähigkeiten?",               # kein festes Thema
    "Was hast du bei der letzten Selbstentwicklung geändert?",
    "Wie funktioniert deine Spracherkennung und welche Stimme hast du?",     # zwei Themen
    "Dein Modell ist schlecht.",                                # keine Frage
    "Wie viele Beine hat eine Spinne?",
])
def test_other_questions_stay_with_the_model(question):
    assert _router().self_answer(question) is None


def test_the_answers_follow_the_settings_and_never_name_keys():
    router = _router(wake_word={"enabled": False}, self_dev={"enabled": True},
                     tts={"engine": "pyttsx3", "english_engine": "same"},
                     api_providers={"groq": {"enabled": True, "api_key": "gsk-geheim-1234567890"}},
                     specialists={"enabled": True, "roles": {"fast": {"enabled": True, "model": "openai/gpt-oss-120b"}}})
    assert "gerade ist es ausgeschaltet" in router.self_answer("Welches Wake-Word hast du?")
    assert router.self_answer("Wie startet man bei dir die Selbstentwicklung?").startswith("Nur auf deinen Befehl")
    assert router.self_answer("Mit welcher Stimme sprichst du?") == \
        "Ich spreche mit der Windows-Stimme (pyttsx3), auf Englisch mit derselben Stimme."
    model = router.self_answer("Welches Modell nutzt du?")
    assert "Groq (openai/gpt-oss-120b)" in model and "gsk-geheim" not in model
    assert "Groq" not in _router().self_answer("Welches Modell nutzt du?")
    same = _router(local_llm={"fallback_model": "qwen2.5:7b"})
    assert same.self_answer("Welches Modell nutzt du?") == "Ich laufe lokal über Ollama: Hauptmodell qwen2.5:7b."


def test_handle_user_text_answers_without_the_model_and_can_be_switched_off():
    from backend.tests.test_main import make_core

    core = make_core()
    core.router.ask = MagicMock(return_value={"text": "Du bist mit faster-whisper gespickt.",
                                              "source": "ollama-qwen2.5:7b"})
    result = core.handle_user_text("Wie funktioniert deine Spracherkennung?")
    assert result["text"].startswith("Ich höre lokal mit faster-whisper") and result["source"] == "orchestrator"
    core.router.ask.assert_not_called()

    core = make_core(response={"self_facts_fixed": False})
    core.router.ask = MagicMock(return_value={"text": "Mit Whisper.", "source": "ollama-qwen2.5:7b"})
    assert core._self_fact_answer("Wie funktioniert deine Spracherkennung?") is None


def test_english_questions_stay_with_the_model():
    from backend.tests.test_main import make_core

    core = make_core()
    assert core._self_fact_answer("Which model do you use? Tell me about your whisper stt.") is None
