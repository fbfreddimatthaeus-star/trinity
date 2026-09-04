"""
SelfOptimizeService — loggt jede Interaktion nach logs/interactions.json und
stellt den naechtlichen Analyse-Job (APScheduler, 03:30) bereit.
Architektur-Regel 3: Alle Interaktionen werden geloggt.
Architektur-Regel: Niemals auto_apply ohne Genehmigung (config.self_optimize.auto_apply_level1).
"""
import json
import time
import uuid
from pathlib import Path
from typing import Optional

from .config import load_settings, get_root_dir
from .logger import get_logger
from .graph_state_service import log_event

logger = get_logger("self_optimize")

INTERACTIONS_PATH = get_root_dir() / "logs" / "interactions.json"
OPTIMIZE_QUEUE_PATH = get_root_dir() / "memory" / "optimize_queue.json"


class SelfOptimizeService:
    def __init__(self):
        settings = load_settings()
        self._cfg = settings.get("self_optimize", {})
        self._min_interactions = self._cfg.get("min_interactions_before_suggest", 20)
        self._auto_apply = self._cfg.get("auto_apply_level1", False)
        INTERACTIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
        OPTIMIZE_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)

    def log_interaction(self, user_input: str, trinity_response: str, meta: Optional[dict] = None):
        """Protokolliert eine Interaktion fuer die spaetere Selbst-Optimierung."""
        entry = {
            "timestamp": time.time(),
            "type": "interaction",
            "user_input": user_input,
            "trinity_response": trinity_response,
            "meta": meta or {},
        }
        try:
            entries = self._load_json(INTERACTIONS_PATH, default=[])
            entries.append(entry)
            self._save_json(INTERACTIONS_PATH, entries)
        except Exception as e:
            logger.error(f"Konnte Interaktion nicht loggen: {e}")

    def log_state_transition(self, state: str, meta: Optional[dict] = None):
        """Punkt 1 (Dauerhafter Gespraechsmodus, Nutzerwunsch 'alle State-
        Uebergaenge loggen, damit Bugs sichtbar werden'): jeder Wechsel
        listening/speaking/idle/tts_done landet zusaetzlich zu echten
        Interaktionen in derselben Datei — eigener type='state_transition',
        damit nightly_analysis()/_generate_suggestion() (die nur echte User/
        Trinity-Gespraeche lesen sollen) diese Eintraege sauber herausfiltern
        koennen, siehe dort. main.py ruft das nur bei tatsaechlichen
        Zustandswechseln auf (nicht bei jeder Wiederholung desselben Zustands),
        sonst wuerde der Dauer-Loop die Datei mit identischen 'listening'-
        Eintraegen fluten."""
        entry = {
            "timestamp": time.time(),
            "type": "state_transition",
            "state": state,
            "meta": meta or {},
        }
        try:
            entries = self._load_json(INTERACTIONS_PATH, default=[])
            entries.append(entry)
            self._save_json(INTERACTIONS_PATH, entries)
        except Exception as e:
            logger.error(f"Konnte State-Uebergang nicht loggen: {e}")

    @staticmethod
    def _load_json(path: Path, default):
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, ValueError):
            return default

    @staticmethod
    def _save_json(path: Path, data):
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load_queue(self) -> list:
        """memory/optimize_queue.json hat das Schema {'queue': [...], 'version': '1.0'}."""
        data = self._load_json(OPTIMIZE_QUEUE_PATH, default={"queue": [], "version": "1.0"})
        if isinstance(data, list):  # Kompatibilitaet mit alten Bare-List-Dateien
            return data
        return data.get("queue", [])

    def _save_queue(self, items: list):
        self._save_json(OPTIMIZE_QUEUE_PATH, {"queue": items, "version": "1.0"})

    def nightly_analysis(self, llm=None, telegram=None, notify=None, proactive=None):
        """Wird vom APScheduler-Job um 03:30 Uhr aufgerufen.
        Analysiert logs/interactions.json per LLM auf wiederkehrende Muster und legt
        bei Bedarf einen Vorschlag in memory/optimize_queue.json ab. Wenn Telegram
        konfiguriert ist, wird der Vorschlag zusaetzlich mit
        [Genehmigen]/[Ablehnen]-Buttons verschickt. Wendet NIE automatisch etwas an
        (auto_apply_level1 bleibt immer False, siehe config/settings.json)."""
        entries = self._load_json(INTERACTIONS_PATH, default=[])
        # Punkt 1: logs/interactions.json enthaelt seit dem Dauer-Gespraechsmodus
        # zusaetzlich 'state_transition'-Eintraege (siehe log_state_transition) —
        # die zaehlen NICHT als Interaktion, sonst wuerde der Dauer-Loop die
        # Vorschlags-Schwelle allein durch Zuhoeren/Sprechen-Wechsel erreichen,
        # und _generate_suggestion() bekaeme leere User/Trinity-Zeilen als
        # Kontext. Alte Eintraege ohne 'type'-Feld gelten weiter als Interaktion.
        interaction_entries = [e for e in entries if e.get("type", "interaction") == "interaction"]
        logger.info(
            f"Nightly Self-Optimize: {len(interaction_entries)} Interaktionen im Log "
            f"({len(entries)} Eintraege insgesamt inkl. State-Uebergaenge)."
        )

        if len(interaction_entries) < self._min_interactions:
            logger.info(
                f"Zu wenige Interaktionen ({len(interaction_entries)} < {self._min_interactions}), "
                "kein Vorschlag generiert."
            )
            return None

        suggestion_text = self._generate_suggestion(llm, interaction_entries) if llm else (
            f"{len(interaction_entries)} Interaktionen gesammelt (kein LLM uebergeben, keine Analyse)."
        )
        suggestion_id = uuid.uuid4().hex[:8]
        queue = self._load_queue()
        queue.append(
            {
                "id": suggestion_id,
                "timestamp": time.time(),
                "type": "suggestion",
                "message": suggestion_text,
                "status": "pending",
            }
        )
        self._save_queue(queue)
        logger.info(f"Vorschlag {suggestion_id} in memory/optimize_queue.json abgelegt (status=pending).")
        log_event("self_optimize", "Neuer Verbesserungsvorschlag in der Warteschlange")

        if telegram and telegram.configured and telegram.chat_id:
            telegram.send_message_with_buttons(
                f"Self-Optimize Vorschlag:\n\n{suggestion_text}",
                buttons=[
                    ("Genehmigen", f"optimize_approve:{suggestion_id}"),
                    ("Ablehnen", f"optimize_reject:{suggestion_id}"),
                ],
            )
        else:
            logger.info("Telegram nicht verfuegbar — Vorschlag nur in optimize_queue.json abgelegt.")

        if notify:
            notify("Self-Optimize Vorschlag", suggestion_text[:200], level="info")
        if proactive:
            # Punkt 4D: Trinity erwaehnt den Vorschlag zusaetzlich beim ersten
            # echten Kontakt (z.B. morgens), nicht nur per Telegram/Toast.
            proactive.note_optimize_suggestion(suggestion_id, suggestion_text)
        return suggestion_id

    def _generate_suggestion(self, llm, entries) -> str:
        sample = entries[-30:]  # letzte 30 fuer Kontext, Kosten begrenzen
        text_block = "\n".join(
            f"User: {e.get('user_input', '')}\nTrinity: {e.get('trinity_response', '')}"
            for e in sample
        )
        prompt = (
            "Analysiere diese Interaktionen zwischen Nutzer und Trinity (KI-Assistent). "
            "Gibt es ein wiederkehrendes Muster oder eine konkrete Verbesserung an "
            "Trinitys Verhalten, die sich umzusetzen lohnen wuerde? Antworte mit GENAU "
            "EINEM konkreten, kurzen Verbesserungsvorschlag (max. 3 Saetze, Deutsch). "
            "Wenn nichts Auffaelliges zu erkennen ist, antworte nur mit: "
            "'Keine auffaelligen Muster gefunden.'\n\n" + text_block
        )
        try:
            return llm.ask(prompt, max_tokens=200)
        except Exception as e:
            logger.error(f"Vorschlags-Generierung fehlgeschlagen: {e}")
            return f"{len(entries)} Interaktionen gesammelt (Analyse fehlgeschlagen: {e})."

    def handle_telegram_decision(self, callback_data: str) -> Optional[str]:
        """Parst 'optimize_approve:<id>' / 'optimize_reject:<id>' aus einem Telegram-
        Button-Klick, aktualisiert die Queue. Gibt eine Bestaetigungsnachricht zurueck
        oder None, wenn dieser Callback nicht zu Self-Optimize gehoert."""
        if ":" not in callback_data:
            return None
        action, suggestion_id = callback_data.split(":", 1)
        if action not in ("optimize_approve", "optimize_reject"):
            return None

        queue = self._load_queue()
        status = "approved" if action == "optimize_approve" else "rejected"
        found = False
        for item in queue:
            if item.get("id") == suggestion_id:
                item["status"] = status
                item["decided_at"] = time.time()
                found = True
                break
        if not found:
            return None

        self._save_queue(queue)
        logger.info(f"Self-Optimize-Vorschlag {suggestion_id} -> {status}")
        if status == "approved":
            # auto_apply_level1 bleibt immer False: Genehmigung markiert den Vorschlag
            # nur fuer eine manuelle Umsetzung in der naechsten Claude-Code-Session.
            return "Genehmigt. Ich setze das in der naechsten Session um (nie automatisch ohne Review)."
        return "Ok, verworfen."

    def register_nightly_job(self, scheduler, llm=None, telegram=None, notify=None, proactive=None):
        """Registriert den Nightly-Job bei einem uebergebenen APScheduler."""
        time_str = self._cfg.get("nightly_job_time", "03:30")
        hour, minute = (int(p) for p in time_str.split(":"))
        scheduler.add_job(
            lambda: self.nightly_analysis(llm=llm, telegram=telegram, notify=notify, proactive=proactive),
            "cron",
            hour=hour,
            minute=minute,
            id="self_optimize_nightly",
            replace_existing=True,
        )
        logger.info(f"Nightly Self-Optimize Job registriert fuer {time_str} Uhr.")


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.self_optimize
    # Senkt die Schwelle temporaer, um die volle Vorschlags-Generierung +
    # Genehmigen/Ablehnen-Zyklus ohne 20 echte Interaktionen zu testen.
    from .llm_service import LLMService

    svc = SelfOptimizeService()
    svc._min_interactions = 1
    svc.log_interaction("Wie spaet ist es?", "Ich habe keinen Zugriff auf die Uhrzeit.", meta={"source": "selftest"})

    llm = LLMService()
    suggestion_id = svc.nightly_analysis(llm=llm, telegram=None)
    print(f"Vorschlag erzeugt: {suggestion_id}")

    queue = svc._load_queue()
    print("Aktueller Vorschlag:", next(i for i in queue if i["id"] == suggestion_id)["message"])

    result = svc.handle_telegram_decision(f"optimize_approve:{suggestion_id}")
    print("Nach Genehmigung:", result)
    queue = svc._load_queue()
    print("Status:", next(i for i in queue if i["id"] == suggestion_id)["status"])
