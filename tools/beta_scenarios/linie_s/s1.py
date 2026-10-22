"""S1-Bewertung — ohne Modell als Richter (TRINITY_Zieldatei.md, Linie S, Teil 1, Punkt 3).

Ein Versuch an einer Aufgabe, in dieser Reihenfolge (billig zuerst, die ~3-min-Suite zuletzt):
  1. codegen      CodeGenService.generate_patch() je Zieldatei — derselbe Dienst wie in der echten
                  Selbstentwicklung; Stufe 4 ruft ihn für beide Dateien nacheinander auf
  2. apply        `git apply` in der Fixture
  3. compile      compile() jeder Zieldatei
  4. hidden       verstecktes Verhaltensskript aus dem Privatordner (eigener Prozess)
  5. change_check Wirkungsprüfung wie in der Pipeline (nicht für Stufe 6: Testfunktionen ruft pytest auf)
  6. probe        Rauchtest für neue Intents (nur Stufe 5)
  7. suite        komplette Backend-Testsuite in der Fixture (ohne Live-Modell-Test)
Schlägt ein Schritt fehl, gibt es EINEN Reparaturversuch auf frischer Fixture: das Modell bekommt die
Fehlermeldung — beim versteckten Skript nur einen allgemeinen Satz, sonst verriete die Meldung den
Maßstab. Kein Reparaturversuch, wenn das Modell gar nicht geantwortet hat (Zeitlimit), wie in der Pipeline.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from . import private, tasks

HIDDEN_FEEDBACK = ("Die Änderung tut noch nicht, was die Beschreibung verlangt (Verhaltensprüfung nicht "
                   "bestanden). Lies die Beschreibung noch einmal genau und setze sie vollständig um.")
CHECK_TIMEOUT_SECONDS = 300
SKIP_LIVE_ENV = "TRINITY_SKIP_LIVE_MODEL_TESTS"


def _fail(step: str, detail: str, feedback: str | None = None, retryable: bool = True) -> dict:
    return {"ok": False, "step": step, "detail": detail[:400], "feedback": (feedback or detail)[:1500],
            "retryable": retryable}


def run_check(script: Path, fixture: Path, timeout: float = CHECK_TIMEOUT_SECONDS) -> dict:
    """Verstecktes Skript im Fixture-Ordner. Exit 0 = bestanden; eine JSON-Zeile am Ende der Ausgabe
    darf Zusatzwerte liefern (Stufe 6: wie viele Mutanten der neue Test erkannt hat)."""
    env = {**os.environ, "PYTHONPATH": str(fixture), "PYTHONIOENCODING": "utf-8", SKIP_LIVE_ENV: "1"}
    try:
        result = subprocess.run([sys.executable, str(script)], cwd=str(fixture), capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return {"ok": False, "detail": f"Prüfskript nach {timeout:.0f} s abgebrochen", "extra": {}}
    extra: dict[str, Any] = {}
    lines = [line for line in (result.stdout or "").splitlines() if line.strip()]
    if lines:
        try:
            parsed = json.loads(lines[-1])
            extra = parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            pass
    tail = ((result.stderr or "") + (result.stdout or "")).strip().splitlines()[-2:] or [""]
    return {"ok": result.returncode == 0, "detail": "" if result.returncode == 0 else " | ".join(tail)[:300],
            "extra": extra}


def _suggestion(task: dict, targets: list[str]) -> dict:
    suggestion = {"description": task["description"], "rationale": f"Linie-S-Benchmark, Aufgabe {task['id']}",
                  "target_files": list(targets)}
    if task["stage"] == 5:
        suggestion["category"] = "new_intent"
    return suggestion


def attempt(task: dict, fixture: Path, codegen, prior_error: str | None, *, folder: Path | None,
            settings: dict | None, run_suite: bool = True) -> dict:
    """Ein Versuch. Gibt {"ok", "step", "detail", "feedback", "retryable", "checks": {...}} zurück."""
    from backend.services import change_check
    from backend.services.self_test_service import SelfTestService

    checks: dict[str, Any] = {"patch": ""}
    # Zieldatei 4.9 (2026-10-22): mehrere Zieldateien in EINEM Codegen-Aufruf, wie in der Selbstentwicklung
    for group in ([list(task["targets"])] if len(task["targets"]) > 1 else [[t] for t in task["targets"]]):
        target = ", ".join(group)
        result = codegen.generate_patch(_suggestion(task, group), prior_error=prior_error, base_dir=fixture)
        if not result.get("ok"):
            error = str(result.get("error") or "unbekannter Fehler")
            # Rohantwort des Modells — ohne sie lässt sich ein Fehlschlag später nicht erklären
            checks["raw"] = str(getattr(getattr(codegen, "router", None), "last_text", "") or "")[:1500]
            return {**_fail("codegen", f"{target}: {error}", retryable=bool(result.get("retryable", True))),
                    "checks": checks}
        checks["patch"] += result["patch_text"][:3000]
        patch_file = fixture.parent / f"{fixture.name}.patch"
        patch_file.write_text(result["patch_text"], encoding="utf-8", newline="\n")
        applied = subprocess.run(["git", "apply", "--whitespace=nowarn", str(patch_file)], cwd=str(fixture),
                                 capture_output=True, text=True)
        patch_file.unlink(missing_ok=True)
        if applied.returncode != 0:
            return {**_fail("apply", f"{target}: {applied.stderr.strip()}"), "checks": checks}

    for target in task["targets"]:
        try:
            compile((fixture / target).read_text(encoding="utf-8"), target, "exec")
        except (SyntaxError, ValueError, OSError) as exc:
            return {**_fail("compile", f"{target}: {exc}"), "checks": checks}

    script = private.check_script(task["id"], folder) if folder is not None else None
    if script is None:
        checks["hidden"] = "nicht verfügbar"
    else:
        hidden = run_check(script, fixture)
        checks["hidden"] = {"ok": hidden["ok"], **hidden["extra"]}
        if not hidden["ok"]:
            return {**_fail("hidden", hidden["detail"], feedback=HIDDEN_FEEDBACK), "checks": checks}

    if task["stage"] != 6:
        for target in task["targets"]:
            effect = change_check.check(str(fixture), target)
            if not effect.get("ok"):
                problems = "; ".join(effect.get("problems") or ["Wirkungsprüfung nicht bestanden"])
                return {**_fail("change_check", f"{target}: {problems}"), "checks": checks}
        checks["change_check"] = "ok"

    if task["stage"] == 5:
        intent = task["intent"]
        probe = SelfTestService(settings or {}).run_intent_probe(
            str(fixture), intent["name"], list(intent["examples"]), list(intent.get("others", [])))
        checks["probe"] = {"ok": bool(probe.get("ok")), "problems": probe.get("problems", [])}
        if not probe.get("ok"):
            return {**_fail("probe", "; ".join(probe.get("problems") or ["Rauchtest nicht bestanden"])),
                    "checks": checks}

    if run_suite:
        suite = SelfTestService(settings or {}).run_backend_tests(str(fixture))
        checks["suite"] = {k: suite.get(k) for k in ("total", "passed", "failed", "skipped")}
        if not suite.get("ran") or suite.get("returncode") != 0 or suite.get("failed"):
            names = ", ".join(f["name"] for f in (suite.get("failures") or [])[:5]) or suite.get("error") or "?"
            return {**_fail("suite", f"Testsuite rot: {names}",
                            feedback=f"Bestehende Tests schlagen jetzt fehl: {names}"), "checks": checks}

    return {"ok": True, "step": "ok", "detail": "", "feedback": "", "retryable": False, "checks": checks}


def evaluate(task: dict, codegen_factory: Callable[[], Any], base: Path, work: Path, *, folder: Path | None,
             settings: dict | None = None, run_suite: bool = True, repair: bool = True,
             counter: Callable[[], dict] | None = None) -> dict:
    """Eine Aufgabe einmal bewerten (erster Versuch + höchstens ein Reparaturversuch).
    `counter()` liefert die bisherigen Anfragen/Tokens des Modell-Adapters (Differenz = dieser Lauf)."""
    before = counter() if counter else {}
    started = time.monotonic()
    work = Path(work)
    first = attempt(task, tasks.make_fixture(task, base, work / "fixture"), codegen_factory(), None,
                    folder=folder, settings=settings, run_suite=run_suite)
    attempts = [first]
    if not first["ok"] and repair and first.get("retryable"):
        second = attempt(task, tasks.make_fixture(task, base, work / "fixture"), codegen_factory(),
                         first["feedback"], folder=folder, settings=settings, run_suite=run_suite)
        attempts.append(second)
    after = counter() if counter else {}
    usage = {key: after.get(key, 0) - before.get(key, 0) for key in ("requests", "input_tokens", "output_tokens")}
    last = attempts[-1]
    verified = all(a["checks"].get("hidden") != "nicht verfügbar" for a in attempts if a["ok"])
    return {
        "task": task["id"], "stage": task["stage"], "split": task["split"],
        "first_try": first["ok"], "after_repair": last["ok"], "verified": verified,
        "failure": None if last["ok"] else f"{last['step']}: {last['detail']}",
        "first_failure": None if first["ok"] else f"{first['step']}: {first['detail']}",
        "seconds": round(time.monotonic() - started, 1), **usage,
        "attempts": [{k: a[k] for k in ("ok", "step", "detail", "checks")} for a in attempts],
    }
