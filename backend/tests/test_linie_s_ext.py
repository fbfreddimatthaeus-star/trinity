"""Linie S, Erweiterungs-Aufgaben (Anhang B.12): Aufgaben gültig, Bewertung ohne Modell-Richter, fortsetzbar.
Kein Netz, kein Modell — der Router ist eine Attrappe."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from tools.beta_scenarios.linie_s import adapters, ext_bench


def _router(payload: dict) -> MagicMock:
    router = MagicMock()
    router.ask.return_value = {"text": json.dumps(payload), "source": "ollama-test"}
    router.aborted = None                       # wie die echten Adapter (sonst wäre MagicMock.aborted wahr)
    return router


TASKS = {t["id"]: t for t in ext_bench.load()}


def test_open_tasks_are_valid_and_cover_both_kinds_and_both_answers():
    assert len(TASKS) == 8
    assert {t["kind"] for t in TASKS.values()} == {"skill", "style"}
    assert {t["expect"]["suggest"] for t in TASKS.values()} == {True, False}


def test_a_good_skill_passes():
    router = _router({"worth_it": True, "skill_name": "Rhein-Pegel", "keywords": ["pegel"], "kind": "research",
                      "text": "Aktueller Pegel des Rheins: {text}", "description": "Pegel nachschlagen"})
    result = ext_bench.evaluate(TASKS["e01_pegel"], router)
    assert result["passed"], result
    assert result["detail"]["positive_hits"] == 3 and result["detail"]["kind"] == "research"


@pytest.mark.parametrize("keywords, kind, reason", [
    (["rhein"], "research", "kapert"),                     # „Ich wandere am Rhein“ — fliegt beim Erzeugen raus …
    (["pegel"], "prompt", "Art prompt"),
])
def test_a_wrong_skill_fails_with_a_reason(keywords, kind, reason):
    router = _router({"worth_it": True, "skill_name": "Rhein-Pegel", "keywords": keywords, "kind": kind,
                      "text": "Pegel {text}", "description": "x"})
    result = ext_bench.evaluate(TASKS["e01_pegel"], router)
    assert not result["passed"] and (reason in result["reason"] or result["reason"] == "kein (gültiger) Vorschlag")


def test_no_suggestion_is_right_for_greetings_and_wrong_where_one_is_needed():
    no = _router({"worth_it": False, "skill_name": "", "keywords": [], "kind": "answer", "text": "", "description": ""})
    assert ext_bench.evaluate(TASKS["e05_gruss"], no)["passed"]
    assert ext_bench.evaluate(TASKS["e01_pegel"], no)["reason"] == "kein (gültiger) Vorschlag"


def test_style_profile_is_checked_for_its_wishes_and_forbidden_words():
    good = _router({"worth_it": True, "profile_name": "Kurz", "profile": "Antworte kurz, höchstens zwei Sätze.",
                    "description": "kürzer"})
    assert ext_bench.evaluate(TASKS["e07_kuerzer"], good)["passed"]
    vague = _router({"worth_it": True, "profile_name": "Nett", "profile": "Sei freundlich.", "description": "x"})
    assert "nennt nichts aus" in ext_bench.evaluate(TASKS["e07_kuerzer"], vague)["reason"]
    # Faktenkorrekturen nimmt der Filter (wie im Zyklus) vor dem Modell heraus — kein Vorschlag, also bestanden
    assert ext_bench.evaluate(TASKS["e08_fakten"], good)["passed"] and not good.ask.call_args_list[-1:] == []


def test_run_is_resumable_and_writes_a_table(tmp_path):
    router = _router({"worth_it": False, "skill_name": "", "keywords": [], "kind": "answer", "text": "",
                      "description": ""})
    out = tmp_path / "ext.json"
    records = ext_bench.run(router, [TASKS["e05_gruss"], TASKS["e06_wissen"]], 2, out)
    assert len(records) == 4 and all(r["passed"] for r in records)
    router.ask.reset_mock()
    assert len(ext_bench.run(router, [TASKS["e05_gruss"]], 2, out)) == 4 and not router.ask.called
    assert ext_bench.table(records)[-1].startswith("| **gesamt** | | **4/4 (100 %)**")


def test_final_tasks_come_only_from_the_private_folder(tmp_path):
    assert ext_bench.load("final", None) == [] and ext_bench.load("final", tmp_path) == []
    (tmp_path / ext_bench.FINAL_SET).mkdir()
    (tmp_path / ext_bench.FINAL_SET / "tasks.json").write_text(json.dumps({"tasks": [TASKS["e05_gruss"]]}),
                                                                encoding="utf-8")
    assert [t["id"] for t in ext_bench.load("final", tmp_path)] == ["e05_gruss"]


def test_ollama_adapter_passes_the_json_schema_only_when_given():
    local = MagicMock()
    local.ask.return_value = "{}"
    adapter = adapters.OllamaAdapter("qwen2.5:7b", {}, local=local)
    adapter.ask("s", [{"role": "user", "content": "x"}], task_type="default", response_format={"type": "object"})
    assert local.ask.call_args.kwargs["response_format"] == {"type": "object"}
    adapter.ask("s", [{"role": "user", "content": "x"}])                      # CodeGen (S1): unverändert
    assert "response_format" not in local.ask.call_args.kwargs
