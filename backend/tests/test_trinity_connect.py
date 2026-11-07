"""Tests für Trinity Connect (2026-09-23, Aufgabe 3). Die echte FastAPI-App
läuft über Starlettes TestClient; config/connected_devices.json und
settings.json zeigen per conftest.py auf Wegwerf-Dateien."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.services import config, self_optimize, trinity_connect
from backend.services.trinity_connect import TrinityConnectService


def make_service(**connect_settings):
    settings = {"trinity_connect": {"enabled": True, "port": 8766, **connect_settings}}
    on_message = MagicMock(side_effect=lambda device, text: f"Antwort auf: {text}")
    hud = MagicMock()
    service = TrinityConnectService(settings, on_message=on_message, broadcast_fn=hud)
    master = service.ensure_master_token()
    return service, master, on_message, hud


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def register(client, master, name="Handy"):
    r = client.post("/connect/register", json={"name": name, "type": "phone", "capabilities": ["notify", "chat"]}, headers=auth(master))
    assert r.status_code == 200, r.text
    return r.json()


def hud_types(hud):
    return [c.args[0]["type"] for c in hud.call_args_list]


# ---------------------------------------------------------------------------
# Master-Token & Persistenz
# ---------------------------------------------------------------------------
def test_master_token_is_generated_once_and_stored_only_in_settings():
    service, master, *_ = make_service()
    assert len(master) >= 32
    assert json.loads(Path(config.SETTINGS_PATH).read_text(encoding="utf-8"))["trinity_connect_master_token"] == master
    # seit 2026-11-07 (Zieldatei 4.4) keine Klartext-Kopie mehr in der Gerätedatei
    assert json.loads(Path(trinity_connect.DEVICES_PATH).read_text(encoding="utf-8"))["master_token"] == ""
    assert service.ensure_master_token() == master


def test_existing_settings_token_wins_and_is_never_overwritten():
    service = TrinityConnectService({"trinity_connect_master_token": "mein-eigenes-token-123"})
    assert service.ensure_master_token() == "mein-eigenes-token-123"
    assert json.loads(Path(trinity_connect.DEVICES_PATH).read_text(encoding="utf-8"))["master_token"] == ""


def test_device_file_stores_only_a_hash_of_the_device_token():
    service, master, *_ = make_service()
    client = TestClient(service.create_app())
    device = register(client, master)
    stored = Path(trinity_connect.DEVICES_PATH).read_text(encoding="utf-8")
    assert device["token"] not in stored
    assert json.loads(stored)["devices"][0]["token_sha256"]


# ---------------------------------------------------------------------------
# REST
# ---------------------------------------------------------------------------
def test_register_requires_master_token():
    service, master, *_ = make_service()
    client = TestClient(service.create_app())
    assert client.post("/connect/register", json={"name": "x"}).status_code == 401
    assert client.post("/connect/register", json={"name": "x"}, headers=auth("falsch")).status_code == 401
    device = register(client, master)
    assert {"device_id", "token", "ws_url"} <= set(device)
    assert device["ws_url"].endswith(f"token={device['token']}")


def test_devices_listing_requires_master_and_hides_secrets():
    service, master, *_ = make_service()
    client = TestClient(service.create_app())
    device = register(client, master)
    assert client.get("/connect/devices", headers=auth(device["token"])).status_code == 401
    listing = client.get("/connect/devices", headers=auth(master)).json()["devices"]
    assert listing[0]["name"] == "Handy" and listing[0]["online"] is False
    assert "token" not in json.dumps(listing).replace("device_id", "")


def test_message_from_device_goes_to_trinity_and_returns_reply():
    service, master, on_message, hud = make_service()
    client = TestClient(service.create_app())
    device = register(client, master)
    r = client.post("/connect/message", json={"text": "Wie spät ist es?"}, headers=auth(device["token"]))
    assert r.status_code == 200
    assert r.json() == {"ok": True, "reply": "Antwort auf: Wie spät ist es?"}
    sender, text = on_message.call_args.args
    assert sender["name"] == "Handy" and text == "Wie spät ist es?"
    feed = [e for e in service.status()["feed"]]
    assert [(e["direction"], e["kind"]) for e in feed] == [("in", "chat"), ("out", "reply")]
    assert hud_types(hud).count("connect_message") == 2
    logged = [e for e in json.loads(Path(self_optimize.INTERACTIONS_PATH).read_text(encoding="utf-8")) if e["type"] == "connect_message"]
    assert len(logged) == 2


def test_event_messages_are_recorded_but_not_processed_by_the_llm():
    service, master, on_message, hud = make_service()
    client = TestClient(service.create_app())
    device = register(client, master)
    r = client.post("/connect/message", json={"kind": "event", "data": {"battery": 12}}, headers=auth(device["token"]))
    assert r.json() == {"ok": True, "reply": None}
    on_message.assert_not_called()


def test_message_with_wrong_token_is_rejected():
    service, master, *_ = make_service()
    client = TestClient(service.create_app())
    assert client.post("/connect/message", json={"text": "hi"}, headers=auth("gibtsnicht")).status_code == 401
    assert client.post("/connect/message", json={"text": "hi"}, headers=auth(master)).status_code == 401  # Master ist kein Gerät


def test_rate_limit_per_token():
    service, master, *_ = make_service(rate_limit_per_minute=3)
    client = TestClient(service.create_app())
    device = register(client, master)
    codes = [client.post("/connect/message", json={"kind": "event"}, headers=auth(device["token"])).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    blocked = client.post("/connect/message", json={"kind": "event"}, headers=auth(device["token"]))
    assert int(blocked.headers["Retry-After"]) >= 1


def test_default_rate_limit_is_100_per_minute():
    service, *_ = make_service()
    assert service.rate_limiter.per_minute == 100


def test_delete_device_invalidates_its_token():
    service, master, *_ = make_service()
    client = TestClient(service.create_app())
    device = register(client, master)
    assert client.delete(f"/connect/devices/{device['device_id']}", headers=auth(master)).json()["ok"] is True
    assert client.post("/connect/message", json={"text": "hi"}, headers=auth(device["token"])).status_code == 401
    assert client.delete(f"/connect/devices/{device['device_id']}", headers=auth(master)).status_code == 404


def test_broadcast_requires_master_and_queues_for_offline_devices():
    service, master, *_ = make_service()
    client = TestClient(service.create_app())
    device = register(client, master)
    assert client.post("/connect/broadcast", json={"text": "x"}, headers=auth(device["token"])).status_code == 401
    result = client.post("/connect/broadcast", json={"text": "Termin in 10 Minuten"}, headers=auth(master)).json()
    assert result["queued"] == [device["device_id"]] and result["delivered"] == []


# ---------------------------------------------------------------------------
# WebSocket
# ---------------------------------------------------------------------------
def test_websocket_connect_chat_and_queued_push():
    service, master, on_message, hud = make_service()
    with TestClient(service.create_app()) as client:
        device = register(client, master)
        client.post("/connect/broadcast", json={"text": "Wartende Nachricht"}, headers=auth(master))
        with client.websocket_connect(f"/connect/ws?token={device['token']}") as ws:
            assert ws.receive_json()["type"] == "welcome"
            queued = ws.receive_json()
            assert queued["type"] == "notification" and queued["text"] == "Wartende Nachricht"
            assert service.list_devices()[0]["online"] is True
            ws.send_json({"type": "ping"})
            assert ws.receive_json() == {"type": "pong"}
            ws.send_json({"type": "message", "id": "42", "text": "Hallo Trinity"})
            reply = ws.receive_json()
            assert reply == {"type": "reply", "id": "42", "text": "Antwort auf: Hallo Trinity"}
        assert service.list_devices()[0]["online"] is False
    events = [c.args[0].get("event") for c in hud.call_args_list if c.args[0]["type"] == "connect_event"]
    assert events == ["registered", "connected", "disconnected"]


def test_websocket_push_reaches_a_connected_device_immediately():
    service, master, *_ = make_service()
    with TestClient(service.create_app()) as client:
        device = register(client, master)
        with client.websocket_connect(f"/connect/ws?token={device['token']}") as ws:
            ws.receive_json()  # welcome
            result = client.post("/connect/broadcast", json={"type": "command", "text": "Licht an", "data": {"room": "Büro"}},
                                 headers=auth(master)).json()
            assert result["delivered"] == [device["device_id"]]
            pushed = ws.receive_json()
            assert pushed["type"] == "command" and pushed["data"] == {"room": "Büro"}


def test_websocket_rejects_invalid_token_and_browser_origins():
    service, master, *_ = make_service()
    with TestClient(service.create_app()) as client:
        device = register(client, master)
        with pytest.raises(WebSocketDisconnect) as info:
            with client.websocket_connect("/connect/ws?token=falsch") as ws:
                ws.receive_json()
        assert info.value.code == 4001
        with pytest.raises(WebSocketDisconnect) as info:
            with client.websocket_connect(f"/connect/ws?token={device['token']}", headers={"origin": "https://evil.example"}) as ws:
                ws.receive_json()
        assert info.value.code == 4003


def test_remove_device_via_service_updates_status():
    service, master, *_ = make_service()
    client = TestClient(service.create_app())
    device = register(client, master)
    assert service.remove_device(device["device_id"]) is True
    assert service.status()["devices"] == []
    assert service.remove_device("gibtsnicht") is False


def test_status_for_the_hud_panel():
    service, master, *_ = make_service()
    status = service.status()
    assert status["master_token"] == master
    assert status["url"] == "http://localhost:8766/connect"
    assert status["lan"] is False and status["rate_limit_per_minute"] == 100
