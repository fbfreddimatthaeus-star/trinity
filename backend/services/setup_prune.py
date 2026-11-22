"""Alte Programmdateien nach Update oder Rückkehr wegräumen (Befund A, Nutzer-Freigabe Setup 2026-11-22).

Nach der Rückkehr 21.11 → 17.11 blieben 34 Dateien liegen, die nur 21.11 hatte. tools/make_setup.py schreibt deshalb
die Liste der Programmdateien des Builds nach `tools/setup/program_files.txt`. Das Setup ruft dieses Modul erst auf,
wenn alle Dateien kopiert sind ([Run] in tools/setup/trinity.iss). Bricht das Setup vorher ab, bleibt alles stehen.

Gelöscht wird nur unter den Programmordnern (ROOTS und electron/*.js), was nicht in der Liste steht. Nie memory,
config, logs, extensions, .git, python oder eigene Stimm-Dateien in electron/assets/voices. Eigene Kern-Änderungen aus
dem Entwicklermodus bleiben im lokalen Git-Verlauf (das Setup fragt vorher).

Aufruf (nur durch das Setup): python -m backend.services.setup_prune
"""
from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LIST = Path("tools") / "setup" / "program_files.txt"
ROOTS = ("backend", "tools", "electron/renderer", "electron/test")
# Ohne diese Einträge ist die Liste kaputt: dann nichts löschen
REQUIRED = ("backend/main.py", "electron/main.js")


def program_files(app: Path) -> list[str]:
    """Programmdateien unter `app`, relativ mit `/`. __pycache__ zählt nicht: Python lädt keine .pyc ohne Quelle.
    results-Ordner auch nicht: dort legt das Trainingslager im Programm seine Berichte ab
    (tools/beta_scenarios/challenge/results/<lauf>), die ein Update nicht löschen darf."""
    files = [p for root in ROOTS for p in (app / root).rglob("*") if p.is_file()]
    files += [p for p in (app / "electron").glob("*.js") if p.is_file()]
    return sorted(rel for rel in (p.relative_to(app).as_posix() for p in files)
                  if "/__pycache__/" not in rel and "/results/" not in rel)


def write_list(app: Path) -> Path:
    """Beim Bauen (tools/make_setup.py), nachdem alles im Bauordner liegt."""
    path = app / LIST
    path.write_text("\n".join(program_files(app)) + "\n", encoding="utf-8")
    return path


def prune(app: Path = PROJECT_ROOT) -> list[str]:
    try:
        keep = set((app / LIST).read_text(encoding="utf-8").splitlines())
    except OSError:
        return []                       # Entwickler-Ordner oder Build ohne Liste: nichts löschen
    if not all(need in keep for need in REQUIRED):
        return []
    keep.add(LIST.as_posix())
    removed = []
    for rel in program_files(app):
        if rel not in keep:
            try:
                (app / rel).unlink()
                removed.append(rel)
            except OSError:
                pass
    for root in ROOTS:                  # leer gewordene Ordner, die tiefsten zuerst
        for folder in sorted((p for p in (app / root).rglob("*") if p.is_dir()), key=lambda p: -len(p.parts)):
            try:
                folder.rmdir()
            except OSError:
                pass                    # nicht leer
    return removed


if __name__ == "__main__":
    print(f"{len(prune())} alte Programmdateien entfernt.")
