"""Zieldatei 43 — Zeitleiste, Versionen und Szenarien (Trinity Personal, Schritt 11, 2026-11-22)."""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from backend.agents.orchestrator import Orchestrator, classify_intent
from backend.services.decision_record import DecisionRecords
from backend.services.personal_learning import PersonalLearning
from backend.services.personal_timeline import (NO_ASSUMPTIONS, NO_SOURCE_NOTE, OFF_REPLY, SCENARIO_NOTE, WORK_REPLY,
                                                PersonalTimeline, compare_scenarios, parse_timeline_command,
                                                scenario)
from backend.tests.test_decision_record_42 import FakeRouter as DecisionRouter
from backend.tests.test_goal_agent import make_agent
from backend.tests.test_learning_41 import FakeRouter as LearnRouter

DAY = date(2026, 11, 22)
SLUG = "halbmarathon-laufen"
ALL = {"goals": True, "decisions": True, "learning": True}


def make(tmp_path, context="personal", settings=None, area="", areas=None):
    goals, vault = make_agent(tmp_path)
    ctx = {"context": context}
    goals.context_fn = lambda: ctx["context"]
    memory = SimpleNamespace(vault_path=vault, area=area, areas=areas or [])
    memory._recall_areas = lambda: ({memory.area} if memory.area else None)
    decisions = DecisionRecords({}, memory, DecisionRouter(), context_fn=lambda: ctx["context"])
    learning = PersonalLearning({}, memory, LearnRouter(), context_fn=lambda: ctx["context"])
    timeline = PersonalTimeline(settings or {}, memory, goals=goals, decisions=decisions, learning=learning,
                                context_fn=lambda: ctx["context"])
    for service in (goals, decisions, learning):
        service.version_hook = timeline.record
    return SimpleNamespace(timeline=timeline, goals=goals, decisions=decisions, learning=learning, vault=vault,
                           ctx=ctx, memory=memory)


def release(t, **sources):
    result = t.timeline.apply({"action": "sources", "sources": sources or ALL})
    assert result["ok"] is True, result
    return result


def new_goal(t):
    result = t.goals.create_goal("Halbmarathon laufen")
    assert result["ok"] is True, result
    return result["goal"]


def goal_meta(t):
    return t.vault / "Ziele" / SLUG / "meta.json"


def versions_of(t, key):
    return next((v for v in t.timeline.info(today=DAY)["versions"] if v["key"] == key), None)


def labels(t):
    return [e["label"] for e in t.timeline.info(today=DAY)["events"]]


# --- Erkennung ----------------------------------------------------------
@pytest.mark.parametrize("text, action, value", [
    ("Zeig mir meine Zeitleiste", "show", ""),
    ("Trinity, zeige meine Zeitleiste!", "show", ""),
    ("Was steht in meiner Zeitleiste?", "show", ""),
    ("Was steht auf meiner Zeitleiste", "show", ""),
    ("Wie hat sich mein Ziel Halbmarathon laufen verändert?", "changes", "Halbmarathon laufen"),
    ("Wie hat sich meine Entscheidung „Umzug“ geändert?", "changes", "Umzug"),
    ("wie hat sich mein lernziel Spanisch veraendert", "changes", "Spanisch"),
])
def test_parse_and_intent(text, action, value):
    assert parse_timeline_command(text) == {"action": action, "text": value}
    assert classify_intent(text) == "timeline"


@pytest.mark.parametrize("text", [
    "", "   ", "Wie hat sich das Wetter verändert?", "Wie hat sich mein Ziel X verändert?",
    "Zeig mir die Zeitleiste von Rom", "Zeig mir meine Zeitleiste " + "x" * 300, None,
])
def test_parse_rejects(text):
    assert parse_timeline_command(text) is None


def test_timeline_folder_not_in_recall_sources():
    """Zeitleiste und Versionen gehören ins Panel, nie in den Gesprächskontext (CLAUDE.md Kontext-Aufbau)."""
    from backend.services import memory_recall
    assert not any("Zeitleiste" in str(source) for source in memory_recall.SOURCES)


# --- Freigabe -------------------------------------------------------------
def test_nothing_before_release(tmp_path):
    t = make(tmp_path)
    new_goal(t)
    t.decisions.create("Soll ich umziehen?")
    t.learning.create("Spanisch", today=DAY)
    info = t.timeline.info(today=DAY)
    assert info["blocked"] == "" and info["note"] == NO_SOURCE_NOTE
    assert info["events"] == [] and info["versions"] == [] and info["scenario_goals"] == []
    assert not (t.vault / "Zeitleiste").exists()          # ohne Freigabe nichts angelegt
    assert t.timeline.handle_command({"action": "show"})["chat"].startswith(NO_SOURCE_NOTE)


def test_released_sources_build_events_and_first_versions(tmp_path):
    t = make(tmp_path)
    goal = new_goal(t)
    t.goals.set_milestone(SLUG, "Laufplan erstellen")
    t.decisions.create("Soll ich umziehen?")
    t.decisions.decide("Bleiben")
    t.learning.create("Spanisch", today=DAY)
    assert release(t)["message"] == "Freigegeben: Ziele, Entscheidungen, Lernziele."
    info = t.timeline.info(today=DAY)
    found = [e["label"] for e in info["events"]]
    for label in ("Ziel angelegt", "Teilziel erreicht", "Entscheidung angelegt", "Entschieden", "Lernziel angelegt"):
        assert label in found, found
    dates = [e["date"] for e in info["events"]]
    assert dates == sorted(dates, reverse=True)
    assert info["events"] == t.timeline.info(today=DAY)["events"]       # stabile Reihenfolge
    # schon vorhandene Einträge bekommen beim ersten Öffnen genau einen Stand („erkannt“)
    kinds = sorted(v["kind"] for v in info["versions"])
    assert kinds == ["entscheidung", "lernen", "ziel"]
    assert all([s["how"] for s in v["versions"]] == ["erkannt"] for v in info["versions"])
    assert versions_of(t, f"ziel-{goal['id']}")["gone"] is False
    assert t.timeline.observe_all() == 0                                # nichts doppelt
    assert info["note"] == ""


def test_archived_goal_stays_in_timeline(tmp_path):
    t = make(tmp_path)
    goal = new_goal(t)
    release(t, goals=True)
    assert t.goals.set_status(SLUG, "achieved")["ok"] is True
    assert t.goals.archive_goal(SLUG)["ok"] is True
    info = t.timeline.info(today=DAY)
    found = [e["label"] for e in info["events"]]
    assert "Ziel erreicht" in found and "Ziel archiviert" in found
    assert "Ziel geändert" in found                         # Status-Wechsel als neuer Stand
    assert versions_of(t, f"ziel-{goal['id']}")["gone"] is False
    assert info["scenario_goals"] == []


def test_work_context_blocked(tmp_path):
    t = make(tmp_path)
    release(t)
    t.ctx["context"] = "work"
    assert t.timeline.info()["blocked"] == WORK_REPLY and t.timeline.info()["events"] == []
    assert t.timeline.apply({"action": "sources", "sources": {}}) == {"ok": False, "message": WORK_REPLY}
    assert t.timeline.handle_command({"action": "show"})["chat"] == WORK_REPLY
    assert t.timeline.compare("ziel-x") == {"ok": False, "message": WORK_REPLY}
    assert t.goals.create_goal("Halbmarathon laufen")["ok"] is True       # Ziel der Arbeit
    folder = t.vault / "Zeitleiste" / ".versionen"
    assert not folder.exists() or not list(folder.glob("ziel-*.json"))
    t.ctx["context"] = "personal"
    assert t.timeline.info(today=DAY)["events"] == []      # das Arbeitsziel taucht auch hier nicht auf


def test_source_off_hides_and_stops_recording(tmp_path):
    t = make(tmp_path)
    goal = new_goal(t)
    release(t, goals=True)
    key = f"ziel-{goal['id']}"
    count = len(versions_of(t, key)["versions"])
    release(t, goals=False)
    assert labels(t) == []
    t.goals.update_goal(SLUG, {"assumptions": ["Drei Läufe pro Woche"]})
    item = versions_of(t, key)
    assert item["source_on"] is False and len(item["versions"]) == count   # nichts mehr festgehalten
    assert t.timeline.handle_command({"action": "changes", "text": "Halbmarathon laufen"})["chat"].startswith(
        NO_SOURCE_NOTE)                                       # alle Quellen aus: Hinweis statt alter Stände


# --- Versionen -------------------------------------------------------------
def test_goal_versions_and_obsidian_edits(tmp_path):
    t = make(tmp_path)
    release(t, goals=True)
    goal = new_goal(t)
    key = f"ziel-{goal['id']}"
    start = len(versions_of(t, key)["versions"])
    assert start >= 1
    assert t.goals.update_goal(SLUG, {"assumptions": ["Drei Läufe pro Woche"]})["ok"] is True
    item = versions_of(t, key)
    assert len(item["versions"]) == start + 1 and item["versions"][-1]["how"] == "gespeichert"
    diff = t.timeline.compare(key, start - 1, start)
    assert diff["ok"] is True
    change = next(c for c in diff["changes"] if c["field"] == "assumptions")
    assert change["label"] == "Annahmen" and change["added"] == ["Drei Läufe pro Woche"] and change["removed"] == []
    # Änderung in Obsidian, danach Speichern über Trinity: alter Stand bleibt als „erkannt“ erhalten
    path = goal_meta(t)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["why"] = "Fit bleiben."
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert t.goals.update_goal(SLUG, {"priority": "high"})["ok"] is True
    hows = [v["how"] for v in versions_of(t, key)["versions"]]
    assert hows[start:] == ["gespeichert", "erkannt", "gespeichert"]
    # Änderung in Obsidian, danach nur das Panel öffnen
    data = json.loads(path.read_text(encoding="utf-8"))
    data["why"] = "Fit und gesund bleiben."
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert [v["how"] for v in versions_of(t, key)["versions"]][-1] == "erkannt"
    # ein Häkchen ist kein neuer Stand
    count = len(versions_of(t, key)["versions"])
    assert t.goals.set_milestone(SLUG, "Laufplan erstellen")["ok"] is True
    assert len(versions_of(t, key)["versions"]) == count
    # Vergleich mit Status- und Prioritätswechsel
    whole = t.timeline.compare(key)
    assert whole["a"]["n"] == 0 and whole["b"]["n"] == count - 1
    priority = next(c for c in whole["changes"] if c["field"] == "priority")
    assert priority["label"] == "Priorität" and priority["new"] == "high"


def test_compare_refusals(tmp_path):
    t = make(tmp_path)
    release(t, goals=True)
    goal = new_goal(t)
    key = f"ziel-{goal['id']}"
    assert t.timeline.compare("../meta")["message"] == "Ungültige Anfrage."
    assert t.timeline.compare(None)["message"] == "Ungültige Anfrage."
    assert t.timeline.compare("ziel-unbekannt")["message"] == "Zu diesem Eintrag gibt es keine Versionen."
    assert t.timeline.compare(key, "x")["message"] == "Ungültige Version."
    assert t.timeline.compare(key, 0, 99)["message"] == "Diese Version gibt es nicht."


def test_decision_and_learning_versions(tmp_path):
    t = make(tmp_path)
    release(t)
    assert t.decisions.create("Soll ich umziehen?")["chat"]
    t.decisions.decide("Bleiben")
    t.decisions.outcome("Gut so, ruhiger.")
    item = next(v for v in t.timeline.info(today=DAY)["versions"] if v["kind"] == "entscheidung")
    assert [v["how"] for v in item["versions"]] == ["gespeichert"] * 3
    status = next(c for c in t.timeline.compare(item["key"])["changes"] if c["field"] == "status")
    assert status["old"] == "offen" and status["new"] == "geprueft"
    found = labels(t)
    assert {"Entschieden", "Ergebnis notiert", "Entscheidung geändert"} <= set(found)

    gid = t.learning.create("Spanisch", today=DAY)["id"]
    key = f"lernen-{gid}"
    count = len(versions_of(t, key)["versions"])
    t.learning.apply({"action": "profile", "id": gid, "topics": "Essen\nReisen", "time": "2 Stunden"}, today=DAY)
    assert len(versions_of(t, key)["versions"]) == count + 1
    t.learning.apply({"action": "card_add", "id": gid, "front": "Wie heißt Brot?", "back": "pan", "source": ""},
                     today=DAY)
    assert len(versions_of(t, key)["versions"]) == count + 1           # Karten sind kein neuer Stand
    t.learning.apply({"action": "step_add", "id": gid, "text": "Zahlen bis 100"}, today=DAY)
    step = t.learning.goals()[0]["plan"][-1]["id"]
    count = len(versions_of(t, key)["versions"])
    assert t.learning.apply({"action": "step_toggle", "id": gid, "item": step, "done": True}, today=DAY)["ok"]
    assert len(versions_of(t, key)["versions"]) == count               # Häkchen auch nicht
    assert "Lernabschnitt abgeschlossen" in labels(t)
    topics = next(c for c in t.timeline.compare(key)["changes"] if c["field"] == "topics")
    assert topics["label"] == "Themen" and topics["added"] == ["Essen", "Reisen"]


def test_areas_separate_versions_and_own_events(tmp_path):
    areas = [{"id": "gesundheit", "label": "Gesundheit"}]
    t = make(tmp_path, area="gesundheit", areas=areas)
    release(t, decisions=True)
    t.decisions.create("Soll ich den Verein wechseln?")
    assert t.timeline.apply({"action": "add_event", "date": "2026-11-01", "text": "Arzttermin"})["ok"] is True
    info = t.timeline.info(today=DAY)
    assert len(info["versions"]) == 1 and len(info["own"]) == 1
    assert "(Gesundheit)" in (t.vault / "Zeitleiste" / "ereignisse.md").read_text(encoding="utf-8")
    t.memory.area = ""
    info = t.timeline.info(today=DAY)
    assert info["versions"] == [] and info["own"] == [] and info["events"] == []
    own_id = json.loads((t.vault / "Zeitleiste" / "meta.json").read_text(encoding="utf-8"))["events"][0]["id"]
    assert t.timeline.apply({"action": "remove_event", "id": own_id})["message"] == "Dieses Ereignis gibt es hier nicht."


def test_chat_changes_and_show(tmp_path):
    t = make(tmp_path)
    release(t, goals=True)
    new_goal(t)
    one = t.timeline.handle_command({"action": "changes", "text": "halbmarathon laufen"})["chat"]
    assert "hat sich seit" in one and "nicht verändert" in one
    t.goals.update_goal(SLUG, {"assumptions": ["Drei Läufe pro Woche"], "priority": "high"})
    reply = t.timeline.handle_command({"action": "changes", "text": "Halbmarathon"})
    assert reply["chat"].startswith("„Halbmarathon laufen“ seit ")
    assert "Annahmen: 1 neu, 0 entfernt" in reply["chat"] and "Priorität: „normal“ → „high“" in reply["chat"]
    assert "Stände" in reply["speech"] and "Drei Läufe" not in reply["speech"]
    show = t.timeline.handle_command({"action": "show"})
    assert show["chat"].startswith("Deine Zeitleiste (") and "Ziel angelegt: Halbmarathon laufen" in show["chat"]
    assert t.timeline.handle_command({"action": "changes", "text": "Gitarre"})["chat"].startswith("Dazu habe ich")


def test_delete_versions_keeps_original(tmp_path):
    t = make(tmp_path)
    release(t, goals=True)
    goal = new_goal(t)
    key = f"ziel-{goal['id']}"
    before = hashlib.sha256(goal_meta(t).read_bytes()).hexdigest()
    assert t.timeline.apply({"action": "delete_versions", "key": "../../meta"})["message"] == "Ungültige Anfrage."
    assert t.timeline.apply({"action": "delete_versions", "key": "ziel-nichtda"})["ok"] is False
    result = t.timeline.apply({"action": "delete_versions", "key": key})
    assert result == {"ok": True, "message": "Versionen gelöscht. Das Original ist davon nicht betroffen."}
    assert not (t.vault / "Zeitleiste" / ".versionen" / f"{key}.json").exists()
    assert hashlib.sha256(goal_meta(t).read_bytes()).hexdigest() == before


def test_own_events_hide_and_remove(tmp_path):
    t = make(tmp_path)
    assert t.timeline.apply({"action": "add_event", "date": "kein Datum", "text": "Umzug"})["message"] == \
        "Datum und Text fehlen."
    assert t.timeline.apply({"action": "add_event", "date": "2026-10-03", "text": "x"})["ok"] is False
    assert t.timeline.apply({"action": "add_event", "date": "2026-10-03", "text": "Umzug nach Köln"})["ok"] is True
    info = t.timeline.info(today=DAY)
    assert info["note"] == NO_SOURCE_NOTE                # eigene Ereignisse brauchen keine Freigabe
    assert info["own"][0]["text"] == "Umzug nach Köln"
    event = info["events"][0]
    assert event["label"] == "Eigenes Ereignis" and event["date"] == "2026-10-03"
    assert "- 03.10.2026 — Umzug nach Köln" in (t.vault / "Zeitleiste" / "ereignisse.md").read_text(encoding="utf-8")
    assert t.timeline.handle_command({"action": "show"})["chat"].startswith("Deine Zeitleiste (1 Ereignisse")
    assert t.timeline.apply({"action": "hide", "key": event["key"]})["message"] == "Ausgeblendet."
    info = t.timeline.info(today=DAY)
    assert info["events"] == [] and info["hidden"][0]["key"] == event["key"]
    assert t.timeline.handle_command({"action": "show"})["chat"] == "In deiner Zeitleiste steht noch nichts."
    assert t.timeline.apply({"action": "unhide", "key": event["key"]})["message"] == "Wieder eingeblendet."
    assert t.timeline.apply({"action": "hide", "key": ""})["ok"] is False
    own_id = info["own"][0]["id"]
    assert t.timeline.apply({"action": "remove_event", "id": own_id})["message"] == "Ereignis entfernt."
    assert t.timeline.apply({"action": "remove_event", "id": own_id})["ok"] is False
    assert "Noch keine eigenen Ereignisse." in (t.vault / "Zeitleiste" / "ereignisse.md").read_text(encoding="utf-8")
    assert t.timeline.apply({"action": "erfunden"})["message"] == "Unbekannte Aktion."
    assert t.timeline.apply("kaputt")["ok"] is False


# --- Szenario (reine Rechnung) --------------------------------------------
def plan_goal(**extra):
    return {"title": "Umzug", "due": (DAY + timedelta(days=40)).isoformat(), "milestones": [
        {"id": "m1", "title": "Kisten packen", "done": True},
        {"id": "m2", "title": "Wohnung suchen", "due": (DAY + timedelta(days=20)).isoformat()},
        {"id": "m4", "title": "Strom ummelden"},
        {"id": "m3", "title": "Vertrag unterschreiben", "after": "m2"},
    ], **extra}


BASE = {"hours_per_item": "7", "hours_per_week": "3,5"}


def finishes(result):
    return [(i["id"], (date.fromisoformat(i["finish"]) - DAY).days) for i in result["items"]]


def test_scenario_base():
    result = scenario(plan_goal(), BASE, today=DAY)
    assert result["ok"] is True and finishes(result) == [("m2", 14), ("m4", 28), ("m3", 42)]
    assert result["items"][0]["buffer_days"] == 6 and result["items"][1]["buffer_days"] is None
    assert result["end"] == (DAY + timedelta(days=42)).isoformat() and result["buffer_days"] == -2
    assert result["blocked"] == [] and result["moved"] == [] and result["note"] == SCENARIO_NOTE
    assert "Aufwand je Teilziel: 7 Stunden (deine Annahme)" in result["assumptions"]
    assert "Zeit pro Woche: 3,5 Stunden (deine Annahme)" in result["assumptions"]
    assert any(a.endswith("(heute, Standard)") for a in result["assumptions"])
    assert result["data"][0] == "Ziel „Umzug“: 3 offene von 4 Teilzielen"


def test_scenario_drop_first_scope():
    base = scenario(plan_goal(), BASE, today=DAY)
    dropped = scenario(plan_goal(), {**BASE, "drop": "m2"}, today=DAY)
    assert finishes(dropped) == [("m4", 14)]
    assert dropped["blocked"] == ["Wohnung suchen", "Vertrag unterschreiben"]
    assert "Fällt weg: Wohnung suchen" in dropped["assumptions"]
    first = scenario(plan_goal(), {**BASE, "first": "m3"}, today=DAY)
    assert finishes(first) == [("m2", 14), ("m3", 28), ("m4", 42)]
    assert first["moved"] == ["Wohnung suchen", "Vertrag unterschreiben"]
    assert "Vorgezogen: Wohnung suchen → Vertrag unterschreiben" in first["assumptions"]
    double = scenario(plan_goal(), {**BASE, "scope_percent": "200"}, today=DAY)
    diff = compare_scenarios(base, double)
    assert diff["end_diff"] == 42 and [r["diff"] for r in diff["rows"]] == [14, 28, 42]
    no_m4 = compare_scenarios(base, scenario(plan_goal(), {**BASE, "drop": "m4"}, today=DAY))
    assert no_m4["end_diff"] == -14
    assert no_m4["rows"] == [{"title": "Vertrag unterschreiben", "a": (DAY + timedelta(days=42)).isoformat(),
                              "b": (DAY + timedelta(days=28)).isoformat(), "diff": -14},
                             {"title": "Strom ummelden", "a": (DAY + timedelta(days=28)).isoformat(), "b": "",
                              "diff": None}]
    later = scenario(plan_goal(), {**BASE, "start": "2026-12-01"}, today=DAY)
    assert later["items"][0]["finish"] == "2026-12-15"
    assert compare_scenarios(base, {"ok": False}) == {}


@pytest.mark.parametrize("goal, inputs, message", [
    (plan_goal(kind="routine"), BASE, "Für Routinen gibt es kein Szenario — sie wiederholen sich ohne Ende."),
    (plan_goal(), {}, NO_ASSUMPTIONS),
    (plan_goal(), {"hours_per_item": "0.1", "hours_per_week": "3"}, NO_ASSUMPTIONS),
    (plan_goal(), {"hours_per_item": "5", "hours_per_week": "200"}, NO_ASSUMPTIONS),
    (plan_goal(), {"hours_per_item": "nan", "hours_per_week": "3"}, NO_ASSUMPTIONS),
    (plan_goal(), {**BASE, "scope_percent": "5"}, "Umfang zwischen 10 und 300 Prozent."),
    (plan_goal(), {**BASE, "start": "morgen"}, "Das Startdatum ist kein gültiges Datum."),
    ({"title": "Fertig", "milestones": [{"id": "m1", "title": "a", "done": True}]}, BASE,
     "Alle Teilziele sind abgehakt — es gibt nichts zu rechnen."),
    (plan_goal(), {**BASE, "drop": "m1"}, "Wegfallen oder vorziehen geht nur bei einem offenen Teilziel."),
    (plan_goal(), {**BASE, "first": "m9"}, "Wegfallen oder vorziehen geht nur bei einem offenen Teilziel."),
    (plan_goal(), {**BASE, "drop": "m4", "first": "m4"},
     "Ein Teilziel kann nicht zugleich wegfallen und vorgezogen werden."),
    (plan_goal(), {**BASE, "drop": "m2", "first": "m3"},
     "Dieses Teilziel wartet auf das wegfallende — vorziehen geht dann nicht."),
])
def test_scenario_refusals(goal, inputs, message):
    assert scenario(goal, inputs, today=DAY) == {"ok": False, "message": message}


def test_run_scenario_never_changes_goal(tmp_path):
    t = make(tmp_path)
    goal = new_goal(t)
    gid = goal["id"]
    assert t.timeline.run_scenario(gid, BASE)["message"] == "Für ein Szenario gib zuerst die Quelle Ziele frei."
    release(t, goals=True)
    t.timeline.info(today=DAY)
    before = hashlib.sha256(goal_meta(t).read_bytes()).hexdigest()
    result = t.timeline.run_scenario(gid, BASE, {"hours_per_item": "7", "hours_per_week": "7"}, today=DAY)
    assert result["ok"] is True and result["goal"] == "Halbmarathon laufen" and result["note"] == SCENARIO_NOTE
    assert len(result["a"]["items"]) == 3 and result["diff"]["end_diff"] == -21
    assert hashlib.sha256(goal_meta(t).read_bytes()).hexdigest() == before
    stored = t.timeline.info(today=DAY)["scenario_goals"][0]
    assert stored["id"] == gid and stored["inputs"]["a"] == BASE and stored["inputs"]["b"]["hours_per_week"] == "7"
    assert t.timeline.run_scenario(gid, {})["message"] == NO_ASSUMPTIONS
    assert t.timeline.run_scenario("g-unbekannt", BASE)["message"] == "Dieses offene Ziel gibt es hier nicht."
    assert t.timeline.apply({"action": "scenario_forget", "id": gid})["message"] == "Annahmen vergessen."
    assert t.timeline.info(today=DAY)["scenario_goals"][0]["inputs"] == {}
    t.timeline.run_scenario(gid, BASE, today=DAY)
    assert t.timeline.apply({"action": "scenarios", "on": False})["ok"] is True
    assert t.timeline.run_scenario(gid, BASE)["message"] == "Szenarien sind aus."
    assert t.timeline.info(today=DAY)["scenario_goals"] == []
    meta = json.loads((t.vault / "Zeitleiste" / "meta.json").read_text(encoding="utf-8"))
    assert meta["scenario_inputs"] == {}                   # ausschalten vergisst die Annahmen
    t.timeline.apply({"action": "scenarios", "on": True})
    t.ctx["context"] = "work"
    assert t.timeline.run_scenario(gid, BASE)["message"] == WORK_REPLY
    assert hashlib.sha256(goal_meta(t).read_bytes()).hexdigest() == before


# --- Robustheit und Schalter ----------------------------------------------
def test_hook_errors_never_block_saving(tmp_path):
    t = make(tmp_path)
    release(t)

    def broken(*args, **kwargs):
        raise RuntimeError("kaputt")
    for service in (t.goals, t.decisions, t.learning):
        service.version_hook = broken
    assert t.goals.create_goal("Halbmarathon laufen")["ok"] is True
    assert t.decisions.create("Soll ich umziehen?")["chat"]
    assert t.learning.create("Spanisch", today=DAY)["ok"] is True
    assert t.timeline.record("ziel", {"id": "../böse", "title": "x"}) is False
    assert t.timeline.record("unbekannt", {"id": "a"}) is False
    assert t.timeline.record("ziel", "kein dict") is False


def test_switches(tmp_path):
    for name in "abc":
        (tmp_path / name).mkdir()
    off =make(tmp_path / "a", settings={"personal_timeline": {"enabled": False}})
    assert off.timeline.info()["blocked"] == OFF_REPLY
    assert off.timeline.handle_command({"action": "show"})["chat"] == OFF_REPLY
    no_versions = make(tmp_path / "b", settings={"personal_timeline": {"versions_enabled": False}})
    release(no_versions)
    new_goal(no_versions)
    assert not (no_versions.vault / "Zeitleiste" / ".versionen").exists()
    assert no_versions.timeline.info(today=DAY)["versions"] == []
    assert "Ziel angelegt" in labels(no_versions)
    no_scenarios = make(tmp_path / "c", settings={"personal_timeline": {"scenarios_enabled": False}})
    release(no_scenarios)
    goal = new_goal(no_scenarios)
    assert no_scenarios.timeline.run_scenario(goal["id"], BASE)["message"] == "Szenarien sind aus."


def test_no_vault():
    memory = SimpleNamespace(vault_path=None, area="", areas=[])
    timeline = PersonalTimeline({}, memory)
    assert timeline.info()["blocked"] == "Ohne Vault gibt es keine Zeitleiste."
    assert timeline.record("ziel", {"id": "a", "title": "x"}) is False


def test_data_overview_lists_timeline(tmp_path):
    from backend.services.data_overview import stores
    labels_ = [s["label"] for s in stores(vault=tmp_path, project_root=tmp_path, code_index=None, folders=0,
                                          secrets=0, plaintext=0)]
    assert "Zeitleiste und Versionen" in labels_


# --- Orchestrator und WebSocket -------------------------------------------
def test_orchestrator_handler(tmp_path):
    orchestrator = Orchestrator.__new__(Orchestrator)
    orchestrator.timeline = None
    assert "nicht eingerichtet" in orchestrator.handle_timeline("Zeig mir meine Zeitleiste")["chat"]
    t = make(tmp_path)
    orchestrator.timeline = t.timeline
    assert orchestrator.handle_timeline("Zeig mir meine Zeitleiste")["chat"].startswith(NO_SOURCE_NOTE)
    t.timeline.handle_command = lambda command, today=None: 1 / 0
    assert "schiefgegangen" in orchestrator.handle_timeline("Zeig mir meine Zeitleiste")["chat"]


def test_ws_get_update_compare_scenario(tmp_path):
    from backend.tests.test_backup import ask
    from backend.tests.test_main import make_core

    core = make_core()
    t = make(tmp_path)
    core.timeline = t.timeline
    info = ask(core, {"type": "timeline_get"})[-1]
    assert info["type"] == "timeline_info" and info["blocked"] == "" and info["note"] == NO_SOURCE_NOTE
    saved = ask(core, {"type": "timeline_update", "action": "sources", "sources": {"goals": True}})[-1]
    assert saved["type"] == "timeline_saved" and saved["ok"] is True and saved["sources"]["goals"] is True
    goal = new_goal(t)
    t.goals.update_goal(SLUG, {"assumptions": ["Drei Läufe pro Woche"]})
    compared = ask(core, {"type": "timeline_compare", "key": f"ziel-{goal['id']}"})[-1]
    assert compared["type"] == "timeline_compared" and compared["ok"] is True and compared["changes"]
    bad = ask(core, {"type": "timeline_update", "action": "erfunden"})[-1]
    assert bad["ok"] is False and bad["message"] == "Unbekannte Aktion."
    result = ask(core, {"type": "timeline_scenario", "id": goal["id"], "a": BASE})[-1]
    assert result["type"] == "timeline_scenario_result" and result["ok"] is True and result["b"] is None
