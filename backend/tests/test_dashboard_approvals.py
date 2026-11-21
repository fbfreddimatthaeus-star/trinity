"""Freigaben im Dashboard (Vorschlag 4 der Bestandsaufnahme, 2026-11-11) — Sicherheitskern (Regel ⑦):
nur mit eingeschalteter Anmeldung UND eingerichteter PIN, nur für wirklich offene Rückfragen, entschieden über die
vorhandenen Wege. Ohne Telegram wartet ein Vorschlag der Selbstentwicklung im Dashboard statt zu verfallen."""
from __future__ import annotations

from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from backend.dashboard import approvals, auth
from backend.dashboard.server import create_app
from backend.services import self_optimize
from backend.tests.test_dashboard_server import isolated_auth_state, isolated_logs, make_core  # noqa: F401 — Fixtures
from backend.tests.test_self_dev_orchestrator import isolated_queue, make_orchestrator, make_suggestion  # noqa: F401

PAYMENT_CHOICES = [{"label": "Ja", "type": "payment_decide", "id": "pay-1a2b3c4d", "approve": True},
                   {"label": "Nein", "type": "payment_decide", "id": "pay-1a2b3c4d", "approve": False}]


def _core_with_pending(**dashboard):
    core = make_core(dashboard=dashboard)
    core.notice("payment-pay-1a2b3c4d", "Zahlung freigeben? 2,00 USDC an 0xabc für „Studie“.", level="warning",
                sticky=True, min_interval=0, choices=PAYMENT_CHOICES)
    core.payments = MagicMock()
    core.payments.decide.return_value = "Gezahlt: 2,00 USDC."
    core.goal_agent = MagicMock(enabled=True)
    core.goal_agent.visible_goals.return_value = [
        {"title": "Umzug", "proposals": [{"id": "gp-1", "status": "pending", "title": "Makler anfragen"},
                                         {"id": "gp-0", "status": "approved", "title": "alt"}]}]
    core.goal_agent.decide.return_value = {"ok": True, "message": "Vorschlag genehmigt."}
    core.self_dev.handle_decision = MagicMock()
    return core


def _login(core) -> dict:
    assert auth.set_pin(core.settings, "482916")[0]
    return {"Authorization": f"Bearer {auth.create_session()}"}


def test_approvals_need_enabled_login_with_pin_even_when_the_dashboard_is_open():
    core = _core_with_pending()                                   # Anmeldung aus: Lese-Endpunkte offen
    tc = TestClient(create_app(core), client=("127.0.0.1", 50000), base_url="http://localhost:8090")
    assert tc.get("/api/status").status_code == 200
    assert tc.get("/api/approvals").status_code == 403
    body = {"kind": "payment", "id": "pay-1a2b3c4d", "approve": True}
    assert tc.post("/api/approvals/decide", json=body).status_code == 403
    core.payments.decide.assert_not_called()
    # eingeschaltet, aber noch keine PIN: ebenfalls nichts
    core.settings["dashboard"]["auth"] = {"enabled": True}
    assert tc.get("/api/approvals", headers={"Authorization": f"Bearer {auth.create_session()}"}).status_code == 403


def test_approvals_need_a_valid_session():
    core = _core_with_pending(auth={"enabled": True})
    _login(core)
    tc = TestClient(create_app(core), client=("127.0.0.1", 50000), base_url="http://localhost:8090")
    for headers in ({}, {"Authorization": "Bearer garbage"}):
        assert tc.get("/api/approvals", headers=headers).status_code == 401
        resp = tc.post("/api/approvals/decide", headers=headers, json={"kind": "payment", "id": "pay-1a2b3c4d", "approve": True})
        assert resp.status_code == 401
    core.payments.decide.assert_not_called()


def test_lists_open_approvals_and_routes_decisions_to_the_existing_paths(monkeypatch):
    core = _core_with_pending(auth={"enabled": True})
    headers = _login(core)
    monkeypatch.setattr(self_optimize, "list_suggestions_by_status", lambda *s: [
        {"id": "sd-9", "description": "Timeout erhöhen", "target_files": ["backend/x.py"],
         "approval": {"expires_at": "2026-11-12T00:00:00+00:00"}}] if s == ("awaiting_approval",) else [])
    core.broadcast = MagicMock()
    tc = TestClient(create_app(core), client=("127.0.0.1", 50000), base_url="http://localhost:8090")

    items = tc.get("/api/approvals", headers=headers).json()["approvals"]
    assert [(i["kind"], i["id"]) for i in items] == [("payment", "pay-1a2b3c4d"), ("goal", "gp-1"), ("self_dev", "sd-9")]
    assert items[1]["text"] == "Ziel „Umzug“: Makler anfragen"

    def decide(kind, item_id, approve):
        return tc.post("/api/approvals/decide", headers=headers, json={"kind": kind, "id": item_id, "approve": approve}).json()

    assert decide("payment", "pay-1a2b3c4d", True) == {"ok": True, "message": "Gezahlt: 2,00 USDC."}
    core.payments.decide.assert_called_once_with("pay-1a2b3c4d", True, "dashboard")
    assert decide("goal", "gp-1", False)["ok"] is True
    core.goal_agent.decide.assert_called_once_with("gp-1", False, "dashboard")
    assert decide("self_dev", "sd-9", True)["ok"] is True
    core.self_dev.handle_decision.assert_called_once_with("sd-9", "approve")
    # die Antwort erscheint wie bei Telegram auch im HUD-Chat
    assert {"type": "message", "role": "trinity", "text": "Gezahlt: 2,00 USDC."} in [c.args[0] for c in core.broadcast.call_args_list]


def test_refuses_what_is_not_open_and_non_boolean_answers():
    core = _core_with_pending(auth={"enabled": True})
    headers = _login(core)
    tc = TestClient(create_app(core), client=("127.0.0.1", 50000), base_url="http://localhost:8090")
    for kind, item_id in (("payment", "pay-ffffffff"), ("goal", "gp-0"), ("wallet", "pay-1a2b3c4d"), ("payment", "../x")):
        resp = tc.post("/api/approvals/decide", headers=headers, json={"kind": kind, "id": item_id, "approve": True})
        assert resp.json()["ok"] is False
    # "1"/"yes" sind keine Zustimmung (StrictBool)
    resp = tc.post("/api/approvals/decide", headers=headers, json={"kind": "payment", "id": "pay-1a2b3c4d", "approve": "yes"})
    assert resp.status_code == 422
    core.payments.decide.assert_not_called()
    core.goal_agent.decide.assert_not_called()


def test_available_only_with_dashboard_on_login_on_and_pin_set():
    settings = {"dashboard": {"enabled": True, "auth": {"enabled": True}}}
    assert approvals.available(settings) is False
    auth.set_pin(settings, "482916")
    assert approvals.available(settings) is True
    settings["dashboard"]["enabled"] = False
    assert approvals.available(settings) is False


def test_self_dev_without_telegram_waits_in_the_dashboard_only_if_it_is_ready():
    make_suggestion()
    telegram = MagicMock()
    telegram.send_approval_request.return_value = None
    orch, _, _, _, git_ws, broadcast, _ = make_orchestrator(telegram_service=telegram)
    orch.dashboard_approvals = lambda: True

    orch._run_pipeline("sd-test-1")

    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "awaiting_approval" and entry["approval"]["channel"] == "dashboard"
    assert entry["approval"]["expires_at"]                        # verfällt wie bei Telegram (Regel ⑤)
    git_ws.discard_worktree.assert_not_called()
    assert any("im Dashboard" in str(c.args[0].get("text")) for c in broadcast.call_args_list)


def test_self_dev_without_telegram_and_without_dashboard_stays_proposed():
    make_suggestion()
    telegram = MagicMock()
    telegram.send_approval_request.return_value = None
    orch, _, _, _, git_ws, _, _ = make_orchestrator(telegram_service=telegram)
    orch.dashboard_approvals = lambda: False

    orch._run_pipeline("sd-test-1")

    assert self_optimize.get_suggestion_by_id("sd-test-1")["status"] == "proposed"
    git_ws.discard_worktree.assert_called_once()
