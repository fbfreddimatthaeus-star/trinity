"""Linie Z2 — kokoro-onnx in TTSService: satzweise, unterbrechbar, Fallback pyttsx3 (kokoro_onnx nachgebildet)."""
from __future__ import annotations

import sys
import threading
import types
from unittest.mock import MagicMock

import numpy as np
import pytest

from backend.services import tts_service as tts_module
from backend.services.tts_service import TTSService, _split_sentences


class FakeKokoro:
    created: list = []

    def __init__(self, model_path, voices_path):
        self.model_path, self.voices_path = model_path, voices_path
        self.calls = []

    def create(self, text, voice=None, speed=1.0, lang="en-us"):
        self.calls.append((text, voice, speed, lang))
        if text == "KAPUTT":
            raise RuntimeError("Synthese kaputt")
        return np.zeros(10, dtype="float32"), 24000


@pytest.fixture
def kokoro_files(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "kokoro_onnx", types.SimpleNamespace(Kokoro=FakeKokoro))
    (tmp_path / "m.onnx").write_bytes(b"x")
    (tmp_path / "v.bin").write_bytes(b"x")
    np.save(tmp_path / "stimme.npy", np.ones((510, 1, 256), dtype="float32"))
    return tmp_path


def service(tmp_path, voice="af_heart", **extra):
    cfg = {"engine": "kokoro", "kokoro": {"model_path": str(tmp_path / "m.onnx"), "voices_path": str(tmp_path / "v.bin"),
                                          "voice": voice, "lang": "de", "speed": 1.1, **extra}}
    svc = TTSService({"tts": cfg})
    svc._speak_pyttsx3 = MagicMock(return_value=True)
    svc._play_interruptible = MagicMock(return_value=True)
    return svc


def test_sentences_are_split_and_long_ones_cut_at_commas():
    assert _split_sentences("Hallo. Wie geht's? Gut!") == ["Hallo.", "Wie geht's?", "Gut!"]
    long = ", ".join(["Teil"] * 200) + "."
    parts = _split_sentences(long, max_chars=100)
    assert all(len(p) <= 100 for p in parts) and "".join(parts).replace(",", "").replace(" ", "").startswith("Teil")


def test_kokoro_speaks_sentence_by_sentence_in_german(kokoro_files):
    svc = service(kokoro_files)
    assert svc.speak("Erster Satz. Zweiter Satz.") is True
    assert [c[0] for c in svc._kokoro.calls] == ["Erster Satz.", "Zweiter Satz."]
    assert all(c[1:] == ("af_heart", 1.1, "de") for c in svc._kokoro.calls)
    assert svc._play_interruptible.call_count == 2
    svc._speak_pyttsx3.assert_not_called()


def test_english_replies_use_the_english_kokoro_voice_even_with_pyttsx3_as_engine(kokoro_files):
    """2026-10-22 (Nutzer: "ich rede auf Englisch"): Englisch spricht kokoro mit englischer Stimme, ohne die
    deutsche Aussprache-Umschreibung; Deutsch bleibt bei tts.engine."""
    svc = service(kokoro_files, voice=str(kokoro_files / "stimme.npy"))
    svc.engine = "pyttsx3"
    svc._pronunciation_patterns = [(tts_module.re.compile("Download"), "Daunlod")]
    assert svc.speak("It is ten past nine. Your download is done.") is True
    assert [c[1:] for c in svc._kokoro.calls] == [("af_heart", 1.1, "en-us")] * 2
    assert "Daunlod" not in " ".join(c[0] for c in svc._kokoro.calls)
    svc._speak_pyttsx3.assert_not_called()
    svc.speak("Es ist zehn nach neun.")
    svc._speak_pyttsx3.assert_called_once()                           # Deutsch: weiter die Windows-Stimme
    svc.speak("It is ten past nine and you are done.", engine="pyttsx3")
    assert svc._speak_pyttsx3.call_count == 2                         # Systemansage mit fester Engine bleibt


def test_english_falls_back_when_kokoro_is_missing_or_switched_off(tmp_path, kokoro_files):
    svc = service(tmp_path / "fehlt", english_engine="kokoro")
    svc.engine = "pyttsx3"
    assert svc.speak("What time is it? It is nine.") is True
    svc._speak_pyttsx3.assert_called_once()
    off = TTSService({"tts": {"engine": "pyttsx3", "english_engine": "same"}})
    off._speak_pyttsx3 = MagicMock(return_value=True)
    off._speak_kokoro = MagicMock()
    off.speak("What time is it? It is nine.")
    off._speak_kokoro.assert_not_called()


def test_own_style_file_is_used_as_voice(kokoro_files):
    svc = service(kokoro_files, voice=str(kokoro_files / "stimme.npy"))
    svc.speak("Hallo.")
    voice = svc._kokoro.calls[0][1]
    assert isinstance(voice, np.ndarray) and voice.shape == (510, 1, 256)


def test_interrupt_stops_playback_and_further_sentences(kokoro_files):
    svc = service(kokoro_files)
    interrupt = threading.Event()

    def play(samples, rate, event):
        interrupt.set()          # Nutzer spricht während des ersten Satzes
        return False

    svc._play_interruptible = MagicMock(side_effect=play)
    assert svc.speak("Eins. Zwei. Drei. Vier.", interrupt_event=interrupt) is False
    assert svc._play_interruptible.call_count == 1


def test_missing_model_files_fall_back_to_pyttsx3(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "kokoro_onnx", types.SimpleNamespace(Kokoro=FakeKokoro))
    svc = service(tmp_path)                      # Dateien existieren nicht
    assert svc.speak("Hallo.") is True
    svc._speak_pyttsx3.assert_called_once()
    assert svc.speak("Nochmal.") is True          # kein zweiter Ladeversuch
    assert svc._speak_pyttsx3.call_count == 2


def test_missing_package_falls_back_to_pyttsx3(kokoro_files, monkeypatch):
    monkeypatch.setitem(sys.modules, "kokoro_onnx", None)          # "import kokoro_onnx" -> ImportError
    svc = service(kokoro_files)
    assert svc.speak("Hallo.") is True
    svc._speak_pyttsx3.assert_called_once()


def test_synthesis_error_before_any_sound_falls_back(kokoro_files):
    svc = service(kokoro_files)
    assert svc.speak("KAPUTT") is True
    svc._speak_pyttsx3.assert_called_once()
    svc._play_interruptible.assert_not_called()


def test_relative_paths_are_project_relative():
    assert TTSService._project_path(".tts_models/x.onnx") == tts_module.PROJECT_ROOT / ".tts_models" / "x.onnx"


def test_turn_language_decides_for_short_replies_but_clear_german_stays_german(kokoro_files):
    svc = service(kokoro_files)
    svc.engine = "pyttsx3"
    svc.turn_language = "en"
    svc.speak("Eight legs.")
    assert svc._kokoro.calls[-1][1:] == ("af_heart", 1.1, "en-us")
    svc.speak("Ich bin noch da. Brauchst du was?")
    svc._speak_pyttsx3.assert_called_once()
