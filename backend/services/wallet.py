"""Trinitys Wallet (Zieldatei 4.6, Nutzer-Entscheidung 2026-11-10) — Stufe 1: USDC auf Base.

Selbst verwahrt: Die 12 Wiederherstellungs-Wörter liegen nur im Schlüsselspeicher (Windows-Anmeldeinformationsverwaltung
bzw. keys.enc der Portable-Instanz, keystore.OWN_SECRETS) — nie in settings.json, nie in einem Log, nie bei einem
Modell. Der Schlüssel wird nur zum Signieren aus den Wörtern abgeleitet und sofort bei der Datenschleuse angemeldet,
damit er wortgenau geschwärzt würde. OB gezahlt wird, entscheidet wallet_policy.py, nie ein Modell. Diese Datei ändert
die Selbstentwicklung nie (SELF_DEV_PROTECTED_PATHS).

Schlüssel: BIP-39/BIP-44 über eth-account (MIT). Kryptografie wird nicht selbst geschrieben (Zieldatei 5.6).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests

from backend.services import keystore
from backend.services.config import PROJECT_ROOT, get as cfg_get
from backend.services.data_gate import register_runtime_secret

logger = logging.getLogger("trinity.wallet")

SEED_NAME = "wallet.seed"
DERIVATION_PATH = "m/44'/60'/0'/0/0"
USDC_DECIMALS = 6
# Base (Coinbase L2) — USDC von Circle; eip712 = Domain für EIP-3009-Signaturen (x402)
NETWORKS = {
    "base": {"chain_id": 8453, "rpc": "https://mainnet.base.org", "label": "Base",
             "usdc": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "eip712": ("USD Coin", "2"),
             "explorer": "https://basescan.org/tx/"},
    "base-sepolia": {"chain_id": 84532, "rpc": "https://sepolia.base.org", "label": "Base Sepolia (Test)",
                     "usdc": "0x036CbD53842c5426634e7929541eC2318f3dCF7e", "eip712": ("USDC", "2"),
                     "explorer": "https://sepolia.basescan.org/tx/"},
}
LEDGER_PATH = PROJECT_ROOT / "memory" / "wallet_ledger.json"
ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")

_lock = threading.Lock()
_rate_cache: tuple[float, Decimal] | None = None


class WalletError(Exception):
    """Wallet nicht nutzbar (kein Speicher, keine Wörter, Netz) — Meldung für den Nutzer."""


def _account_class():
    from eth_account import Account

    Account.enable_unaudited_hdwallet_features()      # BIP-39-Ableitung; geprüft mit Testvektoren (test_wallet.py)
    return Account


def network(settings: dict | None) -> dict:
    name = str(cfg_get(settings or {}, "wallet.network", "base") or "base")
    net = dict(NETWORKS.get(name, NETWORKS["base"]))
    net["name"] = name if name in NETWORKS else "base"
    rpc = str(cfg_get(settings or {}, "wallet.rpc_url", "") or "").strip()
    if rpc.startswith("https://"):
        net["rpc"] = rpc
    return net


# --- Wörter und Schlüssel ----------------------------------------------------------------------------------------
def exists() -> bool:
    return keystore.secret_get(SEED_NAME) is not None


def create() -> tuple[str, list[str]]:
    """Neues Wallet: (Adresse, 12 Wörter). Die Wörter gibt es genau hier einmal — danach nie wieder (4.6)."""
    if not keystore.available():
        raise WalletError("Kein geschützter Schlüsselspeicher verfügbar — ohne ihn lege ich kein Wallet an.")
    if exists():
        raise WalletError("Es gibt schon ein Wallet. Ein zweites würde das erste überschreiben.")
    account, words = _account_class().create_with_mnemonic(num_words=12, account_path=DERIVATION_PATH)
    register_runtime_secret(words)
    register_runtime_secret(account.key.hex())
    if not keystore.secret_set(SEED_NAME, words):
        raise WalletError("Die Wiederherstellungs-Wörter ließen sich nicht sicher speichern — kein Wallet angelegt.")
    _check.clear()
    _check.update(positions=sorted(secrets.SystemRandom().sample(range(1, 13), CHECK_POSITIONS)), tries=0)
    logger.info("Wallet angelegt: %s", account.address)
    return account.address, words.split()


def _account():
    """Nur für das Signieren in diesem Modul und in den Zahlungswegen — nie nach außen geben."""
    words = keystore.secret_get(SEED_NAME)
    if not words:
        raise WalletError("Es gibt noch kein Wallet (Panel Wallet → anlegen).")
    register_runtime_secret(words)
    account = _account_class().from_mnemonic(words, account_path=DERIVATION_PATH)
    register_runtime_secret(account.key.hex())
    return account


_address_cache: dict[str, str] = {}      # SHA-256 der Wörter -> Adresse (die Ableitung kostet spürbar Zeit)


def address() -> str | None:
    """Öffentliche Adresse (kein Geheimnis) — je Wallet einmal abgeleitet, dann gemerkt."""
    words = keystore.secret_get(SEED_NAME)
    if not words:
        return None
    key = hashlib.sha256(words.encode("utf-8")).hexdigest()
    if key not in _address_cache:
        try:
            _address_cache[key] = _account().address
        except Exception as exc:  # noqa: BLE001 — Regel 4: ohne Adresse ist das Wallet eben nicht da
            logger.warning("Wallet-Adresse nicht lesbar: %s", type(exc).__name__)
            return None
    return _address_cache[key]


# Sicherheitsprüfung 2026-11-10: eine frei aufrufbare Wort-Prüfung wäre ein Orakel (Wort für Wort erraten). Deshalb nur
# EINMAL direkt nach create(), an zwei vom Server gewählten Stellen, höchstens drei Versuche — danach ist sie zu.
CHECK_POSITIONS = 2
CHECK_TRIES = 3
_check: dict = {}


def check_positions() -> list[int]:
    """Die Stellen (1-basiert), die der Nutzer nach dem Anlegen abtippt — leer, wenn keine Prüfung offen ist."""
    return list(_check.get("positions", []))


def check_words(answers: dict[int, str]) -> bool | None:
    """True = richtig (Prüfung erledigt), False = falsch (noch Versuche), None = keine Prüfung offen/verbraucht."""
    if not _check:
        return None
    _check["tries"] += 1
    words = (keystore.secret_get(SEED_NAME) or "").split()
    ok = (len(words) == 12 and isinstance(answers, dict) and sorted(answers) == sorted(_check["positions"])
          and all(str(answers[i]).strip().lower() == words[i - 1] for i in _check["positions"]))
    if ok or _check["tries"] >= CHECK_TRIES:
        _check.clear()
    return True if ok else (False if _check else None)


# --- Kontostand (JSON-RPC über die öffentliche Base-Schnittstelle, Zieldatei 5.6: Blockchain-Zugang) -------------
def _rpc(net: dict, method: str, params: list, post=requests.post):
    response = post(net["rpc"], json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=10)
    response.raise_for_status()
    data = response.json()
    if "error" in data:
        raise WalletError(f"RPC-Fehler: {data['error'].get('message', '?')}")
    return data["result"]


def balances(settings: dict | None, post=requests.post) -> dict | None:
    """{"usdc": Decimal, "eth": Decimal} — None, wenn das Netz nicht antwortet (Regel 4: kein Absturz)."""
    addr = address()
    if addr is None:
        return None
    net = network(settings)
    data = "0x70a08231" + addr[2:].lower().rjust(64, "0")          # balanceOf(address)
    try:
        usdc = int(_rpc(net, "eth_call", [{"to": net["usdc"], "data": data}, "latest"], post), 16)
        eth = int(_rpc(net, "eth_getBalance", [addr, "latest"], post), 16)
    except Exception as exc:  # noqa: BLE001
        logger.info("Kontostand nicht abrufbar (%s): %s", net["name"], exc)
        return None
    return {"usdc": Decimal(usdc) / Decimal(10 ** USDC_DECIMALS), "eth": Decimal(eth) / Decimal(10 ** 18)}


# --- Euro-Wert (Grenzen sind in Euro) --------------------------------------------------------------------------------
def usd_per_eur(get=requests.get, now: float | None = None) -> Decimal | None:
    """EZB-Referenzkurs, 12 h zwischengespeichert. None = unbekannt."""
    global _rate_cache
    now = time.time() if now is None else now
    if _rate_cache and now - _rate_cache[0] < 12 * 3600:
        return _rate_cache[1]
    try:
        response = get(ECB_URL, timeout=5)
        response.raise_for_status()
        match = re.search(r"currency=['\"]USD['\"]\s+rate=['\"]([0-9.]+)['\"]", response.text)
        rate = Decimal(match.group(1)) if match else None
    except (requests.RequestException, InvalidOperation, AttributeError) as exc:
        logger.info("EZB-Kurs nicht abrufbar: %s", exc)
        return None
    if rate is None or rate <= 0:
        return None
    _rate_cache = (now, rate)
    return rate


def usdc_to_eur(amount: Decimal, rate: Decimal | None) -> Decimal:
    """Ohne Kurs vorsichtig 1 USDC = 1 € — solange der Euro mehr wert ist als der Dollar, zählt so jede Zahlung eher zu
    viel. shortcut: die Annahme kippt, falls der Dollar je über dem Euro steht — dann den letzten Kurs speichern."""
    if rate is None:
        return Decimal(amount)
    return (Decimal(amount) / rate).quantize(Decimal("0.01"))


# --- Buchungen -------------------------------------------------------------------------------------------------------
def _read_ledger() -> list[dict]:
    try:
        data = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def ledger() -> list[dict]:
    with _lock:
        return _read_ledger()


def record(entry: dict) -> dict:
    """Neue Buchung oder Änderung einer bestehenden (gleiche id). Atomar geschrieben, nie rotiert."""
    with _lock:
        rows = _read_ledger()
        entry = {"id": entry.get("id") or f"pay-{uuid.uuid4().hex[:10]}",
                 "at": entry.get("at") or datetime.now(timezone.utc).isoformat(), **entry}
        rows = [r for r in rows if r.get("id") != entry["id"]] + [entry]
        LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = LEDGER_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(LEDGER_PATH)
        return entry


# Was als ausgegeben zählt: bezahlt, gerade gesendet oder freigegeben und noch nicht gesendet (Sicherheitsprüfung
# 2026-11-10: sonst sähen zwei gleichzeitige Zahlungen beide noch Platz unter der Grenze)
COUNTED = ("paid", "sending", "approved")


def spent_eur(now: datetime | None = None) -> tuple[Decimal, Decimal]:
    """(heute, dieser Monat) in Euro — siehe COUNTED."""
    now = now or datetime.now(timezone.utc)
    today = month = Decimal(0)
    for row in ledger():
        if row.get("status") not in COUNTED:
            continue
        try:
            at = datetime.fromisoformat(str(row.get("at")))
            eur = Decimal(str(row.get("amount_eur", "0")))
        except (ValueError, InvalidOperation):
            continue
        if (at.year, at.month) == (now.year, now.month):
            month += eur
            if at.date() == now.date():
                today += eur
    return today, month


def vault_note(settings: dict | None, entry: dict) -> None:
    """Lesbare Buchung im Vault (Regel 8): Finanzen/Wallet.md. Die Schleuse lässt Vault-Zeilen nie hinaus."""
    vault = str(cfg_get(settings or {}, "memory.vault_path", "") or "").strip()
    if not vault:
        return
    try:
        path = Path(vault) / "Finanzen" / "Wallet.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("# Wallet — Buchungen\n\n| Zeit | Betrag | Empfänger | Zweck | Stand |\n|---|---|---|---|---|\n",
                            encoding="utf-8")
        clean = lambda s: str(s or "").replace("|", "/").replace("\n", " ")[:120]   # noqa: E731
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"| {clean(entry.get('at'))[:16]} | {clean(entry.get('amount_usdc'))} USDC (≈ "
                     f"{clean(entry.get('amount_eur'))} €) | {clean(entry.get('recipient'))} | "
                     f"{clean(entry.get('purpose'))} | {clean(entry.get('status'))} |\n")
    except OSError as exc:
        logger.warning("Buchung nicht im Vault notiert: %s", exc)


def valid_address(value: str) -> bool:
    return isinstance(value, str) and bool(ADDRESS_RE.match(value.strip()))
