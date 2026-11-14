"""
Trainingslager auf Befehl („Fordere dich heraus“) und Wirkungsprüfung nach einem Deploy (2026-10-23).

Nutzer-Auftrag: „trainieren, testen und herausfordern, sodass es weiter lernt“ — Entscheidung: Sandkasten + eigene
Belegdatei, Kreislauf bis zum Telegram-Vorschlag. Ein Lauf ist tools/beta_scenarios/challenge/run.py als EIGENER
Prozess (eigener Sandkasten, eigener Port, Windows-Aktionen nur aufgezeichnet); das laufende Trinity wartet nur
auf die Zusammenfassung. Geschrieben wird dabei nur, was der Lauf schreibt: logs/challenges.json (Fehlschläge des
offenen Satzes, Belege für die Selbstentwicklung) und die Berichte.

Teil der Wirkungsprüfung — für die Selbstentwicklung gesperrt (SELF_DEV_PROTECTED_PATHS, Zieldatei Z. 441).
`challenge.enabled: false` schaltet das Trainingslager ab (Regel 9).

Prüfung vor der Genehmigung (2026-10-25, Linie S „≥ 8/10 mit echter Wirkung“): entstand ein Vorschlag aus einer
Herausforderung, läuft der ganze Satz mit dem Code seines Worktrees (`precheck`). Besteht der Anlass dort nicht, kommt
der Vorschlag gar nicht erst zur Genehmigung — vorher zeigte das erst die Wirkungsprüfung nach dem Deploy.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.services import self_optimize
from backend.services.config import PROJECT_ROOT
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.challenge_service")

RUN_TIMEOUT_SECONDS = 1800          # 52 Herausforderungen ~5 min, Start des Sandkastens ~1 min — reichlich Luft
# Wirkungs-Benchmark 2026-10-25: mit einem Lauf je Aufgabe bestand ein wirkungsloser Vorschlag zufällig, und die meisten
# „Rückschritte“ waren Streuung — die Prüfung vor der Genehmigung fragt jede Herausforderung deshalb zweimal (~+1,5 min)
PRECHECK_ROUNDS = 2
# Berichte der Prüfung vor der Genehmigung — nie im Repo (.gitignore: .selfdev/), sonst landeten sie im nächsten
# Worktree-Schnappschuss
PRECHECK_RESULTS_DIR = PROJECT_ROOT / ".selfdev" / "challenge_prechecks"
_AREAS = {"befehle": "Befehle", "ehrlichkeit": "Ehrlichkeit", "sprache_gedaechtnis": "Sprache/Gedächtnis",
          "alltag": "Alltag"}


class ChallengeService:
    def __init__(self, settings: dict):
        self.enabled = bool(cfg_get(settings, "challenge.enabled", True))
        self._lock = threading.Lock()

    def run(self, only: list[str] | None = None, code_root: str | Path | None = None,
            wait_seconds: float = 0, rounds: int = 1) -> dict[str, Any] | None:
        """Ein Lauf (blockiert bis zum Ende — aus einem Hintergrund-Thread aufrufen). `only`: nur diese offenen
        Herausforderungen (Wirkungsprüfung). `code_root`: das Sandkasten-Backend läuft mit dem Code dieses Worktrees,
        Belege werden dabei nie geschrieben. `wait_seconds`: so lange auf einen laufenden Lauf warten statt gleich
        aufzugeben. `rounds`: jede Herausforderung so oft fragen. None bei Fehler oder wenn schon ein Lauf läuft — nie
        eine Exception."""
        acquired = self._lock.acquire(timeout=wait_seconds) if wait_seconds > 0 else self._lock.acquire(blocking=False)
        if not acquired:
            logger.info("Trainingslager läuft schon — kein zweiter Lauf")
            return None
        try:
            with tempfile.TemporaryDirectory(prefix="trinity-challenge-") as tmp:
                summary_file = Path(tmp) / "summary.json"
                cmd = [sys.executable, "-m", "tools.beta_scenarios.challenge.run",
                       "--set", "open" if only else "all", "--summary-json", str(summary_file)]
                if only:
                    cmd += ["--only", ",".join(only)]
                if code_root:
                    cmd += ["--code-root", str(code_root), "--results-dir", str(PRECHECK_RESULTS_DIR), "--no-evidence"]
                if rounds > 1:
                    cmd += ["--rounds", str(rounds)]
                flags = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                # Echt 2026-10-23 19:34: ohne UTF-8 schreibt ein Unterprozess unter Windows cp1252 — „‑“ in
                # einer Antwort brach den ersten Lauf auf Befehl ab, im Log stand nur „Code 1“
                env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
                proc = subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, timeout=RUN_TIMEOUT_SECONDS,
                                      creationflags=flags, env=env)
                if proc.returncode != 0 or not summary_file.is_file():
                    tail = (proc.stdout or b"")[-300:].decode("utf-8", errors="replace")
                    error = (proc.stderr or b"")[-900:].decode("utf-8", errors="replace")
                    logger.warning("Trainingslager-Lauf fehlgeschlagen (Code %s): %s | Fehler: %s", proc.returncode,
                                   tail, error)
                    return None
                return json.loads(summary_file.read_text(encoding="utf-8"))
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            logger.warning("Trainingslager-Lauf nicht möglich: %s", exc)
            return None
        finally:
            self._lock.release()

    def precheck(self, evidence: dict | None, code_root: str | Path) -> dict[str, Any] | None:
        """Prüfung vor der Genehmigung: der ganze Satz (offen + verdeckt) mit dem Code des Worktrees. None = der Beleg
        kommt nicht aus dem Trainingslager oder es ist aus (nichts zu prüfen); `available: False` = der Lauf war nicht
        möglich. Vergleichswert ist der letzte Lauf auf dem Live-Code (logs/challenges.json); Rückschritte zählen nur
        Herausforderungen, die dort dabei waren und bestanden."""
        ids = evidence_challenges(evidence)
        if not ids or not self.enabled:
            return None
        before = last_run()
        summary = self.run(code_root=code_root, wait_seconds=RUN_TIMEOUT_SECONDS, rounds=PRECHECK_ROUNDS)
        result: dict[str, Any] = {"at": datetime.now(timezone.utc).isoformat(), "challenges": ids, "available": False}
        if summary is None:
            return {**result, "reason": "Lauf nicht möglich (Details im Log)"}
        known = set(summary.get("ids") or [])
        missing = [cid for cid in ids if cid not in known]
        if missing:
            return {**result, "run": summary.get("run"), "reason": "nicht mehr im Satz: " + ", ".join(missing)}
        failed = set(summary.get("failed") or [])                     # in irgendeiner Runde — streng für den Anlass
        still_failing = [cid for cid in ids if cid in failed]
        baseline_ids = set((before or {}).get("ids") or [])
        always_failed = set(summary.get("failed_every_round", summary.get("failed")) or [])   # nur stabile Rückschritte
        regressions = sorted((always_failed & baseline_ids) - set((before or {}).get("failed") or []) - set(ids))
        return {**result, "available": True, "run": summary.get("run"), "passed": not still_failing,
                "still_failing": still_failing, "regressions": regressions,
                "open": _counts(summary.get("open_stable") or summary.get("open")),
                "hidden": _counts(summary.get("hidden_stable") or summary.get("hidden")),
                "baseline_run": (before or {}).get("run"), "hidden_before": _counts((before or {}).get("hidden"))}


def evidence_challenges(evidence: dict | None) -> list[str]:
    """Die Herausforderungen hinter einem Beleg — gebündelte Belege („befehl-windows“) nennen sie selbst, ältere nur
    im Schlüssel („herausforderung:b03:…“). Leer, wenn der Beleg nicht aus dem Trainingslager kommt."""
    evidence = evidence or {}
    if evidence.get("kind") != "herausforderung":
        return []
    return [str(cid) for cid in evidence.get("challenges") or str(evidence.get("key") or "").split(":")[1:2]]


def last_run(path: Path | None = None) -> dict[str, Any] | None:
    """Der letzte Lauf auf dem Live-Code (Eintrag `challenge_run` in logs/challenges.json) — nie eine Exception."""
    path = path or self_optimize.CHALLENGES_PATH
    try:
        entries = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    except (OSError, ValueError):
        return None
    runs = [e for e in entries if isinstance(e, dict) and e.get("type") == "challenge_run"] \
        if isinstance(entries, list) else []
    return runs[-1] if runs else None


def _counts(part: dict | None) -> dict[str, int] | None:
    if not isinstance(part, dict) or "gesamt" not in part:
        return None
    return {"bestanden": int(part.get("bestanden") or 0), "gesamt": int(part.get("gesamt") or 0)}


def describe_precheck(precheck: dict | None) -> str:
    """Eine Zeile für die Telegram-Anfrage — Anzahlen und offene IDs, nie verdeckte Inhalte. Leer ohne Prüfung."""
    if not precheck:
        return ""
    if not precheck.get("available"):
        return (f"⚠️ Trainingslager-Prüfung im Worktree war nicht möglich ({precheck.get('reason') or 'ohne Grund'}) — "
                "die Wirkung prüfe ich nach dem Übernehmen.\n")
    ids = ", ".join(precheck.get("challenges") or [])
    if not precheck.get("passed"):
        return f"❌ Trainingslager im Worktree: Anlass ({ids}) weiter nicht bestanden\n"
    parts = [f"🏋️ Trainingslager im Worktree: Anlass ({ids}) jetzt bestanden ✅"]
    open_part, hidden, before = precheck.get("open"), precheck.get("hidden"), precheck.get("hidden_before")
    if open_part:
        parts.append(f"offen {open_part['bestanden']}/{open_part['gesamt']}")
    regressions = precheck.get("regressions") or []
    if regressions:
        parts.append(f"⚠️ {len(regressions)} Rückschritt{'e' if len(regressions) > 1 else ''}: {', '.join(regressions)}")
    if hidden:
        parts.append(f"verdeckt {hidden['bestanden']}/{hidden['gesamt']}"
                     + (f" (vorher {before['bestanden']}/{before['gesamt']})" if before else ""))
    return " · ".join(parts) + "\n"


def describe(summary: dict[str, Any]) -> str:
    """Ein kurzer Bericht für Telegram und HUD."""
    parts = []
    open_part, hidden = summary.get("open") or {}, summary.get("hidden") or {}
    if open_part:
        parts.append(f"offen {open_part.get('bestanden')} von {open_part.get('gesamt')} bestanden")
    if hidden:
        parts.append(f"verdeckt {hidden.get('bestanden')} von {hidden.get('gesamt')}")
    text = "Trainingslager: " + ", ".join(parts) + "."
    failed = summary.get("failed") or []
    if failed:
        areas = {}
        for area, counts in (open_part.get("bereiche") or {}).items():
            missing = counts.get("gesamt", 0) - counts.get("bestanden", 0)
            if missing:
                areas[_AREAS.get(area, area)] = missing
        where = ", ".join(f"{name} {count}" for name, count in areas.items())
        text += f" {len(failed)} Schwächen" + (f" ({where})" if where else "") + " — ich suche einen Vorschlag dazu."
    else:
        text += " Keine Schwäche im offenen Satz."
    return text
