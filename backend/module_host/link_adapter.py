"""Adapter bridging ModuleHost stdio JSON-lines with LinkManager UCP sessions."""
from __future__ import annotations

from typing import Callable

from backend.services.link_manager import LinkManager, LinkSession


class ModuleLinkAdapter:
    """Registers an active sandboxed ModuleHost process as a LinkSession."""

    def __init__(
        self,
        link_manager: LinkManager,
        module_id: str,
        stop_fn: Callable[[], None],
        scopes: list[str] | None = None,
    ):
        self.link_manager = link_manager
        self.module_id = module_id
        self.actor_id = f"module:{module_id}"
        self.stop_fn = stop_fn
        self.scopes = list(scopes or [])

    def register(self) -> None:
        session = LinkSession(
            actor_id=self.actor_id,
            peer_id=self.module_id,
            kind="module",
            name=self.module_id,
            version="1.0",
            trust_tier="untrusted",
            provides=[],
            requests=list(self.scopes),
            approved_scopes=list(self.scopes),
            online=True,
            transport="stdio",
            send_fn=None,
            close_fn=self.stop_fn,
        )
        self.link_manager.register_session(session)

    def unregister(self) -> None:
        self.link_manager.unregister_session(self.actor_id)
