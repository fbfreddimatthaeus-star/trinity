"""Tests für VisionService (Block C1: Bild-/Screenshot-Analyse via LLaVA) —
Ollama/pygetwindow/PIL werden gemockt, kein echter Modell-/Bildschirmzugriff."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from backend.services.vision_service import VisionService


def make_service(local=None, **overrides):
    settings = {"vision": {"enabled": True, "model": "llava:13b"}}
    settings["vision"].update(overrides)
    return VisionService(settings, local_llm_service=local)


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


def test_vision_without_local_service_skips_the_guard():
    svc = make_service(local=None)
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"response": "ok"}
    with patch("backend.services.vision_service.requests.post", return_value=resp):
        assert svc.analyze_image_bytes(b"x") == "ok"
