"""Tests für dynamische Port-Vergabe und Instanz-Erkennung (backend/services/runtime_ports.py)."""
from __future__ import annotations

import os
import socket

from backend.services import runtime_ports


def test_resolve_runtime_ports_uses_free_preferred_ports(tmp_path):
    state_file = tmp_path / "runtime_ports.json"
    install_dir = tmp_path / "trinity_a"
    install_dir.mkdir()
    res = runtime_ports.resolve_runtime_ports({}, install_dir, state_file)
    assert res["same_instance"] is False
    assert isinstance(res["ws_port"], int)
    assert isinstance(res["dashboard_port"], int)
    assert isinstance(res["connect_port"], int)
    assert len({res["ws_port"], res["dashboard_port"], res["connect_port"]}) == 3
    assert state_file.exists()

    runtime_ports.cleanup_runtime_ports(state_file)
    assert not state_file.exists()


def test_resolve_runtime_ports_detects_same_instance(tmp_path):
    state_file = tmp_path / "runtime_ports.json"
    install_dir = tmp_path / "trinity_same"
    install_dir.mkdir()
    first = runtime_ports.resolve_runtime_ports({}, install_dir, state_file)
    second = runtime_ports.resolve_runtime_ports({}, install_dir, state_file)
    assert second["same_instance"] is True
    assert second["ws_port"] == first["ws_port"]
    assert second["pid"] == os.getpid()


def test_pick_free_port_skips_busy_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        busy = srv.getsockname()[1]
        chosen = runtime_ports.pick_free_port(busy, range(busy, busy + 10))
        assert chosen != busy
        assert chosen > busy
