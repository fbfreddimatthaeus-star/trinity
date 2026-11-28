"""Persönliche Lebensbereiche (Zieldatei 37, Trinity Personal Schritt 6, PROTOTYP 2026-11-21): ein Bereich ist nur ein
Name für einen Ausschnitt des persönlichen Gedächtnisses — eigene Sitzungen, eigene Fakten, eigener Rückblick, keine
Rechte. Alles in tmp_path, der Embedder ist nachgebaut, settings.json ist durch conftest umgelenkt."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from backend.services import memory_explorer, personal_areas, policy_engine, self_optimize, workflows
from backend.services.memory_recall import MemoryRecall
from backend.services.memory_service import fact_key
from backend.tests.test_main_panels import ask, ask_hud, confirmed, make_core
from backend.tests.test_memory_explorer import service
from backend.tests.test_memory_recall import LOW, SESSION, FakeEmbedder, make_vault

FAMILY = {"id": "familie", "label": "Familie", "enabled": True}
SPORT = {"id": "sport", "label": "Sport", "enabled": True}


def area_memory(tmp_path, *areas):
    vault = make_vault(tmp_path)
    memory = service(vault)
    memory.set_areas(list(areas or (FAMILY, SPORT)))
    return vault, memory


def session(date, text):
    return f"# Session {date}\n\n## Zusammenfassung\n\n{text}\n\n## Verlauf\n\n**User:** {text}\n\n**Trinity:** Ok.\n"


# --- Kennungen und Liste -------------------------------------------------------
def test_area_ids_are_strict_slugs_and_never_a_policy_context():
    for bad in ("../../x", "Familie", "con", "lpt1", "work", "personal", "", "a/b", "x" * 33, None, 7):
        assert not personal_areas.valid_id(bad), bad
    assert personal_areas.make_id("Gesundheit & Sport", set()) == "gesundheit-sport"
    assert personal_areas.make_id("Ärzte", set()) == "aerzte"
    assert personal_areas.make_id("Familie", {"familie"}) == "familie-2"
    assert personal_areas.make_id("Work", set()) == "work-2"           # nie der Arbeitskontext (37.2)
    assert personal_areas.make_id("!!!", set()) == "bereich"


def test_load_drops_anything_that_could_open_a_path():
    raw = [{"id": "../x", "label": "Weg"}, FAMILY, {"id": "familie", "label": "Doppelt"}, {"id": "sport", "label": ""},
           "kaputt", {"id": "alt", "label": "Alt", "enabled": False, "merged_into": "familie"}]
    areas = personal_areas.load({"contexts": {"personal_areas": raw}})
    assert areas == [FAMILY, {"id": "alt", "label": "Alt", "enabled": False, "merged_into": "familie"}]
    assert personal_areas.load({}) == [] and personal_areas.load({"contexts": {"personal_areas": "x"}}) == []


def test_saving_never_deletes_and_rejects_unclear_input():
    current = [FAMILY]
    saved = personal_areas.save(current, [{"label": "Sport"}])
    assert [a["id"] for a in saved] == ["familie", "sport"]                       # fehlend = bleibt
    assert personal_areas.save(saved, [{"id": "familie", "label": "Kinder"}])[0] == dict(FAMILY, label="Kinder")
    for wanted in ([{"id": "garten", "label": "Garten"}], [{"label": "familie"}], [{"label": "  "}], "x",
                   [{"label": f"B{i}"} for i in range(12)]):
        with pytest.raises(ValueError):
            personal_areas.save(saved, wanted)
    merged = personal_areas.merged(saved, "sport", "familie")
    assert merged[1] == dict(SPORT, enabled=False, merged_into="familie")
    assert "merged_into" not in personal_areas.save(merged, [{"id": "sport", "label": "Sport", "enabled": True}])[1]
    with pytest.raises(ValueError):
        personal_areas.merged(merged, "sport", "familie")                         # schon abgeschaltet


def test_members_follow_merges_over_several_steps():
    areas = [FAMILY, dict(SPORT, enabled=False, merged_into="familie"),
             {"id": "lauf", "label": "Lauf", "enabled": False, "merged_into": "sport"}]
    assert personal_areas.members(areas, "familie") == {"familie", "sport", "lauf"}
    assert personal_areas.members(areas, "sport") == {"sport", "lauf"}


# --- Sitzungen -----------------------------------------------------------------
def test_each_area_keeps_its_own_session_archive_and_transcript(tmp_path):
    vault, memory = area_memory(tmp_path)
    general = (vault / "Sessions" / "HEUTE.md").read_bytes()
    with pytest.raises(ValueError):
        memory.set_area("../../x")
    with pytest.raises(ValueError):
        memory.set_area("garten")
    memory.set_area("familie")
    folder = vault / "Sessions" / "Bereiche" / "familie"
    folder.mkdir(parents=True)
    (folder / "HEUTE.md").write_text(session("2026-01-01", "Alter Tag"), encoding="utf-8")
    memory.log_message("user", "Wann ist das Elterngespräch?")
    assert "Alter Tag" in (folder / "2026-01-01.md").read_text(encoding="utf-8")   # Archiv im eigenen Ordner
    assert "Elterngespräch" in (folder / "HEUTE.md").read_text(encoding="utf-8")
    assert (vault / "Sessions" / "HEUTE.md").read_bytes() == general
    memory.compress_after = 4
    for i in range(4):
        memory.log_message("user" if i % 2 else "trinity", f"Nachricht {i}")
    assert memory.maybe_compress_session() is True
    assert (folder / "HEUTE-verlauf.md").is_file() and not (vault / "Sessions" / "HEUTE-verlauf.md").exists()
    memory.set_area("")
    assert memory.pending_message_count() == 0                                    # allgemein: die alte Sitzung


def test_a_summary_running_while_the_area_changes_is_thrown_away(tmp_path):
    vault, memory = area_memory(tmp_path)
    memory.set_area("familie")
    memory.compress_after = 4
    for i in range(5):
        memory.log_message("user", f"Familie {i}")
    heute = vault / "Sessions" / "Bereiche" / "familie" / "HEUTE.md"
    before = heute.read_bytes()
    router = MagicMock()
    router.ask.side_effect = lambda *a, **k: memory.set_area("sport") or {"text": "Zusammenfassung", "source": "local"}
    assert memory.maybe_compress_session(model_router=router) is False
    assert heute.read_bytes() == before
    sport = vault / "Sessions" / "Bereiche" / "sport" / "HEUTE.md"
    assert not sport.exists() or "Familie" not in sport.read_text(encoding="utf-8")


def test_without_areas_everything_stays_where_it_was(tmp_path):
    vault = make_vault(tmp_path)
    memory = service(vault)
    memory.set_areas([])
    memory.log_message("user", "Hallo")
    assert memory._heute_path() == "Sessions/HEUTE.md" and not (vault / "Sessions" / "Bereiche").exists()
    recall = MemoryRecall(LOW, vault, embedder=FakeEmbedder())
    assert recall._area_filter(None) is None                                      # kein Filter, wie bisher


# --- Fakten --------------------------------------------------------------------
def test_facts_of_one_area_stay_out_of_the_others(tmp_path):
    _vault, memory = area_memory(tmp_path)
    memory.append_fact("Der Nutzer trinkt Tee.", source="remember")
    memory.set_area("familie")
    memory.append_fact("Die Tochter heißt Mira.", source="remember")
    assert memory.fact_meta("Die Tochter heißt Mira.")["area"] == "familie"
    assert memory.fact_meta("Der Nutzer trinkt Tee.")["area"] == ""
    seen = memory.usable_facts()[0]
    assert "Mira" in seen and "Tee" in seen
    memory.set_area("sport")
    assert "Mira" not in memory.usable_facts()[0] and "Tee" in memory.usable_facts()[0]
    assert "Mira" not in memory._area_facts()
    import re
    assert memory.user_mentioned(re.compile("Mira")) is False
    memory.set_area("")
    assert "Mira" not in memory.usable_facts()[0]                                 # allgemein: nur allgemeine
    memory.set_areas([dict(FAMILY, enabled=False), SPORT])
    memory.set_area("sport")
    assert "Mira" not in memory.usable_facts()[0]                                 # abgeschaltet: verborgen


def test_merging_moves_facts_but_sensitive_ones_only_after_confirm(tmp_path):
    _vault, memory = area_memory(tmp_path)
    memory.set_area("sport")
    memory.append_fact("Der Nutzer läuft dienstags.", source="remember")
    memory.append_fact("Der Puls liegt bei 52.", source="remember")
    assert memory.update_fact_meta("Der Puls liegt bei 52.", data_class="vertraulich")
    assert memory.move_area_facts("sport", "familie") == {"ok": False, "needs_confirm": True, "sensitive": 1,
                                                          "moved": 0}
    assert memory.fact_meta("Der Puls liegt bei 52.")["area"] == "sport"
    assert memory.move_area_facts("sport", "familie", transfer_ok=True) == {"ok": True, "moved": 2, "sensitive": 1}
    assert memory.fact_meta("Der Nutzer läuft dienstags.")["area"] == "familie"


def test_the_explorer_moves_a_fact_and_logs_where_from_where_to_never_the_text(tmp_path, monkeypatch):
    _vault, memory = area_memory(tmp_path)
    events = []
    monkeypatch.setattr(self_optimize, "log_event", lambda kind, **kw: events.append((kind, kw)))
    tea, secret = "Der Nutzer trinkt Tee.", "Der Kontostand ist niedrig."
    memory.append_fact(tea, source="remember")
    memory.append_fact(secret, source="remember")
    move = {"action": "set_fact_meta", "area": "familie"}
    assert memory_explorer.change(memory, dict(move, text=tea))["ok"]
    assert memory.fact_meta(tea)["area"] == "familie"
    assert memory_explorer.change(memory, dict(move, text=tea, area="garten"))["ok"] is False   # unbekannt
    assert memory_explorer.change(memory, {"action": "set_fact_meta", "text": secret, "data_class": "geheim"})["ok"]
    refused = memory_explorer.change(memory, dict(move, text=secret))
    assert refused["ok"] is False and refused["needs_confirm"] is True and memory.fact_meta(secret)["area"] == ""
    assert memory_explorer.change(memory, dict(move, text=secret, confirm=True))["ok"]
    assert memory.fact_meta(secret)["area"] == "familie"
    moves = [kw for kind, kw in events if kw.get("action") == "move_fact_area"]
    assert moves[-1] == {"action": "move_fact_area", "source_area": "allgemein", "target_area": "familie",
                         "data_class": "geheim"}
    assert "Kontostand" not in json.dumps(events, ensure_ascii=False)
    assert {"area": "familie"}.items() <= next(f for f in memory_explorer.facts(memory) if f["text"] == tea).items()


# --- Rückblick -----------------------------------------------------------------
def test_recall_filters_before_ranking_so_strong_hits_elsewhere_never_crowd_out_the_own(tmp_path):
    vault = make_vault(tmp_path)
    question = "Wann war der Zahnarzt Termin für die Kontrolle?"
    strong = "Zahnarzt Termin Kontrolle Zahnarzt Termin Kontrolle war wann"
    for i, folder in enumerate(("b", "b", "b")):
        path = vault / "Sessions" / "Bereiche" / folder / f"2026-10-0{i + 2}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(session(f"2026-10-0{i + 2}", strong), encoding="utf-8")
    weak = vault / "Sessions" / "Bereiche" / "a" / "2026-10-01.md"
    weak.parent.mkdir(parents=True)
    weak.write_text(session("2026-10-01", "Der Zahnarzt Termin ist im Mai, Kontrolle beim alten Arzt."),
                    encoding="utf-8")
    recall = MemoryRecall(LOW, vault, embedder=FakeEmbedder())
    recall.refresh()
    in_a = recall.search(question, k=1, areas={"a"})
    assert in_a and all(h["file"].startswith("Sessions/Bereiche/a/") for h in in_a)
    assert all(h["file"].startswith("Sessions/Bereiche/b/") for h in recall.search(question, k=2, areas={"b"}))
    general = recall.search("Welche Fähre nehmen wir nach Norwegen?", k=2)
    assert general and not any(h["file"].startswith("Sessions/Bereiche/") for h in general)
    assert not any(h["file"].startswith("Sessions/Bereiche/") for h in recall.search(question, k=4))
    assert not any(h["file"] == "Sessions/2026-10-23.md"                         # allgemeine Sitzung nicht im Bereich
                   for h in recall.search("Welche Fähre nehmen wir nach Norwegen?", k=4, areas={"a"}))
    assert SESSION                                                                # Fixture bleibt unverändert


# --- HUD und Rechte ------------------------------------------------------------
def test_the_hud_manages_areas_and_a_switch_never_touches_the_policy_context(tmp_path):
    core = make_core(tmp_path)
    core.clear_attachments = MagicMock()
    assert ask(core, {"type": "areas_save", "items": [{"label": "Familie"}, {"label": "Sport"}]}) == []
    info = core.broadcast.call_args.args[0]
    assert [a["id"] for a in info["areas"]] == ["familie", "sport"] and info["area"] == ""
    assert personal_areas.load(json.loads(open(_settings_path(), encoding="utf-8").read())) == info["areas"]

    assert ask(core, {"type": "area_set", "area": "familie"}) == []
    assert core.memory.area == "familie" and core.context == "personal"
    assert core.broadcast.call_args.args[0]["area_label"] == "Familie"
    core.clear_attachments.assert_called_once()                                   # Datei gehört zum alten Bereich

    core.state = "thinking"
    assert ask(core, {"type": "area_set", "area": "sport"})[0]["type"] == "area_error"
    assert core.memory.area == "familie"
    core.state = "idle"
    assert ask(core, {"type": "area_set", "area": "../../x"})[0]["type"] == "area_error"

    ask(core, {"type": "context_set", "context": "work"})
    assert core.memory.area == "" and core.context == "work"                     # nur in Personal (37.1)
    assert ask(core, {"type": "area_set", "area": "familie"})[0]["type"] == "area_error"
    ask(core, {"type": "context_set", "context": "personal"})

    ask(core, {"type": "area_set", "area": "sport"})
    core.memory.append_fact("Der Puls liegt bei 52.", source="remember")
    core.memory.update_fact_meta("Der Puls liegt bei 52.", data_class="vertraulich")
    # Marketplace 3b: ein `confirm` vom Client zählt nie, die Rückfrage stellt der Server (Stufe A) und nennt die Fakten
    blind = ask_hud(core, {"type": "area_merge", "source": "sport", "target": "familie", "confirm": True})
    assert [m["type"] for m in blind] == ["confirm_offer"] and "1 vertrauliche oder geheime" in blind[0]["text"]
    assert core.memory.fact_meta("Der Puls liegt bei 52.")["area"] == "sport"
    assert confirmed(core, {"type": "area_merge", "source": "sport", "target": "familie"}) == []
    assert core.memory.area == ""                                                 # der aktive wurde zusammengelegt
    assert core.memory.fact_meta("Der Puls liegt bei 52.")["area"] == "familie"
    assert core.broadcast.call_args.args[0]["areas"][1]["merged_into"] == "familie"


def _settings_path():
    from backend.services import config
    return config.SETTINGS_PATH


def test_areas_add_no_policy_context():
    assert policy_engine.CONTEXTS == workflows.CONTEXTS == ("personal", "work")
    request = policy_engine.PolicyRequest("familie", "user", "local", "model.call")
    assert policy_engine.decide(request, audit=False).action == policy_engine.DENY
    assert fact_key("x")                                                          # Import bleibt genutzt
