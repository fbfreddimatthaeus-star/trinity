"""
ChangeCheck — Wirkungsprüfung für jeden Selbstentwicklungs-Vorschlag (P1.0, 2026-09-27).

Testplan 2026-09-27 (echt): der erste echt genehmigte Vorschlag brachte zwei neue
Methoden in windows_agent.py, die nichts aufruft — die Testsuite war grün, weil
nichts sie berührt, die Wirkung war null (zurückgenommen, 160f61c). Der Rauchtest
aus 4.2a (intent_probe.py) gilt nur für neue Intents; das hier gilt für alle.

Statisch — liest nur Dateien, führt keinen Kandidaten-Code aus. Vergleicht die
Zieldatei vor dem Patch (HEAD des Worktrees = Momentaufnahme des Live-Baums) mit
dem Stand danach:

- NEUE Funktionen/Methoden/Klassen müssen irgendwo im Backend (ohne Tests)
  verwendet werden: als Name oder Attribut (`self.x`, `modul.x`) oder als Text
  (Handler-Tabellen wie PANEL_WS_HANDLERS nennen Methoden als String) —
  Docstrings und Kommentare zählen nicht.
  `handle_<intent>` gilt als verwendet, wenn <intent> ein Schlüssel in
  INTENT_KEYWORDS ist — main.py ruft diese Handler per getattr auf. Dunder-
  Methoden gelten immer als verwendet. Kommentare zählen nicht.
- GEÄNDERTE bestehende Funktionen werden mit den Dateien genannt, die sie
  verwenden — für die Telegram-Nachricht: was sich ändert und wer es benutzt,
  kein Code (Zieldatei-Regel ④).

Grenze: ein gleichnamiger Aufruf anderswo (z.B. eine andere Klasse mit einer
Methode gleichen Namens) zählt als Verwendung — die Prüfung ist eher großzügig.
"""
from __future__ import annotations

import ast
import io
import logging
import re
import subprocess
import tokenize
from pathlib import Path
from typing import Any

logger = logging.getLogger("trinity.change_check")

MAX_CALLERS_SHOWN = 3
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _definitions(source: str) -> dict[str, str | None]:
    """{"funktion" | "Klasse" | "Klasse.methode": ast.dump der Funktion (None bei Klassen)} —
    ohne Zeilennummern, damit reine Verschiebungen nicht als Änderung zählen."""
    found: dict[str, str | None] = {}
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found[node.name] = ast.dump(node)
        elif isinstance(node, ast.ClassDef):
            found[node.name] = None
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    found[f"{node.name}.{item.name}"] = ast.dump(item)
    return found


def _intent_keys(source: str) -> set[str]:
    """Schlüssel von INTENT_KEYWORDS in orchestrator.py (für die getattr-Handler in main.py)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else (node.targets[0] if isinstance(node, ast.Assign) else None)
        if isinstance(target, ast.Name) and target.id == "INTENT_KEYWORDS" and isinstance(node.value, ast.Dict):
            return {key.value for key in node.value.keys if isinstance(key, ast.Constant) and isinstance(key.value, str)}
    return set()


def _usages(backend_dir: Path) -> dict[str, set[str]]:
    """{bezeichner: {dateien}} über alle Backend-Dateien außer Tests — Namen (außer direkt hinter
    def/class) und Bezeichner in Strings, keine Kommentare."""
    usages: dict[str, set[str]] = {}
    for path in sorted(backend_dir.rglob("*.py")):
        rel = path.relative_to(backend_dir.parent).as_posix()
        if "/tests/" in f"/{rel}" or "__pycache__" in rel:
            continue
        try:
            tokens = list(tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline))
        except (OSError, UnicodeDecodeError, tokenize.TokenError, SyntaxError, IndentationError):
            continue
        previous = None
        statement_start = True
        for token in tokens:
            if token.type == tokenize.NAME:
                if not (previous is not None and previous.type == tokenize.NAME and previous.string in ("def", "class")):
                    usages.setdefault(token.string, set()).add(rel)
            elif token.type == tokenize.STRING and not statement_start:
                # Ein String am Anfang einer Anweisung ist ein Docstring/Kommentar-String — die Erwähnung
                # eines Namens dort ist kein Aufruf (echt gesehen: classify_intent „benutzt in“ self_optimize.py).
                for word in _IDENTIFIER.findall(token.string):
                    usages.setdefault(word, set()).add(rel)
            if token.type in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT):
                statement_start = True
            elif token.type not in (tokenize.NL, tokenize.COMMENT):
                statement_start = False
            if token.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT):
                previous = token
    return usages


def _base_source(worktree: Path, target_file: str) -> str:
    """Die Zieldatei im HEAD des Worktrees (= vor dem Patch); leer, wenn sie neu ist."""
    try:
        result = subprocess.run(["git", "show", f"HEAD:{target_file}"], cwd=str(worktree), capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout if result.returncode == 0 else ""


def check(worktree_path: str, target_file: str) -> dict[str, Any]:
    """Nie eine Exception. {"ok", "new", "changed", "unused", "callers": {name: [dateien]}, "problems"}."""
    result: dict[str, Any] = {"ok": False, "new": [], "changed": [], "unused": [], "callers": {}, "problems": []}
    worktree = Path(worktree_path)
    try:
        after = _definitions((worktree / target_file).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError) as exc:
        result["problems"].append(f"{target_file} lässt sich nach dem Patch nicht lesen: {exc}")
        return result
    try:
        before = _definitions(_base_source(worktree, target_file) or "")
    except (SyntaxError, ValueError):
        before = {}

    new = [name for name in after if name not in before]
    changed = [name for name, dump in after.items()
               if name in before and dump is not None and before[name] != dump]
    usages = _usages(worktree / "backend")
    orchestrator = worktree / "backend" / "agents" / "orchestrator.py"
    intents = _intent_keys(orchestrator.read_text(encoding="utf-8")) if orchestrator.exists() else set()

    for name in new + changed:
        short = name.rsplit(".", 1)[-1]
        files = sorted(usages.get(short, set()))
        if short.startswith("handle_") and short[len("handle_"):] in intents:
            files = sorted(set(files) | {"backend/main.py"})              # getattr(self.orchestrator, f"handle_{intent}")
        if short.startswith("__") and short.endswith("__"):
            files = files or ["(Python)"]
        result["callers"][name] = files[:MAX_CALLERS_SHOWN]
        if name in new and not files:
            result["unused"].append(name)
    result["new"], result["changed"] = new, changed
    for name in result["unused"]:
        result["problems"].append(f"{name} wird nirgends aufgerufen — die Änderung hätte keine Wirkung")
    result["ok"] = not result["problems"]
    return result


def check_files(worktree_path: str, target_files: list[str]) -> dict[str, Any]:
    """Zieldatei 4.9 (mehrere Zieldateien): check() je Datei, zusammengefasst. Aufrufe zählen im ganzen Backend —
    eine neue Funktion in der einen Datei, die die andere aufruft, gilt also als verwendet."""
    merged: dict[str, Any] = {"ok": True, "new": [], "changed": [], "unused": [], "callers": {}, "problems": []}
    for target_file in target_files:
        single = check(worktree_path, target_file)
        merged["ok"] = merged["ok"] and single["ok"]
        for key in ("new", "changed", "unused", "problems"):
            merged[key] += single[key]
        merged["callers"].update(single["callers"])
    return merged


def describe(effect: dict[str, Any]) -> str:
    """Eine Zeile für die Telegram-Nachricht — Ergebnis, kein Code."""
    def label(name: str) -> str:
        files = [Path(f).name for f in effect.get("callers", {}).get(name, [])]
        return f"{name} (benutzt in {', '.join(files)})" if files else name

    parts = []
    if effect.get("new"):
        parts.append("neu: " + "; ".join(label(n) for n in effect["new"]))
    if effect.get("changed"):
        parts.append("geändert: " + "; ".join(label(n) for n in effect["changed"]))
    return " · ".join(parts) or "keine Funktion neu oder geändert (nur Werte/Einträge)"
