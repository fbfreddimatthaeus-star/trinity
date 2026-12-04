"""Trinity Link Manager — Central UCP v1.0 Session Registry, Router & Grant Store."""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from backend.services import data_gate
from backend.services import policy_engine as pe
from backend.services.link_protocol import (
    TRUST_TIERS,
    CapabilitySpec,
    LinkEnvelope,
    PeerIdentity,
    ProtocolError,
    make_envelope,
    make_welcome,
    parse_envelope,
    parse_hello,
)
from backend.services.tool_broker import ToolBroker

logger = logging.getLogger("trinity.link")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
GRANTS_PATH = PROJECT_ROOT / "config" / "link_grants.json"
MAX_TEXT_CHARS = 4000


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class _RateLimiter:
    def __init__(self, per_minute: int):
        self.per_minute = max(1, int(per_minute))
        self._hits: dict[str, deque[float]] = {}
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


@dataclass
class LinkSession:
    actor_id: str
    peer_id: str
    kind: str
    name: str
    version: str = "1.0"
    trust_tier: str = "untrusted"
    provides: list[dict[str, Any]] = field(default_factory=list)
    requests: list[str] = field(default_factory=list)
    approved_scopes: list[str] = field(default_factory=list)
    online: bool = True
    connected_at: str = field(default_factory=_now_iso)
    last_seen: str = field(default_factory=_now_iso)
    transport: str = "ws"
    send_fn: Callable[[LinkEnvelope], Any] | None = None
    close_fn: Callable[[], Any] | None = None

    def to_status_dict(self) -> dict[str, Any]:
        return {
            "actor_id": self.actor_id,
            "peer_id": self.peer_id,
            "kind": self.kind,
            "name": self.name,
            "version": self.version,
            "trust_tier": self.trust_tier,
            "provides": list(self.provides),
            "requests": list(self.requests),
            "approved_scopes": list(self.approved_scopes),
            "online": self.online,
            "connected_at": self.connected_at,
            "last_seen": self.last_seen,
            "transport": self.transport,
        }


class LinkManager:
    def __init__(
        self,
        settings: dict,
        *,
        local_peer: PeerIdentity | None = None,
        tool_broker: ToolBroker | None = None,
        on_chat: Callable[[dict, str], Any] | None = None,
        on_memory_sync: Callable[[str, dict], Any] | None = None,
        on_event: Callable[[str, dict], Any] | None = None,
        grants_path: Path | None = None,
        rate_limit_per_minute: int = 100,
    ):
        self.settings = settings
        self.local_peer = local_peer or PeerIdentity(id="local", kind="instance", name="Trinity", version="1.0")
        self.tool_broker = tool_broker
        self.on_chat = on_chat
        self.on_memory_sync = on_memory_sync
        self.on_event = on_event
        self.grants_path = Path(grants_path) if grants_path else GRANTS_PATH
        self._rate_limiter = _RateLimiter(rate_limit_per_minute)
        self._lock = threading.RLock()
        self._sessions: dict[str, LinkSession] = {}
        self._pending: dict[str, asyncio.Future] = {}
        self._grants: dict[str, dict[str, Any]] | None = None
        self._halted = False

    # ------------------------------------------------------------------
    # Kill-switch
    # ------------------------------------------------------------------
    @property
    def halted(self) -> bool:
        with self._lock:
            return self._halted

    def halt_all(self) -> int:
        with self._lock:
            self._halted = True
            sessions = list(self._sessions.values())
            self._sessions.clear()
            pending = list(self._pending.values())
            self._pending.clear()
        for fut in pending:
            if not fut.done():
                fut.set_result({"ok": False, "error": "Halted (emergency stop).", "rule": "link.halted"})
        closed = 0
        for sess in sessions:
            sess.online = False
            if sess.close_fn is not None:
                try:
                    res = sess.close_fn()
                    if inspect.isawaitable(res):
                        try:
                            loop = asyncio.get_running_loop()
                            loop.create_task(res)
                        except RuntimeError:
                            pass
                    closed += 1
                except Exception:  # noqa: BLE001
                    logger.warning("Failed closing session %s on halt", sess.actor_id)
        return closed

    def resume(self) -> None:
        with self._lock:
            self._halted = False

    # ------------------------------------------------------------------
    # Grants Persistence (config/link_grants.json)
    # ------------------------------------------------------------------
    def _load_grants(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            if self._grants is not None:
                return self._grants
            loaded: dict[str, dict[str, Any]] = {}
            if self.grants_path.exists():
                try:
                    raw = json.loads(self.grants_path.read_text(encoding="utf-8-sig"))
                    if isinstance(raw, dict) and isinstance(raw.get("peers"), dict):
                        loaded = {str(k): dict(v) for k, v in raw["peers"].items() if isinstance(v, dict)}
                except (OSError, json.JSONDecodeError) as exc:
                    logger.warning("link_grants.json unreadable (%s) — using empty grants", exc)
            self._grants = loaded
            return self._grants

    def _save_grants(self) -> bool:
        with self._lock:
            grants = self._load_grants()
            payload = {"peers": grants, "updated_at": _now_iso()}
            tmp = self.grants_path.with_name(f"{self.grants_path.name}.{os.getpid()}.tmp")
            try:
                self.grants_path.parent.mkdir(parents=True, exist_ok=True)
                tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                os.replace(tmp, self.grants_path)
                return True
            except OSError as exc:
                logger.error("Failed writing link_grants.json: %s", exc)
                try:
                    tmp.unlink()
                except OSError:
                    pass
                return False

    def get_peer_grant(self, actor_id: str) -> dict[str, Any]:
        grants = self._load_grants()
        entry = grants.get(actor_id)
        if not isinstance(entry, dict):
            return {"trust_tier": "untrusted", "scopes": []}
        tier = entry.get("trust_tier", "untrusted")
        if tier not in TRUST_TIERS:
            tier = "untrusted"
        scopes = [str(s) for s in (entry.get("scopes") or []) if isinstance(s, str)]
        return {"trust_tier": tier, "scopes": scopes}

    def set_peer_grant(
        self,
        actor_id: str,
        *,
        trust_tier: str | None = None,
        scopes: list[str] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            grants = self._load_grants()
            current = dict(grants.get(actor_id) or {"trust_tier": "untrusted", "scopes": []})
            if trust_tier is not None:
                if trust_tier not in TRUST_TIERS:
                    raise ValueError(f"Invalid trust_tier: {trust_tier}")
                current["trust_tier"] = trust_tier
            if scopes is not None:
                current["scopes"] = sorted({str(s).strip() for s in scopes if str(s).strip()})
            current["updated_at"] = _now_iso()
            grants[actor_id] = current
            self._save_grants()
            sess = self._sessions.get(actor_id)
            if sess is not None:
                sess.trust_tier = current["trust_tier"]
                sess.approved_scopes = list(current["scopes"])
            return dict(current)

    def grant_lookup(self, actor_id: str) -> list[dict[str, str]] | None:
        """ToolBroker-compatible grant lookup for link actors."""
        grant = self.get_peer_grant(actor_id)
        scopes = grant.get("scopes") or []
        if not scopes:
            return None
        out = []
        for s in scopes:
            if s == "notifications":
                out.append({"name": "notify.user"})
            elif s == "notify.user":
                out.append({"name": "notify.user"})
            elif s.startswith("fs.read:"):
                out.append({"name": "fs.read", "scope": s.split(":", 1)[1]})
            else:
                out.append({"name": s})
        return out

    # ------------------------------------------------------------------
    # Capabilities & Session Registry
    # ------------------------------------------------------------------
    def local_capabilities(self) -> list[CapabilitySpec]:
        caps = [
            CapabilitySpec(name="chat.send", description="Send a chat message to Trinity", level="task_write"),
            CapabilitySpec(name="cap.list", description="List offered capabilities", level="read"),
            CapabilitySpec(name="notify", description="Deliver user notification", level="task_write"),
        ]
        if self.tool_broker is not None:
            caps.append(CapabilitySpec(name="tool.call", description="Invoke brokered tools", level="tool_run"))
        if self.on_memory_sync is not None:
            caps.append(CapabilitySpec(name="memory.sync", description="Sync filtered memory (own_instance)", level="read"))
        return caps

    def register_session(self, session: LinkSession) -> None:
        with self._lock:
            self._sessions[session.actor_id] = session

    def unregister_session(self, actor_id: str) -> bool:
        with self._lock:
            sess = self._sessions.pop(actor_id, None)
            if sess is not None:
                sess.online = False
                return True
            return False

    def get_session(self, actor_id: str) -> LinkSession | None:
        with self._lock:
            return self._sessions.get(actor_id)

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._lock:
            return [s.to_status_dict() for s in self._sessions.values()]

    def negotiate_hello(
        self,
        hello_env: LinkEnvelope,
        *,
        authenticated_kind: str,
        authenticated_id: str,
        default_trust: str = "untrusted",
        transport: str = "ws",
        send_fn: Callable[[LinkEnvelope], Any] | None = None,
        close_fn: Callable[[], Any] | None = None,
    ) -> tuple[LinkSession, LinkEnvelope]:
        if self.halted:
            raise ProtocolError("LinkManager is halted.")
        if hello_env.kind != "hello":
            raise ProtocolError("Expected 'hello' envelope.")
        peer, provides, requests, _auth = parse_hello(hello_env.payload)
        actor_id = f"{authenticated_kind}:{authenticated_id}"
        stored = self.get_peer_grant(actor_id)
        trust_tier = stored["trust_tier"] if stored["trust_tier"] != "untrusted" else default_trust
        if trust_tier not in TRUST_TIERS:
            trust_tier = "untrusted"
        approved = [r for r in requests if r in stored["scopes"]]

        session = LinkSession(
            actor_id=actor_id,
            peer_id=authenticated_id,
            kind=authenticated_kind,
            name=peer.name,
            version=peer.version,
            trust_tier=trust_tier,
            provides=[p.to_dict() for p in provides],
            requests=list(requests),
            approved_scopes=approved,
            online=True,
            transport=transport,
            send_fn=send_fn,
            close_fn=close_fn,
        )
        self.register_session(session)
        welcome = make_welcome(
            self.local_peer,
            self.local_capabilities(),
            approved,
            trust_tier,
            id=hello_env.id,
        )
        return session, welcome

    # ------------------------------------------------------------------
    # Message Routing
    # ------------------------------------------------------------------
    def _effective_trust(self, session: LinkSession) -> str:
        return session.trust_tier if session.trust_tier == "own_instance" else "untrusted"

    async def _maybe_await(self, fn: Callable, *args: Any, **kwargs: Any) -> Any:
        res = fn(*args, **kwargs)
        if inspect.isawaitable(res):
            return await res
        return res

    async def handle_incoming(self, actor_id: str, raw_or_env: str | bytes | dict | LinkEnvelope) -> LinkEnvelope | None:
        if self.halted:
            return make_envelope("error", "link.halted", {"ok": False, "error": "Not-Aus ist aktiv.", "rule": "link.halted"}, origin=self.local_peer.actor_id, trust="untrusted")

        sess = self.get_session(actor_id)
        if sess is None:
            return make_envelope("error", "link.unknown_peer", {"ok": False, "error": "Unknown session."}, origin=self.local_peer.actor_id, trust="untrusted")

        if not self._rate_limiter.allow(actor_id):
            return make_envelope("error", "link.rate_limit", {"ok": False, "error": "Rate limit exceeded."}, origin=self.local_peer.actor_id, trust="untrusted")

        try:
            env = raw_or_env if isinstance(raw_or_env, LinkEnvelope) else parse_envelope(raw_or_env)
        except ProtocolError as exc:
            return make_envelope("error", "link.protocol_error", {"ok": False, "error": str(exc)}, origin=self.local_peer.actor_id, trust="untrusted")

        sess.last_seen = _now_iso()

        if env.kind in ("res", "error"):
            with self._lock:
                fut = self._pending.pop(env.id, None)
            if fut is not None and not fut.done():
                payload = dict(env.payload)
                payload.setdefault("ok", env.kind == "res" and payload.get("ok", True))
                payload["vertrauen"] = self._effective_trust(sess)
                payload["herkunft"] = actor_id
                fut.set_result(payload)
            return None

        if env.kind == "ping":
            return make_envelope("pong", env.op, {"ok": True}, id=env.id, origin=self.local_peer.actor_id, trust=sess.trust_tier)

        if env.kind == "event":
            if self.on_event is not None:
                data = dict(env.payload)
                data["vertrauen"] = self._effective_trust(sess)
                data["herkunft"] = actor_id
                await self._maybe_await(self.on_event, actor_id, data)
            return None

        if env.kind != "req":
            return make_envelope("error", env.op, {"ok": False, "error": f"Unsupported envelope kind: {env.kind}"}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")

        return await self._handle_request(sess, env)

    async def _handle_request(self, sess: LinkSession, env: LinkEnvelope) -> LinkEnvelope:
        op = env.op
        if op == "cap.list":
            return make_envelope(
                "res", op,
                {"ok": True, "provides": [c.to_dict() for c in self.local_capabilities()]},
                id=env.id, origin=self.local_peer.actor_id, trust=sess.trust_tier,
            )

        if op == "tool.call":
            if "tools" not in sess.approved_scopes and "tool.call" not in sess.approved_scopes:
                pe.decide(pe.PolicyRequest("personal", sess.actor_id, "tool_run", "cap.invoke", resource=str(env.payload.get("tool", ""))),
                          checks=[lambda _r: (pe.DENY, "Scope 'tools' not approved.", "link.no_scope")])
                return make_envelope("res", op, {"ok": False, "error": "Scope 'tools' not approved.", "rule": "link.no_scope"}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")
            if self.tool_broker is None:
                return make_envelope("res", op, {"ok": False, "error": "No ToolBroker configured.", "rule": "link.no_broker"}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")
            tool_name = env.payload.get("tool")
            args = env.payload.get("args")
            result = self.tool_broker.call(sess.actor_id, tool_name, args)
            return make_envelope("res", op, result, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")

        if op == "chat.send":
            if "chat" not in sess.approved_scopes and "chat.send" not in sess.approved_scopes:
                pe.decide(pe.PolicyRequest("personal", sess.actor_id, "task_write", "chat.send", resource="chat"),
                          checks=[lambda _r: (pe.DENY, "Scope 'chat' not approved.", "link.no_scope")])
                return make_envelope("res", op, {"ok": False, "error": "Scope 'chat' not approved.", "rule": "link.no_scope"}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")
            decision = pe.decide(pe.PolicyRequest("personal", sess.actor_id, "task_write", "chat.send", resource="chat"))
            if not decision.allowed:
                return make_envelope("res", op, {"ok": False, "error": decision.reason, "rule": decision.rule_id}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")
            text = str(env.payload.get("text") or "")[:MAX_TEXT_CHARS]
            if not text.strip():
                return make_envelope("res", op, {"ok": False, "error": "Empty text."}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")
            if self.on_chat is None:
                return make_envelope("res", op, {"ok": False, "error": "Chat handler not configured."}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")
            reply = await self._maybe_await(self.on_chat, {"device_id": sess.peer_id, "actor_id": sess.actor_id, "name": sess.name, "trust_tier": sess.trust_tier}, text)
            return make_envelope("res", op, {"ok": True, "reply": str(reply or "")}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")

        if op == "memory.sync":
            if sess.trust_tier != "own_instance" or "memory.sync" not in sess.approved_scopes:
                pe.decide(pe.PolicyRequest("personal", sess.actor_id, "read", "memory.sync", resource="memory"),
                          checks=[lambda _r: (pe.DENY, "memory.sync requires own_instance trust and approved scope.", "link.own_instance_only")])
                return make_envelope("res", op, {"ok": False, "error": "memory.sync requires own_instance trust and approved scope.", "rule": "link.own_instance_only"}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")
            decision = pe.decide(pe.PolicyRequest("personal", sess.actor_id, "read", "memory.sync", resource="memory"))
            if not decision.allowed:
                return make_envelope("res", op, {"ok": False, "error": decision.reason, "rule": decision.rule_id}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")
            if self.on_memory_sync is None:
                return make_envelope("res", op, {"ok": False, "error": "memory.sync handler not configured."}, id=env.id, origin=self.local_peer.actor_id, trust="own_instance")
            raw_sync = await self._maybe_await(self.on_memory_sync, sess.actor_id, env.payload)
            if isinstance(raw_sync, str):
                raw_sync = data_gate.sanitize_text(raw_sync) if hasattr(data_gate, "sanitize_text") else raw_sync
            return make_envelope("res", op, {"ok": True, "data": raw_sync}, id=env.id, origin=self.local_peer.actor_id, trust="own_instance")

        if op == "notify":
            if "notifications" not in sess.approved_scopes and "notify.user" not in sess.approved_scopes:
                pe.decide(pe.PolicyRequest("personal", sess.actor_id, "task_write", "notify.user", resource="notify"),
                          checks=[lambda _r: (pe.DENY, "Scope 'notifications' not approved.", "link.no_scope")])
                return make_envelope("res", op, {"ok": False, "error": "Scope 'notifications' not approved.", "rule": "link.no_scope"}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")
            if self.tool_broker is not None:
                res = self.tool_broker.call(sess.actor_id, "notify.user", {"text": str(env.payload.get("text") or "")})
                return make_envelope("res", op, res, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")
            decision = pe.decide(pe.PolicyRequest("personal", sess.actor_id, "task_write", "notify.user", resource="notify"))
            if not decision.allowed:
                return make_envelope("res", op, {"ok": False, "error": decision.reason, "rule": decision.rule_id}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")
            return make_envelope("res", op, {"ok": True}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")

        pe.decide(pe.PolicyRequest("personal", sess.actor_id, "tool_run", op, resource=op))
        return make_envelope("error", op, {"ok": False, "error": f"Unknown operation: {op}", "rule": "link.unknown_op"}, id=env.id, origin=self.local_peer.actor_id, trust="untrusted")

    async def call_peer(self, actor_id: str, op: str, payload: dict[str, Any] | None = None, *, timeout: float = 30.0) -> dict[str, Any]:
        if self.halted:
            return {"ok": False, "error": "Halted (emergency stop).", "rule": "link.halted", "vertrauen": "untrusted", "herkunft": actor_id}
        sess = self.get_session(actor_id)
        if sess is None or not sess.online or sess.send_fn is None:
            return {"ok": False, "error": "Peer not connected.", "rule": "link.offline", "vertrauen": "untrusted", "herkunft": actor_id}

        req_id = uuid.uuid4().hex
        env = make_envelope("req", op, payload or {}, id=req_id, origin=self.local_peer.actor_id, trust=sess.trust_tier)
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        with self._lock:
            self._pending[req_id] = fut
        try:
            await self._maybe_await(sess.send_fn, env)
            return await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError:
            return {"ok": False, "error": "Peer call timed out.", "rule": "link.timeout", "vertrauen": self._effective_trust(sess), "herkunft": actor_id}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"Peer call failed: {exc}", "rule": "link.send_error", "vertrauen": self._effective_trust(sess), "herkunft": actor_id}
        finally:
            with self._lock:
                self._pending.pop(req_id, None)

    def status(self) -> dict[str, Any]:
        sessions = self.list_sessions()
        grants = self._load_grants()
        return {
            "halted": self.halted,
            "local_peer": self.local_peer.to_dict(),
            "capabilities": [c.to_dict() for c in self.local_capabilities()],
            "peers": sessions,
            "modules": [s for s in sessions if s["kind"] == "module"],
            "devices": [s for s in sessions if s["kind"] == "device"],
            "instances": [s for s in sessions if s["kind"] == "instance"],
            "grants": grants,
        }
