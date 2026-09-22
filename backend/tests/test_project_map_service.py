"""Tests für ProjectMapService (Dashboard-Redesign 2026-09-22) — Gehirn/Hand/
Stimme-Zuordnung fürs Sternensystem in der Core-Ansicht, siehe
config/dashboard_groups.json."""
from __future__ import annotations

import json

import pytest

from backend.services import project_map_service as pms


@pytest.fixture
def temp_mapping(tmp_path, monkeypatch):
    path = tmp_path / "dashboard_groups.json"
    monkeypatch.setattr(pms, "DASHBOARD_GROUPS_PATH", path)
    monkeypatch.setattr(pms, "PROJECT_ROOT", tmp_path)
    return path


def test_missing_config_file_returns_only_default_hubs_no_crash(temp_mapping):
    result = pms.get_project_map()
    assert result["hubs"] == pms.DEFAULT_HUBS
    assert result["files"] == []


def test_invalid_json_returns_default_hubs_no_crash(temp_mapping):
    temp_mapping.write_text("{not valid json", encoding="utf-8")
    result = pms.get_project_map()
    assert result["hubs"] == pms.DEFAULT_HUBS
    assert result["files"] == []


def test_only_files_that_really_exist_are_returned(tmp_path, temp_mapping):
    (tmp_path / "backend" / "agents").mkdir(parents=True)
    (tmp_path / "backend" / "agents" / "orchestrator.py").write_text("# real file", encoding="utf-8")
    temp_mapping.write_text(json.dumps({
        "hubs": {"Gehirn": "Denken"},
        "rules": [
            {"path": "backend/agents/orchestrator.py", "group": "Gehirn"},
            {"path": "backend/agents/does_not_exist.py", "group": "Gehirn"},
        ],
    }), encoding="utf-8")

    result = pms.get_project_map()

    assert result["files"] == [
        {"name": "orchestrator.py", "path": "trinity/backend/agents/orchestrator.py", "group": "Gehirn"}
    ]


def test_directory_entries_keep_trailing_slash_in_name(tmp_path, temp_mapping):
    (tmp_path / "memory").mkdir()
    temp_mapping.write_text(json.dumps({
        "hubs": {"Gehirn": "Denken"},
        "rules": [{"path": "memory/", "group": "Gehirn"}],
    }), encoding="utf-8")

    result = pms.get_project_map()

    assert result["files"] == [{"name": "memory/", "path": "trinity/memory/", "group": "Gehirn"}]


def test_rule_with_unknown_group_is_skipped(tmp_path, temp_mapping):
    (tmp_path / "x.py").write_text("x", encoding="utf-8")
    temp_mapping.write_text(json.dumps({
        "hubs": {"Gehirn": "Denken"},
        "rules": [{"path": "x.py", "group": "Herz"}],
    }), encoding="utf-8")

    assert pms.get_project_map()["files"] == []


def test_duplicate_path_rules_keep_only_the_first(tmp_path, temp_mapping):
    (tmp_path / "x.py").write_text("x", encoding="utf-8")
    temp_mapping.write_text(json.dumps({
        "hubs": {"Gehirn": "Denken", "Hand": "Tun"},
        "rules": [
            {"path": "x.py", "group": "Gehirn"},
            {"path": "x.py", "group": "Hand"},
        ],
    }), encoding="utf-8")

    result = pms.get_project_map()
    assert len(result["files"]) == 1
    assert result["files"][0]["group"] == "Gehirn"


def test_real_dashboard_groups_config_resolves_against_real_project():
    """Kein Mock — prüft die ECHTE config/dashboard_groups.json gegen den
    echten Projekt-Baum, damit ein kaputter Pfad im Config-File auffällt."""
    result = pms.get_project_map()
    assert set(result["hubs"]) == {"Gehirn", "Hand", "Stimme"}
    assert len(result["files"]) >= 10
    for entry in result["files"]:
        assert entry["path"].startswith("trinity/")
        assert entry["group"] in result["hubs"]
