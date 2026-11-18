"""Kosten je Aufgabe (Zieldatei 27.4, 2026-11-18): jeder Modellaufruf über `token_log.log_usage` bucht Tokens und
Kosten auf die laufende Aufgabe — auch aus Executor-Threads (`run_in_executor(None, …)` über `UsageExecutor`)."""
from __future__ import annotations

import asyncio
import json

import pytest

from backend.services import token_log
from backend.services.task_manager import COMPLETED, TaskManager, UsageExecutor, current_task_id, record_usage


@pytest.fixture(autouse=True)
def tokens_file(tmp_path, monkeypatch):
    path = tmp_path / "tokens.json"
    monkeypatch.setattr(token_log, "TOKENS_PATH", path)
    return path


def _claude_call():
    # 1000 Eingabe + 500 Ausgabe nach Claude-Preistabelle: 0,003 $ + 0,0075 $
    return token_log.log_usage("claude-x", 1000, 500, source="claude")


def test_without_a_task_nothing_is_booked_and_the_log_has_no_task_id(tokens_file):
    record_usage(100, 1.0)                                         # kein Fehler, keine Wirkung
    entry = _claude_call()
    assert "task_id" not in entry
    assert "task_id" not in json.loads(tokens_file.read_text(encoding="utf-8"))[0]


def test_thread_task_collects_tokens_and_cost(tokens_file):
    manager = TaskManager()

    def work(_task_id):
        _claude_call()
        token_log.log_usage("qwen2.5:7b", 200, 100, source="ollama-qwen")   # lokal: Tokens ja, Kosten 0
        return "ok"

    task_id = manager.start_thread_task("research", work, "Recherche: Mond")
    status = manager.wait(task_id, 5)
    assert status.status == COMPLETED
    assert status.tokens == 1800 and status.cost_usd == pytest.approx(0.0105)
    public = status.to_public()
    assert public["tokens"] == 1800 and public["cost_usd"] == 0.0105
    assert public["agents"] == ["Trinity", "Recherche", "claude-x", "qwen2.5:7b"]   # beteiligte Agenten (27.4)
    entries =json.loads(tokens_file.read_text(encoding="utf-8"))
    assert [e.get("task_id") for e in entries] == [task_id, task_id]


def test_track_collects_tokens_and_stops_at_the_end():
    manager = TaskManager()
    with manager.track("file_analysis", "Datei-Analyse: liste.txt") as task_id:
        _claude_call()
    _claude_call()                                                  # nach dem Ende: nicht mehr dieser Aufgabe
    assert manager.get_status(task_id).tokens == 1500
    assert manager.get_status(task_id).to_public()["agents"] == ["Trinity", "claude-x"]   # Datei-Analyse: kein eigener Agent


def test_task_agent_names_match_the_agent_registry():
    from backend.services import agent_registry
    from backend.services.task_manager import TASK_AGENTS
    names = {a["name"] for a in agent_registry.builtin_agents({})}
    assert "Trinity" in names and set(TASK_AGENTS.values()) <= names


def test_coroutine_task_books_calls_from_the_default_executor():
    manager = TaskManager()

    async def work(task_id):
        loop = asyncio.get_running_loop()
        inner = await loop.run_in_executor(None, lambda: (current_task_id(), _claude_call()))
        assert inner[0] is None                                     # current_task_id() bleibt im Executor wie bisher
        assert inner[1]["task_id"] == task_id                       # das Log kennt die Aufgabe trotzdem
        return task_id

    async def main():
        asyncio.get_running_loop().set_default_executor(UsageExecutor())
        task_id = manager.start_task("learn", work, "Lernen: X")
        await asyncio.wait_for(manager.asyncio_task(task_id), 5)
        return task_id

    task_id = asyncio.run(main())
    status = manager.get_status(task_id)
    assert status.status == COMPLETED and status.tokens == 1500 and status.cost_usd == pytest.approx(0.0105)


def test_usage_executor_resets_the_target_and_passes_results_and_errors():
    manager = TaskManager()
    with UsageExecutor(max_workers=1) as pool:
        with manager.track("vision", "Bild") as task_id:
            assert pool.submit(lambda a, b=0: a + b, 2, b=3).result(5) == 5
            pool.submit(_claude_call).result(5)
            with pytest.raises(ZeroDivisionError):
                pool.submit(lambda: 1 / 0).result(5)
        pool.submit(_claude_call).result(5)                          # derselbe Worker, Aufgabe vorbei
    assert manager.get_status(task_id).tokens == 1500


def test_a_failing_booking_never_breaks_the_log(monkeypatch, tokens_file):
    def boom(*_a):
        raise RuntimeError("kaputt")

    monkeypatch.setattr(token_log.task_manager, "record_usage", boom)
    entry = _claude_call()
    assert entry["cost_usd"] == 0.0105 and tokens_file.exists()
