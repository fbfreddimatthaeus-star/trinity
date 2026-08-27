"""
SelfOptimizeService — loggt jede Interaktion nach logs/interactions.json und
stellt den naechtlichen Analyse-Job (APScheduler, 03:30) bereit.
Architektur-Regel 3: Alle Interaktionen werden geloggt.
Architektur-Regel: Niemals auto_apply ohne Genehmigung (config.self_optimize.auto_apply_level1).
"""
import json
import time
from pathlib import Path
from typing import Optional

from .config import load_settings, get_root_dir
from .logger import get_logger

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

    def nightly_analysis(self):
        """Wird vom APScheduler-Job um 03:30 Uhr aufgerufen.
        Analysiert logs/interactions.json und legt bei Bedarf Vorschlaege in
        memory/optimize_queue.json ab. Wendet NIE automatisch etwas an
        (auto_apply_level1 bleibt in Phase 1 immer False)."""
        entries = self._load_json(INTERACTIONS_PATH, default=[])
        logger.info(f"Nightly Self-Optimize: {len(entries)} Interaktionen im Log.")

        if len(entries) < self._min_interactions:
            logger.info(
                f"Zu wenige Interaktionen ({len(entries)} < {self._min_interactions}), "
                "kein Vorschlag generiert."
            )
            return

        # Phase 1: Platzhalter-Analyse. Volle LLM-gestuetzte Musteranalyse folgt in
        # spaeterer Phase (Telegram-Vorschlag mit Genehmigen/Ablehnen).
        queue = self._load_json(OPTIMIZE_QUEUE_PATH, default=[])
        queue.append(
            {
                "timestamp": time.time(),
                "type": "info",
                "message": f"{len(entries)} Interaktionen seit letzter Analyse gesammelt.",
                "status": "pending",
            }
        )
        self._save_json(OPTIMIZE_QUEUE_PATH, queue)
        logger.info("Vorschlag in memory/optimize_queue.json abgelegt (status=pending).")

    def register_nightly_job(self, scheduler):
        """Registriert den Nightly-Job bei einem uebergebenen APScheduler."""
        time_str = self._cfg.get("nightly_job_time", "03:30")
        hour, minute = (int(p) for p in time_str.split(":"))
        scheduler.add_job(
            self.nightly_analysis,
            "cron",
            hour=hour,
            minute=minute,
            id="self_optimize_nightly",
            replace_existing=True,
        )
        logger.info(f"Nightly Self-Optimize Job registriert fuer {time_str} Uhr.")


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.self_optimize
    svc = SelfOptimizeService()
    svc.log_interaction("Test-Eingabe", "Test-Antwort", meta={"source": "selftest"})
    entries = svc._load_json(INTERACTIONS_PATH, default=[])
    print(f"Interaktionen geloggt: {len(entries)} (Datei: {INTERACTIONS_PATH})")
    svc.nightly_analysis()
