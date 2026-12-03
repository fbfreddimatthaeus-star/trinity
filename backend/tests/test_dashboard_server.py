"""Tests für den Dashboard-Server (Zieldatei Block 10.1/10.2). Nutzt FastAPI's
TestClient (synchron, kein echter uvicorn/Netzwerk-Port nötig) gegen eine
echte TrinityCore-Instanz mit deaktivierten externen Diensten — dasselbe
Muster wie test_main.py's make_core(), damit die Endpunkte gegen die
tatsächliche Core-Form getestet werden statt gegen ein handgebautes Double,
das auseinanderlaufen könnte."""
from __future__ import annotations

import os
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.dashboard import auth
from backend.dashboard.server import create_app
from backend.main import TrinityCore
from backend.services import self_optimize, token_log
from backend.services.config import DEFAULT_CODE_MODEL


def make_core(**overrides) -> TrinityCore:
    settings = {
        "local_llm": {"enabled": False},
        "anthropic": {"api_key": "sk-ant-DEIN-KEY"},
        "telegram": {"bot_token": "", "chat_id": "", "allowed_user_id": ""},
        "memory": {"vault_path": os.environ["TRINITY_TEST_VAULT"]},  # conftest: im Sandkasten, nie auf C:\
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


@pytest.fixture(autouse=True)
def isolated_auth_state(tmp_path, monkeypatch):
    from backend.services import config as config_service

    # set_pin()/verify_registration() etc. schreiben über config_service.
    # save_settings() nach config/settings.json — in Tests immer in ein
    # Wegwerf-Verzeichnis umleiten (nie die echte lokale Config verändern).
    monkeypatch.setattr(config_service, "SETTINGS_PATH", tmp_path / "settings.json")
    auth.reset_state_for_tests()
    yield
    auth.reset_state_for_tests()


@pytest.fixture
def client():
    core = make_core()
    app = create_app(core)
    # Security-Review 2026-11-11: die erste Anmeldung richtet nur dieser PC ein — der Test-Client kommt von dort
    return TestClient(app, client=("127.0.0.1", 50000), base_url="http://localhost:8090"), core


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
    assert data["routing"]["code"] == DEFAULT_CODE_MODEL


def test_status_survives_broken_reachability_check(client):
    tc, core = client
    core.local.is_reachable = MagicMock(side_effect=RuntimeError("Ollama kaputt"))
    resp = tc.get("/api/status")
    assert resp.status_code == 200  # Regel 4: kein 500 wegen eines Teilchecks
    assert resp.json()["services"]["local_llm"]["reachable"] is False


def test_status_caches_local_llm_reachability_briefly(client):
    """Live gefunden (Phase 10): core.local.is_reachable() macht einen
    echten Ollama-HTTP-Call, real gemessen ~2s auf der Referenzmaschine —
    ohne Cache würde jeder 5s-WS-Tick auf ~7s anwachsen. Zwei
    Status-Aufbauten kurz hintereinander dürfen den echten Check nur
    EINMAL auslösen."""
    tc, core = client
    core.local.is_reachable = MagicMock(return_value=True)

    tc.get("/api/status")
    tc.get("/api/status")

    core.local.is_reachable.assert_called_once()


def test_status_reachability_cache_is_not_shared_across_core_instances():
    """Cache-Key ist id(core), nicht ein fester String — sonst würde eine
    zweite TrinityCore-Instanz (z.B. in einem anderen Test kurz danach)
    den gecachten Wert der ersten sehen."""
    core_a = make_core()
    core_a.local.is_reachable = MagicMock(return_value=True)
    core_b = make_core()
    core_b.local.is_reachable = MagicMock(return_value=False)

    TestClient(create_app(core_a)).get("/api/status")
    resp_b = TestClient(create_app(core_b)).get("/api/status")

    assert resp_b.json()["services"]["local_llm"]["reachable"] is False
    core_b.local.is_reachable.assert_called_once()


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


# ----------------------------------------------------------------------
# Zieldatei 10.4 (GATE) — Auth. Default aus (Regel 9): alle Tests oben
# laufen mit einem core ohne dashboard.auth-Key, also unbeeinflusst. Hier
# gezielt dashboard.auth.enabled=True gesetzt, um das GATE selbst zu prüfen.
# ----------------------------------------------------------------------
def test_auth_status_reports_disabled_by_default(client):
    tc, _core = client
    resp = tc.get("/api/auth/status")
    assert resp.status_code == 200
    assert resp.json() == {"enabled": False, "configured": False, "methods": []}


def test_chat_open_without_token_when_auth_disabled(client):
    tc, core = client
    core.process_turn = MagicMock(return_value={"reply": "hi", "source": "fallback"})
    resp = tc.post("/api/chat", json={"text": "Hallo"})
    assert resp.status_code == 200


def test_chat_rejected_without_token_when_auth_enabled():
    core = make_core(dashboard={"auth": {"enabled": True}})
    core.process_turn = MagicMock(return_value={"reply": "hi", "source": "fallback"})
    tc = TestClient(create_app(core))

    resp = tc.post("/api/chat", json={"text": "Hallo"})

    assert resp.status_code == 401
    core.process_turn.assert_not_called()


def test_chat_accepted_with_valid_session_token_when_auth_enabled():
    core = make_core(dashboard={"auth": {"enabled": True}})
    core.process_turn = MagicMock(return_value={"reply": "hi", "source": "fallback"})
    tc = TestClient(create_app(core))
    token = auth.create_session()

    resp = tc.post("/api/chat", json={"text": "Hallo"}, headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    assert resp.json()["reply"] == "hi"


def test_chat_rejected_with_garbage_token_when_auth_enabled():
    core = make_core(dashboard={"auth": {"enabled": True}})
    core.process_turn = MagicMock()
    tc = TestClient(create_app(core))

    resp = tc.post("/api/chat", json={"text": "Hallo"}, headers={"Authorization": "Bearer garbage"})

    assert resp.status_code == 401
    core.process_turn.assert_not_called()


def test_auth_logout_invalidates_session_token(client):
    """Real beobachtet (2026-09-20): ohne Logout-Endpunkt blieb eine Session
    bis zu 12h gültig — ein Nutzer konnte PIN/Fingerabdruck nie erneut
    testen, weil er nie wieder zum Sperrbildschirm zurückkam."""
    tc, _core = client
    token = auth.create_session()
    headers = {"Authorization": f"Bearer {token}"}
    assert tc.post("/api/auth/pin/set", json={"pin": "123456"}, headers=headers).status_code == 200

    resp = tc.post("/api/auth/logout", headers=headers)

    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    # derselbe Token darf jetzt nichts mehr dürfen, das eine Session verlangt
    assert tc.post("/api/auth/pin/set", json={"pin": "999999"}, headers=headers).status_code == 403


def test_auth_logout_without_token_is_noop(client):
    tc, _core = client
    resp = tc.post("/api/auth/logout")  # kein Authorization-Header
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_auth_pin_set_and_verify_round_trip_via_http(client):
    tc, _core = client
    resp = tc.post("/api/auth/pin/set", json={"pin": "123456"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["token"]

    resp2 = tc.post("/api/auth/pin/verify", json={"pin": "123456"})
    assert resp2.json()["ok"] is True
    assert resp2.json()["token"] != body["token"]  # jede Anmeldung bekommt eine frische Session


def test_auth_pin_set_rejects_bad_format_via_http(client):
    tc, _core = client
    resp = tc.post("/api/auth/pin/set", json={"pin": "12"})
    assert resp.status_code == 400
    assert resp.json()["ok"] is False


def test_auth_pin_reset_blocked_once_configured_without_session(client):
    tc, _core = client
    tc.post("/api/auth/pin/set", json={"pin": "123456"})

    resp = tc.post("/api/auth/pin/set", json={"pin": "999999"})  # kein Authorization-Header

    assert resp.status_code == 403


def test_auth_pin_reset_allowed_with_valid_session(client):
    tc, _core = client
    first = tc.post("/api/auth/pin/set", json={"pin": "123456"}).json()

    resp = tc.post(
        "/api/auth/pin/set",
        json={"pin": "999999"},
        headers={"Authorization": f"Bearer {first['token']}"},
    )

    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_auth_webauthn_register_options_blocked_once_pin_configured_without_session(client):
    """Das GATE gilt für BEIDE Faktoren gemeinsam: sobald irgendetwas
    eingerichtet ist (hier: PIN), darf niemand ohne Session auch nur
    WebAuthn-Registrierungsoptionen abrufen."""
    tc, _core = client
    tc.post("/api/auth/pin/set", json={"pin": "123456"})

    resp = tc.get("/api/auth/webauthn/register/options")

    assert resp.status_code == 403


def test_auth_webauthn_register_options_allowed_on_first_visit(client):
    tc, _core = client
    resp = tc.get("/api/auth/webauthn/register/options")
    assert resp.status_code == 200
    assert "challenge" in resp.json()


def test_auth_webauthn_login_options_never_gated(client):
    """Die Login-Optionen selbst dürfen nie hinter dem GATE stecken —
    sonst könnte sich niemand mehr anmelden, sobald etwas eingerichtet ist."""
    tc, _core = client
    tc.post("/api/auth/pin/set", json={"pin": "123456"})
    resp = tc.get("/api/auth/webauthn/login/options")
    assert resp.status_code == 200


def test_auth_webauthn_register_verify_rejects_garbage_credential(client):
    tc, _core = client
    tc.get("/api/auth/webauthn/register/options")  # Challenge anfordern
    resp = tc.post("/api/auth/webauthn/register/verify", json={"id": "not-a-real-credential"})
    assert resp.status_code == 400
    assert resp.json()["ok"] is False


# ----------------------------------------------------------------------
# Fähigkeiten-Test 2026-10-28 (echt nachgewiesen): mit Anmeldung an und gesetzter PIN lieferte /api/interactions die
# letzten Gespräche (Nutzertext + Antwort) ohne Token — das Dashboard hört standardmäßig im ganzen WLAN. Seitdem
# verlangen alle Lese-Endpunkte und der Status-WebSocket eine gültige Sitzung, sobald dashboard.auth.enabled an ist.
# ----------------------------------------------------------------------
READ_ENDPOINTS = ("/api/status", "/api/metrics", "/api/interactions")


def _write_secret_interaction():
    self_optimize.INTERACTIONS_PATH.write_text(
        '[{"type": "interaction", "timestamp": "2026-10-28T12:00:00", "user_text": "GEHEIM 4711", '
        '"trinity_text": "Gemerkt.", "intent": "remember", "source": "orchestrator", "meta": {}}]', encoding="utf-8")


@pytest.mark.parametrize("path", READ_ENDPOINTS)
def test_read_endpoints_need_a_session_when_auth_is_enabled(path):
    _write_secret_interaction()
    tc = TestClient(create_app(make_core(dashboard={"auth": {"enabled": True}})))

    for headers in ({}, {"Authorization": "Bearer garbage"}):
        resp = tc.get(path, headers=headers)
        assert resp.status_code == 401
        assert "GEHEIM" not in resp.text

    ok = tc.get(path, headers={"Authorization": f"Bearer {auth.create_session()}"})
    assert ok.status_code == 200


def test_interactions_stay_open_when_auth_is_disabled():
    _write_secret_interaction()
    tc = TestClient(create_app(make_core()))
    resp = tc.get("/api/interactions")
    assert resp.status_code == 200 and "GEHEIM" in resp.text


def test_login_endpoints_stay_open_when_auth_is_enabled():
    tc = TestClient(create_app(make_core(dashboard={"auth": {"enabled": True}})))
    assert tc.get("/api/auth/status").status_code == 200
    assert tc.get("/api/auth/webauthn/login/options").status_code == 200
    assert tc.get("/").status_code == 200                      # die Seite selbst (mit dem PIN-Bildschirm)


def test_status_websocket_needs_the_session_as_query_token_when_auth_is_enabled():
    from starlette.websockets import WebSocketDisconnect

    tc = TestClient(create_app(make_core(dashboard={"auth": {"enabled": True}})))
    for url in ("/ws", "/ws?token=garbage"):
        with pytest.raises(WebSocketDisconnect) as closed:
            with tc.websocket_connect(url) as ws:
                ws.receive_json()
        assert closed.value.code == 4401

    with tc.websocket_connect(f"/ws?token={auth.create_session()}") as ws:
        assert "services" in ws.receive_json()


def test_status_websocket_stays_open_when_auth_is_disabled():
    tc = TestClient(create_app(make_core()))
    with tc.websocket_connect("/ws") as ws:
        assert "services" in ws.receive_json()


def test_the_dashboard_page_sends_the_session_everywhere():
    """Die Seite muss den Token jetzt auch für Verlauf und WebSocket mitschicken — sonst bliebe sie nach dem Fix leer."""
    from backend.dashboard.server import STATIC_DIR

    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert 'fetch("/api/interactions?limit=10", { headers: authHeaders() })' in app_js
    assert "?token=${encodeURIComponent(authToken)}" in app_js
    assert "4401" in app_js
    worker = (STATIC_DIR / "service-worker.js").read_text(encoding="utf-8")
    assert 'CACHE_NAME = "trinity-shell-v1"' not in worker      # neue app.js kommt beim nächsten Laden an


def test_the_dashboard_loads_nothing_from_outside():
    """2026-11-09 (Zieldatei 7.1 Kriterium 11): Google Fonts gab die IP jedes Aufrufers an Google. Die Schriften liegen
    jetzt in static/fonts/ und werden ohne Anmeldung ausgeliefert (die Anmeldeseite braucht sie)."""
    import re

    from backend.dashboard.server import STATIC_DIR

    page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert not re.findall(r'(?:href|src)="https?://', page)
    worker = (STATIC_DIR / "service-worker.js").read_text(encoding="utf-8")
    # alte Seite mit Google-Link fliegt aus dem Cache (v3); v4 seit den Freigaben im Dashboard (2026-11-11)
    assert int(re.search(r'CACHE_NAME = "trinity-shell-v(\d+)"', worker).group(1)) >= 4
    css = (STATIC_DIR / "fonts" / "fonts.css").read_text(encoding="utf-8")
    files = re.findall(r"url\(\./([a-z0-9-]+\.woff2)\)", css)
    assert len(files) == 12 and "https://" not in css        # Geist Sans + Geist Mono (2026-11-09), Inter 400/500/600 (Nocturne, 2026-11-16)
    tc = TestClient(create_app(make_core(dashboard={"auth": {"enabled": True}})))
    assert tc.get("/fonts/fonts.css").status_code == 200
    font = tc.get(f"/fonts/{files[0]}")
    assert font.status_code == 200 and font.content[:4] == b"wOF2"
    for family in ("geist-sans", "geist-mono"):
        assert "Open Font License" in (STATIC_DIR / "fonts" / f"OFL-{family}.txt").read_text(encoding="utf-8")



def test_the_dashboard_uses_the_workbench_layout():
    """Vorschlag d (2026-11-16): Werkbank wie im HUD. Links Bereiche, Mitte Übersicht und Gespräch, rechts Inbox,
    Dienste, Meldungen. Jede ID, die app.js sucht, gibt es noch; jeder Bereichs-Link zeigt auf ein vorhandenes Ziel;
    Mobil bleibt einspaltig mit fixiertem Chat; der Service Worker lädt die neue Seite."""
    import re

    from backend.dashboard.server import STATIC_DIR

    page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    ids = set(re.findall(r' id="([^"]+)"', page))
    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert set(re.findall(r'getElementById\("([^"]+)"\)', app_js)) <= ids
    for region in ('<nav class="wb-nav"', '<main class="wb-center">', '<aside class="wb-side"'):
        assert region in page
    links = re.findall(r'<a href="#([^"]+)"', page)
    assert len(links) == 5 and set(links) <= ids
    side = page[page.index('<aside class="wb-side"'):page.index("</aside>")]
    assert all(f'id="{x}"' in side for x in ("approvals-card", "services-card", "alerts-card"))
    mobile = page[page.index("@media (max-width: 720px)"):]
    assert "#workbench { grid-template-columns: 1fr; }" in mobile and "#chat-card { position: fixed;" in mobile
    worker = (STATIC_DIR / "service-worker.js").read_text(encoding="utf-8")
    assert int(re.search(r'CACHE_NAME = "trinity-shell-v(\d+)"', worker).group(1)) >= 6

def test_an_open_status_websocket_closes_once_the_session_ends(monkeypatch):
    """Sicherheitsprüfung 2026-10-28: nach Abmelden oder Ablauf der Sitzung darf ein offener Status-WebSocket keine
    Snapshots mehr senden."""
    from starlette.websockets import WebSocketDisconnect

    from backend.dashboard import server

    monkeypatch.setattr(server, "WS_PUSH_INTERVAL_SECONDS", 0.01)
    tc = TestClient(create_app(make_core(dashboard={"auth": {"enabled": True}})))
    token = auth.create_session()
    with pytest.raises(WebSocketDisconnect) as closed:
        with tc.websocket_connect(f"/ws?token={token}") as ws:
            assert "services" in ws.receive_json()
            auth.invalidate_session(token)
            for _ in range(5):
                ws.receive_json()
    assert closed.value.code == 4401


def test_first_login_setup_only_from_this_pc():
    """Security-Review 2026-11-11 (auf Nutzer-Anweisung): wer zuerst im WLAN ist, setzt nicht die PIN."""
    core = make_core()
    app = create_app(core)
    remote = TestClient(app, client=("192.168.1.50", 50000))
    resp = remote.post("/api/auth/pin/set", json={"pin": "123456"})
    assert resp.status_code == 403 and "am PC mit Trinity" in resp.json()["detail"]
    assert remote.get("/api/auth/webauthn/register/options").status_code == 403
    assert not auth.is_configured(core.settings)
    local = TestClient(app, client=("127.0.0.1", 50000), base_url="http://localhost:8090")
    # Nachtrag: über einen Proxy oder per DNS-Rebinding sieht es nur so aus, als käme es von hier
    assert local.post("/api/auth/pin/set", json={"pin": "123456"}, headers={"X-Forwarded-For": "100.64.0.7"}).status_code == 403
    assert local.post("/api/auth/pin/set", json={"pin": "123456"}, headers={"Host": "boese.example:8090"}).status_code == 403
    assert local.post("/api/auth/pin/set", json={"pin": "123456"},
                      headers={"Origin": "http://boese.example:8090"}).status_code == 403
    assert not auth.is_configured(core.settings)
    token = local.post("/api/auth/pin/set", json={"pin": "123456"}).json()["token"]
    assert remote.post("/api/auth/pin/verify", json={"pin": "123456"}).json()["ok"] is True   # danach geht es überall
    changed = remote.post("/api/auth/pin/set", json={"pin": "654321"}, headers={"Authorization": f"Bearer {token}"})
    assert changed.status_code == 200


def _theme(preset="titanium", **tokens):
    """appearance.theme so, wie der Module Manager es aus dem gebündelten Modul schreibt."""
    import json
    from pathlib import Path

    name = {"titanium": "titanium-copper"}.get(preset, preset)
    data = json.loads((Path(__file__).resolve().parents[2] / "modules" / f"trinity.theme.{name}" / "data.json").read_text(encoding="utf-8"))
    return {"for": preset, "tokens": {**data, **tokens}, "vars": None}


def test_theme_css_follows_the_resolved_theme():
    """Marketplace 5a (2026-11-29): Das Dashboard zeigt die Farben aus appearance.theme wie das HUD, sonst neutral.
    Nur geprüfte Hex-Werte gehen in die CSS-Regel."""
    from backend.dashboard.server import STATIC_DIR, theme_css

    css = theme_css({"appearance": {"preset": "titanium", "theme": _theme()}})
    assert css.startswith(":root{") and "--bg:#10100F;" in css and "--accent:#C68D61;" in css and "--text:#ECE8E1;" in css
    assert "--line-card:#2B2723;" in css and "--accent-hi:#" in css
    high = theme_css({"appearance": {"preset": "titanium", "contrast": "high", "theme": _theme()}})
    assert "--text:#F6F3EE;" in high
    own = theme_css({"appearance": {"preset": "titanium", "accent": "#00ff88", "theme": _theme()}})
    assert "--accent:#00FF88;" in own
    v1 = theme_css({"appearance": {"preset": "titanium", "theme": {**_theme(), "vars": {"--bg": "#050a0e", "--evil": "#fff"}}}})
    assert "--bg:#050a0e;" in v1 and "--evil" not in v1
    # neutral: kein Theme, Modul defekt/aus, anderes Preset, kaputte oder böse Werte
    for settings in ({}, {"appearance": {}}, {"appearance": {"preset": "titanium", "theme": {"for": "titanium", "tokens": None}}},
                     {"appearance": {"preset": "graphit", "theme": _theme()}},
                     {"appearance": {"preset": "titanium", "theme": _theme(bg="red;}body{display:none")}},
                     {"appearance": {"preset": "titanium", "theme": _theme(text={"normal": "x"})}}, None):
        assert theme_css(settings) == ""
    assert theme_css({"appearance": {"preset": "titanium", "accent": "red;}", "theme": _theme()}}).count("}") == 1
    page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert page.index('<link href="/theme.css" rel="stylesheet" />') > page.index("</style>")
    assert "#161826" not in page and "--bg:#121212;" in page   # Grundfarbe neutral, nicht hartcodiert


def test_theme_css_is_served_without_login_and_never_cached_stale():
    core = make_core(dashboard={"auth": {"enabled": True}})
    core.settings["appearance"] = {"preset": "graphit", "theme": _theme("graphit")}
    tc = TestClient(create_app(core))
    assert tc.post("/api/chat", json={"text": "Hallo"}).status_code == 401
    res = tc.get("/theme.css")
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/css")
    assert "--bg:#0F1011;" in res.text and res.headers["cache-control"] == "no-cache"


def test_dock_frame_headers_and_config_endpoint(monkeypatch):
    monkeypatch.setenv("TRINITY_WORKSPACE_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("TRINITY_WORKSPACE_WEB_ORIGIN", "http://127.0.0.1:3000")
    monkeypatch.setenv("TRINITY_DOCK_TOKEN", "trd_geheim_123456")
    monkeypatch.setenv("TRINITY_DOCK_WEBHOOK_SECRET", "whsec_geheim_123456")
    core = make_core()
    tc = TestClient(create_app(core))

    page = tc.get("/")
    assert page.status_code == 200
    csp = page.headers.get("content-security-policy", "")
    assert "frame-ancestors 'self' http://127.0.0.1:3000 http://localhost:3000" == csp
    assert page.headers.get("x-frame-options", "").upper() != "DENY"

    cfg = tc.get("/api/dock/config")
    assert cfg.status_code == 200
    assert cfg.json() == {
        "enabled": True,
        "workspace_origin": "http://127.0.0.1:3000",
        "connected": True,
    }
    assert "trd_geheim" not in cfg.text and "whsec_geheim" not in cfg.text


def test_dock_frame_headers_reject_invalid_origin_and_default_to_self(monkeypatch):
    monkeypatch.setenv("TRINITY_WORKSPACE_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("TRINITY_WORKSPACE_WEB_ORIGIN", "http://evil.com; script-src *")
    core = make_core()
    tc = TestClient(create_app(core))
    page = tc.get("/")
    assert page.headers.get("content-security-policy") == "frame-ancestors 'self'"
