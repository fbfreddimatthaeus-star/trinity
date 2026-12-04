"""Trinity Link Client — Outbound UCP v1.0 WebSocket Client for Trinity-to-Trinity."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
import websockets

from backend.services.link_manager import LinkManager, LinkSession
from backend.services.link_protocol import (
    LinkEnvelope,
    PeerIdentity,
    ProtocolError,
    make_hello,
    parse_envelope,
    serialize_envelope,
)

logger = logging.getLogger("trinity.link.client")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
INSTANCES_PATH = PROJECT_ROOT / "config" / "linked_instances.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class LinkClient:
    def __init__(self, link_manager: LinkManager, *, instances_path: Path | None = None):
        self.link_manager = link_manager
        self.instances_path = Path(instances_path) if instances_path else INSTANCES_PATH
        self._lock = threading.RLock()
        self._instances: list[dict[str, Any]] | None = None
        self._tasks: dict[str, asyncio.Task] = {}
        self._stop = False

    def _load(self) -> list[dict[str, Any]]:
        with self._lock:
            if self._instances is not None:
                return self._instances
            items: list[dict[str, Any]] = []
            if self.instances_path.exists():
                try:
                    raw = json.loads(self.instances_path.read_text(encoding="utf-8-sig"))
                    if isinstance(raw, dict) and isinstance(raw.get("instances"), list):
                        items = [dict(i) for i in raw["instances"] if isinstance(i, dict)]
                except (OSError, json.JSONDecodeError) as exc:
                    logger.warning("linked_instances.json unreadable (%s)", exc)
            self._instances = items
            return self._instances

    def _save(self) -> bool:
        with self._lock:
            items = self._load()
            payload = {"instances": items, "updated_at": _now_iso()}
            tmp = self.instances_path.with_name(f"{self.instances_path.name}.{os.getpid()}.tmp")
            try:
                self.instances_path.parent.mkdir(parents=True, exist_ok=True)
                tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                os.replace(tmp, self.instances_path)
                return True
            except OSError as exc:
                logger.error("Failed writing linked_instances.json: %s", exc)
                try:
                    tmp.unlink()
                except OSError:
                    pass
                return False

    def list_instances(self) -> list[dict[str, Any]]:
        return [
            {k: v for k, v in item.items() if k != "token"}
            for item in self._load()
        ]

    def pair_and_save(
        self,
        base_http_url: str,
        master_token: str,
        *,
        name: str,
        trust_tier: str = "paired",
        requested_scopes: list[str] | None = None,
    ) -> dict[str, Any]:
        base = base_http_url.rstrip("/")
        resp = requests.post(
            f"{base}/link/pair",
            json={
                "name": name,
                "kind": "instance",
                "trust_tier": trust_tier,
                "capabilities": requested_scopes or ["chat", "tools"],
                "version": self.link_manager.local_peer.version,
            },
            headers={"Authorization": f"Bearer {master_token}"},
            timeout=10,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Pairing failed ({resp.status_code}): {resp.text[:200]}")
        data = resp.json()
        entry = {
            "instance_id": data["peer_id"],
            "actor_id": data["actor_id"],
            "name": name,
            "ws_url": data["ws_url"],
            "token": data["token"],
            "trust_tier": trust_tier,
            "enabled": True,
            "added_at": _now_iso(),
        }
        with self._lock:
            items = self._load()
            items = [i for i in items if i.get("instance_id") != entry["instance_id"]]
            items.append(entry)
            self._instances = items
            self._save()
        return {k: v for k, v in entry.items() if k != "token"}

    async def connect_instance(self, instance_cfg: dict[str, Any], *, reconnect: bool = False) -> None:
        instance_id = str(instance_cfg.get("instance_id") or "")
        ws_url = str(instance_cfg.get("ws_url") or "")
        token = str(instance_cfg.get("token") or "")
        if not instance_id or not ws_url or not token:
            return
        actor_id = f"instance:{instance_id}"
        trust_tier = str(instance_cfg.get("trust_tier") or "paired")
        backoff = 1.0

        while not self._stop and not self.link_manager.halted:
            try:
                sep = "&" if "?" in ws_url else "?"
                full_url = f"{ws_url}{sep}token={token}"
                async with websockets.connect(full_url, open_timeout=10) as ws:
                    backoff = 1.0
                    hello = make_hello(
                        self.link_manager.local_peer,
                        self.link_manager.local_capabilities(),
                        ["chat", "tools"],
                    )
                    await ws.send(serialize_envelope(hello))
                    raw_welcome = await asyncio.wait_for(ws.recv(), timeout=10)
                    welcome = parse_envelope(raw_welcome)
                    if welcome.kind != "welcome":
                        raise ProtocolError(f"Expected welcome, got {welcome.kind}")

                    peer_info = welcome.payload.get("peer") or {}
                    remote_peer = PeerIdentity(
                        id=instance_id,
                        kind="instance",
                        name=str(peer_info.get("name") or instance_cfg.get("name") or instance_id),
                        version=str(peer_info.get("version") or "1.0"),
                    )

                    async def _send(env: LinkEnvelope) -> None:
                        await ws.send(serialize_envelope(env))

                    def _close() -> None:
                        asyncio.create_task(ws.close())

                    sess = LinkSession(
                        actor_id=actor_id,
                        peer_id=instance_id,
                        kind="instance",
                        name=remote_peer.name,
                        version=remote_peer.version,
                        trust_tier=trust_tier,
                        provides=list(welcome.payload.get("provides") or []),
                        requests=[],
                        approved_scopes=list(self.link_manager.get_peer_grant(actor_id).get("scopes") or []),
                        online=True,
                        transport="outbound_ws",
                        send_fn=_send,
                        close_fn=_close,
                    )
                    self.link_manager.register_session(sess)
                    try:
                        async for raw_msg in ws:
                            reply = await self.link_manager.handle_incoming(actor_id, raw_msg)
                            if reply is not None:
                                await ws.send(serialize_envelope(reply))
                    finally:
                        self.link_manager.unregister_session(actor_id)
            except asyncio.CancelledError:
                self.link_manager.unregister_session(actor_id)
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning("Outbound link %s disconnected: %s", actor_id, exc)
                self.link_manager.unregister_session(actor_id)

            if not reconnect or self._stop or self.link_manager.halted:
                break
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30.0)

    def start_instance(self, instance_cfg: dict[str, Any], *, reconnect: bool = True) -> asyncio.Task | None:
        instance_id = str(instance_cfg.get("instance_id") or "")
        if not instance_id:
            return None
        existing = self._tasks.get(instance_id)
        if existing is not None and not existing.done():
            return existing
        task = asyncio.create_task(self.connect_instance(instance_cfg, reconnect=reconnect))
        self._tasks[instance_id] = task
        return task

    def start_all(self) -> int:
        self._stop = False
        started = 0
        for item in self._load():
            if item.get("enabled", True):
                if self.start_instance(item, reconnect=True) is not None:
                    started += 1
        return started

    async def stop_all(self) -> None:
        self._stop = True
        tasks = list(self._tasks.values())
        self._tasks.clear()
        for t in tasks:
            if not t.done():
                t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def disconnect(self, instance_id: str, *, remove: bool = False) -> bool:
        task = self._tasks.pop(instance_id, None)
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        unreg = self.link_manager.unregister_session(f"instance:{instance_id}")
        if remove:
            with self._lock:
                items = self._load()
                new_items = [i for i in items if i.get("instance_id") != instance_id]
                removed = len(new_items) != len(items)
                self._instances = new_items
                self._save()
                return removed or unreg
        return unreg
