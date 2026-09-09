"""
Dashboard-Server — Zieldatei Block 10.1/10.2 (KERN).

Architektur-Entscheidung: FastAPI/uvicorn laufen NICHT in einem zweiten
OS-Thread, sondern als weiterer asyncio.Task auf DEMSELBEN Event-Loop wie
main.py's bestehender WebSocket-Server (uvicorn.Server.serve() ist selbst
eine Coroutine, siehe main.py start_dashboard_server()). Das vermeidet eine
komplette zweite Klasse von Thread-Sicherheits-Problemen beim Zugriff auf
dieselbe TrinityCore-Instanz (kein zweiter `core`, keine
call_soon_threadsafe-Brücken nötig wie sonst beim Cross-Thread-Zugriff,
siehe TrinityCore._wake_graph_loop()).

Jeder Endpunkt, der etwas Blockierendes tut (core.process_turn() macht
echte Ollama-/TTS-Aufrufe, core.local.is_reachable() echte HTTP-Requests),
gibt das trotzdem an einen Executor-Thread ab (loop.run_in_executor) — sonst
würde ein einzelner langsamer Dashboard-Request den ganzen Event-Loop
(Voice Loop, Builder-Broadcasts, Telegram-Polling) für die Dauer blockieren.

Alle Endpunkte lesen/rufen NUR core.* bzw. bereits bestehende Services auf
— kein eigener Zustand, kein zweiter Orchestrator (Regel 1). `POST
/api/chat` läuft über denselben `TrinityCore.process_turn()` wie Voice Loop
und Electron-Textzeile, nur mit `speak=False` (siehe dortiger Docstring —
Trinity bleibt stumm auf dem PC, der Text erscheint trotzdem überall im
selben Chat-Verlauf).
"""
from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.services import self_optimize, token_log

logger = logging.getLogger("trinity.dashboard")

STATIC_DIR = Path(__file__).resolve().parent / "static"
WS_PUSH_INTERVAL_SECONDS = 5  # Zieldatei 10.1.3


class ChatMessage(BaseModel):
    text: str


def _build_status(core) -> dict[str, Any]:
    """Synchron und damit executor-sicher — macht echte, blockierende
    HTTP-Requests (core.local.is_reachable()). Kein Absturz bei Fehlern
    (Regel 4): ein kaputter Einzel-Check liefert nur einen Fehlerhinweis
    statt den ganzen Status-Aufbau zu verhindern."""
    def _safe(fn, default):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            logger.debug("Status-Teilcheck fehlgeschlagen: %s", exc)
            return default

    return {
        "type": "status",
        "uptime_seconds": round(time.time() - core.started_at, 1),
        "voice_state": core.state,
        "last_source": core.last_source,
        "game_mode_active": core._game_mode_active.is_set(),
        # "enabled" (Konfiguration) getrennt von "reachable"/"configured"
        # (live geprüft) — damit das Dashboard echte drei Zustände zeigen
        # kann (Zieldatei 10.2.7 "grün/gelb/grau"): gray = per settings.json
        # abgeschaltet, yellow = eingeschaltet aber gerade nicht erreichbar,
        # green = eingeschaltet und erreichbar. Reine Feature-Schalter ohne
        # eigene Erreichbarkeit (Wake-Word/Voice Loop/Selbstentwicklung)
        # bleiben zweistufig (an/aus), es gibt dort kein "degradiert".
        "services": {
            "local_llm": {"enabled": core.local.enabled, "reachable": _safe(core.local.is_reachable, False)},
            "claude": {"enabled": True, "reachable": _safe(lambda: core.llm.configured, False)},
            "telegram": {"enabled": True, "reachable": _safe(lambda: core.telegram.configured, False)},
            "wake_word_enabled": core.wake_word.enabled,
            "voice_loop_enabled": core.voice_loop_enabled,
            "self_dev_enabled": core.self_dev.enabled,
        },
        "routing": {k: v for k, v in core.router.routing.items() if isinstance(v, str)},
        "alerts": _safe(lambda: self_optimize.get_recent_alerts(10), []),
    }


def _build_metrics() -> dict[str, Any]:
    """Ebenfalls synchron/executor-sicher (Datei-I/O in token_log)."""
    try:
        return {"today_cost_usd": token_log.today_cost_usd(), "week": token_log.weekly_report()}
    except Exception as exc:  # noqa: BLE001 — Regel 4
        logger.warning("Metriken-Aufbau fehlgeschlagen: %s", exc)
        return {"today_cost_usd": 0.0, "week": {}}


def _build_snapshot(core) -> dict[str, Any]:
    status = _build_status(core)
    status["metrics"] = _build_metrics()
    return status


def create_app(core) -> FastAPI:
    app = FastAPI(title="Trinity Dashboard", docs_url=None, redoc_url=None)
    app.state.core = core

    @app.get("/api/status")
    async def get_status():
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _build_status, core)

    @app.get("/api/metrics")
    async def get_metrics():
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _build_metrics)

    @app.get("/api/interactions")
    async def get_interactions(limit: int = 20):
        loop = asyncio.get_running_loop()
        limit = max(1, min(limit, 100))  # Regel 4: kein unbegrenztes/negatives Limit von außen
        interactions = await loop.run_in_executor(None, self_optimize.get_recent_interactions, limit)
        return {"interactions": interactions}

    @app.post("/api/chat")
    async def post_chat(message: ChatMessage):
        text = message.text.strip()
        if not text:
            return {"reply": "", "source": "fallback"}
        loop = asyncio.get_running_loop()
        # speak=False (positional, siehe process_turn()-Signatur) — Trinity
        # antwortet im Dashboard, bleibt aber auf dem Haupt-PC stumm.
        result = await loop.run_in_executor(None, core.process_turn, text, False)
        return {"reply": result["reply"], "source": result["source"]}

    @app.websocket("/ws")
    async def ws_status(websocket: WebSocket):
        await websocket.accept()
        loop = asyncio.get_running_loop()
        try:
            while True:
                snapshot = await loop.run_in_executor(None, _build_snapshot, core)
                await websocket.send_json(snapshot)
                await asyncio.sleep(WS_PUSH_INTERVAL_SECONDS)
        except WebSocketDisconnect:
            pass
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein WS-Fehler darf den Server nie mitreißen
            logger.debug("Dashboard-WS beendet: %s", exc)

    @app.get("/")
    async def index():
        return FileResponse(STATIC_DIR / "index.html")

    # Statische Dateien (app.js, manifest.json, Service Worker, Icons) —
    # NACH den API-Routen gemounted, sonst würde /api/* als Dateipfad
    # interpretiert (StaticFiles hätte sonst Vorrang).
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
    return app
