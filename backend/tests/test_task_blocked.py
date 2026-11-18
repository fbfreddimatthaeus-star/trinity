"""Aufgaben-Zustand „blockiert" (Zieldatei 27.4, 2026-11-18): eine laufende Aufgabe wartet auf eine Abhängigkeit
(erster echter Wartepunkt: Rate-Limit HTTP 429 der Websuche) und zeigt das mit Grund an."""
from __future__ import annotations

import threading
import time
from unittest.mock import MagicMock

from backend.services import task_manager
from backend.services.presence_service import status_line
from backend.services.task_manager import BLOCKED, CANCELLED, COMPLETED, RUNNING, TaskManager, blocked
from backend.services.web_search_service import WebSearchService


def _waiting_task(manager, **kwargs):
    """Thread-Aufgabe, die im blocked()-Block wartet, bis `release` gesetzt ist."""
    inside, release, seen = threading.Event(), threading.Event(), {}

    def work(task_id):
        with blocked("Rate-Limit von example.org, warte 3 s"):
            seen["inside"] = manager.get_status(task_id).status
            inside.set()
            release.wait(5)
        seen["after"] = manager.get_status(task_id).status
        manager.checkpoint(task_id)             # Abbruch greift hier
        return "ok"

    task_id = manager.start_thread_task("research", work, "Recherche: Mond", **kwargs)
    assert inside.wait(5)
    return task_id, release, seen


def test_blocked_without_a_task_has_no_effect():
    with blocked("egal"):
        pass                                     # kein Fehler, keine Aufgabe


def test_block_and_unblock_only_from_the_right_state():
    manager = TaskManager()
    task_id, release, _seen = _waiting_task(manager)
    assert manager.block_task(task_id, "nochmal") is False       # schon blockiert
    assert manager.block_task("gibt-es-nicht", "x") is False
    assert manager.unblock_task("gibt-es-nicht") is False
    release.set()
    assert manager.wait(task_id, 5).status == COMPLETED
    assert manager.unblock_task(task_id) is False                # fertig


def test_thread_task_is_blocked_inside_and_running_after(monkeypatch):
    manager = TaskManager()
    events = []
    manager.add_listener(lambda event, status: events.append(event))
    task_id, release, seen = _waiting_task(manager)
    status = manager.get_status(task_id)
    assert status.status == BLOCKED and status.active
    public = status.to_public()
    assert public["status"] == "blocked" and public["pausable"] is False
    assert public["blocked_reason"] == "Rate-Limit von example.org, warte 3 s"
    assert manager.pause_task(task_id) is False                  # Pause erst wieder, wenn sie läuft
    assert status_line(status).endswith("(blockiert).")
    assert "example.org" not in status_line(status)              # Grund nur im HUD, der Satz darf zu Groq
    release.set()
    final = manager.wait(task_id, 5)
    assert seen == {"inside": BLOCKED, "after": RUNNING}
    assert final.status == COMPLETED and final.to_public()["blocked_reason"] == ""
    assert events.index("blocked") < events.index("unblocked") < events.index("finished")
    messages = [u.message for u in final.updates]
    assert "Blockiert: Rate-Limit von example.org, warte 3 s" in messages and "Geht weiter." in messages


def test_cancel_works_while_blocked():
    manager = TaskManager()
    task_id, release, _seen = _waiting_task(manager)
    assert manager.cancel_task(task_id) is True
    release.set()
    assert manager.wait(task_id, 5).status == CANCELLED


def test_web_search_rate_limit_blocks_the_running_task(monkeypatch):
    monkeypatch.setattr("backend.services.web_search_service.time.sleep", lambda _s: None)
    limited = MagicMock(status_code=429, headers={"Retry-After": "1"}, text="too many requests")
    ok = MagicMock(status_code=200, headers={}, text="")
    ok.json.return_value = {"query": {"search": [{"title": "Mond", "snippet": ""}]}}
    ok.raise_for_status.return_value = None
    service = WebSearchService({})
    service._session = MagicMock()
    service._session.get.side_effect = [limited, ok]
    manager = TaskManager()
    events = []
    manager.add_listener(lambda event, status: events.append((event, status.blocked_reason)))

    def work(_task_id):
        return service.wikipedia_search("Mond", "de")

    task_id = manager.start_thread_task("research", work, "Recherche: Mond")
    final = manager.wait(task_id, 5)
    assert final.status == COMPLETED and [h["title"] for h in final.result] == ["Mond"]
    blocked_events = [reason for event, reason in events if event == "blocked"]
    assert len(blocked_events) == 1 and blocked_events[0].startswith("Rate-Limit von ")
    assert "unblocked" in [event for event, _ in events]


def test_blocked_reason_is_trimmed_and_never_empty():
    manager = TaskManager()
    gate = threading.Event()
    task_id = manager.start_thread_task("research", lambda _t: gate.wait(5) and "ok", "Recherche: Mond")
    deadline = time.monotonic() + 5
    while manager.get_status(task_id).status != RUNNING and time.monotonic() < deadline:
        time.sleep(0.01)
    assert manager.block_task(task_id, "   ") is True
    assert manager.get_status(task_id).blocked_reason == "wartet"
    assert manager.unblock_task(task_id) is True
    assert manager.block_task(task_id, "x" * 500) is True
    assert len(manager.get_status(task_id).blocked_reason) == 200
    manager.unblock_task(task_id)
    gate.set()
    assert manager.wait(task_id, 5).status == COMPLETED
    assert task_manager.BLOCKED in task_manager.ACTIVE_STATES
