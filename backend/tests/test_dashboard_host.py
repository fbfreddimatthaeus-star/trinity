"""Tests für dashboard.host (Beta-Vorbereitung, Sicherheit).

Vorher lauschte das Dashboard immer auf 0.0.0.0 — ohne Login (auth.enabled ist
im Example false) war es damit für jeden im selben WLAN erreichbar, samt
Chat-Endpunkt und damit Windows-Steuerung. settings.example.json setzt jetzt
"127.0.0.1"; der Code-Default bleibt "0.0.0.0", damit bestehende Installationen
(Handy-Zugriff, Tailscale) ohne eigenes Zutun unverändert weiterlaufen."""
from __future__ import annotations

import asyncio
import socket
from unittest.mock import MagicMock

import pytest
import uvicorn

from backend import main as main_module
from backend.dashboard import mdns


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def lan_ip() -> str | None:
    ip = mdns._local_ip()
    return ip if ip and not ip.startswith("127.") else None


@pytest.fixture
def spies(monkeypatch):
    captured: dict = {}
    real_config = uvicorn.Config

    def config_spy(*args, **kwargs):
        captured.update(kwargs)
        return real_config(*args, **kwargs)

    register = MagicMock(return_value=None)
    monkeypatch.setattr(uvicorn, "Config", config_spy)
    monkeypatch.setattr(mdns, "register", register)
    return captured, register


def start(settings):
    """Startet das Dashboard, gibt das Ergebnis von `probe()` zurück, solange
    der Server läuft (danach räumt asyncio.run() den Server-Task ab)."""
    results: dict = {}

    async def scenario():
        await main_module._start_dashboard_server(MagicMock(), settings)
        port = settings["dashboard"]["port"]

        def connects(host: str) -> bool:
            try:
                with socket.create_connection((host, port), timeout=1):
                    return True
            except OSError:
                return False

        results["loopback"] = connects("127.0.0.1")
        ip = lan_ip()
        results["lan"] = connects(ip) if ip else None

    asyncio.run(scenario())
    return results


def test_localhost_only_binds_loopback_and_skips_mdns(spies):
    captured, register = spies
    settings = {"dashboard": {"enabled": True, "port": free_port(), "host": "127.0.0.1", "mdns_enabled": True}}

    reachable = start(settings)

    assert captured["host"] == "127.0.0.1"
    assert reachable["loopback"] is True
    if reachable["lan"] is not None:  # nur prüfbar, wenn die Maschine eine LAN-IP hat
        assert reachable["lan"] is False, "Dashboard war trotz host=127.0.0.1 über die LAN-IP erreichbar"
    register.assert_not_called()  # mDNS würde einen aus dem LAN unerreichbaren Dienst ankündigen


def test_without_host_setting_behaviour_is_unchanged_for_existing_installations(spies):
    captured, register = spies
    settings = {"dashboard": {"enabled": True, "port": free_port(), "mdns_enabled": True, "auth": {"enabled": True}}}

    reachable = start(settings)

    assert captured["host"] == "0.0.0.0"
    assert reachable["loopback"] is True
    register.assert_called_once()


def test_without_login_the_dashboard_never_listens_on_the_lan(spies):
    """Marketplace Schritt 3a (ADR 0006 Punkt 1): ohne Anmeldung könnte jeder im WLAN Trinity steuern."""
    captured, register = spies
    core = MagicMock()
    core.dashboard_local_reason = ""
    for auth in ({}, {"auth": {"enabled": False}}):
        settings = {"dashboard": {"enabled": True, "port": free_port(), "host": "0.0.0.0", "mdns_enabled": True, **auth}}
        asyncio.run(main_module._start_dashboard_server(core, settings))
        assert captured["host"] == "127.0.0.1"
        assert "Anmeldung ist aus" in core.dashboard_local_reason
    register.assert_not_called()


def test_localhost_alias_is_treated_as_local_only(spies):
    captured, register = spies
    settings = {"dashboard": {"enabled": True, "port": free_port(), "host": "localhost", "mdns_enabled": True}}
    start(settings)
    register.assert_not_called()


def test_shipped_example_settings_are_local_only_and_use_port_8090():
    import json
    from pathlib import Path

    example = json.loads((Path(__file__).resolve().parents[2] / "config" / "settings.example.json").read_text(encoding="utf-8"))
    dashboard = example["dashboard"]
    assert dashboard["host"] == "127.0.0.1"
    assert dashboard["mdns_enabled"] is False
    assert dashboard["port"] == 8090  # wie TRINITY_Zieldatei v4.0 und der Beta-Testplan


# ---- Beta 2.1: die Fähigkeiten-Übersicht braucht den WIRKLICHEN Dashboard-Zustand ----
def test_core_learns_that_the_dashboard_really_runs(spies):
    core = MagicMock()
    core.dashboard_running = False
    port = free_port()

    asyncio.run(main_module._start_dashboard_server(
        core, {"dashboard": {"enabled": True, "port": port, "host": "127.0.0.1"}}
    ))

    assert core.dashboard_running is True
    assert core.dashboard_port == port


def test_core_keeps_dashboard_not_running_when_it_is_disabled():
    core = MagicMock()
    core.dashboard_running = False
    asyncio.run(main_module._start_dashboard_server(core, {"dashboard": {"enabled": False}}))
    assert core.dashboard_running is False


def test_core_keeps_dashboard_not_running_when_the_port_is_taken(spies):
    """Port belegt -> die Übersicht darf kein grünes "Dashboard aktiv" zeigen."""
    core = MagicMock()
    core.dashboard_running = False
    with socket.socket() as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        port = blocker.getsockname()[1]
        asyncio.run(main_module._start_dashboard_server(
            core, {"dashboard": {"enabled": True, "port": port, "host": "127.0.0.1"}}
        ))
    assert core.dashboard_running is False
