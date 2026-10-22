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
