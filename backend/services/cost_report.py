"""
CostReportService — woechentlicher Kosten-/Ersparnis-Report per Telegram.

Liest logs/tokens.json (geschrieben von LLMService + LocalLLMService, siehe
token_log.py), vergleicht lokal vs. Claude gelaufene Tokens der letzten 7 Tage
und schaetzt, was die lokalen Calls bei Claude gekostet haetten (= Ersparnis).
Laeuft freitags via APScheduler, siehe register_weekly_job() / main.py.
"""
from datetime import datetime, timedelta
from typing import Optional

from . import token_log
from .config import load_settings
from .logger import get_logger
from .llm_service import DEFAULT_PRICE_INPUT_PER_MILLION, DEFAULT_PRICE_OUTPUT_PER_MILLION

logger = get_logger("cost_report")

SECONDS_PER_WEEK = 7 * 24 * 3600


class CostReportService:
    def __init__(self, telegram=None, notify=None):
        settings = load_settings()
        cfg = settings.get("cost_report", {})
        self._enabled = cfg.get("enabled", True)
        self._day_of_week = cfg.get("day_of_week", "fri")
        self._time = cfg.get("time", "18:00")
        self.notify = notify  # optionaler Callback(title, body) fuer Windows-Toast
        pricing = cfg.get("pricing_eur_per_million", {})
        self._price_input = pricing.get("claude_input", DEFAULT_PRICE_INPUT_PER_MILLION)
        self._price_output = pricing.get("claude_output", DEFAULT_PRICE_OUTPUT_PER_MILLION)
        self.telegram = telegram

    @property
    def enabled(self) -> bool:
        return self._enabled

    def _hypothetical_claude_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Was haetten diese (lokal gelaufenen) Tokens bei Claude gekostet?"""
        return (
            input_tokens / 1_000_000 * self._price_input
            + output_tokens / 1_000_000 * self._price_output
        )

    def build_report(self, since_days: int = 7) -> dict:
        """Berechnet die Statistik. Rueckgabe auch fuer Panel/Tests nutzbar,
        unabhaengig vom Telegram-Versand."""
        cutoff = datetime.now().timestamp() - since_days * 24 * 3600
        entries = token_log.read_since(cutoff)

        local_in = local_out = claude_in = claude_out = 0
        claude_cost_real = 0.0
        for e in entries:
            # Alte Eintraege (vor der provider-Umstellung) waren ausschliesslich
            # Claude-Calls -> Fallback auf "claude" wenn das Feld fehlt.
            provider = e.get("provider", "claude")
            if provider == "local":
                local_in += e.get("input_tokens", 0)
                local_out += e.get("output_tokens", 0)
            else:
                claude_in += e.get("input_tokens", 0)
                claude_out += e.get("output_tokens", 0)
                claude_cost_real += e.get("cost_eur", 0.0)

        saved_eur = self._hypothetical_claude_cost(local_in, local_out)
        total_calls_local = sum(1 for e in entries if e.get("provider", "claude") == "local")
        total_calls_claude = sum(1 for e in entries if e.get("provider", "claude") != "local")
        total_calls = total_calls_local + total_calls_claude
        local_share_pct = (total_calls_local / total_calls * 100) if total_calls else 0.0

        return {
            "since_days": since_days,
            "local_tokens": local_in + local_out,
            "claude_tokens": claude_in + claude_out,
            "local_calls": total_calls_local,
            "claude_calls": total_calls_claude,
            "local_share_pct": local_share_pct,
            "claude_cost_real_eur": claude_cost_real,
            "saved_eur": saved_eur,
        }

    @staticmethod
    def _fmt_int(n: int) -> str:
        """Tausendertrennung im deutschen Format (Punkt statt Komma)."""
        return f"{n:,}".replace(",", ".")

    def format_message(self, report: dict) -> str:
        return (
            f"Wochenreport ({report['since_days']} Tage)\n\n"
            f"Lokal beantwortet: {report['local_calls']} Anfragen "
            f"({self._fmt_int(report['local_tokens'])} Tokens)\n"
            f"Über Claude: {report['claude_calls']} Anfragen "
            f"({self._fmt_int(report['claude_tokens'])} Tokens)\n"
            f"Anteil lokal: {report['local_share_pct']:.0f}%\n\n"
            f"Tatsächliche Claude-Kosten: {report['claude_cost_real_eur']:.2f} €\n"
            f"Geschätzt gespart durch lokales Routing: {report['saved_eur']:.2f} €\n"
            f"(Schätzung: was die lokal beantworteten Anfragen bei Claude gekostet hätten)"
        )

    def send_weekly_report(self):
        """Wird vom APScheduler-Job (freitags) aufgerufen."""
        if not self._enabled:
            return
        report = self.build_report(since_days=7)
        message = self.format_message(report)
        logger.info(f"Wochenreport: {message}")

        if self.telegram and self.telegram.configured and self.telegram.chat_id:
            self.telegram.send_message(message)
        else:
            logger.info("Telegram nicht konfiguriert/keine Chat-ID — Report nur geloggt, nicht versendet.")

        if self.notify:
            self.notify(
                "Wochenreport",
                f"{report['local_share_pct']:.0f}% lokal beantwortet, "
                f"{report['saved_eur']:.2f} € gespart.",
                level="info",
            )

    def register_weekly_job(self, scheduler):
        if not self._enabled:
            logger.info("Kosten-Report deaktiviert (cost_report.enabled=false).")
            return
        hour, minute = (int(p) for p in self._time.split(":"))
        scheduler.add_job(
            self.send_weekly_report, "cron",
            day_of_week=self._day_of_week, hour=hour, minute=minute,
            id="weekly_cost_report", replace_existing=True,
        )
        logger.info(f"Woechentlicher Kosten-Report registriert: {self._day_of_week} {self._time} Uhr.")


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.cost_report
    svc = CostReportService(telegram=None)
    report = svc.build_report(since_days=7)
    print(report)
    print()
    print(svc.format_message(report))
