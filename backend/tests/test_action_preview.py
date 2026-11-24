"""Produktreife Schritt 5d (Zieldatei 46.6, PROTOTYP): Action Preview. Die Vorschau kommt aus dem echten Plan, die
Freigabe gilt nur für die unveränderte Fassung (Plan-Hash), Unumkehrbares ist markiert. Alles in tmp_path."""
from __future__ import annotations

from unittest.mock import MagicMock

from backend.services import action_preview
from backend.tests.test_main_longterm import ask, make_core


def test_build_marks_irreversible_steps_and_the_hash_follows_every_field():
    preview = action_preview.build("x", "Ziel", [("suchen", False), ("speichern", True)],
                                   files=[("a.md", "neu")], services=[("Web", "die Anfrage")], cost="0")
    assert preview["irreversible"] == ["suchen"] and preview["steps"][1] == {"text": "speichern", "reversible": True}
    assert action_preview.matches(preview, preview["plan_hash"])
    assert action_preview.plan_hash(preview) == preview["plan_hash"]
    changed = action_preview.build("x", "Ziel", [("suchen", False), ("speichern", True)],
                                   files=[("b.md", "neu")], services=[("Web", "die Anfrage")], cost="0")
    assert changed["plan_hash"] != preview["plan_hash"]
    for bad in (None, "", 5, preview["plan_hash"][:-1]):
        assert not action_preview.matches(preview, bad)


def research_core(tmp_path, **ui):
    core = make_core(tmp_path, ui=ui, contexts={"work_dir": str(tmp_path / "arbeit")})
    core.web_research_agent.enabled = True
    core.web_research_agent.find_and_summarize = MagicMock(return_value={
        "summary": "Kurz.", "model": "local:qwen2.5:7b", "sources": [{"title": "A", "url": "https://example.org/a"}]})
    return core


def test_preview_describes_the_real_plan(tmp_path):
    core = research_core(tmp_path)
    reply = ask(core, {"type": "workflow_preview", "topic": "  Wärme   pumpen "})[0]
    assert reply["type"] == "workflow_preview_info" and reply["topic"] == "Wärme   pumpen"
    preview = reply["preview"]
    assert "„Wärme pumpen“" in preview["goal"] and "Personal" in preview["goal"]
    assert preview["irreversible"] == ["Im Web nach „Wärme pumpen“ suchen und öffentliche Seiten lesen"]
    assert preview["services"] == [{"name": "Wikipedia, DuckDuckGo", "transfer": "die Suchanfrage „Wärme pumpen“"}]
    assert preview["files"][0]["path"].startswith("Workflows/") and "wärme-pumpen" in preview["files"][0]["path"]
    assert preview["data_rooms"] == [f"Personal: {tmp_path / 'vault'}"]
    # Arbeitskontext mit Cloud-Freigabe: die Zusammenfassung geht hinaus und ist darum nicht mehr umkehrbar
    core.settings["contexts"]["work_providers"] = ["groq"]
    ask(core, {"type": "context_set", "context": "work"})
    work = ask(core, {"type": "workflow_preview", "topic": "Wärme pumpen"})[0]["preview"]
    assert ("groq", "die gefundenen Texte zur Zusammenfassung") in [(s["name"], s["transfer"]) for s in work["services"]]
    assert len(work["irreversible"]) == 2 and work["plan_hash"] != preview["plan_hash"]
    assert ask(core, {"type": "workflow_preview", "topic": " "})[0] == {
        "type": "workflow_error", "text": "Wozu soll ich recherchieren?"}


def test_with_the_flag_only_the_previewed_plan_starts(tmp_path):
    core = research_core(tmp_path, action_preview=True)
    assert ask(core, {"type": "workflows_get"})[0]["preview_required"] is True
    preview = ask(core, {"type": "workflow_preview", "topic": "Marktüberblick"})[0]["preview"]
    for wrong in ({}, {"plan_hash": "0" * 16}, {"plan_hash": 7}):
        replies = ask(core, {"type": "workflow_start", "kind": "research", "topic": "Marktüberblick", **wrong})
        assert replies[0]["type"] == "workflow_error" and "seit der Vorschau geändert" in replies[0]["text"]
        assert replies[1]["type"] == "workflow_preview_info"            # die neue Vorschau kommt gleich mit
    # anderer Kontext = anderer Plan: die alte Freigabe gilt nicht
    ask(core, {"type": "context_set", "context": "work"})
    stale = ask(core, {"type": "workflow_start", "kind": "research", "topic": "Marktüberblick",
                       "plan_hash": preview["plan_hash"]})
    assert stale[0]["type"] == "workflow_error" and stale[1]["preview"]["plan_hash"] != preview["plan_hash"]
    assert core.workflows.snapshot() == []
    ok = ask(core, {"type": "workflow_start", "kind": "research", "topic": "Marktüberblick",
                    "plan_hash": stale[1]["preview"]["plan_hash"]})[0]
    assert ok["type"] == "workflow_started" and ok["item"]["context"] == "work"
    core.task_manager.wait(core.workflows._items[ok["item"]["id"]]["task_id"], 5)


def test_without_the_flag_the_start_stays_as_before(tmp_path):
    core = research_core(tmp_path)
    reply = ask(core, {"type": "workflow_start", "kind": "research", "topic": "Marktüberblick"})[0]
    assert reply["type"] == "workflow_started"
    core.task_manager.wait(core.workflows._items[reply["item"]["id"]]["task_id"], 5)
