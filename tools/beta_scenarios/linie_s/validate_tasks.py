"""Selbstprüfung des S1-Maßstabs — ohne Modell. Für jede Aufgabe:
  1. Ausgangszustand (fester Commit + Setup): das versteckte Skript muss SCHEITERN (sonst misst die Aufgabe
     nichts); bei Stufe 3 muss der rote Test wirklich rot sein.
  2. Referenzlösung aus dem Privatordner angewendet: compile, verstecktes Skript, Wirkungsprüfung, Rauchtest
     (Stufe 5) und — mit --suite — die komplette Testsuite müssen BESTEHEN (sonst ist die Aufgabe unlösbar,
     z.B. weil ein bestehender Test genau das alte Verhalten festschreibt).

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.validate_tasks [--split all] [--suite] [--tasks a,b]
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import private, s1, tasks


def _pytest_file(fixture: Path, test_file: str) -> int:
    return subprocess.run([sys.executable, "-m", "pytest", test_file, "-q", "-p", "no:cacheprovider"],
                          cwd=str(fixture), capture_output=True, text=True,
                          env={**__import__("os").environ, s1.SKIP_LIVE_ENV: "1"}).returncode


class _Solution:
    """Codegen-Ersatz: liefert die Referenzlösung als Patch — so läuft sie durch dieselbe Bewertung."""

    def __init__(self, ops: list[dict]):
        self.ops = ops

    def generate_patch(self, suggestion, prior_error=None, base_dir=None):  # noqa: ARG002
        # seit 2026-10-22 kommen Aufgaben über mehrere Dateien in EINEM Aufruf (wie in der Selbstentwicklung)
        from backend.services.code_gen_service import CodeGenService

        patch_text = ""
        for target in suggestion["target_files"]:
            mine = [op for op in self.ops if op["file"] == target]
            before = (Path(base_dir) / target).read_text(encoding="utf-8") if (Path(base_dir) / target).exists() else ""
            scratch = Path(tempfile.mkdtemp(prefix="linie-s-sol-"))
            try:
                (scratch / target).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(Path(base_dir) / target, scratch / target)
                tasks.apply_ops(scratch, mine)
                after = (scratch / target).read_text(encoding="utf-8")
            finally:
                shutil.rmtree(scratch, ignore_errors=True)
            if after != before:
                patch_text += CodeGenService._make_diff(target, before, after)
        return {"ok": True, "patch_text": patch_text, "error": None}


def validate(task: dict, base: Path, work: Path, folder: Path, run_suite: bool) -> dict:
    report = {"task": task["id"], "problems": []}
    fixture = tasks.make_fixture(task, base, work / "fixture")
    script = private.check_script(task["id"], folder)
    if script is None:
        return {**report, "problems": ["kein Prüfskript im Privatordner"]}
    if s1.run_check(script, fixture)["ok"]:
        report["problems"].append("verstecktes Skript besteht schon im Ausgangszustand")
    red_tests = [op["file"] for op in task.get("setup", []) if op["op"] == "write" and "/tests/" in op["file"]]
    if task["stage"] == 3:
        for red in red_tests:
            if _pytest_file(fixture, red) == 0:
                report["problems"].append(f"roter Test {red} ist im Ausgangszustand grün")
    ops = private.solution(task["id"], folder)
    if ops is None:
        return {**report, "problems": report["problems"] + ["keine Referenzlösung"]}
    result = s1.attempt(task, tasks.make_fixture(task, base, work / "fixture"), _Solution(ops), None,
                        folder=folder, settings={}, run_suite=run_suite)
    if not result["ok"]:
        report["problems"].append(f"Referenzlösung scheitert bei {result['step']}: {result['detail']}")
    report["checks"] = result.get("checks", {})
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", default="all", choices=("tune", "final", "all"))
    parser.add_argument("--final-set", default="final", help="Satz finaler Aufgaben im Privatordner (final, final2, …)")
    parser.add_argument("--suite", action="store_true", help="auch die komplette Testsuite (~3 min je Aufgabe)")
    parser.add_argument("--tasks", default="")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    folder = private.private_dir()
    if not private.available(folder):
        print(f"Privatordner fehlt ({folder}) — ohne versteckte Skripte gibt es nichts zu prüfen.")
        return 1
    commit, all_tasks = tasks.load(args.split, folder, args.final_set)
    wanted = {t.strip() for t in args.tasks.split(",") if t.strip()}
    selected = [t for t in all_tasks if not wanted or t["id"] in wanted]
    work = Path(tempfile.mkdtemp(prefix="linie-s-validate-"))
    reports = []
    try:
        base = tasks.build_base(commit, work / "cache")
        for task in selected:
            started = time.monotonic()
            report = validate(task, base, work, folder, args.suite)
            report["seconds"] = round(time.monotonic() - started, 1)
            reports.append(report)
            status = "OK  " if not report["problems"] else "FAIL"
            print(f"{status} {task['id']:24s} ({report['seconds']:>5} s) {'; '.join(report['problems'])}", flush=True)
    finally:
        tasks.remove_tree(work)
    failed = [r for r in reports if r["problems"]]
    print(f"\n{len(reports) - len(failed)}/{len(reports)} Aufgaben in Ordnung")
    if args.out:
        args.out.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
