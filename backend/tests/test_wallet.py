"""Wallet-Kern (Zieldatei 4.6, 2026-11-10): Wörter nur im Speicher, Regeln der Zahlung, Buchungen, Geheimnisschutz."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from backend.services import data_gate, diagnostics_service, keystore, self_optimize, wallet, wallet_policy
from backend.services.wallet_policy import Request

TEST_WORDS = "test test test test test test test test test test test junk"      # bekannter Testvektor (BIP-39)
TEST_ADDRESS = "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"


@pytest.fixture
def seeded(_fake_credentials):
    _fake_credentials.data[keystore.target(wallet.SEED_NAME)] = TEST_WORDS
    return _fake_credentials


def test_known_words_give_the_known_address_and_never_touch_settings(seeded):
    assert wallet.exists() and wallet.address() == TEST_ADDRESS
    assert "wallet.seed" not in keystore.secret_paths({})                   # nie als Verweis in settings.json
    assert keystore.secret_get("anthropic.api_key") is None                 # nur eigene Geheimnisse lesbar


def test_create_returns_twelve_words_once_and_refuses_a_second_wallet(_fake_credentials):
    address, words = wallet.create()
    assert wallet.valid_address(address) and len(words) == 12
    assert _fake_credentials.data[keystore.target(wallet.SEED_NAME)] == " ".join(words)
    with pytest.raises(wallet.WalletError):
        wallet.create()                                                      # würde das erste überschreiben
    a, b = wallet.check_positions()                                          # zwei vom Server gewählte Stellen
    assert wallet.check_words({a: words[a - 1], b: words[b - 1]}) is True
    assert wallet.check_words({a: words[a - 1], b: words[b - 1]}) is None   # erledigt: kein zweites Mal (kein Orakel)


def test_the_word_check_is_no_oracle_three_tries_then_closed(_fake_credentials):
    _, words = wallet.create()
    a, b = wallet.check_positions()
    other = next(i for i in range(1, 13) if i not in (a, b))
    assert wallet.check_words({other: words[other - 1]}) is False            # nur die gewählten Stellen zählen
    assert wallet.check_words({a: "falsch", b: words[b - 1]}) is False
    assert wallet.check_words({a: "nein", b: "nein"}) is None               # dritter Fehlversuch: Prüfung ist zu
    assert wallet.check_positions() == []
    assert wallet.check_words({a: words[a - 1], b: words[b - 1]}) is None   # auch richtig hilft jetzt nicht mehr


def test_seed_and_key_are_blacked_out_by_the_gate_and_the_diagnostics(seeded):
    account = wallet._account()                                             # meldet beide bei der Schleuse an
    key = account.key.hex()
    gate = data_gate.DataGate({})
    counts: dict = {}
    text = gate._rules(f"Meine Wörter: {TEST_WORDS}. Schlüssel 0x{key.removeprefix('0x')}", counts, set())
    assert TEST_WORDS not in text and key.removeprefix("0x") not in text and counts["schluessel"] >= 2
    log = diagnostics_service.redact_text(f"debug {TEST_WORDS} 0x{key.removeprefix('0x')}")
    assert TEST_WORDS not in log and key.removeprefix("0x") not in log


def test_selfdev_can_never_change_the_wallet():
    for path in ("backend/services/wallet.py", "backend/services/wallet_policy.py", "backend/services/keystore.py",
                 "backend/services/payments.py", "backend/services/crypto_pay.py",
                 "backend/services/wallet_panel.py", "backend/services/card_pay.py"):
        assert path in self_optimize.SELF_DEV_PROTECTED_PATHS


def test_balances_read_usdc_and_eth_and_survive_a_dead_network(seeded):
    calls = []

    class Reply:
        def __init__(self, result):
            self.result = result

        def raise_for_status(self):
            return None

        def json(self):
            return {"result": self.result}

    def post(url, json, timeout):
        calls.append(json["method"])
        return Reply(hex(12_340_000) if json["method"] == "eth_call" else hex(10 ** 15))

    assert wallet.balances({}, post=post) == {"usdc": Decimal("12.34"), "eth": Decimal("0.001")}
    assert calls == ["eth_call", "eth_getBalance"]

    def dead(*_args, **_kwargs):
        raise ConnectionError("offline")

    assert wallet.balances({}, post=dead) is None


def test_euro_value_uses_the_ecb_rate_or_counts_carefully_one_to_one():
    class Page:
        text = "<Cube currency='USD' rate='1.1600'/>"

        def raise_for_status(self):
            return None

    wallet._rate_cache = None
    rate = wallet.usd_per_eur(get=lambda *_a, **_k: Page(), now=1000.0)
    assert rate == Decimal("1.1600")
    assert wallet.usdc_to_eur(Decimal("11.60"), rate) == Decimal("10.00")
    assert wallet.usdc_to_eur(Decimal("5"), None) == Decimal("5")
    wallet._rate_cache = None


# --- Regeln der Zahlung ---------------------------------------------------------------------------------------------
ON = {"wallet": {"enabled": True, "allowlist": ["api.dienst.example", "0x" + "ab" * 20]}}


def ask(amount, **kwargs):
    request = Request(Decimal(str(amount)), kwargs.pop("kind", "x402"), kwargs.pop("recipient", "api.dienst.example"),
                      kwargs.pop("purpose", "Kurs für Ziel X"), kwargs.pop("goal_id", None))
    settings = kwargs.pop("settings", ON)
    return wallet_policy.decide(settings, request, Decimal(str(kwargs.pop("today", 0))),
                                Decimal(str(kwargs.pop("month", 0))), kwargs.pop("budget", None))


def test_asking_is_the_normal_case_and_a_goal_budget_pays_only_to_allowlisted_recipients():
    assert ask(2).action == "ask"                                                 # ohne Budget immer fragen
    assert ask(2, goal_id="g1", budget=Decimal(10)).action == "pay"
    assert ask(2, goal_id="g1", budget=Decimal(10), recipient="fremd.example").action == "ask"
    assert ask(4, goal_id="g1", budget=Decimal(3)).action == "ask"               # Budget reicht nicht
    assert ask(2, goal_id=None, budget=Decimal(10)).action == "ask"              # Budget nur mit Ziel


def test_limits_always_apply_and_are_personal():
    assert ask(6).action == "refuse"                                              # Vorgabe 5 € je Zahlung
    assert ask(4, today=17).action == "refuse"                                    # 20 € am Tag
    assert ask(4, month=47).action == "refuse"                                    # 50 € im Monat
    assert ask(6, goal_id="g1", budget=Decimal(100)).action == "refuse"           # auch aus einem Budget
    mine = {"wallet": {**ON["wallet"], "limits": {"per_payment_eur": 50, "per_day_eur": 100, "per_month_eur": 300}}}
    assert ask(30, settings=mine).action == "ask"
    broken = {"wallet": {**ON["wallet"], "limits": {"per_payment_eur": "viel", "per_day_eur": -3,
                                                     "per_month_eur": 999999}}}
    assert wallet_policy.limits(broken) == wallet_policy.DEFAULT_LIMITS        # Unsinn fällt auf die Vorgabe


def test_off_locked_unknown_way_no_purpose_or_bad_amount_are_refused():
    assert ask(1, settings={}).action == "refuse"
    assert ask(1, settings={"wallet": {**ON["wallet"], "locked": True}}).action == "refuse"
    assert ask(1, kind="card").action == "refuse"                                 # Karte erst nach dem Einschalten
    assert ask(1, kind="card", settings={"wallet": {**ON["wallet"], "kinds": ["card"]}}).action == "ask"
    assert ask(1, kind="lastschrift").action == "refuse"
    assert ask(1, purpose="  ").action == "refuse"
    assert ask(0).action == "refuse"


# --- Buchungen ------------------------------------------------------------------------------------------------------
def test_ledger_counts_only_paid_and_sending_today_and_this_month(tmp_path):
    now = datetime(2026, 11, 10, 12, tzinfo=timezone.utc)
    for at, eur, status in (("2026-11-10T08:00:00+00:00", "3", "paid"), ("2026-11-10T09:00:00+00:00", "2", "sending"),
                            ("2026-11-02T09:00:00+00:00", "4", "paid"), ("2026-10-30T09:00:00+00:00", "9", "paid"),
                            ("2026-11-10T10:00:00+00:00", "7", "refused")):
        wallet.record({"at": at, "amount_eur": eur, "status": status})
    assert wallet.spent_eur(now) == (Decimal(5), Decimal(9))
    entry = wallet.record({"amount_eur": "1", "status": "pending", "purpose": "a|b"})
    wallet.record({**entry, "status": "paid"})                                    # gleiche id: geändert, nicht doppelt
    assert [r["status"] for r in wallet.ledger() if r["id"] == entry["id"]] == ["paid"]
    vault = tmp_path / "vault"
    wallet.vault_note({"memory": {"vault_path": str(vault)}}, {**entry, "status": "paid", "recipient": "x"})
    note = (vault / "Finanzen" / "Wallet.md").read_text(encoding="utf-8")
    assert "a/b" in note and "| paid |" in note
    assert json.loads(wallet.LEDGER_PATH.read_text(encoding="utf-8"))           # Datei liegt im Test-Sandkasten
