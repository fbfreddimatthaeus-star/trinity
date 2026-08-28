"""
Orchestrator — routet eingehenden Text an den richtigen Sub-Agenten.

Klassifikation laeuft ueber guenstige Keyword-Heuristiken statt einem
LLM-Call (Kostenkontrolle, siehe config.budget) — Trinity soll fuer simples
Routing kein Claude-Aufruf verschwenden. Nur die eigentliche Antwort geht
durch LLMService.
"""
import re
import threading
from typing import Callable, Optional

from backend.services.logger import get_logger

logger = get_logger("orchestrator")

EMAIL_KEYWORDS = re.compile(
    r"\b(e-?mail|mails?|posteingang|inbox)\b", re.IGNORECASE
)
BRIEFING_KEYWORDS = re.compile(
    r"\b(briefing|tages(ueberblick|überblick)|was steht (heute|morgen) an|tageszusammenfassung)\b",
    re.IGNORECASE,
)
REMEMBER_KEYWORDS = re.compile(
    r"^\s*(merk(e)? dir|notiere( dir)?|vergiss nicht),?\s+(dass\s+)?", re.IGNORECASE
)
CODE_KEYWORDS = re.compile(
    r"\b(code|programmier\w*|funktion|skript|script|debugg?\w*|refactor\w*|"
    r"bug\s?fix\w*|python|javascript|typescript|rust\b|sql\b)\b",
    re.IGNORECASE,
)


class Orchestrator:
    def __init__(
        self, llm, tts, memory, self_optimize, email_agent, briefing_agent,
        on_new_facts: Optional[Callable[[list], None]] = None,
    ):
        self.llm = llm
        self.tts = tts
        self.memory = memory
        self.self_optimize = self_optimize
        self.email_agent = email_agent
        self.briefing_agent = briefing_agent
        # Wird aufgerufen (aus einem Hintergrund-Thread!) sobald die asynchrone
        # Fakt-Extraktion neue Fakten gefunden hat — main.py haengt hier den
        # WebSocket-Broadcast ein, damit das Panel nachtraeglich aktualisiert wird.
        self.on_new_facts = on_new_facts

    def classify_intent(self, user_text: str) -> str:
        if REMEMBER_KEYWORDS.search(user_text):
            return "remember"
        if EMAIL_KEYWORDS.search(user_text):
            return "email"
        if BRIEFING_KEYWORDS.search(user_text):
            return "briefing"
        if CODE_KEYWORDS.search(user_text):
            return "code"
        return "chat"

    def route_and_handle(self, user_text: str) -> dict:
        """Gibt {'response': str, 'panel': Optional[dict]} zurueck."""
        if not user_text or not user_text.strip():
            return {"response": "", "panel": None}

        intent = self.classify_intent(user_text)
        logger.info(f"Intent klassifiziert: '{intent}' fuer Eingabe: {user_text!r}")

        if intent == "remember":
            result = self._handle_remember(user_text)
        elif intent == "email":
            result = self.email_agent.handle(user_text)
        elif intent == "briefing":
            result = self.briefing_agent.handle(user_text)
        elif intent == "code":
            result = self._handle_code(user_text)
        else:
            result = self._handle_chat(user_text)

        result.setdefault("panel", None)
        return result

    def _handle_remember(self, user_text: str) -> dict:
        fakt = REMEMBER_KEYWORDS.sub("", user_text).strip().rstrip(".")
        if fakt:
            self.memory.add_fakt(fakt)
            logger.info(f"Fakt manuell gespeichert: {fakt}")
        response = f"Gemerkt: {fakt}" if fakt else "Was genau soll ich mir merken?"
        return {
            "response": response,
            "panel": {
                "title": "Neuer Fakt gespeichert",
                "fields": [("Fakt", fakt or "—")],
            },
        }

    def _handle_code(self, user_text: str) -> dict:
        """Code-Aufgaben laufen ueber das spezialisierte Coding-Modell im
        ModelRouter (task_type='code'), falls konfiguriert — sonst transparent
        ueber das normale Standard-Modell/Claude wie bei _handle_chat."""
        system_prompt = (
            "Du bist Trinity, ein persoenlicher KI-Assistent mit Fokus auf Code. "
            "Antworte auf Deutsch, aber Code-Bloecke bleiben in der jeweiligen "
            "Programmiersprache. Sei praezise und knapp."
        )
        response = self.llm.ask(user_text, system=system_prompt, max_tokens=1200, task_type="code")
        return {
            "response": response,
            "panel": {"title": "Code-Anfrage", "fields": [("Modus", "Coding-Modell")]},
        }

    def _handle_chat(self, user_text: str) -> dict:
        context = self.memory.get_context()
        system_prompt = (
            "Du bist Trinity, ein persoenlicher KI-Assistent. Antworte kurz, direkt "
            "und auf Deutsch. Hier ist dein aktueller Kontext:\n\n" + context
        )
        response = self.llm.ask(user_text, system=system_prompt, max_tokens=400)

        # Fakt-Extraktion laeuft in einem Hintergrund-Thread: ein zweiter LLM-Aufruf
        # wuerde die Antwortzeit sonst verdoppeln (besonders spuerbar beim lokalen
        # Reasoning-Modell). Ergebnis kommt spaeter per on_new_facts-Callback nach.
        threading.Thread(
            target=self._extract_facts_background,
            args=(user_text, response),
            daemon=True,
            name="fact-extraction",
        ).start()

        return {"response": response, "panel": None}

    def _extract_facts_background(self, user_text: str, response: str):
        try:
            new_facts = self.memory.extract_and_store_facts(self.llm, user_text, response)
        except Exception as e:
            logger.error(f"Asynchrone Fakt-Extraktion fehlgeschlagen: {e}")
            return
        if new_facts and self.on_new_facts:
            self.on_new_facts(new_facts)
