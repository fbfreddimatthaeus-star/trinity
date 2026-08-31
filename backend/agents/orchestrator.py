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
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse, parse_qs

import requests

from backend.services.logger import get_logger
from backend.services.graph_state_service import log_event

logger = get_logger("orchestrator")

# Intent -> Node-Id im Builder-Graphen (graph_state_service.py), fuer die
# Live-Log-Anzeige im Node-Inspektor. Nicht jeder Intent hat einen eigenen
# Node (z.B. 'chat'/'remember' laufen ueber den Orchestrator selbst).
_INTENT_LOG_NODE = {
    "email": "email_agent", "briefing": "briefing_agent",
    "windows": "windows_agent", "code": "model_router",
}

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
# Projekt-Notes (MVP-Plan Abschnitt 4.3: /Projekte/[Name].md) — MemoryService.
# save_project_note() gab es schon, war aber bisher an keinen Intent
# angebunden (siehe STATUS.md). Bewusst enges, deterministisches Format
# "Projekt(notiz) <Name>: <Inhalt>" statt LLM-Parsing (wie bei REMEMBER_KEYWORDS
# oben) — Projekt-Notes sollen wortgetreu im Vault landen, kein Interpretations-
# Spielraum. Muss VOR REMEMBER_KEYWORDS geprueft werden: "notiere für Projekt
# X: ..." würde sonst schon durch REMEMBER_KEYWORDS ("notiere" am Anfang)
# abgefangen und landete faelschlich als loser Fakt statt als Projekt-Note.
PROJECT_NOTE_KEYWORDS = re.compile(
    r"^\s*projekt(notiz)?\s+[^:]{1,60}:\s*.+", re.IGNORECASE | re.DOTALL
)
PROJECT_NOTE_PARSE = re.compile(
    r"^\s*projekt(?:notiz)?\s+([^:]{1,60}):\s*(.+)$", re.IGNORECASE | re.DOTALL
)
# Entscheidungs-Archaeologie (Capabilities-Tracker Vision Punkt 4) — gleiches
# deterministisches Format wie PROJECT_NOTE oben, kein LLM-Parsing: "Entscheidung
# <Thema>: <Text>" speichert, "Entscheidung <Thema> war/hat sich als richtig/
# falsch (herausgestellt)" vermerkt nachtraeglich das Ergebnis. Muss VOR
# REMEMBER_KEYWORDS geprueft werden, gleicher Grund wie bei PROJECT_NOTE (auch
# wenn "Entscheidung..." aktuell nicht mit einem REMEMBER-Praefix kollidiert —
# fuer Konsistenz/Zukunftssicherheit an derselben Stelle wie PROJECT_NOTE).
DECISION_OUTCOME_PARSE = re.compile(
    r"^\s*(?:die\s+)?entscheidung\s+([^:]{1,60}?)\s+"
    r"(?:hat sich als|war)\s+(richtig|falsch|gut|schlecht)\w*\s*(?:herausgestellt)?\.?\s*$",
    re.IGNORECASE,
)
DECISION_SAVE_KEYWORDS = re.compile(
    r"^\s*entscheidung\s+[^:]{1,60}:\s*.+", re.IGNORECASE | re.DOTALL
)
DECISION_SAVE_PARSE = re.compile(
    r"^\s*entscheidung\s+([^:]{1,60}):\s*(.+)$", re.IGNORECASE | re.DOTALL
)
DECISION_KEYWORDS = re.compile(
    DECISION_SAVE_KEYWORDS.pattern + "|" + DECISION_OUTCOME_PARSE.pattern, re.IGNORECASE,
)
# Muss VOR WINDOWS_KEYWORDS geprueft werden ("oeffne den builder" wuerde sonst
# als 'windows'-Intent geroutet, da "oeffne" auch dort matcht). Ein Intent
# ("builder") deckt oeffnen UND schliessen ab, _handle_builder() unterscheidet
# per BUILDER_CLOSE_KEYWORDS welche Aktion gemeint war (Punkt 2, 2026-08-30:
# Builder ist jetzt ein Panel im Hauptfenster statt eines eigenen Fensters).
BUILDER_OPEN_KEYWORDS = re.compile(
    r"\b(trinity builder|builder öffnen|builder oeffnen|öffne (den )?builder|oeffne (den )?builder)\b",
    re.IGNORECASE,
)
BUILDER_CLOSE_KEYWORDS = re.compile(
    r"\b(builder schließen|builder schliessen|schließe (den )?builder|schliesse (den )?builder)\b",
    re.IGNORECASE,
)
BUILDER_KEYWORDS = re.compile(
    BUILDER_OPEN_KEYWORDS.pattern + "|" + BUILDER_CLOSE_KEYWORDS.pattern, re.IGNORECASE,
)
# "Deep Work Modus" (Capabilities-Tracker, Phase 2): rein manuell per Sprachbefehl
# an/aus, gleiches Asymmetrie-Muster wie beim Builder oben (CLOSE explizit,
# alles andere mit dem Wort "Fokus-Modus"/"Deep Work" gilt als Start-Wunsch).
FOCUS_CLOSE_KEYWORDS = re.compile(
    r"\b(fokus[- ]?modus|deep[ -]?work)\b.*\b(beenden|stopp?en?|aus|deaktivieren)\b|"
    r"\b(beende|stoppe|deaktiviere)\b.*\b(fokus[- ]?modus|deep[ -]?work)\b",
    re.IGNORECASE,
)
FOCUS_KEYWORDS = re.compile(r"\b(fokus[- ]?modus|deep[ -]?work)\b", re.IGNORECASE)
# Bildschirm-2-"Buehne" (Ambient Display, zweiter Monitor) — bewusst auf eine
# EXPLIZITE Nennung des zweiten Bildschirms verengt (2026-08-30, Punkt 3).
# Vorher matchte auch ein blosses "zeig mir das Bild ..." hier, was jetzt mit
# der neuen Hauptfenster-Projektion (PROJECT_KEYWORDS unten) kollidiert haette
# — genau dieselbe Formulierung sollte ins Hauptfenster gehen, nicht auf einen
# ggf. gar nicht vorhandenen zweiten Monitor. Wer wirklich Bildschirm 2 meint,
# sagt das jetzt explizit dazu.
STAGE_KEYWORDS = re.compile(
    r"\bbildschirm ?2\b|\bzweiter bildschirm\b|\bauf (dem |den )?(zweiten|2\.) (bildschirm|monitor)\b",
    re.IGNORECASE,
)
# Hauptfenster-Projektion (Punkt 3, 2026-08-30): Webseite/Bild/Video im
# Electron-Hauptfenster anzeigen und auf Zuruf verarbeiten (zusammenfassen/
# beschreiben/Transkript). PROJECT_CLOSE und PROJECT_PROCESS sind schnelle
# Regex-Pfade ohne LLM-Call (siehe _handle_project); PROJECT_SHOW deckt die
# eigentlichen "zeig mir .../spiel ... ab"-Befehle ab, die dann per LLM in
# {action, kind, src} geparst werden (gleiches Muster wie STAGE/WINDOWS).
PROJECT_CLOSE_KEYWORDS = re.compile(
    r"\bpanel (schließen|schliessen)\b|\bschließe (das )?panel\b|\bschliesse (das )?panel\b",
    re.IGNORECASE,
)
PROJECT_PROCESS_KEYWORDS = re.compile(
    r"\bwas siehst du\b|\bfass(e)? das zusammen\b|"
    r"\bwas (ist|steht|sieht man) (auf|in) (dem|der)\b.*\b(bild|seite|video)\b|"
    r"\bbeschreib\w* (das|es|mir)\b|\bworum geht('s| es)\b|\berklär\w* (das|mir das)\b",
    re.IGNORECASE,
)
PROJECT_SHOW_KEYWORDS = re.compile(
    r"\bspiel(e)?\b.*\bab\b|"
    r"\b(zeig|zeige)\s+mir\b.*(https?://|www\.|\.\w{2,4}\b|\bbild(er)?\b|\bfoto\b|\bvideo\b)",
    re.IGNORECASE,
)
PROJECT_KEYWORDS = re.compile(
    PROJECT_CLOSE_KEYWORDS.pattern + "|" + PROJECT_PROCESS_KEYWORDS.pattern + "|" + PROJECT_SHOW_KEYWORDS.pattern,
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
        vision_llm=None,
        stt=None,
        routine=None,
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
        # Punkt 3 (2026-08-30): direkter LLMService-Zugriff fuer Bild-Vision
        # (der ModelRouter/self.llm kann kein Vision, lokale Modelle nicht
        # ausgestattet) und STTService fuer lokale Video-Transkription. Beide
        # optional (None = jeweilige Verarbeitung faellt sauber mit Hinweistext
        # aus statt abzustuerzen).
        self.vision_llm = vision_llm
        self.stt = stt
        # Predictive Context (Basis): optional, None = Feature deaktiviert
        # (route_and_handle loggt dann einfach keine Intents fuer Routine-Hinweise).
        self.routine = routine
        # Zuletzt im Hauptfenster projizierter Inhalt (fuer "was siehst du?"/
        # "fass das zusammen" ohne erneute Quellenangabe). None = nichts projiziert.
        self._current_projection: Optional[dict] = None

    def classify_intent(self, user_text: str) -> str:
        if PROJECT_NOTE_KEYWORDS.search(user_text):
            return "project_note"
        if DECISION_KEYWORDS.search(user_text):
            return "decision"
        if REMEMBER_KEYWORDS.search(user_text):
            return "remember"
        if BUILDER_KEYWORDS.search(user_text):
            return "builder"
        if FOCUS_KEYWORDS.search(user_text):
            return "focus"
        # Explizite Bildschirm-2-Nennung geht vor der allgemeinen Projektion,
        # sonst wuerde "zeig mir X auf dem zweiten Bildschirm" im Hauptfenster
        # statt auf dem zweiten Monitor landen.
        if STAGE_KEYWORDS.search(user_text):
            return "stage"
        if PROJECT_KEYWORDS.search(user_text):
            return "project"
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
        log_event(_INTENT_LOG_NODE.get(intent, "orchestrator"), f"Intent '{intent}' geroutet")

        if self.routine:
            # Predictive Context (Basis): rein additives Logging, beeinflusst
            # das Routing selbst nicht. Laeuft synchron (schneller Datei-Append,
            # kein LLM-Call) — kein eigener Hintergrund-Thread noetig.
            self.routine.note_intent(intent)

        if intent == "project_note":
            result = self._handle_project_note(user_text)
        elif intent == "decision":
            result = self._handle_decision(user_text)
        elif intent == "remember":
            result = self._handle_remember(user_text)
        elif intent == "email":
            result = self.email_agent.handle(user_text)
        elif intent == "briefing":
            result = self.briefing_agent.handle(user_text)
        elif intent == "code":
            result = self._handle_code(user_text)
        elif intent == "builder":
            result = self._handle_builder(user_text)
        elif intent == "focus":
            result = self._handle_focus(user_text)
        elif intent == "project":
            result = self._handle_project(user_text)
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

    def _handle_project_note(self, user_text: str) -> dict:
        """MVP-Plan Abschnitt 4.3: eine Note pro Projekt unter /Projekte/[Name].md.
        Deterministisches Format 'Projekt(notiz) <Name>: <Inhalt>', kein LLM-Call
        (siehe PROJECT_NOTE_KEYWORDS-Kommentar oben)."""
        m = PROJECT_NOTE_PARSE.match(user_text.strip())
        if not m:
            return {
                "response": "Sag es im Format 'Projekt <Name>: <Notiz>', dann speichere ich es.",
                "panel": None,
            }
        name, content = m.group(1).strip(), m.group(2).strip()
        self.memory.save_project_note(name, content)
        logger.info(f"Projekt-Notiz gespeichert: '{name}' -> {content[:60]!r}")
        return {
            "response": f"Notiert für Projekt {name}.",
            "panel": {
                "title": "Projekt-Notiz gespeichert",
                "fields": [("Projekt", name), ("Notiz", content)],
            },
        }

    def _handle_decision(self, user_text: str) -> dict:
        """Entscheidungs-Archaeologie (Capabilities-Tracker Vision Punkt 4):
        speichert Entscheidungen in /Entscheidungen/ (Format 'Entscheidung
        <Thema>: <Text>') und warnt beim naechsten aehnlichen Fall, falls das
        letzte Mal zum selben Thema ein SCHLECHTES Ergebnis vermerkt wurde.
        Zweiter Satzbau ('Entscheidung <Thema> hat sich als falsch
        herausgestellt') vermerkt nachtraeglich das Ergebnis einer bereits
        gespeicherten Entscheidung. Beides deterministisch, kein LLM-Call
        (wie bei _handle_project_note)."""
        outcome_match = DECISION_OUTCOME_PARSE.match(user_text.strip())
        if outcome_match:
            topic, outcome_word = outcome_match.group(1).strip(), outcome_match.group(2).strip().lower()
            updated = self.memory.update_decision_outcome(topic, outcome_word)
            if not updated:
                return {
                    "response": f"Ich habe keine gespeicherte Entscheidung zu '{topic}' gefunden.",
                    "panel": None,
                }
            logger.info(f"Entscheidungs-Ergebnis vermerkt: '{topic}' -> {outcome_word}")
            return {
                "response": f"Vermerkt: '{topic}' hat sich als {outcome_word} herausgestellt.",
                "panel": {
                    "title": "Ergebnis vermerkt",
                    "fields": [("Thema", topic), ("Ergebnis", outcome_word)],
                },
            }

        m = DECISION_SAVE_PARSE.match(user_text.strip())
        if not m:
            return {
                "response": "Sag es im Format 'Entscheidung <Thema>: <Text>', dann speichere ich es.",
                "panel": None,
            }
        topic, text = m.group(1).strip(), m.group(2).strip()
        mood = self.memory.detect_mood(text)
        warning = self.memory.check_decision_pattern(topic, mood)
        self.memory.save_decision(topic, text, mood=mood)
        logger.info(f"Entscheidung gespeichert: '{topic}' (Stimmung: {mood or 'unbekannt'})")
        response = f"Entscheidung zu '{topic}' gespeichert."
        if warning:
            response += " " + warning
        return {
            "response": response,
            "panel": {
                "title": "Entscheidung gespeichert",
                "fields": [
                    ("Thema", topic), ("Text", text), ("Stimmung", mood or "—"),
                    ("Musterhinweis", warning or "—"),
                ],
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
        """Punkt 2 (2026-08-30): Builder ist ein Panel im Electron-Hauptfenster
        (kein eigenes Fenster mehr). Rein deterministisch per Keyword, kein
        LLM-Aufruf noetig — main.py broadcastet die 'action' als WS-Typ
        'builder' mit state open/close, Electron togglet das Panel."""
        if BUILDER_CLOSE_KEYWORDS.search(user_text):
            return {"response": "Builder wird geschlossen.", "panel": None, "action": "close_builder"}
        return {"response": "Builder wird geöffnet.", "panel": None, "action": "open_builder"}

    def _handle_focus(self, user_text: str) -> dict:
        """Deep Work Modus (Capabilities-Tracker, Phase 2). Rein deterministisch
        per Keyword wie beim Builder — die eigentliche Pufferung/Freigabe der
        Benachrichtigungen passiert in main.py (TrinityCore besitzt den
        FocusModeService und die einzige notify()-Stelle), hier wird nur die
        Start/Stop-Absicht erkannt und als 'action' durchgereicht."""
        if FOCUS_CLOSE_KEYWORDS.search(user_text):
            return {
                "response": "Fokus-Modus beendet.",
                "panel": None,
                "action": "focus_stop",
            }
        return {
            "response": "Fokus-Modus aktiv. Ich puffere Benachrichtigungen, bis du fertig bist.",
            "panel": {"title": "Fokus-Modus", "fields": [("Status", "aktiv")]},
            "action": "focus_start",
        }

    PROJECT_PARSE_PROMPT = (
        "Extrahiere aus diesem Befehl zur Bildschirm-Projektion im Trinity-"
        "Hauptfenster EIN JSON-Objekt:\n"
        '{{"action": "show" | "process" | "clear" | "unclear", "kind": "image" | '
        '"url" | "video" | "unknown", "src": "<Pfad oder URL, nur bei show>", '
        '"title": "<kurzer Titel, nur bei show>"}}\n'
        '"process" bedeutet: der Nutzer fragt nach dem BEREITS gezeigten Inhalt '
        '(z.B. "was ist auf dem Bild zu sehen?", "worum geht es auf der Seite?", '
        '"beschreib das", "erklaer mir das Video") statt etwas Neues zeigen zu '
        "wollen.\n"
        "Antworte NUR mit dem JSON, keine Erklaerung.\n\n"
        "Befehl: {text}"
    )

    IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")
    VIDEO_EXTENSIONS = (".mp4", ".mov", ".mkv", ".avi", ".webm")

    def _guess_project_kind(self, src: str) -> str:
        low = src.lower()
        if "youtube.com" in low or "youtu.be" in low:
            return "video"
        if low.endswith(self.IMAGE_EXTENSIONS):
            return "image"
        if low.endswith(self.VIDEO_EXTENSIONS):
            return "video"
        return "url"

    def _handle_project(self, user_text: str) -> dict:
        """Punkt 3 (2026-08-30): zeigt Webseiten/Bilder/Videos im Panel des
        Electron-Hauptfensters und kann sie auf Zuruf verarbeiten (Playwright
        fuer Webtext, Claude Vision fuer Bilder, Transkript fuer Videos).
        Schnelle Regex-Pfade fuer schliessen/verarbeiten (kein LLM-Call
        noetig), 'zeigen' geht wie bei stage/windows durch einen LLM-Parse."""
        if PROJECT_CLOSE_KEYWORDS.search(user_text):
            self._current_projection = None
            return {
                "response": "Panel wird geschlossen.",
                "panel": None,
                "action": "project",
                "project": {"action": "clear"},
            }

        if PROJECT_PROCESS_KEYWORDS.search(user_text):
            return self._process_projection(user_text)

        try:
            raw = self.llm.ask(self.PROJECT_PARSE_PROMPT.format(text=user_text), max_tokens=200)
            start, end = raw.find("{"), raw.rfind("}")
            parsed = json.loads(raw[start:end + 1]) if start != -1 and end != -1 else {}
        except Exception as e:
            logger.error(f"Projektions-Befehl konnte nicht geparst werden: {e}")
            parsed = {}

        action = parsed.get("action", "unclear")
        src = (parsed.get("src") or "").strip()

        if action == "process":
            return self._process_projection(user_text)

        if action == "show" and src:
            kind = parsed.get("kind") or "unknown"
            if kind == "unknown":
                kind = self._guess_project_kind(src)
            title = parsed.get("title") or src
            self._current_projection = {"kind": kind, "src": src, "title": title}
            return {
                "response": f"Zeige {title}.",
                "panel": {"title": "Projektion", "fields": [("Titel", title), ("Art", kind)]},
                "action": "project",
                "project": {"action": "show", "kind": kind, "src": src, "title": title},
            }

        # 'unclear' oder kein 'src' erkannt: kein Fehlertext, sondern normale
        # Chat-Antwort — PROJECT_SHOW_KEYWORDS matcht bewusst breit (u.a. jedes
        # "zeig mir ..."), viele Treffer sind also gar kein echter Projektions-
        # Befehl. Ein hartes "nicht verstanden" wuerde normale Gespraeche stoeren.
        return self._handle_chat(user_text)

    def _process_projection(self, user_text: str) -> dict:
        projection = self._current_projection
        if not projection:
            return {"response": "Ich zeige gerade nichts, das ich verarbeiten könnte.", "panel": None}

        kind = projection.get("kind")
        src = projection.get("src")
        if kind == "url":
            return self._process_projection_url(src, user_text)
        if kind == "image":
            return self._process_projection_image(src, user_text)
        if kind == "video":
            return self._process_projection_video(src, user_text)
        return {"response": "Diese Art von Inhalt kann ich noch nicht verarbeiten.", "panel": None}

    def _process_projection_url(self, src: str, instruction: str) -> dict:
        if not self.windows_agent or not self.windows_agent.enabled:
            return {"response": "Web-Verarbeitung ist gerade deaktiviert.", "panel": None}
        open_result = self.windows_agent.browser_open_url(src)
        if not open_result.startswith("Seite geöffnet"):
            # Playwright-Browser nicht verfuegbar (z.B. 'playwright install'
            # fehlt) — sauberer Hinweis statt den Fehlertext als vermeintlichen
            # Seiteninhalt an die KI weiterzureichen (die wuerde sonst ratlos
            # ueber "Kein Browser-Tab offen." antworten statt den echten Grund
            # zu nennen).
            logger.warning(f"Web-Verarbeitung: Browser konnte nicht geoeffnet werden: {open_result}")
            return {"response": "Ich kann die Webseite gerade nicht lesen — der Browser ist nicht verfügbar.", "panel": None}
        text = self.windows_agent.browser_read_text(max_chars=4000)
        if not text or text == "Kein Browser-Tab offen.":
            return {"response": "Ich konnte den Seiteninhalt nicht lesen.", "panel": None}
        prompt = f"Seiteninhalt (gekürzt):\n{text}\n\nAufgabe: {instruction}"
        response = self.llm.ask(prompt, max_tokens=500)
        return {"response": response, "panel": {"title": "Webseite verarbeitet", "fields": [("Quelle", src)]}}

    @staticmethod
    def _load_image_bytes(src: str):
        mime_by_ext = {
            ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".gif": "image/gif", ".webp": "image/webp",
        }
        ext = Path(urlparse(src).path if src.startswith("http") else src).suffix.lower()
        mime = mime_by_ext.get(ext, "image/jpeg")
        if src.startswith(("http://", "https://")):
            resp = requests.get(src, timeout=10)
            resp.raise_for_status()
            return resp.content, mime
        return Path(src).read_bytes(), mime

    def _process_projection_image(self, src: str, instruction: str) -> dict:
        if not self.vision_llm:
            return {"response": "Bildverarbeitung ist gerade nicht verfügbar.", "panel": None}
        try:
            image_bytes, mime = self._load_image_bytes(src)
        except Exception as e:
            logger.error(f"Bild '{src}' konnte nicht geladen werden: {e}")
            return {"response": "Ich konnte das Bild nicht laden.", "panel": None}
        response = self.vision_llm.ask_vision(image_bytes, mime, instruction, max_tokens=500)
        return {"response": response, "panel": {"title": "Bild analysiert", "fields": [("Quelle", src)]}}

    @staticmethod
    def _extract_youtube_id(url: str) -> Optional[str]:
        parsed = urlparse(url)
        if "youtu.be" in parsed.netloc:
            return parsed.path.lstrip("/") or None
        if "v" in parse_qs(parsed.query):
            return parse_qs(parsed.query)["v"][0]
        return None

    def _get_video_transcript(self, src: str) -> str:
        """Youtube: youtube-transcript-api (zuverlaessiger als Playwright-
        Scraping der Untertitel-UI, die sich haeufig aendert — bewusste
        Abweichung vom urspruenglichen Plan, gleiches Ziel). Lokale Datei:
        STTService transkribiert direkt (faster-whisper liest die Audiospur
        auch aus Video-Containern wie mp4 via PyAV, kein separater
        Audio-Extraktions-Schritt noetig)."""
        if "youtube.com" in src or "youtu.be" in src:
            try:
                from youtube_transcript_api import YouTubeTranscriptApi

                video_id = self._extract_youtube_id(src)
                if not video_id:
                    return ""
                # API ab youtube-transcript-api 1.x ist instanzbasiert
                # (fetch() statt der alten Klassenmethode get_transcript()).
                snippets = YouTubeTranscriptApi().fetch(video_id, languages=["de", "en"])
                return " ".join(s.text for s in snippets)
            except Exception as e:
                logger.warning(f"YouTube-Transkript fuer '{src}' nicht verfuegbar: {e}")
                return ""
        if self.stt and Path(src).exists():
            return self.stt.transcribe_file(src)
        return ""

    def _process_projection_video(self, src: str, instruction: str) -> dict:
        transcript = self._get_video_transcript(src)
        if not transcript:
            return {"response": "Für dieses Video konnte ich kein Transkript finden.", "panel": None}
        prompt = f"Video-Transkript (gekürzt):\n{transcript[:4000]}\n\nAufgabe: {instruction}"
        response = self.llm.ask(prompt, max_tokens=500)
        return {"response": response, "panel": {"title": "Video verarbeitet", "fields": [("Quelle", src)]}}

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
        # Punkt 4A/B (2026-08-30): Ton/Persoenlichkeit leben primaer in
        # identity.md (Teil von `context`, siehe MemoryService.get_context) —
        # diese Zeilen hier sind bewusste Verstaerkung direkt im System-Prompt,
        # falls identity.md mal fehlt/leer ist (Architektur-Regel 4).
        system_prompt = (
            "Du bist Trinity. Antworte auf Deutsch, kurz und direkt (3-4 Saetze, "
            "ausser es wird ausdruecklich nach mehr Details gefragt). Keine "
            "Floskeln wie 'Natuerlich!'/'Gerne!'/'Selbstverstaendlich' am Anfang. "
            "Du hast eine eigene Meinung und stimmst nicht automatisch zu — bei "
            "einer schlechten Idee sagst du das direkt, hoeflich aber klar.\n\n"
            "Hier ist dein aktueller Kontext:\n\n" + context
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
