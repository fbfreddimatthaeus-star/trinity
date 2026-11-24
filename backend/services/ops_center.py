"""Operations Center (Zieldatei 46.4 und 56.3, Produktreife Schritt 5a).

Eine Liste aller Arbeit an einer Stelle: Aufgaben aus dem TaskManager und Workflows aus dem WorkflowService. Das Modul
hat keinen eigenen Zustand. Es bildet nur die vorhandenen Zustände auf die sieben Zustände aus 46.4 ab.

- Ein Workflow ist genau eine Zeile. Seine Aufgaben (meta `workflow_id`) stehen nicht noch einmal einzeln da, sie
  liefern nur Agenten, Modelle, Verbrauch, Verlauf und die Knöpfe.
- Getrennt nach Kontext (ADR 0001): Workflows nach ihrem Kontext, Aufgaben ohne Workflow nur in Personal.
- Fehlgeschlagene oder nicht angenommene Ergebnisse stehen nie als „Abgeschlossen“ da.
- Freigaben bleiben in der Inbox. Das Operations Center verweist nur dorthin (`inbox`).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from backend.services.task_manager import TASK_AGENTS

WAITING, ACTIVE, APPROVAL = "Wartend", "Aktiv", "Freigabe erforderlich"
BLOCKED, FAILED, CANCELLED, DONE = "Blockiert", "Fehlgeschlagen", "Abgebrochen", "Abgeschlossen"
STATES = (WAITING, ACTIVE, APPROVAL, BLOCKED, FAILED, CANCELLED, DONE)
OPEN_STATES = (WAITING, ACTIVE, APPROVAL, BLOCKED)

# TaskManager: running, paused, blocked, completed, failed, cancelled (task_manager.py)
TASK_STATES = {"running": ACTIVE, "paused": BLOCKED, "blocked": BLOCKED, "failed": FAILED,
               "cancelled": CANCELLED, "completed": DONE}
# Workflows (17.4): queued, in_progress, blocked, review, completed, rejected, cancelled, expired (workflows.py)
WORKFLOW_STATES = {"queued": WAITING, "in_progress": ACTIVE, "review": APPROVAL, "blocked": BLOCKED,
                   "rejected": CANCELLED, "cancelled": CANCELLED, "expired": CANCELLED, "completed": DONE}
WORKFLOW_FINAL = ("completed", "rejected", "cancelled", "expired")


def _seconds(start: str, end: str | None, now: datetime) -> float | None:
    try:
        begin = datetime.fromisoformat(start)
        return max(0.0, ((datetime.fromisoformat(end) if end else now) - begin).total_seconds())
    except (TypeError, ValueError):
        return None


def _state(table: dict, status: str) -> tuple[str, str]:
    """Unbekannter Zustand: Blockiert mit Grund, nie geraten und nie Abgeschlossen."""
    return (table[status], "") if status in table else (BLOCKED, f"unbekannter Zustand: {status}")


def _task_row(task: dict, now: datetime) -> dict:
    status = task.get("status", "")
    state, reason = _state(TASK_STATES, status)
    if status == "paused":
        reason = "pausiert"
    elif status == "blocked":
        reason = task.get("question") or task.get("blocked_reason") or "wartet"
    elif status in ("failed", "cancelled"):
        reason = task.get("error") or ("abgebrochen" if status == "cancelled" else "")
    return {
        "id": f"task:{task['task_id']}", "kind": "task", "title": task.get("description") or task.get("type_label", ""),
        "type_label": task.get("type_label", ""), "state": state, "status": status, "reason": reason,
        "responsible": TASK_AGENTS.get(task.get("task_type", ""), "Trinity"),
        "agents": [a for a in task.get("agents", []) if a not in task.get("models", [])],
        "models": list(task.get("models", [])), "started_at": task.get("started_at"),
        "finished_at": task.get("finished_at"),
        "duration_s": _seconds(task.get("started_at"), task.get("finished_at"), now),
        "tokens": task.get("tokens", 0), "cost_usd": task.get("cost_usd", 0.0), "progress": task.get("progress"),
        "task_id": task["task_id"], "workflow_id": "", "retry_of": task.get("retry_of", ""),
        "attempt": task.get("attempt", 1), "max_attempts": task.get("max_attempts", 1),
        "next_step": task.get("next_step", ""), "result": "",
        "controls": {"pause": bool(task.get("pausable")) and status == "running",
                     "resume": bool(task.get("pausable")) and status == "paused",
                     "cancel": bool(task.get("cancellable")), "retry": bool(task.get("retryable"))},
        "inbox": status == "blocked" and bool(task.get("question")),
        "steps": list(task.get("updates", [])), "history": [],
    }


def _workflow_row(item: dict, tasks: list[dict], now: datetime) -> dict:
    status = item.get("status", "")
    state, reason = _state(WORKFLOW_STATES, status)
    reason = reason or item.get("reason", "") or ("abgelaufen" if status == "expired" else "")
    history = list(item.get("history", []))
    finished = history[-1]["at"] if status in WORKFLOW_FINAL and history else None
    latest = tasks[0] if tasks else {}           # tasks: neueste zuerst
    models = [item["model"]] if item.get("model") else list(latest.get("models", []))
    return {
        "id": f"workflow:{item['id']}", "kind": "workflow", "title": item.get("title", ""),
        "type_label": "Workflow", "state": state, "status": status, "reason": reason,
        "responsible": TASK_AGENTS.get(latest.get("task_type", ""), "Trinity"),
        "agents": [a for a in latest.get("agents", ["Trinity"]) if a not in models],
        "models": models, "started_at": item.get("started_at"), "finished_at": finished,
        "duration_s": _seconds(item.get("started_at"), finished, now),
        "tokens": sum(t.get("tokens", 0) for t in tasks),
        "cost_usd": round(sum(t.get("cost_usd", 0.0) for t in tasks), 6), "progress": item.get("progress"),
        "task_id": latest.get("task_id", ""), "workflow_id": item["id"], "retry_of": latest.get("retry_of", ""),
        "attempt": latest.get("attempt", 1), "max_attempts": latest.get("max_attempts", 1),
        "next_step": latest.get("next_step", ""), "result": item.get("report", ""),
        "controls": {"pause": bool(latest.get("pausable")) and latest.get("status") == "running",
                     "resume": bool(latest.get("pausable")) and latest.get("status") == "paused",
                     "cancel": status in ("queued", "in_progress", "blocked"),
                     "retry": bool(latest.get("retryable"))},
        "inbox": state == APPROVAL, "steps": list(latest.get("updates", [])), "history": history,
    }


def build(tasks: list[dict], workflow_items: list[dict], context: str, now: datetime | None = None) -> list[dict]:
    """Zeilen für `ops_info`: offene Arbeit oben, darin und darunter neueste zuerst."""
    now = now or datetime.now()
    rows: list[dict[str, Any]] = []
    by_workflow: dict[str, list[dict]] = {}
    for task in sorted(tasks, key=lambda t: t.get("started_at") or "", reverse=True):
        if task.get("workflow"):
            by_workflow.setdefault(task["workflow"], []).append(task)
        elif context == "personal":
            rows.append(_task_row(task, now))
    for item in workflow_items:
        if item.get("context") == context:
            rows.append(_workflow_row(item, by_workflow.get(item["id"], []), now))
    rows.sort(key=lambda r: r["started_at"] or "", reverse=True)
    rows.sort(key=lambda r: r["state"] not in OPEN_STATES)
    return rows
