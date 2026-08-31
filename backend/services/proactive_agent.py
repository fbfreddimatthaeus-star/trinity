"""
ProactiveAgentService — Punkt 4D (2026-08-30): Trinity meldet sich manchmal
von sich aus, statt nur auf Fragen zu antworten.

Vier Ausloeser:
  1. Self-Optimize-Vorschlag (Nightly-Job) -> beim naechsten echten Kontakt erwaehnt
  2. Budget-Warnung (BudgetGuard, 80%) -> beim naechsten echten Kontakt erwaehnt
  3. Neue Fakten extrahiert -> beim naechsten echten Kontakt kurz bestaetigt
  4. Keine Interaktion seit `idle_nudge_hours` -> Trinity meldet sich selbststaendig
     ("Ich bin noch da. Brauchst du was?"), einmalig pro Idle-Phase

1-3 sind reine Warteschlangen-Eintraege ("pending notices"), die main.py am
Anfang der naechsten echten Antwort voranstellt (pop_pending_notice()) — sie
unterbrechen also nie einen laufenden Turn, sondern haengen sich vorne an den
naechsten an. 4 ist der einzige Ausloeser, der wirklich OHNE Nutzeranfrage
spricht (siehe main.py start_proactive_nudge_thread()) — dort wird zusaetzlich
geprueft, dass gerade kein Turn laeuft.

Architektur-Regel 4: alles hier ist reine In-Memory-Buchhaltung, kein
externer Call, kann also nicht abstuerzen. proactive.enabled=false schaltet
alle vier Ausloeser zentral ab.
"""
import threading
import time
from typing import Optional

from .config import load_settings
from .logger import get_logger

logger = get_logger("proactive_agent")

DEFAULT_IDLE_NUDGE_HOURS = 4
IDLE_NUDGE_TEXT = "Ich bin noch da. Brauchst du was?"
MAX_ANNOUNCED_FACTS = 3


class ProactiveAgentService:
    def __init__(self):
        settings = load_settings()
        cfg = settings.get("proactive", {})
        self.enabled = cfg.get("enabled", True)
        self.idle_nudge_hours = cfg.get("idle_nudge_hours", DEFAULT_IDLE_NUDGE_HOURS)

        self._lock = threading.Lock()
        self._pending: list = []  # FIFO kurzer Saetze
        self._last_interaction_time = time.monotonic()
        self._nudge_sent_since_last_interaction = False
        self._announced_optimize_ids = set()
        self._budget_warning_announced = False

    # --- Wird bei jeder ECHTEN Interaktion aufgerufen (main.py handle_user_text) ---
    def note_interaction(self):
        with self._lock:
            self._last_interaction_time = time.monotonic()
            self._nudge_sent_since_last_interaction = False

    # --- Die drei "haengt sich an den naechsten Turn an"-Ausloeser -------------
    def note_new_facts(self, facts: list):
        if not self.enabled or not facts:
            return
        shown = facts[:MAX_ANNOUNCED_FACTS]
        suffix = ", ..." if len(facts) > MAX_ANNOUNCED_FACTS else ""
        text = "Übrigens, ich habe mir gemerkt: " + ", ".join(shown) + suffix + "."
        with self._lock:
            self._pending.append(text)

    def note_budget_warning(self, message: str = ""):
        if not self.enabled:
            return
        with self._lock:
            if self._budget_warning_announced:
                return
            self._budget_warning_announced = True
            self._pending.append("Übrigens, mein Tagesbudget für Claude wird knapp.")

    def note_optimize_suggestion(self, suggestion_id: str, suggestion_text: str):
        if not self.enabled or not suggestion_id:
            return
        with self._lock:
            if suggestion_id in self._announced_optimize_ids:
                return
            self._announced_optimize_ids.add(suggestion_id)
            short = suggestion_text.strip().splitlines()[0][:120] if suggestion_text else ""
            self._pending.append(f"Übrigens, ich habe einen Verbesserungsvorschlag: {short}")

    def note_routine_hint(self, hint_text: str):
        """RoutineService (Predictive Context, Basis) hat ein wiederkehrendes
        Nutzungsmuster erkannt — Dedup liegt bereits bei RoutineService selbst
        (hoechstens ein Hinweis pro Intent/Tag), hier nur noch die uebliche
        Warteschlangen-Logik wie bei den anderen drei Ausloesern."""
        if not self.enabled or not hint_text:
            return
        with self._lock:
            self._pending.append(hint_text)

    def pop_pending_notice(self) -> Optional[str]:
        """Am Anfang der naechsten echten Antwort aufgerufen (main.py). Gibt
        die AELTESTE wartende proaktive Nachricht zurueck und entfernt sie,
        oder None wenn keine wartet / proactive deaktiviert ist."""
        if not self.enabled:
            return None
        with self._lock:
            if self._pending:
                return self._pending.pop(0)
        return None

    # --- Der einzige wirklich unaufgeforderte Ausloeser -------------------------
    def check_idle_nudge(self) -> Optional[str]:
        """Vom Hintergrund-Thread periodisch aufgerufen (main.py
        start_proactive_nudge_thread). Gibt den Nudge-Text zurueck wenn seit
        idle_nudge_hours nichts mehr passiert ist UND seitdem noch nicht
        genudged wurde, sonst None. idle_nudge_hours<=0 deaktiviert das."""
        if not self.enabled or self.idle_nudge_hours <= 0:
            return None
        with self._lock:
            elapsed_hours = (time.monotonic() - self._last_interaction_time) / 3600
            if elapsed_hours >= self.idle_nudge_hours and not self._nudge_sent_since_last_interaction:
                self._nudge_sent_since_last_interaction = True
                return IDLE_NUDGE_TEXT
        return None
