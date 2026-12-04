import pytest

from backend.services.link_protocol import (
    MAX_ENVELOPE_BYTES,
    UCP_VERSION,
    CapabilitySpec,
    PeerIdentity,
    ProtocolError,
    make_envelope,
    make_hello,
    make_welcome,
    parse_envelope,
    parse_hello,
    serialize_envelope,
)


def test_envelope_roundtrip():
    env = make_envelope("req", "chat.send", {"text": "hello"}, origin="instance:pc1", trust="paired")
    raw = serialize_envelope(env)
    parsed = parse_envelope(raw)
    assert parsed.ucp == UCP_VERSION
    assert parsed.id == env.id
    assert parsed.kind == "req"
    assert parsed.op == "chat.send"
    assert parsed.payload == {"text": "hello"}
    assert parsed.meta["origin"] == "instance:pc1"
    assert parsed.meta["trust"] == "paired"


def test_envelope_rejects_oversize_and_invalid_fields():
    big = "x" * (MAX_ENVELOPE_BYTES + 10)
    with pytest.raises(ProtocolError):
        parse_envelope(big)

    with pytest.raises(ProtocolError):
        parse_envelope({"ucp": "9.9", "id": "1", "kind": "req", "op": "chat.send", "payload": {}})

    with pytest.raises(ProtocolError):
        parse_envelope({"ucp": "1.0", "id": "1", "kind": "unknown", "op": "chat.send", "payload": {}})

    with pytest.raises(ProtocolError):
        parse_envelope({"ucp": "1.0", "id": "bad\nid", "kind": "req", "op": "chat.send", "payload": {}})

    with pytest.raises(ProtocolError):
        parse_envelope("not-json")


def test_hello_and_welcome_roundtrip():
    peer = PeerIdentity(id="laptop-1", kind="instance", name="Laptop", version="1.2")
    caps = [CapabilitySpec(name="chat.send", description="Chat", level="task_write")]
    hello = make_hello(peer, caps, ["chat", "tools"])
    parsed_hello = parse_envelope(serialize_envelope(hello))
    p2, p_caps, reqs, auth = parse_hello(parsed_hello.payload)
    assert p2.actor_id == "instance:laptop-1"
    assert len(p_caps) == 1 and p_caps[0].name == "chat.send"
    assert reqs == ["chat", "tools"]
    assert auth == {}

    welcome = make_welcome(
        PeerIdentity(id="local", kind="instance", name="Main"),
        caps,
        ["chat"],
        "paired",
        id=hello.id,
    )
    parsed_welcome = parse_envelope(serialize_envelope(welcome))
    assert parsed_welcome.kind == "welcome"
    assert parsed_welcome.payload["granted_scopes"] == ["chat"]
    assert parsed_welcome.payload["trust_tier"] == "paired"
