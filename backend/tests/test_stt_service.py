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


# ----------------------------------------------------------------------
# 2026-10-22: Deutsch/Englisch (Nutzer: "ich rede auf Englisch")
# ----------------------------------------------------------------------
def _info(language, probability, probs=()):
    from types import SimpleNamespace

    return SimpleNamespace(language=language, language_probability=probability, all_language_probs=list(probs))


def _segment(text):
    from types import SimpleNamespace

    return SimpleNamespace(text=text)


def test_auto_language_detects_english_once_without_a_second_pass():
    svc = make_service()
    fake_model = MagicMock()
    fake_model.transcribe.return_value = (iter([_segment(" What time is it? ")]), _info("en", 0.93))
    with patch.object(STTService, "_ensure_model_loaded", return_value=fake_model):
        assert svc.transcribe(np.ones(1600, dtype="float32")) == "What time is it?"
    assert svc.last_language == "en" and fake_model.transcribe.call_count == 1
    assert fake_model.transcribe.call_args.kwargs["language"] is None


def test_unsure_or_foreign_detection_falls_back_to_german_and_transcribes_again():
    svc = make_service()
    fake_model = MagicMock()
    fake_model.transcribe.side_effect = [
        (iter([_segment("Ja")]), _info("nl", 0.41, [("nl", 0.41), ("en", 0.30), ("de", 0.25)])),
        (iter([_segment("Ja.")]), _info("de", 1.0)),
    ]
    with patch.object(STTService, "_ensure_model_loaded", return_value=fake_model):
        assert svc.transcribe(np.ones(1600, dtype="float32")) == "Ja."
    assert svc.last_language == "de" and fake_model.transcribe.call_args.kwargs["language"] == "de"


def test_fixed_language_setting_skips_detection():
    svc = make_service(language="de")
    fake_model = MagicMock()
    fake_model.transcribe.return_value = (iter([_segment("Hallo")]), _info("de", 1.0))
    with patch.object(STTService, "_ensure_model_loaded", return_value=fake_model):
        svc.transcribe(np.ones(1600, dtype="float32"))
    assert fake_model.transcribe.call_args.kwargs["language"] == "de" and svc.last_language == "de"


# ----------------------------------------------------------------------
# Beta-Vorbereitung 1.2/1.3 — Geräteliste, Geräteauflösung, Mikrofon-Erkennung
# ----------------------------------------------------------------------
import sys  # noqa: E402

from backend.services.stt_service import (  # noqa: E402
    list_input_devices,
    probe_input_device,
    resolve_input_device,
)


def _dev(name, inputs=1, hostapi=0):
    return {"name": name, "max_input_channels": inputs, "hostapi": hostapi}


def _fake_sd(devices, default_hostapi=0, default_input=1):
    sd = MagicMock()
    sd.query_devices.return_value = devices
    sd.default.hostapi = default_hostapi
    sd.query_hostapis.return_value = {"default_input_device": default_input}
    return sd


def _fake_stream_cm():
    stream = MagicMock()
    stream.read.return_value = (np.zeros((480, 1), dtype="float32"), False)
    cm = MagicMock()
    cm.__enter__.return_value = stream
    cm.__exit__.return_value = False
    return cm


def test_device_list_only_real_inputs_of_default_host_api_without_duplicates():
    devices = [
        _dev("Microsoft Soundmapper - Input"),          # 0 virtuell
        _dev("Mikrofon (Headset)"),                     # 1 echt
        _dev("Lautsprecher", inputs=0),                 # 2 nur Ausgabe
        _dev("Mikrofon (Headset)", hostapi=1),          # 3 andere Host-API
        _dev("Primärer Soundaufnahmetreiber"),          # 4 virtuell
        _dev("Line In (USB)"),                          # 5 echt
        _dev("Line In (USB)"),                          # 6 Duplikat
    ]
    with patch.dict(sys.modules, {"sounddevice": _fake_sd(devices, default_input=1)}):
        result = list_input_devices()
    assert [d["name"] for d in result] == ["Mikrofon (Headset)", "Line In (USB)"]
    assert [d["index"] for d in result] == [1, 5]
    assert [d["default"] for d in result] == [True, False]


def test_device_list_shows_full_name_for_truncated_mme_names():
    """MME kürzt auf ~31 Zeichen; die anderen Host-APIs kennen den vollen Namen."""
    truncated = "Mikrofon (G435 Wireless Gaming"
    full = "Mikrofon (G435 Wireless Gaming Headset)"
    devices = [_dev(truncated, hostapi=0), _dev(full, hostapi=2)]
    with patch.dict(sys.modules, {"sounddevice": _fake_sd(devices, default_input=0)}):
        result = list_input_devices()
    assert result == [{"name": full, "index": 0, "default": True}]


def test_device_list_is_empty_and_never_raises_without_sounddevice():
    with patch.dict(sys.modules, {"sounddevice": None}):
        assert list_input_devices() == []
    broken = MagicMock()
    broken.query_devices.side_effect = OSError("Audiotreiber kaputt")
    with patch.dict(sys.modules, {"sounddevice": broken}):
        assert list_input_devices() == []


def test_resolve_input_device_none_and_blank_mean_windows_default():
    assert resolve_input_device(None) is None
    assert resolve_input_device("") is None
    assert resolve_input_device("   ") is None


def test_resolve_input_device_exact_prefix_and_unknown():
    truncated = "Mikrofon (G435 Wireless Gaming"
    full = "Mikrofon (G435 Wireless Gaming Headset)"
    devices = [_dev("Line In"), _dev(truncated), _dev(full, hostapi=2)]
    with patch.dict(sys.modules, {"sounddevice": _fake_sd(devices, default_input=1)}):
        assert resolve_input_device("Line In") == 0
        assert resolve_input_device(full) == 1          # gespeicherter VOLLER Name -> MME-Index
        assert resolve_input_device(truncated) == 1
        assert resolve_input_device("Gibt es nicht") is None  # Headset abgesteckt -> Standardgerät


def test_output_devices_listed_and_resolved_like_inputs():
    """2026-11-22 (Stimme): dieselbe Liste für Ausgabegeräte, ohne Soundmapper und Primären Soundtreiber."""
    from backend.services.stt_service import list_audio_devices, resolve_audio_device

    def out(name, hostapi=0):
        return {"name": name, "max_input_channels": 0, "max_output_channels": 2, "hostapi": hostapi}

    devices = [out("Microsoft Soundmapper - Output"), out("Kopfhörer (G435 Wireless Gaming"), _dev("Mikrofon (G435)"),
               out("4 - C27F390 (AMD High Definitio"), out("Primärer Soundtreiber"),
               out("Kopfhörer (G435 Wireless Gaming Headset)", hostapi=2)]
    fake = _fake_sd(devices)
    fake.query_hostapis.return_value = {"default_input_device": 2, "default_output_device": 1}
    with patch.dict(sys.modules, {"sounddevice": fake}):
        result = list_audio_devices("output")
        assert result == [{"name": "Kopfhörer (G435 Wireless Gaming Headset)", "index": 1, "default": True},
                          {"name": "4 - C27F390 (AMD High Definitio", "index": 3, "default": False}]
        assert resolve_audio_device("Kopfhörer (G435 Wireless Gaming Headset)", "output") == 1
        assert resolve_audio_device("4 - C27F390 (AMD High Definitio", "output") == 3
        assert resolve_audio_device("Mikrofon (G435)", "output") is None          # Eingang ist kein Ausgabegerät
        assert resolve_audio_device("", "output") is None


def test_probe_input_device_true_when_stream_opens_false_when_not():
    fake = MagicMock()
    fake.InputStream.return_value = _fake_stream_cm()
    with patch.dict(sys.modules, {"sounddevice": fake}):
        assert probe_input_device() is True
    fake.InputStream.side_effect = OSError("Invalid device")
    with patch.dict(sys.modules, {"sounddevice": fake}):
        assert probe_input_device() is False
    with patch.dict(sys.modules, {"sounddevice": None}):
        assert probe_input_device() is False


def test_record_marks_input_unavailable_when_stream_cannot_open():
    """Ohne Mikrofon scheitert das Öffnen sofort -> TrinityCore muss das von
    "niemand spricht" unterscheiden können (sonst Endlosschleife ohne Pause)."""
    svc = make_service()
    assert svc.input_available is None
    fake = MagicMock()
    fake.InputStream.side_effect = OSError("Error opening InputStream")
    with patch.dict(sys.modules, {"sounddevice": fake}):
        audio = svc.record_until_silence()
    assert audio.size == 0
    assert svc.input_available is False


def test_record_marks_input_unavailable_when_sounddevice_is_missing():
    svc = make_service()
    with patch.dict(sys.modules, {"sounddevice": None}):
        assert svc.record_until_silence().size == 0
    assert svc.input_available is False


def test_record_marks_input_available_even_if_nobody_speaks():
    svc = make_service(no_speech_timeout_seconds=0)
    fake = MagicMock()
    fake.InputStream.return_value = _fake_stream_cm()
    with patch.dict(sys.modules, {"sounddevice": fake}):
        audio = svc.record_until_silence()
    assert audio.size == 0
    assert svc.input_available is True  # Stream ging auf, nur keine Sprache


def test_record_uses_the_microphone_chosen_in_the_wizard():
    svc = make_service(input_device="Line In", no_speech_timeout_seconds=0)
    fake = _fake_sd([_dev("Mikrofon (Headset)"), _dev("Line In")], default_input=0)
    fake.InputStream.return_value = _fake_stream_cm()
    with patch.dict(sys.modules, {"sounddevice": fake}):
        svc.record_until_silence()
    assert fake.InputStream.call_args.kwargs["device"] == 1


def test_record_without_configured_device_uses_windows_default():
    svc = make_service(no_speech_timeout_seconds=0)
    fake = MagicMock()
    fake.InputStream.return_value = _fake_stream_cm()
    with patch.dict(sys.modules, {"sounddevice": fake}):
        svc.record_until_silence()
    assert fake.InputStream.call_args.kwargs["device"] is None


# ----------------------------------------------------------------------
# Beta 2.1/2.2 — abbrechbare Aufnahme und Mikrofon-Kalibrierung
# ----------------------------------------------------------------------
import pytest  # noqa: E402


def _frame(amplitude):
    return (np.full((480, 1), amplitude, dtype="float32"), False)


def _stream_cm(frames):
    stream = MagicMock()
    it = iter(frames)
    stream.read.side_effect = lambda _n: next(it)
    cm = MagicMock()
    cm.__enter__.return_value = stream
    cm.__exit__.return_value = False
    return cm


def _fake_clock(step=0.1):
    counter = {"t": 0.0}

    def monotonic():
        counter["t"] += step
        return counter["t"]

    return monotonic


def test_recording_stops_immediately_when_the_abort_check_fires_before_speech():
    svc = make_service(no_speech_timeout_seconds=30)
    fake = MagicMock()
    fake.InputStream.return_value = _stream_cm([_frame(0.0)] * 5)
    with patch.dict(sys.modules, {"sounddevice": fake}):
        audio = svc.record_until_silence(abort_check=lambda: True)
    assert audio.size == 0
    assert svc.input_available is True   # kein Mikrofonproblem, nur abgebrochen


def test_abort_check_is_ignored_once_the_user_is_speaking():
    """Eine laufende Äußerung darf nie mittendrin abgeschnitten werden."""
    svc = make_service(silence_seconds=0.03)
    loud, quiet = _frame(0.5), _frame(0.0)
    fake = MagicMock()
    fake.InputStream.return_value = _stream_cm([loud, loud, quiet, quiet, quiet])
    with patch.dict(sys.modules, {"sounddevice": fake}):
        audio = svc.record_until_silence(abort_check=lambda: True)
    assert audio.size > 0


def test_recording_without_abort_check_behaves_as_before():
    svc = make_service(no_speech_timeout_seconds=0)
    fake = MagicMock()
    fake.InputStream.return_value = _stream_cm([_frame(0.0)])
    with patch.dict(sys.modules, {"sounddevice": fake}):
        assert svc.record_until_silence().size == 0


def test_calibration_derives_thresholds_from_the_room_noise_and_applies_them_live():
    svc = make_service()
    fake = MagicMock()
    fake.InputStream.return_value = _stream_cm([_frame(0.01)] * 500)
    with patch.dict(sys.modules, {"sounddevice": fake}), \
         patch("backend.services.stt_service.time.monotonic", _fake_clock()):
        result = svc.calibrate(5.0)

    assert result["ambient"] == pytest.approx(0.01)
    assert result["energy_threshold"] == pytest.approx(0.03)          # 3 x Grundpegel
    assert result["interrupt_energy_threshold"] == pytest.approx(0.0525)  # 1,75 x energy
    assert svc.energy_threshold == pytest.approx(0.03)                # sofort wirksam
    assert svc.interrupt_energy_threshold == pytest.approx(0.0525)
    assert svc.input_available is True


def test_calibration_thresholds_stay_within_sane_bounds():
    quiet = make_service()
    loud = make_service()
    for svc, level in ((quiet, 0.0), (loud, 0.3)):
        fake = MagicMock()
        fake.InputStream.return_value = _stream_cm([_frame(level)] * 500)
        with patch.dict(sys.modules, {"sounddevice": fake}), \
             patch("backend.services.stt_service.time.monotonic", _fake_clock()):
            svc.calibrate(5.0)
    assert quiet.energy_threshold == pytest.approx(0.004)   # nie unter dem Minimum (sonst löst Rauschen aus)
    assert loud.energy_threshold == pytest.approx(0.05)     # nie über dem Maximum (sonst hört sie nichts mehr)
    assert loud.interrupt_energy_threshold <= 0.08


def test_calibration_ignores_a_single_cough_for_the_base_level():
    svc = make_service()
    # Die Messung liest bei 5s ~50 Frames — das Räuspern muss mitten darin liegen.
    frames = [_frame(0.01)] * 20 + [_frame(0.4)] * 3 + [_frame(0.01)] * 477
    fake = MagicMock()
    fake.InputStream.return_value = _stream_cm(frames)
    with patch.dict(sys.modules, {"sounddevice": fake}), \
         patch("backend.services.stt_service.time.monotonic", _fake_clock()):
        result = svc.calibrate(5.0)
    assert result["ambient"] == pytest.approx(0.01)   # Median: das Räuspern zählt nicht
    assert result["energy_threshold"] == pytest.approx(0.03)


def test_calibration_without_a_microphone_returns_none_and_marks_it_unavailable():
    svc = make_service()
    fake = MagicMock()
    fake.InputStream.side_effect = OSError("Error opening InputStream")
    with patch.dict(sys.modules, {"sounddevice": fake}):
        assert svc.calibrate(5.0) is None
    assert svc.input_available is False
    with patch.dict(sys.modules, {"sounddevice": None}):
        assert make_service().calibrate(5.0) is None


def test_calibration_uses_the_chosen_microphone():
    svc = make_service(input_device="Line In")
    fake = _fake_sd([_dev("Mikrofon (Headset)"), _dev("Line In")], default_input=0)
    fake.InputStream.return_value = _stream_cm([_frame(0.01)] * 500)
    with patch.dict(sys.modules, {"sounddevice": fake}), \
         patch("backend.services.stt_service.time.monotonic", _fake_clock()):
        svc.calibrate(5.0)
    assert fake.InputStream.call_args.kwargs["device"] == 1


def test_the_name_is_passed_as_hotword_and_can_be_switched_off():
    """Fähigkeiten-Test 2026-10-28 (echt): „Hallo Trinity“ -> „Trinitill“; mit dem Hotword richtig, sonst unverändert."""
    fake_model = MagicMock()
    fake_model.transcribe.return_value = ([], MagicMock(language="de", language_probability=0.99))
    with patch.object(STTService, "_ensure_model_loaded", return_value=fake_model):
        make_service().transcribe(np.ones(1600, dtype="float32"))
        assert fake_model.transcribe.call_args.kwargs["hotwords"] == "Trinity"
        make_service(hotwords="").transcribe(np.ones(1600, dtype="float32"))
        assert "hotwords" not in fake_model.transcribe.call_args.kwargs
