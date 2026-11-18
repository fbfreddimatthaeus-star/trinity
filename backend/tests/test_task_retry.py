"""Wiederholen nach Regel und Wartepunkt „fehlende Information“ (Zieldatei 27.4 und 28.2, Produktreife Schritt 17).

Jeder TaskManager hier bekommt ein eigenes log_fn — sonst schriebe der Rückfall in das echte interactions.json."""
from __future__ import annotations

import threading
import time

from backend.services import workflows
from backend.services.task_manager import BLOCKED, CANCELLED, COMPLETED, FAILED, TaskManager, failure_text


class GateBlocked(Exception):
    """Gleicher Name wie data_gate.GateBlocked: die Regel prüft den Klassennamen (NO_RETRY_ERRORS)."""


def make(**tasks_settings):
    log = []
    conf = {"tasks": {"retry_delay_seconds": 0.01, **tasks_settings}}
    return TaskManager(conf, log_fn=lambda *a, **k: log.append(k)), log


def events(log):
    return [entry["event"] for entry in log]


def until(check, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


def test_auto_retry_after_a_failure_then_success():
    tasks, log = make()
    calls = []

    def work(task_id):
        calls.append(task_id)
        if len(calls) == 1:
            raise ConnectionError("Netz weg")
        return {"chat": "fertig"}

    task_id = tasks.start_thread_task("research", work, "Recherche: Test", announce=False, retries=1)
    status = tasks.wait(task_id, 5)
    assert status is not None and status.status == COMPLETED
    assert len(calls) == 2 and status.attempt == 2 and status.max_attempts == 2
    messages = [u["message"] for u in status.to_public()["updates"]]
    assert "Fehlgeschlagen: Netz weg. Versuch 2 von 2." in messages
    assert "retry" in events(log)
    assert status.to_public()["attempt"] == 2 and status.to_public()["max_attempts"] == 2


def test_the_same_error_twice_stops_and_is_never_shown_as_success():
    tasks, _log = make()
    calls = []

    def work(_task_id):
        calls.append(1)
        raise ConnectionError("Netz weg")

    task_id = tasks.start_thread_task("research", work, "Recherche: Test", announce=False, retries=3)
    status = tasks.wait(task_id, 5)
    assert status.status == FAILED and len(calls) == 2          # 28.2: derselbe Fehler noch einmal -> Schluss
    assert status.error == "Netz weg"
    assert failure_text(status) == "Recherche hat leider nicht geklappt: Netz weg. Du kannst mich später noch einmal fragen."
    assert "Netz weg" not in failure_text(status, detail=False)
    public = status.to_public()
    assert public["status"] == "failed" and public["next_step"] and public["retryable"] is False


def test_no_retry_after_a_policy_deny_or_a_result_that_forbids_it():
    tasks, _log = make()
    calls = []

    def denied(_task_id):
        calls.append(1)
        raise GateBlocked("Die Richtlinie erlaubt das nicht.")

    status = tasks.wait(tasks.start_thread_task("research", denied, "Recherche", announce=False, retries=2,
                                                retryable=True), 5)
    assert status.status == FAILED and calls == [1]
    assert status.retryable is False and status.to_public()["retryable"] is False   # auch von Hand nicht
    assert "später noch einmal" in status.to_public()["next_step"]

    nothing = []
    status = tasks.wait(tasks.start_thread_task(
        "research", lambda _tid: nothing.append(1) or {"task_status": "failed", "error": "Nichts gefunden.",
                                                       "retryable": False},
        "Recherche", announce=False, retries=2), 5)
    assert status.status == FAILED and nothing == [1] and status.error == "Nichts gefunden."


def test_cancel_during_the_retry_wait_ends_as_cancelled():
    tasks, _log = make(retry_delay_seconds=30)
    calls = []

    def work(_task_id):
        calls.append(1)
        raise ConnectionError("Netz weg")

    task_id = tasks.start_thread_task("research", work, "Recherche", announce=False, retries=2)
    assert until(lambda: tasks.get_status(task_id).status == BLOCKED)
    assert tasks.get_status(task_id).blocked_reason == "Neuer Versuch in 30 s"
    started = time.monotonic()
    assert tasks.cancel_task(task_id)
    status = tasks.wait(task_id, 5)
    assert status.status == CANCELLED and calls == [1] and time.monotonic() - started < 3


def test_halt_ends_the_retries_and_blocks_a_manual_retry():
    tasks, _log = make(retry_delay_seconds=30)
    task_id = tasks.start_thread_task("research", lambda _tid: (_ for _ in ()).throw(ConnectionError("weg")),
                                      "Recherche", announce=False, retries=2, retryable=True)
    assert until(lambda: tasks.get_status(task_id).status == BLOCKED)
    tasks.halt()
    status = tasks.wait(task_id, 5)
    assert status.status == CANCELLED
    assert tasks.can_retry(task_id) is False and tasks.retry_task(task_id) is None
    tasks.release()
    assert tasks.can_retry(task_id) is True


def test_manual_retry_starts_a_new_task_once_and_respects_the_limit():
    tasks, log = make(max_manual_retries=2)
    calls = []

    def work(_task_id):
        calls.append(1)
        raise ConnectionError(f"Netz weg {len(calls)}")

    first = tasks.start_thread_task("research", work, "Recherche", announce=False, retryable=True)
    assert tasks.wait(first, 5).status == FAILED
    assert tasks.get_status(first).to_public()["retryable"] is True
    assert any(t["task_id"] == first for t in tasks.snapshot())       # bleibt sichtbar, um es zu wiederholen
    second = tasks.retry_task(first)
    assert second and second != first
    assert tasks.retry_task(first) is None                           # nur einmal je Aufgabe
    assert tasks.get_status(second).meta["retry_of"] == first and tasks.get_status(second).announce is True
    assert tasks.wait(second, 5).status == FAILED
    third = tasks.retry_task(second)
    assert third and tasks.wait(third, 5).status == FAILED
    assert tasks.get_status(third).meta["manual_retry"] == 2
    assert tasks.can_retry(third) is False and tasks.retry_task(third) is None   # Grenze erreicht
    assert len(calls) == 3 and "retried" in events(log)


def test_manual_retry_of_a_running_or_completed_task_is_refused():
    tasks, _log = make()
    gate = threading.Event()
    running = tasks.start_thread_task("research", lambda _tid: gate.wait(5) and {"chat": "ok"}, "Recherche",
                                      announce=False, retryable=True)
    assert tasks.retry_task(running) is None
    gate.set()
    assert tasks.wait(running, 5).status == COMPLETED
    assert tasks.retry_task(running) is None
    assert tasks.retry_task("gibt-es-nicht") is None


def test_ask_user_waits_for_the_answer_and_logs_only_that_it_came():
    tasks, log = make()
    answers = []

    def work(task_id):
        answers.append(tasks.ask_user("Welche Stadt meinst du?"))
        return {"chat": f"Stadt: {answers[-1]}"}

    task_id = tasks.start_thread_task("research", work, "Recherche", announce=False)
    assert until(lambda: tasks.get_status(task_id).status == BLOCKED)
    public = tasks.get_status(task_id).to_public()
    assert public["question"] == "Welche Stadt meinst du?" and public["blocked_reason"] == "Frage: Welche Stadt meinst du?"
    assert tasks.answer_task(task_id, "   ") is False                     # leer zählt nicht
    assert tasks.answer_task(task_id, "  Berlin   Mitte " + "x" * 600) is True
    status = tasks.wait(task_id, 5)
    assert status.status == COMPLETED and answers[0].startswith("Berlin Mitte x") and len(answers[0]) == 500
    assert status.question == "" and status.to_public()["question"] == ""
    assert "answered" in events(log)
    assert not any("Berlin" in str(entry) for entry in log)                 # nie der Inhalt im Protokoll


def test_ask_user_without_an_answer_returns_none_and_cancel_raises():
    tasks, _log = make()
    got = []
    task_id = tasks.start_thread_task(
        "research", lambda _tid: got.append(tasks.ask_user("Welche Stadt?", timeout=0.05)) or {"chat": "ohne"},
        "Recherche", announce=False)
    status = tasks.wait(task_id, 5)
    assert got == [None] and status.status == COMPLETED
    assert "Keine Antwort bekommen." in [u["message"] for u in status.to_public()["updates"]]

    waiting = tasks.start_thread_task("research", lambda _tid: tasks.ask_user("Welche Stadt?", timeout=30) or {},
                                      "Recherche", announce=False)
    assert until(lambda: tasks.get_status(waiting).status == BLOCKED)
    assert tasks.cancel_task(waiting)
    assert tasks.wait(waiting, 5).status == CANCELLED


def test_answer_without_an_open_question_is_refused():
    tasks, _log = make()
    gate = threading.Event()
    task_id = tasks.start_thread_task("research", lambda _tid: gate.wait(5) and {}, "Recherche", announce=False)
    assert tasks.answer_task(task_id, "Berlin") is False
    assert tasks.block_task(task_id, "Rate-Limit")
    assert tasks.answer_task(task_id, "Berlin") is False                    # blockiert, aber ohne Frage
    tasks.unblock_task(task_id)
    gate.set()
    tasks.wait(task_id, 5)
    assert tasks.answer_task("gibt-es-nicht", "Berlin") is False


def test_errors_are_redacted_before_they_reach_the_hud():
    tasks, _log = make()

    def work(_task_id):
        raise OSError(r"Datei C:\Users\beispielnutzer\geheim.txt fehlt")

    status = tasks.wait(tasks.start_thread_task("research", work, "Recherche", announce=False), 5)
    assert status.status == FAILED
    assert "beispielnutzer" not in status.error and "%USERNAME%" in status.error


def test_workflow_retry_restarts_through_start_research(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    tasks, _log = make(auto_retries=0)
    calls = []

    def research(topic, progress):
        calls.append(topic)
        if len(calls) == 1:
            raise ConnectionError("Netz weg")
        return {"summary": "Gefunden.", "model": "qwen2.5:7b", "sources": []}

    service = workflows.WorkflowService(
        {"memory": {"vault_path": str(vault)}, "tasks": tasks.settings["tasks"]}, tasks, research_fn=research,
        log_fn=lambda *a, **k: None, research_enabled=lambda: True)
    first = service.start_research("Wärmepumpen", "personal")
    old_task = service._items[first["id"]]["task_id"]
    assert tasks.wait(old_task, 5).status == FAILED
    assert service._items[first["id"]]["status"] == "blocked"
    new_task = tasks.retry_task(old_task)
    assert new_task and tasks.wait(new_task, 5).status == COMPLETED
    old = service._items[first["id"]]
    assert old["status"] == "cancelled" and old["reason"].startswith("erneut gestartet")
    new = [item for item in service._items.values() if item["task_id"] == new_task][0]
    assert new["status"] == "review" and new["id"] != first["id"]
    assert tasks.get_status(new_task).meta["retry_of"] == old_task


def test_workflow_auto_retry_shows_the_wait_as_blocked(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    tasks, _log = make(auto_retries=1)
    calls = []

    def research(topic, progress):
        calls.append(topic)
        if len(calls) == 1:
            raise ConnectionError("Netz weg")
        return {"summary": "Gefunden.", "model": "qwen2.5:7b", "sources": []}

    service = workflows.WorkflowService(
        {"memory": {"vault_path": str(vault)}, "tasks": tasks.settings["tasks"]}, tasks, research_fn=research,
        log_fn=lambda *a, **k: None, research_enabled=lambda: True)
    item = service.start_research("Wärmepumpen", "personal")
    assert tasks.wait(service._items[item["id"]]["task_id"], 5).status == COMPLETED
    history = service._items[item["id"]]["history"]
    assert [e["status"] for e in history] == ["queued", "in_progress", "blocked", "in_progress", "review"]
    assert history[2]["reason"].startswith("Neuer Versuch in")
