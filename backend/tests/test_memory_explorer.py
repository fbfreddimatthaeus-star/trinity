"""Memory Explorer (Zieldatei 27.2): ansehen, durchsuchen, korrigieren, löschen nur nach Bestätigung — nie
`identity.md`, nie die laufende Sitzung, nie außerhalb des Vaults. Alles in tmp_path, der Tageszyklus-Zustand und
das Gesprächsprotokoll sind über conftest umgeleitet."""
from __future__ import annotations

from backend.services import day_cycle, memory_explorer, sleep_review
from backend.services.memory_recall import MemoryRecall
from backend.services.memory_service import FACT_ORIGINS_FILE, MemoryService, fact_key
from backend.tests.test_memory_recall import LOW, FakeEmbedder, make_vault

FACTS = """# Fakten

- Der Nutzer wohnt in Berlin.
- Der Nutzer wohnt in Hamburg.
- Der Nutzer mag Tee.
- Der Nutzer mag Tee.
- Der Nutzer ist 1990 geboren.
- Der Nutzer hat 2001 Abitur gemacht.
- Der Nutzer ist heute müde.
"""


def vault_with_notes(tmp_path):
    vault = make_vault(tmp_path)
    (vault / "Fakten" / "trinity-fakten.md").write_text(FACTS, encoding="utf-8")
    for rel, text in {"Projekte/Garten.md": "# Garten\n\nHochbeet bauen.\n",
                      "Ziele/Laufen.md": "# Laufen\n\n10 km.\n",
                      "Willkommen.md": "# Willkommen\n",
                      ".obsidian/workspace.md": "versteckt\n",
                      "rag_index/notiz.md": "Index\n"}.items():
        (vault / rel).parent.mkdir(parents=True, exist_ok=True)
        (vault / rel).write_text(text, encoding="utf-8")
    return vault


def service(vault):
    return MemoryService({"memory": {"vault_path": str(vault), "long_term_recall": False}})


def fact_texts(memory):
    return [f["text"] for f in memory_explorer.facts(memory)]


def test_explore_lists_notes_by_category_and_search_without_hidden_folders(tmp_path):
    memory = service(vault_with_notes(tmp_path))
    result = memory_explorer.explore(memory)
    paths = {n["path"]: n for n in result["notes"]}
    assert result["ok"] and set(paths) == {"Sessions/2026-10-23.md", "Sessions/HEUTE.md", "Fakten/trinity-fakten.md",
                                           "identity.md", "Projekte/Garten.md", "Ziele/Laufen.md", "Willkommen.md"}
    assert {c["name"] for c in result["categories"]} == {"Sessions", "Fakten", "Projekte", "Ziele", "(Vault-Wurzel)"}
    assert paths["Sessions/HEUTE.md"]["uses"] == "immer" and not paths["Sessions/HEUTE.md"]["deletable"]
    assert paths["identity.md"]["uses"] == "immer" and not paths["identity.md"]["deletable"]
    assert paths["Sessions/2026-10-23.md"]["kind"] == "temporär" and paths["Sessions/2026-10-23.md"]["deletable"]
    assert not paths["Ziele/Laufen.md"]["deletable"] and paths["Ziele/Laufen.md"]["uses"] == "in ihrer Funktion"
    assert result["other_copies"] and len(result["facts"]) == 7

    sessions = memory_explorer.explore(memory, category="Sessions")
    assert {n["path"] for n in sessions["notes"]} == {"Sessions/2026-10-23.md", "Sessions/HEUTE.md"}
    found = memory_explorer.explore(memory, query="FÄHRE")
    assert [n["path"] for n in found["notes"]] == ["Sessions/2026-10-23.md"] and found["facts"] == []
    assert [f["text"] for f in memory_explorer.explore(memory, query="tee")["facts"]] == ["Der Nutzer mag Tee."] * 2


def test_without_vault_explore_says_so(tmp_path):
    result = memory_explorer.explore(service(tmp_path / "fehlt"))
    assert result["ok"] is False and result["notes"] == []


def test_note_path_only_accepts_existing_md_inside_the_vault(tmp_path):
    vault = vault_with_notes(tmp_path)
    (tmp_path / "draussen.md").write_text("x", encoding="utf-8")
    for bad in ("../draussen.md", "Sessions\\2026-10-23.md", ".obsidian/workspace.md", "rag_index/notiz.md",
                "Sessions/fehlt.md", "Fakten/trinity-herkunft.json", "/identity.md", "C:/identity.md",
                "Sessions/./2026-10-23.md", "", None, 5):
        assert memory_explorer.note_path(vault, bad) is None, bad
    path, rel = memory_explorer.note_path(vault, "Sessions/2026-10-23.md")
    assert path.is_file() and rel == "Sessions/2026-10-23.md"
    assert memory_explorer.read_note(service(vault), "../draussen.md")["ok"] is False
    note = memory_explorer.read_note(service(vault), "Projekte/Garten.md")
    assert note["ok"] and "Hochbeet" in note["text"] and note["title"] == "Garten" and not note["truncated"]


def test_delete_needs_confirm_and_never_touches_identity_running_session_or_function_folders(tmp_path):
    vault = vault_with_notes(tmp_path)
    memory = service(vault)
    for confirm in (None, False, "ja", 1):
        result = memory_explorer.change(memory, {"action": "delete_note", "path": "Projekte/Garten.md",
                                                 "confirm": confirm})
        assert result["ok"] is False and (vault / "Projekte" / "Garten.md").is_file()
    for rel in ("identity.md", "Willkommen.md", "Sessions/HEUTE.md", "Sessions/heute.md", "Ziele/Laufen.md",
                "Fakten/trinity-fakten.md", "../draussen.md"):
        result = memory_explorer.change(memory, {"action": "delete_note", "path": rel, "confirm": True})
        assert result["ok"] is False, rel
    assert all((vault / rel).is_file() for rel in ("identity.md", "Willkommen.md", "Sessions/HEUTE.md",
                                                   "Ziele/Laufen.md", "Fakten/trinity-fakten.md"))
    result = memory_explorer.change(memory, {"action": "delete_note", "path": "Projekte/Garten.md", "confirm": True})
    assert result["ok"] and result["deleted"] == 1 and result["other_copies"]
    assert not (vault / "Projekte" / "Garten.md").exists()


def test_delete_category_keeps_the_running_session_and_refuses_function_folders(tmp_path):
    vault = vault_with_notes(tmp_path)
    (vault / "Sessions" / "2026-10-24.md").write_text("# Session\n", encoding="utf-8")
    memory = service(vault)
    for name in ("Ziele", "Fakten", "(Vault-Wurzel)", "..", ""):
        assert memory_explorer.change(memory, {"action": "delete_category", "category": name,
                                               "confirm": True})["ok"] is False
    assert memory_explorer.change(memory, {"action": "delete_category", "category": "Sessions"})["ok"] is False
    result = memory_explorer.change(memory, {"action": "delete_category", "category": "Sessions", "confirm": True})
    assert result["ok"] and result["deleted"] == 2
    assert sorted(p.name for p in (vault / "Sessions").iterdir()) == ["HEUTE.md"]
    assert (vault / "Ziele" / "Laufen.md").is_file()


def test_fact_flags_duplicates_contradictions_and_stale_entries(tmp_path):
    memory = service(vault_with_notes(tmp_path))
    flags = {f["text"]: f for f in memory_explorer.facts(memory)}
    assert "möglicher Widerspruch" in flags["Der Nutzer wohnt in Berlin."]["flags"]
    assert flags["Der Nutzer wohnt in Berlin."]["related"] == ["Der Nutzer wohnt in Hamburg."]
    assert flags["Der Nutzer mag Tee."]["flags"] == ["doppelt"]
    assert flags["Der Nutzer ist 1990 geboren."]["flags"] == []          # Geburtsjahr veraltet nie
    assert flags["Der Nutzer hat 2001 Abitur gemacht."]["flags"] == ["vielleicht veraltet"]
    assert flags["Der Nutzer ist heute müde."]["flags"] == ["vielleicht veraltet"]
    assert flags["Der Nutzer mag Tee."]["source"].startswith("unbekannt")


def test_edit_fact_keeps_other_lines_records_origin_and_closes_the_night_change(tmp_path):
    vault = vault_with_notes(tmp_path)
    memory = service(vault)
    memory.note_fact_origin("Der Nutzer wohnt in Berlin.", "remember")
    day_cycle.save_state({"last_report": {"changes": [
        {"id": "c-1", "kind": "replace", "old": "Der Nutzer wohnt in Köln.", "new": "Der Nutzer wohnt in Berlin."},
        {"id": "c-2", "kind": "dedupe", "old": "Der Nutzer mag Tee.", "new": None}]}})
    for bad in ("", "   ", "x" * 201):
        assert memory_explorer.change(memory, {"action": "edit_fact", "old": "Der Nutzer wohnt in Berlin.",
                                               "new": bad})["ok"] is False
    assert memory_explorer.change(memory, {"action": "edit_fact", "old": "gibt es nicht", "new": "x"})["ok"] is False

    result = memory_explorer.change(memory, {"action": "edit_fact", "old": "Der Nutzer wohnt in Berlin.",
                                             "new": "  Der Nutzer wohnt   in München. "})
    assert result["ok"]
    text = (vault / "Fakten" / "trinity-fakten.md").read_text(encoding="utf-8")
    assert text.startswith("# Fakten\n") and "Berlin" not in text
    assert fact_texts(memory)[0] == "Der Nutzer wohnt in München." and len(fact_texts(memory)) == 7
    origins = memory.fact_origins()
    assert origins[fact_key("Der Nutzer wohnt in München.")]["source"] == "edit"
    assert fact_key("Der Nutzer wohnt in Berlin.") not in origins
    assert memory_explorer.facts(memory)[0]["source"] == "von dir im Memory Explorer korrigiert"
    changes = day_cycle.load_state()["last_report"]["changes"]
    assert changes[0]["undone"] and changes[0]["changed_in_explorer"]
    assert not changes[1].get("undone")                                 # die andere Korrektur bleibt zurücknehmbar


def test_deleted_fact_does_not_come_back_through_sleep_undo(tmp_path):
    vault = vault_with_notes(tmp_path)
    memory = service(vault)
    day_cycle.save_state({"last_report": {"changes": [
        {"id": "c-1", "kind": "replace", "old": "Der Nutzer wohnt in Köln.", "new": "Der Nutzer wohnt in Berlin."}]}})
    assert memory_explorer.change(memory, {"action": "delete_fact", "text": "Der Nutzer wohnt in Berlin."})["ok"] is False
    result = memory_explorer.change(memory, {"action": "delete_fact", "text": "Der Nutzer wohnt in Berlin.",
                                             "confirm": True})
    assert result["ok"] and result["other_copies"]
    ok, _ = sleep_review.undo(memory, "c-1")
    assert ok is False
    assert not {"Der Nutzer wohnt in Berlin.", "Der Nutzer wohnt in Köln."} & set(fact_texts(memory))


def test_deleting_one_of_two_equal_facts_keeps_its_origin(tmp_path):
    memory = service(vault_with_notes(tmp_path))
    memory.note_fact_origin("Der Nutzer mag Tee.", "auto")
    assert memory_explorer.change(memory, {"action": "delete_fact", "text": "Der Nutzer mag Tee.", "confirm": True})["ok"]
    assert fact_texts(memory).count("Der Nutzer mag Tee.") == 1
    assert memory.fact_origins()[fact_key("Der Nutzer mag Tee.")]["source"] == "auto"


def test_append_fact_records_its_source_and_a_broken_origin_file_counts_as_unknown(tmp_path):
    vault = vault_with_notes(tmp_path)
    memory = service(vault)
    memory.append_fact("Der Nutzer spielt Cello.")
    memory.append_fact("Der Nutzer heißt Testperson.", source="setup")
    origins = memory.fact_origins()
    assert origins[fact_key("Der Nutzer spielt Cello.")]["source"] == "remember"
    assert origins[fact_key("Der Nutzer heißt Testperson.")]["source"] == "setup"
    (vault / FACT_ORIGINS_FILE).write_text("{kaputt", encoding="utf-8")
    assert memory.fact_origins() == {}
    assert all(f["source"].startswith("unbekannt") for f in memory_explorer.facts(memory))


def test_deleted_note_leaves_the_long_term_index_at_once(tmp_path):
    vault = make_vault(tmp_path)
    memory = MemoryService({"memory": {"vault_path": str(vault)}})
    memory.long_term = MemoryRecall(LOW, vault, embedder=FakeEmbedder())
    assert memory.long_term.refresh()["chunks"] == 3
    assert memory.long_term.search("Welche Fähre nach Norwegen?")
    result = memory_explorer.change(memory, {"action": "delete_note", "path": "Sessions/2026-10-23.md", "confirm": True})
    assert result["ok"] and memory.long_term.stats["chunks"] == 0
    assert memory.long_term.search("Welche Fähre nach Norwegen?") == []
