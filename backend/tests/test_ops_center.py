"""Operations Center (Zieldatei 46.4 und 56.3, Produktreife Schritt 5a): Zustände aus Aufgaben und Workflows.

Jeder TaskManager hier bekommt ein eigenes log_fn, sonst schriebe er in das echte interactions.json."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from backend.services import ops_center, task_manager, workflows
from backend.services.task_manager import FAILED, TaskManager

NOW = datetime(2026, 11, 24, 12, 0, 0)


def task(task_id, status="running", **extra):
    base = {"task_id": task_id, "task_type": "research", "type_label": "Recherche", "description": f"Aufgabe {task_id}",
            "status": status, "progress": None, "started_at": "2026-11-24T11:00:00", "finished_at": None,
            "cancellable": status in ("running", "paused", "blocked"), "pausable": status in ("running", "paused"),
            "blocked_reason": "", "error": "", "tokens": 0, "cost_usd": 0.0,
            "agents": ["Trinity", "Recherche", "qwen2.5:7b"], "models": ["qwen2.5:7b"], "attempt": 1,
            "max_attempts": 1, "retryable": False, "question": "", "next_step": "", "updates": []}
    return base | extra


def workflow(wid, status="in_progress", context="personal", **extra):
    base = {"id": wid, "kind": "research_report", "context": context, "title": f"Bericht {wid}", "status": status,
            "reason": "", "version": 2, "report": "", "progress": 0.5, "started_at": "2026-11-24T10:00:00",
            "model": "", "location": "", "history": [{"at": "2026-11-24T10:00:00", "status": "queued",
                                                       "actor": "nutzer", "reason": "Auftrag erstellt", "version": 1}]}
    return base | extra


def test_every_known_state_is_mapped_and_nothing_is_invented():
    task_states = {task_manager.RUNNING, task_manager.PAUSED, task_manager.BLOCKED, *task_manager.FINISHED_STATES}
    assert set(ops_center.TASK_STATES) == task_states
    source = Path(workflows.__file__).read_text(encoding="utf-8")
    used = set(re.findall(r'_transition\(item, "([a-z_]+)"', source)) | set(workflows.FINAL)
    assert set(ops_center.WORKFLOW_STATES) == used
    targets = set(ops_center.TASK_STATES.values()) | set(ops_center.WORKFLOW_STATES.values())
    assert targets == set(ops_center.STATES), "jeder der sieben Zustände kommt vor, kein achter"
    assert len(ops_center.STATES) == 7


def test_failed_rejected_or_unknown_is_never_done():
    for status in ("failed", "cancelled"):
        assert ops_center.TASK_STATES[status] != ops_center.DONE
    for status in ("rejected", "cancelled", "expired", "blocked", "review"):
        assert ops_center.WORKFLOW_STATES[status] != ops_center.DONE
    rows = ops_center.build([task("a", "explodiert")], [workflow("w", "seltsam")], "personal", NOW)
    assert {r["state"] for r in rows} == {ops_center.BLOCKED}
    assert all(r["reason"].startswith("unbekannter Zustand") for r in rows)


def test_a_workflow_is_one_row_even_with_its_finished_task():
    done = task("t1", "completed", workflow="w1", tokens=1200, cost_usd=0.0021, finished_at="2026-11-24T11:30:00")
    rows = ops_center.build([done], [workflow("w1", "review", report="Recherche/Bericht.md")], "personal", NOW)
    assert len(rows) == 1
    row = rows[0]
    assert row["kind"] == "workflow" and row["state"] == "Freigabe erforderlich" and row["inbox"] is True
    assert row["tokens"] == 1200 and row["cost_usd"] == 0.0021 and row["task_id"] == "t1"
    assert row["responsible"] == "Recherche" and row["models"] == ["qwen2.5:7b"]
    assert "qwen2.5:7b" not in row["agents"] and row["result"] == "Recherche/Bericht.md"
    assert row["controls"] == {"pause": False, "resume": False, "cancel": False, "retry": False}


def test_rejected_workflow_is_cancelled_with_its_reason():
    item = workflow("w2", "rejected", reason="Quellen zu alt",
                    history=[{"at": "2026-11-24T11:45:00", "status": "rejected", "actor": "nutzer",
                              "reason": "Quellen zu alt", "version": 5}])
    row = ops_center.build([], [item], "personal", NOW)[0]
    assert row["state"] == "Abgebrochen" and row["reason"] == "Quellen zu alt"
    assert row["finished_at"] == "2026-11-24T11:45:00" and row["duration_s"] == 6300.0


def test_context_separates_personal_and_work():
    tasks = [task("p1"), task("w-task", workflow="ww")]
    items = [workflow("ww", context="work"), workflow("pp", context="personal")]
    work = ops_center.build(tasks, items, "work", NOW)
    assert [r["id"] for r in work] == ["workflow:ww"]
    personal = ops_center.build(tasks, items, "personal", NOW)
    assert sorted(r["id"] for r in personal) == ["task:p1", "workflow:pp"]


def test_open_work_comes_first_then_newest():
    old_running = task("a", started_at="2026-11-24T08:00:00")
    new_done = task("b", "completed", started_at="2026-11-24T11:50:00", finished_at="2026-11-24T11:55:00")
    new_running = task("c", started_at="2026-11-24T11:40:00")
    rows = ops_center.build([old_running, new_done, new_running], [], "personal", NOW)
    assert [r["task_id"] for r in rows] == ["c", "a", "b"]
    assert rows[2]["duration_s"] == 300.0 and rows[0]["duration_s"] == 1200.0


def test_controls_follow_what_the_task_supports():
    rows = {r["task_id"]: r for r in ops_center.build(
        [task("run"), task("pause", "paused"), task("fail", "failed", retryable=True, error="Netz weg"),
         task("ask", "blocked", question="Welche Stadt?")], [], "personal", NOW)}
    assert rows["run"]["controls"] == {"pause": True, "resume": False, "cancel": True, "retry": False}
    assert rows["pause"]["controls"]["resume"] is True and rows["pause"]["reason"] == "pausiert"
    assert rows["fail"]["controls"]["retry"] is True and rows["fail"]["reason"] == "Netz weg"
    assert rows["fail"]["state"] == "Fehlgeschlagen"
    assert rows["ask"]["inbox"] is True and rows["ask"]["reason"] == "Welche Stadt?"


def test_a_manual_retry_is_its_own_run_and_points_back():
    log = []
    tasks = TaskManager({"tasks": {"retry_delay_seconds": 0.01}}, log_fn=lambda *a, **k: log.append(k))

    def work(_task_id):
        raise ConnectionError("Netz weg")

    first = tasks.start_thread_task("research", work, "Recherche", announce=False, retryable=True)
    assert tasks.wait(first, 5).status == FAILED
    second = tasks.retry_task(first)
    assert second and tasks.wait(second, 5).status == FAILED
    public = {t["task_id"]: t for t in tasks.history()}
    assert set(public) == {first, second}, "der erste Lauf bleibt stehen"
    assert public[second]["retry_of"] == first and "retry_of" not in public[first]
    assert public[first]["agents"] == ["Trinity", "Recherche"] and public[first]["models"] == []
    rows = {r["task_id"]: r for r in ops_center.build(tasks.history(), [], "personal")}
    assert rows[second]["retry_of"] == first and rows[first]["retry_of"] == ""


def test_ops_get_answers_for_the_current_context():
    from backend.tests.test_main_panels import ask, make_core

    core = make_core()
    core.task_manager.history = lambda: [task("p1")]
    core.workflows.snapshot = lambda: [workflow("ww", context="work")]
    reply = ask(core, {"type": "ops_get"})[0]
    assert reply["type"] == "ops_info" and reply["context"] == "personal" and reply["context_label"] == "Personal"
    assert [r["id"] for r in reply["items"]] == ["task:p1"]
    core.context = "work"
    reply = ask(core, {"type": "ops_get"})[0]
    assert [r["id"] for r in reply["items"]] == ["workflow:ww"] and reply["context_label"] == "Work"
