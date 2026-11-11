"""Bildanalyse über Gemini (Nutzer-Entscheidung 2026-10-22, Ziel-Architektur Rolle 3) — Schleuse, Ausweichweg,
Meldungen. Keine echten Modelle, kein Netz."""
from __future__ import annotations

import io
from unittest.mock import MagicMock

import pytest
import requests

from backend.services.cloud_llm_service import CloudLLMService
from backend.services.data_gate import DataGate, GateBlocked
from backend.services.vision_service import VisionService

KEY = "sk-or-v1-" + "a1b2c3d4" * 6
IMAGE_PART = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}


def gate(**cfg):
    return DataGate({"data_gate": cfg}, log_fn=lambda *a, **k: None)


def png_bytes() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (3000, 1000), "white").save(buf, format="PNG")
    return buf.getvalue()


def test_images_go_only_to_gemini_and_their_text_is_cleaned():
    message = [{"role": "user", "content": [{"type": "text", "text": f"Was steht da? {KEY}"}, IMAGE_PART]}]
    passed = gate().apply("gemini", "gemini-3.8-flash", "vision", message, None)
    parts = passed.messages[0]["content"]
    assert parts[1] == IMAGE_PART and KEY not in parts[0]["text"] and "[SCHLÜSSEL]" in parts[0]["text"]
    for provider in ("groq", "openrouter"):
        with pytest.raises(GateBlocked):
            gate().apply(provider, "m", "vision", message, None)


def test_images_never_ride_along_with_other_task_types():
    message = [{"role": "user", "content": [{"type": "text", "text": "Schreib Code"}, IMAGE_PART]}]
    passed = gate().apply("openrouter", "x:free", "code", message, None)
    assert passed.messages[0]["content"] == [{"type": "text", "text": "Schreib Code"}]
    assert passed.redactions["bild_entfernt"] == 1


def test_cloud_service_keeps_multipart_content():
    service = CloudLLMService({})
    out = service._chat_messages([{"role": "user", "content": [{"type": "text", "text": "x"}, IMAGE_PART]}], None)
    assert out == [{"role": "user", "content": [{"type": "text", "text": "x"}, IMAGE_PART]}]


def _vision(provider="auto", usable=True):
    cloud = MagicMock()
    cloud.is_usable.return_value = usable
    cloud.call_sync.return_value = {"text": "Ein Fehlerdialog: Datei nicht gefunden."}
    local = MagicMock()
    local.base_url = "http://127.0.0.1:11434"
    service = VisionService({"vision": {"enabled": True, "provider": provider}}, local, cloud_llm_service=cloud)
    return service, cloud


def _not_installed(*_a, **_k):
    response = MagicMock(status_code=404)
    raise requests.HTTPError("404", response=response)


def test_auto_uses_gemini_when_llava_is_missing_and_remembers_it(monkeypatch):
    service, cloud = _vision()
    post = MagicMock(side_effect=_not_installed)
    monkeypatch.setattr("backend.services.vision_service.requests.post", post)
    assert service.analyze_image_bytes(png_bytes(), "Was steht da?") == "Ein Fehlerdialog: Datei nicht gefunden."
    args, kwargs = cloud.call_sync.call_args
    assert args[0] == "gemini" and kwargs["task_type"] == "vision"
    content = args[2][0]["content"]
    assert content[0] == {"type": "text", "text": "Was steht da?"}
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")      # verkleinert, JPEG
    service.analyze_image_bytes(png_bytes(), "Und jetzt?")
    assert post.call_count == 1                                                    # nicht jedes Mal erst lokal


def test_auto_uses_gemini_when_the_ram_guard_blocks_llava(monkeypatch):
    """Live-Test 2026-10-27: mit memory_guard brach die Bildanalyse an der Speicherprüfung ab, bevor feststand, dass
    LLaVA gar nicht installiert ist — Gemini wurde nie gefragt."""
    from backend.services.local_llm_service import LocalLLMMemoryError

    service, cloud = _vision()
    service._local.ensure_memory_for.side_effect = LocalLLMMemoryError("Zu wenig freier Arbeitsspeicher (3 GB)")
    post = MagicMock()
    monkeypatch.setattr("backend.services.vision_service.requests.post", post)
    assert service.analyze_image_bytes(png_bytes(), "Was steht da?") == "Ein Fehlerdialog: Datei nicht gefunden."
    post.assert_not_called()
    cloud.call_sync.assert_called_once()
    assert service._local_missing is False                        # beim nächsten Mal darf lokal wieder versucht werden


def test_a_local_refusal_is_no_result_and_auto_asks_gemini(monkeypatch):
    """2026-11-11 (echt): llava:13b auf einen Screenshot: „Entschuldigung, aber ich kann keine Bilder oder Screenshots
    bearbeiten oder analysieren.“ — das darf nicht als Bildbeschreibung im Chat landen. Lokal nur: ehrlich nichts."""
    refusal = MagicMock()
    refusal.raise_for_status = lambda: None
    refusal.json.return_value = {"response": "Entschuldigung, aber ich kann keine Bilder oder Screenshots bearbeiten."}
    post = MagicMock(return_value=refusal)
    monkeypatch.setattr("backend.services.vision_service.requests.post", post)
    service, cloud = _vision()
    assert service.analyze_image_bytes(png_bytes(), "Was zeigt das?") == "Ein Fehlerdialog: Datei nicht gefunden."
    assert post.call_args.kwargs["json"]["think"] is False                   # Denk-Modelle ohne Gedankenprotokoll
    local_only, cloud_local = _vision(provider="local")
    assert local_only.analyze_image_bytes(png_bytes(), "Was zeigt das?") is None
    assert local_only.last_error == "local_refused" and not cloud_local.call_sync.called


def test_an_overloaded_gemini_model_falls_back_to_the_next_one(monkeypatch):
    """Live 2026-10-22: gemini-3.8-flash 503 ("high demand"), gemini-flash-lite-latest las das Bild richtig."""
    service, cloud = _vision(provider="gemini")
    cloud.call_sync.side_effect = [RuntimeError("503 high demand"), RuntimeError("503"),
                                   {"text": "Fehler: Datei nicht gefunden."}]
    assert service.analyze_image_bytes(png_bytes(), "Was steht da?") == "Fehler: Datei nicht gefunden."
    assert [c.args[1] for c in cloud.call_sync.call_args_list] == [None, "gemini-flash-latest",
                                                                   "gemini-flash-lite-latest"]
    cloud.call_sync.side_effect = RuntimeError("503")
    assert service.analyze_image_bytes(png_bytes()) is None and service.last_error == "cloud_failed"


def test_local_only_never_goes_to_the_cloud_and_missing_gemini_is_reported(monkeypatch):
    monkeypatch.setattr("backend.services.vision_service.requests.post", MagicMock(side_effect=_not_installed))
    service, cloud = _vision(provider="local")
    assert service.analyze_image_bytes(png_bytes()) is None and service.last_error == "model_missing"
    cloud.call_sync.assert_not_called()
    service, cloud = _vision(provider="gemini", usable=False)
    assert service.analyze_image_bytes(png_bytes()) is None and service.last_error == "cloud_unavailable"


def test_the_users_question_reaches_the_image_model():
    from backend.agents.orchestrator import Orchestrator

    vision = MagicMock(enabled=True, last_error=None)
    vision.analyze_screenshot.return_value = "Da steht: Datei nicht gefunden."
    orchestrator = Orchestrator(MagicMock(), MagicMock(), MagicMock(), vision_service=vision)
    assert orchestrator.handle_vision("Was steht in dem Fehlerdialog?") == "Da steht: Datei nicht gefunden."
    assert "Was steht in dem Fehlerdialog?" in vision.analyze_screenshot.call_args.args[0]
    vision.analyze_screenshot.return_value = None
    vision.last_error = "cloud_unavailable"
    assert "Gemini ist nicht eingerichtet" in orchestrator.handle_vision("Was siehst du?")


def test_a_rejected_gemini_key_is_reported_as_such(monkeypatch):
    """2026-10-29 (Ausfalltest): bei einem abgelehnten Schlüssel hilft „versuch es gleich noch einmal“ nicht."""
    from backend.services.cloud_llm_service import CloudProviderError

    service, cloud = _vision(provider="gemini")
    cloud.call_sync.side_effect = CloudProviderError("Google Gemini hat den API-Key abgelehnt", kind="auth")
    assert service.analyze_image_bytes(png_bytes()) is None and service.last_error == "cloud_auth"
