"""
RoutineService — "Predictive Context (Basis)" (Capabilities-Tracker, Phase 2,
Punkt 1 "Predictive Context" / Feature-Tabelle "Einfache Routine-Erkennung").

Bewusst schlanke Basis-Version: keine Wochen/Monats-Musteranalyse (das ist
explizit Phase 4 "Predictive Context (erweitert)" im Capabilities-Tracker),
sondern die einfachste Form die schon einen echten Nutzen hat — Trinity
merkt sich zu welcher Uhrzeit/welchem Wochentag welcher Intent (E-Mail,
Briefing, Code, ...) ueblicherweise vorkommt, und weist einmal pro Tag darauf
hin wenn ein Muster erkennbar ist ("du fragst um diese Zeit oft nach X").

Architektur-Regel 4: reines Datei-Logging + In-Memory-Dedup, kein externer
Call, kein Absturz bei kaputter/fehlender Log-Datei (leere Liste als Fallback).
routine_hints.enabled=false schaltet das Feature zentral ab.
"""
import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from .config import load_settings, get_root_dir
from .logger import get_logger

logger = get_logger("routine_service")

ROUTINE_LOG_PATH = get_root_dir() / "logs" / "routine_log.json"
MAX_LOG_ENTRIES = 1000  # aeltere Eintraege werden verworfen, kein unbegrenztes Wachstum

# Intents, fuer die eine Routine-Erkennung sinnvoll ist. "chat" ist bewusst
# ausgeschlossen (zu generisch fuer einen hilfreichen Hinweis), "remember"
# ebenso (einmalige Aktionen, kein wiederkehrendes "Bedarfs-Muster").
RELEVANT_INTENTS = {"email", "briefing", "code", "windows", "project", "stage"}

INTENT_LABELS = {
    "email": "nach deinen E-Mails",
    "briefing": "nach deinem Briefing",
    "code": "nach einer Code-Aufgabe",
    "windows": "um etwas am Rechner zu steuern",
    "project": "um dir etwas anzeigen zu lassen",
    "stage": "um etwas auf Bildschirm 2 zu zeigen",
}


class RoutineService:
    def __init__(self, log_path: Optional[Path] = None):
        settings = load_settings()
        cfg = settings.get("routine_hints", {})
        self.enabled = cfg.get("enabled", True)
        self.min_occurrences = cfg.get("min_occurrences", 3)
        self.window_hours = cfg.get("window_hours", 1)

        self._log_path = log_path or ROUTINE_LOG_PATH
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        # Dedup: pro Kalendertag wird jeder Intent hoechstens einmal als Hinweis
        # vorgeschlagen (In-Memory, setzt sich bei Neustart zurueck — bewusst
        # einfach gehalten, gleiche Abwaegung wie ProactiveAgentService).
        self._announced_today: dict = {}  # {date_iso: set(intent, ...)}

    def _load_entries(self) -> list:
        if not self._log_path.exists():
            return []
        try:
            return json.loads(self._log_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, ValueError):
            return []

    def note_intent(self, intent: str, when: Optional[datetime] = None):
        """Wird vom Orchestrator nach jeder Intent-Klassifikation aufgerufen."""
        if not self.enabled or intent not in RELEVANT_INTENTS:
            return
        when = when or datetime.now()
        entry = {
            "timestamp": time.time(),
            "intent": intent,
            "hour": when.hour,
            "weekday": when.weekday(),  # 0=Montag ... 6=Sonntag
        }
        try:
            with self._lock:
                entries = self._load_entries()
                entries.append(entry)
                if len(entries) > MAX_LOG_ENTRIES:
                    entries = entries[-MAX_LOG_ENTRIES:]
                self._log_path.write_text(
                    json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8"
                )
        except Exception as e:
            logger.error(f"Konnte Routine-Eintrag nicht loggen: {e}")

    def get_routine_hint(self, now: Optional[datetime] = None) -> Optional[str]:
        """Prueft ob fuer die aktuelle Uhrzeit/Wochentag ein wiederkehrendes
        Muster erkennbar ist (>= min_occurrences historische Treffer im
        +/- window_hours-Fenster, am selben Wochentag). Gibt einen fertigen
        deutschen Hinweistext zurueck oder None. Hoechstens ein Hinweis pro
        Intent und Kalendertag (Dedup, siehe _announced_today)."""
        if not self.enabled:
            return None
        now = now or datetime.now()
        today_key = now.date().isoformat()
        already = self._announced_today.get(today_key, set())

        entries = self._load_entries()
        counts: dict = {}
        for e in entries:
            if e.get("weekday") != now.weekday():
                continue
            hour = e.get("hour")
            if hour is None or abs(hour - now.hour) > self.window_hours:
                continue
            intent = e.get("intent")
            if not intent or intent in already:
                continue
            counts[intent] = counts.get(intent, 0) + 1

        if not counts:
            return None
        best_intent, best_count = max(counts.items(), key=lambda kv: kv[1])
        if best_count < self.min_occurrences:
            return None

        self._announced_today.setdefault(today_key, set()).add(best_intent)
        label = INTENT_LABELS.get(best_intent, best_intent)
        return f"Du fragst um diese Zeit öfter {label} — falls du magst, sag einfach Bescheid."


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.routine_service
    # Nutzt eine eigene Test-Log-Datei statt der echten logs/routine_log.json,
    # damit keine synthetischen Test-Eintraege in echten Nutzungsdaten landen.
    import tempfile
    from datetime import timedelta

    with tempfile.TemporaryDirectory() as tmp:
        test_path = Path(tmp) / "routine_log_test.json"
        svc = RoutineService(log_path=test_path)
        svc.min_occurrences = 3

        # Montag 08:00 Uhr, drei Wochen in Folge "email" -> sollte einen Hinweis geben.
        reference = datetime(2026, 8, 3, 8, 0)  # ein Montag
        for weeks_ago in (1, 2, 3):
            past = reference - timedelta(weeks=weeks_ago, hours=-0.083)  # ~ +5min Streuung
            svc.note_intent("email", when=past)

        # Ein einzelner "code"-Eintrag am selben Fenster: sollte NICHT als Muster gelten.
        svc.note_intent("code", when=reference - timedelta(weeks=1, hours=-0.166))

        hint = svc.get_routine_hint(now=reference)
        print("Hinweis:", hint)
        assert hint and "E-Mails" in hint, "Erwartet: Hinweis auf E-Mail-Routine"

        # Zweiter Aufruf am selben Tag fuer denselben Intent: kein Hinweis mehr (Dedup).
        hint2 = svc.get_routine_hint(now=reference)
        assert hint2 is None, "Erwartet: kein zweiter Hinweis am selben Tag"
        print("OK: Dedup greift, kein zweiter Hinweis am selben Tag.")

        # Anderer Wochentag: kein Muster erkennbar.
        other_day = datetime(2026, 8, 4, 8, 0)  # Dienstag
        hint3 = svc.get_routine_hint(now=other_day)
        assert hint3 is None, "Erwartet: kein Hinweis an einem anderen Wochentag"
        print("OK: kein falsch-positiver Hinweis an anderem Wochentag.")
