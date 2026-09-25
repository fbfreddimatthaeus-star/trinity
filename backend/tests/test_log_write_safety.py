"""Regressionstests für den realen Datenverlust vom 2026-09-25: logs/interactions.json
(4120 Einträge) wurde von einem späten Test-Thread mit 4 Einträgen überschrieben,
weil _append() den Pfad zum Lesen und zum Schreiben getrennt nachschlug."""
from __future__ import annotations

import json
from pathlib import Path

from backend.services import self_optimize, token_log
from backend.tests import conftest


def test_append_reads_and_writes_the_same_file_even_if_the_path_changes_midway(tmp_path, monkeypatch):
    real = tmp_path / "echt.json"
    real.write_text(json.dumps([{"type": "interaction", "n": i} for i in range(50)]), encoding="utf-8")
    sandbox = tmp_path / "sandbox.json"
    sandbox.write_text(json.dumps([{"type": "test"}]), encoding="utf-8")
    monkeypatch.setattr(self_optimize, "INTERACTIONS_PATH", sandbox)
    original_loads = json.loads

    def loads_then_switch(raw, *args, **kwargs):
        # genau der reale Ablauf: zwischen Lesen und Schreiben springt der Pfad um
        monkeypatch.setattr(self_optimize, "INTERACTIONS_PATH", real)
        return original_loads(raw, *args, **kwargs)
    monkeypatch.setattr(self_optimize.json, "loads", loads_then_switch)
    self_optimize.log_event("goal", event="executed")
    monkeypatch.setattr(self_optimize.json, "loads", original_loads)
    assert len(json.loads(real.read_text(encoding="utf-8"))) == 50          # echte Datei unangetastet
    assert [e["type"] for e in json.loads(sandbox.read_text(encoding="utf-8"))] == ["test", "goal"]


def test_an_unreadable_log_is_kept_not_overwritten(tmp_path, monkeypatch):
    path = tmp_path / "interactions.json"
    path.write_text('[{"type": "interaction"}, kaputt', encoding="utf-8")
    monkeypatch.setattr(self_optimize, "INTERACTIONS_PATH", path)
    self_optimize.log_event("x")
    kept = list(tmp_path.glob("interactions.json.unreadable-*"))
    assert len(kept) == 1 and "kaputt" in kept[0].read_text(encoding="utf-8")
    assert json.loads(path.read_text(encoding="utf-8"))[0]["type"] == "x"


def test_token_log_uses_one_path_and_keeps_unreadable_files(tmp_path, monkeypatch):
    path = tmp_path / "tokens.json"
    path.write_text("{kein array", encoding="utf-8")
    monkeypatch.setattr(token_log, "TOKENS_PATH", path)
    token_log.log_usage(model="m", input_tokens=1, output_tokens=2, source="ollama-m")
    assert list(tmp_path.glob("tokens.json.unreadable-*"))
    assert json.loads(path.read_text(encoding="utf-8"))[0]["output_tokens"] == 2


def test_between_tests_the_paths_point_to_the_session_sandbox_not_the_real_files():
    """Die Modulkonstanten, auf die das Testende zurücksetzt, liegen im
    Sitzungs-Sandkasten — ein verspäteter Thread kann nie echte Dateien treffen."""
    for module, attribute, _ in conftest._REDIRECTED_FILES:
        assert conftest.PROJECT_ROOT not in Path(getattr(module, attribute)).parents
    assert "logs/interactions.json" in conftest._GUARDED_FILES
