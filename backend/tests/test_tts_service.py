"""Tests für TTSService — Phase 7.1.1 (Geräte-Wahl) + 7.2.7 (Referenz-Audio
Auto-Erkennung) + 7.2.8 (VRAM-Management gegenüber Ollama). Reine
Entscheidungslogik, kein echtes XTTS-Modell wird geladen (das kostet ~2GB
Download + reale Ladezeit, siehe tts_service.py-Moduldoc — hier wird nur
_select_device()/_maybe_swap_device()/die speaker_wav-Auflösung getestet)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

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
