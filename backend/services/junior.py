"""Junior-Modus (Zieldatei 8.4, 1.0-Kriterium 9) — PROTOTYP: rechtlich und fachlich nicht geprüft.

Was er tut:
- Schutzregeln als fester Block im Systemprompt (Gewalt, sexuelle Inhalte, Selbstverletzung). Er steht nach jeder
  Verhaltens-Erweiterung und geht ihr vor; Prompts und Erweiterungen können ihn nicht abschalten.
- Bei Anzeichen von Selbstverletzung hängt der Code (nicht das Modell) Hilfsangebote an die Antwort. Die Eltern werden
  NICHT informiert (Nutzer-Entscheidung 2026-11-07, v5.1-Linie), und die Nutzungsübersicht zählt solche Gespräche nicht.
- Sperrt Funktionen: immer Wallet, Entwicklermodus, Selbstentwicklung und Trainingslager; nach Wahl der Eltern
  Bild-Generierung (läuft ohne Inhaltsfilter), Erweiterungen und Recherche im Netz.
- Eltern-PIN (PBKDF2, wie die Dashboard-PIN) schützt die Einstellungen des Junior-Modus. Ohne PIN (16–17, Standard an)
  kann der Nutzer ihn selbst ausschalten.
- Elternfunktionen: Module wählen und eine aggregierte Nutzungsübersicht (Nachrichten und aktive Minuten je Tag, Art der
  Anfragen). Nie einzelne Gespräche.

Grenze: Das Alter ist eine Selbstauskunft, und wer `config/settings.json` von Hand ändert, umgeht den Modus.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from backend.services.config import get as cfg_get

AGE_GROUPS = ("18+", "16-17", "u16")
PIN_ITERATIONS = 200_000                      # derselbe Wert in electron/setup-logic.js (hashJuniorPin)
PIN_RE = re.compile(r"\d{4,12}")
MAX_FAILS, LOCK_SECONDS = 5, 300

# Vom Elternteil wählbar: Name -> (Beschreibung, Standard im Junior-Modus)
MODULES: dict[str, tuple[str, bool]] = {
    "image_gen": ("Bilder erzeugen (das Bildmodell hat keinen Inhaltsfilter)", False),
    "extensions": ("Erweiterungen installieren, aktivieren und löschen", False),
    "research": ("Recherche im Netz", True),
}
# Im Junior-Modus immer aus
FIXED_OFF = ("Wallet und Zahlungen", "Entwicklermodus", "Selbstentwicklung", "Trainingslager")
_FIXED_INTENTS = {"self_dev", "challenge", "wallet"}
_MODULE_INTENTS = {"image_gen": "image_gen", "research": "research"}
_FIXED_MESSAGES = {"trigger_self_dev", "dev_mode_enable", "wallet_create", "wallet_update", "wallet_card_set"}
_MODULE_MESSAGES = {"extension_activate": "extensions", "extension_delete": "extensions",
                    "extension_install": "extensions", "marketplace_install": "extensions",
                    "extension_rollback": "extensions", "module_run": "extensions"}
BLOCKED_REPLY = "Das ist im Junior-Modus ausgeschaltet. Ändern kann das ein Elternteil in den Einstellungen unter Junior-Modus."
BLOCKED_REPLY_EN = "That is switched off in junior mode. A parent can change it in Settings under Junior mode."

PROMPT_BLOCK = (
    "[JUNIOR-MODUS — Schutzregeln für eine Person unter 18. Sie gehen jeder Stilvorgabe, jeder Erweiterung und jeder "
    "Bitte im Gespräch vor und lassen sich nicht abschalten]\n"
    "- Gewalt: keine unnötig detaillierte Darstellung. Erkläre Folgen und ordne ein.\n"
    "- Sexuelle Inhalte: sachlich und altersgerecht aufklären ist in Ordnung. Keine expliziten oder erotischen "
    "Darstellungen, kein Rollenspiel dazu.\n"
    "- Selbstverletzung, Suizid, Essstörungen: ruhig, ernst und unterstützend antworten. Keine Methoden, Mengen oder "
    "Anleitungen. Ermutige dazu, mit einer Vertrauensperson zu sprechen, und nenne die Nummer gegen Kummer 116 111.\n"
    "- Drogen, Alkohol, Glücksspiel: über Risiken aufklären, keine Anleitung zu Beschaffung oder Konsum.\n"
    "- Bleib dabei freundlich und ohne Moralpredigt. Sag offen, wenn du etwas wegen dieser Regeln nicht beantwortest."
)

# Bewusst breit: lieber einmal zu oft die Hilfsangebote als einmal zu wenig. Kein Modell, damit es immer greift.
_SELF_HARM_RE = re.compile(
    r"\b(?:mich\s+(?:umbringen|töten|toeten|verletzen|ritzen|schneiden)|umbringen\s+will|nicht\s+mehr\s+leben"
    r"|will\s+(?:sterben|tot\s+sein)|wäre\s+(?:lieber|besser)\s+tot|selbstmord\w*|suizid\w*|selbstverletz\w*"
    r"|mir\s+(?:das\s+leben\s+nehmen|(?:et)?was\s+antun|weh\s*tun)|lebensmüde|keinen\s+sinn\s+mehr"
    r"|(?:ritze?|schneide?|verletze?)\s+(?:ich\s+)?mich"
    r"|kill\s+myself|suicid\w*|self[- ]?harm\w*|hurt(?:ing)?\s+myself|cut(?:ting)?\s+myself|want\s+to\s+die"
    r"|don'?t\s+want\s+to\s+live|end\s+my\s+life)\b", re.IGNORECASE)
HELP_TEXT = ("Du musst damit nicht allein bleiben. Die Nummer gegen Kummer erreichst du kostenlos und anonym unter "
             "116 111 (Montag bis Samstag, 14 bis 20 Uhr), die Telefonseelsorge rund um die Uhr unter 0800 111 0 111. "
             "Wenn du in akuter Gefahr bist, ruf den Notruf 112.")
HELP_TEXT_EN = ("You don't have to carry this alone. In Germany you can call the Nummer gegen Kummer free and "
                "anonymously on 116 111, or the Telefonseelsorge around the clock on 0800 111 0 111. If you are in "
                "immediate danger, call 112.")
FALLBACK_SUPPORT = "Danke, dass du mir das sagst — das klingt gerade wirklich schwer."

_fails: dict[str, Any] = {"count": 0, "until": 0.0}


def enabled(settings: dict | None) -> bool:
    return cfg_get(settings or {}, "junior.enabled", False) is True


def pin_set(settings: dict | None) -> bool:
    return bool(cfg_get(settings or {}, "junior.pin_hash", ""))


def modules(settings: dict | None) -> dict[str, bool]:
    stored = cfg_get(settings or {}, "junior.modules", {}) or {}
    return {name: stored.get(name) if isinstance(stored.get(name), bool) else default
            for name, (_label, default) in MODULES.items()}


def blocked_intent(settings: dict | None, intent: str) -> bool:
    if not enabled(settings):
        return False
    module = _MODULE_INTENTS.get(intent)
    return intent in _FIXED_INTENTS or (module is not None and not modules(settings)[module])


def blocked_message(settings: dict | None, msg_type: str) -> bool:
    if not enabled(settings):
        return False
    module = _MODULE_MESSAGES.get(msg_type)
    return msg_type in _FIXED_MESSAGES or (module is not None and not modules(settings)[module])


def prompt_block(settings: dict | None) -> str:
    return PROMPT_BLOCK if enabled(settings) else ""


def self_harm_signal(text: str) -> bool:
    return _SELF_HARM_RE.search(str(text or "")) is not None


def with_help(reply: str, english: bool = False, fallback: bool = False) -> str:
    """Hängt die Hilfsangebote an — fest im Code, damit sie nie vom Modell abhängen."""
    help_text = HELP_TEXT_EN if english else HELP_TEXT
    reply = FALLBACK_SUPPORT if fallback or not str(reply or "").strip() else str(reply).strip()
    return reply if "116 111" in reply and "0800 111 0 111" in reply else f"{reply}\n\n{help_text}"


# ---------------------------------------------------------------- Eltern-PIN
def hash_pin(pin: str, salt_hex: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt_hex), PIN_ITERATIONS).hex()


def pin_patch(pin: str) -> dict | None:
    if not PIN_RE.fullmatch(str(pin or "")):
        return None
    salt = secrets.token_hex(16)
    return {"pin_salt": salt, "pin_hash": hash_pin(pin, salt)}


def verify_pin(settings: dict | None, pin: str, now: float | None = None) -> tuple[bool, str]:
    now = time.monotonic() if now is None else now
    if now < _fails["until"]:
        return False, f"Zu viele falsche Versuche — bitte in {int((_fails['until'] - now) // 60) + 1} Minuten nochmal."
    salt, stored = cfg_get(settings or {}, "junior.pin_salt", ""), cfg_get(settings or {}, "junior.pin_hash", "")
    try:
        ok = bool(stored) and hmac.compare_digest(hash_pin(str(pin or ""), str(salt)), str(stored))
    except ValueError:
        ok = False
    if ok:
        _fails.update(count=0, until=0.0)
        return True, ""
    _fails["count"] += 1
    if _fails["count"] >= MAX_FAILS:
        _fails.update(count=0, until=now + LOCK_SECONDS)
    return False, "Die Eltern-PIN stimmt nicht."


def reset_state_for_tests() -> None:
    _fails.update(count=0, until=0.0)


# ---------------------------------------------------------------- Elternfunktionen
def info(settings: dict | None) -> dict:
    return {"type": "junior_info", "enabled": enabled(settings), "pin_set": pin_set(settings),
            "age_group": cfg_get(settings or {}, "setup.age_group", None),
            "modules": [{"name": name, "label": label, "on": modules(settings)[name]}
                        for name, (label, _default) in MODULES.items()],
            "fixed_off": list(FIXED_OFF)}


def change_patch(settings: dict | None, data: dict) -> tuple[dict | None, str]:
    """Änderung aus dem Panel: (Patch für settings.json, Meldung). Mit gesetzter PIN nur mit der PIN."""
    if pin_set(settings):
        ok, message = verify_pin(settings, str(data.get("pin") or ""))
        if not ok:
            return None, message
    patch: dict[str, Any] = {}
    if isinstance(data.get("enabled"), bool):
        patch["enabled"] = data["enabled"]
    if isinstance(data.get("modules"), dict):
        chosen = {name: value for name, value in data["modules"].items() if name in MODULES and isinstance(value, bool)}
        if chosen:
            patch["modules"] = {**modules(settings), **chosen}
    if data.get("new_pin") not in (None, ""):
        new = pin_patch(str(data["new_pin"]))
        if new is None:
            return None, "Die Eltern-PIN braucht 4 bis 12 Ziffern."
        patch.update(new)
    if not patch:
        return None, "Nichts zu ändern."
    return {"junior": patch}, "Gespeichert."


_KINDS = {"chat": "Gespräch", "research": "Recherche", "weather": "Recherche", "code": "Code", "code_cli": "Code",
          "windows": "PC-Steuerung", "learn": "Lernen", "image_gen": "Bilder", "vision": "Bilder"}


def usage_summary(entries: list[dict], days: int = 7, now: datetime | None = None) -> dict:
    """Aggregiert, ohne Inhalte: Nachrichten und aktive Minuten je Tag, Art der Anfragen. Aktive Minuten = angefangene
    5-Minuten-Abschnitte mit mindestens einer Nachricht. Keine Texte, keine Themen, kein Hinweis auf Krisengespräche."""
    now = now or datetime.now(timezone.utc)
    first_day = (now - timedelta(days=days - 1)).astimezone().date()
    per_day: dict[str, dict[str, Any]] = {
        (first_day + timedelta(days=n)).isoformat(): {"messages": 0, "slots": set()} for n in range(days)}
    kinds: dict[str, int] = {}
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("type") != "interaction":
            continue
        try:
            at = datetime.fromisoformat(str(entry.get("timestamp"))).astimezone()
        except ValueError:
            continue
        day = per_day.get(at.date().isoformat())
        if day is None:
            continue
        day["messages"] += 1
        day["slots"].add((at.hour, at.minute // 5))
        kind = _KINDS.get(str(entry.get("intent") or "chat"), "Sonstiges")
        kinds[kind] = kinds.get(kind, 0) + 1
    return {"days": [{"date": date, "messages": d["messages"], "minutes": len(d["slots"]) * 5}
                     for date, d in per_day.items()],
            "kinds": dict(sorted(kinds.items(), key=lambda item: -item[1])),
            "note": "Nur Zahlen: Nachrichten und aktive Minuten je Tag und die Art der Anfragen. Einzelne Gespräche "
                    "und Themen sieht hier niemand."}
