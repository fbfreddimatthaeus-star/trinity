"""Coding mit Trinity im Terminal (Nutzer-Auftrag 2026-11-11, `trinity` aus backend/cli.py).

Ablauf je Auftrag:
1. **Trinitys Orchestrator** (Rolle `orchestrator`, Standard das lokale Hauptmodell) zerlegt den Auftrag in 1–4 Schritte
   und gibt jedem eine Rolle und einen eigenen Prompt: `erklaeren` (lesen, antworten), `aendern` (Dateien ändern,
   Befehle), `pruefen` (Änderungen und Testausgaben bewerten).
2. Jede Rolle arbeitet mit ihrer **Modell-Kette** (Hierarchie, frei einstellbar in `code_agent.roles`, lokal und Cloud
   gemischt): das erste erreichbare Modell gewinnt, bei einem Fehler übernimmt das nächste. Cloud-Modelle kommen nur
   dran, wenn der Ordner das erlaubt (`file_access`, `cloud: true`), und laufen immer durch die Datenschleuse.
3. Die Ergebnisse gehen an den Orchestrator zurück, der dem Nutzer antwortet.

Werkzeuge der Rollen (ein JSON-Objekt je Zug): list, read, search, write, replace, run, done. Lesen ist im
freigegebenen Ordner frei; jede Dateiänderung und jeder Befehl braucht ein „j“ im Terminal (`confirm`), ohne Antwort
gilt nein. Nichts außerhalb des Projektordners, keine Geheimnis-Dateien (file_access.is_secret_file), kein `git push`.
`undo()` nimmt die letzte übernommene Änderung zurück.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import logging
import os
import re
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from backend.services import file_access, policy_engine
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.code_agent")

# 2026-11-12: Die Sitzung übersteht das Terminal — je Projektordner die letzten Aufträge mit Ergebnis (nur lokal)
HISTORY_DIR = Path(__file__).resolve().parents[2] / "memory" / "code_sessions"
HISTORY_KEEP = 20

ROLES = ("orchestrator", "erklaeren", "aendern", "pruefen")
ROLE_TOOLS = {
    "erklaeren": {"list", "read", "search", "done"},
    "aendern": {"list", "read", "search", "write", "replace", "run", "done"},
    "pruefen": {"list", "read", "search", "run", "done"},
}
CODER_MODEL = "qwen2.5-coder:14b"
SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "__pycache__", ".tts_models", ".hf_cache", "ms-playwright",
             "dist", "build", ".selfdev", ".mypy_cache", ".pytest_cache"}
MAX_READ_CHARS = 12000
MAX_OBSERVATION = 6000
MAX_DIFF = 200_000          # was der Nutzer bestätigt, sieht er ganz — größere Änderungen nicht über eine Rückfrage
CONTROL_CHARS = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f]")   # nur Tab erlaubt, auch kein Zeilenumbruch
BLOCKED_COMMANDS = re.compile(
    r"\bgit\s+push\b|\bformat\s+[a-z]:|\bshutdown\b|\b(rd|rmdir)\s+/s\b|\bdel\s+(/[a-z]\s+)*/s\b|\brm\s+-[a-z]*r[a-z]*f"
    r"|\bRemove-Item\b.*-Recurse|\breg\s+delete\b|\bdiskpart\b|\bcipher\s+/w", re.IGNORECASE)


class CodeAgentError(Exception):
    pass


def default_chains(settings: dict) -> dict[str, list[str]]:
    primary = cfg_get(settings, "local_llm.primary_model", "qwen2.5:7b") or "qwen2.5:7b"
    coder = [f"ollama:{CODER_MODEL}", f"ollama:{primary}"]
    return {"orchestrator": [f"ollama:{primary}"], "erklaeren": coder, "aendern": list(coder),
            "pruefen": [f"ollama:{primary}"]}


def chains(settings: dict) -> dict[str, list[str]]:
    out = default_chains(settings)
    configured = cfg_get(settings, "code_agent.roles", {}) or {}
    for role in ROLES:
        value = configured.get(role)
        if isinstance(value, str):
            value = [part.strip() for part in value.split(",")]
        if isinstance(value, list) and all(isinstance(v, str) and ":" in v for v in value) and value:
            out[role] = [v.strip() for v in value if v.strip()]
    return out


def parse_spec(spec: str) -> tuple[str, str]:
    """"ollama:qwen2.5:7b" -> ("ollama", "qwen2.5:7b"); "openrouter:poolside/laguna-s-2.1:free" -> ("openrouter", …)."""
    provider, _, model = spec.partition(":")
    return provider.strip().lower(), model.strip()


def roles_patch(role: str, specs: list[str]) -> tuple[dict | None, str]:
    if role not in ROLES:
        return None, f"Unbekannte Rolle „{role}“ — es gibt {', '.join(ROLES)}."
    cleaned = [s.strip() for s in specs if s.strip()]
    if not cleaned or any(not all(parse_spec(s)) for s in cleaned):
        return None, "Bitte Modelle als anbieter:modell angeben, z.B. ollama:qwen2.5:7b,openrouter:poolside/laguna-s-2.1:free"
    return {"code_agent": {"roles": {role: cleaned}}}, f"Rolle {role}: {' → '.join(cleaned)}"


def _first_json(text: str) -> dict | None:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except ValueError:
        pass
    start = text.find("{")
    while start >= 0:
        depth = 0
        for i in range(start, len(text)):
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            if depth == 0:
                try:
                    value = json.loads(text[start:i + 1])
                    return value if isinstance(value, dict) else None
                except ValueError:
                    break
        start = text.find("{", start + 1)
    return None


def history_file(root: Path) -> Path:
    return HISTORY_DIR / (hashlib.sha256(str(root).lower().encode("utf-8")).hexdigest()[:16] + ".json")


def forget_history(root: str | Path) -> str:
    try:
        history_file(Path(root).resolve()).unlink(missing_ok=True)
    except OSError:
        pass
    return "Neue Sitzung — frühere Aufträge in diesem Ordner sind vergessen."


class AnswerStream:
    """2026-11-12: Die Rollen antworten als JSON — live mitlaufen kann nur der Text hinter "answer". Liest die
    Bruchstücke des Modells mit und gibt genau diesen Text weiter, sobald er kommt (Escapes aufgelöst)."""

    _START = re.compile(r'"answer"\s*:\s*"')
    _ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "r": "", "b": "", "f": ""}

    def __init__(self, emit: Callable[[str], None]):
        self.emit, self.buffer, self.at, self.done = emit, "", -1, False

    def feed(self, chunk: str) -> None:
        if self.done:
            return
        self.buffer += str(chunk or "")
        if self.at < 0:
            start = self._START.search(self.buffer)
            if start is None:
                return
            self.at = start.end()
        out = []
        while self.at < len(self.buffer):
            ch = self.buffer[self.at]
            if ch == '"':
                self.done = True
                break
            if ch == "\\":
                if self.at + 1 >= len(self.buffer):
                    break                                       # Escape noch unvollständig
                code = self.buffer[self.at + 1]
                if code == "u":
                    if self.at + 6 > len(self.buffer):
                        break
                    try:
                        out.append(chr(int(self.buffer[self.at + 2:self.at + 6], 16)))
                    except ValueError:
                        pass
                    self.at += 6
                    continue
                out.append(self._ESCAPES.get(code, code))
                self.at += 2
                continue
            out.append(ch)
            self.at += 1
        if out:
            self.emit("".join(out))


class ModelChain:
    """Fragt die Modelle einer Rolle der Reihe nach. Cloud nur mit `cloud_ok`; jeder Cloud-Aufruf geht über
    CloudLLMService.call_sync (Datenschleuse, task_type "code")."""

    def __init__(self, settings: dict, local, cloud, cloud_ok: bool):
        self.settings, self.local, self.cloud, self.cloud_ok = settings, local, cloud, cloud_ok
        self.used: list[str] = []
        self._local_models: set[str] | None = None

    def _installed(self) -> set[str]:
        if self._local_models is None:
            try:
                self._local_models = {str(m) for m in (self.local.health() or {}).get("models") or []}
            except Exception:  # noqa: BLE001 — Regel 4: dann eben ohne Vorab-Prüfung
                self._local_models = set()
        return self._local_models

    def candidates(self, role: str) -> list[tuple[str, str]]:
        out = []
        for spec in chains(self.settings)[role]:
            provider, model = parse_spec(spec)
            if provider == "ollama":
                installed = self._installed()
                if installed and model not in installed and f"{model}:latest" not in installed:
                    continue
            elif not self.cloud_ok or self.cloud is None or not self.cloud.is_usable(provider):
                continue
            out.append((provider, model))
        return out

    def ask(self, role: str, system: str, messages: list[dict], json_mode: bool,
            cancel: threading.Event | None = None, on_chunk: Callable[[str], None] | None = None) -> str:
        errors = []
        for provider, model in self.candidates(role):
            if cancel is not None and cancel.is_set():
                raise CodeAgentError("abgebrochen")
            try:
                if provider == "ollama":
                    text = self.local.ask(model, system, messages, task_type="code", timeout=240,
                                          response_format="json" if json_mode else None,
                                          options={"temperature": 0.1}, on_chunk=on_chunk,
                                          cancel=(cancel.is_set if cancel is not None else None))
                else:
                    with policy_engine.agent_scope("code"):  # Vertrag (28.1)
                        text = str(self.cloud.call_sync(provider, model, messages, system, 4096, 240,
                                                        task_type="code").get("text") or "")
                if str(text).strip():
                    label = f"{provider}:{model}"
                    if label not in self.used:
                        self.used.append(label)
                    return str(text)
                errors.append(f"{provider}:{model} leer")
            except Exception as exc:  # noqa: BLE001 — Regel 4: nächstes Modell der Kette
                errors.append(f"{provider}:{model} {type(exc).__name__}")
                logger.warning("Coding-Rolle %s: %s/%s fehlgeschlagen (%s)", role, provider, model, exc)
        raise CodeAgentError(f"Kein Modell der Rolle „{role}“ hat geantwortet ({'; '.join(errors) or 'keins erreichbar'}).")


TOOLS_PROMPT = """You are a coding agent of the assistant Trinity, working in the project folder {root}.
Your role: {role}. Your task: {task}

Reply with EXACTLY ONE JSON object per turn, nothing else. Available actions:
{tools}
Rules: paths are relative to the project folder, for example "calc.py" or "src/app.py" — never put the folder name
in front. Read files before you change them. Prefer "replace" for small edits ("old" must match the file exactly,
once). Keep changes minimal. When finished, use "done" with a short answer for the user in German, addressing the
user with "{address}". {finish}"""

ROLE_FINISH = {
    "erklaeren": "Answer the user's question about the code. You cannot change anything — never claim a change.",
    "aendern": "Name only the files you really saved; if nothing was saved, say so.",
    "pruefen": "Say what you checked and the real result. Never claim a test passed unless you saw it pass.",
}

TOOL_HELP = {
    "list": '{"action": "list", "path": "."}  — files and folders (2 levels)',
    "read": '{"action": "read", "path": "src/app.py", "start": 1, "end": 200}  — file lines',
    "search": '{"action": "search", "pattern": "def main", "path": "."}  — regex search, up to 50 hits',
    "write": '{"action": "write", "path": "src/new.py", "content": "..."}  — create or overwrite a whole file',
    "replace": '{"action": "replace", "path": "src/app.py", "old": "exact old text", "new": "new text"}',
    "run": '{"action": "run", "command": "python -m pytest -q"}  — run a command in the project folder',
    "done": '{"action": "done", "answer": "Kurze Antwort für den Nutzer"}',
}

PLAN_PROMPT = """Du bist Trinitys Orchestrator. Ein Nutzer gibt dir einen Auftrag für sein Projekt in {root}.
Zerlege ihn in 1 bis 4 Schritte und gib jedem Schritt eine Rolle und einen eigenen, genauen Auftrag (Prompt):
- "erklaeren": Code lesen und Fragen beantworten, nichts ändern
- "aendern": Code schreiben oder ändern, Befehle ausführen
- "pruefen": Änderungen und Testausgaben bewerten
Für eine reine Frage reicht ein Schritt "erklaeren". Antworte nur als JSON:
{{"schritte": [{{"rolle": "aendern", "auftrag": "..."}}]}}"""

SUMMARY_PROMPT = """Du bist Trinitys Orchestrator. Deine Rollen haben einen Auftrag des Nutzers abgearbeitet. Fasse das
Ergebnis für den Nutzer in 2–5 kurzen Sätzen auf Deutsch zusammen (Anrede „{address}“): was erledigt ist, welche
Dateien geändert wurden, was offen blieb. Erfinde nichts dazu."""

_QUESTION_RE = re.compile(r"^\s*(was|wie|wo|warum|wieso|weshalb|welche[rsmn]?|erkl[äa]r|zeig|beschreib|what|how|why|"
                          r"where|explain)\b", re.IGNORECASE)


class CodeSession:
    def __init__(self, root: str | Path, settings: dict, local, cloud,
                 confirm: Callable[[dict], bool], emit: Callable[[dict], None], address: str = "du"):
        self.root = Path(root).resolve()
        self.address = "Sie" if address == "sie" else "du"    # Anrede aus der Einrichtung (D.5)
        self.settings = settings
        self.rule = file_access.rule_for(settings, self.root)
        opened = policy_engine.decide(   # ADR 0003: dieselbe Freigabe-Frage als Prüfschritt, dazu das Audit
            policy_engine.PolicyRequest("personal", "trinity", "read", "file.open", str(self.root), purpose="code"),
            checks=(policy_engine.file_check(settings, self.root),))
        if self.rule is None or not opened.allowed:
            raise CodeAgentError(f"Kein Zugriff auf {self.root} — erst freigeben (Settings → Dateizugriff).")
        self.local, self.cloud = local, cloud
        self.confirm, self.emit = confirm, emit
        self.cancel = threading.Event()
        self.history: list[tuple[str, str]] = self._load_history()
        self.undo_stack: list[tuple[Path, str | None]] = []
        self.commands: list[dict] = []      # Fakten vom Code, nicht vom Modell: Befehl und was daraus wurde
        self.terminal_env: dict[str, str] = {}   # PATH/VIRTUAL_ENV des Terminals: Befehle laufen wie dort getippt
        self.max_steps = int(cfg_get(settings, "code_agent.max_steps", 14) or 14)
        self.command_timeout = float(cfg_get(settings, "code_agent.command_timeout_seconds", 120) or 120)

    # ------------------------------------------------------------------ Pfade und Werkzeuge
    def _load_history(self) -> list[tuple[str, str]]:
        try:
            data = json.loads(history_file(self.root).read_text(encoding="utf-8"))
            return [(str(t), str(a)) for t, a in data.get("history", [])][-HISTORY_KEEP:]
        except (OSError, ValueError, TypeError, AttributeError):
            return []

    def _save_history(self) -> None:
        try:
            HISTORY_DIR.mkdir(parents=True, exist_ok=True)
            history_file(self.root).write_text(json.dumps(
                {"root": str(self.root), "history": self.history[-HISTORY_KEEP:]}, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:                                   # Regel 4: die Antwort geht vor
            logger.warning("Coding-Sitzung nicht gespeichert: %s", exc)

    def forget(self) -> str:
        self.history = []
        return forget_history(self.root)

    def _token(self, text: str) -> None:
        self.emit({"kind": "token", "text": text})

    def _path(self, rel: str) -> Path:
        if not isinstance(rel, str) or not rel.strip():
            raise CodeAgentError("Pfad fehlt")
        rel = rel.strip().strip('"').replace("\\", "/").removeprefix("./")
        target = (self.root / rel).resolve()
        head, _, rest = rel.partition("/")
        if rest and head.lower() == self.root.name.lower() and not target.exists() and (self.root / rest).exists():
            target = (self.root / rest).resolve()      # Modell setzte den Ordnernamen davor („cli-probe/calc.py“)
        if target != self.root and self.root not in target.parents:
            raise CodeAgentError(f"{rel} liegt außerhalb des Projektordners")
        if file_access.is_secret_file(target):
            raise CodeAgentError(f"{rel} kann Geheimnisse enthalten — die lese und ändere ich nicht")
        return target

    def _rel(self, path: Path) -> str:
        return str(path.relative_to(self.root)) if path != self.root else "."

    def _list(self, args: dict) -> str:
        base = self._path(args.get("path") or ".")
        if not base.is_dir():
            return f"{self._rel(base)} ist kein Ordner"
        lines = []
        for entry in sorted(base.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
            if entry.name in SKIP_DIRS:
                continue
            lines.append(self._rel(entry) + ("/" if entry.is_dir() else ""))
            if entry.is_dir():
                for sub in sorted(entry.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))[:40]:
                    if sub.name not in SKIP_DIRS:
                        lines.append("  " + self._rel(sub) + ("/" if sub.is_dir() else ""))
            if len(lines) > 300:
                lines.append("… (gekürzt)")
                break
        return "\n".join(lines) or "(leer)"

    def _read_text(self, path: Path) -> str:
        data = path.read_bytes()
        if b"\x00" in data[:4096]:
            raise CodeAgentError(f"{self._rel(path)} ist eine Binärdatei")
        return data.decode("utf-8", errors="replace")

    def _read(self, args: dict) -> str:
        path = self._path(args.get("path"))
        if not path.is_file():
            return f"{self._rel(path)} gibt es nicht. Im Projekt liegen:\n" + self._list({"path": "."})[:1500]
        lines = self._read_text(path).splitlines()
        start = max(1, int(args.get("start") or 1))
        end = min(len(lines), int(args.get("end") or start + 399))
        body = "\n".join(f"{n:>5}  {lines[n - 1]}" for n in range(start, end + 1))
        if len(body) > MAX_READ_CHARS:
            body = body[:MAX_READ_CHARS] + "\n… (gekürzt — mit start/end weiterlesen)"
        return f"{self._rel(path)} ({len(lines)} Zeilen)\n{body}"

    def _search(self, args: dict) -> str:
        try:
            pattern = re.compile(str(args.get("pattern") or ""), re.IGNORECASE)
        except re.error as exc:
            return f"ungültiges Muster: {exc}"
        base = self._path(args.get("path") or ".")
        hits = []
        files = [base] if base.is_file() else base.rglob("*")
        for path in files:
            if len(hits) >= 50:
                hits.append("… (mehr Treffer)")
                break
            try:
                real = path.resolve()          # Security-Review 11.11.: Verknüpfungen nie aus dem Projekt hinaus folgen
            except (OSError, RuntimeError):
                continue
            if (real != self.root and self.root not in real.parents) or not real.is_file() \
                    or any(part in SKIP_DIRS for part in path.relative_to(self.root).parts) \
                    or file_access.is_secret_file(path) or file_access.is_secret_file(real) \
                    or real.stat().st_size > 2_000_000:
                continue
            try:
                text = self._read_text(real)
            except (CodeAgentError, OSError):
                continue
            for n, line in enumerate(text.splitlines(), 1):
                if pattern.search(line):
                    hits.append(f"{self._rel(path)}:{n}: {line.strip()[:200]}")
                    if len(hits) >= 50:
                        break
        return "\n".join(hits) or "keine Treffer"

    def _refresh_rule(self) -> None:
        """Security-Review 11.11.: eine entzogene oder geänderte Freigabe gilt sofort, auch in einer offenen Sitzung."""
        rule = file_access.rule_for(self.settings, self.root)
        if rule is None:
            raise CodeAgentError(f"Der Zugriff auf {self.root} wurde entzogen.")
        self.rule = rule

    def _change(self, path: Path, new: str) -> str:
        self._refresh_rule()
        allowed = policy_engine.decide(
            policy_engine.PolicyRequest("personal", "trinity", "data_change", "file.write", str(path), purpose="code"),
            checks=(policy_engine.file_check(self.settings, self.root, write=True),))
        if not self.rule.write or not allowed.allowed:
            return "Ändern ist in diesem Ordner nicht freigegeben (Settings → Dateizugriff) — beschreib die Änderung stattdessen."
        old = self._read_text(path) if path.exists() else None
        if old == new:
            return "keine Änderung nötig"
        diff = "".join(difflib.unified_diff((old or "").splitlines(keepends=True), new.splitlines(keepends=True),
                                            fromfile=f"a/{self._rel(path)}", tofile=f"b/{self._rel(path)}"))
        if len(diff) > MAX_DIFF:
            return f"Die Änderung ist zu groß für eine Rückfrage ({len(diff)} Zeichen Diff) — teil sie in kleinere Schritte."
        if not self.confirm({"kind": "write", "path": self._rel(path), "diff": diff, "new_file": old is None}):
            return ("Der Nutzer hat die Änderung abgelehnt, die Datei ist UNVERÄNDERT. Frag nicht noch einmal dasselbe; "
                    "schlag etwas anderes vor oder beende ehrlich.")
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(new)
        self.undo_stack.append((path, old))
        self.emit({"kind": "changed", "path": self._rel(path)})
        return f"{self._rel(path)} gespeichert"

    def _write(self, args: dict) -> str:
        content = args.get("content")
        if not isinstance(content, str):
            return "content fehlt"
        return self._change(self._path(args.get("path")), content)

    def _replace(self, args: dict) -> str:
        path = self._path(args.get("path"))
        old, new = args.get("old"), args.get("new")
        if not path.is_file() or not isinstance(old, str) or not isinstance(new, str) or not old:
            return "replace braucht eine vorhandene Datei, old und new"
        text = self._read_text(path)
        count = text.count(old)
        if count != 1:
            return f"old kommt {count}-mal vor — es muss genau einmal passen (erst lesen, dann genau kopieren)"
        return self._change(path, text.replace(old, new, 1))

    def _run(self, args: dict) -> str:
        command = str(args.get("command") or "").strip()
        if not command:
            return "command fehlt"
        if CONTROL_CHARS.search(command):
            self.commands.append({"command": repr(command)[:200], "result": "gesperrt"})
            return "Befehle mit Steuerzeichen führe ich nie aus."
        if BLOCKED_COMMANDS.search(command):
            self.commands.append({"command": command, "result": "gesperrt"})
            return "Diesen Befehl führe ich nie aus (git push oder löscht/formatiert großflächig)."
        if not self.confirm({"kind": "run", "command": command}):
            self.commands.append({"command": command, "result": "abgelehnt"})
            return "Der Nutzer hat den Befehl abgelehnt. Er lief NICHT — behaupte kein Ergebnis."
        try:
            env = {**os.environ, **self.terminal_env}
            result = subprocess.run(["cmd.exe", "/d", "/c", command], cwd=self.root, capture_output=True, env=env,
                                    timeout=self.command_timeout, creationflags=0x08000000)
            out = (result.stdout + result.stderr).decode("utf-8", errors="replace")
            text = f"Exit-Code {result.returncode}\n{out[-MAX_OBSERVATION:]}"
            self.commands.append({"command": command, "result": f"Exit-Code {result.returncode}"})
        except subprocess.TimeoutExpired:
            text = f"Abgebrochen nach {self.command_timeout:.0f} s"
            self.commands.append({"command": command, "result": "Zeitlimit"})
        self.emit({"kind": "output", "command": command, "text": text[-2000:]})
        return text

    TOOLS = {"list": _list, "read": _read, "search": _search, "write": _write, "replace": _replace, "run": _run}

    # ------------------------------------------------------------------ Rollen und Orchestrator
    def _chain(self) -> ModelChain:
        return ModelChain(self.settings, self.local, self.cloud, cloud_ok=self.rule.cloud)

    def plan(self, chain: ModelChain, task: str) -> list[dict]:
        context = "".join(f"\nFrüher in dieser Sitzung: {t} → {s[:300]}" for t, s in self.history[-4:])
        try:
            text = chain.ask("orchestrator", PLAN_PROMPT.format(root=self.root),
                             [{"role": "user", "content": task + context}], json_mode=True, cancel=self.cancel)
            steps = (_first_json(text) or {}).get("schritte") or []
            steps = [{"rolle": s["rolle"], "auftrag": str(s["auftrag"])[:2000]} for s in steps
                     if isinstance(s, dict) and s.get("rolle") in ROLE_TOOLS and str(s.get("auftrag") or "").strip()]
            if steps:
                return steps[:4]
        except CodeAgentError:
            raise
        except Exception as exc:  # noqa: BLE001 — Plan unbrauchbar: ein Schritt nach Regel
            logger.warning("Orchestrator-Plan unbrauchbar: %s", exc)
        return [{"rolle": "erklaeren" if _QUESTION_RE.search(task) else "aendern", "auftrag": task}]

    def run_role(self, chain: ModelChain, role: str, task: str, context: str = "") -> str:
        tools = ROLE_TOOLS[role]
        system = TOOLS_PROMPT.format(root=self.root, role=role, task=task, address=self.address, finish=ROLE_FINISH[role],
                                     tools="\n".join(TOOL_HELP[t] for t in TOOL_HELP if t in tools))
        listing = self._list({"path": "."})[:2000]
        messages = [{"role": "user", "content": (task + ("\n\nBisher: " + context if context else "")
                                                 + "\n\nDateien im Projektordner:\n" + listing)}]
        for _ in range(self.max_steps):
            if self.cancel.is_set():
                raise CodeAgentError("abgebrochen")
            reply = chain.ask(role, system, messages[-21:] if len(messages) > 21 else messages, json_mode=True,
                              cancel=self.cancel, on_chunk=AnswerStream(self._token).feed)
            action = _first_json(reply) or {}
            name = str(action.get("action") or "").lower()
            messages.append({"role": "assistant", "content": reply[:4000]})
            if name == "done":
                return str(action.get("answer") or "").strip() or "Fertig."
            if name not in tools:
                observation = (f"Unbekannte oder in der Rolle {role} nicht erlaubte Aktion „{name}“. "
                               f"Erlaubt: {', '.join(sorted(tools))}. Antworte mit genau einem JSON-Objekt.")
            else:
                self.emit({"kind": "tool", "role": role, "action": name,
                           "detail": str(action.get("path") or action.get("pattern") or action.get("command") or "")[:200]})
                try:
                    observation = self.TOOLS[name](self, action)
                except CodeAgentError as exc:
                    observation = f"Nicht möglich: {exc}"
                except (OSError, ValueError, TypeError) as exc:
                    observation = f"Fehler: {type(exc).__name__}: {exc}"
            messages.append({"role": "user", "content": "Ergebnis:\n" + observation[:MAX_OBSERVATION]})
        return "Ich habe die Schrittgrenze erreicht, bevor ich fertig war — sag mir, ob ich weitermachen soll."

    def run(self, task: str) -> dict:
        started = time.monotonic()
        self.cancel.clear()
        self._refresh_rule()
        chain = self._chain()
        if not chain.candidates("orchestrator"):
            raise CodeAgentError("Kein Modell für Trinitys Orchestrator erreichbar — läuft Ollama?")
        steps = self.plan(chain, task)
        self.emit({"kind": "plan", "steps": steps})
        results, changed_before, commands_before = [], len(self.undo_stack), len(self.commands)
        for number, step in enumerate(steps, 1):
            self.emit({"kind": "step", "number": number, "of": len(steps), "role": step["rolle"],
                       "task": step["auftrag"][:300]})
            context = "\n".join(f"Schritt {i} ({r['rolle']}): {r['ergebnis'][:800]}" for i, r in enumerate(results, 1))
            results.append({"rolle": step["rolle"], "ergebnis": self.run_role(chain, step["rolle"], step["auftrag"], context)})
        changed = sorted({self._rel(p) for p, _ in self.undo_stack[changed_before:]})
        commands = self.commands[commands_before:]
        facts = (f"Geänderte Dateien: {', '.join(changed) or 'keine'}\n"
                 f"Befehle: {'; '.join(c['command'] + ' → ' + c['result'] for c in commands) or 'keine'}")
        if len(results) == 1:
            answer = results[0]["ergebnis"]
        else:
            report = "\n".join(f"Schritt {i} ({r['rolle']}): {r['ergebnis']}" for i, r in enumerate(results, 1))
            try:
                answer = chain.ask("orchestrator", SUMMARY_PROMPT.format(address=self.address), [{"role": "user", "content": (
                    f"Auftrag: {task}\n{facts}\n{report}")}],
                    json_mode=False, cancel=self.cancel, on_chunk=self._token).strip()
            except CodeAgentError:
                answer = results[-1]["ergebnis"]
        self.history.append((task, answer))
        self._save_history()
        return {"answer": answer, "changed": changed, "commands": commands, "models": chain.used,
                "seconds": round(time.monotonic() - started, 1)}

    def undo(self) -> str:
        if not self.undo_stack:
            return "Es gibt nichts rückgängig zu machen."
        path, old = self.undo_stack.pop()
        if old is None:
            path.unlink(missing_ok=True)
            return f"{self._rel(path)} wieder entfernt."
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(old)
        return f"{self._rel(path)} auf den Stand davor zurückgesetzt."


def status_info(settings: dict, local) -> dict[str, Any]:
    """Für `trinity --rollen` und das HUD: Ketten je Rolle und welche lokalen Modelle installiert sind."""
    try:
        installed = sorted(str(m) for m in (local.health() or {}).get("models") or [])
    except Exception:  # noqa: BLE001
        installed = []
    return {"type": "code_roles", "roles": chains(settings), "installed": installed,
            "folders": [rule.as_dict() for rule in file_access.rules(settings)], "coder_model": CODER_MODEL}
