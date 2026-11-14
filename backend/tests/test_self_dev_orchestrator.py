"""
Tests für SelfDevOrchestrator — die State-Machine, die Zieldatei Block 5
umsetzt. Alle Unterservices (ModelRouter, TelegramService, CodeGenService,
SelfTestService, GitWorkspaceService) sind gemockt — dieses Modul testet
NUR die Sequenzierung/State-Machine-Logik, nicht die einzelnen Services
selbst (die haben ihre eigenen echten Tests, siehe test_code_gen_service.py
etc.). Queue-Operationen laufen über die echte self_optimize.py-Queue,
aber isoliert in tmp_path (nie die echte optimize_queue.json).
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from backend.agents import self_dev_orchestrator as sdo
from backend.agents.self_dev_orchestrator import SelfDevOrchestrator
from backend.services import self_optimize


EFFECT_OK = {"ok": True, "new": [], "changed": ["ModelRouter.ask"], "unused": [],
             "callers": {"ModelRouter.ask": ["backend/main.py"]}, "problems": []}


@pytest.fixture(autouse=True)
def isolated_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(self_optimize, "INTERACTIONS_PATH", tmp_path / "interactions.json")
    monkeypatch.setattr(self_optimize, "OPTIMIZE_QUEUE_PATH", tmp_path / "optimize_queue.json")
    # Real reproduziert (2026-09-20): ohne diesen Patch schreibt jeder Test, der
    # bis _deploy() kommt (z.B. test_handle_decision_approve_deploys_and_restarts),
    # eine echte last_deploy.json mit einer Fake-SHA ("deadbeef01234567") in den
    # ECHTEN Projekt-Pfad (LAST_DEPLOY_MARKER = WORKTREES_DIR.parent/"last_deploy.json")
    # — run_supervised.py hält danach für 5 Minuten JEDEN Absturz für deploy-bezogen,
    # nur weil vorher `pytest` lief. autouse statt Einzel-Patch pro Test, damit kein
    # künftiger Test denselben Fehler wiederholen kann.
    monkeypatch.setattr(sdo, "LAST_DEPLOY_MARKER", tmp_path / "last_deploy.json")
    # P1.0: die Wirkungsprüfung liest echte Dateien — hier gibt es nur einen erfundenen Worktree-Pfad
    # (wie Codegen/Tests/Telegram nachgebildet; eigene Tests in test_change_check.py).
    monkeypatch.setattr(sdo.change_check, "check", lambda worktree, target: dict(EFFECT_OK))
    yield


def make_suggestion(**overrides) -> dict:
    entry = {
        "id": "sd-test-1",
        "created_at": "2026-09-07T00:00:00+00:00",
        "timestamp": "2026-09-07T00:00:00+00:00",
        "based_on_interactions": 1,
        "suggestion": "Timeout erhöhen",
        "description": "Timeout erhöhen",
        "rationale": "Häufige Timeouts",
        "target_files": ["backend/services/model_router.py"],
        "category": "reliability",
        "status": "proposed",
        "mentioned": False,
    }
    entry.update(overrides)
    queue = self_optimize._read_optimize_queue()
    queue.append(entry)
    self_optimize.OPTIMIZE_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    import json

    self_optimize.OPTIMIZE_QUEUE_PATH.write_text(json.dumps(queue), encoding="utf-8")
    return entry


def make_orchestrator(**service_overrides):
    telegram = MagicMock()
    telegram.send_approval_request.return_value = "msg-1"
    code_gen = MagicMock()
    code_gen.generate_patch.return_value = {"ok": True, "patch_text": "diff", "error": None}
    self_test = MagicMock()
    self_test.run_all.return_value = {"overall_pass": True, "backend_pytest": {"passed": 5, "total": 5}}
    git_ws = MagicMock()
    git_ws.snapshot_live_state.return_value = "abc123"
    git_ws.create_worktree.return_value = (True, "/fake/worktree/sd-test-1")
    git_ws.apply_patch.return_value = (True, "applied")
    git_ws.deploy_target_files.return_value = (True, "deadbeef01234567")
    broadcast = MagicMock()
    restart = MagicMock()

    overrides = {
        "telegram_service": telegram, "code_gen_service": code_gen, "self_test_service": self_test,
        "git_workspace_service": git_ws,
    }
    overrides.update(service_overrides)

    orch = SelfDevOrchestrator(
        # Zieldatei 6.4: der Kern-Pfad läuft nur im Entwicklermodus — hier an, bis weit in die Zukunft
        settings={"self_dev": {"enabled": True}, "dev_mode": {"until": "2999-01-01T00:00:00+00:00"}},
        model_router=MagicMock(),
        broadcast_fn=broadcast,
        restart_fn=restart,
        **overrides,
    )
    return orch, telegram, code_gen, self_test, git_ws, broadcast, restart


# ----------------------------------------------------------------------
def test_happy_path_reaches_awaiting_approval():
    make_suggestion()
    orch, telegram, code_gen, self_test, git_ws, broadcast, restart = make_orchestrator()

    orch._run_pipeline("sd-test-1")

    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "awaiting_approval"
    assert entry["approval"]["telegram_message_id"] == "msg-1"
    telegram.send_approval_request.assert_called_once()
    git_ws.discard_worktree.assert_not_called()  # Worktree bleibt bis zur Entscheidung
    restart.assert_not_called()


def test_broadcast_failure_after_telegram_sent_does_not_revert_awaiting_approval():
    """Real beobachtet (2026-09-20, Testskript-Artefakt): ein fehlschlagender
    Broadcast NACH einer bereits erfolgreich verschickten Telegram-Anfrage
    riss den bereits validen awaiting_approval-Zustand auf infra_failed
    zurück und verwarf den Worktree — ein echter Genehmigen-Klick wäre
    danach ins Leere gelaufen. _safe_broadcast() darf das nicht mehr."""
    make_suggestion()
    orch, telegram, code_gen, self_test, git_ws, _broadcast, restart = make_orchestrator()
    orch.broadcast = MagicMock(side_effect=RuntimeError("Broadcast kaputt"))

    orch._run_pipeline("sd-test-1")

    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "awaiting_approval"
    assert entry["approval"]["telegram_message_id"] == "msg-1"
    git_ws.discard_worktree.assert_not_called()


def test_codegen_failure_marks_codegen_failed_and_discards_worktree():
    make_suggestion()
    code_gen = MagicMock()
    code_gen.generate_patch.return_value = {"ok": False, "patch_text": None, "error": "kein Diff"}
    orch, telegram, _, self_test, git_ws, broadcast, restart = make_orchestrator(code_gen_service=code_gen)

    orch._run_pipeline("sd-test-1")

    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "codegen_failed"
    git_ws.discard_worktree.assert_called_once_with("sd-test-1")
    telegram.send_approval_request.assert_not_called()
    self_test.run_all.assert_not_called()


def test_apply_failure_retries_once_then_succeeds():
    make_suggestion()
    code_gen = MagicMock()
    code_gen.generate_patch.side_effect = [
        {"ok": True, "patch_text": "bad-diff", "error": None},
        {"ok": True, "patch_text": "good-diff", "error": None},
    ]
    git_ws = MagicMock()
    git_ws.snapshot_live_state.return_value = "abc123"
    git_ws.create_worktree.return_value = (True, "/fake/wt")
    git_ws.apply_patch.side_effect = [(False, "hunk failed"), (True, "applied")]
    git_ws.deploy_target_files.return_value = (True, "sha")

    orch, telegram, _, self_test, _, _, _ = make_orchestrator(code_gen_service=code_gen, git_workspace_service=git_ws)
    orch._run_pipeline("sd-test-1")

    assert code_gen.generate_patch.call_count == 2
    # zweiter Aufruf bekam den echten Fehler als Reparatur-Hinweis
    assert git_ws.apply_patch.call_count == 2
    second_call_kwargs = code_gen.generate_patch.call_args_list[1].kwargs
    assert second_call_kwargs.get("prior_error") == "hunk failed"
    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "awaiting_approval"


def test_apply_failure_twice_marks_codegen_failed():
    make_suggestion()
    code_gen = MagicMock()
    code_gen.generate_patch.return_value = {"ok": True, "patch_text": "diff", "error": None}
    git_ws = MagicMock()
    git_ws.snapshot_live_state.return_value = "abc123"
    git_ws.create_worktree.return_value = (True, "/fake/wt")
    git_ws.apply_patch.return_value = (False, "always broken")

    orch, telegram, _, self_test, _, _, _ = make_orchestrator(code_gen_service=code_gen, git_workspace_service=git_ws)
    orch._run_pipeline("sd-test-1")

    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "codegen_failed"
    git_ws.discard_worktree.assert_called_once()


def test_test_failure_marks_test_failed():
    make_suggestion()
    self_test = MagicMock()
    self_test.run_all.return_value = {"overall_pass": False, "backend_pytest": {"passed": 3, "total": 5}}
    orch, telegram, _, _, git_ws, _, _ = make_orchestrator(self_test_service=self_test)

    orch._run_pipeline("sd-test-1")

    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "test_failed"
    assert entry["test"]["overall_pass"] is False
    git_ws.discard_worktree.assert_called_once()
    telegram.send_approval_request.assert_not_called()


def test_a_failed_cycle_tells_the_user_instead_of_staying_silent():
    """2026-10-23 (echt): „starte deinen Selbstentwicklungszyklus“ -> „melde mich, falls ja“ -> Tests rot -> Stille.
    Der Nutzer sah nur im Log, dass überhaupt etwas gelaufen war."""
    make_suggestion(description="Metadaten der Codebase regelmäßig aktualisieren")
    self_test = MagicMock()
    self_test.run_all.return_value = {"overall_pass": False, "backend_pytest": {"failed": 11, "total": 1957}}
    orch, telegram, _, _, _, broadcast, _ = make_orchestrator(self_test_service=self_test)

    orch._run_pipeline("sd-test-1")

    text = telegram.send_message_sync.call_args.args[0]
    assert "Metadaten der Codebase regelmäßig aktualisieren" in text and "11 von 1957 Tests" in text
    assert "nichts geändert" in text
    assert broadcast.call_args.args[0] == {"type": "notify", "level": "info", "text": text}


def test_a_codegen_failure_is_reported_too_and_a_broken_telegram_changes_nothing():
    make_suggestion()
    code_gen = MagicMock()
    code_gen.generate_patch.return_value = {"ok": False, "patch_text": None, "error": "kein Diff"}
    orch, telegram, _, _, _, _, _ = make_orchestrator(code_gen_service=code_gen)
    telegram.send_message_sync.side_effect = RuntimeError("Telegram weg")

    orch._run_pipeline("sd-test-1")

    assert self_optimize.get_suggestion_by_id("sd-test-1")["status"] == "codegen_failed"
    assert "nicht in funktionierenden Code umsetzen" in telegram.send_message_sync.call_args.args[0]


def test_telegram_unreachable_reverts_to_proposed():
    make_suggestion()
    telegram = MagicMock()
    telegram.send_approval_request.return_value = None
    orch, _, _, _, git_ws, broadcast, _ = make_orchestrator(telegram_service=telegram)

    orch._run_pipeline("sd-test-1")

    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "proposed"
    git_ws.discard_worktree.assert_called_once()


def test_canary_mode_auto_approves_and_deploys_without_telegram():
    make_suggestion(target_files=["backend/services/_selfdev_canary.py"])
    orch, telegram, _, _, git_ws, broadcast, restart = make_orchestrator()
    orch.canary_mode = True
    orch.canary_target_file = "backend/services/_selfdev_canary.py"

    orch._run_pipeline("sd-test-1")

    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "deployed"
    assert entry["deploy"]["auto_approved"] is True
    telegram.send_approval_request.assert_not_called()
    telegram.send_message_sync.assert_not_called()  # auto-approved: keine Telegram-Bestätigung nötig
    restart.assert_called_once()


def test_canary_mode_does_not_auto_approve_real_suggestions():
    make_suggestion(target_files=["backend/services/model_router.py"])  # NICHT die Kanarienvogel-Datei
    orch, telegram, _, _, _, _, restart = make_orchestrator()
    orch.canary_mode = True
    orch.canary_target_file = "backend/services/_selfdev_canary.py"

    orch._run_pipeline("sd-test-1")

    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "awaiting_approval"  # normaler Telegram-Weg, kein Auto-Approve
    restart.assert_not_called()


# ----------------------------------------------------------------------
# Genehmigung / Ablehnung
# ----------------------------------------------------------------------
def test_handle_decision_approve_deploys_and_restarts():
    make_suggestion(status="awaiting_approval", approval={"telegram_message_id": "msg-1", "expires_at": None})
    orch, telegram, _, _, git_ws, broadcast, restart = make_orchestrator()

    orch.handle_decision("sd-test-1", "approve")

    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "deployed"
    assert entry["deploy"]["commit_sha"] == "deadbeef01234567"
    assert entry["approval"]["decision"] == "approve" and entry["approval"]["decided_at"]   # Testplan 27.09.
    assert entry["approval"]["telegram_message_id"] == "msg-1"
    telegram.clear_approval_buttons.assert_called_once_with("msg-1")
    telegram.send_message_sync.assert_called_once()
    restart.assert_called_once()


def test_deploy_writes_crash_loop_marker_for_run_supervised(tmp_path, monkeypatch):
    import backend.agents.self_dev_orchestrator as sdo

    marker = tmp_path / "last_deploy.json"
    monkeypatch.setattr(sdo, "LAST_DEPLOY_MARKER", marker)
    make_suggestion(status="awaiting_approval", approval={"telegram_message_id": "msg-1", "expires_at": None})
    orch, *_ = make_orchestrator()

    orch.handle_decision("sd-test-1", "approve")

    assert marker.exists()
    data = json.loads(marker.read_text(encoding="utf-8"))
    assert data["commit_sha"] == "deadbeef01234567"
    assert "deployed_at_epoch" in data


def test_handle_decision_reject_discards_and_rolls_back():
    make_suggestion(status="awaiting_approval", approval={"telegram_message_id": "msg-1", "expires_at": None})
    orch, telegram, _, _, git_ws, broadcast, restart = make_orchestrator()

    orch.handle_decision("sd-test-1", "reject")

    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "rolled_back" and entry["approval"]["decision"] == "reject"
    git_ws.discard_worktree.assert_called_once_with("sd-test-1")
    restart.assert_not_called()
    assert "Abgelehnt" in telegram.send_message_sync.call_args[0][0]


def test_handle_decision_is_idempotent_second_call_noop():
    make_suggestion(status="awaiting_approval", approval={"telegram_message_id": "msg-1", "expires_at": None})
    orch, telegram, _, _, git_ws, _, restart = make_orchestrator()

    orch.handle_decision("sd-test-1", "approve")
    assert restart.call_count == 1

    orch.handle_decision("sd-test-1", "approve")  # z.B. doppelt zugestelltes Telegram-Update
    assert restart.call_count == 1  # kein zweites Deploy


def test_handle_decision_ignores_unknown_suggestion():
    orch, telegram, *_ = make_orchestrator()
    orch.handle_decision("does-not-exist", "approve")  # darf nicht crashen
    telegram.clear_approval_buttons.assert_not_called()


def test_handle_telegram_update_wires_callback_to_decision():
    make_suggestion(status="awaiting_approval", approval={"telegram_message_id": "msg-1", "expires_at": None})
    orch, telegram, _, _, git_ws, _, restart = make_orchestrator()
    telegram.parse_approval_callback.return_value = ("approve", "sd-test-1", "cbq-1", "msg-1")

    orch.handle_telegram_update({"callback_query": {"data": "sd:approve:sd-test-1"}})

    telegram.answer_callback_query.assert_called_once_with("cbq-1")
    restart.assert_called_once()


def test_handle_telegram_update_ignores_non_callback():
    orch, telegram, *_ = make_orchestrator()
    telegram.parse_approval_callback.return_value = None
    orch.handle_telegram_update({"message": {"text": "hallo"}})
    telegram.answer_callback_query.assert_not_called()


# ----------------------------------------------------------------------
# Timeout-Sweep
# ----------------------------------------------------------------------
def test_expire_stale_approvals_expires_only_past_deadline():
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    make_suggestion(id="sd-old", status="awaiting_approval", approval={"expires_at": past})
    make_suggestion(id="sd-fresh", status="awaiting_approval", approval={"expires_at": future})

    orch, _, _, _, git_ws, _, _ = make_orchestrator()
    expired_count = orch.expire_stale_approvals()

    assert expired_count == 1
    assert self_optimize.get_suggestion_by_id("sd-old")["status"] == "expired"
    assert self_optimize.get_suggestion_by_id("sd-fresh")["status"] == "awaiting_approval"
    git_ws.discard_worktree.assert_called_once_with("sd-old")


# ----------------------------------------------------------------------
# Crash-Recovery
# ----------------------------------------------------------------------
def test_recovery_discards_worktree_for_unsafe_statuses_on_construction():
    make_suggestion(id="sd-stuck", status="testing")
    make_suggestion(id="sd-fine", status="awaiting_approval", approval={"expires_at": None})

    orch, _, _, _, git_ws, _, _ = make_orchestrator()  # Konstruktor ruft _recover_on_startup()

    assert self_optimize.get_suggestion_by_id("sd-stuck")["status"] == "discarded_after_crash"
    assert self_optimize.get_suggestion_by_id("sd-fine")["status"] == "awaiting_approval"  # unangetastet
    git_ws.discard_worktree.assert_called_once_with("sd-stuck")


# ----------------------------------------------------------------------
# Threading-Wrapper (dünner Smoke-Test — die eigentliche Logik ist oben
# über _run_pipeline synchron/deterministisch getestet)
# ----------------------------------------------------------------------
def test_advance_to_proof_runs_in_background_and_completes():
    make_suggestion()
    orch, telegram, *_ = make_orchestrator()

    orch.advance_to_proof("sd-test-1")
    # Auf einen ENDzustand warten — unter Last (volle Suite) stand hier sonst schon
    # „codegen_running“ statt „proposed“, und der Test prüfte einen Zwischenstand.
    for _ in range(200):
        if self_optimize.get_suggestion_by_id("sd-test-1")["status"] not in ("proposed", "codegen_running", "testing"):
            break
        time.sleep(0.05)

    assert self_optimize.get_suggestion_by_id("sd-test-1")["status"] == "awaiting_approval"


def test_an_unusable_model_answer_gets_one_repair_attempt_with_the_error():
    """C2 (2026-09-26, echt gefunden): der Retry griff nur bei gescheitertem `git apply` — das passiert
    mit dem mechanischen Diff nie; eine unbrauchbare Modell-Antwort bekam keinen zweiten Versuch."""
    make_suggestion()
    code_gen = MagicMock()
    code_gen.generate_patch.side_effect = [
        {"ok": False, "patch_text": None, "error": "Das ist das Format-Beispiel", "retryable": True},
        {"ok": True, "patch_text": "good-diff", "error": None, "retryable": False},
    ]
    orch, telegram, _, self_test, git_ws, _, _ = make_orchestrator(code_gen_service=code_gen)
    orch._run_pipeline("sd-test-1")
    assert code_gen.generate_patch.call_args_list[1].kwargs["prior_error"] == "Das ist das Format-Beispiel"
    assert self_optimize.get_suggestion_by_id("sd-test-1")["status"] == "awaiting_approval"


def test_a_timeout_is_not_repeated():
    make_suggestion()
    code_gen = MagicMock()
    code_gen.generate_patch.return_value = {"ok": False, "patch_text": None, "error": "Zeitlimit", "retryable": False}
    orch, _, _, _, _, _, _ = make_orchestrator(code_gen_service=code_gen)
    orch._run_pipeline("sd-test-1")
    assert code_gen.generate_patch.call_count == 1
    assert self_optimize.get_suggestion_by_id("sd-test-1")["status"] == "codegen_failed"


def test_a_failed_codegen_keeps_both_reasons_for_diagnosis():
    """C2 (2026-09-26): vorher stand nur „kein anwendbarer Patch nach 2 Versuchen“ im Vorschlag."""
    make_suggestion()
    code_gen = MagicMock()
    code_gen.generate_patch.side_effect = [
        {"ok": False, "patch_text": None, "error": "Den Import backend.services.water_level gibt es nicht", "retryable": True},
        {"ok": False, "patch_text": None, "error": "Der Code enthält Platzhalter", "retryable": True},
    ]
    orch, _, _, _, _, _, _ = make_orchestrator(code_gen_service=code_gen)
    orch._run_pipeline("sd-test-1")
    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "codegen_failed"
    assert "1. Den Import backend.services.water_level gibt es nicht" in entry["error"]
    assert "2. Der Code enthält Platzhalter" in entry["error"]


def test_local_models_are_unloaded_before_the_worktree_test_suite():
    """2026-09-27 (echt gemessen): mit geladenem 14B-Modell blieben nur 1–2 GB für ~1.600 Tests."""
    make_suggestion()
    orch, _, _, self_test, _, _, _ = make_orchestrator()
    order = []
    orch.router.local.unload_all.side_effect = lambda: order.append("entladen") or ["qwen2.5-coder:14b"]
    self_test.run_all.side_effect = lambda *a: order.append("tests") or {"overall_pass": True, "backend_pytest": {}}
    orch._run_pipeline("sd-test-1")
    assert order == ["entladen", "tests"]


def test_unloading_before_tests_can_be_switched_off_and_never_breaks_the_pipeline():
    make_suggestion()
    orch, _, _, _, _, _, _ = make_orchestrator()
    orch.unload_models_before_tests = False
    orch._run_pipeline("sd-test-1")
    orch.router.local.unload_all.assert_not_called()

    make_suggestion(id="sd-test-2")
    orch, _, _, _, _, _, _ = make_orchestrator()
    orch.router.local.unload_all.side_effect = RuntimeError("Ollama weg")
    orch._run_pipeline("sd-test-2")
    orch.router.local.unload_all.assert_called_once()
    assert self_optimize.get_suggestion_by_id("sd-test-2")["status"] == "awaiting_approval"


# ----------------------------------------------------------------------
# 4.2a (2026-09-27) — Rauchtest für neue Intents vor der Testsuite
# ----------------------------------------------------------------------
PEGEL = ["Wie hoch ist der Pegel am Rhein in Köln?", "Pegel Rhein Köln bitte", "Sag mir den Pegel vom Rhein"]
PROBE_OK = {"ok": True, "intent": "rhein_pegel", "problems": [], "uses": ["Web-Recherche"], "keywords": ["pegel"],
            "examples_matched": "3/3", "foreign_checked": 2, "foreign_hijacked": []}


def _new_intent_suggestion():
    return make_suggestion(category="new_intent", intent_name="rhein_pegel", examples=PEGEL,
                           target_files=["backend/agents/orchestrator.py"])


def test_a_new_intent_is_probed_and_the_result_goes_into_the_telegram_message():
    _new_intent_suggestion()
    for text in PEGEL + ["Öffne Chrome", "Erzähl mir einen Witz"]:
        self_optimize.log_interaction(text, "…", intent="chat")
    orch, telegram, _, self_test, _, _, _ = make_orchestrator()
    self_test.run_intent_probe.return_value = dict(PROBE_OK)

    orch._run_pipeline("sd-test-1")

    args = self_test.run_intent_probe.call_args.args
    assert args == ("/fake/worktree/sd-test-1", "rhein_pegel", PEGEL, ["Öffne Chrome", "Erzähl mir einen Witz"])
    self_test.run_all.assert_called_once()
    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "awaiting_approval" and entry["probe"]["uses"] == ["Web-Recherche"]
    proof = telegram.send_approval_request.call_args.args[1]
    assert "Rauchtest: erkennt 3/3 der Beispiel-Anfragen, fängt keine von 2 anderen" in proof
    assert "nutzt: Web-Recherche" in proof and "Stichwörter: pegel" in proof
    assert "def handle_" not in proof                                          # Ergebnis, nicht Code (Regel ④)


def test_a_failed_probe_stops_before_the_test_suite_and_telegram():
    _new_intent_suggestion()
    orch, telegram, _, self_test, git_ws, _, _ = make_orchestrator()
    self_test.run_intent_probe.return_value = {"ok": False, "problems": ["erkennt nur 0 von 3 Beispiel-Anfragen"]}

    orch._run_pipeline("sd-test-1")

    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "test_failed"
    assert entry["error"] == "Rauchtest nicht bestanden: erkennt nur 0 von 3 Beispiel-Anfragen"
    self_test.run_all.assert_not_called()
    telegram.send_approval_request.assert_not_called()
    git_ws.discard_worktree.assert_called_once_with("sd-test-1")


def test_a_crashing_or_odd_probe_counts_as_failed():
    _new_intent_suggestion()
    orch, telegram, _, self_test, _, _, _ = make_orchestrator()
    self_test.run_intent_probe.side_effect = RuntimeError("kaputt")
    orch._run_pipeline("sd-test-1")
    assert "Rauchtest abgestürzt: kaputt" in self_optimize.get_suggestion_by_id("sd-test-1")["error"]
    telegram.send_approval_request.assert_not_called()


def test_other_suggestions_are_not_probed():
    make_suggestion()
    orch, telegram, _, self_test, _, _, _ = make_orchestrator()
    orch._run_pipeline("sd-test-1")
    self_test.run_intent_probe.assert_not_called()
    assert "Rauchtest" not in telegram.send_approval_request.call_args.args[1]


# ----------------------------------------------------------------------
# P1.0 (2026-09-27) — Wirkungsprüfung für jeden Vorschlag
# ----------------------------------------------------------------------
def test_code_nobody_calls_stops_before_probe_tests_and_telegram(monkeypatch):
    """Wie fd18755 im Testplan: zwei neue Methoden, die nichts aufruft — Tests wären grün gewesen."""
    make_suggestion(target_files=["backend/services/windows_agent.py"])
    unused = {"ok": False, "new": ["WindowsAgentService.open_word_with_confirmation"], "changed": [],
              "unused": ["WindowsAgentService.open_word_with_confirmation"], "callers": {},
              "problems": ["WindowsAgentService.open_word_with_confirmation wird nirgends aufgerufen — "
                           "die Änderung hätte keine Wirkung"]}
    calls = []
    monkeypatch.setattr(sdo.change_check, "check", lambda worktree, target: calls.append((worktree, target)) or unused)
    orch, telegram, _, self_test, git_ws, _, _ = make_orchestrator()

    orch._run_pipeline("sd-test-1")

    assert calls == [("/fake/worktree/sd-test-1", "backend/services/windows_agent.py")]
    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "test_failed" and entry["effect"]["unused"] == unused["unused"]
    assert entry["error"].startswith("Wirkungsprüfung nicht bestanden: WindowsAgentService.open_word_with_confirmation")
    self_test.run_all.assert_not_called()
    self_test.run_intent_probe.assert_not_called()
    telegram.send_approval_request.assert_not_called()
    git_ws.discard_worktree.assert_called_once_with("sd-test-1")


def test_the_effect_goes_into_the_telegram_message():
    make_suggestion()
    orch, telegram, _, _, _, _, _ = make_orchestrator()
    orch._run_pipeline("sd-test-1")
    proof = telegram.send_approval_request.call_args.args[1]
    assert "🔎 Wirkung: geändert: ModelRouter.ask (benutzt in main.py)" in proof
    assert self_optimize.get_suggestion_by_id("sd-test-1")["effect"]["ok"] is True


def test_the_canary_file_skips_the_effect_check(monkeypatch):
    """Der Kanarienvogel-Testmodus ergänzt absichtlich Funktionen, die nichts aufruft."""
    make_suggestion(target_files=["backend/services/_selfdev_canary.py"])
    monkeypatch.setattr(sdo.change_check, "check", lambda worktree, target: pytest.fail("darf nicht laufen"))
    orch, _, _, _, git_ws, _, restart = make_orchestrator()
    orch.canary_mode = True
    orch._run_pipeline("sd-test-1")
    assert self_optimize.get_suggestion_by_id("sd-test-1")["status"] == "deployed"


def test_proof_text_names_every_target_file():
    """Zieldatei 4.9 (2026-10-22): ein Vorschlag darf bis zu drei Dateien ändern — Telegram nennt alle."""
    from backend.agents.self_dev_orchestrator import SelfDevOrchestrator

    text = SelfDevOrchestrator._build_proof_text(
        {"description": "Budget-Warnung", "rationale": "klarer",
         "target_files": ["backend/services/user_messages.py", "backend/services/budget_guard.py"]},
        {"backend_pytest": {"passed": 3, "total": 3}})
    assert "Betroffene Dateien: backend/services/user_messages.py, backend/services/budget_guard.py" in text
    single = SelfDevOrchestrator._build_proof_text(
        {"description": "x", "rationale": "y", "target_files": ["backend/services/user_messages.py"]},
        {"backend_pytest": {"passed": 1, "total": 1}})
    assert "Betroffene Datei: backend/services/user_messages.py" in single


def test_security_review_diffs_at_dev_mode_or_protection_lists_are_never_applied():
    """Security-Review 2026-11-11 (auf Nutzer-Anweisung): auch im Entwicklermodus nie den Modus selbst ändern."""
    from backend.services import self_optimize

    bad = ("--- a/backend/main.py\n+++ b/backend/main.py\n@@ -1 +1 @@\n"
           "-x = 1\n+self.settings['dev_mode'] = {'until': '2999-01-01'}\n")
    assert self_optimize.patch_violation(bad)
    assert self_optimize.patch_violation("--- a/backend/services/config.py\n+++ b/backend/services/config.py\n+x = 1\n")
    assert self_optimize.patch_violation("--- a/x.py\n+++ b/x.py\n-SELF_DEV_PROTECTED_PATHS = {\n+PROTECTED = {\n")
    ok = "--- a/backend/services/weather_service.py\n+++ b/backend/services/weather_service.py\n-a = 1\n+a = 2\n"
    assert self_optimize.patch_violation(ok) is None
    assert "backend/services/config.py" in self_optimize.SELF_DEV_PROTECTED_PATHS
    assert not self_optimize.validate_target_files(["backend/services/config.py"])[0]

    orch, _telegram, code_gen, _self_test, git_ws, _broadcast, _restart = make_orchestrator()
    code_gen.generate_patch.return_value = {"ok": True, "patch_text": bad}
    assert orch._generate_applicable_patch({"id": "x"}, "C:/wt") is None
    git_ws.apply_patch.assert_not_called()
    assert code_gen.generate_patch.call_count == 1                        # kein „Reparatur“-Versuch
