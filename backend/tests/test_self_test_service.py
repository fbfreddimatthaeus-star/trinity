"""Tests für SelfTestService — läuft gegen einen Wegwerf-Testordner in
tmp_path (nie gegen die echte backend/tests/-Suite selbst, um Rekursion/
Verwirrung zu vermeiden)."""
from __future__ import annotations

import json

import pytest

from backend.services import self_test_service as sts
from backend.services.self_test_service import SelfTestService


@pytest.fixture(autouse=True)
def isolated_log(tmp_path, monkeypatch):
    monkeypatch.setattr(sts, "SELF_TESTS_LOG_PATH", tmp_path / "self_tests.json")
    yield


def _write_tests(worktree, content: str) -> None:
    tests_dir = worktree / "backend" / "tests"
    tests_dir.mkdir(parents=True)
    (tests_dir / "test_sample.py").write_text(content, encoding="utf-8")


def test_all_passing_tests_report_overall_pass(tmp_path):
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    _write_tests(worktree, "def test_a():\n    assert 1 == 1\n\ndef test_b():\n    assert True\n")

    svc = SelfTestService()
    result = svc.run_backend_tests(str(worktree))
    assert result["ran"] is True
    assert result["total"] == 2
    assert result["passed"] == 2
    assert result["failed"] == 0
    assert result["failures"] == []


def test_failing_test_is_reported_with_details(tmp_path):
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    _write_tests(
        worktree,
        "def test_ok():\n    assert True\n\ndef test_broken():\n    assert 1 == 2, 'sollte fehlschlagen'\n",
    )

    svc = SelfTestService()
    result = svc.run_backend_tests(str(worktree))
    assert result["ran"] is True
    assert result["total"] == 2
    assert result["passed"] == 1
    assert result["failed"] == 1
    assert len(result["failures"]) == 1
    assert result["failures"][0]["name"] == "test_broken"


def test_no_tests_collected_does_not_count_as_pass(tmp_path):
    worktree = tmp_path / "worktree"
    (worktree / "backend" / "tests").mkdir(parents=True)

    svc = SelfTestService()
    entry = svc.run_all("sd-empty", str(worktree))
    assert entry["overall_pass"] is False


def test_run_all_logs_structured_entry_and_returns_it(tmp_path):
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    _write_tests(worktree, "def test_a():\n    assert True\n")

    svc = SelfTestService()
    entry = svc.run_all("sd-123", str(worktree))
    assert entry["suggestion_id"] == "sd-123"
    assert entry["overall_pass"] is True

    logged = json.loads(sts.SELF_TESTS_LOG_PATH.read_text(encoding="utf-8"))
    assert len(logged) == 1
    assert logged[0]["suggestion_id"] == "sd-123"


def test_run_backend_tests_never_raises_on_missing_worktree(tmp_path):
    svc = SelfTestService()
    result = svc.run_backend_tests(str(tmp_path / "does_not_exist"))
    assert result["ran"] is False
    assert "error" in result


def test_the_time_limit_fits_todays_suite_and_is_configurable():
    """C2 (2026-09-26, echt gefunden): 120 s vom 07.09. — die heutige Suite braucht schon ~110 s,
    jeder Vorschlag scheiterte an der Uhr statt an seinem Code."""
    assert SelfTestService().test_timeout == 600
    assert SelfTestService({"self_dev": {"test_timeout_seconds": 42}}).test_timeout == 42
    for broken in ("lang", 0, -1, None):
        assert SelfTestService({"self_dev": {"test_timeout_seconds": broken}}).test_timeout == 600


def test_the_worktree_suite_skips_tests_that_call_a_real_model(tmp_path):
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    _write_tests(worktree, "import os\n\ndef test_flag():\n"
                           "    assert os.environ.get('TRINITY_SKIP_LIVE_MODEL_TESTS') == '1'\n")
    result = SelfTestService().run_backend_tests(str(worktree))
    assert result["ran"] is True and result["passed"] == 1 and result["failed"] == 0
