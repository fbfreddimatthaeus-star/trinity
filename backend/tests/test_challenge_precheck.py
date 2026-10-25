"""Prüfung vor der Genehmigung (2026-10-25, Linie S „≥ 8/10 mit echter Wirkung“): entstand ein Vorschlag aus einer
Herausforderung, läuft das Trainingslager mit dem Code seines Worktrees, bevor er zur Genehmigung kommt.
Kein echter Lauf, kein Netz — Queue und Belegdatei liegen im Wegwerf-Ordner."""
from __future__ import annotations

import json
import subprocess
import threading
from unittest.mock import MagicMock

import pytest

from backend.agents import self_dev_orchestrator as sdo
from backend.services import challenge_service, self_optimize
from backend.services.challenge_service import ChallengeService, describe_precheck, evidence_challenges
from backend.tests.test_self_dev_orchestrator import EFFECT_OK, make_orchestrator, make_suggestion

EVIDENCE = {"key": "herausforderung:befehl-windows:backend/agents/orchestrator.py:classify_intent",
            "kind": "herausforderung", "file": "backend/agents/orchestrator.py", "function": "classify_intent",
            "challenges": ["b03", "b10"]}
SUMMARY = {"run": "2026-10-25_120000", "failed": ["e05", "a08"], "ids": ["a08", "b03", "b10", "b12", "e05"],
           "open": {"bestanden": 40, "gesamt": 42, "bereiche": {}, "fehlerarten": {}},
           "hidden": {"bestanden": 16, "gesamt": 18, "bereiche": {}, "fehlerarten": {}}}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(self_optimize, "INTERACTIONS_PATH", tmp_path / "interactions.json")
    monkeypatch.setattr(self_optimize, "OPTIMIZE_QUEUE_PATH", tmp_path / "optimize_queue.json")
    monkeypatch.setattr(self_optimize, "CHALLENGES_PATH", tmp_path / "challenges.json")
    monkeypatch.setattr(sdo, "LAST_DEPLOY_MARKER", tmp_path / "last_deploy.json")
    monkeypatch.setattr(sdo.change_check, "check", lambda worktree, target: dict(EFFECT_OK))
    yield


def write_last_run(**fields):
    entry = {"type": "challenge_run", "run": "2026-10-25_100000", "failed": ["b03", "b10", "e05"],
             "ids": ["a08", "b03", "b10", "e05"], "hidden": {"bestanden": 15, "gesamt": 18}, **fields}
    self_optimize.CHALLENGES_PATH.write_text(json.dumps([{"type": "challenge_failure"}, entry]), encoding="utf-8")


def service_returning(summary):
    service = ChallengeService({})
    service.run = MagicMock(return_value=summary)
    return service


# ----------------------------------------------------------------------
# Lauf im Worktree
# ----------------------------------------------------------------------
def test_a_worktree_run_uses_its_code_writes_no_evidence_and_keeps_reports_out_of_the_repo(monkeypatch):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        with open(cmd[cmd.index("--summary-json") + 1], "w", encoding="utf-8") as handle:
            json.dump(SUMMARY, handle)
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(challenge_service.subprocess, "run", run)
    assert ChallengeService({}).run(code_root="C:/wt/sd-1") == SUMMARY
    cmd = calls[0]
    assert cmd[cmd.index("--set") + 1] == "all" and cmd[cmd.index("--code-root") + 1] == "C:/wt/sd-1"
    assert "--no-evidence" in cmd
    assert cmd[cmd.index("--results-dir") + 1] == str(challenge_service.PRECHECK_RESULTS_DIR)
    assert ".selfdev" in challenge_service.PRECHECK_RESULTS_DIR.parts


def test_a_waiting_run_starts_once_the_other_one_is_done(monkeypatch):
    service = ChallengeService({})
    monkeypatch.setattr(challenge_service.subprocess, "run", MagicMock(side_effect=OSError("kein Python")))
    service._lock.acquire()
    assert service.run(wait_seconds=0.05) is None                     # der andere Lauf ist noch nicht fertig
    threading.Timer(0.1, service._lock.release).start()
    assert service.run(wait_seconds=5) is None                        # kam dran (und scheiterte am Attrappen-OSError)
    assert challenge_service.subprocess.run.call_count == 1


# ----------------------------------------------------------------------
# precheck: Anlass bestanden? Rückschritte? verdeckt vorher/nachher
# ----------------------------------------------------------------------
def test_evidence_challenges_bundled_old_key_and_other_evidence():
    assert evidence_challenges(EVIDENCE) == ["b03", "b10"]
    assert evidence_challenges({"kind": "herausforderung", "key": "herausforderung:e05:backend/x.py:f"}) == ["e05"]
    assert evidence_challenges({"kind": "antwort", "challenges": ["b03"]}) == []
    assert evidence_challenges(None) == []


def test_the_cause_passes_and_regressions_count_only_tasks_that_passed_before():
    write_last_run()
    service = service_returning({**SUMMARY, "failed": ["e05", "a08", "b12"]})
    result = service.precheck(EVIDENCE, "C:/wt/sd-1")
    service.run.assert_called_once()
    assert service.run.call_args.kwargs["code_root"] == "C:/wt/sd-1" and service.run.call_args.kwargs["wait_seconds"] > 0
    assert result["available"] and result["passed"] and result["still_failing"] == []
    assert result["regressions"] == ["a08"]               # b12 war im alten Lauf nicht dabei, e05 schon vorher rot
    assert result["hidden"] == {"bestanden": 16, "gesamt": 18} and result["hidden_before"] == {"bestanden": 15,
                                                                                                "gesamt": 18}


def test_two_rounds_strict_for_the_cause_and_only_stable_regressions():
    """Wirkungs-Benchmark 2026-10-25: mit einer Runde bestand ein wirkungsloser Vorschlag zufällig, „Rückschritte“
    waren meist Streuung. Der Anlass muss jede Runde bestehen; ein Rückschritt zählt nur, wenn er jede Runde scheitert."""
    write_last_run()
    summary = {**SUMMARY, "failed": ["a08", "b10", "e05"], "failed_every_round": ["e05"],
               "open_stable": {"bestanden": 39, "gesamt": 42}, "hidden_stable": {"bestanden": 16, "gesamt": 18}}
    service = service_returning(summary)
    result = service.precheck(EVIDENCE, "C:/wt")
    assert service.run.call_args.kwargs["rounds"] == challenge_service.PRECHECK_ROUNDS == 2
    assert result["passed"] is False and result["still_failing"] == ["b10"]          # eine rote Runde reicht
    assert result["regressions"] == []                       # a08 nur in einer Runde rot -> Streuung, kein Rückschritt
    assert result["open"] == {"bestanden": 39, "gesamt": 42} and result["hidden"] == {"bestanden": 16, "gesamt": 18}


def test_the_cause_still_failing_is_reported():
    write_last_run()
    result = service_returning({**SUMMARY, "failed": ["b10"]}).precheck(EVIDENCE, "C:/wt")
    assert result["available"] and not result["passed"] and result["still_failing"] == ["b10"]


def test_nothing_to_check_without_camp_evidence_or_when_switched_off():
    service = service_returning(SUMMARY)
    assert service.precheck({"kind": "log", "key": "log:x"}, "C:/wt") is None
    service.enabled = False
    assert service.precheck(EVIDENCE, "C:/wt") is None
    service.run.assert_not_called()


def test_a_failed_run_or_vanished_tasks_are_not_available():
    assert service_returning(None).precheck(EVIDENCE, "C:/wt")["available"] is False
    gone = service_returning({**SUMMARY, "ids": ["b03"]}).precheck(EVIDENCE, "C:/wt")
    assert gone["available"] is False and "b10" in gone["reason"]


def test_without_an_earlier_run_there_are_no_regressions_and_no_hidden_before():
    result = service_returning(SUMMARY).precheck(EVIDENCE, "C:/wt")
    assert result["passed"] and result["regressions"] == [] and result["hidden_before"] is None


def test_the_telegram_line_shows_counts_but_never_hidden_tasks():
    write_last_run()
    line = describe_precheck(service_returning({**SUMMARY, "failed": ["e05", "a08"]}).precheck(EVIDENCE, "C:/wt"))
    assert line.startswith("🏋️ Trainingslager im Worktree: Anlass (b03, b10) jetzt bestanden ✅")
    assert "offen 40/42" in line and "1 Rückschritt: a08" in line and "verdeckt 16/18 (vorher 15/18)" in line
    assert describe_precheck({"available": False, "reason": "Port belegt"}).startswith("⚠️")
    assert describe_precheck({"available": True, "passed": False, "challenges": ["b03"]}).startswith("❌")
    assert describe_precheck(None) == ""


# ----------------------------------------------------------------------
# Pipeline: nur ein Vorschlag, der seinen Anlass behebt, kommt zur Genehmigung
# ----------------------------------------------------------------------
def test_a_suggestion_that_fixes_its_cause_reaches_approval_with_the_line():
    make_suggestion(evidence=EVIDENCE)
    challenge = MagicMock()
    challenge.precheck.return_value = {"available": True, "passed": True, "challenges": ["b03", "b10"],
                                       "still_failing": [], "regressions": [], "open": {"bestanden": 41, "gesamt": 42},
                                       "hidden": None, "hidden_before": None}
    orch, telegram, *_ = make_orchestrator(challenge=challenge)
    orch._run_pipeline("sd-test-1")
    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "awaiting_approval" and entry["challenge_precheck"]["passed"]
    challenge.precheck.assert_called_once_with(EVIDENCE, "/fake/worktree/sd-test-1")
    assert "🏋️ Trainingslager im Worktree: Anlass (b03, b10) jetzt bestanden ✅" in telegram.send_approval_request.call_args.args[1]


def test_a_suggestion_that_does_not_fix_its_cause_is_discarded_and_reported():
    make_suggestion(evidence=EVIDENCE)
    challenge = MagicMock()
    challenge.precheck.return_value = {"available": True, "passed": False, "challenges": ["b03", "b10"],
                                       "still_failing": ["b10"], "regressions": []}
    orch, telegram, _, _, git_ws, broadcast, _ = make_orchestrator(challenge=challenge)
    orch._run_pipeline("sd-test-1")
    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "test_failed" and "Trainingslager" in entry["error"]
    telegram.send_approval_request.assert_not_called()
    git_ws.discard_worktree.assert_called_once_with("sd-test-1")
    text = telegram.send_message_sync.call_args.args[0]
    assert "hat im Trainingslager nicht gewirkt (b10 weiter nicht bestanden)" in text and "nichts geändert" in text


def test_an_impossible_check_still_asks_with_a_warning():
    make_suggestion(evidence=EVIDENCE)
    challenge = MagicMock()
    challenge.precheck.side_effect = RuntimeError("Sandkasten kaputt")
    orch, telegram, *_ = make_orchestrator(challenge=challenge)
    orch._run_pipeline("sd-test-1")
    assert self_optimize.get_suggestion_by_id("sd-test-1")["status"] == "awaiting_approval"
    assert "⚠️ Trainingslager-Prüfung im Worktree war nicht möglich" in telegram.send_approval_request.call_args.args[1]


def test_other_suggestions_and_the_canary_are_unchanged():
    make_suggestion()
    challenge = MagicMock()
    challenge.precheck.return_value = None
    orch, telegram, *_ = make_orchestrator(challenge=challenge)
    orch._run_pipeline("sd-test-1")
    assert "Trainingslager" not in telegram.send_approval_request.call_args.args[1]
    assert "challenge_precheck" not in self_optimize.get_suggestion_by_id("sd-test-1")

    make_suggestion(id="sd-test-2", target_files=["backend/services/_selfdev_canary.py"])
    orch, *_ = make_orchestrator(challenge=challenge)
    orch.canary_mode = True
    challenge.precheck.reset_mock()
    orch._run_pipeline("sd-test-2")
    challenge.precheck.assert_not_called()
