"""Krypto-Wege des Wallets (Zieldatei 4.6, Plan-Schritt 4): x402 und USDC-Überweisung auf Base.

x402 (Spezifikation v2, coinbase/x402 specs/x402-specification-v2.md; v1 als Rückfall): Ein Dienst antwortet mit
HTTP 402 und einem Angebot (`PAYMENT-REQUIRED`, base64-JSON mit `accepts`). Trinity signiert eine gaslose
USDC-Zahlung nach EIP-3009 (`transferWithAuthorization`, EIP-712) und fragt mit `PAYMENT-SIGNATURE` erneut an.
Ob überhaupt gezahlt wird, entscheidet payments.Payments (Rückfrage, Ziel-Budget, Grenzen) — hier wird nur
ausgeführt, was dort freigegeben ist.

Das Angebot kommt von einem fremden Server und ist nicht vertrauenswürdig: Es gilt nur, wenn Schema „exact“, Netz,
Token-Adresse und EIP-712-Domain genau zum eingestellten Netz passen. Kryptografie über eth-account (Zieldatei 5.6).
Diese Datei ändert die Selbstentwicklung nie (SELF_DEV_PROTECTED_PATHS).
"""
from __future__ import annotations

import base64
import json
import logging
import re
import secrets
import threading
import time
import urllib.parse
from decimal import Decimal, InvalidOperation

import requests

from backend.services import wallet
from backend.services.web_search_service import is_public_http_url

logger = logging.getLogger("trinity.crypto_pay")

CAIP2 = {"base": "eip155:8453", "base-sepolia": "eip155:84532"}
MAX_BODY_CHARS = 20000
MAX_OFFER_BYTES = 64 * 1024            # Sicherheitsprüfung 2026-11-10: ein 402-Body wird nie ungedeckelt gelesen
MAX_PAID_BYTES = 512 * 1024


def _capped_body(response, limit: int) -> bytes:
    if hasattr(response, "iter_content"):
        chunks, size = [], 0
        for chunk in response.iter_content(chunk_size=8192):
            chunks.append(chunk)
            size += len(chunk)
            if size >= limit:
                break
        return b"".join(chunks)[:limit]
    return str(getattr(response, "text", "") or "").encode("utf-8")[:limit]


def _public_target(url: str) -> bool:
    """http(s), kein lokales Ziel — und der Name löst nur auf öffentliche Adressen auf (kein DNS-Rebinding)."""
    from backend.services.web_browser_service import resolve_public_address

    host = urllib.parse.urlparse(url).hostname or ""
    return is_public_http_url(url) and resolve_public_address(host) is not None
_ASKED: dict[str, float] = {}            # Host -> Zeitpunkt der letzten Rückfrage (kein Fragen-Schwall pro Recherche)
_ASKED_LOCK = threading.Lock()
ASK_AGAIN_AFTER_S = 3600


def _b64_json(value: str) -> dict | None:
    try:
        data = json.loads(base64.b64decode(value + "=" * (-len(value) % 4)).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def parse_offer(response, settings: dict | None) -> dict | None:
    """Das erste Angebot aus einer 402-Antwort, das genau zum eingestellten Netz passt — sonst None."""
    net = wallet.network(settings)
    header = response.headers.get("PAYMENT-REQUIRED") if hasattr(response, "headers") else None
    required = _b64_json(header) if header else None
    version = 2
    if required is None:                                   # v1: das Angebot steht im Body (gedeckelt gelesen)
        try:
            required = json.loads(_capped_body(response, MAX_OFFER_BYTES).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
        version = 1
    if not isinstance(required, dict) or not isinstance(required.get("accepts"), list):
        return None
    name, eip_version = net["eip712"]
    for req in required["accepts"]:
        if not isinstance(req, dict) or req.get("scheme") != "exact":
            continue
        network_ok = req.get("network") == (CAIP2[net["name"]] if version == 2 else net["name"])
        asset_ok = str(req.get("asset", "")).lower() == net["usdc"].lower()
        extra = req.get("extra") or {}
        domain_ok = extra.get("name") == name and str(extra.get("version")) == eip_version
        amount = str(req.get("amount" if version == 2 else "maxAmountRequired", ""))
        if not (network_ok and asset_ok and domain_ok and amount.isdigit() and int(amount) > 0
                and wallet.valid_address(str(req.get("payTo", "")))):
            continue
        timeout = req.get("maxTimeoutSeconds", 60)
        return {"version": version, "requirement": req, "amount_atomic": int(amount), "pay_to": req["payTo"],
                "timeout": max(10, min(int(timeout) if isinstance(timeout, int) else 60, 600)),
                "resource": required.get("resource") if version == 2 else req.get("resource")}
    return None


def sign_authorization(account, settings: dict | None, offer: dict, now: float | None = None) -> dict:
    """EIP-3009 `transferWithAuthorization` als EIP-712-Signatur — {"signature", "authorization"}."""
    from eth_account.messages import encode_typed_data

    net = wallet.network(settings)
    now = int(time.time() if now is None else now)
    nonce = "0x" + secrets.token_hex(32)
    authorization = {"from": account.address, "to": offer["pay_to"], "value": str(offer["amount_atomic"]),
                     "validAfter": str(now - 60), "validBefore": str(now + offer["timeout"]), "nonce": nonce}
    name, version = net["eip712"]
    typed = {
        "types": {
            "EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"},
                             {"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}],
            "TransferWithAuthorization": [
                {"name": "from", "type": "address"}, {"name": "to", "type": "address"},
                {"name": "value", "type": "uint256"}, {"name": "validAfter", "type": "uint256"},
                {"name": "validBefore", "type": "uint256"}, {"name": "nonce", "type": "bytes32"}],
        },
        "primaryType": "TransferWithAuthorization",
        "domain": {"name": name, "version": version, "chainId": net["chain_id"], "verifyingContract": net["usdc"]},
        "message": {"from": account.address, "to": offer["pay_to"], "value": offer["amount_atomic"],
                    "validAfter": now - 60, "validBefore": now + offer["timeout"], "nonce": bytes.fromhex(nonce[2:])},
    }
    signed = account.sign_message(encode_typed_data(full_message=typed))
    return {"signature": "0x" + bytes(signed.signature).hex(), "authorization": authorization}


def payment_header(offer: dict, payload: dict) -> tuple[str, str]:
    """(Kopfzeile, base64-Wert) — v2 `PAYMENT-SIGNATURE`, v1 `X-PAYMENT`."""
    if offer["version"] == 2:
        body = {"x402Version": 2, "accepted": offer["requirement"], "payload": payload, "extensions": {}}
        if isinstance(offer.get("resource"), dict):
            body["resource"] = offer["resource"]
        name = "PAYMENT-SIGNATURE"
    else:
        body = {"x402Version": 1, "scheme": "exact", "network": offer["requirement"]["network"], "payload": payload}
        name = "X-PAYMENT"
    return name, base64.b64encode(json.dumps(body, separators=(",", ":")).encode("utf-8")).decode("ascii")


def _direct_session_get(url, **kwargs):
    session = requests.Session()
    session.trust_env = False            # kein NO_PROXY/HTTP_PROXY aus der Umgebung: immer über den Prüf-Proxy
    try:
        return session.get(url, **kwargs)
    finally:
        session.close()


def x402_executor(settings: dict, get=_direct_session_get):
    """Weg „x402“ für payments.Payments: signiert genau das Angebot aus dem Wunsch und holt die Antwort.
    Sicherheitsprüfung 2026-11-10 (DNS-Rebinding): die Anfrage geht über PublicOnlyProxy, der den Namen selbst auflöst
    und sich nur mit genau der geprüften öffentlichen Adresse verbindet — keine Lücke zwischen Prüfung und Verbindung."""
    def run(entry: dict, details: dict) -> dict:
        offer, url = details.get("offer"), details.get("url")
        if not offer or not url:
            return {"ok": False, "error": "Angebot fehlt (nach einem Neustart neu anfragen)"}
        if not _public_target(url):
            return {"ok": False, "error": "Ziel ist keine öffentliche Adresse"}
        from backend.services.web_browser_service import PublicOnlyProxy

        name, value = payment_header(offer, sign_authorization(wallet._account(), settings, offer))
        proxy = PublicOnlyProxy(timeout=30)
        response = None
        try:
            # keine Weiterleitung — sonst ginge die signierte Zahlung an einen anderen Host
            response = get(url, headers={name: value}, timeout=30, allow_redirects=False, stream=True,
                           proxies={"http": proxy.server, "https": proxy.server})
            if 300 <= response.status_code < 400:
                return {"ok": False, "error": "Dienst wollte weiterleiten — abgelehnt"}
            if response.status_code != 200:
                return {"ok": False, "error": f"Dienst lehnte ab (HTTP {response.status_code})"}
            receipt = _b64_json(response.headers.get("PAYMENT-RESPONSE") or response.headers.get("X-PAYMENT-RESPONSE") or "")
            body = _capped_body(response, MAX_PAID_BYTES).decode(getattr(response, "encoding", None) or "utf-8", "replace")
        except requests.RequestException as exc:
            return {"ok": False, "error": f"Dienst nicht erreichbar ({type(exc).__name__})"}
        finally:
            if response is not None and hasattr(response, "close"):
                response.close()
            proxy.close()
        return {"ok": True, "tx": (receipt or {}).get("transaction"),
                "result": {"url": url, "text": body[:MAX_BODY_CHARS]}}
    return run


def offer_payment(payments, settings: dict | None, url: str, response, purpose: str, goal_id: str | None = None,
                  on_done=None) -> dict | None:
    """Eine 402-Antwort als Zahlungswunsch weiterreichen. None = kein passendes Angebot (oder eben gefragt)."""
    offer = parse_offer(response, settings)
    if offer is None or payments is None:
        return None
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    with _ASKED_LOCK:
        if goal_id is None and time.time() - _ASKED.get(host, 0) < ASK_AGAIN_AFTER_S:
            return None                                    # gleicher Dienst gerade erst gefragt
        _ASKED[host] = time.time()
    amount = Decimal(offer["amount_atomic"]) / Decimal(10 ** wallet.USDC_DECIMALS)
    return payments.request(purpose=f"{purpose} ({host})", amount_usdc=amount, recipient=host, kind="x402",
                            goal_id=goal_id, details={"offer": offer, "url": url, "on_done": on_done})


# --- Überweisung (ERC-20 transfer, braucht etwas ETH für Gas) ---------------------------------------------------
def transfer_executor(settings: dict, rpc=None, wait_s: float = 90.0):
    rpc = rpc or (lambda method, params: wallet._rpc(wallet.network(settings), method, params))

    def run(entry: dict, details: dict) -> dict:  # noqa: ARG001
        net = wallet.network(settings)
        to = str(entry.get("recipient", ""))
        if not wallet.valid_address(to):
            return {"ok": False, "error": "keine gültige Adresse"}
        try:
            atomic = int(Decimal(str(entry["amount_usdc"])) * Decimal(10 ** wallet.USDC_DECIMALS))
        except (InvalidOperation, KeyError, ValueError):
            return {"ok": False, "error": "ungültiger Betrag"}
        account = wallet._account()
        data = "0xa9059cbb" + to[2:].lower().rjust(64, "0") + format(atomic, "x").rjust(64, "0")
        try:
            nonce = int(rpc("eth_getTransactionCount", [account.address, "pending"]), 16)
            tip = int(rpc("eth_maxPriorityFeePerGas", []), 16)
            base = int(rpc("eth_getBlockByNumber", ["latest", False])["baseFeePerGas"], 16)
            gas = int(rpc("eth_estimateGas", [{"from": account.address, "to": net["usdc"], "data": data}]), 16)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            return {"ok": False, "error": f"Netz nicht erreichbar oder zu wenig ETH für Gas ({type(exc).__name__})"}
        signed = account.sign_transaction({
            "to": net["usdc"], "value": 0, "data": data, "nonce": nonce, "gas": int(gas * 1.2) + 1000,
            "maxPriorityFeePerGas": tip, "maxFeePerGas": base * 2 + tip, "chainId": net["chain_id"], "type": 2})
        try:
            tx = rpc("eth_sendRawTransaction", ["0x" + bytes(signed.raw_transaction).hex()])
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"Senden abgelehnt ({type(exc).__name__})"}
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            try:
                receipt = rpc("eth_getTransactionReceipt", [tx])
            except Exception:  # noqa: BLE001 — weiter warten
                receipt = None
            if receipt:
                ok = str(receipt.get("status")) in ("0x1", "1")
                return {"ok": ok, "tx": tx, "error": None if ok else "Transaktion im Netz gescheitert"}
            time.sleep(2)
        # gesendet, aber noch nicht bestätigt: als bezahlt buchen wäre geraten — „sending“ bleibt im Ledger stehen
        return {"ok": False, "pending": True, "tx": tx,
                "error": f"gesendet, noch nicht bestätigt — im Explorer prüfen: {net['explorer']}{tx}"}
    return run


# --- Chat-Befehle --------------------------------------------------------------------------------------------------
_TRANSFER_RE = re.compile(
    r"^\s*(?:bitte\s+)?(?:zahle|überweise|ueberweise|sende|schicke)\s+(\d{1,6}(?:[.,]\d{1,6})?)\s*(?:usdc|usd|dollar)\s+"
    r"an\s+(0x[0-9a-fA-F]{40})\b(?:\s+(?:für|fuer|wegen)\s+(.{3,200}?))?\s*[.!]?\s*$", re.IGNORECASE)
_BALANCE_RE = re.compile(r"(?i)\b(?:kontostand|guthaben)\b.*\bwallet\b|\bwallet\b.*\b(?:kontostand|guthaben|drauf|drin)\b"
                         r"|^\s*wie\s+viel\s+(?:geld\s+)?(?:ist|hast\s+du)\s+(?:im|in\s+deinem)\s+wallet")


def parse_wallet_command(text: str) -> dict | None:
    if not isinstance(text, str) or len(text) > 400:
        return None
    match = _TRANSFER_RE.match(text)
    if match:
        return {"action": "transfer", "amount": match.group(1).replace(",", "."), "to": match.group(2),
                "purpose": (match.group(3) or "").strip()}
    if _BALANCE_RE.search(text):
        return {"action": "balance"}
    return None
