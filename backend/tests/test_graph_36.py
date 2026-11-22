"""Zieldatei 36.3 — Zusammenhänge, Wissensgraph nur aus Quellen (Trinity Personal, Schritt 12, 2026-11-22)."""
from __future__ import annotations

import hashlib

from backend.services.knowledge_graph import (MAX_NODES, NO_SOURCE_NOTE, NOTE, OFF_REPLY, WORK_REPLY, KnowledgeGraph,
                                              links_in)
from backend.tests.test_timeline_43 import ALL, DAY, SLUG, make, new_goal, release


def graph(t, settings=None):
    return KnowledgeGraph(settings or {}, t.timeline)


def tree_hash(vault):
    h = hashlib.sha256()
    for path in sorted(p for p in vault.rglob("*") if p.is_file()):
        h.update(path.relative_to(vault).as_posix().encode())
        h.update(path.read_bytes())
    return h.hexdigest()


def by_id(info):
    return {n["id"]: n for n in info["nodes"]}


def relations(info):
    return {(e["from"], e["relation"], e["to"]) for e in info["edges"]}


def test_links_in():
    text = "Siehe [[Ziele/x/ziel|Ziel X]], [[Notiz#Abschnitt]] und [[notiz]] und [[ Plan.md ]]. Kein [Link](url)."
    assert links_in(text) == ["Ziele/x/ziel", "Notiz", "Plan.md"]
    assert links_in("") == []


def test_guard_off_work_and_no_source(tmp_path):
    t = make(tmp_path)
    new_goal(t)
    assert graph(t, {"knowledge_graph": {"enabled": False}}).info() == {
        "ok": False, "available": False, "message": OFF_REPLY, "nodes": [], "edges": [], "sources": {}}
    info = graph(t).info()
    assert info["ok"] is True and info["note"] == NO_SOURCE_NOTE and info["nodes"] == [] and info["edges"] == []
    release(t)
    t.ctx["context"] = "work"
    assert graph(t).info()["message"] == WORK_REPLY


def test_goal_structure_with_basis(tmp_path):
    t = make(tmp_path)
    goal = new_goal(t)
    release(t, goals=True)
    m1, m2, m3 = [m["id"] for m in goal["milestones"]]
    assert t.goals.update_goal(SLUG, {"milestones": [{"id": m3, "after": m2}]})["ok"] is True
    info = graph(t).info()
    assert info["note"] == NOTE and info["truncated"] is False
    nodes, rels = by_id(info), relations(info)
    gid = f"ziel:{SLUG}"
    assert nodes[gid]["label"] == "Halbmarathon laufen" and nodes[gid]["path"] == f"Ziele/{SLUG}/ziel.md"
    assert {(gid, "hat Teilziel", f"teilziel:{SLUG}:{m}") for m in (m1, m2, m3)} <= rels
    assert (f"teilziel:{SLUG}:{m3}", "wartet auf", f"teilziel:{SLUG}:{m2}") in rels
    for e in info["edges"]:
        assert e["kind"] in {"struktur", "verweis"} and (t.vault / e["basis"]).is_file(), e


def test_links_resolve_and_note_in_goal_folder(tmp_path):
    t = make(tmp_path)
    new_goal(t)
    t.decisions.create("Soll ich umziehen?")
    release(t)
    record = t.decisions.records()[0]
    stem = record["path"].stem
    folder = t.vault / "Ziele" / SLUG
    (folder / "Laufschuhe.md").write_text(f"Zu Ziel [[Ziele/{SLUG}/ziel|Halbmarathon]].\n", encoding="utf-8")
    ziel_md = folder / "ziel.md"
    ziel_md.write_text(ziel_md.read_text(encoding="utf-8")
                       + f"\nHängt an [[{stem}]] und [[Wohnung suchen]].\n", encoding="utf-8")
    info = graph(t).info()
    nodes, rels = by_id(info), relations(info)
    gid, did = f"ziel:{SLUG}", f"entscheidung:{record['meta']['id']}"
    note = next(n["id"] for n in info["nodes"] if n["label"] == "Laufschuhe")
    assert (gid, "hat Notiz", note) in rels and (note, "verweist auf", gid) in rels
    assert (gid, "verweist auf", did) in rels
    loose = nodes["link:wohnung suchen"]
    assert loose["type"] == "notiz" and loose["detail"] == "nicht in den freigegebenen Quellen" and loose["path"] == ""
    link_edges = [e for e in info["edges"] if e["kind"] == "verweis" and e["from"] == gid]
    assert {e["basis"] for e in link_edges} == {f"Ziele/{SLUG}/ziel.md"}


def test_areas_and_visibility(tmp_path):
    areas = [{"id": "familie", "label": "Familie"}, {"id": "gesundheit", "label": "Gesundheit"}]
    t = make(tmp_path, area="familie", areas=areas)
    t.decisions.create("Soll ich umziehen?")
    t.learning.create("Spanisch", today=DAY)
    release(t)
    t.memory.area = "gesundheit"
    t.decisions.create("Soll ich den Verein wechseln?")
    info = graph(t).info()
    labels = {n["label"] for n in info["nodes"]}
    assert "Soll ich den Verein wechseln?" in labels and "Soll ich umziehen?" not in labels and "Spanisch" not in labels
    assert "Gesundheit" in labels and "Familie" not in labels
    t.memory.area = "familie"
    info = graph(t).info()
    lid = next(n["id"] for n in info["nodes"] if n["type"] == "lernen")
    assert (lid, "gehört zu Bereich", "bereich:familie") in relations(info)


def test_only_released_sources(tmp_path):
    t = make(tmp_path)
    new_goal(t)
    t.decisions.create("Soll ich umziehen?")
    release(t, decisions=True)
    types = {n["type"] for n in graph(t).info()["nodes"]}
    assert types == {"entscheidung"}


def test_reads_only_and_deletion_propagates(tmp_path):
    t = make(tmp_path)
    new_goal(t)
    t.decisions.create("Soll ich umziehen?")
    release(t, **ALL)
    before = tree_hash(t.vault)
    assert any(n["type"] == "entscheidung" for n in graph(t).info()["nodes"])
    assert tree_hash(t.vault) == before
    t.decisions.records()[0]["path"].unlink()
    assert not any(n["type"] == "entscheidung" for n in graph(t).info()["nodes"])


def test_cap(tmp_path, monkeypatch):
    t = make(tmp_path)
    new_goal(t)
    release(t)
    monkeypatch.setattr("backend.services.knowledge_graph.MAX_NODES", 2)
    info = graph(t).info()
    assert info["truncated"] is True and len(info["nodes"]) == 2 and MAX_NODES == 300
    ids = {n["id"] for n in info["nodes"]}
    assert f"ziel:{SLUG}" in ids and all(e["from"] in ids and e["to"] in ids for e in info["edges"])


def test_broken_source_does_not_raise(tmp_path, monkeypatch):
    t = make(tmp_path)
    release(t)
    monkeypatch.setattr(KnowledgeGraph, "build", lambda self: 1 / 0)
    info = graph(t).info()
    assert info["ok"] is False and info["available"] is True and info["nodes"] == []
