import asyncio

import pytest

from backend.services import policy_engine as pe
from backend.services.link_manager import LinkManager
from backend.services.link_protocol import PeerIdentity, make_envelope, make_hello
from backend.services.tool_broker import ToolBroker


def test_handshake_default_deny_and_grants(tmp_path, monkeypatch):
    monkeypatch.setattr(pe, "AUDIT_PATH", tmp_path / "audit.jsonl")
    grants_file = tmp_path / "link_grants.json"
    lm = LinkManager({}, grants_path=grants_file, on_chat=lambda _d, txt: f"echo:{txt}")

    peer = PeerIdentity(id="peer-a", kind="instance", name="Peer A")
    hello = make_hello(peer, [], ["chat", "tools", "memory.sync"])
    sess, welcome = lm.negotiate_hello(hello, authenticated_kind="instance", authenticated_id="peer-a")
    assert sess.approved_scopes == []
    assert welcome.payload["granted_scopes"] == []

    lm.set_peer_grant("instance:peer-a", trust_tier="own_instance", scopes=["chat", "memory.sync"])
    sess2 = lm.get_session("instance:peer-a")
    assert sess2 is not None
    assert sess2.trust_tier == "own_instance"
    assert "chat" in sess2.approved_scopes


def test_bidirectional_call_and_memory_sync_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(pe, "AUDIT_PATH", tmp_path / "audit.jsonl")
    grants_a = tmp_path / "grants_a.json"
    grants_b = tmp_path / "grants_b.json"

    async def _run():
        lm_a = LinkManager({}, local_peer=PeerIdentity(id="a", kind="instance", name="A"), grants_path=grants_a)
        lm_b = LinkManager(
            {},
            local_peer=PeerIdentity(id="b", kind="instance", name="B"),
            grants_path=grants_b,
            on_chat=lambda _d, text: f"B heard: {text}",
            on_memory_sync=lambda _actor, _p: "synced-facts",
        )
        lm_b.tool_broker = ToolBroker({}, grant_lookup=lm_b.grant_lookup, module_data=tmp_path / "mdata")

        async def send_a_to_b(env):
            reply = await lm_b.handle_incoming("instance:a", env)
            if reply is not None:
                await lm_a.handle_incoming("instance:b", reply)

        async def send_b_to_a(env):
            reply = await lm_a.handle_incoming("instance:b", env)
            if reply is not None:
                await lm_b.handle_incoming("instance:a", reply)

        hello_a = make_hello(lm_a.local_peer, [], ["chat", "memory.sync"])
        _sess_b_view, welcome_b = lm_b.negotiate_hello(hello_a, authenticated_kind="instance", authenticated_id="a", send_fn=send_b_to_a)

        hello_b = make_hello(lm_b.local_peer, [], ["chat"])
        _sess_a_view, _ = lm_a.negotiate_hello(hello_b, authenticated_kind="instance", authenticated_id="b", send_fn=send_a_to_b)
        assert welcome_b.kind == "welcome"

        # Default deny blocks chat.send and memory.sync
        denied_chat = await lm_a.call_peer("instance:b", "chat.send", {"text": "hi"})
        assert denied_chat["ok"] is False
        assert denied_chat["rule"] == "link.no_scope"

        # Grant chat + memory.sync but keep trust_tier="paired" -> memory.sync must still be denied!
        lm_b.set_peer_grant("instance:a", trust_tier="paired", scopes=["chat", "memory.sync"])
        ok_chat = await lm_a.call_peer("instance:b", "chat.send", {"text": "hi"})
        assert ok_chat["ok"] is True
        assert ok_chat["reply"] == "B heard: hi"
        assert ok_chat["vertrauen"] == "untrusted"

        denied_mem = await lm_a.call_peer("instance:b", "memory.sync", {})
        assert denied_mem["ok"] is False
        assert denied_mem["rule"] == "link.own_instance_only"

        # Upgrade to own_instance -> memory.sync succeeds
        lm_b.set_peer_grant("instance:a", trust_tier="own_instance", scopes=["chat", "memory.sync"])
        ok_mem = await lm_a.call_peer("instance:b", "memory.sync", {})
        assert ok_mem["ok"] is True
        assert ok_mem["data"] == "synced-facts"

    asyncio.run(_run())


def test_halt_all_closes_sessions(tmp_path):
    closed = []
    lm = LinkManager({}, grants_path=tmp_path / "g.json")
    hello = make_hello(PeerIdentity(id="p1", kind="device", name="P1"), [], [])
    lm.negotiate_hello(hello, authenticated_kind="device", authenticated_id="p1", close_fn=lambda: closed.append("p1"))
    assert len(lm.list_sessions()) == 1
    count = lm.halt_all()
    assert count == 1
    assert closed == ["p1"]
    assert lm.halted is True
    assert lm.list_sessions() == []
