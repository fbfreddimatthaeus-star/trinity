"""Funktionstest am Ende des Setups (Zieldatei 27.1 Punkt 10, 2026-11-18).

Nur lokale Prüfungen: kein Cloud-Aufruf, kein zweites Modell neben dem Hauptmodell (16 GB RAM), kein Pfad in der
Antwort. Jede Prüfung liefert ok = True (geht), False (geht nicht, mit Hinweis) oder None (nicht geprüft).
„Bereit“ heißt: keine Pflicht-Prüfung (Ollama, Hauptmodell, Gedächtnis) ist gescheitert. Stimme und Mikrofon sind
freiwillig, Schreiben im Chat geht immer.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from backend.services.local_llm_service import LocalLLMError, model_installed

PROMPT = "Antworte nur mit dem Wort: bereit"
ANSWER_TIMEOUT_S = 120   # der erste Aufruf lädt das Modell, auf langsamen PCs dauert das
REQUIRED = ("ollama", "model", "vault")
_MODEL_FAILURE = {
    "timeout": "antwortet nicht innerhalb von 2 Minuten",
    "memory": "zu wenig freier Arbeitsspeicher, bitte andere Programme schließen",
    "unreachable": "Ollama antwortet nicht",
    "model_missing": "fehlt, laden im Schritt Hardware oder im Panel „Models“",
}


def _check(check_id: str, label: str, ok: bool | None, detail: str) -> dict:
    return {"id": check_id, "label": label, "ok": ok, "detail": detail}


def _ollama(health: dict) -> dict:
    label = "Lokale Modelle (Ollama)"
    if not health.get("enabled"):
        return _check("ollama", label, None, "ausgeschaltet")
    if health.get("reachable"):
        return _check("ollama", label, True, "läuft")
    return _check("ollama", label, False, "nicht erreichbar, Ollama starten oder im Schritt Hardware installieren")


def _model(local, model: str, health: dict) -> dict:
    label = "Hauptmodell antwortet"
    if not health.get("reachable"):
        return _check("model", label, None, "nicht geprüft, Ollama läuft nicht")
    if not model_installed(model, health.get("models") or []):
        return _check("model", label, False, f"„{model}“ ist nicht geladen, laden im Schritt Hardware oder im Panel „Models“")
    started = time.monotonic()
    try:
        answer = local.ask(model, "", [{"role": "user", "content": PROMPT}], task_type="setup_check",
                           timeout=ANSWER_TIMEOUT_S, options={"num_predict": 8})
    except LocalLLMError as exc:
        return _check("model", label, False, f"„{model}“ {_MODEL_FAILURE.get(exc.kind, 'antwortet nicht, Details im Log')}")
    if not str(answer or "").strip():
        return _check("model", label, False, f"„{model}“ gibt eine leere Antwort")
    return _check("model", label, True, f"„{model}“ antwortet ({time.monotonic() - started:.0f} s)")


def _voice(tts) -> dict:
    label = "Sprachausgabe"
    ready = tts.engine_ready()
    if ready is None:
        return _check("voice", label, None, "XTTS wird erst beim ersten Sprechen geladen")
    if ready:
        return _check("voice", label, True, "bereit")
    return _check("voice", label, False, "gewählte Stimme nicht ladbar, die Windows-Stimme spricht als Ersatz")


def _microphone(mic_ok: bool) -> dict:
    if mic_ok:
        return _check("microphone", "Mikrofon", True, "erkannt")
    return _check("microphone", "Mikrofon", False, "kein Mikrofon erkannt, Schreiben geht immer")


def _vault(vault: Path | None) -> dict:
    label = "Gedächtnis-Ordner"
    if vault is not None and vault.is_dir() and os.access(vault, os.W_OK):
        return _check("vault", label, True, "beschreibbar")
    return _check("vault", label, False, ("fehlt oder ist schreibgeschützt, einen anderen wählen: "
                                                "Trinity-Symbol im Infobereich → „Einrichtung öffnen…“"))


def run(*, local, model: str, tts, mic_ok: bool, vault: Path | None) -> dict:
    health = local.health()
    checks = [_ollama(health), _model(local, model, health), _voice(tts), _microphone(mic_ok), _vault(vault)]
    ready = all(c["ok"] is not False for c in checks if c["id"] in REQUIRED)
    return {"checks": checks, "ready": ready}
