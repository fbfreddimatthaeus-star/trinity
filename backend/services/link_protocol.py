"""Trinity Universal Connection Protocol (UCP v1.0) — Schema & Validation.

Pure Python standard library implementation so it can be used both in the core
backend and in lightweight/isolated transports.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

UCP_VERSION = "1.0"
MAX_ENVELOPE_BYTES = 65_536
MAX_ID_CHARS = 96
MAX_OP_CHARS = 64

PEER_KINDS = ("module", "device", "instance")
TRUST_TIERS = ("untrusted", "paired", "own_instance")
ENVELOPE_KINDS = ("hello", "welcome", "req", "res", "event", "stream", "ping", "pong", "error")

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_PEER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_OP_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


class ProtocolError(ValueError):
    """Raised when an envelope or handshake payload violates UCP v1.0."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _check_text(value: Any, name: str, max_len: int, pattern: re.Pattern | None = None) -> str:
    if not isinstance(value, str) or not value or len(value) > max_len:
        raise ProtocolError(f"'{name}' must be a non-empty string up to {max_len} chars.")
    if _CTRL_RE.search(value):
        raise ProtocolError(f"'{name}' contains control characters.")
    if pattern is not None and not pattern.match(value):
        raise ProtocolError(f"'{name}' has invalid format: {value!r}")
    return value


@dataclass(frozen=True)
class CapabilitySpec:
    name: str
    description: str = ""
    level: str = "tool_run"
    args_schema: dict[str, Any] = field(default_factory=dict)
    direction: str = "provide"

    def __post_init__(self) -> None:
        _check_text(self.name, "capability.name", MAX_OP_CHARS, _OP_RE)
        if not isinstance(self.description, str) or len(self.description) > 300:
            raise ProtocolError("capability.description must be a string up to 300 chars.")
        if self.direction not in ("provide", "request"):
            raise ProtocolError(f"Invalid capability direction: {self.direction!r}")
        if not isinstance(self.args_schema, dict):
            raise ProtocolError("capability.args_schema must be a dict.")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> CapabilitySpec:
        if isinstance(data, str):
            return cls(name=data)
        if not isinstance(data, dict):
            raise ProtocolError("CapabilitySpec must be a dict or string.")
        return cls(
            name=data.get("name", ""),
            description=str(data.get("description", "") or ""),
            level=str(data.get("level", "tool_run") or "tool_run"),
            args_schema=dict(data.get("args_schema") or {}),
            direction=str(data.get("direction", "provide") or "provide"),
        )


@dataclass(frozen=True)
class PeerIdentity:
    id: str
    kind: str
    name: str
    version: str = "1.0"

    def __post_init__(self) -> None:
        _check_text(self.id, "peer.id", 64, _PEER_ID_RE)
        if self.kind not in PEER_KINDS:
            raise ProtocolError(f"Invalid peer.kind: {self.kind!r}")
        _check_text(self.name, "peer.name", 120)
        _check_text(self.version, "peer.version", 32)

    @property
    def actor_id(self) -> str:
        return f"{self.kind}:{self.id}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "name": self.name,
            "version": self.version,
            "actor_id": self.actor_id,
        }

    @classmethod
    def from_dict(cls, data: Any) -> PeerIdentity:
        if not isinstance(data, dict):
            raise ProtocolError("peer must be a dict.")
        return cls(
            id=data.get("id", ""),
            kind=data.get("kind", ""),
            name=data.get("name", ""),
            version=str(data.get("version", "1.0") or "1.0"),
        )


@dataclass(frozen=True)
class LinkEnvelope:
    ucp: str
    id: str
    kind: str
    op: str
    payload: dict[str, Any]
    meta: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ucp": self.ucp,
            "id": self.id,
            "kind": self.kind,
            "op": self.op,
            "payload": self.payload,
            "meta": self.meta,
        }


def make_envelope(
    kind: str,
    op: str,
    payload: dict[str, Any] | None = None,
    *,
    id: str | None = None,
    origin: str = "",
    trust: str = "untrusted",
) -> LinkEnvelope:
    if kind not in ENVELOPE_KINDS:
        raise ProtocolError(f"Unknown envelope kind: {kind!r}")
    _check_text(op, "op", MAX_OP_CHARS, _OP_RE)
    env_id = id or uuid.uuid4().hex
    _check_text(env_id, "id", MAX_ID_CHARS)
    if trust not in TRUST_TIERS:
        raise ProtocolError(f"Unknown trust tier: {trust!r}")
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise ProtocolError("payload must be a dict.")
    meta = {
        "ts": _now_iso(),
        "origin": str(origin or ""),
        "trust": trust,
    }
    return LinkEnvelope(ucp=UCP_VERSION, id=env_id, kind=kind, op=op, payload=payload, meta=meta)


def serialize_envelope(env: LinkEnvelope) -> str:
    raw = json.dumps(env.to_dict(), ensure_ascii=False, separators=(",", ":"))
    if len(raw.encode("utf-8")) > MAX_ENVELOPE_BYTES:
        raise ProtocolError(f"Envelope exceeds {MAX_ENVELOPE_BYTES} bytes.")
    return raw


def parse_envelope(raw: str | bytes | dict[str, Any]) -> LinkEnvelope:
    if isinstance(raw, bytes):
        if len(raw) > MAX_ENVELOPE_BYTES:
            raise ProtocolError(f"Envelope exceeds {MAX_ENVELOPE_BYTES} bytes.")
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ProtocolError("Invalid UTF-8 in envelope.") from exc
    if isinstance(raw, str):
        if len(raw.encode("utf-8")) > MAX_ENVELOPE_BYTES:
            raise ProtocolError(f"Envelope exceeds {MAX_ENVELOPE_BYTES} bytes.")
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError) as exc:
            raise ProtocolError("Invalid JSON in envelope.") from exc
    elif isinstance(raw, dict):
        data = raw
        encoded = json.dumps(data, ensure_ascii=False).encode("utf-8")
        if len(encoded) > MAX_ENVELOPE_BYTES:
            raise ProtocolError(f"Envelope exceeds {MAX_ENVELOPE_BYTES} bytes.")
    else:
        raise ProtocolError("Envelope must be str, bytes, or dict.")

    if not isinstance(data, dict):
        raise ProtocolError("Envelope root must be a JSON object.")

    ucp = data.get("ucp")
    if ucp != UCP_VERSION:
        raise ProtocolError(f"Unsupported UCP version: {ucp!r}")

    kind = data.get("kind")
    if kind not in ENVELOPE_KINDS:
        raise ProtocolError(f"Unknown envelope kind: {kind!r}")

    env_id = _check_text(data.get("id"), "id", MAX_ID_CHARS)
    op = _check_text(data.get("op"), "op", MAX_OP_CHARS, _OP_RE)

    payload = data.get("payload", {})
    if not isinstance(payload, dict):
        raise ProtocolError("payload must be a dict.")

    meta = data.get("meta", {})
    if not isinstance(meta, dict):
        raise ProtocolError("meta must be a dict.")
    trust = meta.get("trust", "untrusted")
    if trust not in TRUST_TIERS:
        trust = "untrusted"
    clean_meta = {
        "ts": str(meta.get("ts") or _now_iso()),
        "origin": str(meta.get("origin") or ""),
        "trust": trust,
    }
    return LinkEnvelope(ucp=UCP_VERSION, id=env_id, kind=kind, op=op, payload=payload, meta=clean_meta)


def make_hello(
    peer: PeerIdentity,
    provides: list[CapabilitySpec] | None = None,
    requests: list[str] | None = None,
    *,
    auth: dict[str, Any] | None = None,
    origin: str = "",
) -> LinkEnvelope:
    caps = [c.to_dict() if isinstance(c, CapabilitySpec) else CapabilitySpec.from_dict(c).to_dict() for c in (provides or [])]
    reqs = [_check_text(r, "request", MAX_OP_CHARS, _OP_RE) for r in (requests or [])]
    payload: dict[str, Any] = {
        "peer": peer.to_dict(),
        "provides": caps,
        "requests": reqs,
    }
    if auth is not None:
        if not isinstance(auth, dict):
            raise ProtocolError("auth must be a dict.")
        payload["auth"] = auth
    return make_envelope("hello", "link.hello", payload, origin=origin or peer.actor_id, trust="untrusted")


def parse_hello(payload: dict[str, Any]) -> tuple[PeerIdentity, list[CapabilitySpec], list[str], dict[str, Any]]:
    if not isinstance(payload, dict):
        raise ProtocolError("hello payload must be a dict.")
    peer = PeerIdentity.from_dict(payload.get("peer"))
    raw_provides = payload.get("provides", [])
    if not isinstance(raw_provides, list) or len(raw_provides) > 100:
        raise ProtocolError("provides must be a list (max 100).")
    provides = [CapabilitySpec.from_dict(item) for item in raw_provides]
    raw_requests = payload.get("requests", [])
    if not isinstance(raw_requests, list) or len(raw_requests) > 100:
        raise ProtocolError("requests must be a list (max 100).")
    requests = [_check_text(r, "request", MAX_OP_CHARS, _OP_RE) for r in raw_requests]
    auth = payload.get("auth", {})
    if not isinstance(auth, dict):
        raise ProtocolError("auth must be a dict.")
    return peer, provides, requests, auth


def make_welcome(
    peer: PeerIdentity,
    provides: list[CapabilitySpec] | None,
    granted_scopes: list[str],
    trust_tier: str,
    *,
    id: str | None = None,
) -> LinkEnvelope:
    if trust_tier not in TRUST_TIERS:
        raise ProtocolError(f"Invalid trust_tier: {trust_tier!r}")
    caps = [c.to_dict() if isinstance(c, CapabilitySpec) else CapabilitySpec.from_dict(c).to_dict() for c in (provides or [])]
    scopes = [_check_text(s, "scope", MAX_OP_CHARS, _OP_RE) for s in granted_scopes]
    payload = {
        "peer": peer.to_dict(),
        "provides": caps,
        "granted_scopes": scopes,
        "trust_tier": trust_tier,
    }
    return make_envelope("welcome", "link.welcome", payload, id=id, origin=peer.actor_id, trust=trust_tier)
