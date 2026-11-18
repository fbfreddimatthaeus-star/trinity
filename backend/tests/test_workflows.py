"""Workflow-Pilot (Vorschlag c, 2026-11-16; Zieldatei v6.0 Abschnitt 17, ADR 0001/0004): Recherche-Bericht mit
Statusmodell 17.4, Bericht im Datenraum des Kontexts — ein Work-Ergebnis landet nie im Vault."""
from __future__ import annotations

import threading
from unittest.mock import MagicMock

import pytest

from backend.agents.web_research_agent import WebResearchAgent
from backend.services import policy_engine, workflows
from backend.services.task_manager import TaskManager

FOUND = {
    "summary": "Wärmepumpen arbeiten im Altbau am besten mit großen Heizflächen.",
    "model": "qwen2.5:7b",
    "sources": [{"title": "Wärmepumpe", "url": "https://de.wikipedia.org/wiki/W%C3%A4rmepumpe"}],
}


def make(tmp_path, research=None, research_enabled=True, **settings):
    vault = tmp_path / "vault"
    vault.mkdir()
    conf = {"memory": {"vault_path": str(vault)}, **settings}
    tasks = TaskManager(log_fn=lambda *a, **k: None)
    log, changes = [], []
    service = workflows.WorkflowService(
        conf, tasks, research_fn=research or (lambda topic, progress: dict(FOUND)),
        on_change=lambda: changes.append(1), log_fn=lambda *a, **k: log.append((a, k)),
        research_enabled=lambda: research_enabled,
    )
    return service, tasks, vault, log, changes


def finish(service, tasks, item):
    task_id = service._items[item["id"]]["task_id"]
    assert tasks.wait(task_id, 5) is not None
    return service._items[item["id"]]


def statuses(item):
    return [entry["status"] for entry in item["history"]]


def test_personal_report_lands_in_the_vault_and_waits_for_review(tmp_path):
    service, tasks, vault, log, changes = make(tmp_path)
    item = finish(service, tasks, service.start_research("  Wärmepumpen   im Altbau ", "personal"))
    assert item["title"] == "Wärmepumpen im Altbau"
    assert statuses(item) == ["queued", "in_progress", "review"]
    assert [e["version"] for e in item["history"]] == [1, 2, 3] and item["version"] == 3
    reports = list((vault / "Workflows").glob("*.md"))
    assert len(reports) == 1 and item["report"] == f"Workflows/{reports[0].name}"   # relativ, nie ein ganzer Pfad
    text = reports[0].read_text(encoding="utf-8")
    for heading in ("## Zusammenfassung", "## Quellen und Datenherkunft", "## Externe Aktionen", "## Erforderliche Freigabe"):
        assert heading in text
    assert "kontext: personal" in text and FOUND["sources"][0]["url"] in text and "qwen2.5:7b" in text
    assert [k["status"] for _a, k in log] == ["queued", "in_progress", "review"]   # Regel 3: jeder Übergang im Log
    assert all(a == ("workflow",) and k["actor"] in ("nutzer", "trinity") for a, k in log)
    assert changes


def test_work_report_never_touches_the_vault(tmp_path):
    work = tmp_path / "arbeit"
    service, tasks, vault, *_ = make(tmp_path, contexts={"work_dir": str(work)})
    item = finish(service, tasks, service.start_research("Marktüberblick", "work"))
    assert item["status"] == "review" and item["context"] == "work"
    assert len(list((work / "Workflows").glob("*.md"))) == 1
    assert not any(vault.rglob("*.md")), "ein Work-Ergebnis darf nie in den privaten Vault"


def test_work_dir_defaults_next_to_the_vault(tmp_path):
    conf = {"memory": {"vault_path": str(tmp_path / "vault")}}
    assert workflows.data_dir(conf, "work") == tmp_path / "trinity-work"
    assert workflows.data_dir(conf, "personal") == tmp_path / "vault"
    assert workflows.data_dir({}, "work") is None and workflows.data_dir({}, "personal") is None
    assert workflows.normalize_context("WORK") == "personal" and workflows.normalize_context("work") == "work"


def test_decide_only_from_review_accept_and_reasoned_reject(tmp_path):
    service, tasks, *_ = make(tmp_path)
    first = finish(service, tasks, service.start_research("Thema eins", "personal"))
    second = finish(service, tasks, service.start_research("Thema zwei", "personal"))
    accepted = service.decide(first["id"], True)
    assert accepted["status"] == "completed" and accepted["reason"] == ""
    assert service.decide(first["id"], False, "zu spät") is None          # aus completed geht es nicht weiter
    rejected = service.decide(second["id"], False, "  Quellen   zu dünn ")
    assert rejected["status"] == "rejected" and rejected["reason"] == "Quellen zu dünn"
    assert service.decide("gibt-es-nicht", True) is None
    third = finish(service, tasks, service.start_research("Thema drei", "personal"))
    assert service.decide(third["id"], False)["reason"] == "vom Nutzer zurückgewiesen"


def test_no_source_blocks_with_reason_and_cancel_ends_it(tmp_path):
    service, tasks, *_ = make(tmp_path, research=lambda topic, progress: None)
    item = finish(service, tasks, service.start_research("Unauffindbares", "personal"))
    assert item["status"] == "blocked" and item["reason"] == "Keine passende Quelle gefunden."
    assert service.decide(item["id"], True) is None
    assert service.cancel(item["id"]) is True
    assert item["status"] == "cancelled" and service.cancel(item["id"]) is False


def test_cancel_while_running_stops_the_task(tmp_path):
    gate, entered = threading.Event(), threading.Event()

    def research(topic, progress):
        entered.set()
        gate.wait(5)
        progress("weiter", 0.5)                  # Checkpoint sieht den Abbruch
        return dict(FOUND)

    service, tasks, vault, *_ = make(tmp_path, research=research)
    item = service.start_research("Langsam", "personal")
    assert entered.wait(5)
    assert service.cancel(item["id"]) is True
    gate.set()
    done = finish(service, tasks, item)
    assert done["status"] == "cancelled" and not (vault / "Workflows").exists()


def test_pause_and_resume_map_to_blocked_and_in_progress(tmp_path):
    gate, entered = threading.Event(), threading.Event()

    def research(topic, progress):
        entered.set()
        gate.wait(5)
        return dict(FOUND)

    service, tasks, *_ = make(tmp_path, research=research)
    item = service.start_research("Pause", "personal")
    assert entered.wait(5)
    task_id = service._items[item["id"]]["task_id"]
    assert tasks.pause_task(task_id) and service._items[item["id"]]["reason"] == "pausiert"
    assert tasks.resume_task(task_id)
    gate.set()
    assert statuses(finish(service, tasks, item)) == ["queued", "in_progress", "blocked", "in_progress", "review"]


def test_task_carries_the_workflow_id_and_is_not_announced(tmp_path):
    service, tasks, *_ = make(tmp_path)
    item = finish(service, tasks, service.start_research("Sichtbar", "personal"))
    task = tasks.get_status(item["task_id"])
    assert task.to_public()["workflow"] == item["id"] and task.announce is False


@pytest.mark.parametrize("kwargs, topic, message", [
    ({"workflows": {"enabled": False}}, "x", "Workflows sind ausgeschaltet"),
    ({}, "   ", "Wozu soll ich recherchieren?"),
    ({"research_enabled": False}, "x", "Web-Recherche ist aus"),
])
def test_start_refuses_with_a_sentence(tmp_path, kwargs, topic, message):
    service, tasks, *_ = make(tmp_path, **kwargs)
    with pytest.raises(ValueError, match=message):
        service.start_research(topic, "personal")
    assert service.snapshot() == [] and tasks.get_all_running() == []


def test_start_refuses_without_data_space(tmp_path):
    service = workflows.WorkflowService({}, TaskManager(log_fn=lambda *a, **k: None), research_fn=lambda t, p: FOUND)
    with pytest.raises(ValueError, match="kein Datenraum"):
        service.start_research("x", "work")


def test_snapshot_is_newest_first_and_capped(tmp_path, monkeypatch):
    monkeypatch.setattr(workflows, "MAX_WORKFLOWS", 2)
    service, tasks, *_ = make(tmp_path)
    ids = [finish(service, tasks, service.start_research(f"Thema {n}", "personal"))["id"] for n in range(3)]
    assert [item["id"] for item in service.snapshot()] == [ids[2], ids[1]]
    assert set(service.snapshot()[0]) == {"id", "kind", "context", "title", "status", "reason", "version", "report",
                                          "progress", "started_at", "model", "location",
                                          "history"}     # task_id und Freigaben bleiben intern


def test_find_and_summarize_stays_local_and_saves_nothing():
    memory, router = MagicMock(), MagicMock()
    router.ask.return_value = {"text": "Kurzfassung.", "source": "local:qwen2.5:7b"}
    agent = WebResearchAgent({"web_research": {"enabled": True}}, vision_service=MagicMock(), memory_service=memory,
                             model_router=router)
    agent.web_search = MagicMock()
    agent.web_search.gather.return_value = [
        {"title": "Eiffelturm", "url": "https://de.wikipedia.org/wiki/Eiffelturm", "text": "Der Eiffelturm " * 30}]
    found = agent.find_and_summarize("Eiffelturm", local_only=True)
    assert found["summary"] == "Kurzfassung." and found["model"] == "local:qwen2.5:7b"
    assert found["sources"] == [{"title": "Eiffelturm", "url": "https://de.wikipedia.org/wiki/Eiffelturm"}]
    assert router.ask.call_args.kwargs["local_only"] is True
    memory.save_research.assert_not_called()
    agent.web_search.gather.return_value = []
    assert agent.find_and_summarize("Eiffelturm") is None


# --- Modell- und Datenweg nach Kontext (18.4) ----------------------------------------------------------------

def test_work_workflow_runs_in_its_scope_with_the_providers_from_the_start(tmp_path):
    seen = []

    def research(topic, progress):
        seen.append((policy_engine.current_scope(), workflows.cloud_allowed()))
        return {**FOUND, "model": "cloud-groq"}

    service, tasks, vault, *_ = make(tmp_path, research=research,
                                     contexts={"work_dir": str(tmp_path / "arbeit"), "work_providers": ["groq"]})
    item = finish(service, tasks, service.start_research("Marktüberblick", "work"))
    assert seen == [(("work", ("groq",)), True)]                      # über den Aufgaben-Thread mitgenommen
    assert item["location"] == "Cloud: groq" and item["model"] == "cloud-groq"
    report = next((tmp_path / "arbeit" / "Workflows").glob("*.md")).read_text(encoding="utf-8")
    assert "- Verarbeitungsort: Cloud: groq" in report
    assert service.snapshot()[0]["location"] == "Cloud: groq" and "providers" not in service.snapshot()[0]
    assert policy_engine.current_scope() == ("personal", ())


def test_personal_and_unapproved_work_workflows_stay_local(tmp_path):
    seen = []

    def research(topic, progress):
        seen.append((policy_engine.current_scope()[0], workflows.cloud_allowed()))
        return dict(FOUND)

    service, tasks, vault, *_ = make(tmp_path, research=research, contexts={"work_dir": str(tmp_path / "arbeit")})
    personal = finish(service, tasks, service.start_research("Wärmepumpen", "personal"))
    finish(service, tasks, service.start_research("Marktüberblick", "work"))
    assert seen == [("personal", False), ("work", False)]
    assert personal["location"] == "lokal auf diesem PC"
    assert "- Verarbeitungsort: lokal auf diesem PC" in next((vault / "Workflows").glob("*.md")).read_text(encoding="utf-8")


def test_processing_and_location_texts():
    approved = {"contexts": {"work_providers": ["groq", "gemini"]}}
    assert workflows.processing(approved, "work") == "freigegeben: groq, gemini — lokal als Rückfall"
    assert workflows.processing(approved, "personal") == "lokal auf diesem PC"
    assert workflows.processing({}, "work") == "lokal auf diesem PC"
    assert [workflows.location_of(s) for s in ("cloud-openrouter", "claude", "ollama-qwen2.5:7b", "fallback", "", None)] == [
        "Cloud: openrouter", "Cloud: anthropic", "lokal auf diesem PC", "lokal auf diesem PC", "unbekannt", "unbekannt"]
