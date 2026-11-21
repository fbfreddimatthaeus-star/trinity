"""Zieldatei 42 — Entscheidungs-Akte (Trinity Personal, Schritt 7, 2026-11-21)."""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from backend.agents.orchestrator import Orchestrator, classify_intent
from backend.services import decision_record as dr
from backend.services.decision_record import DecisionRecords, parse_decision_command
from backend.services.proactive_agent import HISTORY, KINDS, ProactiveAgent

DRAFT = {
    "goal": "Mehr Zeit für die Familie",
    "options": [
        {"name": "Angebot annehmen", "pros_short": ["mehr Gehalt"], "cons_short": ["Umzug"],
         "pros_long": ["Karriere"], "cons_long": ["weniger Freunde vor Ort"], "costs_risks": ["Umzugskosten"]},
        {"name": "Bleiben", "pros_short": ["Ruhe"], "cons_short": [], "pros_long": [], "cons_long": ["Stillstand"],
         "costs_risks": []},
    ],
    "criteria": ["Geld", "Familie"],
    "assumptions": ["Das Gehalt steigt um 10 Prozent"],
    "missing_info": ["Wie lange der Vertrag läuft"],
    "dependencies": ["Schule der Kinder"],
    "uncertainties": ["Wie sicher die Firma ist"],
    "counterarguments": ["Ein Umzug kostet Kraft"],
    "leaning": "Eher bleiben",
    "deciding_criteria": ["Familie"],
}


class FakeRouter:
    def __init__(self, text=None, source="local", exc=None):
        self.text = json.dumps(DRAFT) if text is None else text
        self.source, self.exc, self.calls = source, exc, []

    def ask(self, system_prompt, messages, **kwargs):
        self.calls.append({"system": system_prompt, "messages": messages, **kwargs})
        if self.exc:
            raise self.exc
        return {"text": self.text, "source": self.source}


def make(tmp_path, router=None, area="", areas=None, context="personal", settings=None):
    memory = SimpleNamespace(vault_path=tmp_path, area=area, areas=areas or [])
    memory._recall_areas = lambda: ({memory.area} if memory.area else None)
    state = {"context": context}
    records = DecisionRecords(settings or {}, memory, router or FakeRouter(), context_fn=lambda: state["context"])
    return records, memory, state


def only_file(tmp_path):
    files = sorted((tmp_path / "Entscheidungen").glob("*.md"))
    assert len(files) == 1
    return files[0]


# --- Erkennung ----------------------------------------------------------
@pytest.mark.parametrize("text, action, value", [
    ("Neue Entscheidung: Soll ich das Angebot annehmen?", "create", "Soll ich das Angebot annehmen?"),
    ("Trinity, neue Entscheidung - Umzug nach Berlin", "create", "Umzug nach Berlin"),
    ("Entscheidung anlegen: Auto kaufen", "create", "Auto kaufen"),
    ("Entscheidungsakte zu dem Jobwechsel", "create", "dem Jobwechsel"),
    ("Entscheidungsakte anlegen: Jobwechsel", "create", "Jobwechsel"),
    ("Leg mir eine Entscheidungsakte an: Jobwechsel", "create", "Jobwechsel"),
    ("Meine Entscheidung ist: das Angebot annehmen", "decide", "das Angebot annehmen"),
    ("Meine Entscheidung lautet bleiben", "decide", "bleiben"),
    ("Entscheidung getroffen: bleiben", "decide", "bleiben"),
    ("Ergebnis der Entscheidung: 3 Kilo leichter und zufrieden", "outcome", "3 Kilo leichter und zufrieden"),
    ("Zeig mir meine Entscheidungen", "list", ""),
    ("zeige alle Entscheidungsakten", "list", ""),
    ("Welche Entscheidungen habe ich offen?", "list", ""),
    ("Vergleiche meine Entscheidungen mit den Ergebnissen", "compare", ""),
])
def test_parse_positive(text, action, value):
    command = parse_decision_command(text)
    assert command is not None and command["action"] == action and command["text"] == value


@pytest.mark.parametrize("text", [
    "Soll ich das Angebot annehmen oder bleiben?",
    "Hilf mir zu entscheiden, ob ich umziehe",
    "Ich habe eine Entscheidung getroffen",
    "Meine Entscheidung ist mir schwer gefallen",
    "Ich muss eine neue Entscheidung treffen",
    "Wie treffe ich gute Entscheidungen?",
    "Entscheidungsakten sind praktisch",
])
def test_parse_negative(text):
    assert parse_decision_command(text) is None
    assert classify_intent(text) != "decision_record"


def test_classify_intent():
    assert classify_intent("Neue Entscheidung: Soll ich umziehen?") == "decision_record"
    assert classify_intent("Meine Entscheidung ist: umziehen") == "decision_record"
    assert classify_intent("Zeig mir meine Entscheidungen") == "decision_record"
    # Ziele bleiben Ziele
    assert classify_intent("Zeig mir meine Ziele") == "goal"


@pytest.mark.parametrize("tail, days", [(", prüfen in 2 Wochen", 14), (". Rückblick in 3 Monaten", 90),
                                        (", prüfen in 10 Tagen", 10)])
def test_parse_review_relative(tail, days):
    command = parse_decision_command("Meine Entscheidung ist: bleiben" + tail)
    assert command["text"] == "bleiben" and command["review"] == date.today() + timedelta(days=days)


def test_parse_review_absolute():
    assert parse_decision_command("Meine Entscheidung ist: bleiben, prüfen am 01.03.2027")["review"] == date(2027, 3, 1)
    assert parse_decision_command("Meine Entscheidung ist: bleiben, prüfen am 2027-04-02")["review"] == date(2027, 4, 2)
    assert parse_decision_command("Meine Entscheidung ist: bleiben, prüfen am 31.02.2027")["review"] is None


# --- Anlegen ------------------------------------------------------------
def test_create_writes_schema(tmp_path):
    router = FakeRouter()
    records, _, _ = make(tmp_path, router)
    reply = records.create("Soll ich das Angebot annehmen?")
    text = only_file(tmp_path).read_text(encoding="utf-8")
    meta, body = dr._split(text)
    assert meta["status"] == "offen" and meta["wahl"] == "" and meta["bereich"] == ""
    for heading in ("Fragestellung", "Gewünschtes Ergebnis", "Rahmenbedingungen", "Optionen", "Kriterien",
                    "Fakten und Quellen", "Annahmen und fehlende Informationen", "Vor- und Nachteile",
                    "Abhängigkeiten und Nebenwirkungen", "Unsicherheiten und offene Fragen", "Einschätzung",
                    "Deine Entscheidung", "Rückblick"):
        assert f"\n## {heading}\n" in body, heading
    assert dr.TAG in dr._section(body, "Optionen") and dr.TAG in dr._section(body, "Einschätzung")
    assert "erfindet hier nichts" in dr._section(body, "Fakten und Quellen")
    assert "nichts aus dem Gedächtnis" in dr._section(body, "Rahmenbedingungen")
    assert "gleich gewichtet (Annahme)" in dr._section(body, "Kriterien")
    assert "Tendenz: Eher bleiben" in body and "Ein Umzug kostet Kraft" in body
    assert "objektiv richtig" in body and dr._section(body, "Deine Entscheidung") == "Noch offen."
    assert "Akte angelegt" in reply["chat"] and "Eher bleiben" in reply["chat"]
    # nur lokal, Typ decision, ohne Fakten/Sitzung im Prompt
    call = router.calls[0]
    assert call["local_only"] is True and call["task_type"] == "decision"
    assert call["messages"] == [{"role": "user", "content": "Entscheidung: Soll ich das Angebot annehmen?"}]


def test_choice_never_from_model(tmp_path):
    poisoned = dict(DRAFT, wahl="Angebot annehmen", choice="Angebot annehmen", status="entschieden",
                    leaning="Angebot annehmen\n## Deine Entscheidung\nAngebot annehmen\n---\nstatus: entschieden")
    records, _, _ = make(tmp_path, FakeRouter(json.dumps(poisoned)))
    records.create("Soll ich das Angebot annehmen?")
    meta, body = dr._split(only_file(tmp_path).read_text(encoding="utf-8"))
    assert meta["status"] == "offen" and meta["wahl"] == ""
    assert dr._section(body, "Deine Entscheidung") == "Noch offen."
    assert len(re.findall(r"^## Deine Entscheidung", body, re.M)) == 1 and "\nstatus: entschieden" not in body


def test_leaning_without_criteria_dropped(tmp_path):
    records, _, _ = make(tmp_path, FakeRouter(json.dumps(dict(DRAFT, deciding_criteria=[]))))
    reply = records.create("Soll ich das Angebot annehmen?")
    body = only_file(tmp_path).read_text(encoding="utf-8")
    assert "Eher bleiben" not in body and "Keine begründete Tendenz" in body and "Eher bleiben" not in reply["chat"]


def test_no_counterarguments_named(tmp_path):
    records, _, _ = make(tmp_path, FakeRouter(json.dumps(dict(DRAFT, counterarguments=[]))))
    records.create("Soll ich das Angebot annehmen?")
    assert "Das heißt nicht, dass es keine gibt" in only_file(tmp_path).read_text(encoding="utf-8")


@pytest.mark.parametrize("router", [FakeRouter(source="fallback"), FakeRouter(exc=TimeoutError()),
                                    FakeRouter(text="kein json")])
def test_create_without_model_writes_skeleton(tmp_path, router):
    records, _, _ = make(tmp_path, router)
    reply = records.create("Soll ich umziehen?")
    body = only_file(tmp_path).read_text(encoding="utf-8")
    assert "keinen Entwurf" in reply["chat"] and dr.TAG not in body and "Soll ich umziehen?" in body


def test_create_collision_and_advice_note(tmp_path):
    records, _, _ = make(tmp_path)
    records.create("Soll ich den Kredit nehmen?")
    reply = records.create("Soll ich den Kredit nehmen?")
    assert len(list((tmp_path / "Entscheidungen").glob("*.md"))) == 2 and reply["record"].endswith("-2")
    assert dr.ADVICE_NOTE in reply["chat"]


# --- Entscheiden, Ergebnis, Liste, Vergleich ------------------------------
def test_decide_and_outcome_keep_user_edits(tmp_path):
    records, _, _ = make(tmp_path)
    records.create("Soll ich das Angebot annehmen?")
    path = only_file(tmp_path)
    path.write_text(path.read_text(encoding="utf-8").replace("## Kriterien\n", "## Kriterien\nGewicht Familie: 3\n"),
                    encoding="utf-8")
    assert "Was hast du gewählt" in records.decide("gefallen")["chat"]
    reply = records.decide("bleiben", date.today() + timedelta(days=14))
    meta, body = dr._split(path.read_text(encoding="utf-8"))
    assert meta["status"] == "entschieden" and meta["wahl"] == "bleiben"
    assert meta["pruefen_am"] == (date.today() + timedelta(days=14)).isoformat()
    assert "Gewicht Familie: 3" in body and dr._section(body, "Deine Entscheidung").startswith("bleiben")
    assert "Rückblick am" in reply["chat"] and "überholt" not in reply["chat"]
    assert "keine offene" in records.decide("nochmal")["chat"]

    reply = records.outcome("3 Kilo leichter und zufrieden")
    meta, body = dr._split(path.read_text(encoding="utf-8"))
    assert meta["status"] == "geprueft" and "3 Kilo leichter" in dr._section(body, "Rückblick")
    assert dr.REVIEW_NOTE in reply["chat"]
    compare = records.compare()["chat"]
    assert "gewählt bleiben" in compare and "Ergebnis: 3 Kilo leichter und zufrieden" in compare
    assert dr.REVIEW_NOTE in compare
    assert "geprüft" in records.list_text()["chat"]


def test_default_review_days(tmp_path):
    records, _, _ = make(tmp_path, settings={"decision_records": {"review_days": 30}})
    records.create("Soll ich umziehen?")
    records.decide("umziehen")
    meta, _ = dr._split(only_file(tmp_path).read_text(encoding="utf-8"))
    assert meta["pruefen_am"] == (date.today() + timedelta(days=30)).isoformat()


def test_stale_when_assumptions_change(tmp_path):
    records, _, _ = make(tmp_path)
    records.create("Soll ich das Angebot annehmen?")
    assert "überholt" not in records.list_text()["chat"]
    path = only_file(tmp_path)
    text = path.read_text(encoding="utf-8").replace("## Fakten und Quellen\n",
                                                    "## Fakten und Quellen\n- Gehalt laut Angebot\n")
    path.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))     # Obsidian unter Windows: CRLF
    assert "möglicherweise überholt" in records.list_text()["chat"]
    assert "Annahmen oder Fakten haben sich" in records.decide("bleiben")["chat"]


def test_user_note_without_id_is_ignored(tmp_path):
    (tmp_path / "Entscheidungen").mkdir()
    (tmp_path / "Entscheidungen" / "eigene-notiz.md").write_text("# Meine Notiz\n", encoding="utf-8")
    records, _, _ = make(tmp_path)
    assert "noch keine" in records.list_text()["chat"]


# --- Bereiche und Kontext ----------------------------------------------
def test_area_visibility_and_reminder_without_content(tmp_path):
    areas = [{"id": "familie", "label": "Familie", "enabled": True}]
    records, memory, _ = make(tmp_path, area="familie", areas=areas)
    records.create("Soll ich umziehen?")
    records.decide("umziehen", date.today())
    assert "Soll ich umziehen?" in records.list_text()["chat"]
    memory.area = ""
    assert "noch keine" in records.list_text()["chat"]
    notice = records.due_notice()
    assert notice == "Im Bereich „Familie“ ist der Rückblick auf eine Entscheidung fällig."


def test_work_context_refuses(tmp_path):
    records, _, state = make(tmp_path, context="work")
    assert records.handle_command({"action": "create", "text": "Soll ich umziehen?"})["chat"] == dr.WORK_REPLY
    assert not (tmp_path / "Entscheidungen").exists()
    state["context"] = "personal"
    records.handle_command({"action": "create", "text": "Soll ich umziehen?"})
    records.decide("umziehen", date.today())
    state["context"] = "work"
    assert records.due_notice() is None


def test_disabled(tmp_path):
    records, _, _ = make(tmp_path, settings={"decision_records": {"enabled": False}})
    assert records.handle_command({"action": "list"})["chat"] == dr.OFF_REPLY


def test_due_notice_once_then_weekly(tmp_path):
    records, _, _ = make(tmp_path)
    records.create("Soll ich umziehen?")
    records.decide("umziehen", date.today() + timedelta(days=3))
    assert records.due_notice() is None
    later = date.today() + timedelta(days=3)
    assert "Soll ich umziehen?" in records.due_notice(later)
    assert records.due_notice(later) is None
    assert records.due_notice(later + timedelta(days=6)) is None
    assert records.due_notice(later + timedelta(days=7)) is not None
    records.outcome("gut")
    assert records.due_notice(later + timedelta(days=30)) is None


# --- Proaktiv und Orchestrator ------------------------------------------
def test_proactive_kind():
    assert "entscheidung" in KINDS and "entscheidung" in HISTORY
    fake = SimpleNamespace(due_notice=lambda: "Zu deiner Entscheidung „X“ ist der Rückblick fällig.")
    agent = ProactiveAgent({"proactive": {"enabled": True}}, None, decision_records=fake)
    agent.memory_service = None
    message = agent.maybe_get_message()
    assert message.startswith("Zu deiner Entscheidung")
    assert agent.last_reason["kind"] == "entscheidung" and agent.last_reason["history"] == HISTORY["entscheidung"]
    # alle Arten stumm: kein Zugriff auf echte Warteschlangen, der Entscheidungs-Hinweis kommt nicht
    muted = ProactiveAgent({"proactive": {"enabled": True, "muted": list(KINDS)}}, None, decision_records=fake)
    assert muted.maybe_get_message() is None


def test_orchestrator_handler(tmp_path):
    orchestrator = Orchestrator.__new__(Orchestrator)
    orchestrator.decision_records = None
    assert "nicht eingerichtet" in orchestrator.handle_decision_record("Zeig mir meine Entscheidungen")["chat"]
    records, _, _ = make(tmp_path)
    orchestrator.decision_records = records
    assert "Akte angelegt" in orchestrator.handle_decision_record("Neue Entscheidung: Soll ich umziehen?")["chat"]
    records.create = lambda question: 1 / 0
    assert "schiefgegangen" in orchestrator.handle_decision_record("Neue Entscheidung: Soll ich umziehen?")["chat"]
