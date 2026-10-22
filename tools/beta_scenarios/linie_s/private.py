"""Privatordner des Benchmarks: versteckte Prüfskripte, Referenzlösungen und die 8 finalen Aufgaben.

Liegt bewusst AUSSERHALB von Repo und Vault (Zieldatei "Maßstab-Schutz"):
    %USERPROFILE%\\trinity-benchmark-private\\
        checks\\<aufgabe>.py        verstecktes Verhaltensskript je Aufgabe (Exit 0 = bestanden)
        solutions\\<aufgabe>.json   Referenzlösung (nur für validate_tasks.py — nie für das Modell)
        final\\tasks_final.json     die 8 finalen Aufgaben (nie zum Einstellen benutzen)
Überschreibbar mit TRINITY_BENCHMARK_PRIVATE (Tests, andere Maschine). Fehlt der Ordner, laufen nur die
offenen Aufgaben — und auch die nur mit dem, was ohne verstecktes Skript prüfbar ist (siehe s1.py).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_VAR = "TRINITY_BENCHMARK_PRIVATE"
DIRNAME = "trinity-benchmark-private"


class PrivateDirError(RuntimeError):
    """Der Privatordner liegt an einer Stelle, die Trinity sehen könnte (Repo oder Vault)."""


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


def private_dir(vault_path: str | None = None) -> Path:
    """Pfad des Privatordners (muss nicht existieren). Wirft PrivateDirError, wenn er im Repo oder
    im Vault läge — dort fände ihn Trinity (Worktree, Codebase-RAG, Gedächtnis)."""
    configured = os.environ.get(ENV_VAR, "").strip()
    if configured:
        path = Path(configured)
    else:
        home = os.environ.get("USERPROFILE") or str(Path.home())
        path = Path(home) / DIRNAME
    if _inside(path, PROJECT_ROOT):
        raise PrivateDirError(f"Privatordner {path} liegt im Repo — dort sähe ihn die Selbstentwicklung")
    if vault_path and _inside(path, Path(vault_path)):
        raise PrivateDirError(f"Privatordner {path} liegt im Vault — dort sähe ihn Trinitys Gedächtnis")
    return path


def available(folder: Path | None = None) -> bool:
    folder = folder or private_dir()
    return (folder / "checks").is_dir()


def check_script(task_id: str, folder: Path | None = None) -> Path | None:
    path = (folder or private_dir()) / "checks" / f"{task_id}.py"
    return path if path.is_file() else None


def solution(task_id: str, folder: Path | None = None) -> list[dict] | None:
    path = (folder or private_dir()) / "solutions" / f"{task_id}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def final_tasks(folder: Path | None = None) -> list[dict]:
    path = (folder or private_dir()) / "final" / "tasks_final.json"
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data.get("tasks", []))


def final_evaluations(folder: Path | None = None) -> dict:
    """Welche Kandidaten die finalen Aufgaben schon gesehen haben ({Kandidat: {model, date, out}}). Die Zieldatei
    erlaubt sie EINMAL je Modell — wer sie öfter liefe, könnte doch auf sie hin einstellen."""
    path = (folder or private_dir()) / "final" / "evaluated.json"
    if not path.is_file():
        return {}
    try:
        return dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def record_final_evaluation(candidate: str, model: str, date: str, out: str, folder: Path | None = None) -> None:
    folder = folder or private_dir()
    done = final_evaluations(folder)
    done[candidate] = {"model": model, "date": date, "out": out}
    (folder / "final").mkdir(parents=True, exist_ok=True)
    (folder / "final" / "evaluated.json").write_text(json.dumps(done, ensure_ascii=False, indent=2), encoding="utf-8")
