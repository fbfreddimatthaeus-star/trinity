"""Client für das Trinity Dock Protocol v1.0 (Andockmechanik an Trinity Workspace).

Optional aktivierbar über Umgebungsvariablen / `.env` oder `dock.*` in `settings.json`.
Ohne konfigurierte Workspace-URL bleibt der Client vollständig inaktiv, sodass Trinity
weiterhin ohne Einschränkungen standalone läuft.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import requests

from backend.services import config, data_gate, policy_engine
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.dock")

PROTOCOL_VERSION = "1.0"
DEFAULT_INSTANCE_NAME = "Trinity Core"
DEFAULT_CAPABILITIES = ("embed", "events", "agents", "workflows")
DEFAULT_HEARTBEAT_SECONDS = 60.0
DEFAULT_TIMEOUT_SECONDS = 10.0

ENV_PATH = config.PROJECT_ROOT / ".env"

_ORIGIN_CONTROL_RE = re.compile(r"[\s;\x00-\x1f\x7f]")
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost"}


def parse_env_file(path: Path | None = None) -> dict[str, str]:
    """Liest einfache `KEY=VALUE`-Paare aus einer `.env`-Datei ohne zusätzliche Abhängigkeit."""
    target = Path(path or ENV_PATH)
    try:
        content = target.read_text(encoding="utf-8-sig")
    except OSError:
        return {}
    result: dict[str, str] = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if not key or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        result[key] = value
    return result


def sign_payload(raw_body: bytes, webhook_secret: str) -> str:
    """Erzeugt den `X-Trinity-Dock-Signature`-Header (`sha256=<hex>`) über die exakten Body-Bytes."""
    if not isinstance(raw_body, (bytes, bytearray)):
        raise TypeError("raw_body muss bytes sein")
    if not webhook_secret:
        raise ValueError("webhook_secret darf nicht leer sein")
    digest = hmac.new(webhook_secret.encode("utf-8"), bytes(raw_body), hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def normalize_origin(origin: str) -> str:
    """Validiert und normalisiert einen HTTP(S)-Origin (`scheme://host[:port]`). Leer bei ungültigen Werten."""
    raw = str(origin or "").strip()
    if not raw or _ORIGIN_CONTROL_RE.search(raw):
        return ""
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    if parsed.path not in ("", "/") or parsed.params or parsed.query or parsed.fragment:
        return ""
    if parsed.username or parsed.password:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")


def allowed_frame_ancestors(web_origin: str) -> list[str]:
    """Berechnet zulässige `frame-ancestors`-Einträge für CSP (immer `'self'` plus gültige Workspace-Origins)."""
    ancestors = ["'self'"]
    norm = normalize_origin(web_origin)
    if not norm:
        return ancestors
    ancestors.append(norm)
    parsed = urlparse(norm)
    host = (parsed.hostname or "").lower()
    if host in _LOOPBACK_HOSTS:
        sibling_host = "localhost" if host == "127.0.0.1" else "127.0.0.1"
        port_part = f":{parsed.port}" if parsed.port else ""
        sibling = f"{parsed.scheme}://{sibling_host}{port_part}"
        if sibling not in ancestors:
            ancestors.append(sibling)
    return ancestors


def _clean_base_url(url: str) -> str:
    raw = str(url or "").strip().rstrip("/")
    if not raw or _ORIGIN_CONTROL_RE.search(raw):
        return ""
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return raw


def _redact_summary(text: str) -> str:
    """Entfernt versehentliche Secret-Muster aus Event-Zusammenfassungen."""
    cleaned = " ".join(str(text or "").split())[:280]
    for pattern in getattr(data_gate, "_SECRET_PATTERNS", ()):
        cleaned = pattern.sub("[SCHLÜSSEL]", cleaned)
    return cleaned


class DockClient:
    """Service-to-Service-Client für das Trinity Dock Protocol v1.0."""

    def __init__(
        self,
        settings: dict[str, Any] | None = None,
        *,
        env_path: Path | None = None,
        environ: dict[str, str] | None = None,
        version_fn: Callable[[], str] | None = None,
        http_session: Any | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._settings = settings if isinstance(settings, dict) else {}
        self._env_path = env_path
        self._environ = environ if environ is not None else os.environ
        self._version_fn = version_fn
        self._session = http_session or requests

        self._halted = False
        self._manifest: dict[str, Any] | None = None
        self._connection: dict[str, Any] | None = None
        self._endpoints: dict[str, Any] | None = None
        self._context: dict[str, Any] | None = None
        self._state = "disabled"
        self._last_error = ""
        self._last_heartbeat_at: str | None = None
        self._last_heartbeat_status: str | None = None

        self._workspace_url = ""
        self._web_origin = ""
        self._pairing_code = ""
        self._token = ""
        self._webhook_secret = ""
        self._instance_name = DEFAULT_INSTANCE_NAME
        self._base_url = ""
        self._embed_url = ""
        self._heartbeat_interval = DEFAULT_HEARTBEAT_SECONDS
        self._timeout = DEFAULT_TIMEOUT_SECONDS
        self._enabled = False

        self.reload(self._settings)

    def _read_setting(self, key: str, env_key: str, env_file: dict[str, str], default: str = "") -> str:
        val = self._environ.get(env_key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        file_val = env_file.get(env_key)
        if isinstance(file_val, str) and file_val.strip():
            return file_val.strip()
        cfg_val = cfg_get(self._settings, f"dock.{key}", default)
        return str(cfg_val).strip() if isinstance(cfg_val, str) else default

    def reload(self, settings: dict[str, Any] | None = None) -> None:
        with self._lock:
            if isinstance(settings, dict):
                self._settings = settings
            env_file = parse_env_file(self._env_path or ENV_PATH)

            env_ws_url = (self._environ.get("TRINITY_WORKSPACE_URL") or env_file.get("TRINITY_WORKSPACE_URL") or "").strip()
            cfg_ws_url = str(cfg_get(self._settings, "dock.workspace_url", "") or "").strip()
            self._workspace_url = _clean_base_url(env_ws_url or cfg_ws_url)

            cfg_enabled = bool(cfg_get(self._settings, "dock.enabled", False))
            self._enabled = bool(self._workspace_url) and (bool(env_ws_url) or cfg_enabled)

            self._web_origin = normalize_origin(
                self._read_setting("web_origin", "TRINITY_WORKSPACE_WEB_ORIGIN", env_file)
            )
            self._pairing_code = self._read_setting("pairing_code", "TRINITY_DOCK_PAIRING_CODE", env_file)
            self._token = self._read_setting("token", "TRINITY_DOCK_TOKEN", env_file)
            self._webhook_secret = self._read_setting("webhook_secret", "TRINITY_DOCK_WEBHOOK_SECRET", env_file)

            self._instance_name = (
                self._read_setting("instance_name", "TRINITY_DOCK_INSTANCE_NAME", env_file, DEFAULT_INSTANCE_NAME)
                or DEFAULT_INSTANCE_NAME
            )
            dash_port = int(cfg_get(self._settings, "dashboard.port", 8090) or 8090)
            default_local = f"http://127.0.0.1:{dash_port}"
            self._base_url = _clean_base_url(
                self._read_setting("base_url", "TRINITY_DOCK_BASE_URL", env_file, default_local)
            ) or default_local
            self._embed_url = _clean_base_url(
                self._read_setting("embed_url", "TRINITY_DOCK_EMBED_URL", env_file, self._base_url)
            ) or self._base_url

            hb = cfg_get(self._settings, "dock.heartbeat_interval_seconds", DEFAULT_HEARTBEAT_SECONDS)
            self._heartbeat_interval = max(10.0, float(hb or DEFAULT_HEARTBEAT_SECONDS))
            timeout = cfg_get(self._settings, "dock.timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
            self._timeout = max(2.0, float(timeout or DEFAULT_TIMEOUT_SECONDS))

            self._register_secrets()
            if not self._enabled:
                self._state = "disabled"
            elif self._token:
                self._state = "configured"
            elif self._pairing_code:
                self._state = "pairing_pending"
            else:
                self._state = "unpaired"

    def _register_secrets(self) -> None:
        for secret in (self._pairing_code, self._token, self._webhook_secret):
            if secret:
                data_gate.register_runtime_secret(secret)

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    @property
    def halted(self) -> bool:
        with self._lock:
            return self._halted

    @property
    def web_origin(self) -> str:
        with self._lock:
            return self._web_origin

    @property
    def heartbeat_interval(self) -> float:
        with self._lock:
            return self._heartbeat_interval

    def remote_version(self) -> str:
        if callable(self._version_fn):
            try:
                ver = str(self._version_fn() or "").strip()
                if ver:
                    return ver
            except Exception:  # noqa: BLE001
                pass
        return "1.0.0"

    def stop(self) -> None:
        with self._lock:
            self._halted = True

    def resume(self) -> None:
        with self._lock:
            self._halted = False

    def _auth_headers(self) -> dict[str, str]:
        with self._lock:
            return {"Authorization": f"Bearer {self._token}"} if self._token else {}

    def _audit(self, action: str, level: str, allowed: bool, rule_id: str, reason: str,
               purpose: str = "", raw_body: bytes = b"") -> None:
        sha = hashlib.sha256(raw_body).hexdigest() if raw_body else ""
        req = policy_engine.PolicyRequest(
            context_id="work",
            actor="trinity",
            level=level,
            action=action,
            resource=self._workspace_url or "dock",
            purpose=purpose or action,
        )
        decision = policy_engine.PolicyDecision(
            policy_engine.ALLOW if allowed else policy_engine.DENY,
            reason,
            rule_id,
        )
        policy_engine.record(req, decision, payload_sha256=sha)

    def _request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
    ) -> tuple[bool, dict[str, Any] | None, str]:
        with self._lock:
            base = self._workspace_url
            timeout = self._timeout
        if not base:
            return False, None, "keine Workspace-URL"
        url = f"{base}{path}"
        kwargs: dict[str, Any] = {"headers": headers or {}, "timeout": timeout}
        if raw_body is not None:
            kwargs["data"] = raw_body
        elif json_body is not None:
            kwargs["json"] = json_body
        try:
            fn = getattr(self._session, method.lower())
            resp = fn(url, **kwargs)
        except Exception as exc:  # noqa: BLE001 — Regel 4: kein Absturz bei Netz-/Verbindungsfehler
            return False, None, type(exc).__name__

        if getattr(resp, "status_code", 0) >= 400:
            return False, None, f"HTTP {resp.status_code}"
        try:
            data = resp.json() if getattr(resp, "content", b"") else {}
        except ValueError:
            return False, None, "ungültiges JSON"
        return True, (data if isinstance(data, dict) else {}), ""

    def discover(self) -> dict[str, Any] | None:
        """1. Discovery (optional): GET /api/v1/dock/manifest."""
        with self._lock:
            if not self._enabled or self._halted:
                return None
            headers = self._auth_headers()
        ok, data, err = self._request("GET", "/api/v1/dock/manifest", headers=headers)
        with self._lock:
            if ok and data is not None:
                self._manifest = data
                self._last_error = ""
                return dict(data)
            if err:
                self._last_error = f"discovery: {err}"
        return None

    def handshake(self) -> dict[str, Any] | None:
        """2. Einmaliger Pairing-Handshake: POST /api/v1/dock/handshake."""
        with self._lock:
            if not self._enabled or self._halted:
                return None
            if self._token or not self._pairing_code:
                return None
            body = {
                "pairing_code": self._pairing_code,
                "instance_name": self._instance_name,
                "base_url": self._base_url,
                "embed_url": self._embed_url,
                "remote_version": self.remote_version(),
                "capabilities": list(DEFAULT_CAPABILITIES),
                "metadata": {},
            }
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        ok, data, err = self._request(
            "POST",
            "/api/v1/dock/handshake",
            headers={"Content-Type": "application/json"},
            raw_body=raw,
        )
        if not ok or not data:
            with self._lock:
                self._state = "error"
                self._last_error = f"handshake: {err}"
            self._audit("dock.handshake", "external", False, "dock.handshake_failed", err, raw_body=raw)
            return None

        bridge_token = str(data.get("bridge_token") or "").strip()
        webhook_secret = str(data.get("webhook_secret") or "").strip()
        if not bridge_token or not webhook_secret:
            with self._lock:
                self._state = "error"
                self._last_error = "handshake: unvollständige Antwort"
            self._audit("dock.handshake", "external", False, "dock.handshake_incomplete",
                        "bridge_token oder webhook_secret fehlt", raw_body=raw)
            return None

        persisted = config.update_settings({"dock": {"token": bridge_token, "webhook_secret": webhook_secret}})
        with self._lock:
            self._token = bridge_token
            self._webhook_secret = webhook_secret
            self._pairing_code = ""
            if isinstance(self._settings.get("dock"), dict):
                self._settings["dock"]["token"] = bridge_token
                self._settings["dock"]["webhook_secret"] = webhook_secret
            else:
                self._settings["dock"] = {"token": bridge_token, "webhook_secret": webhook_secret}
            self._connection = data.get("connection") if isinstance(data.get("connection"), dict) else None
            self._endpoints = data.get("endpoints") if isinstance(data.get("endpoints"), dict) else None
            self._state = "connected"
            self._last_error = "" if persisted else "Token nur im Speicher (settings.json nicht schreibbar)"
            self._register_secrets()
        self._audit("dock.handshake", "external", True, "dock.handshake_ok",
                    "Pairing erfolgreich abgeschlossen", raw_body=raw)
        return dict(data)

    def send_heartbeat(self, status: str = "connected", metadata: dict[str, Any] | None = None) -> bool:
        """4. Heartbeat: POST /api/v1/dock/heartbeat."""
        norm_status = "degraded" if status == "degraded" else "connected"
        with self._lock:
            if not self._enabled or self._halted or not self._token:
                return False
            headers = {"Content-Type": "application/json", **self._auth_headers()}
            body = {
                "remote_version": self.remote_version(),
                "status": norm_status,
                "metadata": dict(metadata) if isinstance(metadata, dict) else {},
            }
        ok, _data, err = self._request("POST", "/api/v1/dock/heartbeat", headers=headers, json_body=body)
        with self._lock:
            if ok:
                self._last_heartbeat_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
                self._last_heartbeat_status = norm_status
                self._state = norm_status
                self._last_error = ""
                return True
            self._state = "degraded"
            self._last_error = f"heartbeat: {err}"
            return False

    def push_event(
        self,
        event_type: str,
        summary: str,
        payload: dict[str, Any] | None = None,
        notify_inbox: bool = True,
    ) -> bool:
        """5. Signiertes Event an Trinity Workspace senden: POST /api/v1/dock/events."""
        clean_type = str(event_type or "").strip()
        if not clean_type:
            return False
        with self._lock:
            if not self._enabled or self._halted or not self._token or not self._webhook_secret:
                return False
            token = self._token
            secret = self._webhook_secret

        safe_payload = dict(payload) if isinstance(payload, dict) else {}
        safe_payload.setdefault("source", "trinity")
        body = {
            "event_type": clean_type,
            "summary": _redact_summary(summary) or clean_type,
            "payload": safe_payload,
            "notify_inbox": bool(notify_inbox),
        }
        raw_body = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Trinity-Dock-Signature": sign_payload(raw_body, secret),
        }
        ok, _data, err = self._request("POST", "/api/v1/dock/events", headers=headers, raw_body=raw_body)
        self._audit(
            "dock.event",
            "external",
            ok,
            "dock.event_sent" if ok else "dock.event_failed",
            "Event gesendet" if ok else err,
            purpose=clean_type,
            raw_body=raw_body,
        )
        with self._lock:
            if not ok:
                self._last_error = f"event: {err}"
            else:
                self._last_error = ""
        return ok

    def fetch_context(self) -> dict[str, Any] | None:
        """6. Workspace-Kontext abrufen (optional): GET /api/v1/dock/context."""
        with self._lock:
            if not self._enabled or self._halted or not self._token:
                return None
            headers = self._auth_headers()
        ok, data, err = self._request("GET", "/api/v1/dock/context", headers=headers)
        with self._lock:
            if ok and data is not None:
                self._context = data
                self._last_error = ""
                return dict(data)
            if err:
                self._last_error = f"context: {err}"
        return None

    def startup(self) -> bool:
        """Initialer Startablauf: optional Discovery, ggf. Handshake, initialer Heartbeat und Kontext."""
        if not self.enabled or self.halted:
            return False
        self.discover()
        if not self._token and self._pairing_code:
            self.handshake()
        if not self._token:
            return False
        ok = self.send_heartbeat("connected")
        if ok:
            self.fetch_context()
        return ok

    def frontend_config(self) -> dict[str, Any]:
        """Sichere Konfiguration für das Embedded-Dashboard (keine Tokens oder Secrets)."""
        with self._lock:
            return {
                "enabled": self._enabled,
                "workspace_origin": self._web_origin,
                "connected": self._state in ("connected", "configured"),
            }

    def status(self) -> dict[str, Any]:
        """Secret-freie Statuszusammenfassung für Health und Diagnose."""
        with self._lock:
            org = (self._context or {}).get("organization") if isinstance(self._context, dict) else None
            return {
                "enabled": self._enabled,
                "halted": self._halted,
                "state": self._state,
                "paired": bool(self._token),
                "has_webhook_secret": bool(self._webhook_secret),
                "workspace_url": self._workspace_url,
                "workspace_origin": self._web_origin,
                "last_heartbeat_at": self._last_heartbeat_at,
                "last_heartbeat_status": self._last_heartbeat_status,
                "last_error": self._last_error,
                "organization_name": org.get("name") if isinstance(org, dict) else None,
            }
