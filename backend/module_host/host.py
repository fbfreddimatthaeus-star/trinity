"""Extension Host (Marketplace Schritt 7, ADR 0006 §5, ADR 0007) — PROTOTYP, nur Windows.

Ein Code-Modul läuft als eigener Python-Prozess (bootstrap.py) in einem Job Object (Speicher, CPU-Zeit, keine
Kindprozesse, Kill-on-close, UI-Sperren), mit Restricted Token (Administratoren nur deny-only, keine Privilegien) von
Anfang an auf Integritätsstufe Low; bootstrap.py senkt nach dem Start noch einmal selbst. Es spricht
JSON-Zeilen über stdin/stdout; jedes Werkzeug geht über den Tool Broker. Was der Prozess schickt, ist untrusted: zu
lange oder kaputte Zeilen, unbekannte Nachrichten, zu viele Aufrufe oder Zeitüberschreitung beenden ihn.
Ohne Windows-Isolation läuft nichts — es gibt keinen ungeschützten Rückfall.

Not-Aus: `stop()` (aus jedem Thread) beendet den Modulprozess sofort. Der Datenordner ist für das Modul beschreibbar und
überschneidet sich deshalb nie mit Paket- oder Modulordnern. Noch offen: Netzsperre (ADR 0007: Netzwerk ist offen).
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import win_sandbox as ws

BOOTSTRAP = Path(__file__).with_name("bootstrap.py")
MAX_LINE_BYTES = 65_536
_CREATE_NO_WINDOW = 0x08000000
_TOO_LONG = object()


class HostError(Exception):
    pass


def _read(stream, lines: queue.Queue) -> None:
    try:
        while True:
            line = stream.readline(MAX_LINE_BYTES + 1)
            if not line:
                break
            if len(line) > MAX_LINE_BYTES or not line.endswith(b"\n"):
                lines.put(_TOO_LONG)
                break
            lines.put(line)
    except (OSError, ValueError):
        pass
    finally:
        lines.put(None)


class ModuleHost:
    def __init__(self, module_id: str, entry, data_dir, broker=None, *, memory_mb: int = 128,
                 cpu_seconds: float = 10, active_processes: int = 1, start_timeout: float = 10,
                 run_timeout: float = 30, max_calls: int = 50, context_id: str = "personal",
                 low_integrity: bool = True, python: str | None = None, link_manager=None):
        """low_integrity=False nur für Gegenproben in Tests."""
        self.module_id = module_id
        self.entry = Path(entry).resolve()
        self.data_dir = Path(data_dir)
        self.broker = broker
        self.memory_mb, self.cpu_seconds, self.active_processes = memory_mb, cpu_seconds, active_processes
        self.start_timeout, self.run_timeout, self.max_calls = start_timeout, run_timeout, max_calls
        self.context_id, self.low_integrity = context_id, low_integrity
        self.python = python or getattr(sys, "_base_executable", sys.executable)   # nie der venv-Starter
        self.link_manager = link_manager
        self._stop = threading.Event()
        self._proc = None

    def stop(self) -> None:
        """Not-Aus: kein neuer Start; ein laufender Modulprozess wird sofort beendet."""
        self._stop.set()
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    def run(self) -> dict:
        out = {"ok": False, "herkunft": f"module:{self.module_id}", "vertrauen": "untrusted", "calls": 0}
        job = proc = None
        adapter = None
        try:
            if self._stop.is_set() or (self.link_manager is not None and self.link_manager.halted):
                raise HostError("gestoppt (Not-Aus)")
            self._check_separation()
            scopes = self.broker.scopes_for(self.module_id) if self.broker is not None else []
            if self.link_manager is not None:
                from .link_adapter import ModuleLinkAdapter
                adapter = ModuleLinkAdapter(self.link_manager, self.module_id, self.stop, scopes)
                adapter.register()
            try:
                job = ws.create_job(self.memory_mb * 1024 * 1024, self.cpu_seconds, self.active_processes)
                out["limits"] = ws.query_limits(job)
                self.data_dir.mkdir(parents=True, exist_ok=True)
                if self.low_integrity:
                    ws.set_label(self.data_dir, ws.LOW_DIR_LABEL)
                tmp = self.data_dir / "tmp"
                tmp.mkdir(exist_ok=True)
                env = {"SYSTEMROOT": os.environ.get("SYSTEMROOT", "C:\\Windows"),
                       "PATH": str(Path(self.python).parent), "TEMP": str(tmp), "TMP": str(tmp)}
                argv = [self.python, "-I", "-B", str(BOOTSTRAP)]
                if self.low_integrity:                   # schon im Job, bevor eine Zeile läuft
                    proc = ws.spawn_restricted(argv, self.data_dir, env, job)
                else:
                    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.DEVNULL, cwd=self.data_dir, env=env,
                                            creationflags=_CREATE_NO_WINDOW)
                self._proc = proc
                if self._stop.is_set():              # stop() kam zwischen Prüfung und Start
                    raise HostError("gestoppt (Not-Aus)")
                lines: queue.Queue = queue.Queue()
                threading.Thread(target=_read, args=(proc.stdout, lines), daemon=True).start()
                if self._next(lines, time.monotonic() + self.start_timeout).get("t") != "hello":
                    raise HostError("Protokollverletzung: Startmeldung fehlt")
                if not self.low_integrity:
                    ws.assign(job, proc.pid)       # erst im Job, dann go — vorher läuft kein Modulcode
            except OSError as exc:
                raise HostError(f"Isolation nicht verfügbar: {exc}") from exc
            scopes = self.broker.scopes_for(self.module_id) if self.broker is not None else []
            self._send(proc, {"t": "go", "entry": str(self.entry), "low": self.low_integrity, "scopes": scopes})
            deadline = time.monotonic() + self.run_timeout
            ready = self._next(lines, deadline)
            if ready.get("t") != "ready":
                raise HostError("Protokollverletzung: Bereitmeldung fehlt")
            out["rid"], out["privileges"] = ws.integrity_rid(proc.pid), ready.get("privileges")
            if self.low_integrity and out["rid"] != ws.LOW_RID:
                raise HostError("Isolation nicht verfügbar: Modul läuft nicht auf Integritätsstufe Low")
            out["admin_deny_only"] = ws.deny_only(proc.pid, ws.ADMINISTRATORS_SID)
            if self.low_integrity and not out["admin_deny_only"]:
                raise HostError("Isolation nicht verfügbar: Modul hat noch Administratorrechte")
            while True:
                message = self._next(lines, deadline)
                kind = message.get("t")
                if kind == "call":
                    out["calls"] += 1
                    if out["calls"] > self.max_calls:
                        raise HostError("zu viele Werkzeugaufrufe")
                    self._send(proc, {"t": "reply", "id": message.get("id"), "result": self._tool(message)})
                elif kind == "done":
                    out.update(ok=True, result=message.get("result"))
                    break
                elif kind == "error":
                    out["error"] = f"Modulfehler: {str(message.get('error'))[:300]}"
                    break
                else:
                    raise HostError("Protokollverletzung: unbekannte Nachricht")
        except HostError as exc:
            out["error"] = "gestoppt (Not-Aus)" if self._stop.is_set() else str(exc)
        finally:
            if adapter is not None:
                adapter.unregister()
            if job is not None:
                ws.close(job)                      # beendet alles im Job
            if proc is not None:
                if proc.poll() is None:
                    proc.kill()
                try:
                    out["exit_code"] = proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    out["exit_code"] = None
                for stream in (proc.stdin, proc.stdout):
                    try:
                        stream.close()
                    except OSError:
                        pass
                if isinstance(proc, ws.RestrictedProcess):
                    proc.close()
        return out

    def _tool(self, message: dict) -> dict:
        if self.broker is None:
            return {"ok": False, "error": "Kein Werkzeug freigegeben.", "rule": "host.no_broker"}
        tool = message.get("tool")
        return self.broker.call(self.module_id, tool if isinstance(tool, str) else None, message.get("args"),
                                context_id=self.context_id)

    def _check_separation(self) -> None:
        """Der Modulprozess darf in seinen Datenordner schreiben — also nie in einen Paket- oder Modulordner."""
        from backend.services import extensions          # spät: vermeidet einen Importzyklus über den Broker
        data = self.data_dir.resolve()
        for name, other in (("Paketordner", self.entry.parent), ("Modulordner", extensions.EXTENSIONS_DIR),
                            ("Ordner der mitgelieferten Module", extensions.BUNDLED_DIR)):
            other = Path(other).resolve()
            if data == other or other in data.parents or data in other.parents:
                raise HostError(f"Datenordner überschneidet den {name}")

    @staticmethod
    def _next(lines: queue.Queue, deadline: float) -> dict:
        try:
            item = lines.get(timeout=max(0.0, deadline - time.monotonic()))
        except queue.Empty:
            raise HostError("Zeitlimit überschritten") from None
        if item is None:
            raise HostError("Modulprozess beendet")
        if item is _TOO_LONG:
            raise HostError("Protokollverletzung: Zeile zu lang")
        try:
            message = json.loads(item.decode("utf-8"))
        except (ValueError, RecursionError):
            raise HostError("Protokollverletzung: keine JSON-Zeile") from None
        if not isinstance(message, dict):
            raise HostError("Protokollverletzung: keine Nachricht")
        return message

    @staticmethod
    def _send(proc, message: dict) -> None:
        try:
            proc.stdin.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
            proc.stdin.flush()
        except OSError as exc:
            raise HostError("Modulprozess beendet") from exc
