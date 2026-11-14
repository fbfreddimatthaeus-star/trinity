"""Tests für VisionService (Block C1: Bild-/Screenshot-Analyse via LLaVA) —
Ollama/pygetwindow/PIL werden gemockt, kein echter Modell-/Bildschirmzugriff.
WebResearchAgent Feature 3 (analyze_video_frames/transcribe_audio): cv2/
ffmpeg/STTService ebenfalls gemockt (kein echtes Video/ffmpeg im Test)."""
from __future__ import annotations

import subprocess
import sys
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
import requests

from backend.services.vision_service import VisionService

try:  # opencv-python ist seit 2026-09-26 optional (backend/requirements-optional.txt)
    import cv2
except ImportError:
    cv2 = None
needs_cv2 = pytest.mark.skipif(cv2 is None, reason="opencv-python (optional) nicht installiert")


def make_service(local=None, stt=None, **overrides):
    settings = {"vision": {"enabled": True, "model": "llava:13b"}}
    settings["vision"].update(overrides)
    return VisionService(settings, local_llm_service=local, stt_service=stt)


def test_disabled_returns_none_without_any_request():
    svc = make_service(enabled=False)
    with patch("backend.services.vision_service.requests.post") as mock_post:
        assert svc.analyze_image_bytes(b"fake-bytes") is None
    mock_post.assert_not_called()


def test_analyze_image_bytes_returns_stripped_description():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"response": "  Ein Schreibtisch mit Laptop.  "}
    with patch("backend.services.vision_service.requests.post", return_value=resp):
        assert svc.analyze_image_bytes(b"fake-bytes") == "Ein Schreibtisch mit Laptop."


def test_analyze_image_bytes_sends_base64_image_to_correct_model():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"response": "x"}
    with patch("backend.services.vision_service.requests.post", return_value=resp) as mock_post:
        svc.analyze_image_bytes(b"\x89PNG-fake")
    sent = mock_post.call_args.kwargs["json"]
    assert sent["model"] == "llava:13b"
    assert sent["stream"] is False
    assert isinstance(sent["images"], list) and len(sent["images"]) == 1
    assert sent["options"] == {"use_mmap": False}     # 4.7: kaum System-RAM, kein num_ctx für LLaVA


def test_analyze_image_bytes_returns_none_on_empty_response():
    svc = make_service()
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"response": "   "}
    with patch("backend.services.vision_service.requests.post", return_value=resp):
        assert svc.analyze_image_bytes(b"fake-bytes") is None


def test_analyze_image_bytes_returns_none_on_request_exception():
    svc = make_service()
    with patch("backend.services.vision_service.requests.post", side_effect=requests.ConnectionError("down")):
        assert svc.analyze_image_bytes(b"fake-bytes") is None


def test_analyze_image_bytes_unloads_model_after_success():
    local = MagicMock()
    svc = make_service(local=local)
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"response": "x"}
    with patch("backend.services.vision_service.requests.post", return_value=resp):
        svc.analyze_image_bytes(b"fake-bytes")
    local.unload_model.assert_called_once_with("llava:13b")


def test_analyze_image_bytes_unloads_model_even_after_failure():
    """Zieldatei C1.4: VRAM-Freigabe darf nicht an einem Fehlschlag hängen bleiben."""
    local = MagicMock()
    svc = make_service(local=local)
    with patch("backend.services.vision_service.requests.post", side_effect=requests.Timeout("slow")):
        svc.analyze_image_bytes(b"fake-bytes")
    local.unload_model.assert_called_once_with("llava:13b")


def test_analyze_image_bytes_without_local_llm_service_does_not_crash():
    svc = make_service(local=None)
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"response": "x"}
    with patch("backend.services.vision_service.requests.post", return_value=resp):
        assert svc.analyze_image_bytes(b"fake-bytes") == "x"


# ----------------------------------------------------------------------
# analyze_screenshot() — aktives Fenster via pygetwindow + PIL.ImageGrab
# ----------------------------------------------------------------------
def test_analyze_screenshot_disabled_returns_none():
    svc = make_service(enabled=False)
    assert svc.analyze_screenshot() is None


def test_analyze_screenshot_uses_active_window_bbox():
    svc = make_service()
    fake_win = MagicMock(left=10, top=20, width=300, height=400)
    fake_image = MagicMock()

    with patch("pygetwindow.getActiveWindow", return_value=fake_win, create=True), \
         patch("PIL.ImageGrab.grab", return_value=fake_image, create=True) as mock_grab, \
         patch.object(svc, "analyze_image_bytes", return_value="Beschreibung") as mock_analyze:
        result = svc.analyze_screenshot()

    mock_grab.assert_called_once_with(bbox=(10, 20, 310, 420))
    fake_image.save.assert_called_once()
    mock_analyze.assert_called_once()
    assert result == "Beschreibung"


def test_analyze_screenshot_falls_back_to_full_screen_without_active_window():
    svc = make_service()
    fake_image = MagicMock()
    with patch("pygetwindow.getActiveWindow", return_value=None, create=True), \
         patch("PIL.ImageGrab.grab", return_value=fake_image, create=True) as mock_grab, \
         patch.object(svc, "analyze_image_bytes", return_value="Beschreibung"):
        svc.analyze_screenshot()
    mock_grab.assert_called_once_with()


def test_analyze_screenshot_returns_none_when_window_lookup_raises():
    """Regel 4/10: kein Fenstermanager (z.B. Remote-Session) darf nicht crashen."""
    svc = make_service()
    fake_image = MagicMock()
    with patch("pygetwindow.getActiveWindow", side_effect=RuntimeError("no display"), create=True), \
         patch("PIL.ImageGrab.grab", return_value=fake_image, create=True) as mock_grab, \
         patch.object(svc, "analyze_image_bytes", return_value="Beschreibung"):
        svc.analyze_screenshot()
    mock_grab.assert_called_once_with()  # Fallback auf Vollbild statt Absturz


def test_analyze_screenshot_falls_back_to_full_screen_when_active_window_position_implausible():
    """Real beobachtet (Remote-/virtuelle Session): getActiveWindow() kann
    ein Fenster mit unsinniger Position melden (weit im Negativen) — ein
    ImageGrab damit liefert ein kaputtes Bild statt eines Fehlers."""
    svc = make_service()
    implausible_win = MagicMock(left=-8, top=-1088, width=1936, height=1096)
    fake_image = MagicMock()
    with patch("pygetwindow.getActiveWindow", return_value=implausible_win, create=True), \
         patch("PIL.ImageGrab.grab", return_value=fake_image, create=True) as mock_grab, \
         patch.object(svc, "analyze_image_bytes", return_value="Beschreibung"):
        svc.analyze_screenshot()
    mock_grab.assert_called_once_with()  # Vollbild-Fallback statt kaputter bbox


def test_analyze_screenshot_falls_back_to_full_screen_when_window_has_zero_size():
    svc = make_service()
    zero_size_win = MagicMock(left=10, top=10, width=0, height=0)
    fake_image = MagicMock()
    with patch("pygetwindow.getActiveWindow", return_value=zero_size_win, create=True), \
         patch("PIL.ImageGrab.grab", return_value=fake_image, create=True) as mock_grab, \
         patch.object(svc, "analyze_image_bytes", return_value="Beschreibung"):
        svc.analyze_screenshot()
    mock_grab.assert_called_once_with()


def test_analyze_screenshot_returns_none_when_grab_fails():
    svc = make_service()
    with patch("pygetwindow.getActiveWindow", return_value=None, create=True), \
         patch("PIL.ImageGrab.grab", side_effect=RuntimeError("keine Anzeige"), create=True):
        assert svc.analyze_screenshot() is None


# ----------------------------------------------------------------------
# Beta 1.6 — RAM-Guard vor dem Laden von LLaVA (~8 GB)
# ----------------------------------------------------------------------
def test_low_memory_aborts_vision_before_any_request_and_reports_the_reason():
    from backend.services.local_llm_service import LocalLLMMemoryError

    local = MagicMock()
    local.ensure_memory_for.side_effect = LocalLLMMemoryError("Zu wenig freier Arbeitsspeicher (1.0 GB)")
    svc = make_service(local=local)
    with patch("backend.services.vision_service.requests.post") as mock_post:
        assert svc.analyze_image_bytes(b"fake-bytes") is None
    mock_post.assert_not_called()          # kein Ladeversuch -> kein OOM-Kill
    assert svc.last_error == "memory"
    local.ensure_memory_for.assert_called_once_with("llava:13b")


def test_vision_last_error_is_reset_by_the_next_successful_call():
    from backend.services.local_llm_service import LocalLLMMemoryError

    local = MagicMock()
    local.ensure_memory_for.side_effect = [LocalLLMMemoryError("knapp"), None]
    svc = make_service(local=local)
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"response": "Ein Schreibtisch."}
    with patch("backend.services.vision_service.requests.post", return_value=resp):
        assert svc.analyze_image_bytes(b"x") is None
        assert svc.last_error == "memory"
        assert svc.analyze_image_bytes(b"x") == "Ein Schreibtisch."
        assert svc.last_error is None


def test_missing_vision_model_is_reported_as_model_missing():
    """Linie Z1: Ollama antwortet auf ein nicht installiertes Modell mit HTTP 404."""
    svc = make_service()
    resp = MagicMock(status_code=404)
    resp.raise_for_status.side_effect = requests.HTTPError("404 model not found", response=resp)
    with patch("backend.services.vision_service.requests.post", return_value=resp):
        assert svc.analyze_image_bytes(b"x") is None
    assert svc.last_error == "model_missing"


def test_other_http_errors_are_not_reported_as_model_missing():
    svc = make_service()
    resp = MagicMock(status_code=500)
    resp.raise_for_status.side_effect = requests.HTTPError("500", response=resp)
    with patch("backend.services.vision_service.requests.post", return_value=resp):
        assert svc.analyze_image_bytes(b"x") is None
    assert svc.last_error is None


def test_vision_without_local_service_skips_the_guard():
    svc = make_service(local=None)
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"response": "ok"}
    with patch("backend.services.vision_service.requests.post", return_value=resp):
        assert svc.analyze_image_bytes(b"x") == "ok"


# ----------------------------------------------------------------------
# WebResearchAgent Feature 3 — analyze_video_frames() (opencv-python gemockt)
# ----------------------------------------------------------------------
def _fake_video_capture(frame_count=90, fps=30.0, opened=True):
    """VideoCapture-Mock mit `frame_count` Frames bei `fps` Bildern/Sekunde —
    jedes .read() liefert (True, <Platzhalter-Frame>), danach (False, None)."""
    cap = MagicMock()
    cap.isOpened.return_value = opened

    def fake_get(prop):
        if prop == cv2.CAP_PROP_FPS:
            return fps
        if prop == cv2.CAP_PROP_FRAME_COUNT:
            return frame_count
        return 0

    cap.get.side_effect = fake_get
    cap.read.side_effect = [(True, f"frame-{i}") for i in range(frame_count)] + [(False, None)]
    return cap


@needs_cv2
def test_analyze_video_frames_disabled_returns_none_without_opening_video():
    svc = make_service(enabled=False)
    with patch("cv2.VideoCapture", create=True) as mock_vc:
        assert svc.analyze_video_frames("clip.mp4") is None
    mock_vc.assert_not_called()


def test_analyze_video_frames_missing_opencv_returns_none():
    svc = make_service()
    with patch.dict(sys.modules, {"cv2": None}):
        assert svc.analyze_video_frames("clip.mp4") is None


@needs_cv2
def test_analyze_video_frames_unopenable_video_returns_none():
    svc = make_service()
    cap = MagicMock()
    cap.isOpened.return_value = False
    with patch("cv2.VideoCapture", return_value=cap, create=True):
        assert svc.analyze_video_frames("clip.mp4") is None


@needs_cv2
def test_analyze_video_frames_extracts_and_analyzes_each_interval_frame():
    # 90 Frames bei 30fps, video_frame_interval_seconds=1 -> frame_interval=30
    # -> Frames bei Index 0, 30, 60 (Sekunden 0, 1, 2).
    svc = make_service(video_frame_interval_seconds=1)
    cap = _fake_video_capture(frame_count=90, fps=30.0)
    encoded = MagicMock()
    encoded.tobytes.return_value = b"\x89PNG-frame"
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"response": "Eine Person spricht in die Kamera."}
    with patch("cv2.VideoCapture", return_value=cap, create=True), \
         patch("cv2.imencode", return_value=(True, encoded), create=True), \
         patch("backend.services.vision_service.requests.post", return_value=resp):
        result = svc.analyze_video_frames("clip.mp4")
    assert result.count("Eine Person spricht in die Kamera.") == 3
    assert "[0s]" in result and "[1s]" in result and "[2s]" in result


@needs_cv2
def test_analyze_video_frames_releases_capture_even_on_error():
    svc = make_service()
    cap = _fake_video_capture(frame_count=5, fps=30.0)
    cap.read.side_effect = RuntimeError("boom")
    with patch("cv2.VideoCapture", return_value=cap, create=True):
        with pytest.raises(RuntimeError):
            svc.analyze_video_frames("clip.mp4")
    cap.release.assert_called_once()


@needs_cv2
def test_analyze_video_frames_returns_none_when_no_frame_could_be_encoded():
    svc = make_service()
    cap = _fake_video_capture(frame_count=5, fps=30.0)
    with patch("cv2.VideoCapture", return_value=cap, create=True), \
         patch("cv2.imencode", return_value=(False, None), create=True):
        assert svc.analyze_video_frames("clip.mp4") is None


# ----------------------------------------------------------------------
# WebResearchAgent Feature 3 — transcribe_audio() (ffmpeg/STTService gemockt)
# ----------------------------------------------------------------------
def test_transcribe_audio_without_stt_service_returns_empty_string():
    svc = make_service(stt=None)
    with patch("backend.services.vision_service.subprocess.run") as mock_run:
        assert svc.transcribe_audio("clip.mp4") == ""
    mock_run.assert_not_called()


def test_transcribe_audio_extracts_pcm_and_calls_stt_transcribe():
    stt = MagicMock()
    stt.transcribe.return_value = "Das gesprochene Wort."
    svc = make_service(stt=stt)
    fake_pcm = np.zeros(1600, dtype=np.float32).tobytes()  # 0.1s stille bei 16kHz
    fake_result = MagicMock(stdout=fake_pcm)
    with patch("backend.services.vision_service.subprocess.run", return_value=fake_result) as mock_run:
        result = svc.transcribe_audio("clip.mp4")
    assert result == "Das gesprochene Wort."
    stt.transcribe.assert_called_once()
    passed_audio = stt.transcribe.call_args.args[0]
    assert isinstance(passed_audio, np.ndarray) and passed_audio.dtype == np.float32
    cmd = mock_run.call_args.args[0]
    assert "16000" in cmd  # nutzt STTService.SAMPLE_RATE, kein zweiter fest verdrahteter Wert


def test_transcribe_audio_ffmpeg_not_on_path_returns_empty_string():
    stt = MagicMock()
    svc = make_service(stt=stt)
    with patch("backend.services.vision_service.subprocess.run", side_effect=FileNotFoundError()):
        assert svc.transcribe_audio("clip.mp4") == ""
    stt.transcribe.assert_not_called()


def test_transcribe_audio_ffmpeg_failure_returns_empty_string():
    stt = MagicMock()
    svc = make_service(stt=stt)
    with patch(
        "backend.services.vision_service.subprocess.run",
        side_effect=subprocess.CalledProcessError(1, "ffmpeg"),
    ):
        assert svc.transcribe_audio("clip.mp4") == ""


def test_transcribe_audio_empty_ffmpeg_output_returns_empty_string_without_calling_stt():
    stt = MagicMock()
    svc = make_service(stt=stt)
    fake_result = MagicMock(stdout=b"")
    with patch("backend.services.vision_service.subprocess.run", return_value=fake_result):
        assert svc.transcribe_audio("clip.mp4") == ""
    stt.transcribe.assert_not_called()
