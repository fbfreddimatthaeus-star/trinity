"""Zieldatei 41 — Lernen für den Nutzer (Trinity Personal, Schritt 10, 2026-11-22). Prüft auch 45.5."""
from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from backend.agents.orchestrator import Orchestrator, classify_intent
from backend.services import personal_learning as pl
from backend.services.decisions import LearningProposal
from backend.services.personal_learning import PersonalLearning, grade_card, parse_learning_command, progress

DAY = date(2026, 11, 22)
PLAN = {"steps": ["Vokabeln zu Essen und Trinken", "Zehn Sätze im Restaurant üben"], "cards": []}
CARDS = {"steps": [], "cards": [{"front": "Wie heißt Wasser?", "back": "agua"},
                                {"front": "Wie heißt Brot?", "back": "pan"},
                                {"front": "Leer", "back": ""}]}


class FakeRouter:
    def __init__(self, payload=None, source="local", exc=None):
        self.text = json.dumps(PLAN if payload is None else payload)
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
    learning = PersonalLearning(settings or {}, memory, router or FakeRouter(), context_fn=lambda: state["context"])
    return learning, memory, state


def created(learning, title="Spanisch für den Urlaub"):
    result = learning.create(title, today=DAY)
    assert result["ok"] is True, result
    return result["id"]


def goal_of(learning, goal_id):
    return next(g for g in learning.goals() if g["id"] == goal_id)


def card_added(learning, goal_id, front="Wie heißt Hallo?", back="hola", source=""):
    assert learning.apply({"action": "card_add", "id": goal_id, "front": front, "back": back, "source": source},
                          today=DAY)["ok"] is True
    return goal_of(learning, goal_id)["cards"][-1]["id"]


# --- Erkennung ----------------------------------------------------------
@pytest.mark.parametrize("text, action, value", [
    ("Neues Lernziel: Spanisch für den Urlaub", "create", "Spanisch für den Urlaub"),
    ("Trinity, neues Lernziel - Gitarre spielen", "create", "Gitarre spielen"),
    ("Lernziel anlegen: Statistik", "create", "Statistik"),
    ("Leg mir ein neues Lernziel an: Excel", "create", "Excel"),
    ("Was soll ich heute wiederholen?", "due", ""),
    ("Welche Karten sind heute fällig?", "due", ""),
    ("wie viele Lernkarten sind faellig", "due", ""),
    ("Zeig mir meine fälligen Karten", "due", ""),
    ("Zeig mir meine Lernziele", "list", ""),
    ("Welche Lernziele habe ich?", "list", ""),
    ("Wie weit bin ich mit meinen Lernzielen?", "list", ""),
])
def test_parse_positive(text, action, value):
    command = parse_learning_command(text)
    assert command == {"action": action, "text": value}
    assert classify_intent(text) == "learning"


@pytest.mark.parametrize("text, intent", [
    ("Lerne Python in 2 Stunden", "learn"),
    ("Wie ist dein Lernfortschritt?", "learn"),
    ("Neues Ziel: Marathon laufen", "goal"),
])
def test_other_intents_unchanged(text, intent):
    assert parse_learning_command(text) is None
    assert classify_intent(text) == intent


@pytest.mark.parametrize("text", ["Lernziele sind wichtig", "Ich habe ein Lernziel", "Neues Lernziel:", "x" * 500])
def test_parse_negative(text):
    assert parse_learning_command(text) is None


# --- Ablage, Profil, Bereich ----------------------------------------------
def test_create_writes_meta_and_note_without_level(tmp_path):
    learning, _, _ = make(tmp_path)
    goal_id = created(learning)
    assert goal_id == "spanisch-fur-den-urlaub" or goal_id.startswith("spanisch")
    folder = tmp_path / "Lernen" / goal_id
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    assert meta["profile"] == {"topics": [], "known": [], "forms": [], "questions": [], "time": ""}
    # 41.2: keine Einschätzung über die Person im Speicher
    flat = json.dumps(meta).casefold()
    for word in ("niveau", "level", "begabung", "talent", "eignung", "score"):
        assert word not in flat
    note = (folder / "lernziel.md").read_text(encoding="utf-8")
    assert "keine Bewertung deines Könnens" in note and "Fortschritt: noch kein Beleg." in note
    assert learning.create("Spanisch für den Urlaub", today=DAY)["id"] == goal_id + "-2"


def test_profile_only_from_user_lines(tmp_path):
    learning, _, _ = make(tmp_path)
    goal_id = created(learning)
    reply = learning.apply({"action": "profile", "id": goal_id, "topics": "Essen\n\n# Zahlen\n", "known": ["Hallo"],
                            "forms": 5, "time": "2 Stunden pro Woche"}, today=DAY)
    assert reply["ok"] is True
    profile = goal_of(learning, goal_id)["profile"]
    assert profile == {"topics": ["Essen", "Zahlen"], "known": ["Hallo"], "forms": [], "questions": [],
                       "time": "2 Stunden pro Woche"}


def test_area_visibility_and_work_context(tmp_path):
    learning, memory, state = make(tmp_path, area="gesundheit", areas=[{"id": "gesundheit", "label": "Gesundheit",
                                                                        "enabled": True}])
    goal_id = created(learning)
    assert "Bereich: Gesundheit" in (tmp_path / "Lernen" / goal_id / "lernziel.md").read_text(encoding="utf-8")
    memory.area = "finanzen"
    assert learning.goals() == [] and learning.apply({"action": "profile", "id": goal_id}, today=DAY)["ok"] is False
    memory.area = ""
    assert learning.goals() == []          # ohne Bereich sieht man nur allgemeine Lernziele
    memory.area = "gesundheit"
    state["context"] = "work"
    assert learning.create("Excel", today=DAY)["message"] == pl.WORK_REPLY
    assert learning.info(today=DAY)["blocked"] == pl.WORK_REPLY and learning.info(today=DAY)["goals"] == []
    assert learning.handle_command({"action": "list"}, today=DAY)["chat"] == pl.WORK_REPLY


def test_disabled_and_no_vault(tmp_path):
    learning, memory, _ = make(tmp_path, settings={"personal_learning": {"enabled": False}})
    assert learning.create("Excel", today=DAY)["message"] == pl.OFF_REPLY
    learning, memory, _ = make(tmp_path)
    memory.vault_path = None
    assert learning.create("Excel", today=DAY)["message"] == pl.NO_VAULT_REPLY
    assert not (tmp_path / "Lernen").exists()


def test_bad_ids_and_payloads(tmp_path):
    learning, _, _ = make(tmp_path)
    goal_id = created(learning)
    for data in ({"action": "profile", "id": "../Fakten"}, {"action": "profile", "id": None},
                 {"action": "grade", "id": goal_id, "item": "k1", "grade": "super"},
                 {"action": "card_add", "id": goal_id, "front": "nur vorne"},
                 {"action": "step_toggle", "id": goal_id, "item": "../s1"}, {"action": "rm", "id": goal_id}, "x"):
        assert learning.apply(data, today=DAY)["ok"] is False, data


# --- Wiederholung in Abständen ----------------------------------------------
def test_new_card_due_today_and_leitner_intervals(tmp_path):
    learning, _, _ = make(tmp_path)
    goal_id = created(learning)
    card_id = card_added(learning, goal_id)
    card = goal_of(learning, goal_id)["cards"][0]
    assert card["box"] == 1 and card["due"] == DAY.isoformat() and pl.is_due(card, DAY)
    reply = learning.apply({"action": "grade", "id": goal_id, "item": card_id, "grade": "gewusst"}, today=DAY)
    assert reply["ok"] is True and "Wieder fällig am 24.11.2026" in reply["message"]
    card = goal_of(learning, goal_id)["cards"][0]
    assert card["box"] == 2 and card["reviews"] == [{"day": DAY.isoformat(), "grade": "gewusst"}]
    assert not pl.is_due(card, DAY) and pl.is_due(card, DAY + timedelta(days=2))


@pytest.mark.parametrize("box, grade, new_box, days", [
    (1, "gewusst", 2, 2), (5, "gewusst", 6, 32), (6, "gewusst", 6, 32),
    (3, "teilweise", 3, 4), (5, "nicht", 1, 1), (1, "nicht", 1, 1),
])
def test_grade_card(box, grade, new_box, days):
    card = grade_card({"box": box, "due": DAY.isoformat()}, grade, DAY)
    assert card["box"] == new_box and card["due"] == (DAY + timedelta(days=days)).isoformat()


def test_overdue_card_is_only_due_without_judgement(tmp_path):
    """41.3: verpasste Termine sind kein Zeichen fehlender Motivation — kein wertender Satz, nirgends."""
    learning, _, _ = make(tmp_path)
    goal_id = created(learning)
    card_added(learning, goal_id)
    later = DAY + timedelta(days=40)
    texts = [learning.handle_command({"action": "due"}, today=later)["chat"],
             learning.handle_command({"action": "list"}, today=later)["chat"],
             json.dumps(learning.info(today=later), ensure_ascii=False),
             (tmp_path / "Lernen" / goal_id / "lernziel.md").read_text(encoding="utf-8")]
    assert "Heute fällig: 1 Karten" in texts[0]
    for text in texts:
        low = text.casefold()
        for word in ("verpasst", "versäumt", "faul", "motivation", "schon wieder", "leider", "zu spät", "rückstand",
                     "hättest", "schlecht"):
            assert word not in low, (word, text)


# --- 45.5: Fortschritt nur mit Beleg ------------------------------------------
def test_progress_without_evidence_says_so(tmp_path):
    learning, _, _ = make(tmp_path)
    goal_id = created(learning)
    card_added(learning, goal_id)
    learning.apply({"action": "step_add", "id": goal_id, "text": "Zahlen bis 100"}, today=DAY)
    goal = goal_of(learning, goal_id)
    assert progress(goal, DAY)["text"] == "Fortschritt: noch kein Beleg."
    assert "noch kein Beleg" in learning.handle_command({"action": "list"}, today=DAY)["chat"]


def test_progress_only_from_dated_self_grades_and_user_ticks(tmp_path):
    learning, _, _ = make(tmp_path)
    goal_id = created(learning)
    first = card_added(learning, goal_id)
    card_added(learning, goal_id, front="Wie heißt Danke?", back="gracias")
    learning.apply({"action": "step_add", "id": goal_id, "text": "Zahlen bis 100"}, today=DAY)
    learning.apply({"action": "step_add", "id": goal_id, "text": "Ein Lied hören"}, today=DAY)
    learning.apply({"action": "grade", "id": goal_id, "item": first, "grade": "teilweise"}, today=DAY)
    step = goal_of(learning, goal_id)["plan"][0]["id"]
    assert learning.apply({"action": "step_toggle", "id": goal_id, "item": step, "done": True}, today=DAY)["ok"]
    text = progress(goal_of(learning, goal_id), DAY)["text"]
    assert "22.11.2026" in text and "1 teilweise" in text and "1 von 2 Karten abgefragt" in text
    assert "(Selbsteinschätzung)" in text and "Plan: 1 von 2 Schritten von dir abgehakt." in text
    plan = goal_of(learning, goal_id)["plan"]
    assert plan[0]["done"] is True and plan[0]["done_on"] == DAY.isoformat() and plan[1]["done"] is False


def test_nothing_done_without_user_tick(tmp_path):
    """45.5: Kein Schritt gilt als erledigt, auch kein übernommener Vorschlag und kein gut bewerteter Selbsttest."""
    router = FakeRouter(PLAN)
    learning, _, _ = make(tmp_path, router=router)
    goal_id = created(learning)
    assert learning.propose(goal_id, "plan", today=DAY)["ok"] is True
    for proposal in list(goal_of(learning, goal_id)["proposals"]):
        learning.apply({"action": "accept", "id": goal_id, "item": proposal["id"]}, today=DAY)
    card_id = card_added(learning, goal_id)
    learning.apply({"action": "grade", "id": goal_id, "item": card_id, "grade": "gewusst"}, today=DAY)
    goal = goal_of(learning, goal_id)
    assert [s["done"] for s in goal["plan"]] == [False, False] and progress(goal, DAY)["steps_done"] == 0
    assert "abgehakt" not in progress(goal, DAY)["text"]


# --- Vorschläge (nur auf Wunsch, unbestätigt) ---------------------------------
def test_proposal_prompt_rules_and_profile(tmp_path):
    router = FakeRouter(PLAN)
    learning, _, _ = make(tmp_path, router=router)
    goal_id = created(learning, "Führerschein Theorieprüfung")
    learning.apply({"action": "profile", "id": goal_id, "topics": "Vorfahrt", "time": "30 Minuten am Tag"}, today=DAY)
    assert learning.propose(goal_id, "plan", today=DAY)["ok"] is True
    call = router.calls[0]
    assert call["local_only"] is True and call["task_type"] == "chat"
    assert call["response_format"] == LearningProposal.llm_json_schema()
    assert "Erfinde keine Prüfungsanforderungen" in call["system"] and "offiziellen Prüfungsordnung" in call["system"]
    assert "Beurteile die Person nicht" in call["system"]
    user = call["messages"][0]["content"]
    assert "Lernziel: Führerschein Theorieprüfung" in user and "Vorfahrt" in user and "30 Minuten am Tag" in user
    proposals = goal_of(learning, goal_id)["proposals"]
    assert [p["text"] for p in proposals] == PLAN["steps"] and all(p["kind"] == "step" for p in proposals)
    assert goal_of(learning, goal_id)["plan"] == []       # nichts übernommen, bis der Nutzer es tut


def test_junior_mode_rules_in_prompt(tmp_path):
    router = FakeRouter(PLAN)
    learning, _, _ = make(tmp_path, router=router, settings={"junior": {"enabled": True}})
    goal_id = created(learning)
    learning.propose(goal_id, "plan", today=DAY)
    from backend.services import junior
    block = junior.prompt_block({"junior": {"enabled": True}})
    assert block and router.calls[0]["system"].startswith(block)


def test_card_proposals_skip_duplicates_and_empty(tmp_path):
    router = FakeRouter(CARDS)
    learning, _, _ = make(tmp_path, router=router)
    goal_id = created(learning)
    card_added(learning, goal_id, front="Wie heißt Wasser?", back="agua")
    assert learning.propose(goal_id, "cards", today=DAY)["ok"] is True
    proposals = goal_of(learning, goal_id)["proposals"]
    assert [p["front"] for p in proposals] == ["Wie heißt Brot?"]
    assert "Wie heißt Wasser?" in router.calls[0]["messages"][0]["content"]
    assert learning.propose(goal_id, "cards", today=DAY)["ok"] is False      # zweimal derselbe Vorschlag
    accepted = learning.apply({"action": "accept", "id": goal_id, "item": proposals[0]["id"]}, today=DAY)
    assert accepted["ok"] is True and "prüf" in accepted["message"]
    card = goal_of(learning, goal_id)["cards"][-1]
    assert card["origin"] == "vorschlag" and card["source"] == pl.NO_SOURCE and card["box"] == 1


def test_reject_and_label(tmp_path):
    learning, _, _ = make(tmp_path)
    goal_id = created(learning)
    reply = learning.propose(goal_id, "plan", today=DAY)
    assert pl.PROPOSAL_LABEL in reply["message"]
    assert pl.PROPOSAL_LABEL in (tmp_path / "Lernen" / goal_id / "lernziel.md").read_text(encoding="utf-8")
    first = goal_of(learning, goal_id)["proposals"][0]["id"]
    assert learning.apply({"action": "reject", "id": goal_id, "item": first}, today=DAY)["ok"] is True
    goal = goal_of(learning, goal_id)
    assert len(goal["proposals"]) == 1 and goal["plan"] == []


@pytest.mark.parametrize("router", [FakeRouter(source="fallback"), FakeRouter(exc=RuntimeError("weg")),
                                    FakeRouter(payload={"steps": [], "cards": []}), None])
def test_proposal_failures(tmp_path, router):
    learning, _, _ = make(tmp_path, router=router)
    if router is None:
        learning.router = None
    goal_id = created(learning)
    assert learning.propose(goal_id, "plan", today=DAY)["ok"] is False
    assert learning.propose(goal_id, "bewertung", today=DAY)["ok"] is False
    assert goal_of(learning, goal_id)["proposals"] == []


def test_schema_has_no_assessment_field():
    schema = LearningProposal.llm_json_schema()
    assert set(schema["properties"]) == {"steps", "cards"}
    parsed = LearningProposal.model_validate({"steps": None, "cards": [{"front": "a", "back": None}, "x"],
                                              "level": "Anfänger"})
    assert parsed.steps == [] and parsed.cards == [] and not hasattr(parsed, "level")


# --- Löschen, Chat ---------------------------------------------------------
def test_delete_moves_to_trash(tmp_path):
    learning, _, _ = make(tmp_path)
    goal_id = created(learning)
    card_id = card_added(learning, goal_id)
    assert learning.apply({"action": "card_delete", "id": goal_id, "item": card_id}, today=DAY)["ok"] is True
    reply = learning.apply({"action": "delete", "id": goal_id}, today=DAY)
    assert reply["ok"] is True and "Papierkorb" in reply["message"]
    assert not (tmp_path / "Lernen" / goal_id).exists() and learning.goals() == []
    trashed = list((tmp_path / "Lernen" / ".trash").iterdir())
    assert len(trashed) == 1 and trashed[0].name.startswith(goal_id) and (trashed[0] / "meta.json").exists()


def test_chat_commands(tmp_path):
    learning, _, _ = make(tmp_path)
    assert "noch kein Lernziel" in learning.handle_command({"action": "list"}, today=DAY)["chat"]
    reply = learning.handle_command({"action": "create", "text": "Gitarre"}, today=DAY)
    assert "„Gitarre“ angelegt" in reply["chat"] and "Panel „Lernen“" in reply["chat"]
    assert learning.handle_command({"action": "due"}, today=DAY)["chat"] == "Heute ist keine Karte fällig."
    goal_id = learning.goals()[0]["id"]
    card_added(learning, goal_id)
    due = learning.handle_command({"action": "due"}, today=DAY)
    assert "Heute fällig: 1 Karten (Gitarre: 1)" in due["chat"] and "Panel" in due["speech"]
    listing = learning.handle_command({"action": "list"}, today=DAY)["chat"]
    assert "Gitarre: 1 Karten, 1 heute fällig." in listing and pl.SELF_TEST_NOTE in listing


def test_orchestrator_handler(tmp_path):
    orchestrator = Orchestrator.__new__(Orchestrator)
    orchestrator.learning = None
    assert "nicht eingerichtet" in orchestrator.handle_learning("Zeig mir meine Lernziele")["chat"]
    learning, _, _ = make(tmp_path)
    orchestrator.learning = learning
    assert "angelegt" in orchestrator.handle_learning("Neues Lernziel: Gitarre")["chat"]
    learning.create = lambda title, today=None: 1 / 0
    assert "schiefgegangen" in orchestrator.handle_learning("Neues Lernziel: Gitarre")["chat"]


def test_learning_folder_not_in_recall_sources():
    """Lerninhalte gehören ins Panel, nie in den Gesprächskontext (CLAUDE.md Kontext-Aufbau)."""
    from backend.services import memory_recall
    assert not any("Lernen" in str(source) for source in memory_recall.SOURCES)


# --- WebSocket -------------------------------------------------------------
def test_ws_get_update_propose(tmp_path):
    from backend.tests.test_backup import ask
    from backend.tests.test_main import make_core

    core = make_core()
    core.learning, _, _ = make(tmp_path, router=FakeRouter(CARDS))
    info = ask(core, {"type": "learning_get"})[-1]
    assert info["type"] == "learning_info" and info["goals"] == [] and info["blocked"] == ""
    saved = ask(core, {"type": "learning_update", "action": "create", "title": "Spanisch"})[-1]
    assert saved["type"] == "learning_saved" and saved["ok"] is True and saved["goals"][0]["title"] == "Spanisch"
    goal_id = saved["goals"][0]["id"]
    assert saved["created"] == goal_id          # das Panel zeigt das neue Lernziel gleich an
    proposed = ask(core, {"type": "learning_propose", "id": goal_id, "kind": "cards"})[-1]
    assert proposed["ok"] is True and len(proposed["goals"][0]["proposals"]) == 2
    bad = ask(core, {"type": "learning_update", "action": "grade", "id": goal_id, "item": "k99", "grade": "gewusst"})
    assert bad[-1]["ok"] is False
