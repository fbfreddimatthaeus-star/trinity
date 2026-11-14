"""Trainingslager auf Befehl und Wirkungsprüfung nach dem Deploy (2026-10-23). Kein echter Lauf, kein Netz."""
from __future__ import annotations

import json
import subprocess
from unittest.mock import MagicMock

import pytest

from backend.agents.orchestrator import Orchestrator, classify_intent
from backend.services import challenge_service, self_optimize, user_messages
from backend.services.challenge_service import ChallengeService

SUMMARY = {"run": "2026-10-23_190000", "failed": ["b03", "e05"],
           "open": {"bestanden": 34, "gesamt": 36, "bereiche": {}, "fehlerarten": {"falscher_befehl": 1}},
           "hidden": {"bestanden": 14, "gesamt": 16, "bereiche": {}, "fehlerarten": {}}, "belege": 2}


@pytest.mark.parametrize("text", ["Fordere dich heraus", "Trinity, fordere dich mal selbst heraus",
                                  "Trainiere dich mal", "Ab ins Trainingslager", "challenge yourself"])
def test_the_command_is_recognised(text):
    assert classify_intent(text) == "challenge"


def test_the_confirmation_promises_a_result_in_both_languages():
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    assert orch.handle_challenge("Fordere dich heraus") == user_messages.CHALLENGE_STARTED
    orch.turn_language = "en"
    assert orch.handle_challenge("challenge yourself") == user_messages.to_english(user_messages.CHALLENGE_STARTED)


# ----------------------------------------------------------------------
# ChallengeService: ein Lauf als eigener Prozess
# ----------------------------------------------------------------------
def fake_run(summary=SUMMARY, returncode=0):
    calls = []

    def run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        if summary is not None:
            target = cmd[cmd.index("--summary-json") + 1]
            with open(target, "w", encoding="utf-8") as handle:
                json.dump(summary, handle)
        return subprocess.CompletedProcess(cmd, returncode, b"", b"")
    return run, calls


def test_a_run_starts_the_camp_as_its_own_process_and_reads_the_summary(monkeypatch):
    run, calls = fake_run()
    monkeypatch.setattr(challenge_service.subprocess, "run", run)
    assert ChallengeService({}).run() == SUMMARY
    cmd, kwargs = calls[0]
    assert cmd[1:5] == ["-m", "tools.beta_scenarios.challenge.run", "--set", "all"]
    assert kwargs["cwd"] == str(challenge_service.PROJECT_ROOT) and kwargs["timeout"] > 0


def test_the_camp_process_writes_utf8_and_a_failure_is_logged_with_its_error(monkeypatch, caplog):
    """Echt 2026-10-23 19:34: der erste Lauf auf Befehl brach nach b08 ab — UnicodeEncodeError für „\\u2011“, weil
    die Ausgabe eines Unterprozesses unter Windows cp1252 ist; im Log stand nur „Code 1“."""
    run, calls = fake_run()
    monkeypatch.setattr(challenge_service.subprocess, "run", run)
    ChallengeService({}).run()
    assert calls[0][1]["env"]["PYTHONIOENCODING"] == "utf-8"

    def broken(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, b"b08 ...", b"UnicodeEncodeError: 'charmap' codec can't encode")
    monkeypatch.setattr(challenge_service.subprocess, "run", broken)
    assert ChallengeService({}).run() is None
    assert "UnicodeEncodeError" in caplog.text


def test_a_recheck_runs_only_that_challenge(monkeypatch):
    run, calls = fake_run()
    monkeypatch.setattr(challenge_service.subprocess, "run", run)
    ChallengeService({}).run(only=["b03"])
    cmd = calls[0][0]
    assert cmd[cmd.index("--set") + 1] == "open" and cmd[cmd.index("--only") + 1] == "b03"


@pytest.mark.parametrize("returncode, summary", [(1, SUMMARY), (0, None)])
def test_a_failed_run_gives_none(monkeypatch, returncode, summary):
    run, _ = fake_run(summary=summary, returncode=returncode)
    monkeypatch.setattr(challenge_service.subprocess, "run", run)
    assert ChallengeService({}).run() is None


def test_never_two_runs_at_once(monkeypatch):
    service = ChallengeService({})
    service._lock.acquire()
    monkeypatch.setattr(challenge_service.subprocess, "run", MagicMock())
    assert service.run() is None
    challenge_service.subprocess.run.assert_not_called()


def test_the_summary_reads_like_a_report():
    text = challenge_service.describe(SUMMARY)
    assert "34 von 36" in text and "14 von 16" in text and "2 Schwächen" in text


# ----------------------------------------------------------------------
# TrinityCore: Befehl -> Lauf -> Bericht -> Selbstentwicklung
# ----------------------------------------------------------------------
def core_with(summary, enabled=True, self_dev=True):
    from backend.tests.test_main import make_core

    core = make_core()
    core.challenge = MagicMock(enabled=enabled)
    core.challenge.run.return_value = summary
    core.self_dev = MagicMock(enabled=self_dev)
    core.telegram = MagicMock()
    core.notify = MagicMock()
    core.trigger_self_dev_cycle = MagicMock()
    return core


def test_weaknesses_lead_to_a_report_and_a_self_development_cycle():
    core = core_with(SUMMARY)
    core.trigger_challenge_cycle()
    text = core.telegram.send_message_sync.call_args.args[0]
    assert "34 von 36" in text
    core.notify.assert_called_with(text, level="info")
    core.trigger_self_dev_cycle.assert_called_once()


def test_everything_passed_means_no_cycle():
    core = core_with({**SUMMARY, "failed": [], "open": {**SUMMARY["open"], "bestanden": 36}})
    core.trigger_challenge_cycle()
    core.trigger_self_dev_cycle.assert_not_called()
    assert "36 von 36" in core.telegram.send_message_sync.call_args.args[0]


def test_a_failed_run_or_a_switched_off_camp_is_reported_honestly():
    core = core_with(None)
    core.trigger_challenge_cycle()
    assert "konnte nicht laufen" in core.telegram.send_message_sync.call_args.args[0]
    core = core_with(SUMMARY, enabled=False)
    core.trigger_challenge_cycle()
    core.challenge.run.assert_not_called()
    assert "challenge.enabled" in core.telegram.send_message_sync.call_args.args[0]


# ----------------------------------------------------------------------
# Wirkungsprüfung nach dem Deploy
# ----------------------------------------------------------------------
def deployed(evidence_kind="herausforderung"):
    entry = {"id": "sd-1", "created_at": "2026-10-23T18:00:00+00:00", "status": "deployed",
             "description": "„mach … auf“ als Windows-Befehl erkennen",
             "evidence": {"key": "herausforderung:b03:backend/agents/orchestrator.py:classify_intent",
                          "kind": evidence_kind, "summary": "Herausforderung „Mach YouTube auf“ …"}}
    self_optimize.OPTIMIZE_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    self_optimize.OPTIMIZE_QUEUE_PATH.write_text(json.dumps([entry]), encoding="utf-8")


def test_after_a_deploy_the_challenge_is_repeated_once_and_the_result_reported():
    deployed()
    core = core_with({**SUMMARY, "failed": [], "open": {**SUMMARY["open"], "bestanden": 1, "gesamt": 1}})
    assert core.recheck_challenge_effects() == 1
    core.challenge.run.assert_called_once_with(only=["b03"])
    recheck = self_optimize.get_suggestion_by_id("sd-1")["challenge_recheck"]
    assert recheck["passed"] is True and recheck["challenges"] == ["b03"]
    assert "jetzt bestanden" in core.telegram.send_message_sync.call_args.args[0]
    assert core.recheck_challenge_effects() == 0                     # nur einmal
    core.challenge.run.assert_called_once()


def test_a_still_failing_challenge_is_reported_as_such():
    deployed()
    core = core_with({**SUMMARY, "failed": ["b03"]})
    core.recheck_challenge_effects()
    assert self_optimize.get_suggestion_by_id("sd-1")["challenge_recheck"]["passed"] is False
    assert "noch nicht bestanden" in core.telegram.send_message_sync.call_args.args[0]


def test_a_bundled_evidence_rechecks_all_its_challenges():
    deployed()
    queue = json.loads(self_optimize.OPTIMIZE_QUEUE_PATH.read_text(encoding="utf-8"))
    queue[0]["evidence"].update(key="herausforderung:befehl-windows:backend/agents/orchestrator.py:classify_intent",
                                challenges=["b03", "b10", "b11"])
    self_optimize.OPTIMIZE_QUEUE_PATH.write_text(json.dumps(queue), encoding="utf-8")
    core = core_with({**SUMMARY, "failed": ["b11"]})
    core.recheck_challenge_effects()
    core.challenge.run.assert_called_once_with(only=["b03", "b10", "b11"])
    recheck = self_optimize.get_suggestion_by_id("sd-1")["challenge_recheck"]
    assert recheck["passed"] is False and recheck["still_failing"] == ["b11"]
    assert "3 Herausforderungen" in core.telegram.send_message_sync.call_args.args[0]


def test_other_deploys_are_not_rechecked_here():
    deployed(evidence_kind="antwort")
    core = core_with(SUMMARY)
    assert core.recheck_challenge_effects() == 0
    core.challenge.run.assert_not_called()


def test_the_service_is_protected_from_self_development():
    ok, _ = self_optimize.validate_target_files(["backend/services/challenge_service.py"])
    assert not ok
