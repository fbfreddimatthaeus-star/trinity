"""Unified Search (Zieldatei 46.3 und 53.5, Produktreife Schritt 5b).

Der wichtigste Test ist der Leck-Test: ein ausgenommener Fakt (geheim, nicht zur Verwendung, abgelaufen, anderer
Kontext) taucht nirgends in der Antwort auf — nicht als Treffer, nicht als Auszug einer Notiz, nicht als Zahl. Alles in
tmp_path; die übrigen Quellen sind nachgebaut."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from backend.services import unified_search
from backend.services.memory_service import FACT_ORIGINS_FILE, fact_key
from backend.tests.test_main_panels import ask, make_core
from backend.tests.test_memory_explorer import vault_with_notes

ZANDER = "Der Nutzer leitet das Projekt Zander."


def leaky_vault(tmp_path) -> Path:
    vault = vault_with_notes(tmp_path)
    facts = vault / "Fakten" / "trinity-fakten.md"
    facts.write_text(facts.read_text(encoding="utf-8") + f"- {ZANDER}\n", encoding="utf-8")
    (vault / "Projekte" / "Umzug.md").write_text("# Umzug\n\nDer Nutzer wohnt in Berlin.\n", encoding="utf-8")
    return vault


def prepare(core) -> None:
    memory = core.memory
    assert memory.update_fact_meta("Der Nutzer wohnt in Berlin.", data_class="geheim")
    assert memory.update_fact_meta("Der Nutzer mag Tee.", use=False)
    assert memory.update_fact_meta("Der Nutzer ist heute müde.", valid_until="2000-01-01")
    origins_file = memory.vault_path / FACT_ORIGINS_FILE
    origins = json.loads(origins_file.read_text(encoding="utf-8"))
    origins[fact_key(ZANDER)] = {"source": "remember", "time": "2026-11-20T10:00:00", "context": "work"}
    origins_file.write_text(json.dumps(origins, ensure_ascii=False), encoding="utf-8")


def search(core, query, **extra):
    reply = ask(core, {"type": "search_query", "seq": 7, "query": query, **extra})
    assert len(reply) == 1 and reply[0]["type"] == "search_results" and reply[0]["seq"] == 7
    return reply[0]


def group(reply, source):
    return next(g for g in reply["groups"] if g["source"] == source)


def test_excluded_facts_leak_nowhere_and_work_never_sees_personal(tmp_path):
    leaky_vault(tmp_path)
    core = make_core(tmp_path)
    prepare(core)
    for marker in ("Berlin", "Tee", "müde", "Zander"):
        reply = search(core, marker)
        assert marker not in json.dumps(reply["groups"], ensure_ascii=False), marker
        assert group(reply, "facts")["total"] == 0, marker
    found = search(core, "Hamburg")
    facts = group(found, "facts")
    assert facts["status"] == "ok" and facts["total"] == 1
    hit = facts["hits"][0]
    assert hit["title"] == "Der Nutzer wohnt in Hamburg." and hit["derived"] and hit["status"] == "unbestätigt"
    assert group(search(core, "Hochbeet"), "notes")["hits"][0]["target"] == {"panel": "memory", "ref": "Projekte/Garten.md"}
    assert group(search(core, "Laufen"), "notes")["total"] == 0, "Ziele haben eine eigene Quelle"
    assert group(search(core, "Nutzer wohnt"), "notes")["total"] == 0, "Notiz mit geheimem Fakt fällt weg"

    core.context = "work"
    reply = search(core, "Hamburg")
    assert reply["context"] == "work" and reply["context_label"] == "Work"
    assert "Hamburg" not in json.dumps(reply["groups"], ensure_ascii=False)
    notes = group(reply, "notes")
    assert notes["status"] == "unavailable" and notes["reason"] == unified_search.PERSONAL_ONLY
    assert notes["total"] == 0 and notes["hits"] == []
    work = group(search(core, "Zander"), "facts")
    assert work["total"] == 1 and work["hits"][0]["context"] == "work"


def fake_core(**over):
    goals = [{"slug": "garten", "title": "Garten anlegen", "why": "Hochbeet für Tomaten", "created_at": "2026-11-01",
              "context": "personal", "status": "aktiv"},
             {"slug": "alt", "title": "Garten aufräumen", "why": "", "created_at": "2026-01-01", "status": "aktiv"},
             {"slug": "ohne", "title": "Garten ohne Datum", "why": ""}]
    calls = []

    def knowledge_search(query, **kwargs):
        calls.append(kwargs)
        return {"total": 2, "results": [
            {"id": "d1", "name": "Garten geheim", "data_class": "geheim", "modified": "2026-11-02", "match": "Wortlaut"},
            {"id": "d2", "name": "Garten Plan", "data_class": "intern", "modified": "2026-11-03", "match": "Wortlaut",
             "source": "Dokumente/Haus", "snippet": "Plan für den Garten"}]}

    def broken():
        raise RuntimeError("Datei kaputt")

    core = SimpleNamespace(
        settings={}, context="personal", calls=calls,
        memory=SimpleNamespace(vault_path=None),
        knowledge=SimpleNamespace(enabled=True, search=knowledge_search),
        decision_records=SimpleNamespace(_guard=lambda: "Entscheidungs-Akten sind aus (decision_records.enabled)."),
        goal_agent=SimpleNamespace(enabled=True, visible_goals=lambda include_closed=True: goals),
        learning=SimpleNamespace(_guard=lambda: None, goals=broken),
        task_manager=SimpleNamespace(history=lambda: []),
        workflows=SimpleNamespace(snapshot=lambda: []))
    for key, value in over.items():
        setattr(core, key, value)
    return core


def test_unavailable_is_not_empty_and_every_source_reports():
    core = fake_core()
    result = unified_search.search(core, "Garten")
    by = {g["source"]: g for g in result["groups"]}
    assert list(by) == [key for key, _, _ in unified_search.SOURCES]
    assert by["facts"]["status"] == by["notes"]["status"] == "unavailable" and by["facts"]["reason"] == "kein Vault"
    assert by["decisions"]["reason"].startswith("Entscheidungs-Akten sind aus")
    assert by["learning"] == {**by["learning"], "status": "unavailable", "reason": "gerade nicht lesbar", "total": 0}
    assert by["tasks"]["status"] == "empty" and by["tasks"]["reason"] == ""
    assert by["goals"]["status"] == "ok" and by["goals"]["total"] == 3
    assert core.calls == [{"date_from": "", "limit": 5, "by_meaning": False}], "keine Suche nach Bedeutung"
    docs = by["documents"]
    assert docs["total"] == 1 and docs["hits"][0]["title"] == "Garten Plan", "Geheimes erscheint nie"
    assert docs["hits"][0]["target"] == {"panel": "memory", "action": "knowledge_open", "id": "d2"}

    core.knowledge = SimpleNamespace(enabled=True, search=lambda q, **k: {"results": [], "message": "fehlgeschlagen"})
    assert unified_search.search(core, "Garten", ["documents"])["groups"][0]["status"] == "unavailable"
    core.memory = SimpleNamespace(vault_path=Path("."))
    core.settings = {"memory_explorer": {"enabled": False}}
    assert unified_search.search(core, "Garten", ["facts"])["groups"][0]["reason"] == "aus (memory_explorer.enabled)"


def test_filters_words_and_short_queries():
    core = fake_core()
    goals = unified_search.search(core, "garten tomaten", ["goals"])
    assert [g["source"] for g in goals["groups"]] == ["goals"]
    assert [h["title"] for h in goals["groups"][0]["hits"]] == ["Garten anlegen"], "alle Wörter, über Titel und Grund"
    recent = unified_search.search(core, "Garten", ["goals"], date_from="2026-10-01")["groups"][0]
    assert [h["title"] for h in recent["hits"]] == ["Garten anlegen"] and recent["total"] == 1, "ohne Datum fällt weg"
    assert unified_search.search(core, "Garten", ["goals"], date_from="gestern")["groups"][0]["total"] == 3
    short = unified_search.search(core, " a ")
    assert short["groups"] == [] and short["message"] == "Mindestens zwei Zeichen."
    core.settings = {"unified_search": {"enabled": False}}
    off = unified_search.search(core, "Garten")
    assert off["groups"] == [] and "unified_search.enabled" in off["message"]


def test_handler_echoes_seq_and_ignores_bad_fields():
    core = make_core()
    reply = ask(core, {"type": "search_query", "seq": "x", "query": 5, "sources": "alle"})[0]
    assert reply["type"] == "search_results" and reply["seq"] == 0 and reply["groups"] == []
    reply = ask(core, {"type": "search_query", "seq": 3, "query": "Garten", "sources": ["tasks", "unbekannt"]})[0]
    assert reply["seq"] == 3 and [g["source"] for g in reply["groups"]] == ["tasks"]
