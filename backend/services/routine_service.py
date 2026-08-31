"""
RoutineService — "Predictive Context" (Capabilities-Tracker Phase 2 "Einfache
Routine-Erkennung" + Phase 4 "Predictive Context (erweitert) — Wochen/Monats-
Muster"). Trinity merkt sich zu welcher Uhrzeit/welchem Wochentag welcher
Intent (E-Mail, Briefing, Code, ...) ueblicherweise vorkommt, und weist einmal
pro Tag darauf hin wenn ein Muster erkennbar ist ("du fragst um diese Zeit oft
nach X").

Drei Ebenen, aufeinander aufbauend:
  1. Woechentliches Muster (Basis, 2026-08-31): gleicher Wochentag + Uhrzeit-
     Fenster, mind. `min_occurrences` historische Treffer -> get_routine_hint().
  2. Wochen-Trend (erweitert, 2026-08-31): wie viele Wochen IN FOLGE dasselbe
     Muster getroffen hat ("seit 4 Wochen") -> haengt sich an denselben
     woechentlichen Hinweis an, siehe _streak_weeks().
  3. Monatliches Muster (erweitert, 2026-08-31): Ereignisse, die nicht jede
     Woche sondern nur einmal im Monat vorkommen (z.B. immer am ersten Montag)
     -> get_monthly_routine_hint(), erkannt ueber "n-ter Wochentag im Monat"
     statt Kalendertag (robust gegenueber unterschiedlich langen Monaten).
get_predictive_hint() kombiniert alle drei und ist der Einstiegspunkt fuer
main.py (siehe start_routine_hint_thread).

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

# Fuer get_monthly_routine_hint(): "n-ter Wochentag im Monat" (1=erster,
# 2=zweiter, ...) als deutsches Ordinalwort. Mehr als 5x kann ein Wochentag
# in einem Kalendermonat nicht vorkommen.
NTH_LABELS = {1: "ersten", 2: "zweiten", 3: "dritten", 4: "vierten", 5: "fünften"}
WEEKDAY_NAMES = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def _nth_weekday_of_month(d: datetime) -> int:
    """Die wievielte Wiederholung dieses Wochentags im Monat `d` liegt (1-5)."""
    return (d.day - 1) // 7 + 1


class RoutineService:
    def __init__(self, log_path: Optional[Path] = None):
        settings = load_settings()
        cfg = settings.get("routine_hints", {})
        self.enabled = cfg.get("enabled", True)
        self.min_occurrences = cfg.get("min_occurrences", 3)
        self.window_hours = cfg.get("window_hours", 1)
        # Monatliche Muster brauchen bewusst eine niedrigere Schwelle als
        # woechentliche: "3x derselbe Wochentag" sammelt sich in 3 Wochen an,
        # "3x derselbe n-te-Wochentag-im-Monat" braucht 3 Monate Realdaten.
        self.min_occurrences_monthly = cfg.get("min_occurrences_monthly", 2)

        self._log_path = log_path or ROUTINE_LOG_PATH
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        # Dedup: pro Kalendertag wird jeder Intent hoechstens einmal als Hinweis
        # vorgeschlagen (In-Memory, setzt sich bei Neustart zurueck — bewusst
        # einfach gehalten, gleiche Abwaegung wie ProactiveAgentService).
        self._announced_today: dict = {}  # {date_iso: set(intent, ...)}
        # Gleiches Prinzip fuer monatliche Hinweise, nur pro Kalendermonat statt -tag.
        self._announced_this_month: dict = {}  # {"YYYY-MM": set(intent, ...)}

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
            # bewusst when.timestamp() statt time.time(): muss zu hour/weekday/day
            # oben passen, sonst rechnet _streak_weeks() mit falschen Zeitabstaenden
            # (fiel beim Schreiben der Streak-Tests auf, siehe __main__ unten —
            # note_intent(when=...) wird dort mit synthetischen Vergangenheits-
            # zeitpunkten aufgerufen; im Normalbetrieb ist when praktisch immer
            # "jetzt", macht also keinen Unterschied).
            "timestamp": when.timestamp(),
            "intent": intent,
            "hour": when.hour,
            "weekday": when.weekday(),  # 0=Montag ... 6=Sonntag
            "day": when.day,  # Kalendertag im Monat, fuer get_monthly_routine_hint()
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
        text = f"Du fragst um diese Zeit öfter {label} — falls du magst, sag einfach Bescheid."

        streak = self._streak_weeks(entries, best_intent, now)
        if streak >= 3:
            text += f" Das läuft jetzt seit {streak} Wochen in Folge."
        return text

    def _streak_weeks(self, entries: list, intent: str, now: datetime) -> int:
        """Wie viele Wochen IN FOLGE (direkt vor `now`, ohne Luecke) es fuer
        `intent` einen Treffer im selben Wochentag/Stunden-Fenster gab. Zaehlt
        anhand von entry['timestamp'] wie viele volle Wochen ein Treffer
        zurueckliegt (0 = diese Woche) und sucht von 1 Woche zurueck an nach
        der laengsten luecken losen Kette. Rein additive Info fuer den
        woechentlichen Hinweistext oben — kein eigener Trigger, kein Dedup
        noetig (haengt am ohnehin schon gededupten woechentlichen Hinweis)."""
        weeks_with_hit = set()
        for e in entries:
            if e.get("intent") != intent or e.get("weekday") != now.weekday():
                continue
            hour = e.get("hour")
            if hour is None or abs(hour - now.hour) > self.window_hours:
                continue
            ts = e.get("timestamp")
            if not ts:
                continue
            entry_date = datetime.fromtimestamp(ts).date()
            weeks_ago = (now.date() - entry_date).days // 7
            if weeks_ago >= 0:
                weeks_with_hit.add(weeks_ago)

        streak = 0
        week = 1  # 0 = diese Woche/now selbst, Streak zaehlt ab der Vorwoche
        while week in weeks_with_hit:
            streak += 1
            week += 1
        return streak

    def get_monthly_routine_hint(self, now: Optional[datetime] = None) -> Optional[str]:
        """Wie get_routine_hint(), aber fuer Muster die nur einmal im Monat
        vorkommen (z.B. immer am ersten Montag) statt jede Woche. Matching ueber
        'n-ter Wochentag im Monat' statt Kalendertag — robust unabhaengig von
        Monatslaenge (der erste Montag im Februar UND im Maerz zaehlen beide
        als 'erster Montag'). Hoechstens ein Hinweis pro Intent und Kalendermonat."""
        if not self.enabled:
            return None
        now = now or datetime.now()
        month_key = now.strftime("%Y-%m")
        already = self._announced_this_month.get(month_key, set())
        now_nth = _nth_weekday_of_month(now)

        entries = self._load_entries()
        months_by_intent: dict = {}  # {intent: set of "YYYY-MM" mit Treffer}
        for e in entries:
            if e.get("weekday") != now.weekday():
                continue
            day = e.get("day")
            ts = e.get("timestamp")
            if day is None or not ts:
                continue  # aeltere Log-Eintraege ohne 'day'-Feld (vor diesem Feature) -> ignorieren, kein Crash
            entry_date = datetime.fromtimestamp(ts)
            if _nth_weekday_of_month(entry_date) != now_nth:
                continue
            hour = e.get("hour")
            if hour is None or abs(hour - now.hour) > self.window_hours:
                continue
            intent = e.get("intent")
            if not intent or intent in already:
                continue
            months_by_intent.setdefault(intent, set()).add(entry_date.strftime("%Y-%m"))

        if not months_by_intent:
            return None
        best_intent, best_months = max(months_by_intent.items(), key=lambda kv: len(kv[1]))
        if len(best_months) < self.min_occurrences_monthly:
            return None

        self._announced_this_month.setdefault(month_key, set()).add(best_intent)
        label = INTENT_LABELS.get(best_intent, best_intent)
        nth_word = NTH_LABELS.get(now_nth, f"{now_nth}.")
        weekday_name = WEEKDAY_NAMES[now.weekday()]
        return (
            f"Du fragst öfter am {nth_word} {weekday_name} im Monat {label} "
            "— könnte wieder so weit sein."
        )

    def get_predictive_hint(self, now: Optional[datetime] = None) -> Optional[str]:
        """Kombinierter Einstiegspunkt fuer main.py: woechentliches Muster hat
        Vorrang (haeufiger relevant, braucht weniger Datenpunkte), Monatsmuster
        nur wenn kein woechentlicher Treffer vorliegt."""
        return self.get_routine_hint(now) or self.get_monthly_routine_hint(now)


def _first_weekday_of_month(year: int, month: int, weekday: int, hour: int) -> "datetime":
    """Testhilfe: exaktes Datum des ersten `weekday` (0=Montag) im gegebenen
    Monat — per echter Kalenderrechnung statt geschaetzter Wochen-Offsets, die
    an Monatsgrenzen leicht daneben liegen (unterschiedliche Monatslaengen)."""
    d = datetime(year, month, 1, hour, 0)
    delta = (weekday - d.weekday()) % 7
    return d + timedelta(days=delta)


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.routine_service
    # Nutzt eigene Test-Log-Dateien statt der echten logs/routine_log.json,
    # damit keine synthetischen Test-Eintraege in echten Nutzungsdaten landen.
    import tempfile
    from datetime import timedelta

    # --- 1) Woechentliches Muster + Wochen-Streak -----------------------------
    with tempfile.TemporaryDirectory() as tmp:
        test_path = Path(tmp) / "routine_log_test.json"
        svc = RoutineService(log_path=test_path)
        svc.min_occurrences = 3

        # Montag 08:00 Uhr, drei Wochen IN FOLGE "email" -> Hinweis + 3-Wochen-Streak.
        reference = datetime(2026, 8, 3, 8, 0)  # ein Montag
        for weeks_ago in (1, 2, 3):
            past = reference - timedelta(weeks=weeks_ago, hours=-0.083)  # ~ +5min Streuung
            svc.note_intent("email", when=past)

        # Ein einzelner "code"-Eintrag am selben Fenster: sollte NICHT als Muster gelten.
        svc.note_intent("code", when=reference - timedelta(weeks=1, hours=-0.166))

        hint = svc.get_routine_hint(now=reference)
        print("Hinweis:", hint)
        assert hint and "E-Mails" in hint, "Erwartet: Hinweis auf E-Mail-Routine"
        assert "seit 3 Wochen in Folge" in hint, "Erwartet: 3-Wochen-Streak im Hinweistext"

        # Zweiter Aufruf am selben Tag fuer denselben Intent: kein Hinweis mehr (Dedup).
        hint2 = svc.get_routine_hint(now=reference)
        assert hint2 is None, "Erwartet: kein zweiter Hinweis am selben Tag"
        print("OK: Dedup greift, kein zweiter Hinweis am selben Tag.")

        # Anderer Wochentag: kein Muster erkennbar.
        other_day = datetime(2026, 8, 4, 8, 0)  # Dienstag
        hint3 = svc.get_routine_hint(now=other_day)
        assert hint3 is None, "Erwartet: kein Hinweis an einem anderen Wochentag"
        print("OK: kein falsch-positiver Hinweis an anderem Wochentag.")

    # --- 2) Streak-Schwelle: 2 Wochen in Folge reicht fuer den Hinweis, aber NICHT fuer den Streak-Zusatz ---
    with tempfile.TemporaryDirectory() as tmp:
        svc = RoutineService(log_path=Path(tmp) / "routine_log_test2.json")
        svc.min_occurrences = 2
        reference = datetime(2026, 8, 3, 8, 0)
        for weeks_ago in (1, 2):
            svc.note_intent("briefing", when=reference - timedelta(weeks=weeks_ago, hours=-0.083))
        hint = svc.get_routine_hint(now=reference)
        assert hint and "Briefing" in hint, "Erwartet: Hinweis trotz nur 2 Treffern (min_occurrences=2)"
        assert "Wochen in Folge" not in hint, "Erwartet: kein Streak-Zusatz unter 3 Wochen"
        print("OK: Hinweis ab min_occurrences, aber Streak-Zusatz erst ab 3 Wochen.")

    # --- 3) Monatliches Muster (n-ter Wochentag im Monat) ---------------------
    with tempfile.TemporaryDirectory() as tmp:
        svc = RoutineService(log_path=Path(tmp) / "routine_log_test3.json")
        # "Jetzt" = erster Montag im August 2026, 09:00 Uhr.
        now = _first_weekday_of_month(2026, 8, 0, 9)
        assert _nth_weekday_of_month(now) == 1

        # Kosten-Report ("briefing" als Stellvertreter-Intent) an den ersten
        # Montagen von Juni und Juli 2026 -> zwei verschiedene Monate, gleiche
        # Wochentag-Position -> sollte als Monatsmuster erkannt werden.
        for month in (6, 7):
            svc.note_intent("briefing", when=_first_weekday_of_month(2026, month, 0, 9))

        # Woechentlicher Check darf HIER nicht anschlagen (nur 2 Treffer,
        # min_occurrences default 3, und sie liegen 4+ Wochen auseinander -> kein Streak).
        assert svc.get_routine_hint(now=now) is None, "Erwartet: kein woechentlicher Treffer (zu wenige/zu verstreute Daten)"

        monthly_hint = svc.get_monthly_routine_hint(now=now)
        print("Monatlicher Hinweis:", monthly_hint)
        assert monthly_hint and "ersten Montag im Monat" in monthly_hint, "Erwartet: Hinweis auf monatliches Muster"

        # Dedup: zweiter Aufruf im selben Kalendermonat -> kein Hinweis mehr.
        assert svc.get_monthly_routine_hint(now=now) is None, "Erwartet: kein zweiter Monats-Hinweis im selben Monat"
        print("OK: Monatliches Muster erkannt, Dedup pro Kalendermonat greift.")

        # get_predictive_hint() muss denselben Fall abdecken (frische Instanz,
        # damit das Dedup von eben nicht das Ergebnis verfaelscht).
        svc2 = RoutineService(log_path=svc._log_path)
        combined = svc2.get_predictive_hint(now=now)
        assert combined and "ersten Montag im Monat" in combined, "Erwartet: get_predictive_hint faellt auf Monatsmuster zurueck"
        print("OK: get_predictive_hint() liefert das Monatsmuster wenn kein woechentliches vorliegt.")

        # Anderer Wochentag im selben Monat: kein Monatsmuster erkennbar.
        other_now = _first_weekday_of_month(2026, 8, 1, 9)  # erster Dienstag im August
        assert svc.get_monthly_routine_hint(now=other_now) is None, "Erwartet: kein falsch-positiver Monats-Hinweis an anderem Wochentag"
        print("OK: kein falsch-positiver Monats-Hinweis an anderem Wochentag.")
