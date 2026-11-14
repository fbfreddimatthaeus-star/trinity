"""Krypto-Wege (Zieldatei 4.6, Plan-Schritt 4): x402 (Spezifikation v2, v1 als Rückfall) und USDC-Überweisung.

Kein Netz: Dienst und Blockchain sind nachgebildet. Der nachgebildete Dienst prüft die Signatur wie ein Facilitator
(Unterzeichner aus EIP-712 zurückgerechnet), bevor er liefert."""
from __future__ import annotations

import base64
import json
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from eth_account import Account
from eth_account.messages import encode_typed_data

from backend.services import crypto_pay, keystore, wallet
from backend.services.payments import Payments

TEST_WORDS = "test test test test test test test test test test test junk"
TEST_ADDRESS = "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"
PAY_TO = "0x209693Bc6afc0C5328bA36FaF03C514EF312287C"
SEPOLIA = {"wallet": {"enabled": True, "network": "base-sepolia", "allowlist": ["api.dienst.example"]}}
REQUIREMENT = {"scheme": "exact", "network": "eip155:84532", "amount": "10000",
               "asset": "0x036CbD53842c5426634e7929541eC2318f3dCF7e", "payTo": PAY_TO, "maxTimeoutSeconds": 60,
               "extra": {"name": "USDC", "version": "2"}}


@pytest.fixture(autouse=True)
def seeded(_fake_credentials, monkeypatch):
    _fake_credentials.data[keystore.target(wallet.SEED_NAME)] = TEST_WORDS
    monkeypatch.setattr(wallet, "usd_per_eur", lambda *a, **k: None)
    from backend.services import web_browser_service           # Namensauflösung ohne Netz: nur der Test-Dienst ist öffentlich
    monkeypatch.setattr(web_browser_service, "resolve_public_address",
                        lambda host: "93.184.216.34" if host == "api.dienst.example" else None)
    crypto_pay._ASKED.clear()


class Response:
    def __init__(self, status=402, headers=None, body=None, text=""):
        self.status_code, self.headers, self._body, self.url = status, headers or {}, body, ""
        self.text = text or (json.dumps(body) if body is not None else "")

    def json(self):
        if self._body is None:
            raise ValueError("kein JSON")
        return self._body


def required_v2(**changes):
    req = {**REQUIREMENT, **changes}
    blob = {"x402Version": 2, "error": "PAYMENT-SIGNATURE header is required",
            "resource": {"url": "https://api.dienst.example/daten"}, "accepts": [req], "extensions": {}}
    return Response(headers={"PAYMENT-REQUIRED": base64.b64encode(json.dumps(blob).encode()).decode()})


def signer_of(payload: dict, chain_id=84532, asset=REQUIREMENT["asset"], name="USDC") -> str:
    auth = payload["authorization"]
    typed = {
        "types": {"EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"},
                                   {"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}],
                  "TransferWithAuthorization": [{"name": n, "type": t} for n, t in (
                      ("from", "address"), ("to", "address"), ("value", "uint256"), ("validAfter", "uint256"),
                      ("validBefore", "uint256"), ("nonce", "bytes32"))]},
        "primaryType": "TransferWithAuthorization",
        "domain": {"name": name, "version": "2", "chainId": chain_id, "verifyingContract": asset},
        "message": {"from": auth["from"], "to": auth["to"], "value": int(auth["value"]),
                    "validAfter": int(auth["validAfter"]), "validBefore": int(auth["validBefore"]),
                    "nonce": bytes.fromhex(auth["nonce"][2:])},
    }
    return Account.recover_message(encode_typed_data(full_message=typed), signature=payload["signature"])


def test_offer_only_counts_when_network_token_and_domain_match_exactly():
    offer = crypto_pay.parse_offer(required_v2(), SEPOLIA)
    assert offer["version"] == 2 and offer["amount_atomic"] == 10000 and offer["pay_to"] == PAY_TO
    for bad in ({"asset": "0x" + "11" * 20},                     # fremdes Token
                {"network": "eip155:8453"},                       # anderes Netz als eingestellt
                {"extra": {"name": "USD Coin", "version": "2"}},  # falsche Domain für Sepolia
                {"scheme": "upto"}, {"amount": "0"}, {"amount": "-5"}, {"payTo": "nicht-hex"}):
        assert crypto_pay.parse_offer(required_v2(**bad), SEPOLIA) is None, bad
    v1 = Response(body={"x402Version": 1, "accepts": [{**{k: v for k, v in REQUIREMENT.items() if k != "amount"},
                                                        "network": "base-sepolia", "maxAmountRequired": "5000"}]})
    assert crypto_pay.parse_offer(v1, SEPOLIA)["version"] == 1
    assert crypto_pay.parse_offer(Response(body={"hallo": 1}), SEPOLIA) is None
    huge = Response(text=json.dumps({"x402Version": 1, "accepts": [], "pad": "x" * 200_000}))
    assert crypto_pay.parse_offer(huge, SEPOLIA) is None                                 # nur 64 KB gelesen


def test_signature_is_eip3009_by_our_address_and_the_header_follows_the_spec():
    offer = crypto_pay.parse_offer(required_v2(), SEPOLIA)
    payload = crypto_pay.sign_authorization(wallet._account(), SEPOLIA, offer, now=1_740_672_089)
    auth = payload["authorization"]
    assert auth == {**auth, "from": TEST_ADDRESS, "to": PAY_TO, "value": "10000", "validAfter": "1740672029",
                    "validBefore": "1740672149"}
    assert len(auth["nonce"]) == 66 and payload["signature"].startswith("0x") and len(payload["signature"]) == 132
    assert signer_of(payload) == TEST_ADDRESS
    name, value = crypto_pay.payment_header(offer, payload)
    body = json.loads(base64.b64decode(value))
    assert name == "PAYMENT-SIGNATURE" and body["x402Version"] == 2 and body["accepted"] == REQUIREMENT
    assert body["payload"] == payload and body["resource"]["url"] == "https://api.dienst.example/daten"


def test_paying_a_402_source_asks_first_then_signs_exactly_that_offer_and_delivers():
    seen = []

    def service(url, headers, timeout, **kwargs):        # nachgebildeter Dienst mit Facilitator-Prüfung
        assert kwargs["allow_redirects"] is False and kwargs["stream"] is True
        assert kwargs["proxies"]["https"].startswith("http://127.0.0.1:")   # über den Prüf-Proxy (kein DNS-Rebinding)
        paid = json.loads(base64.b64decode(headers["PAYMENT-SIGNATURE"]))
        seen.append(signer_of(paid["payload"]))
        receipt = base64.b64encode(json.dumps({"success": True, "transaction": "0x" + "ab" * 32}).encode()).decode()
        return Response(status=200, headers={"PAYMENT-RESPONSE": receipt}, text="<p>Die Daten</p>")

    delivered = []
    pay = Payments(SEPOLIA, telegram=MagicMock(chat_id="1"), notice=lambda *a, **k: True,
                   executors={"x402": crypto_pay.x402_executor(SEPOLIA, get=service)})
    entry = crypto_pay.offer_payment(pay, SEPOLIA, "https://api.dienst.example/daten", required_v2(), "Recherche",
                                     on_done=lambda e, result: delivered.append(result["result"]["text"]))
    assert entry["status"] == "pending" and entry["amount_usdc"] == "0.01" and entry["recipient"] == "api.dienst.example"
    assert seen == []                                     # nichts signiert vor dem Ja
    assert crypto_pay.offer_payment(pay, SEPOLIA, "https://api.dienst.example/x", required_v2(), "R") is None  # kein Schwall
    assert "Bezahlt" in pay.decide(entry["id"], True, "hud")
    assert seen == [TEST_ADDRESS] and delivered == ["<p>Die Daten</p>"]
    assert next(r for r in wallet.ledger() if r["id"] == entry["id"])["tx"] == "0x" + "ab" * 32


def test_a_rejecting_service_books_failed():
    run = crypto_pay.x402_executor(SEPOLIA, get=lambda url, headers, timeout, **kw: Response(status=402))
    offer = crypto_pay.parse_offer(required_v2(), SEPOLIA)
    assert run({}, {"offer": offer, "url": "https://api.dienst.example/d"})["ok"] is False
    assert run({}, {"offer": offer, "url": "http://127.0.0.1/intern"})["ok"] is False      # nie ins lokale Netz
    assert run({}, {"offer": offer, "url": "https://rebind.example/x"})["ok"] is False     # Name zeigt nach innen
    redirect = crypto_pay.x402_executor(SEPOLIA, get=lambda url, headers, timeout, **kw: Response(
        status=302, headers={"Location": "https://anderer.example/"}))
    assert "weiterleiten" in redirect({}, {"offer": offer, "url": "https://api.dienst.example/d"})["error"]
    assert run({}, {})["error"].startswith("Angebot fehlt")


class Chain:
    """Nachgebildete Base-Schnittstelle für eine ERC-20-Überweisung."""

    def __init__(self, receipt_status="0x1"):
        self.sent, self.receipt_status = [], receipt_status

    def __call__(self, method, params):
        if method == "eth_getTransactionCount":
            return "0x5"
        if method == "eth_maxPriorityFeePerGas":
            return hex(10 ** 6)
        if method == "eth_getBlockByNumber":
            return {"baseFeePerGas": hex(5 * 10 ** 6)}
        if method == "eth_estimateGas":
            return hex(50000)
        if method == "eth_sendRawTransaction":
            self.sent.append(params[0])
            return "0x" + "cd" * 32
        if method == "eth_getTransactionReceipt":
            return {"status": self.receipt_status} if self.receipt_status else None
        raise AssertionError(method)


def test_transfer_sends_exactly_the_usdc_transfer_and_waits_for_the_receipt():
    to = "0x" + "ab" * 20
    chain = Chain()
    result = crypto_pay.transfer_executor(SEPOLIA, rpc=chain)({"recipient": to, "amount_usdc": "2.5"}, {})
    assert result == {"ok": True, "tx": "0x" + "cd" * 32, "error": None}
    raw = chain.sent[0]
    assert Account.recover_transaction(raw) == TEST_ADDRESS              # von unserem Schlüssel signiert
    data = "a9059cbb" + to[2:].rjust(64, "0") + format(2_500_000, "x").rjust(64, "0")
    assert data in raw.lower()                                          # transfer(an, 2,5 USDC)
    assert crypto_pay.transfer_executor(SEPOLIA, rpc=Chain("0x0"))({"recipient": to, "amount_usdc": "1"}, {})["ok"] is False
    pending = crypto_pay.transfer_executor(SEPOLIA, rpc=Chain(None), wait_s=0)({"recipient": to, "amount_usdc": "1"}, {})
    assert pending["pending"] is True and "Explorer" in pending["error"]
    assert crypto_pay.transfer_executor(SEPOLIA, rpc=chain)({"recipient": "kaputt", "amount_usdc": "1"}, {})["ok"] is False


def test_an_unconfirmed_transfer_keeps_counting_as_spent():
    pay = Payments(SEPOLIA, notice=lambda *a, **k: True,
                   executors={"transfer": crypto_pay.transfer_executor(SEPOLIA, rpc=Chain(None), wait_s=0)})
    entry = pay.request(purpose="Kurs", amount_usdc="3", recipient="0x" + "ab" * 20, kind="transfer")
    assert "noch nicht bestätigt" in pay.decide(entry["id"], True, "hud")
    assert next(r for r in wallet.ledger() if r["id"] == entry["id"])["status"] == "sending"
    assert wallet.spent_eur()[0] == Decimal(3)


def test_chat_commands_and_the_wallet_intent():
    assert crypto_pay.parse_wallet_command("Zahle 2,5 USDC an 0x" + "ab" * 20 + " für den Sprachkurs") == {
        "action": "transfer", "amount": "2.5", "to": "0x" + "ab" * 20, "purpose": "den Sprachkurs"}
    assert crypto_pay.parse_wallet_command("Wie viel ist im Wallet?") == {"action": "balance"}
    assert crypto_pay.parse_wallet_command("Zahle die Rechnung morgen") is None
    from backend.agents.orchestrator import classify_intent
    assert classify_intent("Überweise 1 USDC an 0x" + "ab" * 20 + " für Test") == "wallet"
    assert classify_intent("Was ist ein Wallet?") != "wallet"


def test_wallet_intent_always_asks_and_needs_a_purpose(monkeypatch):
    from backend.tests.test_main_panels import make_core

    core = make_core()
    off = core.orchestrator.handle_wallet("Zahle 1 USDC an 0x" + "ab" * 20 + " für Test")
    assert "Wallet ist aus" in off["chat"]
    core.settings["wallet"] = {"enabled": True}
    assert "Wofür" in core.orchestrator.handle_wallet("Zahle 1 USDC an 0x" + "ab" * 20)["chat"]
    asked = core.orchestrator.handle_wallet("Zahle 1 USDC an 0x" + "ab" * 20 + " für Test")
    assert "frage dich" in asked["chat"]
    assert wallet.ledger()[-1]["status"] == "pending" and wallet.ledger()[-1]["kind"] == "transfer"
    monkeypatch.setattr(wallet, "balances", lambda settings: {"usdc": Decimal("12.5"), "eth": Decimal("0.001")})
    assert "12.50 USDC" in core.orchestrator.handle_wallet("Wie viel ist im Wallet?")["chat"]
    assert core.payments.executors.keys() >= {"x402", "transfer"}
    assert core.web_research_agent.web_search.on_payment_required == core._paid_source_offer


def test_research_hands_a_402_page_to_the_wallet_and_goes_on_without_it():
    from backend.services.web_search_service import WebSearchService

    service = WebSearchService({})
    calls = []
    service.on_payment_required = lambda url, response: calls.append(url)

    class Stream(Response):
        url = "https://api.dienst.example/daten"

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    stream = Stream()
    stream.url = "https://api.dienst.example/daten"
    service._session = MagicMock()
    service._session.get.return_value = stream
    assert service.fetch_text("https://api.dienst.example/daten") == ("", "")
    assert calls == ["https://api.dienst.example/daten"]
