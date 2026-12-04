from backend.services import policy_engine as pe
from backend.services.tool_broker import ToolBroker


def test_policy_engine_accepts_device_and_instance_actors(tmp_path, monkeypatch):
    monkeypatch.setattr(pe, "AUDIT_PATH", tmp_path / "audit.jsonl")
    d_dev = pe.decide(pe.PolicyRequest("personal", "device:phone-1", "task_write", "chat.send", resource="chat"))
    assert d_dev.allowed

    d_inst = pe.decide(pe.PolicyRequest("personal", "instance:workstation.1", "tool_run", "cap.invoke", resource="notify.user"))
    assert d_inst.allowed

    d_bad_action = pe.decide(pe.PolicyRequest("personal", "instance:workstation.1", "tool_run", "mystery.op", resource="x"))
    assert not d_bad_action.allowed
    assert d_bad_action.rule_id == "link.unknown_action"

    d_bad_actor = pe.decide(pe.PolicyRequest("personal", "instance:BAD!", "read", "memory.sync"))
    assert not d_bad_actor.allowed
    assert d_bad_actor.rule_id == "engine.unknown_actor"


def test_tool_broker_supports_typed_actor_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(pe, "AUDIT_PATH", tmp_path / "audit.jsonl")
    notes = []

    def grant_lookup(actor_id: str):
        if actor_id == "instance:peer1":
            return [{"name": "notify.user"}]
        if actor_id == "trinity.mod":
            return [{"name": "notify.user"}]
        return None

    broker = ToolBroker(
        settings={},
        grant_lookup=grant_lookup,
        notify=lambda actor, text: notes.append((actor, text)),
        module_data=tmp_path / "mdata",
    )

    res_inst = broker.call("instance:peer1", "notify.user", {"text": "Ping from peer"})
    assert res_inst["ok"] is True
    assert res_inst["vertrauen"] == "untrusted"
    assert res_inst["herkunft"].startswith("instance:peer1")

    res_mod = broker.call("trinity.mod", "notify.user", {"text": "Ping from mod"})
    assert res_mod["ok"] is True
    assert res_mod["herkunft"].startswith("module:trinity.mod")

    res_denied = broker.call("device:unknown", "notify.user", {"text": "Blocked"})
    assert res_denied["ok"] is False
    assert res_denied["rule"] == "broker.no_grant"
