"""Tests für den Learn Mode (2026-09-23, Aufgabe 4): Befehls-Erkennung,
Zeitplanung/Deadline, Vault-Ablage, Benachrichtigungen, Skill-Abruf.

Modell und Web-Suche sind gefälscht (kein Ollama, kein Internet); der Vault
ist ein Wegwerf-Ordner. Die Zeitschwellen des Agenten werden für die Tests
herunterskaliert, damit eine "Session" in Sekundenbruchteilen durchläuft —
die Logik (Budgets, Deadline, unvollständig markieren) bleibt dieselbe."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.agents import learn_agent as la
from backend.agents.learn_agent import LearnAgent, parse_duration_minutes, parse_learn_command
from backend.services import self_optimize


# ---------------------------------------------------------------------------
# Befehls-Erkennung
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text, expected", [
    ("Trinity, lerne alles über Quantencomputing — du hast 2 Stunden", ("start", "Quantencomputing", 120, "standard")),
    ("Trinity, recherchiere Investmentstrategien 2026, 30 Minuten", ("start", "Investmentstrategien 2026", 30, "standard")),
    ("Lerne Python asyncio in 3 Minuten", ("start", "Python asyncio", 3, "standard")),
    ("lern mal was über Rust", ("start", "Rust", 30, "standard")),
    ("Ich will, dass du Kubernetes lernst, du hast eine Stunde", ("start", "Kubernetes", 60, "standard")),
    ("Kannst du dir Photosynthese beibringen? Eine halbe Stunde reicht", ("start", "Photosynthese", 30, "standard")),
    ("Beschäftige dich mal intensiv mit Blockchain, 45 Minuten, sehr detailliert", ("start", "Blockchain", 45, "very_deep")),
    ("Lerne Deep Learning", ("start", "Deep Learning", 30, "standard")),
    ("lerne oberflächlich etwas über Tiefseefische in 10 Minuten", ("start", "Tiefseefische", 10, "shallow")),
    ("lerne Quantencomputing gründlich in 1,5 Stunden", ("start", "Quantencomputing", 90, "deep")),
    ("learn about quantum computing for 2 hours", ("start", "quantum computing", 120, "standard")),
    ("study transformers in depth for 90 minutes", ("start", "transformers", 90, "deep")),
    ("I want you to learn Spanish grammar", ("start", "Spanish grammar", 30, "standard")),
    ("lerne alles über Tiefe Neuronale Netze, anderthalb Stunden", ("start", "Tiefe Neuronale Netze", 90, "standard")),
])
def test_start_commands(text, expected):
    command = parse_learn_command(text)
    assert (command["action"], command["topic"], command["minutes"], command["depth"]) == expected


@pytest.mark.parametrize("text, action", [
    ("welche skills hast du", "list"),
    ("Was hast du bisher gelernt?", "list"),
    ("What skills do you have?", "list"),
    ("vergiss deinen Skill über Quantencomputing", "delete"),
    ("forget your skill about rust", "delete"),
    ("brich das Lernen ab", "cancel"),
    ("wie weit bist du mit dem Lernen?", "status"),
])
def test_other_commands(text, action):
    assert parse_learn_command(text)["action"] == action


@pytest.mark.parametrize("text", [
    "recherchiere Investmentstrategien",          # ohne Zeit bleibt es die research-Chatfrage
    "Recherchiere im Web nach Wetter in Berlin",  # WebResearchAgent-Intent
    "Was weißt du über Quantencomputing?",        # Chat (+ Skill-Kontext), kein Lernauftrag
    "Lerne ich heute noch was?",
    "Lernen macht Spaß",
    "Merk dir, dass ich Spanisch lerne",
    "Study shows that coffee is good",
    "",
])
def test_not_a_learn_command(text):
    assert parse_learn_command(text) is None


def test_delete_extracts_topic():
    assert parse_learn_command("Vergiss deinen Skill über Python asyncio")["topic"] == "Python asyncio"


@pytest.mark.parametrize("text, minutes", [
    ("in 3 Minuten", 3), ("2 Stunden", 120), ("1 Stunde und 30 Minuten", 90), ("90 min", 90), ("2h", 120),
    ("eine Viertelstunde", 15), ("eine Dreiviertelstunde", 45), ("half an hour", 30), ("zwanzig Minuten", 20),
    ("Strategien 2026", None), ("", None),
])
def test_duration_parsing(text, minutes):
    assert parse_duration_minutes(text) == minutes


def test_duration_labels():
    assert la.duration_label(1) == "1 Minute"
    assert la.duration_label(3) == "3 Minuten"
    assert la.duration_label(120) == "2 Stunden"
    assert la.duration_label(90) == "1 Stunde 30 Minuten"


# ---------------------------------------------------------------------------
# Session-Gerüst
# ---------------------------------------------------------------------------
@pytest.fixture
def fast_clock(monkeypatch):
    """Zeitschwellen herunterskalieren (Sekunden -> Zehntelsekunden)."""
    monkeypatch.setattr(la, "MIN_MINUTES", 0.001)
    monkeypatch.setattr(la, "MIN_SECONDS_PER_SUBTOPIC", 0.3)
    monkeypatch.setattr(la, "PLAN_MIN_SECONDS", 0.2)
    monkeypatch.setattr(la, "SAVE_MARGIN_SECONDS", 0.15)
    monkeypatch.setattr(la, "MIN_SUBTOPIC_SECONDS", 0.05)
    monkeypatch.setattr(la, "MIN_LLM_SECONDS", 0.01)
    monkeypatch.setattr(la, "MIN_SYNTHESIS_SECONDS", 0.05)
    monkeypatch.setattr(la, "FULL_SYNTHESIS_SECONDS", 0.1)


PLAN = """BEREICH: technik
1. Event Loop | python asyncio event loop
2. Coroutines und async/await | python asyncio coroutines
3. Tasks und Futures | python asyncio tasks
"""
EXTRACT = """KERNPUNKTE:
- Der Event Loop plant Coroutines nacheinander ein.
- await gibt die Kontrolle an den Event Loop zurück.
- asyncio.run() startet einen neuen Event Loop.
DETAILS:
asyncio arbeitet kooperativ: nur an await-Stellen wird gewechselt.

Blockierende Aufrufe gehören in einen Thread (asyncio.to_thread).
QUELLEN:
1: gut
2: unpassend
"""
SYNTH = """ZUSAMMENFASSUNG:
asyncio ist Pythons Bibliothek für nebenläufige Ein-/Ausgabe mit einem Event Loop. Coroutines geben an await-Stellen
die Kontrolle ab, der Event Loop führt in der Zwischenzeit andere Aufgaben aus. Tasks verpacken Coroutines, damit sie
parallel zueinander laufen. Blockierende Arbeit gehört in Threads.
SCHLÜSSELKONZEPTE:
- **Event Loop**: Plant und führt Coroutines aus.
- **Coroutine**: Mit async def definierte, pausierbare Funktion.
- **Task**: Eine eingeplante Coroutine.
KATEGORIE: Programmierung
TAGS: python, asyncio, nebenläufigkeit
KARTEIKARTEN:
F: Was macht der Event Loop?
A: Er führt Coroutines aus.
F: Was bewirkt await?
A: Die Coroutine pausiert und gibt die Kontrolle ab.
F: Wie startet man asyncio?
A: Mit asyncio.run().
F: Wohin gehören blockierende Aufrufe?
A: In einen Thread, z.B. asyncio.to_thread().
F: Was ist ein Task?
A: Eine eingeplante Coroutine.
"""


class FakeRouter:
    """Antwortet je nach Prompt-Art; optional künstlich langsam."""

    def __init__(self, extract_delay=0.0, synth_delay=0.0, plan=PLAN):
        self.extract_delay = extract_delay
        self.synth_delay = synth_delay
        self.plan = plan
        self.calls = []
        self.local = SimpleNamespace(last_usage=lambda: {"input": 100, "output": 20})
        self.llm = SimpleNamespace(last_usage=lambda: None)
        self.cloud = SimpleNamespace(last_usage=lambda: None)

    def ask(self, system, messages, task_type="chat", timeout_seconds=None, **_kw):
        prompt = messages[-1]["content"]
        self.calls.append((task_type, timeout_seconds, prompt[:40]))
        if prompt.startswith("Lernthema:") and "Zerlege" in prompt:
            return {"text": self.plan, "source": "ollama-qwen2.5:14b"}
        if prompt.startswith("Unterthema:"):
            time.sleep(self.extract_delay)
            return {"text": EXTRACT, "source": "ollama-qwen2.5:14b"}
        time.sleep(self.synth_delay)
        return {"text": SYNTH, "source": "ollama-qwen2.5:14b"}


class FakeSearch:
    def __init__(self, empty=False):
        self.empty = empty
        self.calls = []

    def gather(self, query, max_sources, deadline, max_chars, english_query, domain, exclude_urls):
        self.calls.append((query, english_query, domain, set(exclude_urls)))
        if self.empty:
            return []
        slug = la._slugify(query)
        return [
            {"title": f"Wiki {query}", "url": f"https://de.wikipedia.org/wiki/{slug}", "origin": "wikipedia-de",
             "text": f"{query} ist ein Thema. " * 30, "retrieved_at": "2026-09-23T10:00:00"},
            {"title": f"SO {query}", "url": f"https://stackoverflow.com/q/{slug}", "origin": "stackoverflow",
             "text": f"Frage zu {query} und eine Antwort mit Code. " * 20, "retrieved_at": "2026-09-23T10:00:01"},
        ]


def make_agent(tmp_path, router=None, search=None, **settings):
    vault = tmp_path / "vault"
    vault.mkdir()
    telegram = MagicMock()
    telegram.send_message_sync.return_value = True
    speak = MagicMock()
    broadcast = MagicMock()
    agent = LearnAgent(
        {"learn": settings}, router or FakeRouter(), SimpleNamespace(vault_path=vault),
        telegram_service=telegram, speak_fn=speak, broadcast_fn=broadcast, web_search=search or FakeSearch(),
    )
    return agent, vault, telegram, speak, broadcast


def run_session(agent, topic="Python asyncio", minutes=0.1, depth="standard"):
    """Gibt (Ergebnis, Sekunden bis zum Session-Ende) zurück. Gemessen wird IN
    der Coroutine: asyncio.run() wartet danach noch auf abgehängte Worker-Threads
    eines "hängenden" Fake-Modells — das gehört nicht zur Session-Dauer (in
    Trinity läuft der Event-Loop weiter, echte Aufrufe begrenzt der Router)."""
    timing = {}

    async def main():
        started = time.monotonic()
        result = await agent.start_learning_session(topic, minutes, depth)
        if result["ok"]:
            await agent.session.task
        timing["elapsed"] = time.monotonic() - started
        return result

    result = asyncio.run(main())
    return result, timing["elapsed"]


def broadcast_types(broadcast):
    return [c.args[0]["type"] for c in broadcast.call_args_list]


# ---------------------------------------------------------------------------
# Komplette Session
# ---------------------------------------------------------------------------
def test_full_session_saves_skill_files_and_notifies(tmp_path, fast_clock):
    agent, vault, telegram, speak, broadcast = make_agent(tmp_path)
    result, elapsed = run_session(agent, minutes=0.1)  # 6 s Budget, läuft mit Fake-Modell sofort durch

    assert result["ok"] is True
    assert result["message"].startswith("Ich starte jetzt mit dem Lernen von Python asyncio.")
    skill = vault / "Skills" / "python-asyncio"
    for name in ("overview.md", "details.md", "sources.md", "meta.json", "flashcards.md", "session.md"):
        assert (skill / name).is_file(), name

    overview = (skill / "overview.md").read_text(encoding="utf-8")
    assert overview.startswith("# Python asyncio — Trinity Skill\n*Gelernt am: ")
    assert "| Tiefe: standard*" in overview
    for header in ("## Zusammenfassung", "## Schlüsselkonzepte", "## Tags"):
        assert header in overview
    assert "- **Event Loop**: Plant und führt Coroutines aus." in overview
    assert "#skill" in overview and "#programmierung" in overview

    meta = json.loads((skill / "meta.json").read_text(encoding="utf-8"))
    assert meta["status"] == "complete" and meta["incomplete_subtopics"] == []
    assert [s["name"] for s in meta["subtopics"]] == ["Event Loop", "Coroutines und async/await", "Tasks und Futures"]
    assert meta["depth"] == "standard" and meta["domain"] == "technik"
    assert meta["tokens"]["llm_calls"] == 5 and meta["tokens"]["input"] == 500
    assert meta["synthesis"] == "llm"

    sources = (skill / "sources.md").read_text(encoding="utf-8")
    assert "https://de.wikipedia.org/wiki/event-loop" in sources
    assert "stackoverflow" not in sources  # vom LLM als "unpassend" bewertet -> aussortiert
    flashcards = (skill / "flashcards.md").read_text(encoding="utf-8")
    assert flashcards.count("### ") >= 5

    assert telegram.send_message_sync.call_args_list[0].args[0] == "🎓 Lern-Session gestartet: Python asyncio | Dauer: 0min" \
        or telegram.send_message_sync.call_args_list[0].args[0].startswith("🎓 Lern-Session gestartet: Python asyncio | Dauer:")
    final_telegram = telegram.send_message_sync.call_args_list[-1].args[0]
    assert final_telegram.startswith("🎓 Skill erworben: Python asyncio") and "Was ich jetzt kann:" in final_telegram
    assert speak.call_args.args[0].startswith("Ich bin fertig mit dem Lernen von Python asyncio.")
    assert "learn_complete" in broadcast_types(broadcast) and "learn_progress" in broadcast_types(broadcast)
    events = [e for e in json.loads(Path(self_optimize.INTERACTIONS_PATH).read_text(encoding="utf-8")) if e["type"] == "learn_session"]
    assert [e["event"] for e in events] == ["started", "finished"]


def test_time_budget_per_subtopic_follows_the_assignment_formula(tmp_path, fast_clock):
    agent, *_ = make_agent(tmp_path)
    run_session(agent, minutes=0.1)
    meta = json.loads((Path(agent.memory.vault_path) / "Skills" / "python-asyncio" / "meta.json").read_text(encoding="utf-8"))
    for sub in meta["subtopics"]:
        assert sub["budget_seconds"] == pytest.approx(6.0 / 3 * 0.8, abs=0.05)  # total / n * 0,8


def test_search_uses_english_query_domain_and_session_wide_deduplication(tmp_path, fast_clock):
    search = FakeSearch()
    agent, *_ = make_agent(tmp_path, search=search)
    run_session(agent, minutes=0.1)
    assert [c[1] for c in search.calls] == ["python asyncio event loop", "python asyncio coroutines", "python asyncio tasks"]
    assert all(c[2] == "technik" for c in search.calls)
    assert search.calls[1][3]  # zweites Unterthema kennt die URLs des ersten


def test_deadline_is_never_exceeded_when_the_model_hangs(tmp_path, fast_clock):
    router = FakeRouter(extract_delay=4.0, synth_delay=4.0)  # jeder Aufruf länger als die ganze Session
    agent, vault, telegram, speak, broadcast = make_agent(tmp_path, router=router)
    result, elapsed = run_session(agent, minutes=0.05)  # 3 s Deadline
    assert elapsed < 3.0 + 0.4
    meta = json.loads((vault / "Skills" / "python-asyncio" / "meta.json").read_text(encoding="utf-8"))
    assert meta["status"] == "partial"
    assert meta["incomplete_subtopics"]  # was nicht fertig wurde, ist markiert
    assert meta["synthesis"] == "mechanical"
    assert "unvollständig" in (vault / "Skills" / "python-asyncio" / "details.md").read_text(encoding="utf-8")
    assert "learn_complete" in broadcast_types(broadcast)


def test_fallback_plan_when_the_model_returns_garbage(tmp_path, fast_clock):
    agent, vault, *_ = make_agent(tmp_path, router=FakeRouter(plan="Keine Ahnung."))
    run_session(agent, topic="Photosynthese", minutes=0.1)
    meta = json.loads((vault / "Skills" / "photosynthese" / "meta.json").read_text(encoding="utf-8"))
    assert meta["subtopics"][0]["name"] == "Grundlagen: Photosynthese"
    assert any("ohne LLM" in n for n in meta["notes"])


def test_no_sources_means_no_skill_but_an_honest_message(tmp_path, fast_clock):
    agent, vault, telegram, speak, broadcast = make_agent(tmp_path, search=FakeSearch(empty=True))
    run_session(agent, minutes=0.05)
    assert not (vault / "Skills" / "python-asyncio" / "meta.json").exists()
    failed = [c.args[0] for c in broadcast.call_args_list if c.args[0]["type"] == "learn_failed"]
    assert failed and "keine brauchbaren Quellen" in failed[0]["message"]


# 0.45 s: mitten im zweiten Unterthema; 0.6 s: genau an der Grenze, an der das
# zweite fertig wird — dort verschluckte asyncio.wait_for früher den Abbruch.
@pytest.mark.parametrize("delay", [0.45, 0.6, 0.61])
def test_cancel_saves_partial_result(tmp_path, fast_clock, delay):
    router = FakeRouter(extract_delay=0.3)
    agent, vault, telegram, speak, broadcast = make_agent(tmp_path, router=router)

    async def main():
        await agent.start_learning_session("Python asyncio", 1, "standard")
        await asyncio.sleep(delay)
        assert agent.cancel_session() is True
        await agent.session.task

    asyncio.run(main())
    meta = json.loads((vault / "Skills" / "python-asyncio" / "meta.json").read_text(encoding="utf-8"))
    assert meta["status"] == "cancelled"
    assert agent.session.status == "cancelled"
    assert speak.call_args.args[0].startswith("Lernen von Python asyncio abgebrochen")


def test_only_one_session_at_a_time(tmp_path, fast_clock):
    agent, *_ = make_agent(tmp_path, router=FakeRouter(extract_delay=0.2))

    async def main():
        first = await agent.start_learning_session("Python asyncio", 0.1)
        second = await agent.start_learning_session("Rust", 0.1)
        await agent.session.task
        return first, second

    first, second = asyncio.run(main())
    assert first["ok"] is True and second["ok"] is False
    assert "Ich lerne gerade schon Python asyncio" in second["message"]


def test_without_vault_learning_is_refused(tmp_path):
    agent = LearnAgent({}, FakeRouter(), SimpleNamespace(vault_path=None), web_search=FakeSearch())
    result = asyncio.run(agent.start_learning_session("Rust", 5))
    assert result["ok"] is False and "Vault" in result["message"]


def test_disabled_learn_mode_is_refused(tmp_path):
    agent, *_ = make_agent(tmp_path, enabled=False)
    result = asyncio.run(agent.start_learning_session("Rust", 5))
    assert result["ok"] is False and "learn.enabled" in result["message"]


def test_start_threadsafe_from_a_worker_thread_uses_the_bound_loop(tmp_path, fast_clock):
    agent, vault, *_ = make_agent(tmp_path)
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    try:
        agent.bind_loop(loop)
        result = agent.start_threadsafe("Python asyncio", 0.1, "standard")
        assert result["ok"] is True
        deadline = time.monotonic() + 5
        while agent.session.status in la.ACTIVE_STATES and time.monotonic() < deadline:
            time.sleep(0.05)
        assert (vault / "Skills" / "python-asyncio" / "overview.md").is_file()
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=2)


# ---------------------------------------------------------------------------
# Skills abrufen / aktivieren / löschen
# ---------------------------------------------------------------------------
@pytest.fixture
def learned(tmp_path, fast_clock):
    agent, vault, *_ = make_agent(tmp_path)
    run_session(agent, minutes=0.1)
    agent._invalidate_skills()
    return agent, vault


def test_get_available_skills(learned):
    agent, vault = learned
    skills = agent.get_available_skills()
    assert len(skills) == 1
    skill = skills[0]
    assert skill["topic"] == "Python asyncio" and skill["slug"] == "python-asyncio"
    assert skill["depth"] == "standard" and skill["subtopics_count"] == 3
    assert skill["learned_at"] and "Event Loop" in skill["key_concepts"]


def test_activate_skill_context_format_and_length_limit(learned):
    agent, vault = learned
    context = agent.activate_skill_context("Python asyncio")
    assert context.startswith("[SKILL-KONTEXT: Python asyncio — gelernt am ")
    assert "## Zusammenfassung" in context and "— Details" in context
    agent.context_max_chars = 200
    short = agent.activate_skill_context("python-asyncio")
    assert short.endswith("[… gekürzt]") and len(short) < 320
    assert agent.activate_skill_context("Gibt es nicht") == ""


def test_rank_skills_strong_and_weak(learned):
    agent, _ = learned
    strong = agent.rank_skills("Erklär mir Python asyncio bitte")
    assert strong and strong[0]["strong"] is True
    weak = agent.rank_skills("Wie funktioniert ein Event Loop?")
    assert weak and weak[0]["strong"] is False
    assert agent.rank_skills("Wie wird das Wetter morgen?") == []


def test_pin_and_unpin(learned):
    agent, _ = learned
    assert agent.set_pinned("python-asyncio", True) is True
    assert agent.pinned_skill_slugs() == ["python-asyncio"]
    assert agent.get_available_skills()[0]["pinned"] is True
    assert agent.set_pinned("gibt-es-nicht", True) is False
    agent.set_pinned("python-asyncio", False)
    assert agent.pinned_skill_slugs() == []


def test_delete_moves_skill_to_trash(learned):
    agent, vault = learned
    deleted = agent.delete_skill("Python asyncio")
    assert deleted == {"topic": "Python asyncio", "slug": "python-asyncio"}
    assert not (vault / "Skills" / "python-asyncio").exists()
    trash = list((vault / "Skills" / ".trash").iterdir())
    assert len(trash) == 1 and (trash[0] / "overview.md").is_file()
    assert agent.get_available_skills() == []
    assert agent.delete_skill("Python asyncio") is None


def test_relearning_keeps_the_old_version_in_trash(learned, tmp_path):
    agent, vault = learned
    run_session(agent, minutes=0.1)
    assert (vault / "Skills" / "python-asyncio" / "overview.md").is_file()
    assert any((vault / "Skills" / ".trash").iterdir())


def test_skill_files_for_the_details_view(learned):
    agent, _ = learned
    files = agent.skill_files("python-asyncio")["files"]
    assert files["overview.md"].startswith("# Python asyncio") and files["meta"]["topic"] == "Python asyncio"
    assert agent.skill_files("../../etc") is None
    assert agent.skill_files(".trash") is None


def test_status_sentence_without_session(tmp_path):
    agent, *_ = make_agent(tmp_path)
    assert agent.status_sentence() == "Ich lerne gerade nichts."
    assert agent.public_state()["active_session"] is None


# ---- 2026-09-26: "Kontext aktivieren" übersteht einen Neustart (vorher nur im Speicher) ----
def test_pinning_survives_a_restart_and_unpinning_too(learned):
    agent, vault = learned
    assert agent.set_pinned("python-asyncio", True) is True
    meta_path = vault / "Skills" / "python-asyncio" / "meta.json"
    assert json.loads(meta_path.read_text(encoding="utf-8"))["pinned"] is True
    restarted = LearnAgent({"learn": {}}, FakeRouter(), SimpleNamespace(vault_path=vault), web_search=FakeSearch())
    assert restarted.pinned_skill_slugs() == ["python-asyncio"]
    assert restarted.get_available_skills()[0]["pinned"] is True
    restarted.set_pinned("python-asyncio", False)
    again = LearnAgent({"learn": {}}, FakeRouter(), SimpleNamespace(vault_path=vault), web_search=FakeSearch())
    assert again.pinned_skill_slugs() == []


def test_relearning_a_pinned_skill_keeps_it_pinned(learned):
    agent, vault = learned
    agent.set_pinned("python-asyncio", True)
    run_session(agent, minutes=0.1)
    meta = json.loads((vault / "Skills" / "python-asyncio" / "meta.json").read_text(encoding="utf-8"))
    assert meta["pinned"] is True
