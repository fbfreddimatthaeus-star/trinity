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


@pytest.fixture(autouse=True)
def isolated_marker(tmp_path, monkeypatch):
    monkeypatch.setattr(rs, "LAST_DEPLOY_MARKER", tmp_path / "last_deploy.json")
    monkeypatch.setattr(rs, "OBSERVATION_MARKER", tmp_path / "observation.json")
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


def test_crash_without_deploy_marker_stops_loop():
    with patch("backend.run_supervised.subprocess.call", return_value=1) as mock_call:
        rs.main()
    assert mock_call.call_count == 1  # kein automatischer Neustart ohne Deploy-Bezug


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
