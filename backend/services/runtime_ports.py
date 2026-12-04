"""Dynamische Port-Vergabe und Instanz-Erkennung (Punkt 3).

Verhindert Port-Kollisionen zwischen parallelen Trinity-Installationen (z. B. Dev-Checkout neben
Setup-Installation). Dieselbe Installation erkennt ihre laufende Instanz über `config/runtime_ports.json`.
"""
from __future__ import annotations

import json
import os
import socket
from datetime import datetime, timezone
from pathlib import Path

from backend.services.config import get as cfg_get

WS_RANGE = range(8765, 8800)
DASHBOARD_RANGE = range(8090, 8130)
CONNECT_RANGE = range(8766, 8800)


def is_port_free(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind((host, int(port)))
            return True
    except OSError:
        return False


def _pid_alive(pid: object) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def pick_free_port(preferred: int, candidates: range, taken: set[int] | None = None, host: str = "127.0.0.1") -> int:
    blocked = set(taken or ())
    if preferred not in blocked and is_port_free(preferred, host):
        return preferred
    for p in candidates:
        if p not in blocked and is_port_free(p, host):
            return p
    return preferred


def read_runtime_ports(state_path: Path | str) -> dict | None:
    p = Path(state_path)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def resolve_runtime_ports(settings: dict, install_dir: Path | str, state_path: Path | str) -> dict:
    """Löst WS-, Dashboard- und Connect-Ports für diese Installation auf und schreibt `state_path` atomar."""
    state_file = Path(state_path)
    norm_dir = os.path.normcase(os.path.abspath(str(install_dir)))

    existing = read_runtime_ports(state_file)
    if existing and _pid_alive(existing.get("pid")):
        prev_dir = os.path.normcase(os.path.abspath(str(existing.get("install_dir") or "")))
        if prev_dir == norm_dir:
            return {
                "same_instance": True,
                "pid": existing["pid"],
                "ws_port": int(existing.get("ws_port", cfg_get(settings, "websocket.port", 8765))),
                "dashboard_port": int(existing.get("dashboard_port", cfg_get(settings, "dashboard.port", 8090))),
                "connect_port": int(existing.get("connect_port", cfg_get(settings, "trinity_connect.port", 8766))),
            }

    pref_ws = int(cfg_get(settings, "websocket.port", 8765))
    pref_dash = int(cfg_get(settings, "dashboard.port", 8090))
    pref_conn = int(cfg_get(settings, "trinity_connect.port", 8766))

    taken: set[int] = set()
    ws_port = pick_free_port(pref_ws, WS_RANGE, taken)
    taken.add(ws_port)
    dash_port = pick_free_port(pref_dash, DASHBOARD_RANGE, taken)
    taken.add(dash_port)
    conn_port = pick_free_port(pref_conn, CONNECT_RANGE, taken)

    payload = {
        "pid": os.getpid(),
        "install_dir": str(install_dir),
        "ws_port": ws_port,
        "dashboard_port": dash_port,
        "connect_port": conn_port,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp, state_file)
    except OSError:
        pass
    return {"same_instance": False, **payload}


def cleanup_runtime_ports(state_path: Path | str, pid: int | None = None) -> None:
    state_file = Path(state_path)
    data = read_runtime_ports(state_file)
    if not data:
        return
    target_pid = os.getpid() if pid is None else pid
    if data.get("pid") != target_pid:
        return
    try:
        state_file.unlink(missing_ok=True)
    except OSError:
        pass
