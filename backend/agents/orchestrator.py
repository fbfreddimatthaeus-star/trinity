"""
Orchestrator — routet eingehenden Text an den richtigen Sub-Agenten.

Klassifikation laeuft ueber guenstige Keyword-Heuristiken statt einem
LLM-Call (Kostenkontrolle, siehe config.budget) — Trinity soll fuer simples
Routing kein Claude-Aufruf verschwenden. Nur die eigentliche Antwort geht
durch LLMService.
"""
import json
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
# Muss VOR WINDOWS_KEYWORDS geprueft werden ("oeffne den builder" wuerde sonst
# als 'windows'-Intent geroutet, da "oeffne" auch dort matcht).
BUILDER_KEYWORDS = re.compile(
    r"\b(trinity builder|builder öffnen|öffne (den )?builder|oeffne (den )?builder)\b",
    re.IGNORECASE,
)
# Muss ebenfalls VOR WINDOWS_KEYWORDS geprueft werden ("zeig mir X auf
# Bildschirm 2" enthaelt kein "oeffne", aber "zeig(e)? mir" matcht auch dort).
# Bewusst enger als die Rohliste in TRINITY_DISPLAY_SPEC.md §8 ("zeig,
# zeige, bildschirm 2, zweiter bildschirm, design, screenshot" als lose
# Einzelwoerter): "design"/"screenshot" allein wuerden normale Chat-Saetze
# ("kannst du mir beim Design helfen?") faelschlich hierher routen. Stattdessen:
# entweder eine explizite Nennung von Bildschirm 2, oder ein Zeig-Verb
# zusammen mit einem Bild/Screenshot/Design-Bezug im selben Satz.
STAGE_KEYWORDS = re.compile(
    r"\bbildschirm ?2\b|\bzweiter bildschirm\b|"
    r"\b(zeig|zeige)\b.*\b(bildschirm|screenshot|design|bild)\b",
    re.IGNORECASE,
)
CODE_KEYWORDS = re.compile(
    r"\b(code|programmier\w*|funktion|skript|script|debugg?\w*|refactor\w*|"
    r"bug\s?fix\w*|python|javascript|typescript|rust\b|sql\b)\b",
    re.IGNORECASE,
)
WINDOWS_KEYWORDS = re.compile(
    r"\b(öffne|oeffne|starte|wechsle (zu|zur|zum)|zeig(e)? mir|kopiere|verschiebe|"
    r"schließe|schliesse)\b",
    re.IGNORECASE,
)
# Sicherheitsnetz VOR jedem LLM-Parsing: destruktive Woerter loesen NIE eine
# Aktion aus, unabhaengig davon was das Modell aus dem Satz macht. Der Service
# selbst kann technisch auch gar nicht loeschen (siehe windows_agent.py).
DESTRUCTIVE_KEYWORDS = re.compile(
    r"\b(lösch\w*|loesch\w*|delete\w*|entfern\w*|formatier\w*|format\b)\b",
    re.IGNORECASE,
)


class Orchestrator:
    def __init__(
        self, llm, tts, memory, self_optimize, email_agent, briefing_agent,
        on_new_facts: Optional[Callable[[list], None]] = None,
        windows_agent=None,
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
        self.windows_agent = windows_agent  # optional: TrinityOS Phase B, None = Intent deaktiviert

    def classify_intent(self, user_text: str) -> str:
        if REMEMBER_KEYWORDS.search(user_text):
            return "remember"
        if BUILDER_KEYWORDS.search(user_text):
            return "builder"
        if STAGE_KEYWORDS.search(user_text):
            return "stage"
        if EMAIL_KEYWORDS.search(user_text):
            return "email"
        if BRIEFING_KEYWORDS.search(user_text):
            return "briefing"
        if CODE_KEYWORDS.search(user_text):
            return "code"
        if self.windows_agent and self.windows_agent.enabled and (
            WINDOWS_KEYWORDS.search(user_text) or DESTRUCTIVE_KEYWORDS.search(user_text)
        ):
            # Destruktive Formulierungen werden bewusst AUCH ohne "oeffne/wechsle/..."
            # erkannt, damit sie die explizite Ablehnung in _handle_windows sehen
            # statt in einer vagen Chat-Antwort unterzugehen.
            return "windows"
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
        elif intent == "builder":
            result = self._handle_builder(user_text)
        elif intent == "stage":
            result = self._handle_stage(user_text)
        elif intent == "windows":
            result = self._handle_windows(user_text)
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

    def _handle_builder(self, user_text: str) -> dict:
        """TrinityOS Phase D: oeffnet das Trinity-Builder-Fenster. Die eigentliche
        Fensterlogik lebt in Electron (main.js) — hier wird nur eine 'action'
        im Ergebnis gesetzt, main.py broadcastet daraufhin 'open_builder' an
        alle verbundenen Clients. Kein LLM-Aufruf noetig, rein deterministisch."""
        return {
            "response": "Trinity Builder wird geöffnet.",
            "panel": None,
            "action": "open_builder",
        }

    STAGE_PARSE_PROMPT = (
        "Extrahiere aus diesem Befehl fuer die Bildschirm-2-Buehne EIN JSON-Objekt:\n"
        '{{"action": "show" | "clear" | "unclear", "kind": "image" | "url" | "file" | "note", '
        '"src": "<Pfad, URL oder Notiz-Name>", "title": "<kurzer Titel>"}}\n'
        "Antworte NUR mit dem JSON, keine Erklaerung.\n\n"
        "Befehl: {text}"
    )

    def _handle_stage(self, user_text: str) -> dict:
        """TrinityOS Ambient Display §8: zeigt Bild/Datei/URL/Notiz auf
        Bildschirm 2. Broadcast laeuft ueber action='stage' im Ergebnis —
        main.py sendet daraufhin den WS-Typ 'stage' an alle Clients, das
        Display-Fenster reicht es an das eigentliche Buehnen-Fenster weiter."""
        try:
            raw = self.llm.ask(self.STAGE_PARSE_PROMPT.format(text=user_text), max_tokens=200)
            start, end = raw.find("{"), raw.rfind("}")
            parsed = json.loads(raw[start:end + 1]) if start != -1 and end != -1 else {}
        except Exception as e:
            logger.error(f"Stage-Befehl konnte nicht geparst werden: {e}")
            parsed = {}

        action = parsed.get("action", "unclear")

        if action == "clear":
            return {
                "response": "Bildschirm 2 wird geleert.",
                "panel": {"title": "Bühne", "fields": [("Aktion", "clear")]},
                "action": "stage",
                "stage": {"action": "clear"},
            }

        if action == "show" and parsed.get("src"):
            title = parsed.get("title") or parsed["src"]
            stage_data = {
                "action": "show",
                "kind": parsed.get("kind", "image"),
                "src": parsed["src"],
                "title": title,
            }
            return {
                "response": f"Zeige {title} auf Bildschirm 2.",
                "panel": {"title": "Bühne", "fields": [("Titel", title), ("Art", stage_data["kind"])]},
                "action": "stage",
                "stage": stage_data,
            }

        return {
            "response": "Ich habe nicht verstanden, was ich auf Bildschirm 2 zeigen soll.",
            "panel": None,
        }

    WINDOWS_PARSE_PROMPT = (
        "Extrahiere aus diesem Sprachbefehl zur Windows-Steuerung EIN JSON-Objekt:\n"
        '{{"action": "open_app" | "switch_window" | "copy_file" | "move_file" | "unclear", '
        '"target": "<App- oder Fenstername>", "src": "<Quellpfad, nur bei copy/move>", '
        '"dst": "<Zielpfad, nur bei copy/move>"}}\n'
        "Antworte NUR mit dem JSON, keine Erklaerung.\n\n"
        "Befehl: {text}"
    )

    def _handle_windows(self, user_text: str) -> dict:
        """TrinityOS Phase B: Apps oeffnen, Fenster wechseln, Dateien kopieren/
        verschieben. Sicherheitsregel: destruktive Woerter (loeschen/formatieren)
        werden VOR jedem LLM-Aufruf abgefangen — dieser Pfad fuehrt dann gar
        nichts aus, unabhaengig davon was ein Modell daraus machen wuerde."""
        if DESTRUCTIVE_KEYWORDS.search(user_text):
            logger.warning(f"Destruktive Windows-Anfrage abgelehnt (kein Ausfuehren): {user_text!r}")
            return {
                "response": (
                    "Das mache ich nicht automatisch — Löschen/Formatieren erlaube ich mir "
                    "nicht selbst. Mach das bitte manuell, wenn du es wirklich willst."
                ),
                "panel": {
                    "title": "Bestätigung nötig",
                    "fields": [("Aktion", "Abgelehnt — potenziell destruktiv")],
                },
            }

        try:
            raw = self.llm.ask(self.WINDOWS_PARSE_PROMPT.format(text=user_text), max_tokens=200)
            start, end = raw.find("{"), raw.rfind("}")
            parsed = json.loads(raw[start:end + 1]) if start != -1 and end != -1 else {}
        except Exception as e:
            logger.error(f"Windows-Befehl konnte nicht geparst werden: {e}")
            parsed = {}

        action = parsed.get("action", "unclear")
        target = (parsed.get("target") or "").strip()
        agent = self.windows_agent

        if action == "open_app" and target:
            response = agent.open_app(target)
        elif action == "switch_window" and target:
            response = agent.switch_to_window(target)
        elif action == "copy_file" and parsed.get("src") and parsed.get("dst"):
            response = agent.copy_file(parsed["src"], parsed["dst"])
        elif action == "move_file" and parsed.get("src") and parsed.get("dst"):
            response = agent.move_file(parsed["src"], parsed["dst"])
        else:
            response = "Das habe ich nicht klar verstanden — sag mir genauer, was ich öffnen/wechseln/kopieren soll."

        return {
            "response": response,
            "panel": {"title": "Windows-Steuerung", "fields": [("Aktion", action), ("Ziel", target or "—")]},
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
