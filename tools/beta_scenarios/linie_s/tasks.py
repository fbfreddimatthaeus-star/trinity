"""S1-Aufgaben laden, prüfen und ihren Ausgangszustand (Fixture) bauen.

Ausgangszustand = der feste Commit aus tasks_tune.json (`fixed_commit`), per `git archive` in einen
Wegwerf-Ordner entpackt, plus die Setup-Schritte der Aufgabe (z.B. Stufe 3: Fehler und roter Test), dann
als eigenes Git-Repo committet — change_check.py liest den Stand VOR dem Patch aus HEAD, wie im Worktree
der echten Pipeline. Der Benchmark-Ordner selbst kommt nie in die Fixture.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path

from . import private

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
TUNE_FILE = HERE / "tasks_tune.json"
STAGES = {
    1: "neue Funktion samt Aufruf",
    2: "Verhalten einer bestehenden Methode ändern",
    3: "Fehler beheben mit vorhandenem rotem Test",
    4: "Änderung über zwei Dateien",
    5: "neuer Intent (INTENT_KEYWORDS + handle_<name>)",
    6: "Test zu bestehendem Code schreiben",
}
_EXCLUDE_PREFIX = "tools/beta_scenarios/linie_s/"


class TaskError(ValueError):
    pass


def validate(task: dict) -> None:
    """Wirft TaskError, wenn eine Aufgabe unvollständig ist — lieber beim Laden als mitten im Lauf."""
    for key in ("id", "stage", "split", "targets", "description"):
        if key not in task:
            raise TaskError(f"Aufgabe ohne '{key}': {task.get('id', '?')}")
    if task["stage"] not in STAGES:
        raise TaskError(f"{task['id']}: unbekannte Stufe {task['stage']}")
    if task["split"] not in ("tune", "final"):
        raise TaskError(f"{task['id']}: split muss tune oder final sein")
    targets = task["targets"]
    if not isinstance(targets, list) or not targets or not all(isinstance(t, str) for t in targets):
        raise TaskError(f"{task['id']}: targets muss eine nicht leere Liste von Pfaden sein")
    if task["stage"] == 4 and len(targets) != 2:
        raise TaskError(f"{task['id']}: Stufe 4 braucht genau zwei Zieldateien")
    if task["stage"] != 4 and len(targets) != 1:
        raise TaskError(f"{task['id']}: nur Stufe 4 hat mehrere Zieldateien")
    if task["stage"] == 5:
        intent = task.get("intent") or {}
        if not intent.get("name") or not intent.get("examples"):
            raise TaskError(f"{task['id']}: Stufe 5 braucht intent.name und intent.examples")
    for op in task.get("setup", []):
        if op.get("op") not in ("replace", "write") or "file" not in op:
            raise TaskError(f"{task['id']}: unbekannter Setup-Schritt {op}")


def load_tune(path: Path = TUNE_FILE) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    for task in data["tasks"]:
        validate(task)
        if task["split"] != "tune":
            raise TaskError(f"{task['id']}: im Repo liegen nur tune-Aufgaben")
    return data


def load(split: str = "tune", folder: Path | None = None, final_set: str = "final") -> tuple[str, list[dict]]:
    """(fester Commit, Aufgaben). split: tune | final | all. Finale Aufgaben kommen nur aus dem
    Privatordner (Satz `final_set`); fehlt er, ist die Liste für 'final' leer."""
    data = load_tune()
    tasks = list(data["tasks"]) if split in ("tune", "all") else []
    if split in ("final", "all"):
        for task in private.final_tasks(folder, final_set):
            validate(task)
            tasks.append(task)
    ids = [t["id"] for t in tasks]
    if len(ids) != len(set(ids)):
        raise TaskError("doppelte Aufgaben-IDs")
    return data["fixed_commit"], tasks


# ----------------------------------------------------------------------
# Fixture
# ----------------------------------------------------------------------
def remove_tree(path: Path) -> None:
    """shutil.rmtree, das auch Gits schreibgeschützte Objektdateien löscht (Windows)."""
    def _writable(func, target, _exc):
        os.chmod(target, stat.S_IWRITE)
        func(target)

    if Path(path).exists():
        shutil.rmtree(path, onerror=_writable)


def _git(args: list[str], cwd: Path, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True, **kwargs)


def build_base(commit: str, cache_root: Path, repo: Path = PROJECT_ROOT) -> Path:
    """Den festen Commit einmal entpacken (zwischengespeichert je Commit)."""
    full = _git(["rev-parse", commit], repo).stdout.strip()
    base = Path(cache_root) / f"base-{full[:12]}"
    marker = base / ".linie_s_base"
    if marker.is_file():
        return base
    remove_tree(base)
    archive = subprocess.run(["git", "archive", "--format=tar", full], cwd=str(repo), capture_output=True, check=True)
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        members = [m for m in tar.getmembers()
                   if not (m.name + "/").startswith(_EXCLUDE_PREFIX)]   # auch der Ordner selbst ("…/linie_s")
        tar.extractall(base, members=members, filter="data")
    marker.write_text(full, encoding="utf-8")
    return base


def apply_ops(root: Path, ops: list[dict]) -> None:
    """Setup-/Lösungsschritte anwenden. "\\n" in old/new wird an die Zeilenenden der Datei angepasst;
    ein replace muss genau einmal passen, sonst ist die Aufgabe kaputt (TaskError)."""
    for op in ops:
        path = Path(root) / op["file"]
        if op["op"] == "write":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(op["content"].encode("utf-8"))
            continue
        data = path.read_bytes()
        crlf = data.count(b"\r\n") > data.count(b"\n") / 2
        old, new = op["old"].encode("utf-8"), op["new"].encode("utf-8")
        if crlf:
            old, new = old.replace(b"\n", b"\r\n"), new.replace(b"\n", b"\r\n")
        found = data.count(old)
        if found != 1:
            raise TaskError(f"{op['file']}: Ersetzung passt {found}x statt 1x: {op['old'][:60]!r}")
        path.write_bytes(data.replace(old, new))


def make_fixture(task: dict, base: Path, dest: Path) -> Path:
    """Frische Kopie des festen Commits + Setup der Aufgabe, als Git-Repo mit einem Commit."""
    dest = Path(dest)
    remove_tree(dest)
    shutil.copytree(base, dest, ignore=shutil.ignore_patterns(".linie_s_base"))
    apply_ops(dest, task.get("setup", []))
    _git(["init", "-q"], dest)
    _git(["-c", "user.email=benchmark@trinity.local", "-c", "user.name=linie-s", "add", "-A"], dest)
    _git(["-c", "user.email=benchmark@trinity.local", "-c", "user.name=linie-s", "commit", "-q", "-m",
          f"fixture {task['id']}"], dest)
    return dest
