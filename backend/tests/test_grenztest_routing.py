"""Grenztest 2026-11-02 (echt): zwei Fragen gingen ohne Kontext an Groq.
s07 „Wie weckt man dich auf?“ -> Groq: „indem du mir schreibst“ (richtig: Wake-Word bzw. Win+J, steht im Steckbrief).
m05 „Kannst du das nochmal auf Deutsch sagen?“ -> Groq kannte die vorige Antwort nicht und sagte seinen eigenen
System-Prompt auf. Beide bleiben jetzt lokal."""
from __future__ import annotations

import pytest

from backend.services.specialists import fast_local_reason


@pytest.mark.parametrize("text", ["Wie weckt man dich auf?", "Wie weckt man dich?", "Womit wecke ich dich?"])
def test_wake_questions_are_about_trinity(text):
    assert fast_local_reason(text) == "trinity"


@pytest.mark.parametrize("text", [
    "Kannst du das nochmal auf Deutsch sagen?",
    "Kannst du mir das bitte noch einmal auf Englisch sagen?",
    "Could you say that again in German please?",
    "Kannst du deine letzte Antwort übersetzen?",
    "Wiederhole bitte, was du gerade gesagt hast.",
])
def test_repeat_and_translate_requests_are_followups(text):
    assert fast_local_reason(text) == "anschluss"


@pytest.mark.parametrize("text", [
    "Was heißt Apfel auf Englisch?",
    "Übersetze 'good morning' ins Deutsche.",
    "Wie viele Planeten hat unser Sonnensystem?",
    "Wie wecke ich meinen Sohn sanft auf?",
])
def test_standalone_questions_still_may_go_to_groq(text):
    assert fast_local_reason(text) in (None, "pronomen", "persoenlich")
    assert fast_local_reason(text) not in ("anschluss", "trinity")


def test_activation_question_is_about_trinity_but_other_activations_are_not():
    assert fast_local_reason("Wie aktiviere ich dich?") == "trinity"
    assert fast_local_reason("Wie aktiviere ich den Dunkelmodus?") != "trinity"


@pytest.mark.parametrize("text", ["Welches Datum ist in 100 Tagen?", "Wie viele Wochen hat ein Jahr?",
                                  "Welchen Monat haben wir?"])
def test_german_questions_stay_german_after_english_talk(text):
    from backend.services import language

    assert language.detect(text, default=language.ENGLISH) == language.GERMAN


@pytest.mark.parametrize("text", ["What is the date in 100 days?", "How many weeks does a year have?",
                                  "Is it going to rain in Berlin?"])
def test_english_questions_stay_english(text):
    from backend.services import language

    assert language.detect(text) == language.ENGLISH
