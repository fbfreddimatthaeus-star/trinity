import json

import pytest
from fastapi.testclient import TestClient

from backend.services import policy_engine as pe
from backend.services import trinity_connect as tc
from backend.services.link_manager import LinkManager
from backend.services.link_protocol import PeerIdentity, make_envelope, make_hello, parse_envelope, serialize_envelope


@pytest.fixture()
def connect_env(tmp_path, monkeypatch):
    monkeypatch.setattr(pe, "AUDIT_PATH", tmp_path / "audit.jsonl")
    monkeypatch.setattr(tc, "DEVICES_PATH", tmp_path / "connected_devices.json")
    monkeypatch.setattr(tc, "update_settings", lambda _patch: True)

    lm = LinkManager(
        {},
        local_peer=PeerIdentity(id="server", kind="instance", name="Server"),
        grants_path=tmp_path / "link_grants.json",
        on_chat=lambda _dev, text: f"server-reply:{text}",
    )
    svc = tc.TrinityConnectService(
        {"trinity_connect": {"enabled": True}, "trinity_connect_master_token": "master-secret"},
        on_message=lambda _dev, text: f"legacy-reply:{text}",
        link_manager=lm,
    )
    app = svc.create_app()
    return TestClient(app), lm, svc


def test_link_pair_capabilities_and_ws_roundtrip(connect_env):
    client, lm, _svc = connect_env

    cap_resp = client.get("/link/capabilities")
    assert cap_resp.status_code == 200
    assert cap_resp.json()["ucp"] == "1.0"

    pair_resp = client.post(
        "/link/pair",
        json={"name": "Second Trinity", "kind": "instance", "trust_tier": "paired", "capabilities": ["chat"]},
        headers={"Authorization": "Bearer master-secret"},
    )
    assert pair_resp.status_code == 200
    paired = pair_resp.json()
    token = paired["token"]
    actor_id = paired["actor_id"]

    with client.websocket_connect(f"/link/ws?token={token}") as ws:
        hello = make_hello(PeerIdentity(id="remote1", kind="instance", name="Second Trinity"), [], ["chat"])
        ws.send_text(serialize_envelope(hello))
        welcome = parse_envelope(ws.receive_text())
        assert welcome.kind == "welcome"
        assert "chat" in welcome.payload["granted_scopes"]
        assert lm.get_session(actor_id) is not None

        req = make_envelope("req", "chat.send", {"text": "Hallo Link"}, origin=actor_id)
        ws.send_text(serialize_envelope(req))
        res = parse_envelope(ws.receive_text())
        assert res.kind == "res"
        assert res.payload["ok"] is True
        assert res.payload["reply"] == "server-reply:Hallo Link"

    assert lm.get_session(actor_id) is None


def test_legacy_connect_endpoints_still_work(connect_env):
    client, lm, _svc = connect_env
    reg = client.post(
        "/connect/register",
        json={"name": "Legacy App", "type": "script", "capabilities": ["chat"]},
        headers={"Authorization": "Bearer master-secret"},
    )
    assert reg.status_code == 200
    dev = reg.json()
    token = dev["token"]

    with client.websocket_connect(f"/connect/ws?token={token}") as ws:
        welcome = json.loads(ws.receive_text())
        assert welcome["type"] == "welcome"
        assert lm.get_session(f"device:{dev['device_id']}") is not None

        ws.send_text(json.dumps({"type": "message", "id": "m1", "text": "Hi"}))
        reply = json.loads(ws.receive_text())
        assert reply["type"] == "reply"
        assert reply["text"] == "legacy-reply:Hi"

    assert lm.get_session(f"device:{dev['device_id']}") is None
