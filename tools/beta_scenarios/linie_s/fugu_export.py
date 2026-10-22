"""Linie S Phase 2 — Ergebnisse der Mehrmodell-Läufe für Fugu (Zieldatei: "in einem für Fugu lesbaren Format
exportieren; NICHT in memory/fugu_router.json schreiben, bevor ich es freigebe").

Fugu lernt aus `quality_score`-Einträgen (backend/services/fugu_router.collect_samples): Modell ("arm"), Frage,
Note 1..5. Jeder S1-Lauf wird ein Eintrag: bestanden im ersten Versuch = 5, nach der Reparatur = 3, nicht
bestanden = 1. Nur offene (tune-)Läufe — finale Aufgaben bleiben im Privatordner.

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.fugu_export results\\2026-10-22_A-phase3 results\\2026-10-22_B
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import tasks

HERE = Path(__file__).resolve().parent
SCORE_FIRST, SCORE_REPAIRED, SCORE_FAILED = 5, 3, 1


def arm_for(meta: dict) -> str:
    """Wie fugu_router.arm_from_source: lokal der Modellname, Cloud "cloud:<anbieter>:<modell>"."""
    model = meta.get("model") or {}
    provider, name = str(model.get("provider") or ""), str(model.get("model") or "")
    return name if provider == "ollama" else f"cloud:{provider}:{name}"


def export(result_dirs: list[Path]) -> list[dict]:
    descriptions = {t["id"]: t["description"] for t in tasks.load("tune")[1]}
    entries: list[dict] = []
    for folder in result_dirs:
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        if meta.get("split", "tune") != "tune":
            raise ValueError(f"{folder}: nur tune-Läufe exportieren — finale Aufgaben bleiben privat")
        arm = arm_for(meta)
        for record in json.loads((folder / "s1.json").read_text(encoding="utf-8")):
            if record.get("split", "tune") != "tune" or record["task"] not in descriptions:
                continue
            score = SCORE_FIRST if record.get("first_try") else SCORE_REPAIRED if record.get("after_repair") \
                else SCORE_FAILED
            entries.append({"type": "quality_score", "arm": arm, "question": descriptions[record["task"]],
                            "task_type": "code", "score": score, "timestamp": record.get("finished", ""),
                            "source": f"linie_s/{folder.name}/{record['task']}/lauf{record.get('run')}"})
    return entries


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "fugu_export.json")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    entries = export([p if p.is_absolute() else HERE / p for p in args.results])
    args.out.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
    arms: dict[str, list[int]] = {}
    for entry in entries:
        arms.setdefault(entry["arm"], []).append(entry["score"])
    for arm, scores in arms.items():
        print(f"{arm}: {len(scores)} Läufe, Mittel {sum(scores) / len(scores):.2f}")
    print(f"-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
