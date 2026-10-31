"""TaskManager (2026-10-31, Presence Layer + Worker Layer): Aufgaben starten sofort, melden Stand und Meilensteine,
lassen sich pausieren, fortsetzen und abbrechen — als Thread und als asyncio-Task."""
from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime, timedelta

import pytest

from backend.services import self_optimize
from backend.services.task_manager import (
    CANCELLED,
    COMPLETED,
    FAILED,
    PAUSED,
    RUNNING,
    TaskCancelled,
    TaskManager,
    current_task_id,
)


def test_start_thread_task_returns_immediately_and_finishes_with_the_result():
    manager = TaskManager()
    gate = threading.Event()

    def work(task_id):
        assert current_task_id() == task_id
        gate.wait(5)
        return {"chat": "fertig"}

    started = time.monotonic()
    task_id = manager.start_thread_task("research", work, "Recherche: Eiffelturm")
    assert time.monotonic() - started < 0.5                       # wartet nicht auf die Arbeit
    status = manager.get_status(task_id)
    assert status.status == RUNNING and status.description == "Recherche: Eiffelturm"
    assert [t.task_id for t in manager.get_all_running()] == [task_id]
    gate.set()
    done = manager.wait(task_id, 5)
    assert done is not None and done.status == COMPLETED and done.result == {"chat": "fertig"}
    assert done.progress == 1.0 and done.finished_at is not None
    assert manager.get_all_running() == [] and not manager.has_running()


def test_a_failing_worker_ends_only_its_task():
    manager = TaskManager()
    task_id = manager.start_thread_task("codegen", lambda _tid: 1 / 0, "Code")
    status = manager.wait(task_id, 5)
    assert status.status == FAILED and "division" in status.error


def test_progress_updates_and_milestones():
    manager = TaskManager()
    gate = threading.Event()
    task_id = manager.start_thread_task("learn", lambda _tid: gate.wait(5), "Lernen: Quanten")
    eta = datetime.now() + timedelta(minutes=12)
    manager.set_progress(task_id, 0.5, "Unterthema 3 von 6", estimated_completion=eta)
    manager.add_update(task_id, "Plan steht")
    manager.add_update(task_id, "Unterthema 3 von 6 fertig", milestone=True)
    public = manager.snapshot()[0]
    assert public["progress"] == 0.5 and public["current_step"] == "Unterthema 3 von 6"
    assert public["estimated_completion"] == eta.isoformat(timespec="seconds")
    assert [u["message"] for u in public["updates"]] == ["Plan steht", "Unterthema 3 von 6 fertig"]
    assert public["icon"] == "🎓" and public["type_label"] == "Lernen"
    pending = manager.pending_milestones()
    assert [(s.task_id, u.message) for s, u in pending] == [(task_id, "Unterthema 3 von 6 fertig")]
    manager.mark_announced(task_id)
    assert manager.pending_milestones() == []
    gate.set()
    manager.wait(task_id, 5)


def test_pause_and_resume_a_thread_worker_at_its_checkpoints():
    manager = TaskManager()
    steps = []

    def work(task_id):
        waited = 0.0
        for step in range(4):
            waited += manager.checkpoint(task_id)
            steps.append(step)
            time.sleep(0.05)
        return {"waited": waited}

    task_id = manager.start_thread_task("research", work, "Recherche")
    time.sleep(0.02)
    assert manager.pause_task(task_id) is True
    assert manager.get_status(task_id).status == PAUSED and manager.is_paused(task_id)
    time.sleep(0.4)
    frozen = list(steps)
    time.sleep(0.3)
    assert steps == frozen                                       # pausiert: kein weiterer Schritt
    assert manager.pause_task(task_id) is False                  # schon pausiert
    assert manager.resume_task(task_id) is True
    status = manager.wait(task_id, 5)
    assert status.status == COMPLETED and steps == [0, 1, 2, 3]
    assert status.result["waited"] >= 0.25
    assert manager.paused_seconds(task_id) >= 0.25
    assert [u.message for u in status.updates] == ["Pausiert.", "Geht weiter."]


def test_cancel_a_thread_worker_at_the_next_checkpoint():
    manager = TaskManager()
    reached = []

    def work(task_id):
        for step in range(50):
            manager.checkpoint(task_id)
            reached.append(step)
            time.sleep(0.02)
        return "nie"

    task_id = manager.start_thread_task("research", work, "Recherche")
    time.sleep(0.1)
    assert manager.cancel_task(task_id) is True
    status = manager.wait(task_id, 5)
    assert status.status == CANCELLED and len(reached) < 50
    assert manager.cancel_task(task_id) is False                 # schon beendet


def test_cancel_wakes_a_paused_worker():
    manager = TaskManager()
    task_id = manager.start_thread_task("research", lambda tid: [manager.checkpoint(tid), time.sleep(0.05),
                                                                 manager.checkpoint(tid)], "Recherche")
    manager.pause_task(task_id)
    manager.cancel_task(task_id)
    assert manager.wait(task_id, 5).status == CANCELLED


def test_a_result_after_a_cancel_request_counts_as_cancelled():
    manager = TaskManager()
    gate = threading.Event()
    task_id = manager.start_thread_task("codegen", lambda _tid: gate.wait(5) and {"chat": "Code"}, "Code")
    manager.cancel_task(task_id)
    gate.set()
    assert manager.wait(task_id, 5).status == CANCELLED            # das Ergebnis wird verworfen


def test_tasks_that_cannot_be_paused_or_cancelled_say_so():
    manager = TaskManager()
    gate = threading.Event()
    task_id = manager.start_thread_task("challenge", lambda _tid: gate.wait(5), "Trainingslager",
                                        cancellable=False, pausable=False)
    assert manager.pause_task(task_id) is False and manager.cancel_task(task_id) is False
    public = manager.snapshot()[0]
    assert public["cancellable"] is False and public["pausable"] is False
    gate.set()
    manager.wait(task_id, 5)


def test_on_cancel_hook_replaces_the_default_cancel():
    manager = TaskManager()
    gate = threading.Event()
    calls = []
    task_id = manager.start_thread_task("learn", lambda _tid: gate.wait(5) and {"task_status": "cancelled"}, "Lernen",
                                        on_cancel=lambda: (calls.append("hook"), gate.set()))
    assert manager.cancel_task(task_id) is True and calls == ["hook"]
    assert manager.wait(task_id, 5).status == CANCELLED


def test_worker_reported_status_wins():
    manager = TaskManager()
    task_id = manager.start_thread_task("learn", lambda _tid: {"task_status": "failed", "error": "keine Quellen"},
                                        "Lernen")
    status = manager.wait(task_id, 5)
    assert status.status == FAILED and status.error == "keine Quellen"


def test_coroutine_task_inside_the_running_loop():
    manager = TaskManager()

    async def work(task_id):
        manager.set_progress(task_id, 0.3, "Schritt 1")
        await manager.acheckpoint(task_id)
        await asyncio.sleep(0.05)
        return current_task_id() == task_id

    async def main():
        task_id = manager.start_task("learn", work, "Lernen: X")       # Fabrik bekommt die task_id
        assert manager.asyncio_task(task_id) is not None
        assert manager.get_status(task_id).status == RUNNING
        await asyncio.wait_for(manager.asyncio_task(task_id), 5)
        return task_id

    task_id = asyncio.run(main())
    status = manager.get_status(task_id)
    assert status.status == COMPLETED and status.result is True


def test_coroutine_task_from_a_thread_runs_on_the_bound_loop_and_can_be_cancelled():
    manager = TaskManager()
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    try:
        manager.bind_loop(loop)

        async def forever():
            await asyncio.sleep(30)

        task_id = manager.start_task("deep", forever(), "Nachdenken")
        deadline = time.monotonic() + 5
        while manager.asyncio_task(task_id) is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert manager.cancel_task(task_id) is True
        assert manager.wait(task_id, 5).status == CANCELLED
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join(5)
        loop.close()


def test_coroutine_without_any_loop_fails_cleanly():
    manager = TaskManager()

    async def work():
        return 1

    task_id = manager.start_task("learn", work(), "Lernen")
    status = manager.get_status(task_id)
    assert status.status == FAILED and "Event-Loop" in status.error


def test_pause_and_cancel_a_coroutine_at_acheckpoint():
    manager = TaskManager()
    seen = []

    async def work(task_id):
        for step in range(40):
            await manager.acheckpoint(task_id)
            seen.append(step)
            await asyncio.sleep(0.01)

    async def main():
        task_id = manager.start_task("learn", work, "Lernen")
        await asyncio.sleep(0.05)
        manager.pause_task(task_id)
        await asyncio.sleep(0.3)
        frozen = len(seen)
        await asyncio.sleep(0.3)
        assert len(seen) == frozen
        manager.cancel_task(task_id)
        await asyncio.sleep(0.4)
        return task_id

    task_id = asyncio.run(main())
    assert manager.get_status(task_id).status == CANCELLED


def test_handoff_is_atomic_with_the_end_of_the_task():
    manager = TaskManager()
    gate = threading.Event()
    running = manager.start_thread_task("research", lambda _tid: gate.wait(5), "Recherche", announce=False)
    assert manager.handoff(running) is True and manager.get_status(running).announce is True
    gate.set()
    manager.wait(running, 5)
    finished = manager.start_thread_task("research", lambda _tid: "schnell", "Recherche", announce=False)
    manager.wait(finished, 5)
    assert manager.handoff(finished) is False and manager.get_status(finished).announce is False


def test_listeners_see_every_step():
    manager = TaskManager()
    events = []
    manager.add_listener(lambda event, status: events.append((event, status.status)))
    manager.add_listener(lambda event, status: 1 / 0)              # ein kaputter Zuhörer stört nicht
    task_id = manager.start_thread_task("research", lambda tid: manager.add_update(tid, "M", milestone=True),
                                        "Recherche")
    manager.wait(task_id, 5)
    assert [e for e, _ in events] == ["started", "milestone", "finished"]
    assert events[-1][1] == COMPLETED


def test_snapshot_keeps_finished_tasks_only_briefly():
    manager = TaskManager()
    task_id = manager.start_thread_task("vision", lambda _tid: "ok", "Bildschirm")
    manager.wait(task_id, 5)
    assert [t["status"] for t in manager.snapshot()] == [COMPLETED]
    manager.keep_finished_seconds = 0.0
    time.sleep(0.01)
    assert manager.snapshot() == []
    assert [t.task_id for t in manager.recently_finished()] == [task_id]


def test_track_marks_work_in_the_calling_thread_and_hides_it_from_itself():
    manager = TaskManager()
    with manager.track("file_analysis", "Datei-Analyse: liste.txt") as task_id:
        assert current_task_id() == task_id
        assert manager.has_running() is True
        assert manager.has_running(exclude_current=True) is False      # der Zug sieht sich nicht selbst
        assert manager.get_all_running(exclude_current=True) == []
        assert manager.get_status(task_id).progress is None             # unbestimmt
    assert current_task_id() is None
    assert manager.get_status(task_id).status == COMPLETED
    with pytest.raises(ValueError):
        with manager.track("indexing", "Codebase-Index") as failing:
            raise ValueError("kaputt")
    assert manager.get_status(failing).status == FAILED


def test_task_cancelled_is_not_swallowed_by_except_exception():
    manager = TaskManager()

    def work(task_id):
        try:
            manager.cancel_task(task_id)
            manager.checkpoint(task_id)
        except Exception:  # noqa: BLE001 — so sehen die Worker in Trinity aus (Regel 4)
            return "verschluckt"
        return "weiter"

    task_id = manager.start_thread_task("research", work, "Recherche")
    assert manager.wait(task_id, 5).status == CANCELLED
    assert issubclass(TaskCancelled, BaseException) and not issubclass(TaskCancelled, Exception)


def test_start_and_end_are_logged_in_interactions_json():
    manager = TaskManager()
    task_id = manager.start_thread_task("research", lambda _tid: "ok", "Recherche: Mond")
    manager.wait(task_id, 5)
    events = [e for e in self_optimize._read_interactions()
              if e.get("type") == "task" and e.get("task_id") == task_id]
    assert [e["event"] for e in events] == ["started", "finished"]
    assert events[-1]["outcome"] == COMPLETED and events[0]["task_type"] == "research"


def test_old_finished_tasks_are_pruned():
    manager = TaskManager()
    ids = [manager.start_thread_task("vision", lambda _tid: "ok", f"T{i}") for i in range(35)]
    for task_id in ids:
        manager.wait(task_id, 5)
    manager.start_thread_task("vision", lambda _tid: "ok", "noch eine")
    assert len(manager._tasks) <= 31
