"""Marketplace Schritt 3b (ADR 0006 Punkt 3): Server-Nonces und Gegenzeichnung."""
from __future__ import annotations

from backend.services import confirm_gate
from backend.services.confirm_gate import ConfirmGate, mac

KEY = bytes(range(32))


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_offer_then_redeem_once_and_never_again():
    gate = ConfirmGate(KEY)
    fields = confirm_gate.target("extension_delete", {"id": "x.y", "confirm": True, "junk": 1})
    assert fields == {"id": "x.y"}
    offer = gate.offer(1, "extension_delete", fields, "Löschen?")
    assert offer["tier"] == "A" and len(offer["nonce"]) == 32 and "mac_b" not in offer
    assert gate.redeem(1, "extension_delete", fields, offer["nonce"]) == (None, {})
    error, _ = gate.redeem(1, "extension_delete", fields, offer["nonce"])
    assert error and "schon benutzt" in error


def test_expired_other_connection_other_target_are_refused_and_burn_the_nonce():
    clock = Clock()
    gate = ConfirmGate(KEY, now=clock)
    fields = {"source": "a", "target": "b"}
    old = gate.offer(1, "area_merge", fields, "?")
    clock.t += confirm_gate.TTL_SECONDS + 1
    assert "abgelaufen" in gate.redeem(1, "area_merge", fields, old["nonce"])[0]
    for conn, action, other in ((2, "area_merge", fields), (1, "area_merge", {"source": "a", "target": "c"}),
                                (1, "extension_delete", fields)):
        offer = gate.offer(1, "area_merge", fields, "?")
        assert "passt nicht" in gate.redeem(conn, action, other, offer["nonce"])[0]
        assert gate.redeem(1, "area_merge", fields, offer["nonce"])[0]     # verbraucht
    assert gate.redeem(1, "area_merge", fields, None)[0]


def test_tier_b_needs_the_countersignature():
    gate = ConfirmGate(KEY)
    fields = {"name": "b.zip", "areas": ["memory"]}
    offer = gate.offer(7, "backup_restore", fields, "Wiederherstellen?", {"x": 1})
    assert offer["mac_b"] == mac(KEY, "req", offer["nonce"], "Wiederherstellen?")
    assert "Gegenzeichnung" in gate.redeem(7, "backup_restore", fields, offer["nonce"])[0]
    offer = gate.offer(7, "backup_restore", fields, "?")
    assert "Gegenzeichnung" in gate.redeem(7, "backup_restore", fields, offer["nonce"], "0" * 64)[0]
    offer = gate.offer(7, "backup_restore", fields, "?", {"x": 1})
    assert gate.redeem(7, "backup_restore", fields, offer["nonce"], mac(KEY, "ok", offer["nonce"])) == (None, {"x": 1})


def test_disabled_gate_and_missing_key_refuse():
    assert "Token" in ConfirmGate(KEY, enabled=False).refusal("extension_delete")
    no_key = ConfirmGate(None)
    assert no_key.refusal("extension_delete") is None
    assert "confirm_key" in no_key.refusal("update_install")


def test_pending_offers_are_capped_and_forgotten_with_the_connection():
    gate = ConfirmGate(KEY)
    first = gate.offer(1, "extension_delete", {"id": "a"}, "?")
    for _ in range(confirm_gate.MAX_PENDING):
        gate.offer(2, "extension_delete", {"id": "a"}, "?")
    assert gate.redeem(1, "extension_delete", {"id": "a"}, first["nonce"])[0]     # verdrängt
    offer = gate.offer(3, "extension_delete", {"id": "a"}, "?")
    gate.forget(3)
    assert gate.redeem(3, "extension_delete", {"id": "a"}, offer["nonce"])[0]
