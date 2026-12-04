"""Tool Broker für Code-Module (Marketplace Schritt 7, ADR 0006 §5, ADR 0007) — PROTOTYP.

Ein Code-Modul läuft im Extension Host (`backend/module_host/`) und hat dort keine eigenen Rechte. Alles, was es
außerhalb seines Prozesses will, fragt es hier an: ein Werkzeug mit festem Argument-Schema. Der Broker prüft bei JEDEM
Aufruf neu:

1. Not-Aus (`halted`) — dann nichts.
2. Schema: genau die Felder des Werkzeugs, nur Text, Längengrenzen, keine Steuerzeichen.
3. Freigabe: `grant_lookup(modul_id)` liefert die Rechte, die der Nutzer für GENAU diesen Stand freigegeben hat
   (`ExtensionManager.module_permissions`), sonst None. Der Scope kommt nur aus dieser Freigabe, nie aus den
   Argumenten.
4. Pfad: absolut, aufgelöst (Symlinks und Junctions folgen), innerhalb eines freigegebenen Scopes, kein Geheimnis
   (`file_access.is_secret_file`) und zusätzlich vom Nutzer unter Dateizugriff freigegeben (`policy_engine.file_check`).
   Nie in Moduldaten (`module_data/`, auch nicht in den eigenen). Beim Zugriff prüft der Broker am offenen Handle,
   dass er noch auf denselben Pfad zeigt (`broker.race`: Verknüpfung zwischen Prüfung und Zugriff getauscht).
5. Policy Engine: Akteur `module:<id>`, Stufe aus `ACTION_LEVELS`, Audit für jede Entscheidung (auch Ablehnungen).

Ergebnisse gelten als untrusted (`vertrauen`), sie gehen nie als Anweisung in einen Prompt. Netzwerk und Prozessstart
lehnt der Broker immer ab: ADR 0007 belegt noch keine Netzsperre für den Host.
"""
from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Callable

from backend.services import file_access
from backend.services import policy_engine as pe

MAX_PATH_CHARS = 260
MAX_READ_BYTES = 64_000
MAX_LIST_ENTRIES = 200
MAX_NOTIFY_CHARS = 300
MAX_TOOL_NAME = 64
_PATH_BAD_RE = re.compile(r"[\x00-\x1f\x7f]")
_TEXT_BAD_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")    # Zeilenumbruch und Tab sind im Hinweis erlaubt

if os.name == "nt":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)     # eigene Instanz: argtypes stören win_sandbox nicht
    _k32.GetFinalPathNameByHandleW.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    _k32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    _k32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                 wintypes.DWORD, wintypes.HANDLE)
    _k32.CreateFileW.restype = wintypes.HANDLE
    _k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _k32.CloseHandle.restype = wintypes.BOOL
    _INVALID_HANDLE = ctypes.c_void_p(-1).value
    _FILE_LIST_DIRECTORY, _SHARE_READ_WRITE, _OPEN_EXISTING, _BACKUP_SEMANTICS = 0x0001, 0x0003, 3, 0x02000000


@dataclass(frozen=True)
class Tool:
    permission: str          # Recht aus dem Manifest (ADR 0005 §7)
    action: str              # Aktion der Policy Engine (ACTION_LEVELS)
    args: dict               # {feld: höchstlänge}


TOOLS = {
    "fs.list": Tool("fs.read", "file.open", {"path": MAX_PATH_CHARS}),
    "fs.read_text": Tool("fs.read", "file.open", {"path": MAX_PATH_CHARS}),
    "notify.user": Tool("notify.user", "notify.user", {"text": MAX_NOTIFY_CHARS}),
}
# Werkzeuge, die es geben könnte, die der Broker aber immer ablehnt: (Grund, Regel, Aktion)
REFUSED = {
    "net.fetch": ("Netzwerk für Code-Module ist gesperrt, bis ADR 0007 eine Netzsperre belegt.",
                  "broker.no_network", "net.fetch"),
    "process.spawn": ("Code-Module starten keine Prozesse (ADR 0006 §5).", "broker.no_process", "tool.run"),
}


def _deny(reason: str, rule: str) -> pe.Check:
    return lambda _request: (pe.DENY, reason, rule)


def _schema_error(tool: Tool, args) -> str | None:
    if not isinstance(args, dict):
        return "Argumente müssen ein Objekt sein."
    if set(args) != set(tool.args):
        return f"Erwartet genau die Felder {sorted(tool.args)}."
    for name, limit in tool.args.items():
        value = args[name]
        if not isinstance(value, str) or not value or len(value) > limit:
            return f"„{name}“ muss Text mit 1 bis {limit} Zeichen sein."
        if (_PATH_BAD_RE if name == "path" else _TEXT_BAD_RE).search(value):
            return f"„{name}“ enthält Steuerzeichen."
    return None


def _scopes(grant: list[dict], permission: str) -> list[Path]:
    out = []
    for item in grant:
        if item.get("name") != permission or not item.get("scope"):
            continue
        raw = Path(os.path.expanduser(str(item["scope"])))
        if raw.is_absolute():
            try:
                out.append(raw.resolve())
            except (OSError, RuntimeError):
                continue
    return out


def _is_reparse(path: Path) -> bool:
    try:
        info = os.lstat(path)
    except OSError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)    # nur Windows: Junctions sind dort keine Symlinks
    return stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


class _Race(OSError):
    """Der offene Handle zeigt nicht auf den geprüften Pfad (Symlink/Junction zwischen Prüfung und Zugriff getauscht)."""


def _final_path(handle) -> str | None:
    """Wohin ein offener Handle wirklich zeigt; None ohne Windows."""
    if os.name != "nt":
        return None
    buffer = ctypes.create_unicode_buffer(32_768)
    size = _k32.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0)
    if not size or size >= len(buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    path = buffer.value
    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[8:]
    return path[4:] if path.startswith("\\\\?\\") else path


def _verify(handle, target: Path) -> None:
    # shortcut: ohne Windows keine Handle-Prüfung; der Extension Host läuft nur unter Windows (ADR 0007)
    final = _final_path(handle)
    if final is not None and PureWindowsPath(final) != PureWindowsPath(target):
        raise _Race(str(target))


def _open_dir(target: Path):
    """Ordner-Handle ohne FILE_SHARE_DELETE: solange es offen ist, lässt sich der Ordner nicht umbenennen oder ersetzen."""
    if os.name != "nt":
        return None
    handle = _k32.CreateFileW(str(target), _FILE_LIST_DIRECTORY, _SHARE_READ_WRITE, None, _OPEN_EXISTING,
                              _BACKUP_SEMANTICS, None)
    if not handle or handle == _INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        _verify(handle, target)
    except BaseException:
        _k32.CloseHandle(handle)
        raise
    return handle


class ToolBroker:
    def __init__(self, settings: dict, grant_lookup: Callable[[str], "list[dict] | None"], *,
                 notify: Callable[[str, str], None] | None = None, halted: Callable[[], bool] = lambda: False,
                 module_data: Path | None = None):
        if module_data is None:
            from backend.services import extensions      # spät: vermeidet einen Importzyklus
            module_data = extensions.MODULE_DATA_DIR
        self.settings = settings
        self.grant_lookup = grant_lookup
        self.notify = notify
        self.halted = halted
        self.module_data = Path(module_data).resolve()

    def scopes_for(self, module_id: str) -> list[str]:
        """Freigegebene Lese-Bereiche, nur als Hinweis für das Modul — geprüft wird bei jedem Aufruf neu."""
        grant = self.grant_lookup(module_id)
        return [str(scope) for scope in _scopes(grant, "fs.read")] if isinstance(grant, list) else []

    # ------------------------------------------------------------ Prüfung
    def _path_check(self, raw: str, scopes: list[Path]) -> tuple[Path | None, pe.Check | None]:
        given = Path(raw)
        if not given.is_absolute():
            return None, _deny("Nur absolute Pfade.", "broker.bad_path")
        if _is_reparse(given):
            return None, _deny("Verknüpfungen (Symlink, Junction) öffnet der Broker nicht.", "broker.link")
        try:
            target = given.resolve()
        except (OSError, RuntimeError):
            return None, _deny("Pfad nicht auflösbar.", "broker.bad_path")
        if not any(file_access._inside(target, scope) for scope in scopes):
            return target, _deny("Pfad liegt außerhalb des freigegebenen Bereichs.", "broker.out_of_scope")
        if file_access.is_secret_file(target):
            return target, _deny("Geheime Dateien liest kein Modul.", "broker.secret")
        if file_access._inside(target, self.module_data):
            return target, _deny("Moduldaten öffnet der Broker nicht.", "broker.module_data")
        return target, None

    def call(self, module_id: str, tool_name, args, *, context_id: str = "personal", task_id: str = "") -> dict:
        if isinstance(module_id, str) and module_id.startswith(("module:", "device:", "instance:")):
            actor = module_id
        else:
            actor = f"module:{module_id}"
        name = tool_name if isinstance(tool_name, str) and len(tool_name) <= MAX_TOOL_NAME else "?"
        tool = TOOLS.get(name)
        resource, problem, target = name, None, None
        if name in REFUSED:
            reason, rule, action = REFUSED[name]
            problem = _deny(reason, rule)
        elif tool is None:
            action = "tool.run"
            problem = _deny("Unbekanntes Werkzeug.", "broker.unknown_tool")
        else:
            action = tool.action
        if problem is None and self.halted():
            problem = _deny("Not-Aus ist aktiv.", "broker.halted")
        if problem is None:
            error = _schema_error(tool, args)
            if error:
                problem = _deny(error, "broker.schema")
        grant = None
        if problem is None:
            grant = self.grant_lookup(module_id)
            if grant is None and isinstance(module_id, str) and module_id.startswith("module:"):
                grant = self.grant_lookup(module_id.split(":", 1)[1])
            if not isinstance(grant, list):
                problem = _deny("Der Akteur ist nicht in diesem Stand freigegeben.", "broker.no_grant")
            elif not any(item.get("name") == tool.permission for item in grant):
                problem = _deny(f"Das Recht {tool.permission} ist nicht freigegeben.", "broker.no_permission")
        if problem is None and "path" in tool.args:
            target, problem = self._path_check(args["path"], _scopes(grant, tool.permission))
            resource = str(target) if target is not None else name
        checks = [problem] if problem else []
        if problem is None and target is not None:
            checks.append(pe.file_check(self.settings, target))
        decision = pe.decide(pe.PolicyRequest(context_id, actor, pe.ACTION_LEVELS[action], action, resource=resource,
                                              task_id=task_id, purpose=f"Werkzeug {name}"), checks=checks)
        if not decision.allowed:
            return {"ok": False, "error": decision.reason, "rule": decision.rule_id}
        try:
            data = self._run(name, module_id, args, target)
        except _Race:
            return {"ok": False, "error": "Der Pfad hat sich zwischen Prüfung und Zugriff geändert.", "rule": "broker.race"}
        except OSError as exc:
            return {"ok": False, "error": f"Werkzeug fehlgeschlagen ({type(exc).__name__}).", "rule": "broker.tool_error"}
        return {"ok": True, "data": data, "herkunft": f"{actor} {name}", "vertrauen": "untrusted"}

    # ---------------------------------------------------------- Ausführung
    def _run(self, name: str, module_id: str, args: dict, target: Path | None):
        if name == "fs.list":
            held = _open_dir(target)
            try:
                entries, truncated = [], False
                for child in sorted(target.iterdir(), key=lambda p: p.name.lower()):
                    if file_access.is_secret_file(child):
                        continue
                    if len(entries) >= MAX_LIST_ENTRIES:
                        truncated = True
                        break
                    entries.append({"name": child.name, "dir": child.is_dir()})
                return {"entries": entries, "truncated": truncated}
            finally:
                if held is not None:
                    _k32.CloseHandle(held)
        if name == "fs.read_text":
            with open(target, "rb") as handle:     # Python öffnet ohne FILE_SHARE_DELETE: kein Tausch, solange offen
                if os.name == "nt":
                    _verify(msvcrt.get_osfhandle(handle.fileno()), target)
                if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                    raise IsADirectoryError(str(target))
                raw = handle.read(MAX_READ_BYTES + 1)
            return {"text": raw[:MAX_READ_BYTES].decode("utf-8", errors="replace"),
                    "truncated": len(raw) > MAX_READ_BYTES}
        if name == "notify.user":
            if self.notify is None:
                return {"shown": False}
            self.notify(module_id, args["text"])
            return {"shown": True}
        raise OSError("unbekanntes Werkzeug")   # nie erreicht: TOOLS und _run gehören zusammen
