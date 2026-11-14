"""Zahlungen (Zieldatei 4.6, Regel ④, 2026-11-10): Rückfrage, Ziel-Budget, Grenzen, Ablauf, Meldung, Telegram."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from backend.services import payments as payments_module, wallet
from backend.services.payments import Payments, parse_budget

SHOP = "api.dienst.example"


def make(settings_extra=None, executor=None):
    settings = {"wallet": {"enabled": True, "allowlist": [SHOP], **(settings_extra or {})}}
    telegram = MagicMock(chat_id="4711")
    telegram.send_inline_buttons.return_value = "m-1"
    notices, cleared = [], []

    def notice(code, text, **kwargs):
        notices.append({"code": code, "text": text, **kwargs})
        return True

    calls = []

    def default_executor(entry, details):
        calls.append(entry["id"])
        return {"ok": True, "tx": "0xabc"}

    pay = Payments(settings, telegram=telegram, broadcast=MagicMock(), notice=notice,
                   clear_notice=lambda code: cleared.append(code) or True,
                   executors={"x402": executor or default_executor, "transfer": executor or default_executor})
    return pay, telegram, notices, cleared, calls


@pytest.fixture(autouse=True)
def _no_ecb(monkeypatch):
    monkeypatch.setattr(wallet, "usd_per_eur", lambda *a, **k: None)          # ohne Netz: vorsichtig 1:1


def test_budget_phrases_are_recognised_only_with_spending_words():
    assert parse_budget("Spanisch lernen, du darfst dafür bis 10 € ausgeben") == (Decimal(10), "Spanisch lernen")
    assert parse_budget("Halbmarathon mit einem Budget von 25 Euro")[0] == Decimal(25)
    assert parse_budget("Sprachkurs finden, maximal 7,50 € zahlen")[0] == Decimal("7.50")
    assert parse_budget("bis 10 € im Monat sparen")[0] is None                      # Sparen ist kein Ausgeben
    assert parse_budget("in 10 Tagen fertig")[0] is None
    assert parse_budget("du darfst bis 99999 € ausgeben")[0] is None               # über der Obergrenze


def test_normal_case_asks_and_pays_only_after_the_yes():
    pay, telegram, notices, cleared, calls = make()
    entry = pay.request(purpose="Wetterdaten", amount_usdc="0.10", recipient=SHOP, kind="x402")
    assert entry["status"] == "pending" and calls == []
    ask = notices[-1]
    assert [c["type"] for c in ask["choices"]] == ["payment_decide", "payment_decide"] and ask["sticky"] is True
    assert telegram.send_inline_buttons.call_args.args[1][0][1] == f"pay:approve:{entry['id']}"
    message = pay.decide(entry["id"], True, "hud")
    assert calls == [entry["id"]] and "Bezahlt nach deiner Freigabe" in message
    assert f"payment-{entry['id']}" in cleared
    assert any(n["code"] == f"payment-done-{entry['id']}" for n in notices)       # jede Zahlung gemeldet
    assert "Bezahlt" in telegram.send_message_sync.call_args.args[0]
    assert pay.decide(entry["id"], True, "hud") == "Diese Zahlung ist nicht mehr offen."   # kein Doppelklick
    assert calls == [entry["id"]]


def test_goal_budget_pays_without_asking_only_allowlisted_and_counts_down():
    pay, telegram, notices, _, calls = make({"budgets": {"spanisch": {"eur": "3"}}})
    paid = pay.request(purpose="Vokabel-API", amount_usdc="2", recipient=SHOP, kind="x402", goal_id="spanisch")
    assert paid["status"] == "paid" and paid["decided_by"] == "budget" and len(calls) == 1
    telegram.send_inline_buttons.assert_not_called()
    assert "aus dem Budget" in telegram.send_message_sync.call_args.args[0]
    assert pay.budget_left("spanisch") == Decimal(1)
    assert pay.request(purpose="mehr", amount_usdc="2", recipient=SHOP, kind="x402", goal_id="spanisch")["status"] == "pending"
    assert pay.request(purpose="fremd", amount_usdc="0.5", recipient="fremd.example", kind="x402",
                       goal_id="spanisch")["status"] == "pending"
    assert len(calls) == 1


def test_two_payments_at_the_same_time_cannot_both_slip_under_the_daily_limit():
    """Sicherheitsprüfung 2026-11-10 (TOCTOU): Prüfen und Buchen sind ein Schritt, „approved“ zählt sofort."""
    import threading
    import time as _time

    def slow(entry, details):
        _time.sleep(0.2)                      # Fenster, in dem der zweite Wunsch früher durchgerutscht wäre
        return {"ok": True}

    pay, *_ = make({"budgets": {"g": {"eur": "100"}}, "limits": {"per_payment_eur": 5, "per_day_eur": 6,
                                                                  "per_month_eur": 50}}, executor=slow)
    results = []
    threads = [threading.Thread(target=lambda: results.append(pay.request(
        purpose="parallel", amount_usdc="4", recipient=SHOP, kind="x402", goal_id="g")["status"])) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["paid", "refused"]


def test_no_answer_means_no_payment_and_a_late_yes_does_not_pay():
    pay, _, notices, _, calls = make()
    entry = pay.request(purpose="Test", amount_usdc="1", recipient=SHOP, kind="x402")
    wallet.record({**entry, "expires_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()})
    assert pay.expire_stale() == 1
    assert next(r for r in wallet.ledger() if r["id"] == entry["id"])["status"] == "expired"
    assert pay.decide(entry["id"], True, "telegram") == "Diese Zahlung ist nicht mehr offen."
    assert calls == []


def test_limits_are_checked_again_at_the_yes_and_a_no_never_pays():
    pay, _, _, _, calls = make()
    first = pay.request(purpose="A", amount_usdc="4", recipient=SHOP, kind="x402")
    wallet.record({"status": "paid", "amount_eur": "17", "purpose": "schon bezahlt"})   # inzwischen 17 € heute
    assert "Tageslimit" in pay.decide(first["id"], True, "hud")
    second = pay.request(purpose="B", amount_usdc="1", recipient=SHOP, kind="x402")
    assert pay.decide(second["id"], False, "hud").startswith("Nicht gezahlt")
    assert calls == []


def test_refused_and_missing_ways_are_reported_and_never_executed():
    pay, telegram, notices, _, calls = make()
    refused = pay.request(purpose="zu teuer", amount_usdc="9", recipient=SHOP, kind="x402")
    assert refused["status"] == "refused" and "Nicht gezahlt" in notices[-1]["text"]
    no_way = Payments({"wallet": {"enabled": True, "kinds": ["x402", "transfer", "card"]}}, notice=lambda *a, **k: True)
    entry = no_way.request(purpose="Karte", amount_usdc="1", recipient="shop.example", kind="card")
    assert no_way.decide(entry["id"], True, "hud") == "Dieser Zahlungsweg ist noch nicht eingebaut."
    assert calls == []


def test_a_failing_executor_books_failed_and_the_task_hears_back():
    heard = []
    pay, _, _, _, _ = make(executor=lambda entry, details: {"ok": False, "error": "RPC weg"})
    entry = pay.request(purpose="X", amount_usdc="1", recipient=SHOP, kind="x402",
                        details={"on_done": lambda e, result: heard.append((e["status"], result))})
    assert "fehlgeschlagen" in pay.decide(entry["id"], True, "hud")
    assert heard == [("failed", None)]


def test_telegram_answers_only_count_from_the_own_chat():
    pay, telegram, _, _, calls = make()
    entry = pay.request(purpose="Y", amount_usdc="1", recipient=SHOP, kind="x402")
    foreign = {"callback_query": {"id": "c1", "data": f"pay:approve:{entry['id']}", "message": {"chat": {"id": 666}}}}
    assert pay.handle_telegram_update(foreign) is True and calls == []
    own = {"callback_query": {"id": "c2", "data": f"pay:approve:{entry['id']}",
                              "message": {"chat": {"id": 4711}, "message_id": 9}}}
    assert pay.handle_telegram_update(own) is True and calls == [entry["id"]]
    telegram.clear_approval_buttons.assert_called_with("9")
    assert pay.handle_telegram_update({"callback_query": {"data": "sd:approve:x"}}) is False   # nicht unseres


def test_budget_needs_an_explicit_yes_and_is_validated():
    pay, telegram, notices, _, _ = make()
    offer = pay.offer_budget("spanisch", Decimal(10), "Spanisch lernen")
    assert pay.budgets() == {} and notices[-1]["choices"][0]["type"] == "budget_decide"
    assert "gesetzt" in pay.decide_budget(offer, True, "hud")
    assert pay.budgets()["spanisch"]["eur"] == "10"
    assert pay.decide_budget(offer, True, "hud") == "Dieses Budget-Angebot ist nicht mehr offen."
    assert pay.set_budget("../böse", 5)[0] is False
    assert pay.set_budget("spanisch", 999999)[0] is False
    assert pay.set_budget("spanisch", 0)[0] is True and "spanisch" not in pay.budgets()


def test_after_a_restart_open_requests_expire_and_sending_still_counts():
    wallet.record({"id": "pay-aaaaaaaaaa", "status": "pending", "amount_eur": "1"})
    wallet.record({"id": "pay-bbbbbbbbbb", "status": "sending", "amount_eur": "2"})
    pay, *_ = make()
    assert pay.recover_on_start() == 1
    rows = {r["id"]: r for r in wallet.ledger()}
    assert rows["pay-aaaaaaaaaa"]["status"] == "expired" and rows["pay-bbbbbbbbbb"]["status"] == "sending"
    assert wallet.spent_eur()[0] == Decimal(2)


def test_core_wires_payments_hud_choices_and_goal_budget_offer(monkeypatch):
    from backend.tests.test_main_panels import ask, make_core

    core = make_core()
    assert core.orchestrator.payments is core.payments
    core.settings["wallet"] = {"enabled": True, "allowlist": [SHOP]}
    core.payments.executors["x402"] = lambda entry, details: {"ok": True}
    entry = core.payments.request(purpose="Z", amount_usdc="1", recipient=SHOP, kind="x402")
    reply = ask(core, {"type": "payment_decide", "id": entry["id"], "approve": True})[0]
    assert reply["type"] == "message" and "Bezahlt" in reply["text"]
    sent = []
    monkeypatch.setattr(core, "broadcast", lambda message: sent.append(message))
    core.notice("t", "x", choices=[{"type": "payment_decide", "id": "a"}, {"type": "shell_exec", "id": "b"}], min_interval=0)
    assert [c["type"] for c in sent[-1]["choices"]] == ["payment_decide"]              # nur bekannte Typen
    agent = MagicMock(enabled=True)
    agent.create_goal.return_value = {"ok": True, "message": "Ziel angelegt.", "goal": {"slug": "kurs", "title": "Kurs"}}
    core.orchestrator.goal_agent = agent
    offers = []
    monkeypatch.setattr(core.payments, "offer_budget", lambda slug, eur, title: offers.append((slug, eur)))
    out = core.orchestrator.handle_goal("Neues Ziel: Sprachkurs finden, du darfst dafür bis 10 € ausgeben")
    assert offers == [("kurs", Decimal(10))] and "bestätigst" in out["chat"]
    assert "ausgeben" not in agent.create_goal.call_args.args[0]                        # Budget nicht im Ziel-Titel
    core.settings["wallet"]["enabled"] = False
    out = core.orchestrator.handle_goal("Neues Ziel: Gitarre lernen, du darfst dafür bis 5 € ausgeben")
    assert offers == [("kurs", Decimal(10))] and "sobald das Wallet an ist" in out["chat"]
    budgets = ask(core, {"type": "wallet_budgets_get"})[0]
    assert budgets["type"] == "wallet_budgets" and budgets["enabled"] is False
