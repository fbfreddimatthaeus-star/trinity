"""Panel Wallet und Setup (Zieldatei 4.6, Plan-Schritt 5): was das HUD sieht und ändern darf."""
from __future__ import annotations

from decimal import Decimal

import pytest

from backend.services import keystore, wallet, wallet_panel

TEST_WORDS = "test test test test test test test test test test test junk"


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(wallet, "balances", lambda settings, **k: {"usdc": Decimal("12.5"), "eth": Decimal("0.001")})
    monkeypatch.setattr(wallet, "usd_per_eur", lambda *a, **k: None)


def test_info_shows_state_never_words(_fake_credentials):
    assert wallet_panel.info({})["exists"] is False
    _fake_credentials.data[keystore.target(wallet.SEED_NAME)] = TEST_WORDS
    info = wallet_panel.info({"wallet": {"enabled": True}, "setup": {"age_confirmed": True}})
    assert info["exists"] and info["enabled"] and info["balance"] == {"usdc": "12.50", "eth": "0.001000", "eur": "12.5"}
    assert info["limits"] == {"per_payment_eur": "5", "per_day_eur": "20", "per_month_eur": "50"}
    assert "junk" not in str(info)                                                    # nie die Wörter


def test_update_validates_and_enabling_needs_wallet_and_18(_fake_credentials):
    assert wallet_panel.update({}, {"enabled": True})[0] is None                         # kein Wallet
    _fake_credentials.data[keystore.target(wallet.SEED_NAME)] = TEST_WORDS
    assert "18" in wallet_panel.update({}, {"enabled": True})[1]
    patch, _ = wallet_panel.update({"setup": {"age_confirmed": True}}, {"enabled": True, "locked": True})
    assert patch == {"wallet": {"enabled": True, "locked": True}}
    assert wallet_panel.update({}, {"network": "ethereum"})[0] is None
    assert wallet_panel.update({}, {"limits": {"per_payment_eur": 30, "per_day_eur": 20, "per_month_eur": 50}})[0] is None
    assert wallet_panel.update({}, {"limits": {"per_payment_eur": "x"}})[0] is None
    good = wallet_panel.update({}, {"limits": {"per_payment_eur": "2,5", "per_day_eur": 10, "per_month_eur": 40}})[0]
    assert good == {"wallet": {"limits": {"per_payment_eur": 2.5, "per_day_eur": 10.0, "per_month_eur": 40.0}}}
    allow = wallet_panel.update({}, {"allowlist": ["API.Dienst.example", "0x" + "AB" * 20, "api.dienst.example"]})[0]
    assert allow == {"wallet": {"allowlist": ["api.dienst.example", "0x" + "ab" * 20]}}
    assert wallet_panel.update({}, {"allowlist": ["http://böse/"]})[0] is None
    assert wallet_panel.update({}, {"fremd": 1})[0] is None


def test_hud_flow_create_once_check_and_display_summary(_fake_credentials):
    from backend.tests.test_main_panels import ask, make_core

    core = make_core()
    created = ask(core, {"type": "wallet_create"})[0]
    assert created["type"] == "wallet_created" and len(created["words"]) == 12 and len(created["positions"]) == 2
    assert ask(core, {"type": "wallet_create"})[0]["ok"] is False                       # kein zweites Wallet
    a, b = created["positions"]
    answers = {str(a): created["words"][a - 1], str(b): created["words"][b - 1]}
    assert ask(core, {"type": "wallet_check", "answers": answers})[0]["result"] is True
    assert ask(core, {"type": "wallet_check", "answers": answers})[0]["result"] is None  # einmal, kein Orakel
    core.settings.setdefault("setup", {})["age_confirmed"] = True
    replies = ask(core, {"type": "wallet_update", "enabled": True})
    assert replies[0] == {"type": "wallet_result", "ok": True, "message": "Gespeichert."}
    assert replies[1]["type"] == "wallet_info" and replies[1]["enabled"] is True
    summary = wallet_panel.display_summary(core.settings)
    assert summary == {"type": "wallet_summary", "enabled": True, "test": False, "usdc": "12.50", "locked": False}
    assert "address" not in summary
