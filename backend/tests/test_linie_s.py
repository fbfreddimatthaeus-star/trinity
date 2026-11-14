"""Linie S (tools/beta_scenarios/linie_s/) — Maßstab-Schutz, Privatordner, Aufgaben, Fixture, Bewertung.
Keine echten Modelle, keine echten Logs: Wegwerf-Git-Repos und Attrappen."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from backend.services import self_optimize
from backend.services.code_gen_service import CodeGenService
from backend.services.codebase_rag import CodebaseRAG
from tools.beta_scenarios.linie_s import private, s1, tasks

PROJECT_ROOT = Path(__file__).resolve().parents[2]


# ----------------------------------------------------------------------
# Maßstab-Schutz: Selbstentwicklung und Codebase-RAG sehen den Benchmark nie
# ----------------------------------------------------------------------
@pytest.mark.parametrize("path", [
    "tools/beta_scenarios/linie_s/runner.py",
    "tools\\beta_scenarios\\linie_s\\tasks_tune.json",
    "TOOLS/Beta_Scenarios/Linie_S/s1.py",
    "C:\\Users\\jemand\\trinity-benchmark-private\\checks\\s1_x.py",
    "../trinity-benchmark-private/final/tasks_final.json",
])
def test_self_dev_rejects_every_benchmark_target(path):
    ok, reason = self_optimize.validate_target_files([path])
    assert ok is False
    assert "Benchmark" in reason


def test_self_dev_still_accepts_normal_backend_files():
    assert self_optimize.validate_target_files(["backend/services/model_router.py"]) == (True, "ok")


def test_codebase_rag_never_indexes_the_benchmark_even_without_extra_skip_dirs(tmp_path):
    for rel in ("backend/a.py", "tools/beta_scenarios/linie_s/s1.py", "trinity-benchmark-private/checks/x.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x = 1\n", encoding="utf-8")
    rag = CodebaseRAG({"rag": {"enabled": False, "extra_skip_dirs": []}, "memory": {"vault_path": ""}})
    found = {p.relative_to(tmp_path).as_posix() for p in rag._discover_files(tmp_path)}
    assert found == {"backend/a.py"}


# ----------------------------------------------------------------------
# Privatordner
# ----------------------------------------------------------------------
def test_private_dir_defaults_to_the_user_profile(monkeypatch, tmp_path):
    monkeypatch.delenv(private.ENV_VAR, raising=False)
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert private.private_dir() == tmp_path / "trinity-benchmark-private"


def test_private_dir_can_be_overridden(monkeypatch, tmp_path):
    monkeypatch.setenv(private.ENV_VAR, str(tmp_path / "anders"))
    assert private.private_dir() == tmp_path / "anders"


def test_private_dir_inside_repo_or_vault_is_refused(monkeypatch, tmp_path):
    monkeypatch.setenv(private.ENV_VAR, str(PROJECT_ROOT / "tools" / "geheim"))
    with pytest.raises(private.PrivateDirError):
        private.private_dir()
    monkeypatch.setenv(private.ENV_VAR, str(tmp_path / "vault" / "geheim"))
    with pytest.raises(private.PrivateDirError):
        private.private_dir(vault_path=str(tmp_path / "vault"))


def test_missing_private_dir_means_only_open_tasks(monkeypatch, tmp_path):
    monkeypatch.setenv(private.ENV_VAR, str(tmp_path / "gibtsnicht"))
    assert private.available() is False
    assert private.final_tasks() == []
    assert private.check_script("s1_format_duration") is None
    commit, open_tasks = tasks.load("all")
    assert len(commit) == 40
    assert open_tasks and all(t["split"] == "tune" for t in open_tasks)


def test_final_tasks_come_from_the_private_dir(monkeypatch, tmp_path):
    (tmp_path / "final").mkdir()
    final = {"id": "s1_geheim", "stage": 1, "split": "final", "targets": ["backend/x.py"], "description": "d"}
    (tmp_path / "final" / "tasks_final.json").write_text(json.dumps({"tasks": [final]}), encoding="utf-8")
    monkeypatch.setenv(private.ENV_VAR, str(tmp_path))
    _, only_final = tasks.load("final")
    assert [t["id"] for t in only_final] == ["s1_geheim"]


# ----------------------------------------------------------------------
# Aufgaben
# ----------------------------------------------------------------------
def test_open_task_file_has_sixteen_tune_tasks_over_all_six_stages():
    data = tasks.load_tune()
    assert len(data["tasks"]) == 16
    assert {t["stage"] for t in data["tasks"]} == set(range(1, 7))
    assert all(t["split"] == "tune" for t in data["tasks"])
    assert not any("check" in t or "solution" in t for t in data["tasks"])   # versteckt bleibt versteckt


@pytest.mark.parametrize("broken, message", [
    ({"stage": 4, "targets": ["backend/a.py"]}, "zwei Zieldateien"),
    ({"stage": 1, "targets": ["backend/a.py", "backend/b.py"]}, "mehrere"),
    ({"stage": 5}, "intent"),
    ({"stage": 9}, "Stufe"),
    ({"split": "geheim"}, "split"),
    ({"setup": [{"op": "delete", "file": "x"}]}, "Setup"),
])
def test_broken_tasks_are_rejected_when_loading(broken, message):
    task = {"id": "t", "stage": 1, "split": "tune", "targets": ["backend/a.py"], "description": "d", **broken}
    with pytest.raises(tasks.TaskError, match=message):
        tasks.validate(task)


def test_apply_ops_keeps_crlf_and_insists_on_one_match(tmp_path):
    (tmp_path / "a.py").write_bytes(b"x = 1\r\ny = 2\r\n")
    tasks.apply_ops(tmp_path, [{"op": "replace", "file": "a.py", "old": "x = 1\ny", "new": "x = 3\ny"}])
    assert (tmp_path / "a.py").read_bytes() == b"x = 3\r\ny = 2\r\n"
    with pytest.raises(tasks.TaskError):
        tasks.apply_ops(tmp_path, [{"op": "replace", "file": "a.py", "old": "gibt es nicht", "new": ""}])


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def source_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "backend").mkdir(parents=True)
    (repo / "backend" / "mod.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (repo / "tools" / "beta_scenarios" / "linie_s").mkdir(parents=True)
    (repo / "tools" / "beta_scenarios" / "linie_s" / "geheim.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def test_fixture_is_the_fixed_commit_plus_setup_without_the_benchmark(source_repo, tmp_path):
    base = tasks.build_base("HEAD", tmp_path / "cache", repo=source_repo)
    assert (base / "backend" / "mod.py").is_file()
    assert not (base / "tools" / "beta_scenarios" / "linie_s").exists()
    assert tasks.build_base("HEAD", tmp_path / "cache", repo=source_repo) == base     # zwischengespeichert
    task = {"id": "t", "setup": [{"op": "write", "file": "backend/tests/test_rot.py", "content": "x"}]}
    fixture = tasks.make_fixture(task, base, tmp_path / "fixture")
    assert (fixture / "backend" / "tests" / "test_rot.py").read_text() == "x"
    assert _git(fixture, "status", "--porcelain") == ""          # Setup ist der HEAD-Stand (für change_check)
    fixture = tasks.make_fixture(task, base, tmp_path / "fixture")  # Neubau trotz schreibgeschützter Git-Objekte
    assert (fixture / ".git").is_dir()


# ----------------------------------------------------------------------
# Bewertung (s1.attempt / s1.evaluate) mit einem Codegen-Ersatz
# ----------------------------------------------------------------------
class FakeCodegen:
    def __init__(self, new_source: str | None, error: str = "kaputt", retryable: bool = True):
        self.new_source, self.error, self.retryable = new_source, error, retryable
        self.prior_errors = []

    def generate_patch(self, suggestion, prior_error=None, base_dir=None):
        self.prior_errors.append(prior_error)
        if self.new_source is None:
            return {"ok": False, "patch_text": None, "error": self.error, "retryable": self.retryable}
        target = suggestion["target_files"][0]
        before = (Path(base_dir) / target).read_text(encoding="utf-8")
        return {"ok": True, "patch_text": CodeGenService._make_diff(target, before, self.new_source), "error": None}


@pytest.fixture
def bench(source_repo, tmp_path):
    folder = tmp_path / "privat"
    (folder / "checks").mkdir(parents=True)
    (folder / "checks" / "t.py").write_text(
        "import json\nfrom backend.mod import f\nprint(json.dumps({'wert': f()}))\nassert f() == 2, 'GEHEIMER HINWEIS'\n",
        encoding="utf-8")
    base = tasks.build_base("HEAD", tmp_path / "cache", repo=source_repo)
    task = {"id": "t", "stage": 2, "split": "tune", "targets": ["backend/mod.py"], "description": "f soll 2 liefern"}
    return task, base, folder


def test_correct_change_passes_on_the_first_try(bench, tmp_path):
    task, base, folder = bench
    codegen = FakeCodegen("def f():\n    return 2\n")
    result = s1.evaluate(task, lambda: codegen, base, tmp_path / "w", folder=folder, run_suite=False)
    assert result["first_try"] and result["after_repair"] and result["verified"]
    assert result["attempts"][0]["checks"]["hidden"] == {"ok": True, "wert": 2}
    assert result["attempts"][0]["checks"]["change_check"] == "ok"


def test_wrong_behaviour_gets_one_repair_without_leaking_the_hidden_check(bench, tmp_path):
    task, base, folder = bench
    codegen = FakeCodegen("def f():\n    return 3\n")
    result = s1.evaluate(task, lambda: codegen, base, tmp_path / "w", folder=folder, run_suite=False)
    assert not result["first_try"] and not result["after_repair"]
    assert result["failure"].startswith("hidden")
    assert codegen.prior_errors == [None, s1.HIDDEN_FEEDBACK]
    assert "GEHEIM" not in s1.HIDDEN_FEEDBACK


def test_no_repair_when_the_model_did_not_answer(bench, tmp_path):
    task, base, folder = bench
    codegen = FakeCodegen(None, error="keine Antwort vom Modell (Zeitlimit?)", retryable=False)
    result = s1.evaluate(task, lambda: codegen, base, tmp_path / "w", folder=folder, run_suite=False)
    assert len(result["attempts"]) == 1 and result["failure"].startswith("codegen")


def test_unused_new_function_fails_the_effect_check(bench, tmp_path):
    task, base, folder = bench
    (folder / "checks" / "t.py").write_text("pass\n", encoding="utf-8")
    codegen = FakeCodegen("def f():\n    return 1\n\n\ndef nie_benutzt():\n    return 0\n")
    result = s1.evaluate(task, lambda: codegen, base, tmp_path / "w", folder=folder, run_suite=False, repair=False)
    assert result["failure"].startswith("change_check") and "nie_benutzt" in result["failure"]


def test_without_private_dir_a_pass_is_marked_unverified(bench, tmp_path):
    task, base, _ = bench
    codegen = FakeCodegen("def f():\n    return 2\n")
    result = s1.evaluate(task, lambda: codegen, base, tmp_path / "w", folder=None, run_suite=False)
    assert result["first_try"] and result["verified"] is False


def test_usage_counter_difference_is_reported(bench, tmp_path):
    task, base, folder = bench
    counts = iter([{"requests": 3, "input_tokens": 100, "output_tokens": 10},
                   {"requests": 5, "input_tokens": 400, "output_tokens": 30}])
    result = s1.evaluate(task, lambda: FakeCodegen("def f():\n    return 2\n"), base, tmp_path / "w",
                         folder=folder, run_suite=False, counter=lambda: next(counts))
    assert (result["requests"], result["input_tokens"], result["output_tokens"]) == (2, 300, 20)
