"""Tests für den Dashboard-Server (Zieldatei Block 10.1/10.2). Nutzt FastAPI's
TestClient (synchron, kein echter uvicorn/Netzwerk-Port nötig) gegen eine
echte TrinityCore-Instanz mit deaktivierten externen Diensten — dasselbe
Muster wie test_main.py's make_core(), damit die Endpunkte gegen die
tatsächliche Core-Form getestet werden statt gegen ein handgebautes Double,
das auseinanderlaufen könnte."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.dashboard.server import create_app
from backend.main import TrinityCore
from backend.services import self_optimize, token_log


def make_core(**overrides) -> TrinityCore:
    settings = {
        "local_llm": {"enabled": False},
        "anthropic": {"api_key": "sk-ant-DEIN-KEY"},
        "telegram": {"bot_token": "", "chat_id": "", "allowed_user_id": ""},
        "memory": {"vault_path": "C:\\nonexistent-vault-for-tests"},
        "voice_loop": {"enabled": True},
        "wake_word": {"enabled": False},
        "game_mode": {"enabled": True},
        "self_dev": {"enabled": False},
        "tts": {"engine": "pyttsx3"},
    }
    for key, value in overrides.items():
        settings.setdefault(key, {}).update(value)
    core = TrinityCore(settings)
    core._speak_with_interrupt = MagicMock(return_value=True)
    core.wake_word = MagicMock(enabled=False)
    return core


@pytest.fixture(autouse=True)
def isolated_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(token_log, "TOKENS_PATH", tmp_path / "tokens.json")
    monkeypatch.setattr(self_optimize, "INTERACTIONS_PATH", tmp_path / "interactions.json")
    monkeypatch.setattr(self_optimize, "OPTIMIZE_QUEUE_PATH", tmp_path / "optimize_queue.json")
    yield


@pytest.fixture
def client():
    core = make_core()
    app = create_app(core)
    return TestClient(app), core


# ----------------------------------------------------------------------
# GET /api/status
# ----------------------------------------------------------------------
def test_status_returns_uptime_and_services(client):
    tc, core = client
    resp = tc.get("/api/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["uptime_seconds"] >= 0
    assert "local_llm" in data["services"]
    assert data["services"]["local_llm"]["enabled"] is False  # local_llm.enabled=False in make_core()
    assert isinstance(data["routing"], dict)
    assert data["routing"]["code"] == "qwen2.5-coder:14b"


def test_status_survives_broken_reachability_check(client):
    tc, core = client
    core.local.is_reachable = MagicMock(side_effect=RuntimeError("Ollama kaputt"))
    resp = tc.get("/api/status")
    assert resp.status_code == 200  # Regel 4: kein 500 wegen eines Teilchecks
    assert resp.json()["services"]["local_llm"]["reachable"] is False


def test_status_reflects_game_mode_active(client):
    tc, core = client
    core._game_mode_active.set()
    resp = tc.get("/api/status")
    assert resp.json()["game_mode_active"] is True


# ----------------------------------------------------------------------
# GET /api/metrics
# ----------------------------------------------------------------------
def test_metrics_shape_with_empty_logs(client):
    tc, _ = client
    resp = tc.get("/api/metrics")
    assert resp.status_code == 200
    data = resp.json()
    assert data["today_cost_usd"] == 0.0
    assert data["week"]["total_requests"] == 0


def test_metrics_survives_broken_token_log(client, monkeypatch):
    tc, _ = client
    monkeypatch.setattr(token_log, "weekly_report", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    resp = tc.get("/api/metrics")
    assert resp.status_code == 200  # Regel 4
    assert resp.json() == {"today_cost_usd": 0.0, "week": {}}


# ----------------------------------------------------------------------
# GET /api/interactions
# ----------------------------------------------------------------------
def test_interactions_empty_when_no_log(client):
    tc, _ = client
    resp = tc.get("/api/interactions")
    assert resp.status_code == 200
    assert resp.json() == {"interactions": []}


def test_interactions_returns_real_logged_entries(client):
    tc, _ = client
    self_optimize.log_interaction("Hallo", "Hi zurück", intent="chat", source="ollama-qwen2.5:14b")
    resp = tc.get("/api/interactions")
    data = resp.json()["interactions"]
    assert len(data) == 1
    assert data[0]["user_text"] == "Hallo"


def test_interactions_limit_is_clamped(client):
    tc, _ = client
    for i in range(5):
        self_optimize.log_interaction(f"Frage {i}", f"Antwort {i}")
    resp = tc.get("/api/interactions?limit=500")  # Regel 4: Limit von außen wird gedeckelt
    assert resp.status_code == 200
    resp2 = tc.get("/api/interactions?limit=-3")
    assert resp2.status_code == 200
    assert len(resp2.json()["interactions"]) >= 1


# ----------------------------------------------------------------------
# POST /api/chat — "gleicher Orchestrator-Pfad", aber speak=False
# ----------------------------------------------------------------------
def test_chat_uses_process_turn_with_speak_false(client):
    tc, core = client
    core.process_turn = MagicMock(return_value={"reply": "Hallo zurück!", "source": "ollama-qwen2.5:14b", "interrupted": False})

    resp = tc.post("/api/chat", json={"text": "Hallo Trinity"})

    assert resp.status_code == 200
    assert resp.json() == {"reply": "Hallo zurück!", "source": "ollama-qwen2.5:14b"}
    core.process_turn.assert_called_once_with("Hallo Trinity", False)


def test_chat_empty_text_short_circuits_without_calling_process_turn(client):
    tc, core = client
    core.process_turn = MagicMock()

    resp = tc.post("/api/chat", json={"text": "   "})

    assert resp.status_code == 200
    assert resp.json() == {"reply": "", "source": "fallback"}
    core.process_turn.assert_not_called()


def test_chat_missing_text_field_is_rejected():
    core = make_core()
    app = create_app(core)
    tc = TestClient(app)
    resp = tc.post("/api/chat", json={})
    assert resp.status_code == 422  # Pydantic-Validierung, kein 500


def test_chat_real_end_to_end_against_real_process_turn_logic(client):
    """Kein Mock auf process_turn() selbst — nur die tiefsten I/O-Stellen
    (Ollama-HTTP) sind deaktiviert (local_llm.enabled=False in make_core()),
    der Rest (Intent-Klassifikation, Orchestrator, Two-Stage-Gate) läuft
    echt. Beweist, dass /api/chat wirklich denselben Pfad nutzt, nicht nur
    strukturell gleich aussieht."""
    tc, _core = client
    resp = tc.post("/api/chat", json={"text": "Merk dir dass ich Espresso mag."})
    assert resp.status_code == 200
    assert "Gemerkt" in resp.json()["reply"]
