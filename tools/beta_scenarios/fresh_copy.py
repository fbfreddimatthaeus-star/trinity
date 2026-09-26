"""Frisch-Installation wie bei einem Beta-Tester: den COMMITTETEN Stand klonen (nicht die
Arbeitskopie kopieren — nur so fallen Dateien auf, die gebraucht, aber nie committet oder von
.gitignore verschluckt wurden) und optional das echte install.bat laufen lassen.

    python tools/beta_scenarios/fresh_copy.py clone   --target "C:/trinity-fresh-test/Trinity Test" [--install]
    python tools/beta_scenarios/fresh_copy.py cleanup --target "C:/trinity-fresh-test/Trinity Test"

clone    git clone des aktuellen Branches; --install führt danach .\\install.bat aus (~10 min, ~2 GB).
cleanup  beendet Prozesse, die in der Kopie laufen (z.B. offene cmd-Fenster), löscht die Kopie und
         meldet, ob ein beim Test angelegter Standard-Vault C:\\trinity-vault nur die Vorlage enthält.
Der Zielpfad enthält absichtlich ein Leerzeichen (Tester-Realität).
"""
from __future__ import annotations

import argparse
import os
import shutil
import stat
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VAULT = Path("C:/trinity-vault")


def current_branch() -> str:
    return subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=PROJECT_ROOT,
                          capture_output=True, text=True, check=True).stdout.strip()


def clone(target: Path, install: bool = False) -> int:
    if target.exists():
        raise SystemExit(f"{target} existiert schon — erst cleanup.")
    target.parent.mkdir(parents=True, exist_ok=True)
    branch = current_branch()
    subprocess.run(["git", "clone", "--branch", branch, "--single-branch", str(PROJECT_ROOT), str(target)], check=True)
    print(f"Geklont: {branch} -> {target}")
    if not install:
        return 0
    # .\ ist nötig: auf diesem PC gilt NoDefaultCurrentDirectoryInExePath=1.
    result = subprocess.run(["cmd.exe", "/c", ".\\install.bat"], cwd=target, stdin=subprocess.DEVNULL)
    print("install.bat Exit-Code:", result.returncode)
    return result.returncode


def _processes_inside(target: Path) -> list:
    import psutil

    inside = []
    wanted = str(target.resolve()).lower()
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            cwd = proc.cwd().lower()
        except (psutil.Error, OSError):
            cwd = ""
        cmd = " ".join(proc.info["cmdline"] or []).lower()
        if cwd.startswith(wanted) or wanted in cmd:
            inside.append(proc)
    return inside


def _make_writable(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)  # .git-Objekte sind schreibgeschützt
    func(path)


def vault_is_template_only(vault: Path = DEFAULT_VAULT) -> bool | None:
    """None = kein Vault da; True = nur Dateien der Vorlage (gefahrlos löschbar)."""
    if not vault.exists():
        return None
    template = PROJECT_ROOT / "config" / "vault_template"
    allowed = {p.relative_to(template).as_posix() for p in template.rglob("*") if p.is_file()} if template.is_dir() else set()
    present = {p.relative_to(vault).as_posix() for p in vault.rglob("*") if p.is_file()}
    return present <= allowed


def cleanup(target: Path) -> None:
    for proc in _processes_inside(target):
        try:
            print("beende", proc.pid, proc.info["name"])
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
    if target.exists():
        shutil.rmtree(target, onerror=_make_writable)
        print("gelöscht:", target)
    state = vault_is_template_only()
    if state is True:
        print(f"{DEFAULT_VAULT} enthält nur die Vorlage — kann gelöscht werden (von Hand, liegt direkt unter C:\\).")
    elif state is False:
        print(f"ACHTUNG: {DEFAULT_VAULT} enthält mehr als die Vorlage — NICHT löschen, erst ansehen.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("clone")
    c.add_argument("--target", required=True, type=Path)
    c.add_argument("--install", action="store_true")
    d = sub.add_parser("cleanup")
    d.add_argument("--target", required=True, type=Path)
    args = parser.parse_args()
    if args.cmd == "clone":
        raise SystemExit(clone(args.target, args.install))
    cleanup(args.target)


if __name__ == "__main__":
    main()
