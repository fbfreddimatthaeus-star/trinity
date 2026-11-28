"""Produktreife Schritt 5e (Zieldatei 46.7, PROTOTYP): System Health. Jeder Status hat Zeitpunkt, Stufe, Ursache,
betroffene Funktion und nächsten Schritt; Unbekanntes und Veraltetes stehen nie als „In Ordnung“ da; nur lesend,
nie ein Key. Alles in tmp_path, Ollama und Backups gemockt."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock

from backend.services import health, provider_tests
from backend.tests.test_main_longterm import ask, make_core

NOW = datetime(2026, 11, 25, 12, 0, 0)


def _at(**delta) -> str:
    return (NOW - timedelta(**delta)).isoformat(timespec="seconds")


def test_unknown_or_stale_is_never_ok():
    base = {"name": "groq", "label": "Groq", "key_set": True, "enabled": True, "sdk_available": True}
    never = health.providers([base], {}, NOW)[0]
    assert never["level"] == health.UNKNOWN and never["checked_at"] is None and never["next_step"]
    fresh = health.providers([base], {"groq": {"ok": True, "at": _at(days=1)}}, NOW)[0]
    old = health.providers([base], {"groq": {"ok": True, "at": _at(days=8)}}, NOW)[0]
    assert fresh["level"] == health.OK and old["level"] == health.UNKNOWN and "älter als 7 Tage" in old["cause"]
    failed = health.providers([base], {"groq": {"ok": False, "at": _at(hours=1), "kind": "auth"}}, NOW)[0]
    assert failed["level"] == health.WARNING and "(auth)" in failed["cause"]
    # nicht eingerichtete Anbieter tauchen nicht auf
    assert health.providers([{**base, "key_set": False}], {}, NOW) == []
    assert health.version({"version": "1.0"}, None, NOW)["level"] == health.UNKNOWN
    assert health.version({"version": "1.0"}, {"at": _at(days=3)}, NOW)["level"] == health.UNKNOWN
    assert health.version({"version": "1.0"}, {"at": _at(hours=3)}, NOW)["level"] == health.OK
    assert health.ram("ok", None, NOW)["level"] == health.UNKNOWN


def test_connections_warn_without_token_and_explain_a_local_only_dashboard():
    """Marketplace Schritt 3a (ADR 0006 Punkt 1)."""
    assert health.connections(True, "", NOW)["level"] == health.OK
    off = health.connections(False, "", NOW)
    assert off["level"] == health.WARNING and "require_token" in off["next_step"]
    assert "kritische Aktionen" in off["affects"] and "gesperrt" in off["affects"]     # Schritt 3b
    local = health.connections(True, "Die Anmeldung ist aus.", NOW)
    assert local["level"] == health.INFO and local["cause"] == "Die Anmeldung ist aus."


def test_backup_needs_a_fresh_checked_copy():
    newest = [{"name": "b.zip", "created": _at(days=2)}]
    assert health.backup(True, [], None, NOW)["level"] == health.WARNING
    assert health.backup(True, newest, None, NOW)["level"] == health.UNKNOWN
    assert health.backup(True, newest, {"name": "alt.zip", "ok": True, "at": _at(hours=1)}, NOW)["level"] == health.UNKNOWN
    assert health.backup(True, newest, {"name": "b.zip", "ok": False, "at": _at(hours=1)}, NOW)["level"] == health.CRITICAL
    assert health.backup(True, newest, {"name": "b.zip", "ok": True, "at": _at(hours=1)}, NOW)["level"] == health.OK
    old = [{"name": "b.zip", "created": _at(days=31)}]
    assert health.backup(True, old, {"name": "b.zip", "ok": True, "at": _at(hours=1)}, NOW)["level"] == health.WARNING


def test_ollama_states_and_order_by_urgency():
    down = health.ollama({"enabled": True, "reachable": False}, "qwen2.5:7b", NOW)
    missing = health.ollama({"enabled": True, "reachable": True, "models": ["llama3.1:8b"]}, "qwen2.5:7b", NOW)
    up = health.ollama({"enabled": True, "reachable": True, "models": ["qwen2.5:7b"]}, "qwen2.5:7b", NOW)
    assert down["level"] == missing["level"] == health.CRITICAL and up["level"] == health.OK
    for entry in (down, missing):
        assert entry["cause"] and entry["affects"] and entry["next_step"] and entry["checked_at"]
    info = health.ollama({"enabled": False}, "qwen2.5:7b", NOW)
    unknown = health.ram("ok", None, NOW)
    warn = health.ram("low", 1.5, NOW)
    result = health.report([up, info, unknown, warn, down], NOW)
    assert [i["level"] for i in result["items"]] == ["critical", "warning", "unknown", "info", "ok"]
    assert result["counts"]["critical"] == 1 and result["checked_at"] == NOW.isoformat(timespec="seconds")
    assert {i["level_label"] for i in result["items"]} == {"Kritisch", "Warnung", "Unbekannt", "Information", "In Ordnung"}


def test_health_get_reads_only_and_never_shows_a_key(tmp_path, monkeypatch):
    monkeypatch.setattr(provider_tests, "STATE_PATH", tmp_path / "provider_tests.json")
    (tmp_path / "vault").mkdir()
    core = make_core(tmp_path)
    core.local.health = MagicMock(return_value={"enabled": True, "reachable": False, "models": []})
    core.cloud.status = MagicMock(return_value=[{"name": "groq", "label": "Groq", "key_set": True, "enabled": True,
                                                 "sdk_available": True, "api_key": "gsk_GEHEIM123"}])
    core.backup.list = MagicMock(return_value=[])
    core.backup.check = MagicMock(return_value={"ok": True})
    reply = ask(core, {"type": "health_get"})[0]
    assert reply["type"] == "health_info" and "gsk_GEHEIM123" not in json.dumps(reply)
    by_key = {i["key"]: i for i in reply["items"]}
    assert reply["items"][0]["key"] == "ollama" and by_key["ollama"]["level"] == "critical"
    assert by_key["provider:groq"]["level"] == "unknown" and by_key["vault"]["level"] == "ok"
    assert {"ollama", "vault", "disk", "ram", "tasks", "backup", "version"} <= set(by_key)
    for entry in reply["items"]:
        assert set(entry) == {"key", "label", "level", "level_label", "checked_at", "value", "cause", "affects", "next_step"}
        assert entry["level"] == "ok" or entry["level"] == "info" or entry["next_step"], entry
    core.local.health.assert_called_once()     # ein Blick auf die Modell-Liste, kein Modell geladen
    # Prüf-Knopf im Panel Sicherung: die letzte Prüfung landet im Speicher für den Systemzustand
    ask(core, {"type": "backup_check", "name": "b.zip"})
    assert core._backup_last_check["name"] == "b.zip" and core._backup_last_check["ok"] is True
