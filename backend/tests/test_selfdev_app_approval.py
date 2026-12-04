"""Tests für direkte App-Inbox-Freigaben der Selbstentwicklung (Stufe B, ohne Telegram-Zwang)."""
from __future__ import annotations

from unittest.mock import MagicMock

from backend.agents.self_dev_orchestrator import SelfDevOrchestrator
from backend.services import confirm_gate, self_optimize


def _make_orchestrator(monkeypatch, *, telegram_msg_id=None):
    tg = MagicMock()
    tg.send_approval_request.return_value = telegram_msg_id
    tg.send_message_sync.return_value = None
    tg.clear_approval_buttons.return_value = None

    gw = MagicMock()
    orch = SelfDevOrchestrator(
        settings={"self_dev": {"enabled": True, "approval_timeout_hours": 24}},
        model_router=MagicMock(),
        telegram_service=tg,
        code_gen_service=MagicMock(),
        self_test_service=MagicMock(),
        git_workspace_service=gw,
        broadcast_fn=MagicMock(),
        restart_fn=MagicMock(),
    )
    orch._deploy = MagicMock()
    orch._install_extension = MagicMock()
    orch._discard_staging = MagicMock()
    return orch, tg, gw


def test_request_approval_enters_awaiting_approval_without_telegram(monkeypatch):
    store: dict[str, dict] = {
        "s1": {
            "id": "s1",
            "description": "Neuen Wetter-Skill bauen",
            "rationale": "Nutzer fragt oft nach Regen",
            "target_files": ["extensions/weather/manifest.json"],
            "category": "new_extension",
            "status": "testing",
        }
    }
    monkeypatch.setattr(self_optimize, "update_suggestion", lambda sid, **kw: store[sid].update(kw))
    monkeypatch.setattr(self_optimize, "get_suggestion_by_id", lambda sid: store.get(sid))
    monkeypatch.setattr(self_optimize, "list_suggestions_by_status", lambda *sts: [v for v in store.values() if v.get("status") in sts])

    orch, _tg, _gw = _make_orchestrator(monkeypatch, telegram_msg_id=None)
    broadcasts: list[dict] = []
    orch._safe_broadcast = broadcasts.append

    orch._request_approval("s1", "", store["s1"], {"backend_pytest": {"passed": 1, "total": 1}})

    assert store["s1"]["status"] == "awaiting_approval"
    assert store["s1"]["approval"]["channel"] == "app_inbox"
    pending_events = [b for b in broadcasts if b.get("type") == "selfdev_approval_pending"]
    assert len(pending_events) == 1
    assert pending_events[0]["suggestion_id"] == "s1"
    assert len(orch.pending_approvals()) == 1


def test_decide_from_app_approves_rejects_and_is_idempotent(monkeypatch):
    store: dict[str, dict] = {
        "s2": {
            "id": "s2",
            "description": "Fix für Timer",
            "target_files": ["backend/main.py"],
            "category": "core",
            "status": "awaiting_approval",
            "approval": {"channel": "app_inbox"},
        }
    }
    monkeypatch.setattr(self_optimize, "update_suggestion", lambda sid, **kw: store[sid].update(kw))
    monkeypatch.setattr(self_optimize, "get_suggestion_by_id", lambda sid: store.get(sid))

    orch, _tg, _gw = _make_orchestrator(monkeypatch, telegram_msg_id=None)
    res = orch.decide_from_app("s2", approved=True)
    assert res["ok"] is True
    assert res["status"] == "approved"
    orch._deploy.assert_called_once()

    # Zweiter Aufruf nach Zustandswechsel darf nicht doppelt deployen
    store["s2"]["status"] = "deployed"
    res2 = orch.decide_from_app("s2", approved=True)
    assert res2["ok"] is False
    assert orch._deploy.call_count == 1


def test_confirm_gate_requires_tier_b_for_selfdev_approve():
    assert confirm_gate.TIER["selfdev_approve"] == "B"
    gate = confirm_gate.ConfirmGate(key=b"secret-key", enabled=True)
    fields = confirm_gate.target("selfdev_approve", {"suggestion_id": "s1", "extra": "ignored"})
    assert fields == {"suggestion_id": "s1"}

    offer = gate.offer(conn=1, action="selfdev_approve", fields=fields, text="Freigeben?")
    assert offer["tier"] == "B"
    assert "mac_b" in offer

    # Ohne Signatur abgelehnt
    err, _ = gate.redeem(conn=1, action="selfdev_approve", fields=fields, nonce=offer["nonce"], sig=None)
    assert err is not None

    # Falsche Signatur abgelehnt (verbraucht das Angebot)
    err, _ = gate.redeem(conn=1, action="selfdev_approve", fields=fields, nonce=offer["nonce"], sig="deadbeef")
    assert err is not None

    # Gültige Stufe-B-Signatur akzeptiert, Replay abgelehnt
    offer2 = gate.offer(conn=1, action="selfdev_approve", fields=fields, text="Freigeben?")
    valid_sig = confirm_gate.mac(b"secret-key", "ok", offer2["nonce"])
    err, _ = gate.redeem(conn=1, action="selfdev_approve", fields=fields, nonce=offer2["nonce"], sig=valid_sig)
    assert err is None
    err2, _ = gate.redeem(conn=1, action="selfdev_approve", fields=fields, nonce=offer2["nonce"], sig=valid_sig)
    assert err2 is not None
