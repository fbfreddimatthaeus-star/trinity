"""
EmailAgent — Platzhalter fuer Phase 3 (Gmail OAuth + E-Mail-Agent).
Der Orchestrator routet bereits korrekt hierher; die eigentliche Gmail-Anbindung
(lesen, kategorisieren, Entwuerfe erstellen) folgt in Phase 3.
Architektur-Regel 6: Keine E-Mail wird ohne explizite Bestaetigung gesendet.
"""
from backend.services.logger import get_logger

logger = get_logger("email_agent")


class EmailAgent:
    def handle(self, user_text: str) -> dict:
        logger.info(f"EmailAgent aufgerufen (Phase 3 noch offen): {user_text!r}")
        return {
            "response": (
                "Die E-Mail-Funktion kommt in Phase 3 (Gmail OAuth + E-Mail-Agent). "
                "Aktuell kann ich dir dabei noch nicht helfen."
            ),
            "panel": {
                "title": "E-Mail-Agent",
                "fields": [
                    ("Status", "Noch nicht implementiert"),
                    ("Geplant", "Phase 3 — Gmail OAuth + Entwuerfe zur Bestaetigung"),
                ],
            },
        }
