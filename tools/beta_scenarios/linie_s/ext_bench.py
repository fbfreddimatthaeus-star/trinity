"""Linie S, Erweiterungs-Aufgaben (Zieldatei v5.2 Anhang B.12, 2026-11-07).

Misst den Modellschritt der Selbstentwicklung auf Erweiterungen (7.2 Schritt 3) — genau die Funktionen, die der
echte Zyklus benutzt:
    skill  wiederholte Anfragen -> Skill-Erweiterung   (self_optimize._describe_new_skill)
    style  Stilkorrekturen      -> Verhaltens-Profil   (self_optimize.profile_from_corrections: Filter + Modell)
Bewertung ohne Modell-Richter:
    skill  Vorschlag ja/nein wie erwartet; Art (kind) passt; die Stichwörter erkennen mindestens 2/3 der ungesehenen
           Umformulierungen (positive) und keinen Gegensatz (negative); gültig nach extensions.load_extension
    style  Vorschlag ja/nein wie erwartet; das Profil nennt je Gruppe in profile_groups mindestens ein Wort und keins
           aus profile_none; gültig (Länge, Prompt-Sperre)
Offene Aufgaben: tasks_ext.json. Finale: <Privatordner>/ext_final/tasks.json — einmal je Kandidat (runner.py).
Läuft über runner.py (--suite ext), nie mit echten Gesprächen: Gesprächsinhalte dürften nur zu Groq (Zieldatei 4.5).
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
TUNE_FILE = HERE / "tasks_ext.json"
FINAL_SET = "ext_final"
KINDS = ("skill", "style")


def validate(task: dict) -> None:
    if not isinstance(task.get("id"), str) or task.get("kind") not in KINDS:
        raise ValueError(f"Aufgabe ohne id/kind: {task!r}"[:200])
    expect = task.get("expect")
    if not isinstance(expect, dict) or not isinstance(expect.get("suggest"), bool):
        raise ValueError(f"{task['id']}: expect.suggest fehlt")
    if task["kind"] == "skill":
        if len(task.get("requests") or []) < 5:
            raise ValueError(f"{task['id']}: mindestens 5 Anfragen (wie die Selbstentwicklung)")
        if expect["suggest"] and not (expect.get("kinds") and expect.get("positive") and expect.get("negative")):
            raise ValueError(f"{task['id']}: kinds, positive und negative fehlen")
    elif not task.get("corrections") or (expect["suggest"] and not expect.get("profile_groups")):
        raise ValueError(f"{task['id']}: corrections bzw. profile_groups fehlen")


def load(split: str = "tune", folder: Path | None = None) -> list[dict]:
    if split == "final":
        path = (folder / FINAL_SET / "tasks.json") if folder is not None else None
        if path is None or not path.is_file():
            return []
    else:
        path = TUNE_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    tasks = data["tasks"] if isinstance(data, dict) else data
    for task in tasks:
        validate(task)
    return tasks


def _skill_kind(content: dict) -> str:
    return content.get("action") or ("prompt" if "prompt" in content else "answer")


def evaluate(task: dict, router) -> dict:
    """Eine Aufgabe, ein Lauf -> {passed, reason, detail}. Nie eine Exception (ein Modellfehler ist ein Fehlschlag)."""
    from backend.agents.orchestrator import keyword_hit
    from backend.services import self_optimize

    expect = task["expect"]
    started = time.monotonic()
    detail: dict = {}
    try:
        if task["kind"] == "skill":
            group = {"examples": task["requests"], "count": len(task["requests"])}
            idea = self_optimize._describe_new_skill(router, group, task.get("others") or [])
        else:
            # wie im Zyklus: erst der Filter ohne Modell, dann der Modellschritt (Messfehler vom 07.11. behoben)
            idea = self_optimize.profile_from_corrections(router, task["corrections"])
    except Exception as exc:  # noqa: BLE001
        return {"passed": False, "reason": f"Fehler: {exc}"[:200], "detail": detail,
                "seconds": round(time.monotonic() - started, 1)}
    seconds = round(time.monotonic() - started, 1)
    if not expect["suggest"]:
        if idea is not None:
            detail["extension"] = idea["extension"]
        return {"passed": idea is None, "reason": "" if idea is None else "Vorschlag, obwohl keiner nötig war",
                "detail": detail, "seconds": seconds}
    if idea is None:
        return {"passed": False, "reason": "kein (gültiger) Vorschlag", "detail": detail, "seconds": seconds}
    files = idea["extension"]["files"]
    detail["extension"] = idea["extension"]
    if task["kind"] == "skill":
        content = files["skill.json"]
        kind, keywords = _skill_kind(content), content["keywords"]
        positive = [p for p in expect["positive"] if any(keyword_hit(k, p.lower()) for k in keywords)]
        negative = [n for n in expect["negative"] if any(keyword_hit(k, n.lower()) for k in keywords)]
        need = math.ceil(len(expect["positive"]) * 2 / 3)
        detail.update(kind=kind, keywords=keywords, positive_hits=len(positive), negative_hits=negative)
        problems = []
        if kind not in expect["kinds"]:
            problems.append(f"Art {kind}, erwartet {'/'.join(expect['kinds'])}")
        if len(positive) < need:
            problems.append(f"erkennt {len(positive)} von {len(expect['positive'])} Umformulierungen (nötig {need})")
        if negative:
            problems.append(f"kapert {negative[0]!r}")
    else:
        profile = str(files["profile.md"]).lower()
        missing = [group for group in expect["profile_groups"] if not any(word in profile for word in group)]
        bad = [word for word in expect.get("profile_none", []) if word in profile]
        detail.update(profile=files["profile.md"])
        problems = [f"nennt nichts aus {group}" for group in missing] + [f"enthält {word!r}" for word in bad]
    return {"passed": not problems, "reason": "; ".join(problems), "detail": detail, "seconds": seconds}


def run(adapter, task_list: list[dict], runs: int, out_file: Path) -> list[dict]:
    """Wie runner.run_s1: fortsetzbar über out_file, jede Aufgabe `runs`-mal."""
    records = json.loads(out_file.read_text(encoding="utf-8")) if out_file.is_file() else []
    done = {(r["task"], r["run"]) for r in records}
    for run_no in range(1, runs + 1):
        for task in task_list:
            if (task["id"], run_no) in done:
                continue
            if getattr(adapter, "aborted", None):
                print(f"ABBRUCH: {adapter.aborted}", flush=True)
                return records
            result = evaluate(task, adapter)
            records.append({"task": task["id"], "kind": task["kind"], "run": run_no, **result,
                            "finished": datetime.now(timezone.utc).isoformat(timespec="seconds")})
            out_file.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{'OK  ' if result['passed'] else 'FAIL'} EXT {task['id']:14s} Lauf {run_no} "
                  f"({result['seconds']:>5} s) {result['reason'][:120]}", flush=True)
    return records


def table(records: list[dict]) -> list[str]:
    lines = ["| Aufgabe | Art | bestanden | Gründe |", "|---|---|---|---|"]
    for task_id in dict.fromkeys(r["task"] for r in records):
        rows = [r for r in records if r["task"] == task_id]
        reasons = "; ".join(dict.fromkeys(r["reason"] for r in rows if r["reason"]))
        lines.append(f"| {task_id} | {rows[0]['kind']} | {sum(r['passed'] for r in rows)}/{len(rows)} | {reasons[:160]} |")
    passed = sum(r["passed"] for r in records)
    lines.append(f"| **gesamt** | | **{passed}/{len(records)} ({round(100 * passed / max(len(records), 1))} %)** | |")
    return lines
