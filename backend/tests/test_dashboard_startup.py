"""Regression-Test für einen echten Live-Absturz-Bug (Phase 10):

uvicorn.Server.serve() ruft bei einem Bind-Fehler (Port belegt) intern
sys.exit() auf. SystemExit ist eine BaseException, keine Exception. Als
nackter `asyncio.create_task(uvicorn_server.serve())` OHNE eigenes
try/except lässt das den gesamten Event-Loop abreißen (Voice Loop,
WebSocket-Server, Telegram — alles), sobald der Dashboard-Port belegt ist.

Live reproduziert auf der echten Entwicklungsmaschine: Port 8080 ist dort
dauerhaft von einem fremden httpd.exe-Windows-Dienst belegt (siehe
STATUS.md Phase 10) — nichts mit Trinity zu tun, aber genau der reale Fall,
den Architektur-Regel 4 ("kein Absturz durch API-/Umgebungs-Ausfall")
abdecken soll. Dieser Test belegt einen echten Port und beweist, dass der
Rest des Prozesses (hier durch eine parallel tickende Coroutine simuliert)
während eines fehlschlagenden Dashboard-Starts ungestört weiterläuft."""
from __future__ import annotations

import asyncio
import socket
from unittest.mock import MagicMock

from backend import main as main_module


def test_dashboard_port_conflict_does_not_crash_event_loop():
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("0.0.0.0", 0))
    blocker.listen(1)
    port = blocker.getsockname()[1]

    core = MagicMock()  # create_app() greift beim Bauen der Routen nicht eager auf core zu
    settings = {"dashboard": {"enabled": True, "port": port, "mdns_enabled": False}}
    ticks: list[int] = []

    async def rest_of_trinity():
        # Steht stellvertretend für Voice Loop/WebSocket-Server/Telegram:
        # muss unbeeinflusst weiterlaufen, während der Dashboard-Start nebenbei
        # scheitert.
        for _ in range(10):
            await asyncio.sleep(0.05)
            ticks.append(1)

    async def scenario():
        background = asyncio.create_task(rest_of_trinity())
        result = await main_module._start_dashboard_server(core, settings)
        await background
        return result

    try:
        result = asyncio.run(scenario())
    finally:
        blocker.close()

    assert result is None  # kein mDNS für einen Port, der nie gebunden werden konnte
    assert len(ticks) == 10  # "Rest von Trinity" lief während des fehlgeschlagenen Starts komplett durch
