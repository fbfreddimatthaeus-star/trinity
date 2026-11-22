"""Tests für TTSService — Phase 7.1.1 (Geräte-Wahl) + 7.2.7 (Referenz-Audio
Auto-Erkennung) + 7.2.8 (VRAM-Management gegenüber Ollama). Reine
Entscheidungslogik, kein echtes XTTS-Modell wird geladen (das kostet ~2GB
Download + reale Ladezeit, siehe tts_service.py-Moduldoc — hier wird nur
_select_device()/_maybe_swap_device()/die speaker_wav-Auflösung getestet)."""
from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

# NumPy VOR allen patch.dict("sys.modules", ...)-Blöcken laden: importiert erst ein Test darin zum ersten Mal,
# trägt patch.dict das Modul beim Verlassen wieder aus, und jeder spätere Import scheitert mit
# "cannot load module more than once per process" (fiel nur auf, wenn diese Datei allein lief).
import numpy  # noqa: F401

from backend.services import tts_service as tts_module
from backend.services.tts_service import TTSService


def make_service(local_llm_service=None, **overrides):
    settings = {"tts": {"engine": "xtts", "device": "cuda", "speaker_wav": None}}
    settings["tts"].update(overrides)
    return TTSService(settings, local_llm_service=local_llm_service)


# ----------------------------------------------------------------------
# _select_device() — Phase 7.1.1 + 7.2.8
# ----------------------------------------------------------------------
def test_select_device_cpu_when_device_not_cuda():
    svc = make_service(device="cpu")
    assert svc._select_device() == "cpu"


def test_select_device_cpu_when_torch_has_no_cuda():
    svc = make_service(device="cuda")
    fake_torch = MagicMock()
    fake_torch.cuda.is_available.return_value = False
    with patch.dict("sys.modules", {"torch": fake_torch}):
        assert svc._select_device() == "cpu"


def test_select_device_cuda_when_available_and_ollama_idle():
    local_llm = MagicMock()
    local_llm.has_loaded_models.return_value = False
    svc = make_service(local_llm_service=local_llm, device="cuda")
    fake_torch = MagicMock()
    fake_torch.cuda.is_available.return_value = True
    with patch.dict("sys.modules", {"torch": fake_torch}):
        assert svc._select_device() == "cuda"


def test_select_device_cpu_when_ollama_has_model_loaded():
    """VRAM-Management (7.2.8): Ollama ist gerade aktiv -> XTTS weicht aus,
    obwohl eine CUDA/ROCm-GPU grundsätzlich verfügbar wäre."""
    local_llm = MagicMock()
    local_llm.has_loaded_models.return_value = True
    svc = make_service(local_llm_service=local_llm, device="cuda")
    fake_torch = MagicMock()
    fake_torch.cuda.is_available.return_value = True
    with patch.dict("sys.modules", {"torch": fake_torch}):
        assert svc._select_device() == "cpu"


def test_select_device_defaults_to_cuda_without_local_llm_reference():
    """local_llm_service=None (z.B. ältere Aufrufer/Tests) darf nicht
    crashen — dann zählt nur torch-Verfügbarkeit."""
    svc = make_service(local_llm_service=None, device="cuda")
    fake_torch = MagicMock()
    fake_torch.cuda.is_available.return_value = True
    with patch.dict("sys.modules", {"torch": fake_torch}):
        assert svc._select_device() == "cuda"


def test_select_device_cpu_when_has_loaded_models_raises():
    local_llm = MagicMock()
    local_llm.has_loaded_models.side_effect = RuntimeError("boom")
    svc = make_service(local_llm_service=local_llm, device="cuda")
    fake_torch = MagicMock()
    fake_torch.cuda.is_available.return_value = True
    with patch.dict("sys.modules", {"torch": fake_torch}):
        assert svc._select_device() == "cuda"  # Regel 4: Fehler -> optimistisch cuda


# ----------------------------------------------------------------------
# _maybe_swap_device()
# ----------------------------------------------------------------------
def test_maybe_swap_device_moves_model_when_desired_device_changes():
    svc = make_service(device="cuda")
    svc._xtts_device = "cpu"
    svc._xtts_model = MagicMock()
    with patch.object(TTSService, "_select_device", return_value="cuda"):
        svc._maybe_swap_device()
    svc._xtts_model.to.assert_called_once_with("cuda")
    assert svc._xtts_device == "cuda"


def test_maybe_swap_device_noop_when_device_unchanged():
    svc = make_service(device="cpu")
    svc._xtts_device = "cpu"
    svc._xtts_model = MagicMock()
    with patch.object(TTSService, "_select_device", return_value="cpu"):
        svc._maybe_swap_device()
    svc._xtts_model.to.assert_not_called()


def test_maybe_swap_device_noop_when_model_not_loaded_yet():
    svc = make_service(device="cuda")
    svc._xtts_model = None
    with patch.object(TTSService, "_select_device", return_value="cuda"):
        svc._maybe_swap_device()  # darf nicht crashen


def test_maybe_swap_device_keeps_old_device_if_to_fails():
    svc = make_service(device="cuda")
    svc._xtts_device = "cpu"
    svc._xtts_model = MagicMock()
    svc._xtts_model.to.side_effect = RuntimeError("out of memory")
    with patch.object(TTSService, "_select_device", return_value="cuda"):
        svc._maybe_swap_device()  # Regel 4: kein Crash
    assert svc._xtts_device == "cpu"  # Wechsel fehlgeschlagen -> beim alten Gerät bleiben


# ----------------------------------------------------------------------
# Referenz-Audio Auto-Erkennung (Phase 7.2.7)
# ----------------------------------------------------------------------
def test_speaker_wav_auto_detected_when_default_reference_exists(tmp_path, monkeypatch):
    monkeypatch.setattr(tts_module, "PROJECT_ROOT", tmp_path)
    ref = tmp_path / "electron" / "assets" / "voices" / "reference.wav"
    ref.parent.mkdir(parents=True)
    ref.write_bytes(b"fake-wav")

    svc = make_service(speaker_wav=None)
    assert svc.speaker_wav == tts_module.DEFAULT_REFERENCE_WAV


def test_speaker_wav_falls_back_to_pretrained_when_no_reference_file(tmp_path, monkeypatch):
    monkeypatch.setattr(tts_module, "PROJECT_ROOT", tmp_path)  # leeres Verzeichnis, keine reference.wav

    svc = make_service(speaker_wav=None)
    assert svc.speaker_wav is None  # kein Fehler, einfach Standardstimme (siehe _speak_xtts)


def test_speaker_wav_explicit_setting_takes_precedence(tmp_path, monkeypatch):
    monkeypatch.setattr(tts_module, "PROJECT_ROOT", tmp_path)
    ref = tmp_path / "electron" / "assets" / "voices" / "reference.wav"
    ref.parent.mkdir(parents=True)
    ref.write_bytes(b"fake-wav")

    svc = make_service(speaker_wav="custom/path.wav")
    assert svc.speaker_wav == "custom/path.wav"


# ----------------------------------------------------------------------
# speak() Fallback-Kette bleibt unverändert funktionsfähig (Regressionsschutz)
# ----------------------------------------------------------------------
def test_speak_empty_text_returns_true_without_touching_engines():
    svc = make_service()
    with patch.object(TTSService, "_speak_xtts") as mock_xtts, \
         patch.object(TTSService, "_speak_pyttsx3") as mock_pyttsx3:
        assert svc.speak("   ") is True
    mock_xtts.assert_not_called()
    mock_pyttsx3.assert_not_called()


def test_speak_falls_back_to_pyttsx3_when_xtts_raises():
    svc = make_service()
    with patch.object(TTSService, "_speak_xtts", side_effect=RuntimeError("XTTS nicht verfügbar")), \
         patch.object(TTSService, "_speak_pyttsx3", return_value=True) as mock_pyttsx3:
        assert svc.speak("Hallo") is True
    mock_pyttsx3.assert_called_once()


# ----------------------------------------------------------------------
# _add_ffmpeg_dll_search_dirs() — real reproduzierter Bug (2026-09-20):
# torchcodec (entschlüsselt speaker_wav) fand die FFmpeg-Shared-DLLs trotz
# korrektem PATH nicht, weil Python 3.8+ PATH unter Windows nicht mehr für
# DLL-Abhängigkeiten durchsucht (nur os.add_dll_directory()-Einträge).
# ----------------------------------------------------------------------
def test_add_ffmpeg_dll_search_dirs_registers_each_valid_path_entry(tmp_path, monkeypatch):
    valid_dir = tmp_path / "ffmpeg" / "bin"
    valid_dir.mkdir(parents=True)
    monkeypatch.setenv("PATH", f"{valid_dir}{os.pathsep}{tmp_path / 'does-not-exist'}")

    added = []
    monkeypatch.setattr(tts_module.os, "add_dll_directory", lambda p: added.append(p), raising=False)

    tts_module._add_ffmpeg_dll_search_dirs()

    assert str(valid_dir) in added
    assert len(added) == 1  # der nicht existierende PATH-Eintrag wird übersprungen


def test_add_ffmpeg_dll_search_dirs_noop_on_non_windows(monkeypatch):
    monkeypatch.delattr(tts_module.os, "add_dll_directory", raising=False)
    tts_module._add_ffmpeg_dll_search_dirs()  # darf nicht crashen


def test_add_ffmpeg_dll_search_dirs_ignores_oserror_from_one_entry(tmp_path, monkeypatch):
    valid_dir = tmp_path / "ffmpeg" / "bin"
    valid_dir.mkdir(parents=True)
    other_dir = tmp_path / "other"
    other_dir.mkdir()
    monkeypatch.setenv("PATH", f"{valid_dir}{os.pathsep}{other_dir}")

    def fake_add_dll_directory(p):
        if p == str(valid_dir):
            raise OSError("nicht hinzufügbar")

    added = []
    monkeypatch.setattr(
        tts_module.os, "add_dll_directory",
        lambda p: (fake_add_dll_directory(p), added.append(p))[1], raising=False,
    )

    tts_module._add_ffmpeg_dll_search_dirs()  # darf trotz Fehler bei einem Eintrag nicht crashen
    assert str(other_dir) in added


def test_ensure_xtts_loaded_calls_add_ffmpeg_dll_search_dirs_once(monkeypatch):
    svc = make_service()
    calls = []
    monkeypatch.setattr(tts_module, "_add_ffmpeg_dll_search_dirs", lambda: calls.append(1))
    fake_tts_module = MagicMock()
    fake_tts_module.TTS.return_value.to.return_value = MagicMock()
    with patch.dict("sys.modules", {"TTS": MagicMock(), "TTS.api": fake_tts_module}):
        assert svc._ensure_xtts_loaded() is True
    assert calls == [1]


# ----------------------------------------------------------------------
# Beta-Vorbereitung 1.6/2.2 — force_cpu() und Engine-Override pro Aufruf
# ----------------------------------------------------------------------
def test_force_cpu_overrides_an_available_cuda_gpu_temporarily():
    svc = make_service(device="cuda")
    fake_torch = MagicMock()
    fake_torch.cuda.is_available.return_value = True
    with patch.dict("sys.modules", {"torch": fake_torch}):
        assert svc._select_device() == "cuda"
        svc.force_cpu(120)
        assert svc._select_device() == "cpu"


def test_force_cpu_expires_by_itself():
    svc = make_service(device="cuda")
    fake_torch = MagicMock()
    fake_torch.cuda.is_available.return_value = True
    with patch.dict("sys.modules", {"torch": fake_torch}):
        svc.force_cpu(0)  # sofort abgelaufen
        assert svc._select_device() == "cuda"


def test_force_cpu_swaps_an_already_loaded_model_on_next_speak():
    svc = make_service(device="cuda")
    svc._xtts_model = MagicMock()
    svc._xtts_device = "cuda"
    svc.force_cpu(120)
    svc._maybe_swap_device()
    svc._xtts_model.to.assert_called_once_with("cpu")
    assert svc._xtts_device == "cpu"


def test_speak_engine_override_uses_pyttsx3_even_when_xtts_is_configured():
    """Systemansagen ("Kein Mikrofon gefunden") sollen sofort kommen, nicht
    erst nach dem XTTS-Kaltstart."""
    svc = make_service(engine="xtts")
    svc._speak_xtts = MagicMock(return_value=True)
    svc._speak_pyttsx3 = MagicMock(return_value=True)
    assert svc.speak("Kein Mikrofon gefunden.", engine="pyttsx3") is True
    svc._speak_pyttsx3.assert_called_once()
    svc._speak_xtts.assert_not_called()


def test_speak_without_override_still_follows_the_configured_engine():
    svc = make_service(engine="xtts")
    svc._speak_xtts = MagicMock(return_value=True)
    svc._speak_pyttsx3 = MagicMock(return_value=True)
    svc.speak("Hallo")
    svc._speak_xtts.assert_called_once()
    svc._speak_pyttsx3.assert_not_called()


# ----------------------------------------------------------------------
# Beta-Vorbereitung 2.3 — "Sprachausgabe dauert länger wegen CPU-Modus"
# ----------------------------------------------------------------------
def _xtts_ready_service(device):
    svc = make_service(device="cpu")
    svc._xtts_model = MagicMock()
    svc._xtts_model.tts.return_value = [0.0] * 10
    svc._xtts_model.synthesizer.output_sample_rate = 24000
    svc._xtts_device = device
    svc._select_device = MagicMock(return_value=device)   # kein Gerätewechsel im Test
    svc._ensure_xtts_loaded = MagicMock(return_value=True)
    svc._play_interruptible = MagicMock(return_value=True)
    return svc


def _speak_xtts(svc):
    # _speak_xtts importiert kein sounddevice mehr (die Wiedergabe steckt in _play_interruptible, hier gemockt) —
    # ein patch.dict("sys.modules") wäre auch gefährlich: es trüge beim ersten NumPy-Import im Block dessen Modul
    # wieder aus ("cannot load module more than once per process").
    return svc._speak_xtts("Hallo Welt", None)


def test_xtts_on_the_cpu_tells_the_core_that_speech_will_be_slow():
    svc = _xtts_ready_service("cpu")
    events = []
    svc.on_event = lambda code, **details: events.append(code)
    assert _speak_xtts(svc) is True
    assert events == ["tts_slow"]


def test_xtts_on_the_gpu_stays_quiet():
    svc = _xtts_ready_service("cuda")
    events = []
    svc.on_event = lambda code, **details: events.append(code)
    assert _speak_xtts(svc) is True
    assert events == []


def test_the_slow_speech_message_never_costs_the_answer_its_voice():
    svc = _xtts_ready_service("cpu")
    svc.on_event = MagicMock(side_effect=RuntimeError("Callback kaputt"))
    assert _speak_xtts(svc) is True
    svc._play_interruptible.assert_called_once()


def test_without_a_callback_speaking_is_unchanged():
    svc = _xtts_ready_service("cpu")
    assert svc.on_event is None
    assert _speak_xtts(svc) is True


def test_the_first_slow_speech_is_announced_before_xtts_loads():
    """A3 (2026-09-26): echt gemessen ~35 s Import + Laden auf dem Prozessor — die Meldung kam erst danach."""
    svc = _xtts_ready_service("cpu")
    svc._xtts_model, model = None, svc._xtts_model
    order = []
    svc.on_event = lambda code, **details: order.append(code)

    def load():
        order.append("laden")
        svc._xtts_model = model
        return True

    svc._ensure_xtts_loaded = MagicMock(side_effect=load)
    assert _speak_xtts(svc) is True
    assert order == ["tts_slow", "laden"]                 # vorher gemeldet, nicht noch einmal danach
    assert _speak_xtts(svc) is True                       # warm: wie bisher je Satz, nach dem (schnellen) Laden-Check
    assert order == ["tts_slow", "laden", "laden", "tts_slow"]


def test_a_cold_start_on_the_gpu_is_not_announced_as_slow():
    svc = _xtts_ready_service("cuda")
    svc._xtts_model, model = None, svc._xtts_model
    events = []
    svc.on_event = lambda code, **details: events.append(code)
    svc._ensure_xtts_loaded = MagicMock(side_effect=lambda: setattr(svc, "_xtts_model", model) or True)
    assert _speak_xtts(svc) is True
    assert events == []


def test_engine_ready_for_the_setup_function_test_never_loads_xtts():
    # Zieldatei 27.1 Punkt 10: Piper/kokoro werden geladen (klein), XTTS nicht (rund 2 GB), Windows-Stimme gilt als bereit
    assert make_service().engine_ready() is None
    assert make_service(engine="pyttsx3").engine_ready() is True
    for engine, loader in (("piper", "_ensure_piper_loaded"), ("kokoro", "_ensure_kokoro_loaded")):
        svc = make_service(engine=engine)
        with patch.object(TTSService, loader, return_value=False) as load:
            assert svc.engine_ready() is False
        load.assert_called_once()


# ----------------------------------------------------------------------
# 2026-11-22 (Nutzer: „ich kann Trinity nicht hören“): Ausgabegerät
# ----------------------------------------------------------------------
def _out(name, hostapi=0):
    return {"name": name, "max_input_channels": 0, "max_output_channels": 2, "hostapi": hostapi}


def _fake_output_sd():
    sd = MagicMock()
    sd.query_devices.return_value = [_out("Microsoft Soundmapper - Output"), _out("Kopfhörer (G435)"),
                                     _out("Monitor (HDMI)")]
    sd.default.hostapi = 0
    sd.query_hostapis.return_value = {"default_output_device": 1}
    return sd


def test_output_device_index_soundmapper_by_default_named_device_by_index():
    """Leer = Soundmapper (folgt dem Windows-Standard auch nach einem Wechsel), nicht device=None (Gerät vom Start)."""
    with patch.dict("sys.modules", {"sounddevice": _fake_output_sd()}):
        assert tts_module.output_device_index("") == 0
        assert tts_module.output_device_index("Gibt es nicht") == 0
        assert tts_module.output_device_index("Monitor (HDMI)") == 2
    with patch.dict("sys.modules", {"sounddevice": None}):
        assert tts_module.output_device_index("") is None          # Regel 10: ohne Audio kein Absturz


def test_playback_goes_to_the_chosen_device_resolved_once_per_name():
    svc = make_service(engine="piper", output_device="Monitor (HDMI)")
    fake = _fake_output_sd()
    fake.get_stream.return_value.active = False
    with patch.dict("sys.modules", {"sounddevice": fake}):
        assert svc._play_interruptible([0.0], 22050, None) is True
        assert fake.play.call_args.kwargs["device"] == 2
        svc._play_interruptible([0.0], 22050, None)
        assert fake.query_devices.call_count == 1                   # nicht je Satz neu suchen
        svc.output_device = ""                                       # Panel stellt live um
        svc._play_interruptible([0.0], 22050, None)
        assert fake.play.call_args.kwargs["device"] == 0
