"""Linie S, Runner — Limiter (Zeit gestellt), Adapter (Attrappen), OpenRouter in CloudLLMService,
fortsetzbarer S1-Lauf und Bericht. Keine echten Modelle, kein Netz, keine echten Logs."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from backend.services.cloud_llm_service import PROVIDERS, CloudLLMService, CloudProviderError, _classify_sdk_error
from tools.beta_scenarios.linie_s import adapters, runner
from tools.beta_scenarios.linie_s.limiter import DailyLimitReached, PaymentRequired, RateLimiter


class Clock:
    def __init__(self, start: float = 1_800_000_000.0):
        self.now, self.slept = start, []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(round(seconds, 2))
        self.now += seconds


# ----------------------------------------------------------------------
# Limiter
# ----------------------------------------------------------------------
def test_limiter_waits_instead_of_exceeding_twenty_per_minute():
    clock = Clock()
    limiter = RateLimiter(per_minute=20, clock=clock, sleep=clock.sleep)
    for _ in range(20):
        limiter.acquire()
    assert clock.slept == []
    limiter.acquire()                       # die 21. wartet, bis die erste aus dem Fenster fällt
    assert clock.slept and 59 < clock.slept[0] <= 60.1


def test_limiter_daily_counter_survives_a_restart_and_stops_at_the_limit(tmp_path):
    clock = Clock()
    state = tmp_path / "limiter.json"
    first = RateLimiter(state, per_minute=1000, daily_limit=3, clock=clock, sleep=clock.sleep)
    first.acquire()
    first.acquire()
    second = RateLimiter(state, per_minute=1000, daily_limit=3, clock=clock, sleep=clock.sleep)
    assert second.remaining_today() == 1
    second.acquire()
    with pytest.raises(DailyLimitReached):
        second.acquire()
    clock.now += 86_400                     # neuer UTC-Tag
    assert second.remaining_today() == 3


def test_limiter_pauses_after_429_and_aborts_on_402():
    clock = Clock()
    limiter = RateLimiter(clock=clock, sleep=clock.sleep)
    limiter.on_429(retry_after=30)
    limiter.acquire()
    assert clock.slept == [30.0]
    with pytest.raises(PaymentRequired):
        RateLimiter.on_402("kein Guthaben")


# ----------------------------------------------------------------------
# OpenRouter in CloudLLMService
# ----------------------------------------------------------------------
def test_openrouter_is_known_but_never_a_general_fallback():
    assert PROVIDERS["openrouter"]["base_url"] == "https://openrouter.ai/api/v1"
    service = CloudLLMService({"api_providers": {"openrouter": {"enabled": True, "api_key": "sk-or-v1-test-123456"}}})
    assert "openrouter" not in service.priority


def test_openrouter_refuses_models_without_free_suffix_before_any_request():
    service = CloudLLMService({"api_providers": {"openrouter": {"enabled": True, "api_key": "sk-or-v1-test-123456"}}})
    service._call_openai_compatible = MagicMock()
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("openrouter", "teures/modell", [{"role": "user", "content": "hi"}])
    assert info.value.kind == "not_free"
    service._call_openai_compatible.assert_not_called()


def test_http_402_is_its_own_error_kind():
    class PaymentRequiredError(Exception):
        status_code = 402

    assert _classify_sdk_error(PaymentRequiredError("402")) == "payment_required"


# ----------------------------------------------------------------------
# Adapter
# ----------------------------------------------------------------------
def test_openrouter_adapter_only_accepts_free_models():
    with pytest.raises(ValueError):
        adapters.OpenRouterAdapter("anbieter/modell", MagicMock(), RateLimiter())


def _ok(text="FUNKTION: x"):
    return {"text": text, "usage": {"input": 100, "output": 20}}


def test_openrouter_adapter_counts_tokens_and_retries_a_429_exactly_once():
    clock = Clock()
    cloud = MagicMock()
    cloud.call_sync.side_effect = [CloudProviderError("429", kind="rate_limit"), _ok()]
    adapter = adapters.OpenRouterAdapter("x/coder:free", cloud, RateLimiter(clock=clock, sleep=clock.sleep))
    assert adapter.ask("sys", [{"role": "user", "content": "u"}]) == {"text": "FUNKTION: x", "source": "cloud-openrouter"}
    assert adapter.stats() == {"requests": 2, "input_tokens": 100, "output_tokens": 20, "errors": 1}
    assert clock.slept == [60.0]

    cloud.call_sync.side_effect = [CloudProviderError("429", kind="rate_limit")] * 2
    result = adapter.ask("sys", [{"role": "user", "content": "u"}])
    assert result["source"] == "fallback" and cloud.call_sync.call_count == 4   # kein Retry-Sturm


def test_openrouter_adapter_stops_everything_after_402():
    cloud = MagicMock()
    cloud.call_sync.side_effect = CloudProviderError("402", kind="payment_required")
    adapter = adapters.OpenRouterAdapter("x/coder:free", cloud, RateLimiter())
    assert adapter.ask("s", [])["source"] == "fallback"
    assert adapter.aborted and "402" in adapter.aborted
    adapter.ask("s", [])
    assert cloud.call_sync.call_count == 1                                   # danach keine Anfrage mehr


def test_openrouter_adapter_stops_at_the_daily_limit():
    clock = Clock()
    cloud = MagicMock()
    cloud.call_sync.return_value = _ok()
    adapter = adapters.OpenRouterAdapter("x/coder:free", cloud, RateLimiter(daily_limit=1, clock=clock, sleep=clock.sleep))
    adapter.ask("s", [])
    assert adapter.ask("s", [])["source"] == "fallback" and "Tageslimit" in adapter.aborted


def test_ollama_adapter_asks_only_its_own_model_and_never_raises(monkeypatch):
    local = MagicMock()
    local.ask.return_value = "FUNKTION: f"
    monkeypatch.setattr(adapters, "_token_entries", lambda: [])
    adapter = adapters.OllamaAdapter("qwen2.5:7b", {}, local=local)
    assert adapter.ask("sys", [{"role": "user", "content": "u"}], task_type="code", extended_timeout=True) == \
        {"text": "FUNKTION: f", "source": "ollama-qwen2.5:7b"}
    assert local.ask.call_args.args[0] == "qwen2.5:7b"
    local.ask.side_effect = RuntimeError("Ollama weg")
    assert adapter.ask("sys", [])["source"] == "fallback" and adapter.stats()["errors"] == 1


def test_free_model_list_and_big_coders():
    listing = {"data": [
        {"id": "qwen/qwen3-coder-480b-a35b:free", "name": "Qwen3 Coder 480B A35B (free)", "context_length": 262144},
        {"id": "small/coder-7b:free", "name": "Small Coder 7B", "context_length": 32000},
        {"id": "meta/llama-3.3-70b-instruct:free", "name": "Llama 3.3 70B", "context_length": 131072},
        {"id": "teuer/coder-500b", "name": "Kostet Geld"},
    ]}
    listed = adapters.free_models(fetch=lambda: listing)
    assert [m["id"] for m in listed] == ["meta/llama-3.3-70b-instruct:free", "qwen/qwen3-coder-480b-a35b:free",
                                         "small/coder-7b:free"]
    assert [m["id"] for m in adapters.big_free_coders(listed)] == ["qwen/qwen3-coder-480b-a35b:free"]
    assert [m["id"] for m in adapters.big_free_generalists(listed)] == ["meta/llama-3.3-70b-instruct:free"]
    unsized = adapters.free_models(fetch=lambda: {"data": [{"id": "poolside/laguna-s-2.1:free", "name": "Laguna S"}]})
    assert [m["id"] for m in adapters.big_free_coders(unsized)] == ["poolside/laguna-s-2.1:free"]   # nicht aussortieren
    assert adapters.parameters_b({"id": "x/no-size:free"}) is None


# ----------------------------------------------------------------------
# Runner: fortsetzbarer S1-Lauf, Bericht, Phasen-Sperre
# ----------------------------------------------------------------------
def test_candidates_file_runs_only_a_in_phase_one():
    candidates = runner.load_candidates()["candidates"]
    assert [k for k, c in candidates.items() if c["phase"] == 1] == ["A"]
    assert candidates["A"]["model"] == "qwen2.5:7b" and runner.load_candidates()["judge"] != "qwen2.5:7b"


def test_run_s1_skips_finished_runs_and_saves_after_each(tmp_path, monkeypatch):
    out = tmp_path / "s1.json"
    out.write_text(json.dumps([{"task": "a", "run": 1, "stage": 1, "after_repair": True}]), encoding="utf-8")
    calls = []

    def fake_evaluate(task, factory, base, work, **kwargs):
        calls.append(task["id"])
        return {"task": task["id"], "stage": 1, "first_try": True, "after_repair": True, "seconds": 1.0,
                "failure": None}

    monkeypatch.setattr(runner.s1, "evaluate", fake_evaluate)
    monkeypatch.setattr(runner.tasks, "build_base", lambda commit, cache: tmp_path)
    monkeypatch.setattr(runner, "WORK_ROOT", tmp_path / "work")
    records = runner.run_s1(MagicMock(aborted=None), [{"id": "a"}, {"id": "b"}], 2, out, "abc", None, {}, False)
    assert calls == ["b", "a", "b"]
    assert len(json.loads(out.read_text(encoding="utf-8"))) == 4 == len(records)


def test_run_s1_stops_when_the_adapter_aborted(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.tasks, "build_base", lambda commit, cache: tmp_path)
    monkeypatch.setattr(runner.s1, "evaluate", MagicMock(side_effect=AssertionError("darf nicht laufen")))
    records = runner.run_s1(MagicMock(aborted="HTTP 402"), [{"id": "a"}], 1, tmp_path / "s1.json", "abc", None, {},
                            False)
    assert records == []


def _s1_record(task, stage, first, repair, failure=None):
    return {"task": task, "stage": stage, "run": 1, "first_try": first, "after_repair": repair, "seconds": 10.0,
            "input_tokens": 1000, "output_tokens": 100, "failure": failure}


def test_report_has_stage_table_totals_and_failure_reasons(tmp_path):
    records = [_s1_record("a", 1, True, True), _s1_record("b", 1, False, True),
               _s1_record("c", 4, False, False, "codegen: genau 1 Zieldatei"), _s1_record("d", 5, False, False, "probe: x")]
    meta = {"candidate": "A", "model": {"model": "qwen2.5:7b"}, "commit": "a" * 40, "fixed_commit": "b" * 40,
            "date": datetime.now(timezone.utc).isoformat(), "private_available": True}
    runner.write_report(tmp_path, meta, records, None, None, {"total": 3, "big_coders": []})
    report = (tmp_path / "bericht.md").read_text(encoding="utf-8")
    assert "| 1 neue Funktion samt Aufruf | 2 | 1/2 | 2/2 |" in report
    assert "| **gesamt** | 4 | **25%** | **50%** |" in report
    assert "codegen 1×" in report and "probe 1×" in report
    assert "Coder ab 30B oder ohne Größenangabe" in report and "- keine" in report


def test_main_refuses_phase_two_candidates_without_release(capsys):
    import sys

    argv = sys.argv
    sys.argv = ["runner", "--candidate", "B"]
    try:
        assert runner.main() == 2
    finally:
        sys.argv = argv
    assert "Phase 2" in capsys.readouterr().out


def test_gated_adapter_cleans_restores_and_counts_blocked_conversations():
    from backend.services.data_gate import DataGate

    inner = MagicMock(model="qwen2.5:7b", last_text="roh")
    inner.ask.return_value = {"text": "FUNKTION: gruss für <NAME_1>", "source": "ollama-qwen2.5:7b"}
    gated = adapters.GatedAdapter(inner, DataGate({"data_gate": {"private_terms": ["Erika"]}},
                                                  log_fn=lambda *a, **k: None))
    result = gated.ask("sys", [{"role": "user", "content": "Erika will sk-or-v1-" + "ab" * 20}], task_type="code")
    sent = inner.ask.call_args.args[1][0]["content"]
    assert "Erika" not in sent and "sk-or-v1-" not in sent
    assert result["text"] == "FUNKTION: gruss für Erika" and gated.last_text == "roh"
    assert gated.redactions["name"] == 1 and gated.redactions["schluessel"] == 1
    assert gated.ask("sys", [{"role": "user", "content": "hallo"}], task_type="chat")["source"] == "fallback"
    assert gated.blocked == 1 and inner.ask.call_count == 1


# ----------------------------------------------------------------------
# Finale Aufgaben: einmal je Kandidat (Zieldatei "Finale nie zum Einstellen benutzen")
# ----------------------------------------------------------------------
def test_final_evaluation_is_recorded_per_candidate(tmp_path):
    from tools.beta_scenarios.linie_s import private

    assert private.final_evaluations(tmp_path) == {}
    private.record_final_evaluation("B", "poolside/laguna-s-2.1:free", "2026-10-22", "results/x", tmp_path)
    private.record_final_evaluation("A", "qwen2.5:7b", "2026-10-22", "results/y", tmp_path)
    done = private.final_evaluations(tmp_path)
    assert set(done) == {"A", "B"} and done["B"]["model"] == "poolside/laguna-s-2.1:free"
    (tmp_path / "final" / "evaluated.json").write_text("kaputt", encoding="utf-8")
    assert private.final_evaluations(tmp_path) == {}


def test_unseen_s2_questions_come_from_the_private_folder_once_per_candidate(tmp_path, monkeypatch, capsys):
    """2026-10-25: Kriterium „< 1 erfunden pro 20“ an ungesehenen Fragen — Satz im Privatordner, einmal je Kandidat."""
    import sys

    from tools.beta_scenarios.linie_s import private

    monkeypatch.setenv("TRINITY_BENCHMARK_PRIVATE", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["runner", "--candidate", "A", "--suite", "s2", "--split", "final"])
    assert runner.main() == 2 and "Kein finaler S2-Satz" in capsys.readouterr().out
    (tmp_path / private.S2_FINAL_SET).mkdir()
    (tmp_path / private.S2_FINAL_SET / "questions.json").write_text(json.dumps({
        "groups": {"selbst": "Selbstfragen"},
        "questions": [{"id": "f1", "group": "selbst", "source": "synthetisch", "turns": ["Wer bist du?"],
                       "expect": {"self": True}}]}), encoding="utf-8")
    assert private.s2_final_questions(tmp_path) == tmp_path / "s2_final" / "questions.json"
    assert [q["id"] for q in runner.s2.load_questions(private.s2_final_questions(tmp_path))] == ["f1"]
    private.record_final_evaluation("A", "qwen2.5:7b", "2026-10-25", "x", tmp_path, private.S2_FINAL_SET)
    assert runner.main() == 2 and "schon gesehen" in capsys.readouterr().out


def test_fugu_export_turns_runs_into_quality_scores_fugu_can_read(tmp_path):
    from backend.services.fugu_router import collect_samples
    from tools.beta_scenarios.linie_s import fugu_export, tasks

    task_id = tasks.load("tune")[1][0]["id"]
    folder = tmp_path / "B"
    folder.mkdir()
    (folder / "meta.json").write_text(json.dumps({"model": {"provider": "openrouter", "model": "x/coder:free"}}),
                                      encoding="utf-8")
    runs = [{"task": task_id, "split": "tune", "first_try": ft, "after_repair": ar, "run": i, "finished": ""}
            for i, (ft, ar) in enumerate([(True, True), (False, True), (False, False)], start=1)]
    (folder / "s1.json").write_text(json.dumps(runs), encoding="utf-8")
    entries = fugu_export.export([folder])
    assert [e["score"] for e in entries] == [5, 3, 1] and {e["arm"] for e in entries} == {"cloud:openrouter:x/coder:free"}
    samples = collect_samples(entries)
    assert [round(s.reward, 2) for s in samples] == [1.0, 0.5, 0.0] and samples[0].kind == "verifier"
    (folder / "meta.json").write_text(json.dumps({"model": {}, "split": "final"}), encoding="utf-8")
    with pytest.raises(ValueError):
        fugu_export.export([folder])


def test_the_runner_deletes_its_sandboxes_with_key_copies_unless_asked_to_keep_them():
    """2026-10-29 (echt): nach einem S2-Lauf lagen runner-box und s2-box samt settings.json-Kopien in %TEMP%."""
    source = (Path(__file__).resolve().parents[2] / "tools" / "beta_scenarios" / "linie_s" / "runner.py").read_text(
        encoding="utf-8")
    assert '"--keep-box"' in source and 'for leftover in (box, WORK_ROOT / "s2-box"):' in source
    assert "shutil.rmtree(leftover, ignore_errors=True)" in source
