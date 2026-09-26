"""
Tests für run_supervised.py — der Crash-Loop-Schutz (Nutzer-Entscheidung:
automatischer Rollback statt nur manuellem Eingriff). Testet die reinen
Entscheidungsfunktionen isoliert sowie die komplette main()-Schleife mit
gemocktem subprocess.call (nie ein echtes backend.main gestartet).
"""
from __future__ import annotations

import json
import os
import time
from unittest.mock import patch

import pytest

from backend import run_supervised as rs

# Vor der autouse-Fixture sichern: sie ersetzt rs._port_in_use in jedem Test.
_ORIGINAL_PORT_IN_USE = rs._port_in_use


@pytest.fixture(autouse=True)
def isolated_marker(tmp_path, monkeypatch):
    monkeypatch.setattr(rs, "LAST_DEPLOY_MARKER", tmp_path / "last_deploy.json")
    monkeypatch.setattr(rs, "OBSERVATION_MARKER", tmp_path / "observation.json")
    # Beta-Vorbereitung 1.5: nie die echte config/settings.json lesen (kann
    # `supervisor.*`/Telegram-Zugangsdaten enthalten) und nie echt warten
    # (3s Neustart-Pause x mehrere Abstürze wären sonst Minuten Testlaufzeit).
    monkeypatch.setattr(rs, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(rs, "_sleep", lambda _seconds: None)
    # Läuft auf der Testmaschine gerade ein ECHTES Trinity-Backend (Port 8765),
    # würde der neue Start-Check main() sofort beenden — die Tests sollen nie
    # vom Zustand der Maschine abhängen.
    monkeypatch.setattr(rs, "_port_in_use", lambda _port: False)
    yield


def test_is_deploy_related_false_without_marker():
    assert rs._is_deploy_related(None) is False


def test_is_deploy_related_true_within_window():
    assert rs._is_deploy_related({"deployed_at_epoch": time.time() - 10}) is True


def test_is_deploy_related_false_outside_window():
    old = time.time() - rs.DEPLOY_RELEVANCE_WINDOW_SECONDS - 60
    assert rs._is_deploy_related({"deployed_at_epoch": old}) is False


def test_marker_write_read_clear_round_trip():
    assert rs._read_last_deploy() is None
    rs.LAST_DEPLOY_MARKER.write_text('{"commit_sha": "abc123", "deployed_at_epoch": 1.0}', encoding="utf-8")
    data = rs._read_last_deploy()
    assert data["commit_sha"] == "abc123"
    rs._clear_last_deploy()
    assert rs._read_last_deploy() is None


def test_clean_exit_stops_loop_without_restart():
    with patch("backend.run_supervised.subprocess.call", return_value=0) as mock_call:
        rs.main()
    assert mock_call.call_count == 1


def test_subprocess_gets_pythonunbuffered_env_var():
    """STATUS.md 'Bekannte Probleme': gepufferter stdout hat echte Logzeilen
    verschluckt, wenn backend.main nicht an ein Terminal geht — der
    Supervisor muss PYTHONUNBUFFERED=1 setzen, ohne das eigene os.environ
    zu mutieren (echte laufende Umgebungsvariablen bleiben unangetastet)."""
    original_environ = dict(os.environ)
    with patch("backend.run_supervised.subprocess.call", return_value=0) as mock_call:
        rs.main()
    assert mock_call.call_args.kwargs["env"]["PYTHONUNBUFFERED"] == "1"
    assert os.environ == original_environ  # eigener Prozess unangetastet


def test_restart_exit_code_loops_until_clean_exit():
    with patch("backend.run_supervised.subprocess.call", side_effect=[rs.RESTART_EXIT_CODE, rs.RESTART_EXIT_CODE, 0]) as mock_call:
        rs.main()
    assert mock_call.call_count == 3


def test_crash_without_deploy_marker_restarts_automatically_until_limit():
    """Beta 1.5: ein Absturz OHNE Deploy-Bezug wird jetzt neu gestartet (früher
    bewusst nicht). Nach dem 1. Absturz + 5 Neustartversuchen (= 6 Aufrufe)
    gibt der Supervisor auf und meldet Exit-Code 1."""
    with patch("backend.run_supervised.subprocess.call", return_value=1) as mock_call, \
         patch("backend.run_supervised._send_telegram_alert") as mock_alert:
        result = rs.main()
    assert mock_call.call_count == rs.DEFAULT_MAX_RESTARTS + 1
    assert result == 1
    mock_alert.assert_called_once()


def test_crash_then_recovery_stops_cleanly_without_alert():
    with patch("backend.run_supervised.subprocess.call", side_effect=[1, 1, 0]) as mock_call, \
         patch("backend.run_supervised._send_telegram_alert") as mock_alert:
        result = rs.main()
    assert mock_call.call_count == 3
    assert result == 0
    mock_alert.assert_not_called()


def test_restart_waits_configured_delay_between_attempts(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(rs, "_sleep", waits.append)
    with patch("backend.run_supervised.subprocess.call", side_effect=[1, 1, 0]):
        rs.main()
    assert waits == [rs.DEFAULT_RESTART_DELAY_SECONDS, rs.DEFAULT_RESTART_DELAY_SECONDS]


def test_settings_override_max_restarts_and_delay(tmp_path, monkeypatch):
    rs.SETTINGS_PATH.write_text(
        json.dumps({"supervisor": {"max_restarts": 2, "restart_delay_seconds": 0.5}}), encoding="utf-8"
    )
    waits: list[float] = []
    monkeypatch.setattr(rs, "_sleep", waits.append)
    with patch("backend.run_supervised.subprocess.call", return_value=1) as mock_call, \
         patch("backend.run_supervised._send_telegram_alert"):
        rs.main()
    assert mock_call.call_count == 3  # 1 Absturz + 2 Neustartversuche
    assert waits == [0.5, 0.5]


def test_stable_runtime_resets_failure_counter(monkeypatch):
    """Ein Prozess, der >= STABLE_RUNTIME_SECONDS lief, war gesund — sein
    Absturz zählt nicht als Teil eines Crash-Loops. 10 Abstürze mit je 400s
    Laufzeit dürfen deshalb NICHT zum Aufgeben führen."""
    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(rs, "_now", lambda: clock["now"])

    outcomes = [1] * 10 + [0]

    def fake_call(*_args, **_kwargs):
        clock["now"] += rs.STABLE_RUNTIME_SECONDS + 100
        return outcomes.pop(0)

    with patch("backend.run_supervised.subprocess.call", side_effect=fake_call) as mock_call, \
         patch("backend.run_supervised._send_telegram_alert") as mock_alert:
        result = rs.main()
    assert mock_call.call_count == 11
    assert result == 0
    mock_alert.assert_not_called()


def test_controlled_restart_resets_failure_counter():
    """5 Abstürze, dann ein kontrollierter Neustart (Exit 75), dann wieder 5
    Abstürze: ohne Zurücksetzen wäre das Limit nach dem 6. Absturz erreicht."""
    outcomes = [1] * 5 + [rs.RESTART_EXIT_CODE] + [1] * 5 + [0]
    with patch("backend.run_supervised.subprocess.call", side_effect=outcomes) as mock_call, \
         patch("backend.run_supervised._send_telegram_alert") as mock_alert:
        result = rs.main()
    assert mock_call.call_count == len(outcomes)
    assert result == 0
    mock_alert.assert_not_called()


def test_auto_restart_disabled_restores_old_behaviour():
    rs.SETTINGS_PATH.write_text(json.dumps({"supervisor": {"auto_restart": False}}), encoding="utf-8")
    with patch("backend.run_supervised.subprocess.call", return_value=1) as mock_call:
        result = rs.main()
    assert mock_call.call_count == 1
    assert result == 1


def test_supervisor_config_falls_back_to_defaults_on_garbage():
    config = rs._supervisor_config({"supervisor": {"max_restarts": "viele", "restart_delay_seconds": None}})
    assert config == {
        "auto_restart": True,
        "max_restarts": rs.DEFAULT_MAX_RESTARTS,
        "restart_delay_seconds": rs.DEFAULT_RESTART_DELAY_SECONDS,
    }
    assert rs._supervisor_config({})["auto_restart"] is True


def test_keyboard_interrupt_ends_run_cleanly_with_exit_code_zero():
    with patch("backend.run_supervised.subprocess.call", side_effect=KeyboardInterrupt):
        assert rs.run() == 0


def test_telegram_alert_without_credentials_is_noop():
    with patch("backend.run_supervised.urllib.request.urlopen") as mock_urlopen:
        assert rs._send_telegram_alert("x", {}) is False
        assert rs._send_telegram_alert("x", {"telegram": {"bot_token": "t", "chat_id": ""}}) is False
    mock_urlopen.assert_not_called()


def test_telegram_alert_posts_to_bot_api_with_chat_id():
    settings = {"telegram": {"bot_token": "TOKEN123", "chat_id": "42"}}
    with patch("backend.run_supervised.urllib.request.urlopen") as mock_urlopen, \
         patch("backend.run_supervised._log") as mock_log:
        mock_urlopen.return_value.__enter__.return_value.status = 200
        assert rs._send_telegram_alert("hallo", settings) is True
    mock_log.assert_called_with("Telegram-Alert gesendet.")                   # Erfolg steht jetzt auch im Log
    request = mock_urlopen.call_args[0][0]
    assert request.full_url == "https://api.telegram.org/botTOKEN123/sendMessage"
    assert json.loads(request.data.decode("utf-8")) == {"chat_id": "42", "text": "hallo"}


def test_telegram_alert_network_failure_never_raises():
    import urllib.error

    settings = {"telegram": {"bot_token": "T", "chat_id": "1"}}
    with patch("backend.run_supervised.urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
        assert rs._send_telegram_alert("x", settings) is False


def test_crash_loop_after_deploy_triggers_revert_then_stops_on_clean_exit():
    rs.LAST_DEPLOY_MARKER.write_text(
        f'{{"commit_sha": "deadbeef", "deployed_at_epoch": {time.time()}}}', encoding="utf-8"
    )
    # 3 Abstürze (Crash-Loop-Threshold) direkt nacheinander, dann sauberes Beenden
    with patch("backend.run_supervised.subprocess.call", side_effect=[1, 1, 1, 0]) as mock_call, \
         patch("backend.run_supervised.subprocess.run") as mock_run:
        rs.main()

    assert mock_call.call_count == 4
    mock_run.assert_called_once()
    revert_args = mock_run.call_args[0][0]
    assert revert_args[:3] == ["git", "revert", "--no-edit"]
    assert revert_args[3] == "deadbeef"
    assert rs._read_last_deploy() is None  # Marker nach Rollback gelöscht


def test_crash_loop_revert_marks_observation_period_if_active():
    """48h-Beobachtungszeitraum läuft (self_optimize.start_observation_period())
    -> nach einem Crash-Loop-Revert muss observation.json crash_loop_reverted=True
    zeigen, damit proactive_agent.py später nicht fälschlich "alles glatt" sagt."""
    rs.LAST_DEPLOY_MARKER.write_text(
        f'{{"commit_sha": "deadbeef", "deployed_at_epoch": {time.time()}}}', encoding="utf-8"
    )
    rs.OBSERVATION_MARKER.write_text(
        '{"started_at": "2026-01-01T00:00:00+00:00", "asked": false, "crash_loop_reverted": false}',
        encoding="utf-8",
    )
    with patch("backend.run_supervised.subprocess.call", side_effect=[1, 1, 1, 0]), \
         patch("backend.run_supervised.subprocess.run"):
        rs.main()

    state = json.loads(rs.OBSERVATION_MARKER.read_text(encoding="utf-8"))
    assert state["crash_loop_reverted"] is True


def test_crash_loop_revert_without_observation_period_is_noop():
    """Kein Beobachtungszeitraum aktiv -> _mark_observation_crash_loop_reverted()
    darf keine Datei erzeugen (Regel 4: stiller No-Op, kein Absturz)."""
    rs.LAST_DEPLOY_MARKER.write_text(
        f'{{"commit_sha": "deadbeef", "deployed_at_epoch": {time.time()}}}', encoding="utf-8"
    )
    with patch("backend.run_supervised.subprocess.call", side_effect=[1, 1, 1, 0]), \
         patch("backend.run_supervised.subprocess.run"):
        rs.main()

    assert not rs.OBSERVATION_MARKER.exists()


def test_fewer_crashes_than_threshold_does_not_trigger_revert():
    """Nur 2 Abstürze (Threshold ist 3) -> noch kein Rollback, Schleife
    versucht weiter (hier dann sauber beendet)."""
    rs.LAST_DEPLOY_MARKER.write_text(
        f'{{"commit_sha": "deadbeef", "deployed_at_epoch": {time.time()}}}', encoding="utf-8"
    )
    with patch("backend.run_supervised.subprocess.call", side_effect=[1, 1, 0]) as mock_call, \
         patch("backend.run_supervised.subprocess.run") as mock_run:
        rs.main()

    assert mock_call.call_count == 3
    mock_run.assert_not_called()


# ----------------------------------------------------------------------
# Doppelstart-Schutz: ein zweites start-trinity-backend.bat darf keine
# Neustart-Schleife gegen den belegten Port auslösen (real gefunden beim
# Frisch-Installations-Test: netstat-Textsuche nach "LISTENING" scheitert auf
# deutschem Windows, deshalb prüft jetzt zusätzlich der Supervisor selbst).
# ----------------------------------------------------------------------
def test_second_supervisor_exits_cleanly_when_backend_port_is_taken(monkeypatch):
    monkeypatch.setattr(rs, "_port_in_use", lambda _port: True)
    with patch("backend.run_supervised.subprocess.call") as mock_call:
        assert rs.main() == 0
    mock_call.assert_not_called()  # kein Backend gestartet, keine Neustart-Schleife


def test_port_check_uses_the_configured_websocket_port(monkeypatch):
    rs.SETTINGS_PATH.write_text(json.dumps({"websocket": {"port": 9123}}), encoding="utf-8")
    seen = []
    monkeypatch.setattr(rs, "_port_in_use", lambda port: seen.append(port) or False)
    with patch("backend.run_supervised.subprocess.call", return_value=0):
        rs.main()
    assert seen == [9123]


def test_port_is_only_checked_once_at_startup_not_after_every_crash(monkeypatch):
    """Nach einem Absturz ist der Port kurz noch belegt — das darf den
    Neustart nicht als 'läuft bereits' missverstehen."""
    calls = []
    monkeypatch.setattr(rs, "_port_in_use", lambda port: calls.append(port) or False)
    with patch("backend.run_supervised.subprocess.call", side_effect=[1, 1, 0]):
        rs.main()
    assert len(calls) == 1


def test_websocket_port_parsing_and_default():
    assert rs._websocket_port({}) == 8765
    assert rs._websocket_port({"websocket": {"port": 9000}}) == 9000
    assert rs._websocket_port({"websocket": {"port": "kaputt"}}) == 8765
    assert rs._websocket_port({"websocket": "kein dict"}) == 8765


def test_port_in_use_detects_a_real_listener_and_a_free_port():
    import socket

    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        busy_port = server.getsockname()[1]
        assert _ORIGINAL_PORT_IN_USE(busy_port) is True
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        free_port = free.getsockname()[1]
    assert _ORIGINAL_PORT_IN_USE(free_port) is False


def test_settings_with_utf8_bom_are_used_by_the_supervisor():
    rs.SETTINGS_PATH.write_bytes(b"\xef\xbb\xbf" + json.dumps({"supervisor": {"max_restarts": 1}}).encode("utf-8"))
    with patch("backend.run_supervised.subprocess.call", return_value=1) as mock_call, \
         patch("backend.run_supervised._send_telegram_alert"):
        rs.main()
    assert mock_call.call_count == 2  # 1 Absturz + 1 Neustartversuch (aus der BOM-Datei gelesen)
