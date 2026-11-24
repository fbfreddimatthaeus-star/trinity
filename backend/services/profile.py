"""Persönliches Profil (Zieldatei 8.4, 58.1; Produktreife Schritt 5g, PROTOTYP): Geburtsdatum freiwillig, die
Altersgruppe wird daraus abgeleitet.

- Verschlüsselt (Fernet aus `cryptography`, schon im Projekt) in `profile.enc` neben settings.json. Den Schlüssel hält
  nur der Schlüsselspeicher (keystore.py, „Trinity/profile.key“), nie eine Datei.
- Kein Modell, kein Agent und kein Log sieht das Geburtsdatum. Protokolliert wird nur, dass sich etwas geändert hat.
- Selbstauskunft: nichts davon ist verifiziert, weder das Alter noch eine elterliche Einwilligung.
- Keine Übernahme aus settings.json (Nutzer-Entscheidung 4b). `setup.age_group` bleibt der Rückfall ohne Profil.
- Mit Eltern-PIN brauchen Ändern und Löschen die PIN. Ein Geburtsdatum unter 18 schaltet den Junior-Modus ein, nie aus.

Grenze wie in junior.py: Wer Dateien von Hand löscht, umgeht das. Die Verschlüsselung schützt vor dem Lesen.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from backend.services import junior, keystore
from backend.services.config import get as cfg_get

FILE_NAME = "profile.enc"
KEY_NAME = "profile.key"
MAX_AGE = 120
SELF_REPORT = ("Selbstauskunft: Trinity prüft das nicht. Das ist keine verifizierte Altersangabe und kein Nachweis "
               "einer elterlichen Einwilligung.")


def age_group(birth: date, today: date) -> str:
    """Am Geburtstag zählt das neue Jahr. Wer am 29.02. geboren ist, wird in Nicht-Schaltjahren am 01.03. älter."""
    years = today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
    return "u16" if years < 16 else "16-17" if years < 18 else "18+"


def parse_birth(text, today: date) -> tuple[date | None, str]:
    try:
        birth = date.fromisoformat(str(text or "").strip())
    except ValueError:
        return None, "Bitte ein Datum wie 2009-04-30 angeben."
    if birth > today:
        return None, "Das Geburtsdatum liegt in der Zukunft."
    if today.year - birth.year > MAX_AGE:
        return None, f"Das Geburtsdatum liegt mehr als {MAX_AGE} Jahre zurück."
    return birth, ""


def _fernet(create: bool):
    from cryptography.fernet import Fernet

    key = keystore.secret_get(KEY_NAME)
    if key is None and create:
        key = Fernet.generate_key().decode("ascii")
        if not keystore.secret_set(KEY_NAME, key):
            return None
    try:
        return Fernet(key.encode("ascii")) if key else None
    except ValueError:
        return None


def load(path: Path) -> tuple[dict | None, str]:
    """({} ohne Profil | Daten, "") oder (None, Fehler). Nie eine Exception."""
    from cryptography.fernet import InvalidToken

    if not path.exists():
        return {}, ""
    fernet = _fernet(create=False)
    if fernet is None:
        return None, "Der Schlüssel fehlt, das Profil ist nicht lesbar. Löschen legt es neu an."
    try:
        data = json.loads(fernet.decrypt(path.read_bytes()).decode("utf-8"))
    except (InvalidToken, ValueError, OSError):
        return None, "Das Profil ist nicht lesbar. Löschen legt es neu an."
    return (data if isinstance(data, dict) else {}), ""


def save(path: Path, data: dict) -> bool:
    fernet = _fernet(create=True)
    if fernet is None:
        return False
    temp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp.write_bytes(fernet.encrypt(json.dumps(data, ensure_ascii=False).encode("utf-8")))
        temp.replace(path)
        return True
    except OSError:
        return False


def effective(settings: dict | None, data: dict | None, today: date) -> tuple[str | None, str | None]:
    """(Altersgruppe, Quelle). Das Geburtsdatum geht der Auswahl aus dem Setup vor; ohne beides kein Alter."""
    birth, _error = parse_birth((data or {}).get("birth_date"), today)
    if birth is not None:
        return age_group(birth, today), "birth_date"
    chosen = cfg_get(settings or {}, "setup.age_group", None)
    return (chosen, "setup") if chosen in junior.AGE_GROUPS else (None, None)


def info(settings: dict | None, path: Path, today: date) -> dict:
    data, error = load(path)
    group, source = effective(settings, data, today)
    return {"type": "profile_info", "ok": not error, "error": error, "birth_date": (data or {}).get("birth_date"),
            "age_group": group, "source": source, "self_report": SELF_REPORT, "keystore": keystore.available(),
            "pin_set": junior.pin_set(settings)}


def _pin_ok(settings: dict | None, data: dict) -> tuple[bool, str]:
    return junior.verify_pin(settings, str(data.get("pin") or "")) if junior.pin_set(settings) else (True, "")


def change(settings: dict | None, path: Path, data: dict, today: date) -> tuple[bool, str, dict | None]:
    """Geburtsdatum speichern: (ok, Meldung, Patch für settings.json oder None)."""
    ok, message = _pin_ok(settings, data)
    if not ok:
        return False, message, None
    birth, error = parse_birth(data.get("birth_date"), today)
    if birth is None:
        return False, error, None
    group = age_group(birth, today)
    if group == "u16" and not junior.pin_set(settings):
        return False, "Unter 16 nur über die Einrichtung: mit Einwilligung eines Elternteils und Eltern-PIN.", None
    if not keystore.available():
        return False, "Ohne Schlüsselspeicher kein verschlüsseltes Profil, nichts gespeichert.", None
    current, error = load(path)
    if current is None:
        return False, error, None
    if not save(path, {**current, "birth_date": birth.isoformat()}):
        return False, "Speichern fehlgeschlagen.", None
    if group != "18+" and not junior.enabled(settings):
        return True, "Gespeichert. Unter 18: Der Junior-Modus ist jetzt an.", {"junior": {"enabled": True}}
    return True, "Gespeichert.", None


def remove(settings: dict | None, path: Path, data: dict) -> tuple[bool, str]:
    ok, message = _pin_ok(settings, data)
    if not ok:
        return False, message
    try:
        path.unlink(missing_ok=True)
    except OSError:
        return False, "Löschen fehlgeschlagen."
    keystore.secret_delete(KEY_NAME)     # ohne Datei ist der Schlüssel wertlos; fehlt er schon, ist das kein Fehler
    return True, "Profil gelöscht. Es gilt wieder die Auswahl aus dem Setup."


def export(path: Path) -> dict:
    data, error = load(path)
    return {"type": "profile_export", "ok": not error, "error": error, "profile": data or {},
            "self_report": SELF_REPORT}
