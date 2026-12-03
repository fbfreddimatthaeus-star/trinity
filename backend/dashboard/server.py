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
import re
import time
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StrictBool

from backend.dashboard import approvals, auth
from backend.services import dock_client, self_optimize, token_log

logger = logging.getLogger("trinity.dashboard")

STATIC_DIR = Path(__file__).resolve().parent / "static"
WS_PUSH_INTERVAL_SECONDS = 5  # Zieldatei 10.1.3
WS_UNAUTHORIZED = 4401        # Schließcode „nicht angemeldet“ — die Seite zeigt daraufhin den PIN-Bildschirm

# core.local.is_reachable() macht einen echten HTTP-Call zu Ollama
# (/api/tags). Live gemessen auf der Referenzmaschine (siehe STATUS.md
# Phase 10): ~2s Laufzeit für reine Metadaten, obwohl keine Inferenz
# stattfindet. Der TTL muss deutlich GRÖSSER als WS_PUSH_INTERVAL_SECONDS
# sein, nicht kleiner: bei einem TTL knapp unter dem Push-Intervall ist der
# Eintrag bei jedem einzelnen Tick schon wieder abgelaufen (Sleep allein
# dauert ja schon so lange wie der TTL) — genau das wurde live gemessen und
# war beim ersten Versuch (TTL=4s < 5s Sleep) noch ein Cache-Miss bei JEDEM
# Tick, keine Verbesserung. "Ist Ollama erreichbar" ändert sich ohnehin nur
# langsam — ein paar Sekunden Staleness sind für einen Status-Punkt im
# Dashboard unkritisch. Mit TTL=20s trifft der Cache die meisten Ticks und
# nur etwa alle 20s fällt einmal der echte ~2s-Call an.
_REACHABILITY_CACHE_TTL_SECONDS = 20.0
_reachability_cache: dict[int, tuple[float, bool]] = {}

# Marketplace 5a (2026-11-29): Farben wie im HUD aus appearance.theme (vom Module Manager geschrieben), gleiche Regeln
# wie appearance.js. Fehlt das Theme, ist es defekt oder gehört es zu einem anderen Preset, bleibt die neutrale
# Grundfarbe aus index.html. Werte aus settings.json landen in CSS, deshalb nur geprüfte Hex-Farben.
_HEX = re.compile(r"#[0-9a-fA-F]{6}")
_V1_COLOR = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")
_TOKEN_VARS = {"bg": "--bg", "surface": "--surface", "surface2": "--surface-2", "elevated": "--elevated",
               "border": "--border", "line": "--line", "lineCard": "--line-card", "accent": "--accent"}
_TEXT_VARS = {"text": "--text", "muted": "--text-muted", "meta": "--text-meta", "faint": "--text-faint"}
_V1_VARS = ("--bg", "--surface", "--surface-2", "--border", "--text", "--text-muted", "--accent", "--active")


def _lighten(color: str, amount: float = 0.2) -> str:
    n = int(color[1:], 16)
    return "#" + "".join(f"{round(c + (255 - c) * amount):02X}" for c in ((n >> 16) & 255, (n >> 8) & 255, n & 255))


def theme_css(settings) -> str:
    """:root-Regel mit den Farben des aufgelösten Themes, sonst leer (neutral aus index.html).
    shortcut: hoher Kontrast nimmt nur die hellen Textstufen, nicht die aufgehellten Linien des HUD."""
    a = settings.get("appearance") if isinstance(settings, dict) else None
    theme = a.get("theme") if isinstance(a, dict) else None
    preset = a.get("preset") if isinstance(a, dict) and a.get("preset") else "titanium"
    if not isinstance(theme, dict) or theme.get("for") != preset or not isinstance(theme.get("tokens"), dict):
        return ""
    tokens = theme["tokens"]
    level = (tokens.get("text") or {}).get("high" if a.get("contrast") == "high" else "normal")
    if not isinstance(level, dict):
        return ""
    pairs = [(tokens.get(k), v) for k, v in _TOKEN_VARS.items()] + [(level.get(k), v) for k, v in _TEXT_VARS.items()]
    if not all(isinstance(value, str) and _HEX.fullmatch(value) for value, _ in pairs):
        return ""
    out = {name: value for value, name in pairs}
    accent = a.get("accent")
    if isinstance(accent, str) and _HEX.fullmatch(accent):
        out["--accent"] = accent.upper()
    out["--accent-hi"] = _lighten(out["--accent"])
    v1 = theme.get("vars") if isinstance(theme.get("vars"), dict) else {}
    out.update({k: v1[k] for k in _V1_VARS if isinstance(v1.get(k), str) and _V1_COLOR.fullmatch(v1[k])})
    return ":root{" + "".join(f"{k}:{v};" for k, v in out.items()) + "}\n"


class ChatMessage(BaseModel):
    text: str
    # 2026-10-27 (Nutzer-Auftrag): Dateien wie im HUD — [{name, size, data (Base64)}], Grenzen prüft attachments.py
    attachments: list[dict] | None = None


class PinPayload(BaseModel):
    pin: str


class ApprovalDecision(BaseModel):
    kind: str
    id: str
    approve: StrictBool   # nie aus "1" oder "yes" geraten


def _setup_refusal(settings) -> str:
    if auth.is_configured(settings):
        return "Bereits eingerichtet — erst anmelden"
    return "Die erste Anmeldung richtest du am PC mit Trinity ein (http://localhost:8090), nicht von einem anderen Gerät."


_LOCAL_NAMES = ("localhost", "127.0.0.1", "[::1]")
# Security-Review 2026-11-11 (Nachtrag): ein Reverse Proxy (tailscale serve, nginx …) liefert von 127.0.0.1 — mit diesen
# Kopfzeilen ist die Anfrage NICHT von diesem PC
_PROXY_HEADERS = ("x-forwarded-for", "x-forwarded-host", "forwarded", "x-real-ip", "tailscale-user-login",
                  "tailscale-user-name")


def _local_authority(value: str) -> bool:
    """„localhost:8090“, „127.0.0.1:8090“, „[::1]:8090“ (Port egal) — sonst nicht von hier."""
    value = (value or "").strip().lower()
    for name in _LOCAL_NAMES:
        if value == name or value.startswith(name + ":"):
            return True
    return False


def _from_this_pc(request: Request) -> bool:
    """Kommt die Anfrage wirklich von diesem PC? Für die allererste Einrichtung der Anmeldung (auth.py).
    Verbindung von Loopback UND kein Proxy dazwischen UND Host (und Origin, falls da) sind localhost/127.0.0.1/::1 —
    sonst könnte eine fremde Webseite per DNS-Rebinding über den Browser des Nutzers die erste PIN setzen."""
    peer = (request.client.host if request.client else "") or ""
    if not (peer in ("127.0.0.1", "::1") or peer.startswith("127.")):
        return False
    if any(name in request.headers for name in _PROXY_HEADERS):
        return False
    if not _local_authority(request.headers.get("host", "")):
        return False
    origin = request.headers.get("origin")
    if origin is not None:
        scheme, _, authority = origin.partition("://")
        if scheme not in ("http", "https") or not _local_authority(authority):
            return False
    return True


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        return header[len("Bearer "):]
    return None


def _cached_local_llm_reachable(core) -> bool:
    """Cache-Key ist id(core), nicht core selbst oder ein fester String —
    jede TrinityCore-Instanz (z.B. mehrere in Tests) bekommt so ihren
    eigenen gecachten Wert statt sich versehentlich einen zu teilen."""
    key = id(core)
    now = time.time()
    cached = _reachability_cache.get(key)
    if cached is not None and (now - cached[0]) < _REACHABILITY_CACHE_TTL_SECONDS:
        return cached[1]
    value = core.local.is_reachable()
    _reachability_cache[key] = (now, value)
    return value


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
            "local_llm": {"enabled": core.local.enabled, "reachable": _safe(lambda: _cached_local_llm_reachable(core), False)},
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


def _dock_frontend_config(core) -> dict[str, Any]:
    dock = getattr(core, "dock", None)
    if dock is not None and hasattr(dock, "frontend_config"):
        return dock.frontend_config()
    return dock_client.DockClient(getattr(core, "settings", None)).frontend_config()


def create_app(core, port: int = 8080) -> FastAPI:
    app = FastAPI(title="Trinity Dashboard", docs_url=None, redoc_url=None)
    app.state.core = core

    @app.middleware("http")
    async def _dock_frame_headers(request: Request, call_next):
        response = await call_next(request)
        cfg = _dock_frontend_config(core)
        ancestors = dock_client.allowed_frame_ancestors(cfg.get("workspace_origin", ""))
        response.headers["Content-Security-Policy"] = f"frame-ancestors {' '.join(ancestors)}"
        if response.headers.get("X-Frame-Options", "").upper() == "DENY":
            del response.headers["X-Frame-Options"]
        return response

    async def _require_auth(request: Request) -> None:
        """Zieldatei 10.4 (GATE): schützt sicherheitsrelevante Endpunkte
        NUR wenn dashboard.auth.enabled=true — per Default aus (Regel 9),
        ändert also nichts am Verhalten von 10.1-10.3."""
        if not auth.is_enabled(core.settings):
            return
        if not auth.is_valid_session(_bearer_token(request)):
            raise HTTPException(status_code=401, detail="Nicht angemeldet")

    # Fähigkeiten-Test 2026-10-28 (echt): mit Anmeldung an lieferte /api/interactions die letzten Gespräche ohne Token
    # — das Dashboard hört standardmäßig im ganzen WLAN. Alle Lese-Endpunkte stehen deshalb hinter derselben Prüfung.
    @app.get("/api/status")
    async def get_status(_auth=Depends(_require_auth)):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _build_status, core)

    @app.get("/api/metrics")
    async def get_metrics(_auth=Depends(_require_auth)):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _build_metrics)

    @app.get("/api/interactions")
    async def get_interactions(limit: int = 20, _auth=Depends(_require_auth)):
        loop = asyncio.get_running_loop()
        limit = max(1, min(limit, 100))  # Regel 4: kein unbegrenztes/negatives Limit von außen
        interactions = await loop.run_in_executor(None, self_optimize.get_recent_interactions, limit)
        return {"interactions": interactions}

    @app.post("/api/chat")
    async def post_chat(message: ChatMessage, _auth=Depends(_require_auth)):
        text = message.text.strip()
        files = message.attachments if isinstance(message.attachments, list) and message.attachments else None
        if not text and not files:
            return {"reply": "", "source": "fallback"}
        loop = asyncio.get_running_loop()
        # speak=False (positional, siehe process_turn()-Signatur) — Trinity
        # antwortet im Dashboard, bleibt aber auf dem Haupt-PC stumm.
        if files:
            result = await loop.run_in_executor(None, lambda: core.process_turn(text, False, attachments=files))
        else:
            result = await loop.run_in_executor(None, core.process_turn, text, False)
        return {"reply": result["reply"], "source": result["source"]}

    # ------------------------------------------------------------------
    # Freigaben (Vorschlag 4 der Bestandsaufnahme, 2026-11-11) — Sicherheitskern (Regel ⑦): IMMER nur angemeldet,
    # auch wenn die Lese-Endpunkte offen sind. Ohne eingeschaltete Anmeldung mit PIN/Passkey gibt es sie nicht.
    # ------------------------------------------------------------------
    async def _require_approval_auth(request: Request) -> None:
        if not approvals.available(core.settings):
            raise HTTPException(status_code=403, detail="Freigaben im Dashboard nur mit Anmeldung (PIN oder Passkey)")
        if not auth.is_valid_session(_bearer_token(request)):
            raise HTTPException(status_code=401, detail="Nicht angemeldet")

    @app.get("/api/approvals")
    async def get_approvals(_auth=Depends(_require_approval_auth)):
        loop = asyncio.get_running_loop()
        return {"approvals": await loop.run_in_executor(None, approvals.pending, core)}

    @app.post("/api/approvals/decide")
    async def post_approval(decision: ApprovalDecision, _auth=Depends(_require_approval_auth)):
        loop = asyncio.get_running_loop()
        ok, message = await loop.run_in_executor(
            None, approvals.decide, core, decision.kind, decision.id, decision.approve is True)
        return {"ok": ok, "message": message}

    # ------------------------------------------------------------------
    # Auth — Zieldatei 10.4 (GATE). Siehe backend/dashboard/auth.py
    # Moduldoc für die secure-context-Einschränkung von WebAuthn.
    # ------------------------------------------------------------------
    @app.get("/api/auth/status")
    async def auth_status():
        return {
            "enabled": auth.is_enabled(core.settings),
            "configured": auth.is_configured(core.settings),
            "methods": auth.available_methods(core.settings),
        }

    @app.post("/api/auth/logout")
    async def auth_logout(request: Request):
        """Gegenstück zu create_session() — ohne das blieb eine Session bis
        zu 12h gültig, ein Nutzer konnte PIN/Fingerabdruck nie erneut testen
        (real beobachtet, 2026-09-20). Kein Auth-Gate nötig: Abmelden ist nie
        gefährlich, ein fehlender/ungültiger Token ist ein No-Op (Regel 4)."""
        auth.invalidate_session(_bearer_token(request))
        return {"ok": True}

    @app.post("/api/auth/pin/set")
    async def auth_pin_set(payload: PinPayload, request: Request):
        if not auth.can_modify_auth_setup(core.settings, _bearer_token(request), _from_this_pc(request)):
            raise HTTPException(status_code=403, detail=_setup_refusal(core.settings))
        ok, message = auth.set_pin(core.settings, payload.pin)
        if not ok:
            return JSONResponse({"ok": False, "message": message}, status_code=400)
        return {"ok": True, "message": message, "token": auth.create_session()}

    @app.post("/api/auth/pin/verify")
    async def auth_pin_verify(payload: PinPayload):
        ok, message = auth.verify_pin(core.settings, payload.pin)
        if not ok:
            return {"ok": False, "message": message}
        return {"ok": True, "message": message, "token": auth.create_session()}

    @app.get("/api/auth/webauthn/register/options")
    async def auth_webauthn_register_options(request: Request):
        if not auth.can_modify_auth_setup(core.settings, _bearer_token(request), _from_this_pc(request)):
            raise HTTPException(status_code=403, detail=_setup_refusal(core.settings))
        return Response(content=auth.build_registration_options(core.settings), media_type="application/json")

    @app.post("/api/auth/webauthn/register/verify")
    async def auth_webauthn_register_verify(payload: dict[str, Any], request: Request):
        if not auth.can_modify_auth_setup(core.settings, _bearer_token(request), _from_this_pc(request)):
            raise HTTPException(status_code=403, detail=_setup_refusal(core.settings))
        ok, message = auth.verify_registration(core.settings, payload, port)
        if not ok:
            return JSONResponse({"ok": False, "message": message}, status_code=400)
        return {"ok": True, "message": message, "token": auth.create_session()}

    @app.get("/api/auth/webauthn/login/options")
    async def auth_webauthn_login_options():
        return Response(content=auth.build_authentication_options(core.settings), media_type="application/json")

    @app.post("/api/auth/webauthn/login/verify")
    async def auth_webauthn_login_verify(payload: dict[str, Any]):
        ok, message = auth.verify_authentication(core.settings, payload, port)
        if not ok:
            return JSONResponse({"ok": False, "message": message}, status_code=400)
        return {"ok": True, "message": message, "token": auth.create_session()}

    @app.websocket("/ws")
    async def ws_status(websocket: WebSocket):
        await websocket.accept()
        # Browser-WebSockets können keinen Authorization-Header senden — die Seite hängt die Sitzung als ?token= an.
        # Vor JEDEM Snapshot neu geprüft: nach Abmelden oder Ablauf der Sitzung kommt nichts mehr.
        token = websocket.query_params.get("token")

        def unauthorized() -> bool:
            return auth.is_enabled(core.settings) and not auth.is_valid_session(token)

        loop = asyncio.get_running_loop()
        try:
            while True:
                if unauthorized():
                    await websocket.close(code=WS_UNAUTHORIZED)
                    return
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

    # nur Farben, keine Daten: ohne Anmeldung, damit auch der PIN-Bildschirm im Theme erscheint
    @app.get("/theme.css")
    async def get_theme_css():
        return Response(content=theme_css(core.settings), media_type="text/css", headers={"Cache-Control": "no-cache"})

    # Trinity Dock Protocol v1.0: liefert nur Workspace-Origin und Status für die postMessage-Bridge, keine Secrets
    @app.get("/api/dock/config")
    async def get_dock_config():
        return _dock_frontend_config(core)

    # Statische Dateien (app.js, manifest.json, Service Worker, Icons) —
    # NACH den API-Routen gemounted, sonst würde /api/* als Dateipfad
    # interpretiert (StaticFiles hätte sonst Vorrang).
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
    return app
