"""Sichert die Test-Isolation aus conftest.py ab: kein Test schreibt in echte Projektdateien."""
from __future__ import annotations

import logging
from pathlib import Path

from backend import run_supervised
from backend.services import (
    budget_guard,
    builder_service,
    colibri_service,
    config,
    fugu_router,
    self_optimize,
    self_test_service,
    telegram_service,
    token_log,
    trinity_connect,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

REDIRECTED = (
    (config, "SETTINGS_PATH"),
    (builder_service, "SETTINGS_PATH"),
    (telegram_service, "SETTINGS_PATH"),
    (self_optimize, "INTERACTIONS_PATH"),
    (self_optimize, "OPTIMIZE_QUEUE_PATH"),
    (token_log, "TOKENS_PATH"),
    (budget_guard, "STATE_PATH"),
    (telegram_service, "OFFSET_PATH"),
    (self_test_service, "SELF_TESTS_LOG_PATH"),
    (builder_service, "GRAPH_STATE_PATH"),
    (trinity_connect, "DEVICES_PATH"),
    (fugu_router, "STATE_PATH"),
    (colibri_service, "LOG_PATH"),
)


def test_every_project_file_constant_points_to_a_throwaway_location():
    for module, attribute in REDIRECTED:
        path = Path(getattr(module, attribute))
        assert PROJECT_ROOT not in path.parents, f"{module.__name__}.{attribute} zeigt ins echte Projekt: {path}"
    assert PROJECT_ROOT not in Path(run_supervised.LOG_DIR).parents


def test_state_transitions_and_interactions_land_in_the_throwaway_file():
    self_optimize.log_state_transition("idle")
    self_optimize.log_interaction("Testtext", "Testantwort", intent="chat", source="test")
    written = Path(self_optimize.INTERACTIONS_PATH).read_text(encoding="utf-8")
    assert "Testtext" in written
    assert PROJECT_ROOT not in Path(self_optimize.INTERACTIONS_PATH).parents


def test_supervisor_file_logging_goes_to_the_throwaway_directory():
    run_supervised._setup_file_logging()
    run_supervised._log("Testeintrag aus test_isolation")
    for handler in run_supervised._file_logger.handlers:
        handler.flush()
    assert "Testeintrag aus test_isolation" in (Path(run_supervised.LOG_DIR) / "supervisor.log").read_text(encoding="utf-8")


def test_a_file_handler_from_the_previous_test_does_not_leak():
    """Läuft direkt nach dem Test davor (Dateireihenfolge): dessen Handler muss aufgeräumt sein."""
    file_handlers = [h for h in run_supervised._file_logger.handlers if isinstance(h, logging.FileHandler)]
    assert file_handlers == []
