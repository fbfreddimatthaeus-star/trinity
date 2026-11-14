"""Die schweren Läufe des Tagestests — damit der unbeaufsichtigte Claude-Lauf keine freie Shell braucht
(Sicherheitsprüfung 2026-10-27: Bash/PowerShell nicht pauschal freigeben, der Lauf liest ungeprüfte Modell-Antworten).

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.tagestest.laeufe start suiten|lange-sitzung|trainingslager [--plan P]
    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.tagestest.laeufe warten [--max 540]
    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.tagestest.laeufe status
    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.tagestest.laeufe snapshot save|compare
    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.tagestest.laeufe aufraeumen
    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.tagestest.laeufe plan --neu <neue-schritte.json>

`start` startet den Lauf als eigenen Prozess (Ausgabe nach `<Privatordner>\\tagestest\\<Datum>\\<lauf>.out`) und kehrt
sofort zurück; `warten` wartet höchstens `--max` Sekunden (unter dem 10-Minuten-Limit eines Werkzeugaufrufs) und sagt,
ob der Lauf fertig ist — dann mehrmals aufrufen. Immer nur ein schwerer Lauf zur Zeit.

`plan` baut den Plan der langen Sitzung: `long_session.json` plus die neuen Schritte des Tages (`{"about", "files",
"steps"}`), jeder hinter den letzten Schritt seines Blocks oder hinter `"nach": "<id>"`. Ablage nur im Privatordner.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
PYTHON = PROJECT_ROOT / "venv" / "Scripts" / "python.exe"
BOXES = ("trinity-live-session", "trinity-challenge", "trinity-ui-check", "trinity-linie-s", "trinity-suggest-bench")
# 2026-11-01: „nutzen_backend“ ist das echte Backend im Textbetrieb (tagestest.nutzen) — ein normal gestartetes Trinity
# heißt anders und wird nie beendet
LEFTOVER_MARKERS = ("s2_backend", "linie_s.long_session", "challenge.run", "sandbox.py run", "nutzen_backend",
                    "tagestest.nutzen ")


def private_day() -> Path:
    sys.path.insert(0, str(PROJECT_ROOT))
    from tools.beta_scenarios.linie_s import private

    folder = private.private_dir() / "tagestest" / date.today().isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def commands(plan: str | None = None, day: Path | None = None) -> dict[str, list[str]]:
    py = str(PYTHON)
    lange = [py, "-u", "-m", "tools.beta_scenarios.linie_s.long_session",
             "--repo-out", str(PROJECT_ROOT / "tools" / "beta_scenarios" / "linie_s" / "results"
                                / f"{date.today().isoformat()}_tagestest")]
    if plan:
        lange += ["--plan", plan]
    return {
        "suiten": [py, "-m", "pytest", "backend/tests", "-q", "-p", "no:cacheprovider"],
        "electron": ["npm.cmd", "test"],
        "lange-sitzung": lange,
        "trainingslager": [py, "-u", "-m", "tools.beta_scenarios.challenge.run", "--set", "all", "--no-evidence"],
        # 2026-11-01 (Nutzer: „Trinity täglich testen, herausfordern und nutzen“): das echte Trinity, nur Text
        "nutzen": [py, "-u", "-m", "tools.beta_scenarios.linie_s.tagestest.nutzen", "--plan", plan or ""],
    }


def state_file(day: Path) -> Path:
    return day / "lauf.json"


def start(name: str, plan: str | None = None) -> dict:
    if name == "nutzen" and not plan:
        return {"fehler": "nutzen braucht --plan (Gesprächsplan im Privatordner)"}
    day = private_day()
    current = status()
    if current.get("laeuft"):
        return {"fehler": f"es läuft schon {current['name']} (PID {current['pid']})"}
    command = commands(plan, day)[name]
    out = day / f"{name}.out"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    cwd = PROJECT_ROOT / "electron" if name == "electron" else PROJECT_ROOT
    with out.open("ab") as handle:
        proc = subprocess.Popen(command, cwd=str(cwd), stdout=handle, stderr=subprocess.STDOUT, env=env,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    info = {"name": name, "pid": proc.pid, "ausgabe": str(out), "start": time.time()}
    state_file(day).write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return info


def _alive(pid: int) -> bool:
    try:
        import psutil

        return psutil.Process(pid).is_running() and psutil.Process(pid).status() != "zombie"
    except Exception:  # noqa: BLE001 — Prozess ist weg
        return False


def status() -> dict:
    path = state_file(private_day())
    if not path.is_file():
        return {"laeuft": False}
    info = json.loads(path.read_text(encoding="utf-8"))
    info["laeuft"] = _alive(int(info["pid"]))
    info["minuten"] = round((time.time() - info["start"]) / 60, 1)
    out = Path(info["ausgabe"])
    lines = out.read_text(encoding="utf-8", errors="replace").splitlines() if out.is_file() else []
    info["letzte_zeilen"] = lines[-12:]
    return info


def wait(max_seconds: int) -> dict:
    deadline = time.monotonic() + max_seconds
    info = status()
    while info.get("laeuft") and time.monotonic() < deadline:
        time.sleep(10)
        info = status()
    return info


def snapshot(action: str) -> dict:
    sys.path.insert(0, str(PROJECT_ROOT / "tools" / "beta_scenarios"))
    import snapshot as snap

    target = private_day() / "vorher.json"
    if action == "save":
        data = snap.take(snap.watched_dirs())
        target.write_text(json.dumps(data), encoding="utf-8")
        return {"gesichert": len(data), "datei": str(target)}
    result = snap.diff(json.loads(target.read_text(encoding="utf-8")), snap.take(snap.watched_dirs()))
    return {k: v[:30] for k, v in result.items()} | {"abweichungen": sum(len(v) for v in result.values())}


def cleanup() -> dict:
    """Sandkästen (Kopien der Einstellungen mit Schlüsseln!) löschen, Reste beenden, Modelle entladen."""
    import psutil

    removed, killed = [], []
    for name in BOXES:
        path = Path(tempfile.gettempdir()) / name
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
            removed.append(name)
    me = os.getpid()
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        cmd = " ".join(proc.info.get("cmdline") or [])
        if proc.info["pid"] != me and any(marker in cmd for marker in LEFTOVER_MARKERS):
            try:
                proc.kill()
                killed.append(proc.info["pid"])
            except psutil.Error:
                pass
    models = []
    try:
        import requests

        for model in requests.get("http://127.0.0.1:11434/api/ps", timeout=3).json().get("models", []):
            subprocess.run(["ollama", "stop", model["name"]], capture_output=True, timeout=60)
            models.append(model["name"])
    except Exception:  # noqa: BLE001 — Ollama aus: nichts zu entladen
        pass
    return {"geloescht": removed, "beendet": killed, "entladen": models}


def compose_plan(new: dict, base: dict) -> dict:
    """Grundplan + neue Schritte; die Block-Reihenfolge des Grundplans bleibt (auftrag.md, Schritt 3.2)."""
    plan = json.loads(json.dumps(base))
    plan["files"] = {**plan.get("files", {}), **new.get("files", {})}
    if new.get("about"):
        plan["about"] = new["about"]
    steps = plan["steps"]
    for step in new.get("steps", []):
        step = dict(step)
        anchor = step.pop("nach", None)
        if anchor is not None:
            places = [i for i, old in enumerate(steps) if old["id"] == anchor]
            if not places:
                raise ValueError(f"{step.get('id')}: unbekannter Anker {anchor!r}")
        else:
            places = [i for i, old in enumerate(steps) if old.get("block") == step.get("block")]
        steps.insert(places[-1] + 1 if places else len(steps), step)
    return plan


def build_plan(new_path: str) -> dict:
    sys.path.insert(0, str(PROJECT_ROOT))
    from tools.beta_scenarios.linie_s import long_session

    new = json.loads(Path(new_path).read_text(encoding="utf-8"))
    plan = compose_plan(new, json.loads(long_session.PLAN_FILE.read_text(encoding="utf-8")))
    target = private_day() / "plan.json"
    target.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    long_session.load_plan(target)                      # prüft IDs, Blöcke, Dateien und Erwartungen
    return {"plan": str(target), "schritte": len(plan["steps"]), "neu": len(new.get("steps", []))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("lauf", choices=("suiten", "electron", "lange-sitzung", "trainingslager", "nutzen"))
    s.add_argument("--plan")
    w = sub.add_parser("warten")
    w.add_argument("--max", type=int, default=540)
    sub.add_parser("status")
    snap = sub.add_parser("snapshot")
    snap.add_argument("aktion", choices=("save", "compare"))
    sub.add_parser("aufraeumen")
    p = sub.add_parser("plan")
    p.add_argument("--neu", required=True)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.cmd == "start":
        result = start(args.lauf, args.plan)
    elif args.cmd == "warten":
        result = wait(min(max(args.max, 10), 570))
    elif args.cmd == "status":
        result = status()
    elif args.cmd == "snapshot":
        result = snapshot(args.aktion)
    elif args.cmd == "plan":
        try:
            result = build_plan(args.neu)
        except (OSError, ValueError, KeyError) as exc:
            result = {"fehler": f"{type(exc).__name__}: {exc}"}
    else:
        result = cleanup()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if "fehler" in result else 0


if __name__ == "__main__":
    sys.exit(main())
