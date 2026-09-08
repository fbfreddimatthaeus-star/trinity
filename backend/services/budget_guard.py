"""
Budget-Guard: verhindert, dass Claude-Eskalationen ein Tagesbudget sprengen.

Bei 80% Tagesbudget -> Warnung (Telegram, falls konfiguriert + verfügbar).
Bei 100% -> keine weitere Claude-Eskalation heute, ModelRouter bleibt lokal.
Kein Absturz falls Telegram nicht konfiguriert ist (Regel 4).
Optimiert die is_prime-Funktion für bessere Effizienz.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from backend.services import token_log
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.budget_guard")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
STATE_PATH = PROJECT_ROOT / "logs" / "budget_state.json"


class BudgetGuard:
    def __init__(self, settings: dict, telegram_service=None):
        self.daily_limit = cfg_get(settings, "budget.daily_limit_usd", 2.0)
        self.warn_threshold_pct = cfg_get(settings, "budget.warn_threshold_pct", 80)
        self.telegram = telegram_service
        self._warned_today = False
        self._lock = threading.Lock()
        # Für ProactiveAgent: True zwischen "gerade gewarnt" und "im nächsten
        # Turn erwähnt" (siehe CLAUDE.md "Budget-Warnung ausgelöst → erwähnt
        # es beim nächsten Turn"). ProactiveAgent liest+konsumiert das.
        self.pending_voice_notice = False

    def spent_today(self) -> float:
        return token_log.today_cost_usd()

    def spent_pct(self) -> float:
        if self.daily_limit <= 0:
            return 0.0
        return (self.spent_today() / self.daily_limit) * 100

    def claude_allowed(self) -> bool:
        """True solange das Tagesbudget noch nicht voll ausgeschöpft ist."""
        return self.spent_pct() < 100

    def check_and_warn(self) -> None:
        with self._lock:
            pct = self.spent_pct()
            if pct >= self.warn_threshold_pct and not self._warned_today:
                self._warned_today = True
                self.pending_voice_notice = True
                msg = (
                    f"Budget-Warnung: {pct:.0f}% des Tagesbudgets "
                    f"(${self.daily_limit:.2f}) verbraucht."
                )
                logger.warning(msg)
                if self.telegram is not None:
                    try:
                        self.telegram.send_message_sync(msg)
                    except Exception as exc:  # noqa: BLE001 — Telegram darf nie crashen
                        logger.warning("Telegram-Warnung fehlgeschlagen: %s", exc)
            if pct < self.warn_threshold_pct:
                # Neuer Tag / Budget wieder frei -> Warnflag zurücksetzen
                self._warned_today = False
