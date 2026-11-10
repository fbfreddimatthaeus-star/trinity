"""Stufe Karte (Zieldatei 4.6, Plan-Schritt 6): eigene virtuelle Karte, nur freigegebene Shops, nur nach Freigabe."""
from __future__ import annotations

import json
import threading
from datetime import date
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import MagicMock
from urllib.parse import parse_qs

import pytest

from backend.services import card_pay, data_gate, keystore, wallet, wallet_panel
from backend.services.payments import Payments

TEST_CARD = "4242 4242 4242 4242"                       # bekannte Testnummer (besteht die Prüfziffer)
SHOP = "shop.example"
ON = {"wallet": {"enabled": True, "allowlist": [SHOP], "kinds": ["x402", "transfer", "card"]},
      "setup": {"age_confirmed": True}}


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(wallet, "usd_per_eur", lambda *a, **k: None)


def stored():
    card, _ = card_pay.validate(TEST_CARD, 12, 2099, "123", "Ana Test")
    assert card_pay.store(card)
    return card


def test_card_is_checked_stored_only_in_the_keystore_and_shown_as_last4(_fake_credentials):
    assert card_pay.validate("4242 4242 4242 4241", 12, 2099, "123")[0] is None           # Prüfziffer
    assert card_pay.validate(TEST_CARD, 1, 2020, "123")[0] is None                       # abgelaufen
    assert card_pay.validate(TEST_CARD, 13, 2099, "123")[0] is None
    assert card_pay.validate(TEST_CARD, 12, 2099, "12")[0] is None                       # CVC
    assert card_pay.validate(TEST_CARD, 11, 26, "123", today=date(2026, 11, 10))[0]["exp_year"] == 2026
    stored()
    assert json.loads(_fake_credentials.data[keystore.target("wallet.card")])["number"] == "4242424242424242"
    assert card_pay.summary() == {"last4": "4242", "exp": "12/99"}
    assert "4242424242424242" not in json.dumps(wallet_panel.info(ON, with_balance=False))
    gate = data_gate.DataGate({})
    assert "4242424242424242" not in gate._rules("Karte 4242424242424242 bitte", {}, set())  # nach dem Laden geschwärzt
    assert keystore.secret_delete("wallet.seed") is False                                # die Wörter nie
    assert card_pay.remove() and card_pay.summary() is None


def test_card_only_on_allowlisted_shops_with_card_and_switched_on(_fake_credentials):
    assert "aus" in card_pay.card_usable({"wallet": {"kinds": ["x402"]}}, SHOP)
    assert "keine Karte" in card_pay.card_usable(ON, SHOP)
    stored()
    assert "Freigabeliste" in card_pay.card_usable(ON, "anderer.example")
    assert card_pay.card_usable(ON, SHOP) is None
    assert wallet_panel.update(ON, {"kinds": ["x402", "card", "blub"]})[0] == {"wallet": {"kinds": ["x402", "card"]}}
    card_pay.remove()
    assert wallet_panel.update(ON, {"kinds": ["card"]})[0] is None


def test_buy_command_is_parsed_and_needs_https_and_euro():
    assert card_pay.parse_buy_command("Kaufe https://shop.example/kasse für 12,50 € für den Kurs") == {
        "action": "buy", "url": "https://shop.example/kasse", "eur": "12.50", "purpose": "den Kurs"}
    assert card_pay.parse_buy_command("Kaufe Brot") is None


class Element:
    def __init__(self, log, name, tag="INPUT", fail_click=False):
        self.log, self.name, self.tag, self.fail_click = log, name, tag, fail_click

    def fill(self, value):
        self.log.append((self.name, value))

    def click(self):
        if self.fail_click:
            raise RuntimeError("Seite weg")
        self.log.append((self.name, "click"))

    def evaluate(self, _js):
        return self.tag


class Frame:
    def __init__(self, log, fields, url="https://shop.example/pay", fail_click=False):
        self.log, self.fields, self.url, self.fail_click = log, fields, url, fail_click

    def query_selector(self, selector):
        for key, name in self.fields.items():
            if key in selector:
                return Element(self.log, name, fail_click=self.fail_click)
        return None


def test_fields_are_filled_in_payment_iframes_and_nothing_is_sent_when_one_is_missing():
    log = []
    page = MagicMock()
    page.frames = [Frame(log, {"submit": "pay-button"}),
                   Frame(log, {'"cc-number"': "number", '"cc-exp"': "exp", '"cc-csc"': "cvc"},
                         url="https://js.stripe.com/v3/elements-inner")]                       # iframe des Anbieters
    card = {"number": "4242424242424242", "exp_month": 3, "exp_year": 2030, "cvc": "123", "name": ""}
    progress = {}
    assert card_pay.fill_and_submit(page, card, "shop.example", progress=progress) is None
    assert log == [("number", "4242424242424242"), ("cvc", "123"), ("exp", "03/30"), ("pay-button", "click")]
    assert progress == {"filled": True, "clicked": True}
    half = []
    page.frames = [Frame(half, {'"cc-number"': "number", "submit": "pay"})]
    assert card_pay.fill_and_submit(page, card, "shop.example") == "Kartenfelder nicht gefunden" and half == []
    # Sicherheitsprüfung 2026-11-10: ohne Absende-Knopf kommt keine Kartennummer in die Seite
    no_button = []
    page.frames = [Frame(no_button, {'"cc-number"': "n", '"cc-exp"': "e", '"cc-csc"': "c"})]
    progress = {}
    assert card_pay.fill_and_submit(page, card, "shop.example", progress=progress) == "Absende-Knopf nicht gefunden"
    assert no_button == [] and progress == {}
    # Sicherheitsprüfung 2026-11-10: ein eingebettetes fremdes iframe bekommt nie eine Kartennummer
    evil = []
    page.frames = [Frame(evil, {"submit": "pay"}),
                   Frame(evil, {'"cc-number"': "n", '"cc-exp"': "e", '"cc-csc"': "c"}, url="https://boese.example/x"),
                   Frame(evil, {'"cc-number"': "n", '"cc-exp"': "e", '"cc-csc"': "c"}, url="about:blank")]
    assert card_pay.fill_and_submit(page, card, "shop.example") == "Kartenfelder nicht gefunden" and evil == []
    assert card_pay.fill_and_submit(page, card, "shop.example", extra_hosts=["boese.example"]) is None  # nur bewusst


class Browser:
    def __init__(self, landed_url, fields=True, fail_click=False):
        self.landed_url, self.log = landed_url, []
        self._page = MagicMock()
        self._page.url = landed_url
        self._page.frames = [Frame(self.log, {'"cc-number"': "number", '"cc-exp"': "exp", '"cc-csc"': "cvc",
                                              "submit": "pay"} if fields else {}, url=landed_url, fail_click=fail_click)]
        self.closed = False

    def navigate(self, url):
        return True

    def close(self):
        self.closed = True


def test_executor_aborts_on_a_foreign_shop_and_otherwise_waits_for_the_bank(_fake_credentials):
    stored()
    entry = {"recipient": SHOP}
    foreign = Browser("https://boese.example/pay")
    run = card_pay.card_executor(ON, browser_factory=lambda: foreign, wait_s=0)
    assert "leitete auf boese.example um" in run(entry, {"checkout_url": "https://shop.example/pay"})["error"]
    assert foreign.log == [] and foreign.closed
    good = Browser("https://shop.example/pay")
    result = card_pay.card_executor(ON, browser_factory=lambda: good, wait_s=0)(entry, {"checkout_url": "https://shop.example/pay"})
    assert result["pending"] is True and "Bank-App" in result["error"] and ("pay", "click") in good.log
    for bad in ({"checkout_url": "http://shop.example/pay"}, {"checkout_url": "https://anderer.example/pay"}, {}):
        assert card_pay.card_executor(ON, browser_factory=lambda: good)(entry, bad)["ok"] is False
    # Sicherheitsprüfung 2026-11-10: Fehler nach dem Füllen zählt weiter als ausgegeben (nie „nichts passiert“)
    broken = Browser("https://shop.example/pay", fail_click=True)
    result = card_pay.card_executor(ON, browser_factory=lambda: broken, wait_s=0)(entry, {"checkout_url": "https://shop.example/pay"})
    assert result["pending"] is True and "unterbrochen" in result["error"]


def test_card_payment_asks_in_euro_and_a_prepared_purchase_never_counts(_fake_credentials):
    stored()
    pay = Payments(ON, notice=lambda *a, **k: True, telegram=MagicMock(chat_id="1"),
                   executors={"card": lambda entry, details: {"ok": False, "pending": True, "error": "Bank-App"}})
    entry = pay.request(purpose="Kurs", amount_eur="4.50", recipient=SHOP, kind="card",
                        details={"checkout_url": "https://shop.example/pay"})
    assert entry["status"] == "pending" and entry["amount_eur"] == "4.50" and entry["amount_usdc"] == ""
    assert "4.50 € per Karte" in pay._ask_text(entry)
    assert "noch nicht bestätigt" in pay.decide(entry["id"], True, "hud")
    assert wallet.spent_eur()[0] == Decimal("4.50")
    pay.prepare_purchase(url="https://fremd.example/x", amount_eur="30", purpose="Buch", recipient="fremd.example",
                         reason="nicht freigegeben")
    assert wallet.ledger()[-1]["status"] == "prepared" and wallet.spent_eur()[0] == Decimal("4.50")


def test_orchestrator_prepares_without_card_and_asks_with_card(_fake_credentials):
    from backend.tests.test_main_panels import make_core

    core = make_core()
    core.settings.update(json.loads(json.dumps(ON)))
    out = core.orchestrator.handle_wallet("Kaufe https://shop.example/pay für 9 € für den Kurs")
    assert "vorbereitet" in out["chat"] and wallet.ledger()[-1]["status"] == "prepared"
    stored()
    out = core.orchestrator.handle_wallet("Kaufe https://shop.example/pay für 4 € für den Kurs")
    assert "Bank-App" in out["chat"] and wallet.ledger()[-1]["status"] == "pending"
    assert "card" in core.payments.executors


class Shop(BaseHTTPRequestHandler):
    received: list = []
    PAGE = (b"<form method=post action=/done><input autocomplete=cc-number name=n><input autocomplete=cc-exp name=e>"
            b"<input autocomplete=cc-csc name=c><button type=submit>Zahlen</button></form>")

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(self.PAGE)

    def do_POST(self):
        Shop.received.append(parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        return None


def test_real_chromium_fills_a_checkout_page_and_submits_it():
    """Echter Browser gegen eine lokale Test-Shopseite (ohne Prüf-Proxy, der ließe localhost nicht zu)."""
    pytest.importorskip("playwright")
    from backend.services.web_browser_service import WebBrowserService

    server = HTTPServer(("127.0.0.1", 0), Shop)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = WebBrowserService(headless=True, timeout_ms=15000)
    try:
        if not browser.navigate(f"http://127.0.0.1:{server.server_port}/pay"):
            pytest.skip(f"Chromium nicht startbar ({browser.last_error})")
        card = {"number": "4242424242424242", "exp_month": 3, "exp_year": 2030, "cvc": "123", "name": ""}
        assert card_pay.fill_and_submit(browser._page, card, "127.0.0.1") is None
        browser._page.wait_for_load_state()
    finally:
        browser.close()
        server.shutdown()
    assert Shop.received == [{"n": ["4242424242424242"], "e": ["03/30"], "c": ["123"]}]
