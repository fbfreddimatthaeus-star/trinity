"""Zahlungen (Zieldatei 4.6, Regel ④; Nutzer-Entscheidung 2026-11-10): Wunsch -> Regeln -> Rückfrage oder Ziel-Budget
-> ausführen -> melden.

  - Ein Wunsch kommt von einer Aufgabe (Recherche trifft auf „402“, Chat-Befehl „Zahle …“, Ziel). Er nennt Zweck,
    Betrag, Empfänger und Weg; ob er bezahlt wird, entscheidet wallet_policy.decide(), nie ein Modell.
  - „Fragen“: Telegram-Knöpfe und ein Hinweis mit Knöpfen im HUD. Ohne Antwort bis zum Ablauf: nicht gezahlt.
  - „Budget“: nur, wenn der Nutzer dem Ziel ausdrücklich ein Budget gegeben hat (Panel Goals oder bestätigtes Angebot).
  - Jede ausgeführte Zahlung meldet Trinity sofort (Telegram und HUD) und bucht sie (Ledger + Vault).

Die eigentliche Ausführung je Weg (x402, Überweisung, Karte) hängt sich über `executors` an (Schritt 4/6). Diese Datei
ändert die Selbstentwicklung nie (SELF_DEV_PROTECTED_PATHS).
"""
from __future__ import annotations

import logging
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Callable

from backend.services import policy_engine, self_optimize, wallet, wallet_policy
from backend.services.config import get as cfg_get, update_settings

logger = logging.getLogger("trinity.payments")

MAX_BUDGET_EUR = wallet_policy.MAX_LIMIT_EUR
# „… du darfst dafür bis 10 € ausgeben“, „Budget 25 Euro“, „maximal 5 € zahlen“
_BUDGET_RE = re.compile(
    r"[,;.]?\s*(?:und\s+)?(?:du\s+darfst\s+(?:dafür|dafuer|hierfür)?\s*|mit\s+einem\s+)?(?:budget(?:\s+von)?|bis(?:\s+zu)?|"
    r"maximal|höchstens|hoechstens)\s+(\d{1,5}(?:[.,]\d{1,2})?)\s*(?:€|euro\b|eur\b)(?:\s+(?:selbst\s+)?(?:ausgeben|zahlen|"
    r"bezahlen))?", re.IGNORECASE)


def parse_budget(text: str) -> tuple[Decimal | None, str]:
    """(Betrag in €, Text ohne die Budget-Angabe) — nur, wenn im Satz auch vom Ausgeben/Zahlen/Budget die Rede ist."""
    if not isinstance(text, str) or not re.search(r"(?i)ausgeben|zahlen|budget", text):
        return None, text
    match = _BUDGET_RE.search(text)
    if not match:
        return None, text
    try:
        amount = Decimal(match.group(1).replace(",", "."))
    except InvalidOperation:
        return None, text
    rest = (text[:match.start()] + text[match.end():]).strip(" ,;.")
    return (amount if Decimal(0) < amount <= MAX_BUDGET_EUR else None), rest


def amount_text(entry: dict) -> str:
    """„0.10 USDC (≈ 0.09 €)“ bzw. bei der Karte „12.50 € per Karte“."""
    if entry.get("kind") == "card":
        return f"{entry.get('amount_eur')} € per Karte"
    return f"{entry.get('amount_usdc')} USDC (≈ {entry.get('amount_eur')} €)"


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Payments:
    def __init__(self, settings: dict, telegram=None, broadcast: Callable[[dict], None] | None = None,
                 notice: Callable[..., bool] | None = None, clear_notice: Callable[[str], bool] | None = None,
                 executors: dict[str, Callable[[dict, dict], dict]] | None = None):
        self.settings = settings                  # dasselbe Dict wie TrinityCore: Grenzen und Budgets gelten sofort
        self.telegram = telegram
        self.broadcast = broadcast or (lambda _m: None)
        self.notice = notice or (lambda *_a, **_k: False)
        self.clear_notice = clear_notice or (lambda _c: False)
        self.executors = dict(executors or {})
        self._details: dict[str, dict] = {}       # je Zahlung: Daten für den Weg und Rückruf an die Aufgabe (nur im Speicher)
        self._offers: dict[str, dict] = {}        # Budget-Angebote aus dem Chat, die der Nutzer noch bestätigen muss
        self._lock = threading.RLock()

    # --- Budgets ------------------------------------------------------------------------------------------------------
    def budgets(self) -> dict:
        value = cfg_get(self.settings, "wallet.budgets", {}) or {}
        return value if isinstance(value, dict) else {}

    def budget_left(self, goal_id: str | None) -> Decimal | None:
        entry = self.budgets().get(goal_id) if goal_id else None
        if not isinstance(entry, dict):
            return None
        try:
            total = Decimal(str(entry.get("eur", "0")))
        except InvalidOperation:
            return None
        used = Decimal(0)
        for row in wallet.ledger():
            if row.get("goal_id") == goal_id and row.get("decided_by") == "budget" and row.get("status") in wallet.COUNTED:
                try:
                    used += Decimal(str(row.get("amount_eur", "0")))
                except InvalidOperation:
                    continue
        return max(Decimal(0), total - used)

    def set_budget(self, goal_id: str, eur, title: str = "", source: str = "hud") -> tuple[bool, str]:
        """Nur aus einer ausdrücklichen Handlung des Nutzers (Panel Goals, bestätigtes Angebot) — Regel ④."""
        try:
            amount = Decimal(str(eur).replace(",", "."))
        except InvalidOperation:
            return False, "Ungültiger Betrag."
        if not isinstance(goal_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", goal_id):
            return False, "Unbekanntes Ziel."
        if not Decimal(0) <= amount <= MAX_BUDGET_EUR:
            return False, f"Das Budget muss zwischen 0 und {MAX_BUDGET_EUR} € liegen."
        budgets = dict(self.budgets())
        if amount == 0:
            budgets.pop(goal_id, None)
            message = "Budget entfernt — für dieses Ziel frage ich wieder vor jeder Zahlung."
        else:
            budgets[goal_id] = {"eur": str(amount), "title": str(title)[:120], "set_at": _now().isoformat(), "by": source}
            message = (f"Budget {amount} € für „{title or goal_id}“ gesetzt. Daraus zahle ich ohne Rückfrage, nur an "
                       "freigegebene Empfänger und innerhalb deiner Grenzen, und melde jede Zahlung sofort.")
        if not update_settings({"wallet": {"budgets": budgets}}):
            return False, "Konnte das Budget nicht speichern."
        self.settings.setdefault("wallet", {})["budgets"] = budgets
        self_optimize.log_event("wallet_budget", goal=goal_id, eur=str(amount), source=source)
        return True, message

    def offer_budget(self, goal_id: str, eur: Decimal, title: str) -> str:
        """Aus dem Chat erkannt („du darfst dafür bis 10 € ausgeben“): erst die Bestätigung per Knopf setzt es."""
        offer_id = f"b-{uuid.uuid4().hex[:8]}"
        with self._lock:
            self._offers[offer_id] = {"goal_id": goal_id, "eur": str(eur), "title": title}
        text = f"Budget {eur} € für das Ziel „{title}“ freigeben? Daraus dürfte ich ohne Rückfrage zahlen."
        self._ask_both(f"budget-{offer_id}", text, "budget_decide", offer_id,
                       [("✅ Budget freigeben", f"budget:approve:{offer_id}"), ("❌ Nein", f"budget:reject:{offer_id}")])
        return offer_id

    def decide_budget(self, offer_id: str, approve: bool, source: str) -> str:
        with self._lock:
            offer = self._offers.pop(offer_id, None)
        self.clear_notice(f"budget-{offer_id}")
        if offer is None:
            return "Dieses Budget-Angebot ist nicht mehr offen."
        if not approve:
            return "Kein Budget gesetzt — ich frage vor jeder Zahlung für dieses Ziel."
        return self.set_budget(offer["goal_id"], offer["eur"], offer["title"], source=source)[1]

    # --- Zahlungswunsch ---------------------------------------------------------------------------------------------
    def request(self, *, purpose: str, amount_usdc=None, recipient: str, kind: str, goal_id: str | None = None,
                details: dict | None = None, amount_eur=None) -> dict:
        """Gibt die Buchung zurück (status paid | pending | refused | failed). Nie eine Exception.
        Krypto in USDC (`amount_usdc`), die Karte in Euro (`amount_eur`, Plan-Schritt 6)."""
        try:
            amount = Decimal(str(amount_usdc)) if amount_eur is None else Decimal(0)
            eur = (Decimal(str(amount_eur)).quantize(Decimal("0.01")) if amount_eur is not None
                   else wallet.usdc_to_eur(amount, wallet.usd_per_eur()))
        except InvalidOperation:
            amount, eur = Decimal(0), Decimal(0)
        timeout = int(cfg_get(self.settings, "wallet.approval_timeout_min", 30) or 30)
        # Sicherheitsprüfung 2026-11-10 (TOCTOU): Prüfen und Buchen in EINEM Schritt — zwei gleichzeitige Wünsche
        # könnten sonst beide die Grenzen sehen, bevor einer gebucht ist. „approved“ zählt sofort als ausgegeben.
        with self._lock:
            today, month = wallet.spent_eur()
            decision = wallet_policy.decide(self.settings, wallet_policy.Request(eur, kind, str(recipient or ""),
                                                                                 str(purpose or ""), goal_id),
                                            today, month, self.budget_left(goal_id))
            entry = wallet.record({
                "kind": kind, "purpose": str(purpose or "")[:300], "recipient": str(recipient or "")[:200],
                "amount_usdc": str(amount) if amount_eur is None else "", "amount_eur": str(eur), "goal_id": goal_id, "reason": decision.reason,
                "status": {"pay": "approved", "ask": "pending", "refuse": "refused"}[decision.action],
                "decided_by": "budget" if decision.action == "pay" else None,
                "expires_at": (_now() + timedelta(minutes=max(1, timeout))).isoformat() if decision.action == "ask" else None,
            })
            self._details[entry["id"]] = dict(details or {})
        self_optimize.log_event("wallet_request", id=entry["id"], kind=kind, eur=str(eur), action=decision.action)
        # ADR 0003: nur ins Audit-Protokoll — die Entscheidung bleibt die der Wallet-Regeln
        policy_engine.record(policy_engine.PolicyRequest("personal", "trinity", "external", "payment.request",
                                                         str(recipient or ""), provider=kind, task_id=entry["id"],
                                                         purpose=str(purpose or "")),
                             policy_engine.from_wallet(decision))
        if decision.action == "refuse":
            self._tell(f"Nicht gezahlt ({amount_text(entry)} für „{entry['purpose']}“): {decision.reason}",
                       level="warning", code=f"payment-{entry['id']}")
            self._finish_task(entry, None)
            return entry
        if decision.action == "ask":
            self._ask_both(f"payment-{entry['id']}", self._ask_text(entry), "payment_decide", entry["id"],
                           [("✅ Zahlen", f"pay:approve:{entry['id']}"), ("❌ Nicht zahlen", f"pay:reject:{entry['id']}")])
            return entry
        return self._execute(entry, "budget")

    def prepare_purchase(self, *, url: str, amount_eur, purpose: str, recipient: str, reason: str) -> dict:
        """Plan-Schritt 6: ohne Karte, ohne Freigabe des Shops oder bei ausgeschalteter Kartenzahlung bereitet Trinity den
        Kauf nur vor — der Nutzer bezahlt selbst. Zählt nicht als ausgegeben."""
        entry = wallet.record({"kind": "card", "purpose": str(purpose)[:300], "recipient": str(recipient)[:200],
                               "amount_usdc": "", "amount_eur": str(amount_eur), "status": "prepared",
                               "reason": reason, "url": str(url)[:500]})
        self._tell(f"Kauf vorbereitet ({reason}): {amount_text(entry)} für „{entry['purpose']}“ — bitte selbst bezahlen: "
                   f"{entry['url']}", level="info", code=f"payment-{entry['id']}")
        return entry

    def decide(self, payment_id: str, approve: bool, source: str) -> str:
        """Antwort des Nutzers (HUD oder Telegram). Idempotent: wirkt nur auf eine noch offene Rückfrage."""
        with self._lock:
            entry = next((r for r in wallet.ledger() if r.get("id") == payment_id), None)
            if entry is None or entry.get("status") != "pending":
                return "Diese Zahlung ist nicht mehr offen."
            self.clear_notice(f"payment-{payment_id}")
            if self._expired(entry):
                wallet.record({**entry, "status": "expired"})
                self._finish_task(entry, None)
                return "Die Rückfrage war abgelaufen — nicht gezahlt."
            if not approve:
                wallet.record({**entry, "status": "rejected", "decided_by": source})
                self._finish_task(entry, None)
                return f"Nicht gezahlt: „{entry['purpose']}“."
            # Grenzen gelten auch nach der Rückfrage (seit dem Wunsch kann schon anderes bezahlt worden sein)
            today, month = wallet.spent_eur()
            check = wallet_policy.decide(self.settings, wallet_policy.Request(
                Decimal(entry["amount_eur"]), entry["kind"], entry["recipient"], entry["purpose"], None), today, month, None)
            if check.action == "refuse":
                wallet.record({**entry, "status": "refused", "reason": check.reason})
                self._finish_task(entry, None)
                return f"Nicht gezahlt: {check.reason}"
            entry = wallet.record({**entry, "status": "approved", "decided_by": source})
        return self._execute(entry, source)["message"]

    def recover_on_start(self) -> int:
        """Nach einem Neustart fehlen die Daten offener Wünsche (nur im Speicher) — sie verfallen, nichts wird ohne sie
        bezahlt. „sending“ bleibt stehen und zählt weiter als ausgegeben: ob die Zahlung durchging, zeigt der Explorer."""
        count = 0
        for entry in wallet.ledger():
            if entry.get("status") in ("pending", "approved"):
                wallet.record({**entry, "status": "expired", "reason": "Trinity wurde neu gestartet"})
                count += 1
            elif entry.get("status") == "sending" and not entry.get("reason", "").startswith("Neustart"):
                wallet.record({**entry, "reason": "Neustart beim Senden — ob es durchging, zeigt der Explorer"})
        return count

    def expire_stale(self) -> int:
        count = 0
        for entry in wallet.ledger():
            if entry.get("status") == "pending" and self._expired(entry):
                with self._lock:
                    wallet.record({**entry, "status": "expired"})
                    self.clear_notice(f"payment-{entry['id']}")
                self._tell(f"Keine Antwort — nicht gezahlt: „{entry.get('purpose')}“ ({amount_text(entry)}).",
                           level="info", code=f"payment-expired-{entry['id']}")
                self._finish_task(entry, None)
                count += 1
        return count

    # --- Ausführen und melden ---------------------------------------------------------------------------------------
    def _execute(self, entry: dict, by: str) -> dict:
        executor = self.executors.get(entry.get("kind"))
        if executor is None:
            entry = wallet.record({**entry, "status": "failed", "reason": "Dieser Zahlungsweg ist noch nicht eingebaut."})
            self._tell(f"Nicht gezahlt: der Weg „{entry['kind']}“ ist noch nicht eingebaut.", level="warning",
                       code=f"payment-{entry['id']}")
            self._finish_task(entry, None)
            return {**entry, "message": "Dieser Zahlungsweg ist noch nicht eingebaut."}
        entry = wallet.record({**entry, "status": "sending", "decided_by": entry.get("decided_by") or by})
        with self._lock:
            details = self._details.get(entry["id"], {})
        try:
            result = executor(entry, details) or {}
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein Fehler beim Senden darf nichts anderes kippen
            logger.warning("Zahlung %s fehlgeschlagen: %s", entry["id"], type(exc).__name__)
            result = {"ok": False, "error": "Senden fehlgeschlagen"}
        if result.get("pending"):
            # gesendet, aber noch nicht bestätigt: zählt weiter als ausgegeben, nie als „fehlgeschlagen“
            entry = wallet.record({**entry, "status": "sending", "tx": result.get("tx"),
                                   "reason": str(result.get("error") or "")[:300]})
            message = f"Gesendet, noch nicht bestätigt: {entry['reason']}"
            self._tell(message, level="warning", code=f"payment-{entry['id']}")
            self._finish_task(entry, None)
            return {**entry, "message": message}
        if result.get("ok"):
            entry = wallet.record({**entry, "status": "paid", "tx": result.get("tx")})
            how = "aus dem Budget des Ziels" if entry.get("decided_by") == "budget" else "nach deiner Freigabe"
            message = (f"Bezahlt {how}: {amount_text(entry)} an {entry['recipient']} "
                       f"für „{entry['purpose']}“.")
            self._tell(message, level="ok", code=f"payment-done-{entry['id']}")
        else:
            entry = wallet.record({**entry, "status": "failed", "reason": str(result.get("error") or "unbekannt")[:200]})
            message = f"Zahlung fehlgeschlagen ({entry['reason']}) — es ist nichts abgebucht worden."
            self._tell(message, level="warning", code=f"payment-{entry['id']}")
        wallet.vault_note(self.settings, entry)
        self._finish_task(entry, result if result.get("ok") else None)
        return {**entry, "message": message}

    def _finish_task(self, entry: dict, result: dict | None) -> None:
        """Rückruf an die Aufgabe, die die Zahlung wollte (z. B. Recherche holt nach dem Bezahlen die Antwort ab)."""
        with self._lock:
            details = self._details.pop(entry["id"], {})
        callback = details.get("on_done")
        if callable(callback):
            try:
                callback(entry, result)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Rückruf nach Zahlung %s fehlgeschlagen: %s", entry["id"], exc)

    @staticmethod
    def _expired(entry: dict) -> bool:
        try:
            return _now() >= datetime.fromisoformat(str(entry.get("expires_at")))
        except ValueError:
            return True

    @staticmethod
    def _ask_text(entry: dict) -> str:
        goal = f" (Ziel {entry['goal_id']})" if entry.get("goal_id") else ""
        return (f"Zahlung freigeben? {amount_text(entry)} an {entry['recipient']} für "
                f"„{entry['purpose']}“{goal}. Ohne Antwort zahle ich nicht.")

    def _ask_both(self, code: str, text: str, hud_type: str, item_id: str, buttons: list[tuple[str, str]]) -> None:
        choices = [{"label": "Ja", "type": hud_type, "id": item_id, "approve": True},
                   {"label": "Nein", "type": hud_type, "id": item_id, "approve": False}]
        self.notice(code, text, level="warning", sticky=True, min_interval=0, choices=choices)
        if self.telegram is not None:
            try:
                self.telegram.send_inline_buttons(text, buttons)
            except Exception as exc:  # noqa: BLE001 — Regel 4: dann eben nur im HUD
                logger.warning("Rückfrage per Telegram nicht gesendet: %s", exc)

    def _tell(self, text: str, level: str, code: str) -> None:
        self.notice(code, text, level=level, min_interval=0)
        if self.telegram is not None:
            try:
                self.telegram.send_message_sync(text)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Meldung per Telegram nicht gesendet: %s", exc)

    # --- Telegram -------------------------------------------------------------------------------------------------
    def handle_telegram_update(self, update: dict) -> bool:
        """True, wenn das Update eine Zahlungs- oder Budget-Antwort war. Nur aus dem eigenen Chat (kein Fremder)."""
        callback = update.get("callback_query") if isinstance(update, dict) else None
        if not callback:
            return False
        match = re.match(r"^(pay|budget):(approve|reject):((?:pay|b)-[0-9a-f]{8,10})$", str(callback.get("data", "")))
        if not match:
            return False
        chat_id = str(((callback.get("message") or {}).get("chat") or {}).get("id", ""))
        own_chat = str(getattr(self.telegram, "chat_id", "") or "")
        if not own_chat or chat_id != own_chat:
            logger.warning("Zahlungs-Antwort aus fremdem Chat ignoriert")
            return True
        kind, action, item_id = match.groups()
        if kind == "pay":
            message = self.decide(item_id, action == "approve", "telegram")
        else:
            message = self.decide_budget(item_id, action == "approve", "telegram")
        try:
            self.telegram.answer_callback_query(str(callback.get("id", "")), message[:180])
            message_id = (callback.get("message") or {}).get("message_id")
            if message_id:
                self.telegram.clear_approval_buttons(str(message_id))
        except Exception:  # noqa: BLE001
            pass
        self.broadcast({"type": "message", "role": "trinity", "text": message})
        return True
