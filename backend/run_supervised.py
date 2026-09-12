"""
run_supervised.py — Supervisor-Prozess für Trinity's Backend.

Startet `backend.main` in einer Schleife statt es direkt zu starten.
Grund: Zieldatei Block 5 (Selbstentwicklung) kann sich selbst per
TrinityCore.request_restart() neu starten, nachdem eine genehmigte
Änderung deployt wurde (Exit-Code RESTART_EXIT_CODE=75) — ein einzelner
`python -m backend.main`-Prozess kann sich nicht selbst neu starten,
braucht also einen äußeren Wrapper.

Verhalten je Exit-Code:
- 75 (RESTART_EXIT_CODE): kontrollierter Neustart nach genehmigtem
  Deploy — sofort neu starten, KEIN Crash-Verdacht.
- 0: sauberes Beenden (z.B. Strg+C) — Schleife endet.
- alles andere (echter Absturz): nur relevant, wenn kurz zuvor ein
  Selbstentwicklungs-Deploy stattfand (Marker-Datei .selfdev/
  last_deploy.json, von self_dev_orchestrator.py gesetzt). Crash-Loop-
  Schutz (Nutzer-Entscheidung, siehe STATUS.md): ab CRASH_LOOP_THRESHOLD
  Abstürzen innerhalb von CRASH_LOOP_WINDOW_SECONDS wird der Deploy-
  Commit automatisch per `git revert` zurückgerollt — Trinity soll nach
  einer kaputten Selbst-Änderung nicht auf unbestimmte Zeit offline
  bleiben, bis jemand manuell eingreift. Ein Absturz OHNE erkennbaren
  Deploy-Bezug wird NICHT automatisch neu gestartet (kein stilles
  Endlos-Neustarten eines grundsätzlich kaputten Prozesses).

Nutzung: `python -m backend.run_supervised` statt `python -m backend.main`.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LAST_DEPLOY_MARKER = PROJECT_ROOT / ".selfdev" / "last_deploy.json"
# Gleiche Datei wie self_optimize.OBSERVATION_MARKER_PATH — bewusst nicht von
# dort importiert (dieser Supervisor bleibt absichtlich dependency-arm, damit
# er auch robust bleibt wenn backend.main/self_optimize kaputt sind).
OBSERVATION_MARKER = PROJECT_ROOT / ".selfdev" / "observation.json"

RESTART_EXIT_CODE = 75
CRASH_LOOP_THRESHOLD = 3
CRASH_LOOP_WINDOW_SECONDS = 120
# Ein Absturz zählt nur dann als (vermutlich) deploy-bezogen, wenn er
# innerhalb dieses Fensters nach dem Deploy passiert — ein Crash Stunden
# später hat vermutlich eine andere Ursache.
DEPLOY_RELEVANCE_WINDOW_SECONDS = 300


def _log(message: str) -> None:
    print(f"[run_supervised] {message}", flush=True)


def _read_last_deploy() -> dict | None:
    try:
        return json.loads(LAST_DEPLOY_MARKER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _clear_last_deploy() -> None:
    LAST_DEPLOY_MARKER.unlink(missing_ok=True)


def _mark_observation_crash_loop_reverted() -> None:
    """Best-effort (Regel 4): falls ein 48h-Beobachtungszeitraum läuft
    (self_optimize.start_observation_period()), hält diese Zeile fest, dass
    es dabei NICHT fehlerfrei blieb — proactive_agent.py erwähnt das dann
    bei der 48h-Frage statt einen falschen "alles glatt" Eindruck zu geben.
    Kein Beobachtungszeitraum aktiv -> stiller No-Op."""
    try:
        state = json.loads(OBSERVATION_MARKER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    state["crash_loop_reverted"] = True
    try:
        OBSERVATION_MARKER.write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass


def _revert_deploy(commit_sha: str) -> None:
    _log(f"Crash-Loop nach Deploy {commit_sha} erkannt — rolle automatisch zurück...")
    try:
        subprocess.run(
            ["git", "revert", "--no-edit", commit_sha],
            cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _log(f"Automatischer Rollback fehlgeschlagen: {exc}")
    _clear_last_deploy()
    _mark_observation_crash_loop_reverted()


def _is_deploy_related(last_deploy: dict | None) -> bool:
    if not last_deploy:
        return False
    deployed_at_epoch = last_deploy.get("deployed_at_epoch", 0)
    return (time.time() - deployed_at_epoch) < DEPLOY_RELEVANCE_WINDOW_SECONDS


def main() -> None:
    crash_times: deque[float] = deque(maxlen=CRASH_LOOP_THRESHOLD)
    # STATUS.md "Bekannte Probleme" (Log-Pufferung): ohne PYTHONUNBUFFERED
    # puffert Python stdout blockweise statt zeilenweise, sobald es nicht an
    # ein echtes Terminal geht (z.B. in eine Datei umgeleitet) — mehrere
    # self_dev_orchestrator-Logzeilen blieben dadurch real im Puffer hängen
    # und tauchten nie in der Log-Datei auf, obwohl die Aktionen selbst
    # korrekt passiert waren (reines Beobachtbarkeits-Problem, keine
    # Funktionsauswirkung). copy() statt Mutation von os.environ selbst,
    # damit dieser Prozess (run_supervised.py) unangetastet bleibt.
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"

    while True:
        start = time.time()
        code = subprocess.call([sys.executable, "-m", "backend.main"], cwd=str(PROJECT_ROOT), env=env)
        runtime = time.time() - start
        _log(f"backend.main beendet mit Exit-Code {code} nach {runtime:.1f}s")

        if code == RESTART_EXIT_CODE:
            _log("Kontrollierter Neustart (genehmigter Selbstentwicklungs-Deploy) — starte sofort neu.")
            continue

        if code == 0:
            _log("Sauber beendet.")
            break

        last_deploy = _read_last_deploy()
        if not _is_deploy_related(last_deploy):
            _log("Absturz ohne erkennbaren Deploy-Bezug — kein automatischer Neustart.")
            break

        crash_times.append(time.time())
        if len(crash_times) == CRASH_LOOP_THRESHOLD and (crash_times[-1] - crash_times[0]) < CRASH_LOOP_WINDOW_SECONDS:
            _revert_deploy(last_deploy["commit_sha"])
            crash_times.clear()
        else:
            _log(
                f"Absturz {len(crash_times)}/{CRASH_LOOP_THRESHOLD} nach Deploy "
                f"{last_deploy.get('commit_sha')} — versuche weiter."
            )


if __name__ == "__main__":
    main()
