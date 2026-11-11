"""Entwicklermodus für Trinity (Zieldatei 6.4, Regel ②; Nutzer-Auftrag 2026-11-10).

Ohne ihn legt die Selbstentwicklung nur Erweiterungen an (6.1, Kriterium 2). Mit ihm darf sie auch eine
Fehlerbehebung am Kern vorschlagen und nach Tests im Arbeitszweig und deiner Genehmigung übernehmen. Eingeschaltet wird
er nur vom Nutzer im HUD (Panel Settings): Warnung lesen, festen Satz eintippen, Zeitraum wählen. Er endet von selbst
nach dem Zeitraum oder mit „Ausschalten“. Gespeichert ist nur `dev_mode.until` in settings.json — die Datei ändert die
Selbstentwicklung nie (SELF_DEV_PROTECTED_PATHS), diese Datei hier auch nicht.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from backend.services.config import get as cfg_get

SENTENCE = "Ich erlaube Trinity Änderungen am Kern"
DURATIONS = (30, 60, 120, 240)          # Minuten
DEFAULT_MINUTES = 60
WARNING = (
    "Im Entwicklermodus darf Trinity bei einer Fehlerbehebung den eigenen Programmkern ändern statt nur Erweiterungen "
    "anzulegen. Das kann Trinity beschädigen. Ein Update überschreibt geänderte Kerndateien nicht: update.bat bricht "
    "dann ab und zeigt sie. Jede Änderung läuft weiter im Arbeitszweig, mit Tests, deiner Genehmigung per Telegram und "
    "Rücknahme. Gesperrt bleiben die Datenschleuse, der Freigabeprozess der Selbstentwicklung, identity.md und der "
    "Benchmark."
)
CORE_LOCKED = ("Diese Änderung betrifft den Kern — das geht nur im Entwicklermodus (Panel Settings → Entwicklermodus). "
               "Ohne ihn lege ich nur Erweiterungen an.")


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(timezone.utc)


def until(settings: dict | None) -> datetime | None:
    raw = cfg_get(settings or {}, "dev_mode.until", None)
    try:
        value = datetime.fromisoformat(str(raw)) if raw else None
    except ValueError:
        return None
    return value if value is not None and value.tzinfo is not None else None


def active(settings: dict | None, now: datetime | None = None) -> bool:
    end = until(settings)
    return end is not None and _now(now) < end


def info(settings: dict | None, now: datetime | None = None) -> dict:
    end = until(settings) if active(settings, now) else None
    return {
        "type": "dev_mode_info", "active": end is not None, "until": end.isoformat() if end else None,
        "minutes_left": -int(-(end - _now(now)).total_seconds() // 60) if end else 0,     # aufgerundet wie im HUD
        "sentence": SENTENCE, "warning": WARNING, "durations": list(DURATIONS), "default_minutes": DEFAULT_MINUTES,
    }


def enable_patch(sentence: object, minutes: object, now: datetime | None = None) -> tuple[dict | None, str]:
    """(Patch für settings.json, Meldung). Nur mit genau dem festen Satz und einem der festen Zeiträume."""
    typed = " ".join(str(sentence or "").split()).rstrip(".")
    if typed != SENTENCE:
        return None, f"Zum Einschalten genau diesen Satz eintippen: „{SENTENCE}“."
    if minutes not in DURATIONS:
        return None, "Unbekannter Zeitraum."
    start = _now(now)
    end = start + timedelta(minutes=int(minutes))
    patch = {"dev_mode": {"until": end.isoformat(), "since": start.isoformat(), "minutes": int(minutes)}}
    return patch, f"Entwicklermodus an — bis {end.astimezone():%H:%M} Uhr."


def disable_patch() -> dict:
    return {"dev_mode": {"until": None}}
