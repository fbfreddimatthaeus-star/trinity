"""Tests für WakeWordService — Phase 7.1.2 (real live gegen echtes Mikrofon
verifiziert, siehe STATUS.md). Zwei reale Bugs hier abgesichert:
1. Model() ohne inference_framework versucht zuerst tflite_runtime zu
   importieren, das in diesem Stack nicht installiert ist (onnxruntime schon).
2. Ohne Cooldown feuert ein einzelnes gesprochenes Wake-Word mehrfach
   hintereinander (ein Score > Schwelle hält oft mehrere 80ms-Frames an)."""
from __future__ import annotations

import importlib.util
import sys
import threading
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from backend.services.wake_word import WakeWordService

# openwakeword installiert install.bat separat und optional (Regel 10) — Tests, die das
# echte Paket patchen, brauchen es.
needs_openwakeword = pytest.mark.skipif(importlib.util.find_spec("openwakeword") is None,
                                        reason="openwakeword (optional) nicht installiert")


def make_service(on_wake=None, **overrides):
    # diese Tests prüfen den alten Weg (openWakeWord); der eigene Erkenner „Trinity“ steht unten
    settings = {"wake_word": {"enabled": True, "model": "hey_jarvis", "engine": "openwakeword"}}
    settings["wake_word"].update(overrides)
    return WakeWordService(settings, on_wake=on_wake or MagicMock())


def _fake_stream(frames):
    """sd.InputStream(...) als Context-Manager-Mock — .read() liefert der
    Reihe nach `frames`. Muss exakt so oft aufgerufen werden wie Frames
    übergeben wurden (die Tests stoppen den Listener rechtzeitig selbst)."""
    stream = MagicMock()
    it = iter(frames)
    stream.read.side_effect = lambda _chunk: next(it)
    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=stream)
    cm.__exit__ = MagicMock(return_value=False)
    return cm


def test_start_noop_when_disabled():
    svc = make_service(enabled=False)
    svc.start(conversation_loop_active=False)
    assert svc.is_running() is False


def test_start_noop_when_conversation_loop_already_active():
    svc = make_service()
    svc.start(conversation_loop_active=True)
    assert svc.is_running() is False


def test_start_noop_when_openwakeword_not_installed():
    svc = make_service()
    with patch.dict(sys.modules, {"openwakeword": None}):
        svc.start(conversation_loop_active=False)
    assert svc.is_running() is False


@needs_openwakeword
def test_run_loads_model_with_onnx_backend_not_default_tflite():
    """Realer Bug (Phase 7.1.2): ohne inference_framework='onnx' scheitert
    Model() unter diesem Stack mit ModuleNotFoundError('tflite_runtime')."""
    svc = make_service()
    frame = np.zeros(1280, dtype=np.int16).reshape(-1, 1)
    stream_cm = _fake_stream([(frame, False)])

    fake_oww = MagicMock()

    def _predict(_audio):
        svc._stop_event.set()
        return {"hey_jarvis": 0.1}

    fake_oww.predict.side_effect = _predict

    svc._stop_event = threading.Event()
    with patch("openwakeword.utils.download_models") as mock_download, \
         patch("openwakeword.model.Model", return_value=fake_oww) as mock_model, \
         patch("sounddevice.InputStream", return_value=stream_cm):
        svc._run()

    mock_model.assert_called_once_with(wakeword_models=["hey_jarvis"], inference_framework="onnx")
    mock_download.assert_called_once_with(model_names=["hey_jarvis"])
    assert svc.is_running() is False  # _run() räumt _running im finally auf


@needs_openwakeword
def test_run_triggers_on_wake_above_threshold_once_per_utterance():
    cb = MagicMock()
    svc = make_service(on_wake=cb)
    frame = np.zeros(1280, dtype=np.int16).reshape(-1, 1)
    stream_cm = _fake_stream([(frame, False), (frame, False)])

    fake_oww = MagicMock()
    calls = {"n": 0}

    def _predict(_audio):
        calls["n"] += 1
        if calls["n"] >= 2:
            svc._stop_event.set()
        return {"hey_jarvis": 0.9}

    fake_oww.predict.side_effect = _predict

    svc._stop_event = threading.Event()
    with patch("openwakeword.utils.download_models"), \
         patch("openwakeword.model.Model", return_value=fake_oww), \
         patch("sounddevice.InputStream", return_value=stream_cm):
        svc._run()

    cb.assert_called_once()  # Cooldown (REARM_SECONDS) unterdrückt den 2. Treffer


@needs_openwakeword
def test_run_ignores_score_below_threshold():
    cb = MagicMock()
    svc = make_service(on_wake=cb)
    frame = np.zeros(1280, dtype=np.int16).reshape(-1, 1)
    stream_cm = _fake_stream([(frame, False)])

    fake_oww = MagicMock()

    def _predict(_audio):
        svc._stop_event.set()
        return {"hey_jarvis": 0.4}  # unter der Standard-Schwelle 0.5

    fake_oww.predict.side_effect = _predict

    svc._stop_event = threading.Event()
    with patch("openwakeword.utils.download_models"), \
         patch("openwakeword.model.Model", return_value=fake_oww), \
         patch("sounddevice.InputStream", return_value=stream_cm):
        svc._run()

    cb.assert_not_called()


@needs_openwakeword
def test_run_never_crashes_process_on_unexpected_error():
    """Regel 10: ein Fehler im Listener darf den Rest von Trinity nie mitreißen."""
    svc = make_service()
    with patch("openwakeword.utils.download_models"), \
         patch("openwakeword.model.Model", side_effect=RuntimeError("boom")):
        svc._run()  # darf nicht raisen
    assert svc.is_running() is False


@needs_openwakeword
def test_start_stop_start_cycle_restarts_cleanly(monkeypatch):
    """Game Modus (Phase 7.3) schaltet den Listener wiederholt an/aus — ein
    zweiter start() während er noch läuft darf keinen zweiten Mikro-Stream
    öffnen, und stop()+start() muss danach sauber neu anlaufen können."""
    svc = make_service()
    started = threading.Event()
    keep_alive = threading.Event()

    def fake_run(self):
        started.set()
        keep_alive.wait(timeout=2)

    monkeypatch.setattr(WakeWordService, "_run", fake_run)

    svc.start(conversation_loop_active=False)
    assert started.wait(timeout=2)
    first_thread = svc._thread

    svc.start(conversation_loop_active=False)  # bereits aktiv -> No-Op
    assert svc._thread is first_thread

    svc.stop()
    keep_alive.set()
    first_thread.join(timeout=2)

    started.clear()
    keep_alive.clear()
    svc.start(conversation_loop_active=False)  # nach stop() -> darf neu starten
    assert started.wait(timeout=2)
    assert svc._thread is not first_thread
    keep_alive.set()
    svc._thread.join(timeout=2)


# ----------------------------------------------------------------------
# 2026-11-11: eigener Erkenner „Trinity“ (PhraseSpotter, Whisper) statt openWakeWord
# ----------------------------------------------------------------------
from backend.services.wake_word import FRAME_SAMPLES, WAKE_PHRASE_RE, PhraseSpotter  # noqa: E402


def _frames(seconds: float, loud: bool) -> list:
    n = max(1, round(seconds * 16000 / FRAME_SAMPLES))
    return [np.full(FRAME_SAMPLES, 0.1 if loud else 0.0, dtype=np.float32) for _ in range(n)]


def test_phrase_regex_knows_the_name_and_its_real_transcripts_but_not_lookalikes():
    for text in ("Hey Trinity!", "trinity, wie spät ist es", "Hey Triniti.", "Hey Trinitie", "Trinität?"):
        assert WAKE_PHRASE_RE.search(text), text
    for text in ("Wir trinken Tee", "Trinidad liegt in der Karibik", "Infinity", "drei Tische bitte", "Hey Siri"):
        assert not WAKE_PHRASE_RE.search(text), text


def test_spotter_transcribes_only_short_speech_and_fires_on_the_name():
    heard = []

    def transcribe(audio):
        heard.append(len(audio))
        return "Hey Trinity"

    spotter = PhraseSpotter(transcribe, energy_threshold=0.05)
    results = [spotter.feed(f) for f in _frames(2.0, False)]                 # Stille: nichts mitgeschrieben
    assert not any(results) and heard == []
    results = [spotter.feed(f) for f in _frames(0.8, True) + _frames(0.6, False)]
    assert results.count(True) == 1 and len(heard) == 1          # feuert nach 0,5 s Stille
    results = [spotter.feed(f) for f in _frames(0.08, True) + _frames(0.6, False)]   # Knacken: zu kurz
    assert not any(results) and len(heard) == 1
    results = [spotter.feed(f) for f in _frames(4.0, True) + _frames(0.6, False)]    # Reden im Raum: zu lang
    assert not any(results) and len(heard) == 1


def test_spotter_ignores_other_words_and_transcription_errors():
    spotter = PhraseSpotter(lambda audio: "Wir trinken Tee", energy_threshold=0.05)
    assert not any(spotter.feed(f) for f in _frames(1.0, True) + _frames(0.6, False))
    assert spotter.last_text == "Wir trinken Tee"

    def broken(audio):
        raise RuntimeError("Whisper kaputt")

    spotter = PhraseSpotter(broken, energy_threshold=0.05)
    assert not any(spotter.feed(f) for f in _frames(1.0, True) + _frames(0.6, False))


def test_trinity_engine_is_the_default_and_wakes_once(monkeypatch):
    woke = MagicMock()
    svc = WakeWordService({"wake_word": {"enabled": True}}, on_wake=woke)
    assert svc.engine == "trinity"
    spotter = PhraseSpotter(lambda audio: "Hey Trinity", energy_threshold=0.05)
    monkeypatch.setattr(svc, "make_spotter", lambda: spotter)
    frames = [f[:, None] for f in _frames(0.8, True) + _frames(0.6, False) + _frames(0.8, True) + _frames(0.6, False)]
    calls = iter(frames)

    def read(_n):
        try:
            return next(calls), None
        except StopIteration:
            svc._stop_event.set()
            return np.zeros((FRAME_SAMPLES, 1), dtype=np.float32), None

    stream = MagicMock()
    stream.read.side_effect = read
    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=stream)
    cm.__exit__ = MagicMock(return_value=False)
    with patch("sounddevice.InputStream", return_value=cm):
        svc._run_trinity()
    assert woke.call_count == 1                 # zweites „Trinity“ innerhalb von REARM_SECONDS zählt nicht doppelt
    assert svc.is_running() is False
