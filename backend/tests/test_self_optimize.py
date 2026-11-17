"""Tests für self_optimize.py — Interaktions-Logging + Nightly-Analyse.
Nutzt monkeypatch auf die Modul-Pfade, damit NIE die echten logs/
interactions.json oder memory/optimize_queue.json des Nutzers berührt
werden."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from backend.services import self_optimize


@pytest.fixture(autouse=True)
def isolated_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(self_optimize, "INTERACTIONS_PATH", tmp_path / "interactions.json")
    monkeypatch.setattr(self_optimize, "OPTIMIZE_QUEUE_PATH", tmp_path / "optimize_queue.json")
    monkeypatch.setattr(self_optimize, "OBSERVATION_MARKER_PATH", tmp_path / "observation.json")
    yield


def test_log_interaction_round_trip():
    self_optimize.log_interaction("Hallo", "Hi!", intent="chat", source="ollama-qwen2.5:14b")
    entries = self_optimize._read_interactions()
    assert len(entries) == 1
    assert entries[0]["user_text"] == "Hallo"
    assert entries[0]["type"] == "interaction"


def test_prune_interactions_keeps_only_the_retention_window():
    """1.0 Schritt 5: logs.retention_days löscht alte Einträge; ohne lesbaren Zeitstempel bleibt ein Eintrag,
    ein Zeitstempel ohne Zeitzone gilt als UTC, 0 Tage heißt unbegrenzt."""
    now = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)
    entries = [
        {"type": "interaction", "timestamp": (now - timedelta(days=40)).isoformat(), "user_text": "alt"},
        {"type": "interaction", "timestamp": "2026-10-01T08:00:00", "user_text": "alt ohne Zone"},
        {"type": "interaction", "timestamp": (now - timedelta(days=5)).isoformat(), "user_text": "neu"},
        {"type": "interaction", "timestamp": "kaputt", "user_text": "unlesbar"},
        {"type": "state_transition", "state": "idle"},
    ]
    path = self_optimize.INTERACTIONS_PATH
    path.write_text(json.dumps(entries), encoding="utf-8")
    before = path.read_text(encoding="utf-8")
    assert self_optimize.prune_interactions(0, now=now) == 0
    assert path.read_text(encoding="utf-8") == before
    assert self_optimize.prune_interactions(30, now=now) == 2
    left = json.loads(path.read_text(encoding="utf-8"))
    assert [e.get("user_text") for e in left[:3]] == ["neu", "unlesbar", None]
    assert left[-1]["type"] == "log_retention" and left[-1]["removed"] == 2 and left[-1]["days"] == 30
    path.write_text("{kaputt", encoding="utf-8")
    assert self_optimize.prune_interactions(30, now=now) == 0
    assert path.read_text(encoding="utf-8") == "{kaputt"


def test_log_retention_scheduler_runs_only_with_a_positive_setting(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from backend import main as main_module

    assert main_module._start_log_retention_scheduler(SimpleNamespace(settings={})) is None
    assert main_module._start_log_retention_scheduler(SimpleNamespace(settings={"logs": {"retention_days": 0}})) is None
    calls = []
    monkeypatch.setattr(self_optimize, "prune_interactions", lambda days: calls.append(days))

    async def run():
        scheduler = main_module._start_log_retention_scheduler(SimpleNamespace(settings={"logs": {"retention_days": 90}}))
        try:
            for _ in range(50):
                if calls:
                    break
                await asyncio.sleep(0.05)
            return scheduler.get_job("log_retention").trigger
        finally:
            scheduler.shutdown(wait=False)

    trigger = asyncio.run(run())
    assert calls == [90.0]
    assert "hour='3'" in str(trigger)


def test_log_state_transition_is_excluded_from_last_interaction_time():
    self_optimize.log_state_transition("listening")
    assert self_optimize.get_last_interaction_time() is None  # nur echte Interaktionen zählen
    self_optimize.log_interaction("Hi", "Hallo")
    assert self_optimize.get_last_interaction_time() is not None


# ----------------------------------------------------------------------
# get_recent_interactions() — Zieldatei 10.1.4 GET /api/interactions
# ----------------------------------------------------------------------
def test_get_recent_interactions_empty_when_no_log():
    assert self_optimize.get_recent_interactions() == []


def test_get_recent_interactions_excludes_state_transitions():
    self_optimize.log_state_transition("listening")
    self_optimize.log_interaction("Hi", "Hallo")
    self_optimize.log_state_transition("idle")
    result = self_optimize.get_recent_interactions()
    assert len(result) == 1
    assert result[0]["user_text"] == "Hi"


def test_get_recent_interactions_newest_first_and_respects_limit():
    for i in range(5):
        self_optimize.log_interaction(f"Frage {i}", f"Antwort {i}")
    result = self_optimize.get_recent_interactions(limit=2)
    assert len(result) == 2
    assert result[0]["user_text"] == "Frage 4"  # neueste zuerst
    assert result[1]["user_text"] == "Frage 3"


# ----------------------------------------------------------------------
# get_recent_alerts() — Zieldatei 10.2.7 Dashboard-Alerts-Feed
# ----------------------------------------------------------------------
def test_get_recent_alerts_empty_when_no_queue():
    assert self_optimize.get_recent_alerts() == []


def test_get_recent_alerts_newest_first(monkeypatch):
    monkeypatch.setattr(self_optimize, "_read_optimize_queue", lambda: [
        {"id": "sd-1", "status": "proposed"},
        {"id": "sd-2", "status": "deployed"},
    ])
    result = self_optimize.get_recent_alerts()
    assert [a["id"] for a in result] == ["sd-2", "sd-1"]


def test_get_recent_alerts_respects_limit(monkeypatch):
    monkeypatch.setattr(self_optimize, "_read_optimize_queue", lambda: [{"id": str(i)} for i in range(20)])
    assert len(self_optimize.get_recent_alerts(limit=3)) == 3


def test_run_nightly_analysis_no_interactions_returns_none():
    assert self_optimize.run_nightly_analysis(None) is None


def test_run_nightly_analysis_without_router_uses_fallback_count_heuristic():
    self_optimize.log_interaction("a", "b", source="fallback")
    self_optimize.log_interaction("c", "d", source="ollama-qwen2.5:14b")
    suggestion = self_optimize.run_nightly_analysis(None)
    assert suggestion is not None
    assert "1 von 2" in suggestion
    queue = self_optimize._read_optimize_queue()
    assert len(queue) == 1


def test_run_nightly_analysis_without_router_and_no_fallbacks_returns_none():
    self_optimize.log_interaction("a", "b", source="ollama-qwen2.5:14b")
    assert self_optimize.run_nightly_analysis(None) is None


def test_run_nightly_analysis_with_router_uses_llm_suggestion():
    self_optimize.log_interaction("Frage", "Antwort", source="ollama-qwen2.5:14b")
    router = MagicMock()
    router.ask.return_value = {"text": "Trinity sollte den Timeout auf 60 s erhöhen."}
    suggestion = self_optimize.run_nightly_analysis(router)
    assert suggestion == "Trinity sollte den Timeout auf 60 s erhöhen."
    # STATUS.md "Bekannte Probleme": langes Transkript braucht mehr als die
    # normalen 40s Chat-Timeout — Selbstentwicklungs-Pfad bekommt mehr Zeit.
    assert router.ask.call_args.kwargs.get("extended_timeout") is True


def test_run_nightly_analysis_with_router_returning_kein_vorschlag():
    self_optimize.log_interaction("Frage", "Antwort")
    router = MagicMock()
    router.ask.return_value = {"text": "KEIN VORSCHLAG"}
    assert self_optimize.run_nightly_analysis(router) is None


# 2026-10-23 (echt im Log, live 2 von 6 Läufen mit qwen2.5:7b): das Modell antwortete auf eine Nachricht im Protokoll
# statt es zu prüfen — „Kannst du bitte mehr Kontext geben? Ich verstehe nicht, was du mit "4-5 Stunden" meinst …“
# landete als Verbesserungsvorschlag in der Warteschlange und wäre beim nächsten Kontakt vorgelesen worden.
@pytest.mark.parametrize("reply", [
    "Kannst du bitte mehr Kontext geben? Ich verstehe nicht, was du mit \"4-5 Stunden\" meinst.",
    "Kannst du bitte präzisieren, was du mit dem \"Selbstentwicklungszyklus\" meinst?",
    "Gerne! Hier ist ein Vorschlag: mehr Kontext.",
])
def test_a_chat_reply_from_the_analysis_is_never_stored_as_a_suggestion(reply):
    self_optimize.log_interaction("Das dauert 4-5 Stunden", "Okay.")
    router = MagicMock()
    router.ask.return_value = {"text": reply}
    assert self_optimize.run_nightly_analysis(router) is None
    assert self_optimize._read_optimize_queue() == []


def test_the_protocol_is_material_and_the_task_comes_after_it():
    self_optimize.log_interaction("Das dauert 4-5 Stunden", "Okay.")
    router = MagicMock()
    router.ask.return_value = {"text": "KEIN VORSCHLAG"}
    self_optimize.run_nightly_analysis(router)
    system, messages = router.ask.call_args.args[0], router.ask.call_args.args[1]
    prompt = messages[0]["content"]
    assert "nie" in system.lower() and "protokoll" in system.lower()
    assert prompt.index("PROTOKOLL") < prompt.index("Das dauert 4-5 Stunden") < prompt.index("„Trinity sollte")


def test_failed_or_finished_suggestions_are_never_offered_again():
    """Echt: nach einem roten Testlauf hätte der ProactiveAgent den verworfenen Vorschlag angeboten."""
    queue = [
        {"timestamp": "2026-10-23T14:48:10+00:00", "suggestion": "Trinity sollte X.", "mentioned": False},
        {"id": "sd-1", "timestamp": "2026-10-23T14:48:14+00:00", "suggestion": "Fügen Sie … hinzu",
         "status": "test_failed", "mentioned": False},
    ]
    self_optimize.OPTIMIZE_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    self_optimize.OPTIMIZE_QUEUE_PATH.write_text(json.dumps(queue), encoding="utf-8")
    assert self_optimize.get_pending_suggestion()["suggestion"] == "Trinity sollte X."
    for status in ("codegen_failed", "infra_failed", "rejected", "rolled_back", "expired", "deployed",
                   "discarded_after_crash"):
        queue[0]["mentioned"] = True
        queue[1]["status"] = status
        self_optimize.OPTIMIZE_QUEUE_PATH.write_text(json.dumps(queue), encoding="utf-8")
        assert self_optimize.get_pending_suggestion() is None, status


def test_an_old_chat_reply_in_the_queue_is_not_offered():
    """Der Eintrag vom 2026-10-23 14:48 liegt schon in der echten Warteschlange — ein „Vorschlag“ mit Rückfrage ist
    eine Chat-Antwort und wird nie vorgelesen (die Fallback-Heuristik „1 von 2 Antworten …“ hat keine Frage)."""
    queue = [{"timestamp": "2026-10-23T14:48:10+00:00", "mentioned": False,
              "suggestion": "Kannst du bitte mehr Kontext geben? Ich verstehe nicht, was du mit \"4-5 Stunden\" meinst."}]
    self_optimize.OPTIMIZE_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    self_optimize.OPTIMIZE_QUEUE_PATH.write_text(json.dumps(queue), encoding="utf-8")
    assert self_optimize.get_pending_suggestion() is None



# ----------------------------------------------------------------------
# Strukturierte Vorschläge (Block 5) — Sicherheits-Validierung ist der
# kritischste Teil: kein Vorschlag darf CodeGenService/Telegram erreichen,
# ohne diese Prüfung bestanden zu haben.
# ----------------------------------------------------------------------
def test_validate_target_files_accepts_real_backend_file():
    ok, reason = self_optimize.validate_target_files(["backend/services/model_router.py"])
    assert ok, reason


@pytest.mark.parametrize(
    "target_files,reason_substr",
    [
        ([], "1 bis 3"),
        # Zieldatei 4.9 (2026-10-22): bis zu drei Dateien — jede mit denselben harten Regeln
        (["backend/services/model_router.py", "backend/services/weather_service.py", "backend/services/logger.py",
          "backend/services/token_log.py"], "1 bis 3"),
        (["backend/services/weather_service.py", "backend/services/weather_service.py"], "doppelt"),
        (["backend/services/weather_service.py", "backend/tests/test_model_router.py"], "eigenen Tests"),
        (["backend/services/weather_service.py", "backend/services/self_optimize.py"], "geschützte"),
        (["../etc/passwd"], ".."),
        (["/etc/passwd"], "absolut"),
        (["electron/main.js"], "backend/"),
        (["backend/tests/test_model_router.py"], "eigenen Tests"),
        (["backend/services/self_optimize.py"], "geschützte"),
        (["backend/agents/self_dev_orchestrator.py"], "geschützte"),
        (["config/settings.json"], "backend/"),
        (["backend/services/does_not_exist_xyz.py"], "existiert nicht"),
    ],
)
def test_validate_target_files_rejects_unsafe_paths(target_files, reason_substr):
    ok, reason = self_optimize.validate_target_files(target_files)
    assert ok is False
    assert reason_substr in reason


def test_generate_structured_suggestion_none_without_router():
    self_optimize.log_interaction("a", "b")
    assert self_optimize.generate_structured_suggestion(None) is None


def test_generate_structured_suggestion_none_without_interactions():
    router = MagicMock()
    assert self_optimize.generate_structured_suggestion(router) is None
    router.ask.assert_not_called()


# Seit 2026-10-23 nur zu einem belegten Problem (test_suggestion_quality.py): eine Windows-Absage in den Interaktionen
# ist der Anlass, ihre Stelle Orchestrator._handle_windows in orchestrator.py.
ORCHESTRATOR = "backend/agents/orchestrator.py"


@pytest.fixture
def evidence(monkeypatch):
    monkeypatch.setattr(self_optimize, "_last_change", lambda rel: datetime(2020, 1, 1, tzinfo=timezone.utc))
    self_optimize.log_interaction("Öffne mir die Augen", "Diesen Windows-Befehl kann ich noch nicht ausführen.",
                                  intent="windows", source="orchestrator")


def _idea(**fields) -> str:
    idea = {"none": False, "evidence": 1, "description": "In _handle_windows nachfragen, welches Programm gemeint ist.",
            "rationale": "Häufige Absagen", "target_files": [ORCHESTRATOR], "category": "reliability", **fields}
    return json.dumps(idea, ensure_ascii=False)


def test_generate_structured_suggestion_valid_json_produces_entry(evidence):
    router = MagicMock()
    router.ask.return_value = {"text": _idea()}
    entry = self_optimize.generate_structured_suggestion(router)
    assert entry is not None
    assert entry["status"] == "proposed"
    assert entry["target_files"] == [ORCHESTRATOR]
    assert entry["category"] == "reliability"
    assert entry["id"].startswith("sd-")
    # landet auch in der normalen Queue (Kompatibilität mit ProactiveAgent)
    assert self_optimize.get_pending_suggestion()["id"] == entry["id"]
    # STATUS.md "Bekannte Probleme": langer Prompt (heute Belege samt Code) —
    # braucht mehr als die normalen 40s Chat-Timeout.
    assert router.ask.call_args.kwargs.get("extended_timeout") is True


def test_generate_structured_suggestion_rejects_unsafe_target_without_queuing(evidence):
    router = MagicMock()
    router.ask.return_value = {"text": _idea(target_files=[ORCHESTRATOR, "electron/main.js"])}
    entry = self_optimize.generate_structured_suggestion(router)
    assert entry is None
    assert self_optimize._read_optimize_queue() == []  # nichts Unsicheres gespeichert


def test_generate_structured_suggestion_none_field_returns_none(evidence):
    router = MagicMock()
    router.ask.return_value = {"text": '{"none": true}'}
    assert self_optimize.generate_structured_suggestion(router) is None
    router.ask.assert_called_once()


def test_generate_structured_suggestion_invalid_json_returns_none(evidence):
    router = MagicMock()
    router.ask.return_value = {"text": "Klar, mach ich!"}
    assert self_optimize.generate_structured_suggestion(router) is None
    router.ask.assert_called_once()


def test_generate_structured_suggestion_strips_markdown_fence(evidence):
    router = MagicMock()
    router.ask.return_value = {"text": "```json\n" + _idea(category="bugfix") + "\n```"}
    entry = self_optimize.generate_structured_suggestion(router)
    assert entry is not None


def test_get_and_update_suggestion_by_id(evidence):
    router = MagicMock()
    router.ask.return_value = {"text": _idea(category="bugfix")}
    entry = self_optimize.generate_structured_suggestion(router)

    fetched = self_optimize.get_suggestion_by_id(entry["id"])
    assert fetched["status"] == "proposed"

    ok = self_optimize.update_suggestion(entry["id"], status="testing")
    assert ok is True
    assert self_optimize.get_suggestion_by_id(entry["id"])["status"] == "testing"

    assert self_optimize.update_suggestion("does-not-exist", status="x") is False


def test_list_suggestions_by_status(evidence):
    router = MagicMock()
    router.ask.return_value = {"text": _idea(category="bugfix")}
    entry = self_optimize.generate_structured_suggestion(router)
    assert [e["id"] for e in self_optimize.list_suggestions_by_status("proposed")] == [entry["id"]]
    assert self_optimize.list_suggestions_by_status("deployed") == []


def test_get_pending_suggestion_and_mark_mentioned():
    self_optimize.log_interaction("a", "b", source="fallback")
    self_optimize.run_nightly_analysis(None)
    pending = self_optimize.get_pending_suggestion()
    assert pending is not None
    self_optimize.mark_suggestion_mentioned(pending)
    assert self_optimize.get_pending_suggestion() is None  # nichts Unerwähntes mehr übrig


# ------------------------------------------------------------------
# 48h-Beobachtungszeitraum (Zieldatei Phase 6)
# ------------------------------------------------------------------

def test_get_observation_state_none_without_marker():
    assert self_optimize.get_observation_state() is None


def test_start_observation_period_writes_fresh_state():
    self_optimize.start_observation_period()
    state = self_optimize.get_observation_state()
    assert state is not None
    assert state["asked"] is False
    assert state["crash_loop_reverted"] is False
    assert state["started_at"]  # ISO-Timestamp vorhanden


def test_mark_observation_question_asked_round_trip():
    self_optimize.start_observation_period()
    self_optimize.mark_observation_question_asked()
    assert self_optimize.get_observation_state()["asked"] is True


def test_mark_observation_question_asked_without_marker_is_noop():
    self_optimize.mark_observation_question_asked()  # kein Absturz (Regel 4)
    assert self_optimize.get_observation_state() is None


def test_cancel_observation_period_clears_state():
    self_optimize.start_observation_period()
    self_optimize.cancel_observation_period()
    assert self_optimize.get_observation_state() is None


def test_cancel_observation_period_without_marker_is_noop():
    self_optimize.cancel_observation_period()  # kein Absturz (Regel 4)
    assert self_optimize.get_observation_state() is None


# ----------------------------------------------------------------------
# C1 (2026-09-26) — wiederholte Anfragen ohne eigenen Intent -> Vorschlag new_intent
# ----------------------------------------------------------------------
PEGEL = [
    "Wie hoch ist der Pegel am Rhein in Köln?",
    "Trinity, wie hoch ist der Rhein-Pegel in Köln heute?",
    "Pegel Rhein Köln bitte",
    "Sag mir den Pegel vom Rhein in Köln",
    "Was ist der aktuelle Pegel am Rhein in Köln?",
]


def _interactions(texts, intent="chat"):
    return [{"type": "interaction", "user_text": t, "intent": intent} for t in texts]


def test_repeated_chat_requests_are_grouped_but_other_intents_and_one_offs_are_not():
    entries = _interactions(PEGEL) + _interactions(["Öffne Chrome"] * 6, intent="windows") + \
        _interactions(["Erzähl mir einen Witz über Katzen"])
    groups = self_optimize.find_repeated_requests(entries)
    assert len(groups) == 1 and groups[0]["count"] == 5 and groups[0]["examples"][0] == PEGEL[0]
    assert self_optimize.find_repeated_requests(_interactions(PEGEL[:4])) == []      # erst ab 5


class _FakeChoice:
    def __init__(self, p_yes):
        self.probabilities = {"yes": p_yes, "no": 1 - p_yes}
        self.usable = True


def test_jev_decides_when_the_words_only_partly_overlap():
    texts = ["Wie hoch ist der Pegel am Rhein in Köln?"] + ["Wasserstand Rhein Köln aktuell?"] * 4
    decisions = MagicMock()
    decisions.choose.return_value = _FakeChoice(0.9)
    assert self_optimize.find_repeated_requests(_interactions(texts), decisions)[0]["count"] == 5
    decisions.choose.return_value = _FakeChoice(0.2)
    assert self_optimize.find_repeated_requests(_interactions(texts), decisions) == []
    assert self_optimize.find_repeated_requests(_interactions(texts)) == []                  # ohne Jev: nur Wörter
    decisions.choose.reset_mock()
    self_optimize.find_repeated_requests(_interactions(texts * 10), decisions)
    assert decisions.choose.call_count <= self_optimize.NEW_INTENT_MAX_JEV_CHECKS + 1        # gedeckelt


def _new_intent_router(worth_it=True):
    router = MagicMock()
    router.ask.return_value = {"text": (
        '{"worth_it": %s, "intent_name": "Rhein-Pegel", "keywords": ["pegel", "rhein-pegel", " Köln"], '
        '"behavior": "schlägt den aktuellen Pegel in Köln bei pegelonline nach und sagt ihn an."}' % str(worth_it).lower())}
    return router


def test_a_new_intent_suggestion_enters_the_normal_approval_pipeline():
    for text in PEGEL:
        self_optimize.log_interaction(text, "Das weiß ich leider nicht genau.", intent="chat")
    router = _new_intent_router()
    entry = self_optimize.generate_new_intent_suggestion(router)
    assert entry["category"] == "new_intent" and entry["status"] == "proposed" and entry["id"].startswith("sd-")
    assert entry["target_files"] == ["backend/agents/orchestrator.py"] and entry["intent_name"] == "rhein_pegel"
    assert entry["keywords"] == ["pegel", "rhein-pegel"]                  # „ Köln“ allein fliegt raus
    assert "INTENT_KEYWORDS" in entry["description"] and "5-mal in 14 Tagen" in entry["rationale"]
    assert entry["examples"] == PEGEL
    assert router.ask.call_args.kwargs["response_format"]["required"] == ["worth_it", "intent_name", "keywords", "behavior"]
    assert self_optimize.get_suggestion_by_id(entry["id"])["category"] == "new_intent"
    assert self_optimize.generate_new_intent_suggestion(router) is None                    # nie zweimal dieselbe Gruppe


def test_no_new_intent_when_the_model_says_chat_is_enough_or_the_requests_are_old():
    for text in PEGEL:
        self_optimize.log_interaction(text, "…", intent="default")
    assert self_optimize.generate_new_intent_suggestion(_new_intent_router(worth_it=False)) is None
    assert self_optimize._read_optimize_queue() == []
    later = datetime.now(timezone.utc) + timedelta(days=15)
    assert self_optimize.generate_new_intent_suggestion(_new_intent_router(), now=later) is None
    assert self_optimize.generate_new_intent_suggestion(None) is None


def test_keywords_that_miss_the_real_requests_get_one_correction_then_no_suggestion():
    """Real gemessen (C2): „rhein pegel“/„köln wasserstand“ trafen keine der fünf Pegel-Fragen."""
    for text in PEGEL:
        self_optimize.log_interaction(text, "…", intent="chat")
    miss = '{"worth_it": true, "intent_name": "pegel", "keywords": ["rhein pegel", "köln wasserstand"], "behavior": "b"}'
    hit = '{"worth_it": true, "intent_name": "pegel", "keywords": ["pegel"], "behavior": "b"}'
    router = MagicMock()
    router.ask.side_effect = [{"text": miss}, {"text": hit}]
    entry = self_optimize.generate_new_intent_suggestion(router)
    assert entry["keywords"] == ["pegel"]
    assert "treffen nur 0 von 5" in router.ask.call_args_list[1].args[1][0]["content"]

    self_optimize.OPTIMIZE_QUEUE_PATH.unlink()
    router = MagicMock()
    router.ask.return_value = {"text": miss}
    assert self_optimize.generate_new_intent_suggestion(router) is None and router.ask.call_count == 2


def test_a_keyword_that_also_matches_other_requests_is_too_broad():
    """Real gemessen (C2): „rhein“ allein — hätte auch „Ich wandere morgen am Rhein“ gekapert."""
    for text in PEGEL:
        self_optimize.log_interaction(text, "…", intent="chat")
    self_optimize.log_interaction("Ich wandere morgen am Rhein, wie wird das Wetter?", "…", intent="chat")
    self_optimize.log_interaction("Wie ist der Rheinpegel in Köln heute?", "…", intent="chat")   # Schwester-Frage
    router = MagicMock()
    router.ask.return_value = {"text": '{"worth_it": true, "intent_name": "pegel", "keywords": ["rhein", "pegel"], '
                                       '"behavior": "b"}'}
    entry = self_optimize.generate_new_intent_suggestion(router)
    assert entry["keywords"] == ["pegel"]


# ----------------------------------------------------------------------
# 4.3 (2026-09-27) — UND-Gruppen „a+b“ und die Beispiele gelernter Intents
# ----------------------------------------------------------------------
def test_and_groups_may_have_short_parts_but_no_filler_words():
    raw = ["Köln + Pegel", "heute+pegel", "mir+köln", "ab+xy", "rhein+pegel", "rhein+pegel"]
    # „heute+pegel“ -> „pegel“ (Einzelwort-Regel: ok); „mir+köln“ -> „köln“ (zu kurz allein)
    assert self_optimize._usable_keywords(raw) == ["köln+pegel", "pegel", "rhein+pegel"]


def test_an_and_group_is_not_too_broad_where_its_single_word_would_be():
    """„rhein“ allein fliegt raus (siehe oben) — „rhein+pegel“ trifft den Wander-Satz nicht und bleibt."""
    for text in PEGEL:
        self_optimize.log_interaction(text, "…", intent="chat")
    self_optimize.log_interaction("Ich wandere morgen am Rhein, wie wird das Wetter?", "…", intent="chat")
    router = MagicMock()
    router.ask.return_value = {"text": '{"worth_it": true, "intent_name": "pegel", "keywords": ["rhein", '
                                       '"rhein + pegel"], "behavior": "b"}'}
    entry = self_optimize.generate_new_intent_suggestion(router)
    assert entry["keywords"] == ["rhein+pegel"]
    assert "ein „+“ darin ist Absicht" in entry["description"]
    assert "rhein+pegel" in router.ask.call_args.args[1][0]["content"]          # der Prompt erklärt die Gruppen


def test_learned_intent_examples_prefer_the_deployed_suggestion():
    assert self_optimize.learned_intent_examples("pegel") == []
    queue = [
        {"id": "a", "category": "new_intent", "intent_name": "pegel", "status": "deployed", "examples": ["alt"]},
        {"id": "b", "category": "new_intent", "intent_name": "pegel", "status": "rolled_back", "examples": ["neu"]},
        {"id": "c", "category": "prompt", "intent_name": "pegel", "status": "deployed", "examples": ["fremd"]},
    ]
    self_optimize.OPTIMIZE_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    self_optimize.OPTIMIZE_QUEUE_PATH.write_text(json.dumps(queue), encoding="utf-8")
    assert self_optimize.learned_intent_examples("pegel") == ["alt"]
    queue[0]["status"] = "expired"
    self_optimize.OPTIMIZE_QUEUE_PATH.write_text(json.dumps(queue), encoding="utf-8")
    assert self_optimize.learned_intent_examples("pegel") == ["neu"]
    assert self_optimize.learned_intent_examples("wetter") == []
