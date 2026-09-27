"""
SelfTestService — Zieldatei Block 5 "Automatisierte Tests: Trinity führt
Tests durch, Ergebnisse in logs/self_tests.json".

Läuft IMMER im isolierten Git-Worktree einer Kandidaten-Änderung (siehe
GitWorkspaceService) — nie gegen den Live-Baum. Nutzt denselben Python-
Interpreter (sys.executable, also das Projekt-venv) mit `cwd` auf den
Worktree gesetzt, damit `backend.*`-Imports gegen den KANDIDATEN-Code
auflösen statt gegen den gerade laufenden Live-Code — kein zweites venv
nötig, siehe pyproject.toml (pythonpath=["."]).

v1-Scope: nur `backend/tests` (pytest) — kein `electron`-Test-Lauf, da
Block-5-Vorschläge in v1 auf backend/-Dateien beschränkt sind (siehe
geplanter Denylist in self_optimize.py).
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.self_test_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SELF_TESTS_LOG_PATH = PROJECT_ROOT / "logs" / "self_tests.json"
# C2 (2026-09-26, echt gefunden): die 120 s stammten vom 07.09., als die Suite klein war —
# heute ~1.600 Tests, schon im Live-Baum ~110 s, im frischen Worktree länger. Jeder Vorschlag
# der Selbstentwicklung scheiterte so an der Uhr statt an seinem Code. Einstellbar über
# self_dev.test_timeout_seconds.
TEST_TIMEOUT_SECONDS = 600
# Tests, die ein echtes Sprachmodell aufrufen, prüfen das Modell, nicht den Kandidaten-Code —
# im Worktree übersprungen (sonst lädt die Prüfung mitten im Lauf ein 14B-Modell nach).
SKIP_LIVE_MODEL_TESTS_ENV = "TRINITY_SKIP_LIVE_MODEL_TESTS"
# Der Rauchtest lädt nur den Orchestrator und ruft den Handler mit nachgebildeten Diensten auf.
PROBE_TIMEOUT_SECONDS = 120

_lock = threading.Lock()


def _append(entry: dict[str, Any]) -> None:
    try:
        with _lock:
            SELF_TESTS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            data: list[dict[str, Any]] = []
            if SELF_TESTS_LOG_PATH.exists():
                try:
                    data = json.loads(SELF_TESTS_LOG_PATH.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    data = []
            data.append(entry)
            SELF_TESTS_LOG_PATH.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
    except OSError as exc:  # noqa: BLE001 — Regel 4: Logging-Fehler darf nie crashen
        logger.warning("Konnte Testergebnis nicht loggen: %s", exc)


def _parse_junit(junit_path: Path) -> dict[str, Any]:
    empty = {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "failures": []}
    if not junit_path.exists():
        return empty
    try:
        root = ET.parse(junit_path).getroot()
    except ET.ParseError:
        return empty

    suites = root.findall("testsuite") if root.tag == "testsuites" else [root]
    total = failed = skipped = 0
    failures: list[dict[str, str]] = []
    for suite in suites:
        total += int(suite.get("tests", 0) or 0)
        failed += int(suite.get("failures", 0) or 0) + int(suite.get("errors", 0) or 0)
        skipped += int(suite.get("skipped", 0) or 0)
        for testcase in suite.findall("testcase"):
            for tag in ("failure", "error"):
                el = testcase.find(tag)
                if el is not None:
                    failures.append({
                        "name": testcase.get("name", "?"),
                        "message": (el.get("message") or "")[:300],
                    })
    return {
        "total": total,
        "passed": max(0, total - failed - skipped),
        "failed": failed,
        "skipped": skipped,
        "failures": failures,
    }


class SelfTestService:
    def __init__(self, settings: dict | None = None):
        try:
            timeout = float(cfg_get(settings or {}, "self_dev.test_timeout_seconds", TEST_TIMEOUT_SECONDS))
        except (TypeError, ValueError):
            timeout = TEST_TIMEOUT_SECONDS
        self.test_timeout = timeout if timeout > 0 else TEST_TIMEOUT_SECONDS

    def run_backend_tests(self, worktree_path: str) -> dict[str, Any]:
        """Führt `pytest backend/tests` im Worktree aus. Wirft NIE (Regel 4)
        — ein Timeout/Absturz der Tests selbst zählt als 'nicht bestanden',
        nicht als Pipeline-Crash."""
        junit_path = Path(worktree_path) / ".selfdev_junit.xml"
        try:
            result = subprocess.run(
                [sys.executable, "-m", "pytest", "backend/tests", "-q",
                 f"--junit-xml={junit_path}"],
                cwd=worktree_path,
                capture_output=True,
                text=True,
                timeout=self.test_timeout,
                env={**os.environ, SKIP_LIVE_MODEL_TESTS_ENV: "1"},
            )
        except subprocess.TimeoutExpired:
            return {"ran": False, "error": f"Zeitüberschreitung nach {self.test_timeout:.0f}s",
                     **_parse_junit(junit_path)}
        except (OSError, subprocess.SubprocessError) as exc:
            return {"ran": False, "error": str(exc), **_parse_junit(junit_path)}

        parsed = _parse_junit(junit_path)
        junit_path.unlink(missing_ok=True)
        return {
            "ran": True,
            "returncode": result.returncode,
            "output_tail": ((result.stdout or "") + (result.stderr or ""))[-4000:],
            **parsed,
        }

    def run_intent_probe(self, worktree_path: str, intent: str, examples: list[str],
                         others: list[str] | None = None) -> dict[str, Any]:
        """4.2a (2026-09-27): Rauchtest für einen neuen Intent (backend/services/intent_probe.py)
        als eigener Prozess im Worktree — Erkennung, keine fremden Anfragen, Probelauf des Handlers
        mit nachgebildeten Diensten und gesperrtem Netzwerk. Wirft NIE (Regel 4): ein Absturz oder
        Timeout des Probelaufs ist ein nicht bestandener Test."""
        spec = json.dumps({"intent": intent, "examples": examples, "others": others or []}, ensure_ascii=False)
        failed = {"ok": False, "intent": intent, "uses": []}
        try:
            # PYTHONIOENCODING (echt gefunden): ohne schreibt das Kind über die Pipe in cp1252 — ein
            # Ergebnis mit „“ oder Umlauten wäre unlesbar gewesen und der Rauchtest fälschlich gescheitert.
            result = subprocess.run(
                [sys.executable, "-m", "backend.services.intent_probe"],
                cwd=worktree_path, input=spec, capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=PROBE_TIMEOUT_SECONDS,
                env={**os.environ, SKIP_LIVE_MODEL_TESTS_ENV: "1", "PYTHONIOENCODING": "utf-8"},
            )
        except subprocess.TimeoutExpired:
            return {**failed, "problems": [f"Rauchtest nach {PROBE_TIMEOUT_SECONDS} s abgebrochen (hängt der Handler?)"]}
        except (OSError, subprocess.SubprocessError) as exc:
            return {**failed, "problems": [f"Rauchtest nicht startbar: {exc}"]}
        lines = [line for line in (result.stdout or "").splitlines() if line.strip()]
        try:
            parsed = json.loads(lines[-1]) if lines else None
        except json.JSONDecodeError:
            parsed = None
        if not isinstance(parsed, dict):
            tail = ((result.stderr or "") + (result.stdout or ""))[-300:].strip()
            return {**failed, "problems": [f"Rauchtest ohne Ergebnis (Exit {result.returncode}): {tail}"]}
        return parsed

    def run_all(self, suggestion_id: str, worktree_path: str) -> dict[str, Any]:
        """Führt die komplette Testsuite aus, loggt strukturiert nach
        logs/self_tests.json, gibt den Eintrag zurück (für die Beweis-
        Präsentation, siehe self_dev_orchestrator.py)."""
        backend_result = self.run_backend_tests(worktree_path)
        overall_pass = backend_result.get("ran", False) and backend_result.get("returncode") == 0 \
            and backend_result.get("failed", 1) == 0

        entry = {
            "suggestion_id": suggestion_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "backend_pytest": backend_result,
            "overall_pass": overall_pass,
        }
        _append(entry)
        return entry
