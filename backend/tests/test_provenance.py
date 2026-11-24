"""Produktreife Schritt 5c (Zieldatei 46.5): Ansicht „Grundlage“. Gespeichert werden nur Verweise, aufgelöst wird nach
den Regeln von JETZT — geheim, anderer Kontext, anderer Lebensbereich zeigen keinen Text, Gelöschtes steht als „nicht
mehr verfügbar“ da, eine Antwort ohne Quelle sagt das. Alles in tmp_path bzw. mit nachgebauten Diensten."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

from backend.main import ANSWER_META_KEYS
from backend.services import provenance
from backend.services.memory_service import fact_key
from backend.tests.test_main_longterm import ask, make_core
from backend.tests.test_memory_explorer import FACTS, service, vault_with_notes

TEA = "Der Nutzer mag Tee."
HAMBURG = "Der Nutzer wohnt in Hamburg."


def test_get_context_keeps_only_references_and_never_a_hidden_fact(tmp_path):
    memory = service(vault_with_notes(tmp_path))
    memory.update_fact_meta("Der Nutzer wohnt in Berlin.", data_class="geheim")
    basis = memory.get_context("Hallo")["basis"]
    assert fact_key(HAMBURG) in basis["facts"] and fact_key("Der Nutzer wohnt in Berlin.") not in basis["facts"]
    assert basis["context"] == "personal" and basis["recall"] == []
    dumped = json.dumps(basis, ensure_ascii=False)
    assert "Hamburg" not in dumped and "Tee" not in dumped                    # nur Schlüssel, nie Text


def entry_for(*facts, **result):
    basis = {"context": "personal", "area": "", "facts": [fact_key(f) for f in facts], "session": False,
             "messages": 2, "recall": []}
    return provenance.entry("chat", "qwen2.5:7b · lokal", "lokal", {"basis": basis, **result})


def test_describe_resolves_with_the_rules_of_now():
    origins = {fact_key(TEA): {"source": "remember", "time": "2026-11-20T10:00:00", "confirmed": True}}
    entry = entry_for(TEA, HAMBURG, "Der Nutzer spielt Cello.")
    info = provenance.describe(entry, FACTS, origins, "personal", "")
    tea, hamburg, cello = info["items"][:3]
    assert tea["title"] == TEA and tea["kind"] == "bestätigter Fakt" and tea["origin"] == "remember"
    assert hamburg["title"] == HAMBURG and hamburg["kind"] == "Einschätzung"
    assert cello["hidden"] and cello["title"] == "nicht mehr verfügbar"     # gelöscht
    assert info["items"][-1]["title"] == "Letzte 2 Nachrichten" and info["note"] == ""
    assert info["disclaimer"] == provenance.DISCLAIMER

    # Kontextwechsel: dieselbe Antwort zeigt im Work-Kontext keinen persönlichen Fakt mehr
    work = provenance.describe(entry, FACTS, origins, "work", "")
    assert all(item.get("hidden") and "Tee" not in item["title"] for item in work["items"][:3])
    # geheim, abgelaufen, anderer Lebensbereich
    origins[fact_key(TEA)]["data_class"] = "geheim"
    origins[fact_key(HAMBURG)] = {"area": "familie"}
    later = provenance.describe(entry, FACTS, origins, "personal", "")
    assert [later["items"][0]["detail"], later["items"][1]["detail"]] == [
        "als geheim markiert", "gehört zu einem anderen Lebensbereich"]
    assert "Tee" not in json.dumps(later, ensure_ascii=False)
    origins[fact_key(TEA)] = {"valid_until": "2000-01-01", "use": False}
    assert "abgelaufen seit 2000-01-01" in provenance.describe(entry, FACTS, origins, "personal", "")["items"][0]["warning"]


def test_answers_without_sources_say_so():
    assert provenance.describe(entry_for(), FACTS, {}, "personal", "")["items"][-1]["kind"] == "Gespräch"
    bare = provenance.describe(provenance.entry("chat", "x", "cloud", {}), FACTS, {}, "personal", "")
    assert bare["items"] == [] and bare["note"] == provenance.NO_SOURCE
    fast = provenance.describe(provenance.entry("chat", "gpt-oss", "cloud", {"fast": True}), FACTS, {}, "personal", "")
    assert fast["note"].startswith(provenance.NO_SOURCE) and "weder Gedächtnis" in fast["note"]
    session = dict(entry_for(TEA), basis={**entry_for(TEA)["basis"], "session": True})
    assert provenance.describe(session, FACTS, {}, "personal", "")["note"] == provenance.PARTIAL
    docs = provenance.entry("document", "x", "lokal", {}, [{"name": "plan.pdf", "kind": "pdf", "route": "lokal",
                                                             "excerpt": True}])
    item = provenance.describe(docs, FACTS, {}, "personal", "")["items"][0]
    assert item["title"] == "plan.pdf" and "nur passende Stellen" in item["detail"]


def test_the_store_keeps_only_the_newest_answers():
    store = provenance.ProvenanceStore(max_entries=2)
    for turn in ("aaaaaa", "bbbbbb", "cccccc"):
        store.put(turn, {"t": turn})
    assert store.get("aaaaaa") is None and store.get("cccccc") == {"t": "cccccc"}


def core_with_answer(**ui):
    core = make_core(ui=ui)
    core.router = MagicMock()
    core.router.ask.return_value = {"text": "Antwort", "source": "ollama-qwen2.5:7b"}
    core.router.skill_context_for.return_value = None
    basis = {"context": "personal", "area": "", "facts": [fact_key(TEA)], "session": False, "messages": 1, "recall": []}
    core.memory.get_context = MagicMock(return_value={"combined": "ctx", "basis": basis})
    core.memory.log_message = MagicMock()
    core.memory.maybe_compress_session = MagicMock()
    core.memory.facts = MagicMock(return_value=FACTS)
    core.memory.fact_origins = MagicMock(return_value={})
    return core


def test_the_core_stores_references_and_answers_provenance_get():
    core = core_with_answer(answer_provenance=True)
    result = core.handle_user_text("Was mag ich?")
    assert "basis" not in result                                            # Verweise bleiben im Backend
    meta = core._take_answer_meta()
    assert meta["basis"] is True and "feedback" not in meta                 # Daumen nur mit ui.feedback_buttons
    reply = ask(core, {"type": "provenance_get", "turn_id": meta["turn_id"]})[0]
    assert reply["ok"] and reply["items"][0]["title"] == TEA and reply["where"] == "lokal"
    assert reply["context_label"] == reply["answer_context_label"] == "Personal"

    unknown = ask(core, {"type": "provenance_get", "turn_id": "ffffff000000"})[0]
    assert unknown["ok"] is False and unknown["message"] == provenance.UNKNOWN_TURN
    for bad in ("../x", "", 5, "a" * 40):
        assert ask(core, {"type": "provenance_get", "turn_id": bad})[0] == {
            "type": "provenance_info", "turn_id": "", "ok": False, "message": "Ungültige Antwort-Kennung."}
    core.answer_provenance = False
    assert "ausgeschaltet" in ask(core, {"type": "provenance_get", "turn_id": meta["turn_id"]})[0]["message"]


def test_feedback_alone_marks_only_the_thumbs():
    core = core_with_answer(feedback_buttons=True)
    core.handle_user_text("Hallo")
    meta = core._take_answer_meta()
    assert meta["feedback"] is True and "basis" not in meta and core._provenance.get(meta["turn_id"]) is None
    assert {"feedback", "basis"} <= set(ANSWER_META_KEYS)
