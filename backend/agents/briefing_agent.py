"""
BriefingAgent — Platzhalter fuer Phase 3 (Daily Briefing 07:00, ElevenLabs + Telegram + Panel).
Der Orchestrator routet bereits korrekt hierher. Phase 2 liefert nur eine
Kontext-basierte Kurzantwort ohne Gmail/Kalender-Daten (die kommen in Phase 3).
"""
from backend.services.logger import get_logger

logger = get_logger("briefing_agent")


class BriefingAgent:
    def __init__(self, llm, memory):
        self.llm = llm
        self.memory = memory

    def handle(self, user_text: str) -> dict:
        logger.info(f"BriefingAgent aufgerufen: {user_text!r}")
        context = self.memory.get_context()
        system_prompt = (
            "Du bist Trinity. Der Nutzer moechte ein kurzes Briefing. Dir fehlen "
            "noch E-Mail- und Kalenderdaten (kommen in Phase 3) — sag das ehrlich "
            "und gib stattdessen basierend auf dem folgenden Kontext eine kurze, "
            "hilfreiche Einordnung (max. 3 Saetze, Deutsch):\n\n" + context
        )
        text = self.llm.ask(user_text, system=system_prompt, max_tokens=250)
        return {
            "response": text,
            "panel": {
                "title": "Daily Briefing (Vorschau)",
                "fields": [
                    ("Status", "Basis-Version — ohne Gmail/Kalender"),
                    ("Voll automatisch ab", "Phase 3, taeglich 07:00 Uhr"),
                ],
            },
        }
