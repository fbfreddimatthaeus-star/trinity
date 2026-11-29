"""Vor einem Commit: Steuerzeichen, gemischte Zeilenenden und kaputte .bat-Dateien finden.

    python tools/beta_scenarios/scan_files.py            # alle geänderten und neuen Dateien (git)
    python tools/beta_scenarios/scan_files.py a.py b.js  # nur diese

Meldet: Steuerzeichen (außer Tab/CR/LF), gemischte Zeilenenden in EINER Datei, .bat ohne
durchgehendes CRLF oder mit Nicht-ASCII (cmd.exe liest .bat in der OEM-Codepage).
Exit-Code 1 bei Funden. Hintergrund: 2026-09-21 landete ein Tab-Zeichen per Heredoc in
start-trinity.bat, die Edit-Werkzeuge schrieben mehrfach CRLF-Dateien als LF zurück.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Marketplace §12 (Secret-Scan): ein privater Schlüssel darf in keiner Datei liegen, gleich welcher Endung
PRIVATE_KEY_RE = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----")
TEXT_SUFFIXES = {".py", ".js", ".html", ".css", ".json", ".md", ".bat", ".cmd", ".txt", ".toml", ".cfg", ".yml", ".yaml"}


def changed_files(root: Path = PROJECT_ROOT) -> list[Path]:
    out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=root,
                         capture_output=True, text=True, check=False).stdout
    files = []
    for line in out.splitlines():
        name = line[3:].strip().strip('"')
        if " -> " in name:
            name = name.split(" -> ", 1)[1]
        path = root / name
        if path.is_file():
            files.append(path)
    return files


def check(path: Path) -> list[str]:
    try:
        data = path.read_bytes()
    except OSError:
        return []
    problems = ["privater Schlüssel (PEM)"] if PRIVATE_KEY_RE.search(data) else []
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return problems
    for index, byte in enumerate(data):
        if byte < 32 and byte not in (9, 10, 13):
            line = data[:index].count(b"\n") + 1
            problems.append(f"Steuerzeichen 0x{byte:02x} in Zeile {line}")
            break
    crlf = data.count(b"\r\n")
    bare_lf = data.count(b"\n") - crlf
    if crlf and bare_lf:
        problems.append(f"gemischte Zeilenenden ({crlf}x CRLF, {bare_lf}x LF)")
    if path.suffix.lower() in (".bat", ".cmd"):
        if bare_lf:
            problems.append("Batch-Datei braucht durchgehend CRLF")
        if any(b > 127 for b in data):
            problems.append("Batch-Datei enthält Nicht-ASCII-Zeichen")
        if b"\t" in data:
            problems.append("Batch-Datei enthält Tab-Zeichen")
    return problems


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv[1:]] or changed_files()
    found = 0
    for path in files:
        for problem in check(path):
            print(f"{path}: {problem}")
            found += 1
    print(f"{len(files)} Dateien geprüft, {found} Funde")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
