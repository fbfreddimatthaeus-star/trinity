"""Panel Wallet und Setup-Schritt (Zieldatei 4.6, Plan-Schritt 5): was das HUD sieht und was es ändern darf.

Das HUD darf: anlegen (die 12 Wörter gehen genau einmal an genau das anfragende Fenster), die Wörter-Prüfung
beantworten, ein-/ausschalten (nur mit Wallet und Selbstauskunft „mindestens 18“), sperren, Grenzen, Freigabeliste und
Netz ändern. Nie: Wörter oder Schlüssel lesen, Zahlungen auslösen (die kommen nur von Aufgaben, siehe payments.py).
Diese Datei ändert die Selbstentwicklung nie (SELF_DEV_PROTECTED_PATHS).
"""
from __future__ import annotations

import re
from decimal import Decimal

from backend.services import card_pay, wallet, wallet_policy
from backend.services.config import get as cfg_get

HOST_RE = re.compile(r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
MAX_ALLOWLIST = 50
LEDGER_ROWS = 20


def info(settings: dict, payments=None, with_balance: bool = True) -> dict:
    net = wallet.network(settings)
    address = wallet.address()
    money = wallet.balances(settings) if (with_balance and address) else None
    rate = wallet.usd_per_eur() if money else None
    rows = [{k: r.get(k) for k in ("id", "at", "kind", "amount_usdc", "amount_eur", "recipient", "purpose", "status",
                                   "tx", "decided_by", "reason")}
            for r in wallet.ledger()[-LEDGER_ROWS:]][::-1]
    today, month = wallet.spent_eur()
    return {
        "type": "wallet_info",
        "enabled": bool(cfg_get(settings, "wallet.enabled", False)),
        "locked": bool(cfg_get(settings, "wallet.locked", False)),
        "exists": address is not None,
        "address": address,
        "network": net["name"], "network_label": net["label"], "networks": list(wallet.NETWORKS),
        "explorer": net["explorer"],
        "balance": None if money is None else {"usdc": f"{money['usdc']:.2f}", "eth": f"{money['eth']:.6f}",
                                               "eur": str(wallet.usdc_to_eur(money["usdc"], rate))},
        "limits": {k: str(v) for k, v in wallet_policy.limits(settings).items()},
        "spent": {"today": str(today), "month": str(month)},
        "allowlist": [e for e in (cfg_get(settings, "wallet.allowlist", []) or []) if isinstance(e, str)],
        "kinds": list(cfg_get(settings, "wallet.kinds", list(wallet_policy.DEFAULT_KINDS)) or []),
        "pending": [r for r in rows if r["status"] == "pending"],
        "ledger": rows,
        "age_confirmed": bool(cfg_get(settings, "setup.age_confirmed", False)),
        "card": card_pay.summary(),                # nur letzte 4 Ziffern und Ablauf (Plan-Schritt 6)
        "balance_skipped": not with_balance,      # nach einer Änderung: das Panel behält den letzten Kontostand
    }


def _allow_entry(value) -> str | None:
    text = str(value or "").strip().lower()
    if wallet.valid_address(text):
        return text
    return text if HOST_RE.match(text) else None


def update(settings: dict, data: dict) -> tuple[dict | None, str]:
    """(Patch für settings.json, Meldung). Unbekannte Felder werden ignoriert, ungültige abgelehnt."""
    patch: dict = {}
    if "enabled" in data:
        on = data["enabled"] is True
        if on and not wallet.exists():
            return None, "Erst ein Wallet anlegen, dann einschalten."
        if on and not cfg_get(settings, "setup.age_confirmed", False):
            return None, "Das Wallet gibt es nur ab 18 (Selbstauskunft in der Einrichtung)."
        patch["enabled"] = on
    if "locked" in data:
        patch["locked"] = data["locked"] is True
    if "kinds" in data:
        kinds = [k for k in (data["kinds"] if isinstance(data["kinds"], list) else []) if k in wallet_policy.KINDS]
        if "card" in kinds and card_pay.summary() is None:
            return None, "Erst eine Karte hinterlegen, dann Kartenzahlung erlauben."
        patch["kinds"] = sorted(set(kinds), key=wallet_policy.KINDS.index)
    if "network" in data:
        if data["network"] not in wallet.NETWORKS:
            return None, "Unbekanntes Netz."
        patch["network"] = data["network"]
    if "limits" in data:
        given = data["limits"] if isinstance(data["limits"], dict) else {}
        limits = {}
        for key in wallet_policy.DEFAULT_LIMITS:
            try:
                amount = Decimal(str(given.get(key)).replace(",", "."))
            except Exception:  # noqa: BLE001 — ungültig: abgelehnt, nicht still ersetzt
                return None, "Bitte gültige Beträge eingeben."
            if not Decimal(0) <= amount <= wallet_policy.MAX_LIMIT_EUR:
                return None, f"Grenzen zwischen 0 und {wallet_policy.MAX_LIMIT_EUR} €."
            limits[key] = float(amount)
        if not limits["per_payment_eur"] <= limits["per_day_eur"] <= limits["per_month_eur"]:
            return None, "Je Zahlung ≤ am Tag ≤ im Monat, bitte."
        patch["limits"] = limits
    if "allowlist" in data:
        raw = data["allowlist"] if isinstance(data["allowlist"], list) else []
        cleaned = []
        for item in raw[:MAX_ALLOWLIST]:
            entry = _allow_entry(item)
            if entry is None:
                return None, f"„{str(item)[:60]}“ ist weder eine Adresse (0x…) noch ein Dienst (z. B. api.beispiel.de)."
            if entry not in cleaned:
                cleaned.append(entry)
        patch["allowlist"] = cleaned
    if not patch:
        return None, "Nichts zu ändern."
    return {"wallet": patch}, "Gespeichert."


def display_summary(settings: dict) -> dict:
    """Kurzfassung für die Finanz-Ecke des zweiten Bildschirms — ohne Adresse, nur Stand."""
    if not cfg_get(settings, "wallet.enabled", False) or wallet.address() is None:
        return {"type": "wallet_summary", "enabled": False}
    money = wallet.balances(settings)
    net = wallet.network(settings)
    return {"type": "wallet_summary", "enabled": True, "test": net["name"] != "base",
            "usdc": None if money is None else f"{money['usdc']:.2f}",
            "locked": bool(cfg_get(settings, "wallet.locked", False))}


def set_card(data: dict) -> tuple[bool, str]:
    """Plan-Schritt 6: Karte hinterlegen — geprüft (Prüfziffer, Ablauf, CVC), nur im Schlüsselspeicher, nie zurückgegeben."""
    card, message = card_pay.validate(data.get("number"), data.get("exp_month"), data.get("exp_year"), data.get("cvc"),
                                      data.get("name", ""))
    if card is None:
        return False, message
    if not card_pay.store(card):
        return False, "Die Karte ließ sich nicht sicher speichern."
    return True, f"Karte •••• {card['number'][-4:]} hinterlegt. Das Limit stellst du in deiner Bank-App ein."
