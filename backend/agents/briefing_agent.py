"""
BriefingAgent — taegliches Briefing (07:00, Phase 3) und On-Demand-Kurzbriefing.
Kombiniert Obsidian-Kontext + (falls verfuegbar) Gmail-Uebersicht.
Der eigentliche Multi-Channel-Versand (ElevenLabs + Telegram + Panel) passiert
in TrinityCore.run_daily_briefing() — dieser Agent liefert nur den Inhalt.
"""
from typing import Optional

from backend.services.logger import get_logger

logger = get_logger("briefing_agent")


class BriefingAgent:
    def __init__(self, llm, memory, gmail=None):
        self.llm = llm
        self.memory = memory
        self.gmail = gmail

    def _email_summary(self) -> str:
        if not self.gmail or not self.gmail.is_configured or not self.gmail.is_authenticated:
            return "(Gmail noch nicht angebunden)"
        try:
            messages = self.gmail.list_recent_messages(max_results=5)
        except Exception as e:
            logger.error(f"Konnte E-Mail-Uebersicht fuer Briefing nicht laden: {e}")
            return "(E-Mail-Abruf fehlgeschlagen)"
        if not messages:
            return "Keine neuen E-Mails."
        return "\n".join(f"- {m['sender']}: {m['subject']}" for m in messages)

    def generate(self, user_text: Optional[str] = None) -> dict:
        context = self.memory.get_context()
        email_summary = self._email_summary()
        system_prompt = (
            "Du bist Trinity und gibst ein kurzes Morgen-Briefing (max. 4 Saetze, Deutsch, "
            "gesprochen wirkend, keine Aufzaehlungszeichen). Nutze diesen Kontext:\n\n"
            f"{context}\n\nAktuelle E-Mail-Uebersicht:\n{email_summary}"
        )
        prompt = user_text or "Gib mir mein Briefing fuer heute."
        text = self.llm.ask(prompt, system=system_prompt, max_tokens=300)
        return {
            "response": text,
            "panel": {
                "title": "Daily Briefing",
                "fields": [
                    ("E-Mails", email_summary.splitlines()[0] if email_summary else "—"),
                    ("Kanaele", "Sprache + Telegram + Panel"),
                ],
            },
        }

    def handle(self, user_text: str) -> dict:
        logger.info(f"BriefingAgent (on-demand) aufgerufen: {user_text!r}")
        return self.generate(user_text)
