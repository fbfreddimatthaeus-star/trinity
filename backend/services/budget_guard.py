"""
BudgetGuard — Tages-Kostenlimit fuer Claude-Aufrufe (MVP-Plan Abschnitt 4.1/7).
Bei warn_at_percent (Standard 80%) des Tagesbudgets: einmalige Telegram-Warnung.
Bei 100%: ModelRouter darf fuer den Rest des Tages nicht mehr an Claude
eskalieren (lokal bleibt weiter uneingeschraenkt nutzbar). Zustand (wer wurde
wann gewarnt) wird persistiert, damit ein Backend-Neustart nicht erneut warnt.
"""
import json
from datetime import date, datetime
from pathlib import Path

from . import token_log
from .config import load_settings, get_root_dir
from .logger import get_logger
from .graph_state_service import log_event

logger = get_logger("budget_guard")

STATE_PATH = get_root_dir() / "logs" / "budget_state.json"


class BudgetGuard:
    def __init__(self, telegram=None, proactive=None, notify=None):
        settings = load_settings()
        cfg = settings.get("budget", {})
        self._max_daily_eur = cfg.get("max_daily_cost_eur", 1.5)
        self._warn_pct = cfg.get("warn_at_percent", 80)
        self.telegram = telegram
        # Punkt 4D: Budget-Warnung soll Trinity auch beim naechsten Sprach-Turn
        # kurz erwaehnen, nicht nur per Telegram. Optional (None = nur Telegram
        # wie bisher, kein Verhaltensunterschied ohne ProactiveAgentService).
        self.proactive = proactive
        # Trinity Interface Redesign Phase 5: optionaler In-App-Toast-Kanal
        # (TrinityCore.notify) zusaetzlich zu Telegram/proactive — die einzige
        # Stelle im Backend, die 'warning'/'critical' statt nur 'info' ausloest
        # (siehe _send_warning()). None = kein Verhaltensunterschied.
        self.notify = notify

    @property
    def max_daily_eur(self) -> float:
        """Fuer graph_state_service.py (Builder-Modus) — Budget-Node zeigt
        Ausgabe/Limit an, ohne auf _max_daily_eur direkt zugreifen zu muessen."""
        return self._max_daily_eur

    @staticmethod
    def _midnight_today_timestamp() -> float:
        today = date.today()
        return datetime(today.year, today.month, today.day).timestamp()

    def today_spend_eur(self) -> float:
        entries = token_log.read_since(self._midnight_today_timestamp())
        return sum(
            e.get("cost_eur", 0.0) for e in entries
            if e.get("provider", "claude") == "claude"
        )

    @staticmethod
    def _load_state() -> dict:
        if not STATE_PATH.exists():
            return {}
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, ValueError):
            return {}

    @staticmethod
    def _save_state(state: dict):
        try:
            STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
            STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            logger.warning(f"Konnte Budget-Status nicht speichern: {e}")

    def check_claude_allowed(self) -> bool:
        """Wird vom ModelRouter vor jeder Claude-Eskalation aufgerufen.
        Gibt False zurueck wenn das Tagesbudget bereits ausgeschoepft ist."""
        if self._max_daily_eur <= 0:
            return True  # kein Limit konfiguriert

        spend = self.today_spend_eur()
        pct = spend / self._max_daily_eur * 100
        today_str = date.today().isoformat()
        state = self._load_state()

        if pct >= 100:
            if state.get("last_full_stop_date") != today_str:
                logger.warning(
                    f"Tagesbudget erreicht ({spend:.2f}€ / {self._max_daily_eur:.2f}€) "
                    "— Claude-Eskalation ist fuer den Rest des Tages gesperrt."
                )
                self._send_warning(
                    f"Tagesbudget erreicht ({spend:.2f} € von {self._max_daily_eur:.2f} €). "
                    "Claude ist fuer heute gesperrt, ich antworte nur noch lokal.",
                    level="critical",
                )
                log_event("budget_guard", f"Tagesbudget erreicht ({spend:.2f}€/{self._max_daily_eur:.2f}€)")
                state["last_full_stop_date"] = today_str
                self._save_state(state)
            return False

        if pct >= self._warn_pct and state.get("last_warned_date") != today_str:
            logger.warning(f"Tagesbudget zu {pct:.0f}% ausgeschoepft ({spend:.2f}€ / {self._max_daily_eur:.2f}€).")
            self._send_warning(
                f"Tagesbudget zu {pct:.0f}% ausgeschoepft ({spend:.2f} € von {self._max_daily_eur:.2f} €).",
                level="warning",
            )
            log_event("budget_guard", f"{pct:.0f}% des Tagesbudgets ausgeschoepft")
            state["last_warned_date"] = today_str
            self._save_state(state)

        return True

    def _send_warning(self, text: str, level: str = "warning"):
        if self.telegram and self.telegram.configured and self.telegram.chat_id:
            self.telegram.send_message(f"Budget-Warnung: {text}")
        if self.proactive:
            self.proactive.note_budget_warning(text)
        # Trinity Interface Redesign Phase 5: einzige Stelle im Backend, die
        # einen In-App-Toast mit 'warning'/'critical' statt 'info' ausloest —
        # ein echter, testbarer Trigger fuer die beiden dringenden Stufen statt
        # sie nur ueber synthetische Testnachrichten zu erreichen.
        if self.notify:
            self.notify("Budget-Warnung", text, level=level)


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.budget_guard
    guard = BudgetGuard(telegram=None)
    print(f"Heutige Claude-Kosten: {guard.today_spend_eur():.4f} €")
    print(f"Claude erlaubt: {guard.check_claude_allowed()}")
