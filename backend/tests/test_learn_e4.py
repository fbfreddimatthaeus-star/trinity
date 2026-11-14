"""Tests für den Lernauftrag nach Zieldatei E.4 (Anhang E, Schritt 5): erlaubte
Quellen, Betriebsmodell „nur lokal“, Ergebnisart, Unsicherheiten und Widersprüche,
Kennzeichnung als Einschätzung. Modell, Suche und Vault sind Attrappen."""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.agents import learn_agent as la
from backend.agents.learn_agent import LearnSession
from backend.services.web_search_service import WebSearchService
from backend.tests.test_learn_agent import (  # noqa: F401  (fast_clock ist eine Fixture)
    EXTRACT, FakeRouter, FakeSearch, fast_clock, make_agent, run_session,
)


class KwRouter(FakeRouter):
    """Wie FakeRouter, merkt sich aber die Zusatz-Argumente (local_only)."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.kwargs = []

    def ask(self, system, messages, task_type="chat", timeout_seconds=None, **kw):
        self.kwargs.append(kw)
        return super().ask(system, messages, task_type, timeout_seconds)


class KwSearch(FakeSearch):
    """FakeSearch, die das `allowed`-Argument annimmt und festhält."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.allowed = []

    def gather(self, query, max_sources, deadline, max_chars, english_query, domain, exclude_urls, allowed=None):
        self.allowed.append(allowed)
        return super().gather(query, max_sources, deadline, max_chars, english_query, domain, exclude_urls)


def make_session(sources=tuple(la.SOURCE_KINDS), mode="settings", result_type="summary"):
    now = time.monotonic()
    return LearnSession(id="t", topic="Python asyncio", slug="python-asyncio", depth="standard", duration_minutes=10,
                        started_at=time.time(), started_mono=now, deadline_mono=now + 600,
                        sources=tuple(sources), mode=mode, result_type=result_type)


def start(agent, topic="Python asyncio", minutes=0.1, **options):
    async def main():
        result = await agent.start_learning_session(topic, minutes, "standard", **options)
        if result["ok"]:
            await agent.session.task
        return result
    return asyncio.run(main())


def skill_files(vault):
    skill = vault / "Skills" / "python-asyncio"
    return (skill / "overview.md").read_text(encoding="utf-8"), json.loads((skill / "meta.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Eingaben normalisieren
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("value, expected", [
    (None, ("wikipedia", "fach", "web", "perplexity")),
    ("fach", ("fach",)),
    (["web", "wikipedia", "unbekannt", "web"], ("wikipedia", "web")),
    ([], ()),
    (42, ()),
])
def test_normalize_sources(value, expected):
    assert la.normalize_sources(value) == expected


def test_normalize_mode_and_result_type():
    assert la.normalize_mode("local") == "local"
    assert la.normalize_mode("cloud") == "settings"
    assert la.normalize_result_type("glossary") == "glossary"
    assert la.normalize_result_type("roman") == "summary"


# ---------------------------------------------------------------------------
# Auftrag starten
# ---------------------------------------------------------------------------
def test_empty_source_list_is_rejected(tmp_path, fast_clock):
    agent, *_ = make_agent(tmp_path)
    result = asyncio.run(agent.start_learning_session("Python asyncio", 0.1, "standard", []))
    assert not result["ok"] and "Quelle" in result["message"]
    assert agent.session is None


def test_pending_job_keeps_options(tmp_path):
    agent, *_ = make_agent(tmp_path)
    agent.task_manager = MagicMock()  # nur mit Aufgabenverwaltung wird vorgemerkt
    agent.session = make_session()
    agent.session.status = "researching"
    queued = asyncio.run(agent.start_learning_session("Rust", 5, "standard", ["fach"], "local", "glossary"))
    assert queued["ok"] and queued.get("queued")
    assert agent.pending == ("Rust", 5, "standard", ("fach",), "local", "glossary")

    started = []

    async def fake_start(*args):
        started.append(args)
        return {}

    async def main():
        agent.start_learning_session = fake_start
        agent._start_pending()
        await asyncio.sleep(0)

    asyncio.run(main())
    assert started == [("Rust", 5, "standard", ("fach",), "local", "glossary")]


# ---------------------------------------------------------------------------
# Quellen und Betriebsmodell in der Recherche
# ---------------------------------------------------------------------------
def test_restricted_sources_reach_search_and_skip_browser(tmp_path):
    search = KwSearch()
    agent, *_ = make_agent(tmp_path, search=search)
    browser = SimpleNamespace(enabled=True, collect_sources=MagicMock(return_value=[]), last_collect_blocked=False)
    agent.web_research_agent = browser
    asyncio.run(agent._research_subtopic("Event Loop", 30, session=make_session(sources=("wikipedia",))))
    assert search.allowed == [frozenset({"wikipedia"})]
    browser.collect_sources.assert_not_called()


def test_all_sources_keep_old_search_call(tmp_path):
    search = KwSearch()
    agent, *_ = make_agent(tmp_path, search=search)
    asyncio.run(agent._research_subtopic("Event Loop", 30, session=make_session()))
    assert search.allowed == [None]


def test_only_perplexity_skips_api_search(tmp_path):
    search = KwSearch()
    agent, *_ = make_agent(tmp_path, search=search)
    asyncio.run(agent._research_subtopic("Event Loop", 30, session=make_session(sources=("perplexity",))))
    assert search.allowed == []


@pytest.mark.parametrize("mode, cloud_used", [("settings", True), ("local", False)])
def test_local_mode_blocks_perplexity_and_cloud_models(tmp_path, mode, cloud_used):
    router = KwRouter()
    agent, *_ = make_agent(tmp_path, router=router)
    agent._perplexity_usable = lambda: True
    agent._ask_perplexity = AsyncMock(return_value=None)
    asyncio.run(agent._research_subtopic("Event Loop", 60, session=make_session(mode=mode)))
    assert agent._ask_perplexity.await_count == (1 if cloud_used else 0)
    assert router.kwargs and all(kw.get("local_only") is (None if cloud_used else True) for kw in router.kwargs)


# ---------------------------------------------------------------------------
# Widersprüche und Unsicherheiten
# ---------------------------------------------------------------------------
def test_extraction_reads_contradictions(tmp_path):
    agent, *_ = make_agent(tmp_path)
    text = EXTRACT.replace("QUELLEN:", "WIDERSPRÜCHE:\n- Quelle 1 nennt 2014, Quelle 2 nennt 2015.\nQUELLEN:")
    parsed = agent._parse_extraction(text, [{"title": "a", "url": "u1"}, {"title": "b", "url": "u2"}])
    assert parsed["contradictions"] == ["Quelle 1 nennt 2014, Quelle 2 nennt 2015."]
    assert "WIDERSPR" not in parsed["details"]
    none = agent._parse_extraction(EXTRACT.replace("QUELLEN:", "WIDERSPRÜCHE:\n- keine\nQUELLEN:"), [{"title": "a", "url": "u"}])
    assert none["contradictions"] == []


def test_session_marks_result_as_assessment(tmp_path, fast_clock):
    agent, vault, telegram, _speak, broadcast = make_agent(tmp_path)
    assert start(agent)["ok"]
    overview, meta = skill_files(vault)
    assert overview.startswith("# Python asyncio — Trinity Skill\n*Gelernt am: ")
    assert "> [!note] Einschätzung" in overview and "keine bestätigten Fakten" in overview
    assert "## Unsicherheiten" in overview and "## Widersprüche" in overview
    assert meta["assessment"] == "Einschätzung" and meta["confirmed"] is False
    assert meta["sources_allowed"] == list(la.SOURCE_KINDS) and meta["mode"] == "settings"
    complete = [c.args[0] for c in broadcast.call_args_list if c.args[0]["type"] == "learn_complete"][-1]
    assert complete["assessment"] == "Einschätzung" and complete["result_label"] == "Zusammenfassung"
    assert "Einschätzung: eigene Recherche, nicht bestätigt" in telegram.send_message_sync.call_args.args[0]
    context = agent.activate_skill_context("Python asyncio")
    assert "Einschätzung, keine bestätigten Fakten" in context.splitlines()[0]
    listed = agent.get_available_skills()[0]
    assert listed["assessment"] == "Einschätzung" and listed["result_label"] == "Zusammenfassung"


@pytest.mark.parametrize("result_type, heading", [("plan", "## Lernplan"), ("glossary", "## Glossar"),
                                                  ("exercises", "## Übungen"), ("report", "## Bericht")])
def test_result_type_lands_in_overview(tmp_path, fast_clock, result_type, heading):
    agent, vault, *_ = make_agent(tmp_path)
    assert start(agent, result_type=result_type)["ok"]
    overview, meta = skill_files(vault)
    assert heading in overview
    body = overview.split(heading, 1)[1].split("\n## ", 1)[0].strip()
    assert len(body) > 20
    assert meta["result_type"] == result_type


def test_mechanical_result_and_uncertainties():
    session = make_session(result_type="plan")
    session.subtopics = [{"name": "Event Loop", "status": "done", "sources": 1},
                         {"name": "Tasks", "status": "incomplete", "sources": 0, "note": "Zeit abgelaufen"}]
    knowledge = {"synthesis": "mechanical", "sources": [{"title": "Blog", "quality": "schwach"}],
                 "details": [{"subtopic": "Event Loop", "key_points": ["Der Loop plant Coroutines."], "text": ""}],
                 "uncertainties": ["Modell: Zahlen unklar"]}
    la.LearnAgent._complete_assessment(session, knowledge)
    assert knowledge["uncertainties"] == [
        "Event Loop: nur eine Quelle — nicht gegengeprüft",
        "Tasks: nicht fertig recherchiert (Zeit abgelaufen)",
        "Schwach bewertete Quellen: Blog",
        "Ohne Modell-Auswertung zusammengesetzt — Auszüge aus den Quellen, nicht geprüft",
        "Modell: Zahlen unklar",
    ]
    assert knowledge["result"] == "1. Event Loop: Der Loop plant Coroutines."
    assert knowledge["contradictions"] == []


# ---------------------------------------------------------------------------
# WebSearchService.gather: erlaubte Quellenarten
# ---------------------------------------------------------------------------
class OfflineSearch(WebSearchService):
    def __init__(self):
        super().__init__({})
        self.asked = []

    def wikipedia_search(self, query, lang="de", limit=2, deadline=None):
        self.asked.append(f"wiki-{lang}")
        return [{"title": query, "url": f"https://{lang}.wikipedia.org/wiki/x", "origin": f"wikipedia-{lang}"}]

    def wikipedia_extract(self, title, lang="de", max_chars=8000, deadline=None):
        return "Wiki-Text. " * 40

    def stackexchange_answers(self, query, limit=2, deadline=None):
        self.asked.append("stackexchange")
        return []

    def arxiv_search(self, query, limit=2, deadline=None):
        self.asked.append("arxiv")
        return []

    def duckduckgo_search(self, query, limit=5, deadline=None):
        self.asked.append("ddg")
        return []


@pytest.mark.parametrize("allowed, domain, expected", [
    (None, "allgemein", ["wiki-de", "wiki-en", "ddg"]),
    (frozenset({"wikipedia"}), "technik", ["wiki-de", "wiki-en"]),
    (frozenset({"fach"}), "allgemein", ["stackexchange", "arxiv"]),
    (frozenset({"fach", "web"}), "technik", ["stackexchange", "ddg"]),
    (frozenset({"web"}), "wissenschaft", ["ddg"]),
])
def test_gather_respects_allowed_kinds(allowed, domain, expected):
    search = OfflineSearch()
    search.gather("Thema", max_sources=5, domain=domain, allowed=allowed)
    assert search.asked == expected


# ---------------------------------------------------------------------------
# WebSocket: learn_start reicht die Felder geprüft durch
# ---------------------------------------------------------------------------
def test_ws_learn_start_passes_options():
    from backend import main as trinity_main

    sent, calls = [], []

    async def start_session(*args):
        calls.append(args)
        return {"ok": False, "message": "nein"}

    async def reply(ws, message):
        sent.append(message)

    core = SimpleNamespace(learn_agent=SimpleNamespace(start_learning_session=start_session), _reply=reply,
                           say_when_idle=lambda text: None)
    run = trinity_main.TrinityCore._ws_learn_start
    asyncio.run(run(core, object(), {"topic": "Rust", "duration_minutes": 30, "depth": "deep",
                                     "sources": ["fach", 7, "x" * 50], "mode": "local", "result_type": "plan"}))
    asyncio.run(run(core, object(), {"topic": "Rust", "sources": "fach", "mode": 1, "result_type": None}))
    assert calls[0] == ("Rust", 30.0, "deep", ["fach", "x" * 20], "local", "plan")
    assert calls[1] == ("Rust", None, "standard", None, "settings", "summary")
    assert [m["type"] for m in sent] == ["learn_started", "learn_started"]
