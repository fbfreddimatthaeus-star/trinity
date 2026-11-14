"""stimme_check.py (Fähigkeiten-Lauf 2026-10-28): Wortfehlerrate und Umrechnung auf 16 kHz — ohne Modelle."""
from __future__ import annotations

import numpy as np

from tools.beta_scenarios import stimme_check as sc


def test_word_error_rate_ignores_case_and_punctuation():
    assert sc.wer("Wie spät ist es gerade?", "wie spät ist es gerade") == 0.0
    assert sc.wer("What time is it right now?", "What time is it now") == 0.167
    assert sc.wer("Hallo Welt", "") == 1.0
    assert sc.wer("", "") == 0.0


def test_audio_is_resampled_to_16k_mono_float32():
    stereo = np.zeros((24000, 2), dtype="float64")
    audio = sc.to_16k(stereo, 24000)
    assert audio.dtype == np.float32 and audio.ndim == 1 and len(audio) == 16000
    assert len(sc.to_16k(np.zeros(16000), 16000)) == 16000


def test_the_sentence_lists_cover_both_languages_and_both_wake_sides():
    assert sc.ENGLISH and sc.GERMAN and sc.WAKE_POSITIVE and sc.WAKE_NEGATIVE
    assert all("jarvis" in text.lower() for text in sc.WAKE_POSITIVE)
    assert not any("jarvis" in text.lower() for text in sc.WAKE_NEGATIVE)
