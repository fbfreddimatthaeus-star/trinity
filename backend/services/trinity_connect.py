"""
Trinity Connect — Grundversion (Nutzer-Auftrag 2026-09-23, Aufgabe 3).

Andere Geräte/Apps registrieren sich bei Trinity, schicken ihr Nachrichten und
bekommen Antworten, Push-Nachrichten und Befehle zurück. FastAPI-App auf Port
8766 (trinity_connect.port), läuft wie das Dashboard als weiterer asyncio-Task
auf Trinitys Event-Loop (siehe main.py _start_trinity_connect()).

REST:
    POST   /connect/register            neues Gerät (Master-Token)      -> {device_id, token, ws_url}
    GET    /connect/devices             alle Geräte (Master-Token)
    DELETE /connect/devices/{device_id} Gerät entfernen (Master-Token)
    POST   /connect/message             Nachricht Gerät -> Trinity (Geräte-Token) -> {reply}
    POST   /connect/broadcast           Trinity -> alle/bestimmte Geräte (Master-Token)
    GET    /connect/health              ohne Token, nur "läuft"
WebSocket:
    ws://localhost:8766/connect/ws?token=<Geräte-Token>
    Gerät -> Trinity: {"type": "message", "text": "..."} (Antwort kommt als
    {"type": "reply", ...}), {"type": "event", "data": {...}}, {"type": "ping"}
    Trinity -> Gerät: {"type": "welcome"|"reply"|"notification"|"command"|..., ...}

Sicherheit:
- Master-Token: settings.json `trinity_connect_master_token`, beim ersten Start
  erzeugt, wenn leer (ensure_master_token()). Nur damit dürfen Geräte
  registriert/entfernt/aufgelistet und Broadcasts gesendet werden. Bewusste
  Entscheidung: auch /connect/register braucht den Master-Token — sonst könnte
  jedes Programm auf dem Rechner (oder im LAN) sich selbst ein Geräte-Token
  ausstellen und Trinity Befehle schicken ("öffne ...").
- Jedes Gerät bekommt ein eigenes Token; gespeichert wird davon nur der
  SHA-256-Hash (config/connected_devices.json, nicht in Git) — das Token selbst
  gibt es genau einmal, als Antwort auf die Registrierung.
- Rate-Limit: max. trinity_connect.rate_limit_per_minute (Standard 100)
  Anfragen pro Token und Minute (REST und WebSocket-Nachrichten zusammen),
  fehlgeschlagene Anmeldungen zusätzlich pro IP.
- Standard-Host 127.0.0.1 (nur dieser PC). Für Handy/andere Geräte im WLAN
  trinity_connect.host auf "0.0.0.0" setzen — dann schützen nur die Tokens.
- WebSocket-Verbindungen aus Webseiten (http(s)-Origin) werden abgelehnt, wie
  beim HUD-WebSocket (main.py WS_ALLOWED_ORIGINS).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.services import self_optimize
from backend.services.config import get as cfg_get
from backend.services.config import update_settings

logger = logging.getLogger("trinity.connect")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEVICES_PATH = PROJECT_ROOT / "config" / "connected_devices.json"
DEFAULT_PORT = 8766
DEFAULT_RATE_LIMIT = 100
MAX_TEXT_CHARS = 4000
MAX_QUEUED_PER_DEVICE = 100
FEED_SIZE = 60


# Auf Modulebene (nicht in create_app()): mit `from __future__ import annotations`
# sind Typangaben Strings, die FastAPI über die Modul-Globals auflöst — lokal
# definierte Modelle wären dort unsichtbar und würden als Query-Parameter
# missverstanden (real im Test gefunden: 422 "Field required").
class RegisterPayload(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    type: str = Field(default="generic", max_length=30)
    capabilities: list[str] = Field(default_factory=list, max_length=20)


class MessagePayload(BaseModel):
    text: str = Field(default="", max_length=MAX_TEXT_CHARS)
    kind: str = Field(default="chat", max_length=20)
    data: dict | None = None


class BroadcastPayload(BaseModel):
    text: str = Field(default="", max_length=MAX_TEXT_CHARS)
    type: str = Field(default="notification", max_length=30)
    data: dict | None = None
    device_ids: list[str] | None = None


class LinkPairPayload(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: str = Field(default="instance", max_length=20)
    trust_tier: str = Field(default="paired", max_length=20)
    capabilities: list[str] = Field(default_factory=list, max_length=30)
    version: str = Field(default="1.0", max_length=32)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class RateLimiter:
    """Gleitendes 60-Sekunden-Fenster je Schlüssel (Token/IP), thread-sicher."""

    def __init__(self, per_minute: int):
        self.per_minute = max(1, int(per_minute))
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] > 60.0:
                hits.popleft()
            if len(hits) >= self.per_minute:
                return False
            hits.append(now)
            return True

    def retry_after(self, key: str) -> int:
        with self._lock:
            hits = self._hits.get(key)
            if not hits:
                return 1
            return max(1, int(60.0 - (time.monotonic() - hits[0])) + 1)


class TrinityConnectService:
    def __init__(
        self,
        settings: dict,
        on_message: Callable[[dict, str], str] | None = None,
        broadcast_fn: Callable[[dict], None] | None = None,
        link_manager=None,
    ):
        self.enabled = bool(cfg_get(settings, "trinity_connect.enabled", True))
        self.host = str(cfg_get(settings, "trinity_connect.host", "127.0.0.1") or "127.0.0.1")
        self.port = int(cfg_get(settings, "trinity_connect.port", DEFAULT_PORT) or DEFAULT_PORT)
        self.rate_limiter = RateLimiter(int(cfg_get(settings, "trinity_connect.rate_limit_per_minute", DEFAULT_RATE_LIMIT)))
        self.allowed_origins = list(cfg_get(settings, "trinity_connect.allowed_origins", []) or [])
        self._settings_master = str(cfg_get(settings, "trinity_connect_master_token", "") or "").strip()
        self.on_message = on_message
        self.broadcast_fn = broadcast_fn
        self.link_manager = link_manager
        self._lock = threading.RLock()
        self._data: dict | None = None
        self._connections: dict[str, Any] = {}
        self._outbox: dict[str, deque] = {}
        self._feed: deque = deque(maxlen=FEED_SIZE)
        self._loop: asyncio.AbstractEventLoop | None = None
        self.running = False

    # ------------------------------------------------------------------
    # Persistenz (config/connected_devices.json)
    # ------------------------------------------------------------------
    def _load(self) -> dict:
        with self._lock:
            if self._data is not None:
                return self._data
            data = {"master_token": "", "devices": [], "created_at": ""}
            if DEVICES_PATH.exists():
                try:
                    loaded = json.loads(DEVICES_PATH.read_text(encoding="utf-8-sig"))
                    if isinstance(loaded, dict):
                        data.update({k: loaded[k] for k in ("master_token", "devices", "created_at") if k in loaded})
                except (OSError, json.JSONDecodeError) as exc:
                    logger.error("config/connected_devices.json unlesbar (%s) — starte mit leerer Geräteliste", exc)
            if not isinstance(data.get("devices"), list):
                data["devices"] = []
            self._data = data
            return data

    def _save(self) -> bool:
        with self._lock:
            data = self._load()
            temp = DEVICES_PATH.with_name(f"{DEVICES_PATH.name}.{os.getpid()}.tmp")
            try:
                DEVICES_PATH.parent.mkdir(parents=True, exist_ok=True)
                temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                os.replace(temp, DEVICES_PATH)
                return True
            except OSError as exc:
                logger.error("config/connected_devices.json nicht schreibbar: %s", exc)
                try:
                    temp.unlink()
                except OSError:
                    pass
                return False

    @property
    def master_token(self) -> str:
        return self._settings_master or str(self._load().get("master_token") or "")

    def ensure_master_token(self) -> str:
        """Beim ersten Start: settings.json `trinity_connect_master_token` leer ->
        neues Token erzeugen und in settings.json UND connected_devices.json
        speichern. settings.json ist die maßgebliche Quelle (dort kann der Nutzer
        es ändern); die Gerätedatei bekommt immer denselben Wert."""
        with self._lock:
            data = self._load()
            token = self._settings_master or str(data.get("master_token") or "")
            if not token:
                token = secrets.token_urlsafe(32)
                logger.info("Trinity Connect: neues Master-Token erzeugt")
            if not self._settings_master:
                if not update_settings({"trinity_connect_master_token": token}):
                    logger.warning("Master-Token konnte nicht in settings.json gespeichert werden")
                self._settings_master = token
            # 2026-11-07 (Zieldatei 4.4): das Token steht nur noch im geschützten Speicher (über settings.json) — die
            # Gerätedatei hielt eine Klartext-Kopie; eine vorhandene wird geleert
            if data.get("master_token") or not data.get("created_at"):
                data["master_token"] = ""
                data["created_at"] = data.get("created_at") or _now_iso()
                self._save()
            return token

    # ------------------------------------------------------------------
    # Geräte
    # ------------------------------------------------------------------
    @staticmethod
    def _public(device: dict, online: bool) -> dict:
        return {
            "device_id": device["device_id"],
            "name": device.get("name", ""),
            "type": device.get("type", "generic"),
            "capabilities": list(device.get("capabilities", [])),
            "created_at": device.get("created_at", ""),
            "last_seen": device.get("last_seen", ""),
            "online": online,
        }

    def list_devices(self) -> list[dict]:
        with self._lock:
            return [self._public(d, d["device_id"] in self._connections) for d in self._load()["devices"]]

    def register_device(self, name: str, device_type: str = "generic", capabilities: list[str] | None = None) -> dict:
        token = secrets.token_urlsafe(32)
        device = {
            "device_id": uuid.uuid4().hex[:12],
            "name": (name or "Gerät").strip()[:60],
            "type": (device_type or "generic").strip()[:30],
            "capabilities": [str(c)[:40] for c in (capabilities or [])][:20],
            "token_sha256": _hash_token(token),
            "created_at": _now_iso(),
            "last_seen": "",
        }
        with self._lock:
            self._load()["devices"].append(device)
            self._save()
        self._event("registered", device)
        return {"device_id": device["device_id"], "token": token, "name": device["name"]}

    def remove_device(self, device_id: str) -> bool:
        with self._lock:
            data = self._load()
            device = next((d for d in data["devices"] if d["device_id"] == device_id), None)
            if device is None:
                return False
            data["devices"] = [d for d in data["devices"] if d["device_id"] != device_id]
            self._save()
            ws = self._connections.pop(device_id, None)
            self._outbox.pop(device_id, None)
        if ws is not None:
            self._run_on_loop(self._close_ws(ws))
        self._event("removed", device)
        return True

    def device_for_token(self, token: str | None) -> dict | None:
        if not token:
            return None
        digest = _hash_token(token)
        with self._lock:
            for device in self._load()["devices"]:
                if hmac.compare_digest(device.get("token_sha256", ""), digest):
                    return device
        return None

    def is_master(self, token: str | None) -> bool:
        master = self.master_token
        return bool(token and master and hmac.compare_digest(token, master))

    def _touch(self, device: dict) -> None:
        with self._lock:
            device["last_seen"] = _now_iso()
            self._save()

    # ------------------------------------------------------------------
    # Feed / HUD
    # ------------------------------------------------------------------
    def _hud(self, message: dict) -> None:
        if self.broadcast_fn is None:
            return
        try:
            self.broadcast_fn(message)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Connect-Broadcast an das HUD fehlgeschlagen: %s", exc)

    def _event(self, event: str, device: dict) -> None:
        public = self._public(device, device["device_id"] in self._connections)
        self._hud({"type": "connect_event", "event": event, "device": public})
        self_optimize.log_event("connect_event", event=event, device_id=device["device_id"], device_name=device.get("name", ""))

    def _record(self, device: dict | None, direction: str, text: str, kind: str = "chat") -> None:
        entry = {
            "timestamp": _now_iso(),
            "device_id": device["device_id"] if device else "",
            "device_name": device.get("name", "") if device else "alle",
            "direction": direction,  # in: Gerät -> Trinity, out: Trinity -> Gerät
            "kind": kind,
            "text": text[:500],
        }
        self._feed.append(entry)
        self._hud({"type": "connect_message", **entry})
        self_optimize.log_event("connect_message", **{k: v for k, v in entry.items() if k != "timestamp"})

    def status(self) -> dict:
        """Für das Connections-Panel im HUD (inkl. Master-Token — das HUD ist
        lokal und braucht ihn für den Kopieren-Knopf)."""
        host = "localhost" if self.host in ("127.0.0.1", "0.0.0.0", "::1", "localhost") else self.host
        return {
            "enabled": self.enabled,
            "running": self.running,
            "host": self.host,
            "port": self.port,
            "url": f"http://{host}:{self.port}/connect",
            "ws_url": f"ws://{host}:{self.port}/connect/ws?token=<GERÄTE-TOKEN>",
            "lan": self.host == "0.0.0.0",
            "master_token": self.master_token,
            "devices": self.list_devices(),
            "feed": list(self._feed)[-30:],
            "rate_limit_per_minute": self.rate_limiter.per_minute,
        }

    # ------------------------------------------------------------------
    # Push an Geräte
    # ------------------------------------------------------------------
    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def _run_on_loop(self, coro) -> None:
        loop = self._loop
        if loop is None or not loop.is_running():
            coro.close()
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            loop.create_task(coro)
        else:
            asyncio.run_coroutine_threadsafe(coro, loop)

    @staticmethod
    async def _close_ws(ws) -> None:
        try:
            await ws.close(code=4001)
        except Exception:  # noqa: BLE001
            pass

    async def push(self, message: dict, device_ids: list[str] | None = None) -> dict:
        """Schickt `message` an die genannten (oder alle) Geräte. Offline-Geräte
        bekommen die Nachricht beim nächsten Verbinden (max. 100 in der Warteschlange)."""
        payload = {"timestamp": _now_iso(), **message}
        delivered, queued, unknown = [], [], []
        with self._lock:
            known = {d["device_id"]: d for d in self._load()["devices"]}
        targets = device_ids if device_ids else list(known)
        for device_id in targets:
            if device_id not in known:
                unknown.append(device_id)
                continue
            ws = self._connections.get(device_id)
            if ws is not None:
                try:
                    await ws.send_json(payload)
                    delivered.append(device_id)
                    continue
                except Exception as exc:  # noqa: BLE001 — Verbindung weg -> Warteschlange
                    logger.debug("Push an %s fehlgeschlagen: %s", device_id, exc)
                    self._connections.pop(device_id, None)
            self._outbox.setdefault(device_id, deque(maxlen=MAX_QUEUED_PER_DEVICE)).append(payload)
            queued.append(device_id)
        text = str(message.get("text") or message.get("type") or "")
        self._record(None if len(targets) != 1 else known.get(targets[0]), "out", text, kind=str(message.get("type", "push")))
        return {"delivered": delivered, "queued": queued, "unknown": unknown}

    def push_threadsafe(self, message: dict, device_ids: list[str] | None = None) -> None:
        """Für Aufrufer außerhalb des Event-Loops (z.B. ProactiveAgent-Threads)."""
        self._run_on_loop(self.push(message, device_ids))

    # ------------------------------------------------------------------
    # Nachricht Gerät -> Trinity
    # ------------------------------------------------------------------
    async def handle_device_message(self, device: dict, text: str, kind: str = "chat", data: dict | None = None) -> dict:
        text = (text or "").strip()[:MAX_TEXT_CHARS]
        self._touch(device)
        self._record(device, "in", text or json.dumps(data or {}, ensure_ascii=False)[:500], kind=kind)
        if kind != "chat" or not text:
            return {"ok": True, "reply": None}
        if self.on_message is None:
            return {"ok": False, "reply": "Trinity ist gerade nicht bereit."}
        loop = asyncio.get_running_loop()
        try:
            reply = await loop.run_in_executor(None, self.on_message, self._public(device, True), text)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Connect-Nachricht von %s fehlgeschlagen: %s", device.get("name"), exc)
            reply = "Dabei ist etwas schiefgegangen."
        reply = str(reply or "")
        self._record(device, "out", reply, kind="reply")
        return {"ok": True, "reply": reply}

    # ------------------------------------------------------------------
    # FastAPI-App
    # ------------------------------------------------------------------
    def create_app(self) -> FastAPI:
        service = self
        app = FastAPI(title="Trinity Connect", docs_url=None, redoc_url=None, openapi_url=None)

        def token_of(request: Request) -> str | None:
            header = request.headers.get("Authorization", "")
            if header.startswith("Bearer "):
                return header[len("Bearer "):].strip()
            return request.headers.get("X-Trinity-Token") or None

        def client_key(request: Request) -> str:
            return f"ip:{request.client.host if request.client else 'unknown'}"

        def limited(key: str) -> JSONResponse | None:
            if service.rate_limiter.allow(key):
                return None
            return JSONResponse(
                {"detail": "Zu viele Anfragen — maximal "
                           f"{service.rate_limiter.per_minute} pro Minute."},
                status_code=429, headers={"Retry-After": str(service.rate_limiter.retry_after(key))},
            )

        def require_master(request: Request) -> JSONResponse | None:
            token = token_of(request)
            if service.is_master(token):
                return limited("master")
            blocked = limited(client_key(request))
            if blocked is not None:
                return blocked
            return JSONResponse({"detail": "Master-Token fehlt oder ist falsch."}, status_code=401)

        def require_device(request: Request) -> tuple[dict | None, JSONResponse | None]:
            device = service.device_for_token(token_of(request))
            if device is None:
                blocked = limited(client_key(request))
                return None, blocked or JSONResponse({"detail": "Geräte-Token fehlt oder ist ungültig."}, status_code=401)
            return device, limited(f"device:{device['device_id']}")

        @app.get("/connect/health")
        async def health():
            return {"ok": True, "service": "trinity-connect", "devices_online": len(service._connections)}

        @app.post("/connect/register")
        async def register(payload: RegisterPayload, request: Request):
            denied = require_master(request)
            if denied is not None:
                return denied
            result = service.register_device(payload.name, payload.type, payload.capabilities)
            host = request.url.hostname or "localhost"
            result["ws_url"] = f"ws://{host}:{service.port}/connect/ws?token={result['token']}"
            return result

        @app.get("/connect/devices")
        async def devices(request: Request):
            denied = require_master(request)
            if denied is not None:
                return denied
            return {"devices": service.list_devices()}

        @app.delete("/connect/devices/{device_id}")
        async def delete_device(device_id: str, request: Request):
            denied = require_master(request)
            if denied is not None:
                return denied
            if not service.remove_device(device_id):
                raise HTTPException(status_code=404, detail="Gerät nicht gefunden.")
            return {"ok": True, "device_id": device_id}

        @app.post("/connect/message")
        async def message(payload: MessagePayload, request: Request):
            device, denied = require_device(request)
            if denied is not None:
                return denied
            return await service.handle_device_message(device, payload.text, payload.kind, payload.data)

        @app.post("/connect/broadcast")
        async def broadcast(payload: BroadcastPayload, request: Request):
            denied = require_master(request)
            if denied is not None:
                return denied
            message = {"type": payload.type or "notification", "text": payload.text}
            if payload.data:
                message["data"] = payload.data
            return await service.push(message, payload.device_ids)

        @app.websocket("/connect/ws")
        async def device_ws(websocket: WebSocket):
            origin = websocket.headers.get("origin")
            if origin and origin.startswith(("http://", "https://")) and origin not in service.allowed_origins:
                await websocket.close(code=4003)
                return
            token = websocket.query_params.get("token")
            device = service.device_for_token(token)
            if device is None:
                await websocket.close(code=4001)
                return
            device_id = device["device_id"]
            await websocket.accept()
            previous = service._connections.get(device_id)
            service._connections[device_id] = websocket
            if previous is not None and previous is not websocket:
                await service._close_ws(previous)
            service._touch(device)
            service._event("connected", device)
            if service.link_manager is not None:
                from backend.services.link_manager import LinkSession
                actor_id = f"device:{device_id}"
                service.link_manager.register_session(LinkSession(
                    actor_id=actor_id,
                    peer_id=device_id,
                    kind="device",
                    name=str(device.get("name") or device_id),
                    trust_tier="paired",
                    requests=list(device.get("capabilities") or []),
                    approved_scopes=list(device.get("capabilities") or []),
                    online=True,
                    transport="ws",
                ))
            await websocket.send_json({"type": "welcome", "device_id": device_id, "name": device.get("name", "")})
            queued = service._outbox.pop(device_id, None)
            while queued:
                await websocket.send_json(queued.popleft())
            try:
                while True:
                    raw = await websocket.receive_text()
                    if not service.rate_limiter.allow(f"device:{device_id}"):
                        await websocket.send_json({"type": "error", "detail": "rate_limit"})
                        continue
                    try:
                        data = json.loads(raw)
                    except json.JSONDecodeError:
                        await websocket.send_json({"type": "error", "detail": "invalid_json"})
                        continue
                    if not isinstance(data, dict):
                        continue
                    msg_type = data.get("type")
                    if msg_type == "ping":
                        await websocket.send_json({"type": "pong"})
                    elif msg_type in ("message", "event"):
                        request_id = data.get("id")
                        kind = "chat" if msg_type == "message" else "event"
                        result = await service.handle_device_message(
                            device, str(data.get("text", ""))[:MAX_TEXT_CHARS], kind,
                            data.get("data") if isinstance(data.get("data"), dict) else None,
                        )
                        if kind == "chat":
                            await websocket.send_json({"type": "reply", "id": request_id, "text": result.get("reply") or ""})
                    else:
                        await websocket.send_json({"type": "error", "detail": "unknown_type"})
            except WebSocketDisconnect:
                pass
            except Exception as exc:  # noqa: BLE001 — Regel 4: ein Gerät darf nie den Server kippen
                logger.debug("Connect-WebSocket %s beendet: %s", device_id, exc)
            finally:
                if service.link_manager is not None:
                    service.link_manager.unregister_session(f"device:{device_id}")
                if service._connections.get(device_id) is websocket:
                    service._connections.pop(device_id, None)
                    current = service.device_for_token(token)
                    if current is not None:
                        service._event("disconnected", current)

        @app.get("/link/capabilities")
        async def link_capabilities():
            if service.link_manager is None:
                return {"ucp": "1.0", "capabilities": []}
            return {
                "ucp": "1.0",
                "peer": service.link_manager.local_peer.to_dict(),
                "capabilities": [c.to_dict() for c in service.link_manager.local_capabilities()],
            }

        @app.post("/link/pair")
        async def link_pair(payload: LinkPairPayload, request: Request):
            denied = require_master(request)
            if denied is not None:
                return denied
            kind = payload.kind if payload.kind in ("device", "instance") else "instance"
            trust = payload.trust_tier if payload.trust_tier in ("untrusted", "paired", "own_instance") else "paired"
            reg = service.register_device(payload.name, kind, payload.capabilities)
            peer_id = reg["device_id"]
            actor_id = f"{kind}:{peer_id}"
            if service.link_manager is not None:
                service.link_manager.set_peer_grant(actor_id, trust_tier=trust, scopes=list(payload.capabilities))
            host = request.url.hostname or "localhost"
            return {
                "ucp": "1.0",
                "peer_id": peer_id,
                "actor_id": actor_id,
                "name": reg["name"],
                "kind": kind,
                "trust_tier": trust,
                "token": reg["token"],
                "ws_url": f"ws://{host}:{service.port}/link/ws",
            }

        @app.websocket("/link/ws")
        async def link_ws(websocket: WebSocket):
            origin = websocket.headers.get("origin")
            if origin and origin.startswith(("http://", "https://")) and origin not in service.allowed_origins:
                await websocket.close(code=4003)
                return
            if service.link_manager is None:
                await websocket.close(code=4002)
                return
            token = websocket.query_params.get("token")
            device = service.device_for_token(token)
            if device is None:
                await websocket.close(code=4001)
                return
            from backend.services.link_protocol import ProtocolError, make_envelope, parse_envelope, serialize_envelope
            peer_id = device["device_id"]
            kind = device.get("type") if device.get("type") in ("device", "instance") else "device"
            actor_id = f"{kind}:{peer_id}"
            await websocket.accept()
            try:
                raw_hello = await asyncio.wait_for(websocket.receive_text(), timeout=10)
                hello_env = parse_envelope(raw_hello)

                async def _send_env(env):
                    await websocket.send_text(serialize_envelope(env))

                def _close_ws():
                    service._run_on_loop(service._close_ws(websocket))

                _sess, welcome = service.link_manager.negotiate_hello(
                    hello_env,
                    authenticated_kind=kind,
                    authenticated_id=peer_id,
                    default_trust="paired",
                    transport="ws",
                    send_fn=_send_env,
                    close_fn=_close_ws,
                )
                service._touch(device)
                await websocket.send_text(serialize_envelope(welcome))
                while True:
                    raw = await websocket.receive_text()
                    reply = await service.link_manager.handle_incoming(actor_id, raw)
                    if reply is not None:
                        await websocket.send_text(serialize_envelope(reply))
            except WebSocketDisconnect:
                pass
            except (ProtocolError, asyncio.TimeoutError) as exc:
                try:
                    err = make_envelope("error", "link.handshake", {"ok": False, "error": str(exc)}, origin="instance:local", trust="untrusted")
                    await websocket.send_text(serialize_envelope(err))
                except Exception:  # noqa: BLE001
                    pass
                await service._close_ws(websocket)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Link-WebSocket %s beendet: %s", actor_id, exc)
            finally:
                service.link_manager.unregister_session(actor_id)

        return app
