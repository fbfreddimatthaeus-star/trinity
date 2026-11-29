"""Verhalten beim Einstieg (Zieldatei Anhang D.5, 2026-11-09; Marketplace 5b, 2026-11-29).

Das Setup speichert nur Auswahlwerte in `settings.json` (`setup.behavior`: Anrede, Ton, Länge, Humor, optional ein
Name). Seit Schritt 5b sind sie Parameter des mitgelieferten Ausdrucksprofils `trinity.personality.standard`
(Nutzerkonfiguration, ADR 0005 Rangfolge 2): `ExtensionManager.expression()` liest sie, keine eigene Erweiterung mehr.
Der Name wird ein lokaler Gedächtnis-Fakt und geht nie in ein Profil (Regel 11). Nachträglich änderbar per
„Einrichtung öffnen“, das Standardprofil ist im Panel „Erweiterungen“ abschaltbar.

`apply()` beim Start:
- Migration: die alte Erweiterung `extensions/einrichtung-verhalten/` (bis 5a) kommt in den Papierkorb. Wirkte sie
  nicht (abgeschaltet oder ruhend), wird auch das Standardprofil abgeschaltet — die Antworten bleiben wie vorher.
- Eine neue Wahl (Prüfsumme in `setup.behavior_applied` geändert) schaltet das Standardprofil ein, wenn gerade kein
  Hauptprofil wirkt. Schaltet der Nutzer es danach aus, bleibt es aus.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any

from backend.services import config, extensions
from backend.services import extension_points as points

logger = logging.getLogger("trinity.setup_profile")

EXT_ID = "einrichtung-verhalten"            # alte Erweiterung bis Schritt 5a, nur noch für die Migration
STANDARD_ID = extensions.STANDARD_PROFILE
OPTIONS = points.PROFILE_OPTIONS
NAME_RE = re.compile(r"^[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ' .-]{0,39}$")

valid = points.profile_choices_valid
profile_text = points.profile_text


def clean_name(choices: dict) -> str:
    name = str(choices.get("name") or "").strip()
    return name if NAME_RE.match(name) else ""


def signature(choices: dict) -> str:
    data = {k: choices.get(k) for k in ("address", "tone", "length", "humor")} | {"name": clean_name(choices)}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _migrate(manager: extensions.ExtensionManager) -> str | None:
    """Alte Einrichtungs-Erweiterung in den Papierkorb (wiederherstellbar, `.trash`)."""
    if not (extensions.EXTENSIONS_DIR / EXT_ID).is_dir():
        return None
    was_live = any(e.id == EXT_ID for e in manager.active())
    ok, message = manager.delete(EXT_ID)
    if not ok:
        logger.warning("Alte Einrichtungs-Erweiterung bleibt: %s", message)
        return None
    if not was_live:
        manager.deactivate(STANDARD_ID)      # war aus: das Standardprofil bringt sie nicht zurück
    return f"Einrichtung jetzt im Standardprofil ({message})"


def apply(settings: dict, manager: extensions.ExtensionManager, memory=None) -> str | None:
    """Migration und neue Auswahl. Gibt eine kurze Meldung zurück (fürs Log) oder None, wenn nichts zu tun war."""
    messages = [m for m in (_migrate(manager),) if m]
    setup = config.get(settings, "setup", {}) or {}
    choices = setup.get("behavior")
    if not valid(choices) or setup.get("behavior_applied") == signature(choices):
        return "; ".join(messages) or None
    if manager.expression() is None:
        std = next((e for e in manager.scan() if e.id == STANDARD_ID and e.valid), None)
        ok, message = manager.activate(STANDARD_ID, std.fingerprint) if std else (False, "Standardprofil fehlt")
        if not ok:
            logger.warning("Standardprofil konnte nicht eingeschaltet werden: %s", message)
    name = clean_name(choices)
    previous = setup.get("behavior_name_noted") or ""
    if name and name != previous and memory is not None:
        try:
            memory.append_fact(f"Der Nutzer heißt {name}.", source="setup")
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein fehlender Fakt ist kein Startfehler
            logger.warning("Name konnte nicht als Fakt gespeichert werden: %s", exc)
    sig = signature(choices)
    config.update_settings({"setup": {"behavior_applied": sig, "behavior_name_noted": name}})
    if isinstance(settings.get("setup"), dict):
        settings["setup"].update({"behavior_applied": sig, "behavior_name_noted": name})
    return "; ".join(messages + ["Einrichtung übernommen"])
