"""Wirkungs-Benchmark (2026-10-25): Auswertung und ein Lauf mit Attrappen — kein Modell, kein Worktree."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from backend.services import self_optimize
from tools.beta_scenarios.linie_s import suggest_bench as bench

EVIDENCE = {"key": "herausforderung:befehl-windows:backend/agents/orchestrator.py:classify_intent",
            "kind": "herausforderung", "challenges": ["b03", "b10"]}


def test_cause_and_summary():
    assert bench.cause_of(EVIDENCE) == "befehl-windows" and bench.cause_of({}) == ""
    records = [
        {"cause": "x", "lauf": 1, "vorschlag": {"description": "a"}, "status": "awaiting_approval",
         "tests": {"failed": 0, "total": 9}, "precheck": {"passed": True, "regressions": ["a08"]}, "wirksam": True,
         "sekunden": 60},
        {"cause": "x", "lauf": 2, "vorschlag": {"description": "b"}, "status": "codegen_failed", "wirksam": False,
         "sekunden": 30},
        {"cause": "y", "lauf": 1, "vorschlag": None, "wirksam": False, "sekunden": 6},
    ]
    s = bench.summarize(records)
    assert (s["laeufe"], s["vorschlag"], s["code"], s["tests_gruen"], s["anlass_bestanden"], s["wirksam"],
            s["rueckschritte"]) == (3, 2, 1, 1, 1, 1, 1)
    text = bench.report({"date": "2026-10-25T12:00:00", "evidence_run": "lauf", "commit": "abcdef1"}, records)
    assert "**Wirksam bis zur Genehmigung: 1 von 3**" in text and "| x | 2 | 2 | 1 | 1 | 1 | 1 | 1 |" in text


def test_saved_results_carry_no_personal_names(tmp_path):
    data = [{"tests": {"output_tail": "C:\\Users\\Erika\\trinity\\venv\\x.py"}, "anfrage": ["von Erika umsetzen"], "n": 3}]
    assert bench.anonymized(data, {"Erika"}) == [{"tests": {"output_tail": "C:\\Users\\[Nutzer]\\trinity\\venv\\x.py"},
                                                  "anfrage": ["von [Nutzer] umsetzen"], "n": 3}]


def test_one_run_uses_only_its_evidence_and_leaves_no_worktree(tmp_path, monkeypatch):
    monkeypatch.setattr(self_optimize, "OPTIMIZE_QUEUE_PATH", tmp_path / "queue.json")
    other = {**EVIDENCE, "key": "herausforderung:e05:backend/services/model_router.py:self_facts"}
    monkeypatch.setattr(self_optimize, "collect_evidence", lambda now=None, days=14: [other, EVIDENCE])
    seen = {}

    def generate(model_router, planner):
        seen["evidence"] = self_optimize.collect_evidence()
        return {"id": "sd-1", "description": "Muster „mach … auf“ erkennen", "target_files": ["x.py"],
                "planned_by": "groq:openai/gpt-oss-120b"}

    monkeypatch.setattr(self_optimize, "generate_structured_suggestion", generate)
    monkeypatch.setattr(self_optimize, "get_suggestion_by_id", lambda sid: {
        "status": "awaiting_approval", "test": {"backend_pytest": {"failed": 0, "total": 5}},
        "challenge_precheck": {"available": True, "passed": True}})
    telegram = bench.FakeTelegram()
    orch = SimpleNamespace(_generate_applicable_patch=lambda s, wt: "diff", git_workspace=MagicMock())

    def pipeline(suggestion_id):
        orch._generate_applicable_patch({}, "wt")
        telegram.send_approval_request(suggestion_id, "🔧 Vorschlag …")

    orch._run_pipeline = pipeline
    pipe = SimpleNamespace(router=MagicMock(), planner=MagicMock(), orch=orch, telegram=telegram)
    record = bench.run_once(pipe, EVIDENCE, 1)
    assert seen["evidence"] == [EVIDENCE]                                    # nur der gewählte Beleg
    assert record["wirksam"] and record["patch"] == "diff" and record["anfrage"].startswith("🔧")
    orch.git_workspace.discard_worktree.assert_called_once_with("sd-1")       # kein Worktree bleibt liegen
    assert self_optimize.collect_evidence() == [other, EVIDENCE]             # danach wieder wie vorher
    assert telegram.clear_approval_buttons("x") is None                      # alles andere: still
