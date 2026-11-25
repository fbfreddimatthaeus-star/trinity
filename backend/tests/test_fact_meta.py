"""Metadaten je Fakt (Zieldatei 36.4–36.6, Trinity Personal Schritt 3): vorsichtige Vorgaben für alte Fakten, die
Migration ändert die Fakten-Datei nie, Korrekturen sind nachvollziehbar und umkehrbar, Gelöschtes fällt auch aus dem
Suchindex und kommt nicht von selbst wieder, die Abfrage hält Datenklasse, Kontext und Gültigkeit ein. Alles in
tmp_path, der Embedder ist nachgebaut."""
from __future__ import annotations

from unittest.mock import MagicMock

from backend.services import memory_explorer
from backend.services.memory_recall import MemoryRecall
from backend.services.memory_service import (FACT_EXCLUDED_FILE, FACT_HISTORY_FILE, FACT_ORIGINS_FILE, MemoryService,
                                             fact_key)
from backend.tests.test_memory_explorer import service, vault_with_notes
from backend.tests.test_memory_recall import LOW, SESSION, FakeEmbedder, make_vault

FERRY = "Der Nutzer fährt mit der Nachtfähre ab Kiel."


def edit(memory, old, new):
    return memory_explorer.change(memory, {"action": "edit_fact", "old": old, "new": new})


def delete(memory, text):
    return memory_explorer.change(memory, {"action": "delete_fact", "text": text, "confirm": True})


def test_legacy_facts_get_cautious_defaults_and_the_migration_never_touches_the_facts(tmp_path):
    vault = make_vault(tmp_path)
    memory = service(vault)
    meta = memory.fact_meta("Der Nutzer heißt Testperson.")
    assert (meta["source"], meta["status"], meta["confirmed"], meta["time"]) == ("unbekannt", "EINSCHÄTZUNG", False, "")
    assert meta["id"] == fact_key("Der Nutzer heißt Testperson.")[:12] and meta["data_class"] == "persönlich"

    facts_file = vault / "Fakten" / "trinity-fakten.md"
    facts_file.write_text("# Fakten\n\n- Der Nutzer heißt Testperson.\n- Der Nutzer spielt Cello.\n", encoding="utf-8")
    before = facts_file.read_bytes()
    origins_file = vault / FACT_ORIGINS_FILE
    origins_file.write_text('{"%s": {"source": "remember", "time": "2026-11-19T10:00:00"}}'
                            % fact_key("Der Nutzer spielt Cello."), encoding="utf-8")
    assert memory.ensure_fact_meta() == {"ok": True, "added": 1, "completed": 1, "total": 2}
    assert facts_file.read_bytes() == before
    assert memory.fact_meta("Der Nutzer spielt Cello.")["status"] == "FAKT"            # vom Nutzer selbst gesagt
    assert memory.fact_meta("Der Nutzer heißt Testperson.")["status"] == "EINSCHÄTZUNG"
    assert memory.ensure_fact_meta()["added"] == 0                                      # einmalig

    origins_file.write_text("{kaputt", encoding="utf-8")
    assert memory.ensure_fact_meta()["ok"] is False and origins_file.read_text(encoding="utf-8") == "{kaputt"


def test_an_automatic_fact_stays_an_assumption_until_the_user_confirms_it(tmp_path):
    memory = service(make_vault(tmp_path))
    memory.append_fact("Der Nutzer mag Jazz.", source="auto")
    assert memory.fact_meta("Der Nutzer mag Jazz.")["status"] == "EINSCHÄTZUNG"
    assert memory_explorer.change(memory, {"action": "confirm_fact", "text": "Der Nutzer mag Jazz."})["ok"]
    meta = memory.fact_meta("Der Nutzer mag Jazz.")
    assert meta["status"] == "FAKT" and meta["confirmed"] and meta["confirmed_by"] == "explorer"


def test_an_edit_moves_the_metadata_keeps_the_old_version_and_can_be_undone(tmp_path):
    memory = service(make_vault(tmp_path))
    memory.append_fact("Der Nutzer wohnt in Bonn.", source="auto")
    memory.update_fact_meta("Der Nutzer wohnt in Bonn.", data_class="vertraulich")
    fact_id = memory.fact_meta("Der Nutzer wohnt in Bonn.")["id"]

    assert edit(memory, "Der Nutzer wohnt in Bonn.", "Der Nutzer wohnt in Köln.")["ok"]
    meta = memory.fact_meta("Der Nutzer wohnt in Köln.")
    assert meta["id"] == fact_id and meta["data_class"] == "vertraulich"
    assert (meta["status"], meta["confirmed"], meta["confirmed_by"]) == ("FAKT", True, "edit")
    assert [v["text"] for v in memory.fact_history(fact_id)] == ["Der Nutzer wohnt in Bonn."]
    entry = next(f for f in memory_explorer.facts(memory) if f["text"] == "Der Nutzer wohnt in Köln.")
    assert entry["history"][0]["text"] == "Der Nutzer wohnt in Bonn." and entry["status"] == "FAKT"

    # die korrigierte Fassung kommt nicht über die automatische Extraktion zurück
    assert memory.append_fact("Der Nutzer wohnt in Bonn.", source="auto") is False
    assert "Bonn" not in memory.facts()

    # Zurück auf die alte Fassung: das Panel sendet edit_fact mit dem alten Text
    assert edit(memory, "Der Nutzer wohnt in Köln.", "Der Nutzer wohnt in Bonn.")["ok"]
    assert memory.fact_meta("Der Nutzer wohnt in Bonn.")["id"] == fact_id
    assert not memory.is_excluded_fact("Der Nutzer wohnt in Bonn.") and memory.is_excluded_fact("Der Nutzer wohnt in Köln.")
    assert [v["text"] for v in memory.fact_history(fact_id)] == ["Der Nutzer wohnt in Köln.", "Der Nutzer wohnt in Bonn."]


def test_a_case_only_edit_keeps_the_record_and_excludes_nothing(tmp_path):
    memory = service(make_vault(tmp_path))
    memory.append_fact("Der Nutzer mag tee.", source="remember")
    fact_id = memory.fact_meta("Der Nutzer mag tee.")["id"]
    assert edit(memory, "Der Nutzer mag tee.", "Der Nutzer mag Tee.")["ok"]
    assert memory.fact_meta("Der Nutzer mag Tee.")["id"] == fact_id
    assert memory.excluded()["facts"] == {}


def test_delete_removes_metadata_and_history_and_blocks_automatic_reextraction(tmp_path):
    vault = make_vault(tmp_path)
    memory = service(vault)
    memory.append_fact("Der Nutzer spielt Cello.", source="remember")
    assert edit(memory, "Der Nutzer spielt Cello.", "Der Nutzer spielt Bratsche.")["ok"]
    fact_id = memory.fact_meta("Der Nutzer spielt Bratsche.")["id"]
    assert memory.fact_history(fact_id)

    assert delete(memory, "Der Nutzer spielt Bratsche.")["ok"]
    assert memory.fact_history(fact_id) == [] and "Cello" not in (vault / FACT_HISTORY_FILE).read_text(encoding="utf-8")
    assert fact_key("Der Nutzer spielt Bratsche.") not in memory.fact_origins()
    excluded_text = (vault / FACT_EXCLUDED_FILE).read_text(encoding="utf-8")
    assert "Bratsche" not in excluded_text and "Cello" not in excluded_text                # nur Hashes, nie der Text
    assert memory.append_fact("Der Nutzer spielt Bratsche.", source="auto") is False
    assert "Bratsche" not in memory.facts()
    # sagt der Nutzer es selbst wieder, gilt es wieder
    assert memory.append_fact("Der Nutzer spielt Bratsche.", source="remember") is True
    assert not memory.is_excluded_fact("Der Nutzer spielt Bratsche.")


def test_a_deleted_fact_leaves_the_search_index_and_stays_out_after_reindexing(tmp_path):
    vault = make_vault(tmp_path)
    (vault / "Fakten" / "trinity-fakten.md").write_text(f"# Fakten\n\n- Der Nutzer heißt Testperson.\n- {FERRY}\n",
                                                        encoding="utf-8")
    memory = MemoryService({"memory": {"vault_path": str(vault)}})
    memory.long_term = MemoryRecall(LOW, vault, embedder=FakeEmbedder())
    assert memory.long_term.refresh()["chunks"] == 3
    question = "Welche Fähre nehmen wir nach Norwegen?"
    assert any("Nachtfähre" in h["text"] for h in memory.long_term.search(question))

    result = delete(memory, FERRY)
    assert result["ok"] and result["copies"] == ["Sessions/2026-10-23.md"]
    assert len(memory.excluded()["chunks"]) == 1
    assert not any("Nachtfähre" in h["text"] for h in memory.long_term.search(question))
    session = vault / "Sessions" / "2026-10-23.md"
    assert session.read_text(encoding="utf-8") == SESSION                               # das Archiv bleibt

    session.write_text(SESSION + "\n", encoding="utf-8")                                 # neu eingebettet
    assert memory.long_term.refresh() == {"changed": 1, "chunks": 2}
    assert not any("Nachtfähre" in h["text"] for h in memory.long_term.search(question))


def test_meta_changes_reject_unknown_values_and_facts(tmp_path):
    memory = service(vault_with_notes(tmp_path))
    tea = "Der Nutzer mag Tee."
    for data in ({"data_class": "streng geheim"}, {"status": "WAHR"}, {"valid_until": "morgen"}, {}):
        result = memory_explorer.change(memory, {"action": "set_fact_meta", "text": tea, **data})
        assert result["ok"] is False, data
    assert memory_explorer.change(memory, {"action": "confirm_fact", "text": "Der Nutzer mag Kaffee."})["ok"] is False
    assert fact_key(tea) not in memory.fact_origins()                                    # nichts geschrieben

    assert memory_explorer.change(memory, {"action": "set_fact_meta", "text": tea, "status": "SPEKULATION"})["ok"]
    assert memory.fact_meta(tea)["confirmed"] is False
    assert memory_explorer.change(memory, {"action": "set_fact_meta", "text": tea, "valid_until": "2000-01-01",
                                           "use": False})["ok"]
    entry = next(f for f in memory_explorer.facts(memory) if f["text"] == tea)
    assert "abgelaufen" in entry["flags"] and entry["use"] is False
    explored = memory_explorer.explore(memory)
    assert explored["statuses"] == ["FAKT", "EINSCHÄTZUNG", "SPEKULATION"] and "vertraulich" in explored["data_classes"]


def test_the_context_respects_data_class_use_validity_and_context(tmp_path):
    memory = service(vault_with_notes(tmp_path))
    memory.update_fact_meta("Der Nutzer wohnt in Berlin.", data_class="geheim")
    memory.update_fact_meta("Der Nutzer mag Tee.", use=False)
    memory.update_fact_meta("Der Nutzer ist 1990 geboren.", data_class="vertraulich")
    memory.update_fact_meta("Der Nutzer ist heute müde.", valid_until="2000-01-01")

    plain = memory.get_context("Hallo")
    assert plain["confidential"] is False
    for gone in ("Berlin", "Tee", "1990", "müde"):
        assert gone not in plain["combined"], gone
    assert "Hamburg" in plain["combined"] and "Abitur" in plain["combined"]

    local = memory.get_context("Hallo", confidential_ok=True)
    assert local["confidential"] is True and "1990" in local["combined"] and "Berlin" not in local["combined"]

    # ein anderer Kontext sieht keine persönlichen Fakten, auch keine alten ohne Eintrag
    assert memory.usable_facts("work", confidential_ok=True) == ("# Fakten", False)


def test_long_term_recall_follows_the_same_fact_rules(tmp_path):
    """Sicherheitsbefund 2026-11-21: ein Abschnitt aus einer früheren Sitzung, der einen geheimen oder vertraulichen
    Fakt enthält, kam über den Rückblick ungeprüft in den Kontext."""
    from backend.services.memory_recall import fact_in_text

    camper = "Der Stellplatz für den Camper kostet 180 Euro."
    vault = make_vault(tmp_path)
    (vault / "Fakten" / "trinity-fakten.md").write_text(f"# Fakten\n\n- {FERRY}\n- {camper}\n", encoding="utf-8")
    memory = MemoryService({"memory": {"vault_path": str(vault)}})
    memory.long_term = MemoryRecall(LOW, vault, embedder=FakeEmbedder())
    memory.long_term.refresh()
    ferry_q = "Was hatten wir letzte Woche über die Nachtfähre nach Norwegen gesagt?"
    camper_q = "Was hatten wir letzte Woche über den Stellplatz für den Camper gesagt?"
    assert fact_in_text(FERRY, "Nutzer: Welche Fähre?\nTrinity: Die Nachtfähre ab Kiel.") is True
    assert "Nachtfähre" in memory.get_context(ferry_q)["combined"]                       # ohne Markierung: da

    memory.update_fact_meta(FERRY, data_class="geheim")
    memory.update_fact_meta(camper, data_class="vertraulich")
    for ok in (False, True):
        assert "Nachtfähre" not in memory.get_context(ferry_q, confidential_ok=ok)["combined"]
    plain = memory.get_context(camper_q)
    assert "180 Euro" not in plain["combined"] and plain["confidential"] is False
    text, confidential = memory._recall(camper_q, [], "personal", True)
    assert "180 Euro" in text and confidential is True                                  # nur lokal
    assert memory.get_context(camper_q, confidential_ok=True)["confidential"] is True

    memory.update_fact_meta(camper, data_class="persönlich")
    assert "180 Euro" not in memory.get_context(camper_q, context_id="work")["combined"]  # anderer Kontext


def test_the_core_keeps_a_confidential_context_local():
    from backend.tests.test_main import make_core

    for conversation_memory, local_only in ((True, True), (False, None)):
        core = make_core(data_gate={"conversation_memory": conversation_memory})
        core.router.ask = MagicMock(return_value={"text": "Gut.", "source": "ollama-qwen2.5:7b"})
        core.memory.get_context = MagicMock(return_value={"combined": "[FAKTEN]\n- x", "confidential": True})
        core._local_answer("Wie geht's dir?", "default")
        assert core.memory.get_context.call_args.kwargs["confidential_ok"] is True
        assert core.router.ask.call_args.kwargs.get("local_only") is local_only


def test_every_prompt_takes_the_facts_of_the_active_context():
    """Release-Blocker 57.4 (Abnahme 2026-11-25): Chat, Datei-Chat und Fugu bauten den Kontext immer für „personal“,
    auch wenn der Nutzer auf „Arbeit“ gewechselt hatte — private Fakten landeten im Arbeitsgespräch."""
    from backend.tests.test_main import make_core

    core = make_core()
    core.router.ask = MagicMock(return_value={"text": "Gut.", "source": "ollama-qwen2.5:7b"})
    core.memory.get_context = MagicMock(return_value={"combined": "", "confidential": False})
    core.context = "work"
    core._local_answer("Wie geht's dir?", "default")
    assert core.memory.get_context.call_args.kwargs["context_id"] == "work"
    core.memory.get_context.reset_mock()
    core._local_file_answer("Fass das kurz zusammen.", "[DATEI]\nx", None)
    assert core.memory.get_context.call_args.kwargs["context_id"] == "work"
    core.memory.get_context.reset_mock()
    core.fugu._context_prompt("Was meinst du?")
    assert core.memory.get_context.call_args.kwargs["context_id"] == "work"


def test_the_work_context_gets_no_vault_content_and_writes_nothing_into_the_vault(tmp_path):
    """ADR 0001.3/0001.4 (Abnahme 2026-11-25): HEUTE.md war für beide Kontexte dieselbe Datei — private Nachrichten
    standen im Arbeits-Prompt, Arbeitsgespräche im privaten Vault. Im Kontext Arbeit: weder identity.md noch Fakten
    noch Sitzungen, das Gespräch nur im Arbeitsspeicher, nichts wird automatisch oder auf Zuruf gemerkt."""
    from backend.agents.orchestrator import Orchestrator

    vault = make_vault(tmp_path)
    memory = MemoryService({"memory": {"vault_path": str(vault)}})
    memory.log_message("user", "Mein Bruder heißt Privatname.")
    memory.set_session_context("work")
    memory.log_message("user", "Das Angebot für Kunde Nord geht morgen raus.")
    work = memory.get_context("Was steht an?", context_id="work")["combined"]
    assert "Kunde Nord" in work and "Privatname" not in work
    assert "Ich bin Trinity." not in work and "Testperson" not in work and "Kontext Arbeit" in work
    assert "Kunde Nord" not in (vault / "Sessions" / "HEUTE.md").read_text(encoding="utf-8")
    router = MagicMock()
    assert memory.maybe_extract_fact("Ich arbeite seit Montag im Vertrieb.", model_router=router) is None
    router.ask.assert_not_called()
    assert "nichts gespeichert" in Orchestrator(MagicMock(), memory, MagicMock()).handle_remember("Merk dir Raum 4")
    assert "Raum 4" not in memory.facts()

    memory.set_session_context("personal")
    personal = memory.get_context("Wie heißt mein Bruder?", context_id="personal")["combined"]
    assert "Privatname" in personal and "Kunde Nord" not in personal and "Ich bin Trinity." in personal
    assert "Kunde Nord" not in memory.get_context("x", context_id="work")["combined"]   # Sitzung des anderen Kontexts


def test_the_migration_tool_backs_up_first_and_prints_only_counts(tmp_path, capsys):
    import json

    from tools import migrate_fact_meta

    vault = make_vault(tmp_path)
    facts_file = vault / "Fakten" / "trinity-fakten.md"
    before = facts_file.read_bytes()
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"memory": {"vault_path": str(vault)}}), encoding="utf-8")
    assert migrate_fact_meta.main(["--settings", str(settings), "--backup-root", str(tmp_path / "bak")]) == 0
    out = capsys.readouterr().out
    assert "1 neu" in out and "Testperson" not in out
    assert facts_file.read_bytes() == before
    backups = list((tmp_path / "bak").iterdir())
    assert len(backups) == 1 and (backups[0] / "trinity-fakten.md").read_bytes() == before
    assert fact_key("Der Nutzer heißt Testperson.") in MemoryService(
        {"memory": {"vault_path": str(vault), "long_term_recall": False}}).fact_origins()
    # zweiter Lauf direkt danach (gleiche Sekunde): eigene Sicherung, nichts mehr zu ergänzen
    assert migrate_fact_meta.main(["--settings", str(settings), "--backup-root", str(tmp_path / "bak")]) == 0
    assert "0 neu, 0 ergänzt" in capsys.readouterr().out
    assert len(list((tmp_path / "bak").iterdir())) == 2 and facts_file.read_bytes() == before
