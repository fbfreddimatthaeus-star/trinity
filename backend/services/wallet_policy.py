"""Wann Trinity zahlen darf (Zieldatei 4.6, Regel ④; Nutzer-Entscheidung 2026-11-10) — reine Logik, ohne Netz, ohne
Modell. Ein Modell kann eine Zahlung nur VORSCHLAGEN; ob sie läuft, entscheidet allein decide().

  - Rückfrage ist der Normalfall ("ask").
  - Ohne Rückfrage ("pay") nur aus einem Budget, das der Nutzer genau diesem Ziel gegeben hat, und nur an einen
    Empfänger auf der Freigabeliste.
  - Die Grenzen je Zahlung / Tag / Monat (einstellbar) gelten immer, auch für Zahlungen nach Rückfrage. Darüber wird
    abgelehnt ("refuse") — der Nutzer kann die Grenze im Wallet-Panel anheben.

Diese Datei ändert die Selbstentwicklung nie (SELF_DEV_PROTECTED_PATHS).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from backend.services.config import get as cfg_get

DEFAULT_LIMITS = {"per_payment_eur": Decimal(5), "per_day_eur": Decimal(20), "per_month_eur": Decimal(50)}
MAX_LIMIT_EUR = Decimal(10000)          # Tippfehler-Schutz: „50000“ statt „50“ wird nicht still übernommen
KINDS = ("x402", "transfer", "card")
DEFAULT_KINDS = ("x402", "transfer")    # die Karte (Stufe 2) schaltet der Nutzer erst ein, wenn er sie hinterlegt


@dataclass(frozen=True)
class Request:
    amount_eur: Decimal
    kind: str                      # x402 | transfer | card
    recipient: str                 # Adresse (0x…) oder Domain (Dienst, Shop)
    purpose: str
    goal_id: str | None = None


@dataclass(frozen=True)
class Decision:
    action: str                    # pay | ask | refuse
    reason: str


def _eur(value, fallback: Decimal) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return fallback
    return amount if Decimal(0) <= amount <= MAX_LIMIT_EUR else fallback


def limits(settings: dict | None) -> dict[str, Decimal]:
    """Die Grenzen des Nutzers (wallet.limits.*), unbrauchbare Werte fallen auf die Vorgabe zurück."""
    configured = cfg_get(settings or {}, "wallet.limits", {}) or {}
    return {key: _eur(configured.get(key), default) for key, default in DEFAULT_LIMITS.items()}


def allowlisted(settings: dict | None, recipient: str) -> bool:
    entries = cfg_get(settings or {}, "wallet.allowlist", []) or []
    wanted = str(recipient or "").strip().lower()
    return bool(wanted) and any(isinstance(e, str) and e.strip().lower() == wanted for e in entries)


def decide(settings: dict | None, request: Request, spent_today: Decimal, spent_month: Decimal,
           budget_left: Decimal | None) -> Decision:
    """`budget_left`: Rest des Budgets, das der Nutzer dem Ziel `request.goal_id` gegeben hat (None = keins)."""
    if not cfg_get(settings or {}, "wallet.enabled", False):
        return Decision("refuse", "Das Wallet ist ausgeschaltet.")
    if cfg_get(settings or {}, "wallet.locked", False):
        return Decision("refuse", "Das Wallet ist gesperrt (Panel Wallet → entsperren).")
    allowed_kinds = cfg_get(settings or {}, "wallet.kinds", list(DEFAULT_KINDS)) or []
    if request.kind not in KINDS or request.kind not in allowed_kinds:
        return Decision("refuse", f"Dieser Zahlungsweg ist nicht freigegeben ({request.kind}).")
    if not isinstance(request.amount_eur, Decimal) or request.amount_eur <= 0:
        return Decision("refuse", "Ungültiger Betrag.")
    if not str(request.purpose or "").strip():
        return Decision("refuse", "Jede Zahlung braucht einen Zweck (Zieldatei 4.6).")
    lim = limits(settings)
    if request.amount_eur > lim["per_payment_eur"]:
        return Decision("refuse", f"Mehr als die Grenze je Zahlung ({lim['per_payment_eur']} €) — anheben im Panel Wallet.")
    if spent_today + request.amount_eur > lim["per_day_eur"]:
        return Decision("refuse", f"Das Tageslimit ({lim['per_day_eur']} €) wäre überschritten.")
    if spent_month + request.amount_eur > lim["per_month_eur"]:
        return Decision("refuse", f"Das Monatslimit ({lim['per_month_eur']} €) wäre überschritten.")
    if (request.goal_id and budget_left is not None and request.amount_eur <= budget_left
            and allowlisted(settings, request.recipient)):
        return Decision("pay", f"Aus dem Budget des Ziels (noch {budget_left} €), Empfänger freigegeben.")
    if request.goal_id and budget_left is not None and request.amount_eur > budget_left:
        return Decision("ask", f"Das Budget des Ziels reicht nicht (noch {budget_left} €) — ich frage nach.")
    return Decision("ask", "Ich frage vor der Zahlung nach.")
