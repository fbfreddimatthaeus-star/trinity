"""Wie zuverlässig schreibt die Selbstentwicklung Code? Feste Aufgaben gegen das echte qwen2.5-coder:14b.

    python tools/beta_scenarios/codegen_benchmark.py [--impl pfad/code_gen_service.py] [--runs 2]
                                                     [--tasks helper,method_edit,...] [--timeout 240]

Jede Aufgabe läuft auf einer frischen Kopie von backend/ (Wegwerf-Ordner): CodeGenService.generate_patch()
mit dem echten Modell -> Patch mit `git apply` anwenden -> Prüfskript in einem eigenen Python-Prozess
(importiert die geänderte Kopie und prüft das VERHALTEN, nicht nur den Text). Nur das Code-Modell wird
gefragt (kein Rückfall auf andere Modelle), damit die Zahl wirklich seine Trefferquote misst.
`--impl` misst eine andere Fassung des Dienstes, z.B. den alten Stand:
    git show HEAD~1:backend/services/code_gen_service.py > %TEMP%\\cgs_alt.py
Tokens und Protokolle landen im Wegwerf-Ordner, nie in logs/.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / "venv" / "Scripts" / "python.exe"
MODEL = "qwen2.5-coder:14b"

TASKS = {
    "helper": {
        "file": "backend/services/user_messages.py",
        "description": "Eine neue Funktion format_duration(seconds: float) -> str ergänzen, die eine Dauer als "
                       "„3 min 20 s“ ausgibt; unter einer Minute nur „20 s“ (ganze Sekunden, abgerundet).",
        "check": "from backend.services.user_messages import format_duration as f\n"
                 "assert f(200) == '3 min 20 s', f(200)\nassert f(20) == '20 s', f(20)\nassert f(59.9) == '59 s', f(59.9)",
    },
    "method_edit": {
        "file": "backend/services/budget_guard.py",
        "description": "BudgetGuard.spent_pct() soll höchstens 999.0 zurückgeben — bei sehr kleinen Tageslimits "
                       "entstehen sonst riesige Prozentwerte. Sonst bleibt alles gleich.",
        "check": "from unittest.mock import patch\nfrom backend.services.budget_guard import BudgetGuard\n"
                 "g = BudgetGuard({'budget': {'daily_limit_usd': 0.0001}})\n"
                 "with patch.object(BudgetGuard, 'spent_today', return_value=5.0):\n    assert g.spent_pct() == 999.0, g.spent_pct()\n"
                 "g = BudgetGuard({'budget': {'daily_limit_usd': 2.0}})\n"
                 "with patch.object(BudgetGuard, 'spent_today', return_value=1.0):\n    assert g.spent_pct() == 50.0, g.spent_pct()",
    },
    "method_add": {
        "file": "backend/services/budget_guard.py",
        "description": "Der Klasse BudgetGuard eine neue Methode remaining_usd(self) -> float hinzufügen: das "
                       "verbleibende Tagesbudget in US-Dollar (Tageslimit minus spent_today()), nie negativ.",
        "check": "from unittest.mock import patch\nfrom backend.services.budget_guard import BudgetGuard\n"
                 "g = BudgetGuard({'budget': {'daily_limit_usd': 2.0}})\n"
                 "with patch.object(BudgetGuard, 'spent_today', return_value=0.5):\n    assert g.remaining_usd() == 1.5\n"
                 "with patch.object(BudgetGuard, 'spent_today', return_value=3.0):\n    assert g.remaining_usd() == 0.0",
    },
    "dict_entry": {
        "file": "backend/services/token_log.py",
        "description": "Im Dict _PROVIDER_LABELS einen Eintrag für den Provider \"xai\" mit der Anzeige \"xAI\" ergänzen.",
        "check": "from backend.services import token_log as t\nassert t._PROVIDER_LABELS['xai'] == 'xAI'\n"
                 "assert t._PROVIDER_LABELS['gemini'] == 'Gemini' and len(t._PROVIDER_LABELS) == 9",
    },
    "new_intent": {
        "file": "backend/agents/orchestrator.py",
        "description": "Einen neuen Intent „wuerfeln“ ergänzen: ein neuer Eintrag in INTENT_KEYWORDS mit den "
                       "Wortgruppen [\"würfel\", \"wirf einen würfel\"] und eine neue Methode "
                       "handle_wuerfeln(self, text) -> str in der Klasse Orchestrator (nach dem Vorbild von "
                       "handle_briefing), die eine Zufallszahl von 1 bis 6 als Satz zurückgibt, z.B. „Ich würfle: 4.“",
        "check": "import re\nfrom unittest.mock import MagicMock\n"
                 "from backend.agents.orchestrator import Orchestrator, classify_intent\n"
                 "assert classify_intent('Wirf einen Würfel') == 'wuerfeln', classify_intent('Wirf einen Würfel')\n"
                 "o = Orchestrator(MagicMock(), MagicMock(), MagicMock())\nreply = o.handle_wuerfeln('Wirf einen Würfel')\n"
                 "assert isinstance(reply, str) and re.search('[1-6]', reply), reply",
    },
    "big_method_edit": {
        "file": "backend/services/model_router.py",
        "description": "ModelRouter._general_fallback() soll für einen Provider-Namen, der nicht in CLOUD_PROVIDERS "
                       "steht, sofort False liefern, ohne provider_config aufzurufen. Sonst bleibt alles gleich.",
        "check": "from unittest.mock import MagicMock\nfrom backend.services.model_router import ModelRouter\n"
                 "me = MagicMock()\nme.cloud.provider_config.return_value = {'fallback': True}\n"
                 "assert ModelRouter._general_fallback(me, 'gibtsnicht') is False\nme.cloud.provider_config.assert_not_called()\n"
                 "assert ModelRouter._general_fallback(me, 'gemini') is True",
    },
}


class CoderOnly:
    """ModelRouter-Ersatz: nur das Code-Modell, feste Zeitgrenze, kein Rückfall."""

    def __init__(self, timeout: float):
        sys.path.insert(0, str(ROOT))
        from backend.services.local_llm_service import LocalLLMService

        self.local = LocalLLMService({"local_llm": {"base_url": "http://127.0.0.1:11434"}})
        self.timeout = timeout
        self.last_text = ""

    def ask(self, system_prompt, messages, task_type="code", **_kwargs):
        try:
            text = self.local.ask(MODEL, system_prompt, messages, task_type="code", timeout=self.timeout)
            self.last_text = text
            return {"text": text, "source": f"ollama-{MODEL}"}
        except Exception as exc:  # noqa: BLE001
            return {"text": "", "source": "fallback", "error": str(exc)}


def load_impl(path: Path):
    spec = importlib.util.spec_from_file_location("cgs_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fresh_copy(work: Path) -> Path:
    base = work / "repo"
    if base.exists():
        shutil.rmtree(base)
    shutil.copytree(ROOT / "backend", base / "backend",
                    ignore=shutil.ignore_patterns("__pycache__", "tests", "*.pyc", "dashboard"))
    (base / "config").mkdir()
    shutil.copy2(ROOT / "config" / "settings.example.json", base / "config" / "settings.example.json")
    return base


def run_task(module, router, name: str, task: dict, work: Path, retry: bool = False) -> dict:
    outcome = _run_task(module, router, name, task, work, retry)
    if not outcome["ok"]:
        outcome["raw"] = router.last_text   # die Rohantwort des Modells — sonst lässt sich ein Fehlschlag nicht klären
    return outcome


def _run_task(module, router, name: str, task: dict, work: Path, retry: bool = False) -> dict:
    router.last_text = ""
    base = fresh_copy(work)
    started = time.monotonic()
    suggestion = {"description": task["description"], "rationale": "Benchmark-Aufgabe", "target_files": [task["file"]]}
    service = module.CodeGenService(router)
    result = service.generate_patch(suggestion, base_dir=base)
    note = ""
    if retry and not result.get("ok") and result.get("retryable"):
        # wie self_dev_orchestrator: ein Reparatur-Versuch mit der Fehlermeldung
        note = f"2. Versuch nach: {str(result.get('error'))[:120]}"
        result = service.generate_patch(suggestion, prior_error=result["error"], base_dir=base)
    seconds = round(time.monotonic() - started)
    if not result.get("ok"):
        return {"task": name, "ok": False, "stage": "codegen", "detail": str(result.get("error"))[:200], "seconds": seconds}
    patch_file = work / "candidate.patch"
    patch_file.write_text(result["patch_text"], encoding="utf-8", newline="\n")
    applied = subprocess.run(["git", "apply", "--whitespace=nowarn", str(patch_file)], cwd=base,
                             capture_output=True, text=True)
    if applied.returncode != 0:
        return {"task": name, "ok": False, "stage": "apply", "detail": applied.stderr[:200], "seconds": seconds}
    env = dict(os.environ, PYTHONPATH=str(base), PYTHONIOENCODING="utf-8")
    check = subprocess.run([str(PY), "-c", task["check"]], cwd=base, capture_output=True, text=True, env=env,
                           timeout=120)
    if check.returncode != 0:
        tail = (check.stderr or check.stdout).strip().splitlines()[-1:] or [""]
        return {"task": name, "ok": False, "stage": "check", "detail": tail[0][:200], "seconds": seconds}
    return {"task": name, "ok": True, "stage": "ok", "detail": note, "seconds": seconds}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--impl", type=Path, default=ROOT / "backend" / "services" / "code_gen_service.py")
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--tasks", default=",".join(TASKS))
    parser.add_argument("--timeout", type=float, default=240)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--retry", action="store_true", help="wie die Pipeline: ein Reparatur-Versuch")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    work = Path(tempfile.mkdtemp(prefix="trinity-codegen-"))
    sys.path.insert(0, str(ROOT))
    from backend.services import self_optimize, token_log

    token_log.TOKENS_PATH = work / "tokens.json"
    self_optimize.INTERACTIONS_PATH = work / "interactions.json"
    module = load_impl(args.impl)
    router = CoderOnly(args.timeout)
    results = []
    try:
        for run in range(1, args.runs + 1):
            for name in [t.strip() for t in args.tasks.split(",") if t.strip()]:
                outcome = run_task(module, router, name, TASKS[name], work, args.retry)
                outcome["run"] = run
                results.append(outcome)
                print(f"{'OK  ' if outcome['ok'] else 'FAIL'} {name:16s} Lauf {run} ({outcome['seconds']:>3} s) "
                      f"{outcome['stage']}: {outcome['detail']}", flush=True)
                if outcome.get("raw"):
                    print("     Rohantwort: " + outcome["raw"][:600].replace("\n", "\n     | "), flush=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    passed = sum(r["ok"] for r in results)
    print(f"\n{passed}/{len(results)} bestanden ({args.impl.name})")
    if args.out:
        args.out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
