"""Gemeinsame Test-Absicherung: KEIN Test darf je Dateien des echten Projekts
(config/, logs/, memory/) lesen oder schreiben.

Anlass 1 (2026-09-21, Beta-Vorbereitung Block 2): der Begrüßungs-Dialog speichert
`onboarding.completed` über config.update_settings(). Ein einziger Test, der
`hud_ready` auslöste, hat dadurch die ECHTE settings.json des Entwicklers
verändert — unbemerkt, weil der Test selbst grün blieb.

Anlass 2 (Abschluss-Review derselben Beta-Vorbereitung): jeder Testlauf hängte
Testtexte ("Mal mir einen Fuchs.", "Merk dir dass ich Testfakt mag." …) und
Zustandswechsel an die ECHTE logs/interactions.json — die Selbstoptimierung
analysiert genau diese Datei — und `run()` in den Supervisor-Tests hängte einen
Datei-Handler an die ECHTE logs/supervisor.log, der für alle folgenden Tests
aktiv blieb (715 Zeilen Testrauschen).

Jeder Pfad, den ein Dienst als Modulkonstante hält, zeigt deshalb in JEDEM Test
auf eine Wegwerf-Datei. Tests, die einen eigenen Pfad brauchen, überschreiben das
wie bisher per monkeypatch (ihr Patch kommt später und gewinnt).
"""
from __future__ import annotations

import pytest

from backend import run_supervised
from backend.services import (
    budget_guard,
    builder_service,
    config,
    self_optimize,
    self_test_service,
    telegram_service,
    token_log,
    trinity_connect,
)

# (Modul, Attribut, Dateiname im Wegwerf-Ordner)
_REDIRECTED_FILES = (
    (config, "SETTINGS_PATH", "settings.json"),
    (builder_service, "SETTINGS_PATH", "settings.json"),   # dieselbe Datei wie config: ein Wegwerf-Stand für alle Schreiber
    (telegram_service, "SETTINGS_PATH", "settings.json"),
    (self_optimize, "INTERACTIONS_PATH", "interactions.json"),
    (self_optimize, "OPTIMIZE_QUEUE_PATH", "optimize_queue.json"),
    (token_log, "TOKENS_PATH", "tokens.json"),
    (budget_guard, "STATE_PATH", "budget_state.json"),
    (telegram_service, "OFFSET_PATH", "telegram_offset.json"),
    (self_test_service, "SELF_TESTS_LOG_PATH", "self_tests.json"),
    (builder_service, "GRAPH_STATE_PATH", "builder_graph.json"),
    (trinity_connect, "DEVICES_PATH", "connected_devices.json"),  # 2026-09-23: Master-Token + Geräte
)


@pytest.fixture(autouse=True)
def _never_touch_real_project_files(tmp_path_factory, monkeypatch):
    sandbox = tmp_path_factory.mktemp("isolated-project")
    for module, attribute, filename in _REDIRECTED_FILES:
        monkeypatch.setattr(module, attribute, sandbox / filename)
    monkeypatch.setattr(run_supervised, "LOG_DIR", sandbox / "logs")

    handlers_before = list(run_supervised._file_logger.handlers)
    yield
    # run() hängt einen Datei-Handler an den Modul-Logger; ohne Aufräumen bliebe er für alle
    # folgenden Tests aktiv (und hielte die Wegwerf-Datei offen).
    for handler in list(run_supervised._file_logger.handlers):
        if handler not in handlers_before:
            run_supervised._file_logger.removeHandler(handler)
            handler.close()
