"""Tests für STTService — Phase 7.1.3: stt.vad_threshold muss tatsächlich an
faster-whisper's Silero-VAD-Filter durchgereicht werden, nicht nur ausgelesen
und ignoriert werden."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np

from backend.services.stt_service import STTService


def make_service(**overrides):
    settings = {"stt": {"model": "medium", "device": "cpu"}}
    settings["stt"].update(overrides)
    return STTService(settings)


def test_vad_threshold_defaults_to_silero_default():
    svc = make_service()
    assert svc.vad_threshold == 0.5


def test_vad_threshold_reads_from_settings():
    svc = make_service(vad_threshold=0.7)
    assert svc.vad_threshold == 0.7


def test_transcribe_passes_vad_threshold_to_whisper():
    svc = make_service(vad_threshold=0.65)
    fake_model = MagicMock()
    fake_model.transcribe.return_value = ([], MagicMock())
    with patch.object(STTService, "_ensure_model_loaded", return_value=fake_model):
        svc.transcribe(np.ones(1600, dtype="float32"))

    _, kwargs = fake_model.transcribe.call_args
    assert kwargs["vad_filter"] is True
    assert kwargs["vad_parameters"] == {"threshold": 0.65}


def test_transcribe_empty_audio_never_touches_model():
    svc = make_service()
    with patch.object(STTService, "_ensure_model_loaded") as mock_load:
        result = svc.transcribe(np.zeros(0, dtype="float32"))
    assert result == ""
    mock_load.assert_not_called()


def test_transcribe_returns_empty_string_and_no_crash_on_model_error():
    svc = make_service()
    with patch.object(STTService, "_ensure_model_loaded", side_effect=RuntimeError("boom")):
        result = svc.transcribe(np.ones(1600, dtype="float32"))
    assert result == ""
