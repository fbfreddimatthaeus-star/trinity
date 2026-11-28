"""Verhalten beim Einstieg (Zieldatei Anhang D.5, 2026-11-09).

Das Setup speichert nur Auswahlwerte in `settings.json` (`setup.behavior`: Anrede, Ton, Länge, Humor, optional ein
Name). Beim Start macht das Backend daraus eine Verhaltens-Erweiterung (`extensions/einrichtung-verhalten/`, Typ
„behavior“) und aktiviert sie — Prüfung und Prompt-Sperre laufen wie bei jeder Erweiterung (extensions.load_extension).
Der Name wird ein lokaler Gedächtnis-Fakt. Nachträglich änderbar im Add-ons-Panel bzw. per „Einrichtung öffnen“.

Erneut angewendet wird nur, wenn sich die Auswahl geändert hat (`setup.behavior_applied` hält deren Prüfsumme) —
schaltet der Nutzer die Erweiterung im Panel aus, bleibt sie aus.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from typing import Any

from backend.services import config, extensions

logger = logging.getLogger("trinity.setup_profile")

EXT_ID = "einrichtung-verhalten"
OPTIONS = {"address": ("du", "sie"), "tone": ("locker", "sachlich"), "length": ("kurz", "ausfuehrlich")}
NAME_RE = re.compile(r"^[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ' .-]{0,39}$")

_TEXT = {
    ("address", "du"): "Sprich den Nutzer mit „du“ an.",
    ("address", "sie"): "Sprich den Nutzer mit „Sie“ an und bleib dabei, auch wenn er dich duzt.",
    ("tone", "locker"): "Ton: locker und freundlich, wie ein guter Bekannter.",
    ("tone", "sachlich"): "Ton: sachlich und ruhig, ohne Floskeln.",
    ("length", "kurz"): "Antworte kurz: meist ein bis drei Sätze, außer der Nutzer will mehr.",
    ("length", "ausfuehrlich"): "Antworte ausführlicher, in kurzen Absätzen, wenn es der Sache dient.",
    ("humor", True): "Ein trockener, kurzer Witz ist erlaubt, wenn er passt.",
    ("humor", False): "Keine Witze.",
}


def valid(choices: Any) -> bool:
    return (isinstance(choices, dict) and all(choices.get(k) in v for k, v in OPTIONS.items())
            and isinstance(choices.get("humor"), bool))


def clean_name(choices: dict) -> str:
    name = str(choices.get("name") or "").strip()
    return name if NAME_RE.match(name) else ""


def profile_text(choices: dict) -> str:
    """Fester Text aus der Auswahl — keine Modellausgabe, kein Freitext des Nutzers (D.5)."""
    return " ".join(_TEXT[(key, choices[key])] for key in ("address", "tone", "length", "humor"))


def signature(choices: dict) -> str:
    data = {k: choices.get(k) for k in ("address", "tone", "length", "humor")} | {"name": clean_name(choices)}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _write_extension(choices: dict) -> extensions.Extension:
    folder = extensions.EXTENSIONS_DIR / EXT_ID
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {
        "id": EXT_ID, "name": "Verhalten aus der Einrichtung", "version": "1.0.0", "origin": "self", "type": "behavior",
        "description": "Anrede, Ton, Länge und Humor, wie im Einrichtungsassistenten gewählt.",
        "permissions": ["prompt.profile"], "data_access": [], "network": [], "depends": [],
    }
    for name, content in (("profile.md", profile_text(choices)),
                          ("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))):
        tmp = folder / f"{name}.tmp"
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, folder / name)
    return extensions.load_extension(folder)


def apply(settings: dict, manager: extensions.ExtensionManager, memory=None) -> str | None:
    """Wendet eine neue Auswahl an. Gibt eine kurze Meldung zurück (fürs Log) oder None, wenn nichts zu tun war."""
    setup = config.get(settings, "setup", {}) or {}
    choices = setup.get("behavior")
    if not valid(choices):
        return None
    sig = signature(choices)
    if setup.get("behavior_applied") == sig:
        return None
    ext = _write_extension(choices)
    if not ext.valid:
        logger.warning("Verhaltens-Erweiterung aus der Einrichtung abgelehnt: %s", "; ".join(ext.errors))
        return None
    ok, message = manager.activate(EXT_ID, ext.fingerprint, choose=True)   # die Einrichtung ist die Wahl des Nutzers
    if not ok:
        logger.warning("Verhaltens-Erweiterung konnte nicht aktiviert werden: %s", message)
        return None
    name = clean_name(choices)
    previous = setup.get("behavior_name_noted") or ""
    if name and name != previous and memory is not None:
        try:
            memory.append_fact(f"Der Nutzer heißt {name}.", source="setup")
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein fehlender Fakt ist kein Startfehler
            logger.warning("Name konnte nicht als Fakt gespeichert werden: %s", exc)
    config.update_settings({"setup": {"behavior_applied": sig, "behavior_name_noted": name}})
    return message
