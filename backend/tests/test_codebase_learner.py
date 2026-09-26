"""
Tests für CodebaseLearner (Phase 11 Feature 2, kontinuierliches Codebase-
Lernen). extract/curate/marker-Logik laufen gegen logs/interactions.json
(self_optimize.INTERACTIONS_PATH ist über backend/tests/conftest.py bereits
auf eine Wegwerf-Datei umgeleitet — kein Test hier rührt die echte Datei an).
add_to_rag_index/run_learning_cycle werden größtenteils gegen einen
einfachen Fake-RAG getestet (schnell, isoliert die Learner-eigene Logik von
CodebaseRAGs Embedding-Overhead) — plus EIN echter Ende-zu-Ende-Test gegen
ein echtes CodebaseRAG, der belegt, dass beide tatsächlich zusammenpassen.
"""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone

import pytest

from backend.services import self_optimize
from backend.services.codebase_learner import CodebaseLearner
from backend.services.codebase_rag import CodebaseRAG


class FakeRAG:
    """Ersetzt CodebaseRAG in den meisten Tests — nur add_interaction_chunks()
    wird von CodebaseLearner tatsächlich aufgerufen, ein Mock genügt dafür."""

    def __init__(self, index_path):
        self.index_path = index_path
        self.added: list[dict] = []

    def add_interaction_chunks(self, entries):
        self.added.extend(entries)
        return len(entries)


class BrokenRAG:
    def __init__(self, index_path):
        self.index_path = index_path

    def add_interaction_chunks(self, entries):  # noqa: ARG002
        raise RuntimeError("chromadb ist kaputt")


def make_settings(tmp_path, **overrides):
    rag = {
        "enabled": True, "learn_enabled": True, "learn_lookback_days": 7, "learn_interval_hours": 24,
        "index_path": str(tmp_path / "rag_index"),
    }
    rag.update(overrides)
    return {"rag": rag, "memory": {"vault_path": ""}}


def _log(intent, user_text, trinity_text, timestamp=None):
    """Loggt eine echte Interaktion über self_optimize.log_interaction()
    (dieselbe Funktion, die main.py bei jedem Turn aufruft) — bei Bedarf
    wird der Zeitstempel danach direkt in der (umgeleiteten) Wegwerf-Datei
    überschrieben, für Alters-Tests (curate_examples/lookback_days)."""
    self_optimize.log_interaction(user_text, trinity_text, intent=intent, source="ollama-qwen2.5-coder:14b")
    if timestamp is not None:
        data = json.loads(self_optimize.INTERACTIONS_PATH.read_text(encoding="utf-8"))
        data[-1]["timestamp"] = timestamp
        self_optimize.INTERACTIONS_PATH.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


# ----------------------------------------------------------------------
# extract_coding_interactions()
# ----------------------------------------------------------------------
def test_extract_filters_by_intent_or_code_block(tmp_path):
    _log("code", "Schreib mir eine Funktion", "```python\ndef f():\n    pass\n```")
    _log("chat", "Wie spät ist es?", "Kurz nach drei.")
    _log("chat", "Erklär mir das hier", "Klar, hier: ```js\nconsole.log(1)\n```")
    learner = CodebaseLearner(make_settings(tmp_path))
    found = learner.extract_coding_interactions()
    assert {e["user_question"] for e in found} == {"Schreib mir eine Funktion", "Erklär mir das hier"}


def test_extract_ignores_state_transitions(tmp_path):
    self_optimize.log_state_transition("listening")
    learner = CodebaseLearner(make_settings(tmp_path))
    assert learner.extract_coding_interactions() == []


def test_extract_returns_empty_without_any_log_file(tmp_path):
    learner = CodebaseLearner(make_settings(tmp_path))
    assert learner.extract_coding_interactions() == []


# ----------------------------------------------------------------------
# curate_examples()
# ----------------------------------------------------------------------
def test_curate_excludes_answers_without_code_block(tmp_path):
    _log("code", "Frage ohne Code in der Antwort", "Das kann ich dir auch so erklären.")
    learner = CodebaseLearner(make_settings(tmp_path))
    assert learner.curate_examples() == []


def test_curate_falls_back_to_last_n_days_without_feedback_file(tmp_path):
    old_ts = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    recent_ts = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    _log("code", "alte Frage", "```python\npass\n```", timestamp=old_ts)
    _log("code", "neue Frage", "```python\npass\n```", timestamp=recent_ts)
    learner = CodebaseLearner(make_settings(tmp_path, learn_lookback_days=7))
    curated = learner.curate_examples()
    assert [e["user_question"] for e in curated] == ["neue Frage"]


def test_curate_respects_custom_lookback_window(tmp_path):
    ts_5_days = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
    _log("code", "fünf Tage alte Frage", "```python\npass\n```", timestamp=ts_5_days)
    learner = CodebaseLearner(make_settings(tmp_path, learn_lookback_days=3))
    assert learner.curate_examples() == []
    learner_wider = CodebaseLearner(make_settings(tmp_path, learn_lookback_days=7))
    assert len(learner_wider.curate_examples()) == 1


def test_curate_prefers_positive_feedback_when_present(tmp_path, monkeypatch):
    _log("code", "Frage A", "```python\npass\n```")
    _log("code", "Frage B", "```python\npass\n```")
    interactions = CodebaseLearner(make_settings(tmp_path)).extract_coding_interactions()
    # log_interaction() vergibt aktuell keine stabile interaction_id (siehe
    # Moduldoc von codebase_learner.py) — hier künstlich gesetzt, um den
    # (dafür vorbereiteten) Feedback-Pfad selbst isoliert zu prüfen.
    interactions[0]["interaction_id"] = "abc"
    interactions[1]["interaction_id"] = "def"
    monkeypatch.setattr(CodebaseLearner, "_read_feedback", staticmethod(lambda: {"abc": True, "def": False}))
    curated = CodebaseLearner(make_settings(tmp_path)).curate_examples(interactions)
    assert [e["interaction_id"] for e in curated] == ["abc"]


def test_curate_falls_back_when_feedback_file_matches_nothing(tmp_path, monkeypatch):
    _log("code", "Frage ohne passendes Feedback", "```python\npass\n```")
    monkeypatch.setattr(CodebaseLearner, "_read_feedback", staticmethod(lambda: {"irrelevant-id": True}))
    learner = CodebaseLearner(make_settings(tmp_path))
    curated = learner.curate_examples()
    assert len(curated) == 1  # Fallback auf die letzten N Tage statt einer leeren Liste


# ----------------------------------------------------------------------
# add_to_rag_index()
# ----------------------------------------------------------------------
def test_add_to_rag_index_formats_question_and_answer(tmp_path):
    fake = FakeRAG(tmp_path / "rag_index")
    learner = CodebaseLearner(make_settings(tmp_path), codebase_rag=fake)
    interactions = [{
        "user_question": "Wie startet der Voice Loop?",
        "trinity_answer": "```python\nstart()\n```",
        "timestamp": "2026-09-22T10:00:00+00:00",
    }]
    added = learner.add_to_rag_index(interactions)
    assert added == 1
    assert fake.added[0]["text"] == "Q: Wie startet der Voice Loop?\nA: ```python\nstart()\n```"
    assert fake.added[0]["date"] == "2026-09-22T10:00:00+00:00"


def test_add_to_rag_index_id_is_deterministic_across_runs(tmp_path):
    interactions = [{"user_question": "gleiche Frage", "trinity_answer": "```python\npass\n```", "timestamp": "t1"}]
    fake1 = FakeRAG(tmp_path / "rag_index")
    CodebaseLearner(make_settings(tmp_path), codebase_rag=fake1).add_to_rag_index(interactions)
    fake2 = FakeRAG(tmp_path / "rag_index")
    CodebaseLearner(make_settings(tmp_path), codebase_rag=fake2).add_to_rag_index(interactions)
    # gleicher Text -> gleiche ID -> ein wiederholter Lernzyklus überschreibt
    # (Upsert) denselben Chunk, statt ihn bei jedem Neustart zu duplizieren.
    assert fake1.added[0]["id"] == fake2.added[0]["id"]


def test_add_to_rag_index_skips_entries_with_empty_question_or_answer(tmp_path):
    fake = FakeRAG(tmp_path / "rag_index")
    learner = CodebaseLearner(make_settings(tmp_path), codebase_rag=fake)
    added = learner.add_to_rag_index([{"user_question": "", "trinity_answer": "```\nx\n```", "timestamp": ""}])
    assert added == 0
    assert fake.added == []


def test_add_to_rag_index_without_rag_instance_returns_zero(tmp_path):
    learner = CodebaseLearner(make_settings(tmp_path), codebase_rag=None)
    interactions = [{"user_question": "x", "trinity_answer": "```\ny\n```", "timestamp": ""}]
    assert learner.add_to_rag_index(interactions) == 0


# ----------------------------------------------------------------------
# due() / last_learn.json
# ----------------------------------------------------------------------
def test_due_true_before_first_run_and_false_right_after(tmp_path):
    learner = CodebaseLearner(make_settings(tmp_path), codebase_rag=FakeRAG(tmp_path / "rag_index"))
    assert learner.due() is True
    learner.run_learning_cycle()
    assert learner.due() is False


def test_due_true_again_once_interval_has_elapsed(tmp_path):
    learner = CodebaseLearner(make_settings(tmp_path, learn_interval_hours=24), codebase_rag=FakeRAG(tmp_path / "rag_index"))
    learner.run_learning_cycle()
    marker = json.loads(learner._marker_path.read_text(encoding="utf-8"))
    marker["last_run"] = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    learner._marker_path.write_text(json.dumps(marker), encoding="utf-8")
    assert learner.due() is True


def test_disabled_learner_is_never_due_and_cycle_is_a_no_op(tmp_path):
    learner = CodebaseLearner(make_settings(tmp_path, learn_enabled=False), codebase_rag=FakeRAG(tmp_path / "rag_index"))
    assert learner.due() is False
    assert learner.run_learning_cycle() == {"new_examples": 0, "total_interactions": 0, "last_run": None}


# ----------------------------------------------------------------------
# run_learning_cycle() — Reihenfolge + Fehlerfestigkeit
# ----------------------------------------------------------------------
def test_run_learning_cycle_writes_marker_and_returns_status(tmp_path):
    _log("code", "Frage", "```python\npass\n```")
    learner = CodebaseLearner(make_settings(tmp_path), codebase_rag=FakeRAG(tmp_path / "rag_index"))
    result = learner.run_learning_cycle()
    assert result["new_examples"] == 1
    assert result["total_interactions"] == 1
    assert result["last_run"] is not None
    marker = json.loads(learner._marker_path.read_text(encoding="utf-8"))
    assert marker["new_examples"] == 1


def test_run_learning_cycle_never_crashes_on_a_broken_rag(tmp_path):
    _log("code", "Frage", "```python\npass\n```")
    learner = CodebaseLearner(make_settings(tmp_path), codebase_rag=BrokenRAG(tmp_path / "rag_index"))
    result = learner.run_learning_cycle()
    assert result == {"new_examples": 0, "total_interactions": 0, "last_run": None}


# ----------------------------------------------------------------------
# Ende-zu-Ende gegen ein ECHTES CodebaseRAG (kein Fake) — belegt, dass
# CodebaseLearner + CodebaseRAG an der gemeinsamen Schnittstelle wirklich
# zusammenpassen, nicht nur aneinander vorbei gemockt sind. Läuft nur mit den
# (seit 2026-09-26 optionalen) RAG-Paketen, sonst übersprungen.
# ----------------------------------------------------------------------
needs_rag_packages = pytest.mark.skipif(
    not all(importlib.util.find_spec(m) for m in ("chromadb", "sentence_transformers", "watchdog")),
    reason="optionale RAG-Pakete nicht installiert (install.bat /full)")


@needs_rag_packages
def test_run_learning_cycle_end_to_end_with_a_real_rag(tmp_path):
    _log(
        "code", "Wie logge ich eine Interaktion?",
        "```python\nself_optimize.log_interaction(user_text, trinity_text)\n```",
    )
    (tmp_path / "empty_code").mkdir()
    rag = CodebaseRAG({
        "rag": {
            "enabled": True, "codebase_path": str(tmp_path / "empty_code"),
            "index_path": str(tmp_path / "rag_index"), "watch_enabled": False,
        },
        "memory": {"vault_path": ""},
    })
    learner = CodebaseLearner(make_settings(tmp_path), codebase_rag=rag)
    result = learner.run_learning_cycle()
    assert result["new_examples"] == 1

    hits = rag.get_relevant_context("Wie logge ich eine Interaktion?", k=1)
    assert hits and hits[0]["source"] == "interaction"
