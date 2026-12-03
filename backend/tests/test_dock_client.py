"""Tests für den Trinity Dock Protocol v1.0 Client (Service-to-Service)."""
from __future__ import annotations

import hashlib
import hmac
import json
from types import SimpleNamespace

from backend.services import config, data_gate, dock_client, health, keystore, policy_engine
from backend.services.dock_client import (
    DockClient,
    allowed_frame_ancestors,
    normalize_origin,
    parse_env_file,
    sign_payload,
)
from backend.tests.test_main_panels import make_core


class _FakeResponse:
    def __init__(self, status_code: int = 200, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.content = json.dumps(self._payload).encode("utf-8") if payload is not None else b"{}"

    def json(self):
        return self._payload


class _FakeSession:
    def __init__(self, routes: dict[tuple[str, str], list[_FakeResponse] | _FakeResponse | Exception]):
        self.routes = routes
        self.calls: list[dict] = []

    def _call(self, method: str, url: str, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        path = "/" + url.split("://", 1)[1].split("/", 1)[1]
        entry = self.routes.get((method, path))
        if isinstance(entry, list):
            entry = entry.pop(0) if entry else _FakeResponse(500, {"error": "empty"})
        if isinstance(entry, Exception):
            raise entry
        return entry or _FakeResponse(404, {"error": "not found"})

    def get(self, url: str, **kwargs):
        return self._call("GET", url, **kwargs)

    def post(self, url: str, **kwargs):
        return self._call("POST", url, **kwargs)


def test_parse_env_file_and_precedence(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        '# Kommentar\n'
        'TRINITY_WORKSPACE_URL="http://127.0.0.1:8000"\n'
        "TRINITY_WORKSPACE_WEB_ORIGIN='http://127.0.0.1:3000'\n"
        "export TRINITY_DOCK_PAIRING_CODE=trp_from_file_123456\n",
        encoding="utf-8",
    )
    parsed = parse_env_file(env_file)
    assert parsed["TRINITY_WORKSPACE_URL"] == "http://127.0.0.1:8000"
    assert parsed["TRINITY_WORKSPACE_WEB_ORIGIN"] == "http://127.0.0.1:3000"
    assert parsed["TRINITY_DOCK_PAIRING_CODE"] == "trp_from_file_123456"

    client = DockClient(
        {"dock": {"workspace_url": "http://127.0.0.1:9999"}},
        env_path=env_file,
        environ={"TRINITY_DOCK_PAIRING_CODE": "trp_from_env_override"},
    )
    assert client.enabled is True
    assert client.web_origin == "http://127.0.0.1:3000"
    assert client._workspace_url == "http://127.0.0.1:8000"
    assert client._pairing_code == "trp_from_env_override"


def test_standalone_mode_is_completely_inert(tmp_path):
    session = _FakeSession({})
    client = DockClient({}, env_path=tmp_path / ".env", environ={}, http_session=session)
    assert client.enabled is False
    assert client.startup() is False
    assert client.discover() is None
    assert client.handshake() is None
    assert client.send_heartbeat("connected") is False
    assert client.push_event("trinity.agent.completed", "Test") is False
    assert client.fetch_context() is None
    assert session.calls == []


def test_origin_validation_and_frame_ancestors():
    assert normalize_origin("http://127.0.0.1:3000/") == "http://127.0.0.1:3000"
    assert normalize_origin("https://workspace.example.com") == "https://workspace.example.com"
    for bad in ("", "javascript:alert(1)", "http://127.0.0.1:3000; script-src *", "http://127.0.0.1:3000/path", "ftp://host"):
        assert normalize_origin(bad) == ""
    assert allowed_frame_ancestors("http://127.0.0.1:3000") == [
        "'self'", "http://127.0.0.1:3000", "http://localhost:3000"
    ]
    assert allowed_frame_ancestors("https://work.trinity.local") == [
        "'self'", "https://work.trinity.local"
    ]
    assert allowed_frame_ancestors("") == ["'self'"]


def test_discovery_handshake_persistence_heartbeat_and_context(tmp_path):
    manifest = {
        "protocol_version": "1.0",
        "dock_endpoints": {"handshake": "/api/v1/dock/handshake"},
        "supported_capabilities": ["embed", "events"],
        "active_modules": ["projects", "tasks"],
    }
    handshake_resp = {
        "connection": {"id": "conn_1", "status": "connected"},
        "bridge_token": "trd_secret_bridge_token_123456",
        "webhook_secret": "whsec_secret_webhook_123456",
        "protocol_version": "1.0",
        "endpoints": {"events": "/api/v1/dock/events"},
    }
    context_resp = {
        "protocol_version": "1.0",
        "connection": {"id": "conn_1"},
        "organization": {"id": "org_1", "slug": "acme", "name": "Acme GmbH"},
        "active_modules": ["projects"],
        "project_count": 3,
        "open_task_count": 7,
    }
    session = _FakeSession({
        ("GET", "/api/v1/dock/manifest"): _FakeResponse(200, manifest),
        ("POST", "/api/v1/dock/handshake"): _FakeResponse(200, handshake_resp),
        ("POST", "/api/v1/dock/heartbeat"): _FakeResponse(200, {"ok": True}),
        ("GET", "/api/v1/dock/context"): _FakeResponse(200, context_resp),
    })

    client = DockClient(
        {"dashboard": {"port": 8090}},
        env_path=tmp_path / ".env",
        environ={
            "TRINITY_WORKSPACE_URL": "http://127.0.0.1:8000",
            "TRINITY_WORKSPACE_WEB_ORIGIN": "http://127.0.0.1:3000",
            "TRINITY_DOCK_PAIRING_CODE": "trp_pairing_code_123456",
        },
        version_fn=lambda: "1.2.3",
        http_session=session,
    )

    assert client.startup() is True
    assert client.discover() == manifest

    # Handshake-Body & Persistenz prüfen
    hs_call = next(c for c in session.calls if c["url"].endswith("/api/v1/dock/handshake"))
    hs_body = json.loads(hs_call["data"].decode("utf-8"))
    assert hs_body == {
        "pairing_code": "trp_pairing_code_123456",
        "instance_name": "Trinity Core",
        "base_url": "http://127.0.0.1:8090",
        "embed_url": "http://127.0.0.1:8090",
        "remote_version": "1.2.3",
        "capabilities": ["embed", "events", "agents", "workflows"],
        "metadata": {},
    }

    # Zweiter Handshake darf nicht laufen, wenn bereits ein Token vorliegt
    assert client.handshake() is None

    # Secrets müssen sicher über settings/keystore persistiert worden sein
    loaded = config.load_settings()
    assert loaded["dock"]["token"] == "trd_secret_bridge_token_123456"
    assert loaded["dock"]["webhook_secret"] == "whsec_secret_webhook_123456"
    extracted, stored = keystore.extract(
        {"dock": {"token": "trd_secret_bridge_token_123456", "webhook_secret": "whsec_secret_webhook_123456"}},
        persist=True,
    )
    assert stored == 2
    assert extracted["dock"]["token"] == keystore.REF
    assert extracted["dock"]["webhook_secret"] == keystore.REF

    # Heartbeat & Context nutzen Bearer-Token
    hb_call = next(c for c in session.calls if c["url"].endswith("/api/v1/dock/heartbeat"))
    assert hb_call["headers"]["Authorization"] == "Bearer trd_secret_bridge_token_123456"
    assert hb_call["json"] == {"remote_version": "1.2.3", "status": "connected", "metadata": {}}

    ctx_call = next(c for c in session.calls if c["url"].endswith("/api/v1/dock/context"))
    assert ctx_call["headers"]["Authorization"] == "Bearer trd_secret_bridge_token_123456"

    status = client.status()
    assert status["paired"] is True and status["organization_name"] == "Acme GmbH"
    assert "trd_secret" not in json.dumps(status) and "whsec_secret" not in json.dumps(status)
    assert "trd_secret" not in json.dumps(client.frontend_config())


def test_hmac_signature_and_push_event(tmp_path):
    secret = "whsec_test_secret_987654321"
    sample = b'{"event_type":"trinity.agent.completed","summary":"Fertig"}'
    expected_hex = hmac.new(secret.encode("utf-8"), sample, hashlib.sha256).hexdigest()
    assert sign_payload(sample, secret) == f"sha256={expected_hex}"

    session = _FakeSession({
        ("POST", "/api/v1/dock/events"): _FakeResponse(202, {"accepted": True}),
    })
    client = DockClient(
        {},
        env_path=tmp_path / ".env",
        environ={
            "TRINITY_WORKSPACE_URL": "http://127.0.0.1:8000",
            "TRINITY_DOCK_TOKEN": "trd_live_token_123456",
            "TRINITY_DOCK_WEBHOOK_SECRET": secret,
        },
        http_session=session,
    )

    ok = client.push_event(
        "trinity.agent.completed",
        "Agent fertig mit Key trd_live_token_123456",
        {"agent_id": "a1"},
        notify_inbox=True,
    )
    assert ok is True
    call = session.calls[0]
    raw_body = call["data"]
    assert call["headers"]["Authorization"] == "Bearer trd_live_token_123456"
    assert call["headers"]["Content-Type"] == "application/json"
    assert call["headers"]["X-Trinity-Dock-Signature"] == sign_payload(raw_body, secret)

    decoded = json.loads(raw_body.decode("utf-8"))
    assert decoded["event_type"] == "trinity.agent.completed"
    assert decoded["notify_inbox"] is True
    assert decoded["payload"]["source"] == "trinity"
    assert "trd_live_token_123456" not in decoded["summary"]

    # Datenschleuse schützt Dock-Tokens und Webhook-Secrets ebenfalls
    gate = data_gate.DataGate({"data_gate": {"enabled": True}})
    passed = gate.apply("openrouter", "test", "code", [{"role": "user", "content": "Token trd_abc123456789012 und whsec_abc123456789012"}], None)
    scrubbed = passed.messages[0]["content"]
    assert "trd_abc123456789012" not in scrubbed and "whsec_abc123456789012" not in scrubbed
    assert "[SCHLÜSSEL]" in scrubbed

    # Audit-Log enthält Eintrag ohne Klartext-Secret
    audit_entries = policy_engine.read_audit(limit=5)
    assert any(e["action"] == "dock.event" and e["decision"] == "allow" for e in audit_entries)
    assert "whsec_" not in json.dumps(audit_entries)


def test_heartbeat_degraded_and_kill_switch(tmp_path):
    session = _FakeSession({
        ("POST", "/api/v1/dock/heartbeat"): [
            RuntimeError("Connection refused"),
            _FakeResponse(200, {"ok": True}),
        ],
        ("POST", "/api/v1/dock/events"): _FakeResponse(200, {"ok": True}),
    })
    client = DockClient(
        {},
        env_path=tmp_path / ".env",
        environ={
            "TRINITY_WORKSPACE_URL": "http://127.0.0.1:8000",
            "TRINITY_DOCK_TOKEN": "trd_live_token_123456",
            "TRINITY_DOCK_WEBHOOK_SECRET": "whsec_secret_123456",
        },
        http_session=session,
    )
    assert client.send_heartbeat("connected") is False
    assert client.status()["state"] == "degraded"
    assert health.dock(client.status(), __import__("datetime").datetime.now())["level"] == health.WARNING

    assert client.send_heartbeat("degraded") is True
    assert client.status()["last_heartbeat_status"] == "degraded"

    # Not-Aus stoppt Heartbeat und Event-Push sofort
    client.stop()
    assert client.send_heartbeat("connected") is False
    assert client.push_event("trinity.agent.completed", "Test") is False
    client.resume()
    assert client.push_event("trinity.agent.completed", "Test") is True


def test_main_core_hooks_emit_dock_events_for_agents_and_workflows(tmp_path, monkeypatch):
    monkeypatch.setenv("TRINITY_WORKSPACE_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("TRINITY_DOCK_TOKEN", "trd_core_token_123456")
    monkeypatch.setenv("TRINITY_DOCK_WEBHOOK_SECRET", "whsec_core_secret_123456")
    core = make_core()
    pushed: list[tuple[str, str, dict, bool]] = []
    monkeypatch.setattr(
        core.dock,
        "push_event",
        lambda event_type, summary, payload=None, notify_inbox=True: pushed.append(
            (event_type, summary, payload or {}, notify_inbox)
        ) or True,
    )

    core.agent_runner._on_task(
        "finished",
        SimpleNamespace(
            task_type="agent",
            task_id="t1",
            status="completed",
            error="",
            cost_usd=0.0,
            finished_at=None,
            seconds=lambda: 1.5,
            meta={"agent_id": "agent-1", "origin": "test", "version": 1},
            result={"model": "ollama/qwen2.5:7b", "acceptance": "passed"},
        ),
    )
    assert any(evt[0] == "trinity.agent.completed" for evt in pushed)

    # Workflow-Abschluss per decide(accept=True)
    core.workflows._items["wf1"] = {
        "id": "wf1", "kind": "research_report", "context": "work", "title": "Dock Test",
        "status": "review", "reason": "", "version": 1, "history": [], "report": "Workflows/r.md",
        "task_id": "t2", "progress": 1.0, "started_at": "2026-12-03T18:00:00",
        "model": "qwen2.5:7b", "location": "lokal",
    }
    core.workflows.decide("wf1", accept=True)
    assert any(evt[0] == "trinity.workflow.completed" for evt in pushed)

    # Kill Switch stoppt DockClient mit
    core.stop_all("test")
    assert core.dock.halted is True
    core.resume_all("test")
    assert core.dock.halted is False
