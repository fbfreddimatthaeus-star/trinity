"""Policy Engine (ADR 0003): Tabelle je Stufe und Kontext, Ablehnung alles Unbekannten, gleiche Ergebnisse
im persönlichen Kontext wie vor der Engine, und ein Audit-Protokoll ohne Inhalte."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from backend.agents import code_agent
from backend.services import policy_engine as pe
from backend.services.data_gate import TASK_POLICIES, DataGate, GateBlocked


def req(**kw):
    base = {"context_id": "personal", "actor": "trinity", "level": "read", "action": "file.open", "resource": "x"}
    return pe.PolicyRequest(**{**base, **kw})


def audit_lines():
    try:
        return [json.loads(line) for line in pe.AUDIT_PATH.read_text(encoding="utf-8").splitlines()]
    except FileNotFoundError:
        return []


# --- Tabelle je Stufe und Kontext ------------------------------------------------------------------------------

@pytest.mark.parametrize("context", pe.CONTEXTS)
@pytest.mark.parametrize("level", pe.LEVELS)
@pytest.mark.parametrize("actor", ["user", "trinity"])
def test_rule_table_per_level_and_context(context, level, actor):
    decision = pe.decide(req(context_id=context, level=level, actor=actor, action="probe"), audit=False)
    user_only = level in ("approve", "admin") and actor != "user"
    work_external = context == "work" and level == "external"
    assert decision.action == (pe.DENY if user_only or work_external else pe.ALLOW)
    assert decision.policy_version == pe.POLICY_VERSION


@pytest.mark.parametrize("bad", [
    {"context_id": ""}, {"context_id": "business"}, {"context_id": None},
    {"level": "write"}, {"level": ""}, {"level": None},
    {"actor": ""}, {"actor": "root"}, {"actor": "agent:"}, {"actor": None},
    {"actor": "module:"}, {"actor": "module:evil"}, {"actor": "module:Acme.Lab"}, {"actor": "module:a.b.c.d"},
    {"actor": "module:acme..lab"}, {"actor": "module:" + "a" * 49 + ".lab"},
    {"action": ""}, {"action": "   "}, {"action": None},
])
def test_every_unknown_input_is_denied(bad):
    assert pe.decide(req(**bad), audit=False).action == pe.DENY


def test_a_request_that_is_no_request_is_denied():
    assert pe.decide({"level": "read"}, audit=False).rule_id == "engine.bad_request"


def test_strictest_check_wins_and_a_broken_check_never_opens_a_door():
    allow = lambda r: (pe.ALLOW, "ok", "a")
    ask = lambda r: (pe.ASK, "frag", "b")
    deny = lambda r: (pe.DENY, "nein", "c")
    assert pe.decide(req(), checks=(allow, ask), audit=False).action == pe.ASK
    assert pe.decide(req(), checks=(ask, deny, allow), audit=False).reason == "nein"
    assert pe.decide(req(), checks=(allow,), audit=False).rule_id == "a"

    def boom(_r):
        raise RuntimeError("kaputt")
    assert pe.decide(req(), checks=(allow, boom), audit=False).rule_id == "engine.error"
    assert pe.decide(req(), checks=(lambda r: ("vielleicht", "", "x"),), audit=False).action == pe.DENY


# --- Agenten (28.1: nur was der Vertrag nennt, nie sich selbst erweitern) ------------------------------------

AGENT = {"id": "rechercheur", "status": "active", "levels": ["read", "external", "admin"],
         "models": ["groq/openai/gpt-oss-120b"], "tools": ["web_search"], "memory_areas": {"research": "write",
                                                                                          "Fakten": "read"}}


def test_an_agent_without_contract_or_inactive_may_do_nothing():
    assert pe.decide(req(actor="agent:rechercheur"), audit=False).rule_id == "agent.no_contract"
    assert pe.decide(req(actor="agent:anderer"), agent=AGENT, audit=False).rule_id == "agent.no_contract"
    paused = {**AGENT, "status": "paused"}
    assert pe.decide(req(actor="agent:rechercheur"), agent=paused, audit=False).rule_id == "agent.inactive"


def test_an_agent_may_only_what_its_contract_names():
    a = "agent:rechercheur"
    assert pe.decide(req(actor=a), agent=AGENT, audit=False).allowed
    assert pe.decide(req(actor=a, level="data_change", action="probe"), agent=AGENT,
                     audit=False).rule_id == "agent.level"
    call = dict(actor=a, level="external", action="model.call")
    assert pe.decide(req(**call, resource="groq/openai/gpt-oss-120b"), agent=AGENT, audit=False).allowed
    assert pe.decide(req(**call, resource="openrouter/x"), agent=AGENT, audit=False).rule_id == "agent.model"
    assert not pe.decide(req(actor=a, level="tool_run", action="tool.run", resource="shell"), agent=AGENT,
                         audit=False).allowed
    writer = {**AGENT, "levels": [*AGENT["levels"], "data_change"]}
    write = dict(actor=a, level="data_change", action="memory.write")
    assert pe.decide(req(**write, resource="research"), agent=writer, audit=False).allowed
    assert pe.decide(req(**write, resource="research"), agent=AGENT, audit=False).rule_id == "agent.level"
    assert pe.decide(req(actor=a, action="memory.read", resource="Fakten"), agent=AGENT, audit=False).allowed
    assert not pe.decide(req(**write, resource="Fakten"), agent=writer, audit=False).allowed
    assert not pe.decide(req(actor=a, action="memory.read", resource="Kontakte"), agent=AGENT, audit=False).allowed
    assert pe.decide(req(actor=a, context_id="work"), agent=AGENT, audit=False).rule_id == "agent.context"


@pytest.mark.parametrize("actor", ["user", "trinity", "agent:rechercheur"])
def test_a_known_action_is_denied_with_a_weaker_level_than_it_needs(actor):
    for action, level in pe.ACTION_LEVELS.items():
        for other in pe.LEVELS:
            if other == level:
                continue
            decision = pe.decide(req(actor=actor, level=other, action=action), agent=AGENT, audit=False)
            assert decision.rule_id == "engine.level_mismatch", (action, other)


def test_an_agent_can_never_administer_even_if_its_contract_says_so():
    decision = pe.decide(req(actor="agent:rechercheur", level="admin", action="agent.save"), agent=AGENT, audit=False)
    assert decision.rule_id == "actor.user_only"


def test_a_level_the_contract_marks_for_approval_asks_and_a_check_can_still_deny():
    agent = {**AGENT, "approvals": ["external"]}
    call = dict(actor="agent:rechercheur", level="external", action="model.call", resource="groq/openai/gpt-oss-120b")
    decision = pe.decide(req(**call), agent=agent, audit=False)
    assert decision.action == pe.ASK and decision.rule_id == "agent.approval"
    deny = lambda _r: (pe.DENY, "Schleuse", "data_gate.blocked")  # noqa: E731
    assert pe.decide(req(**call), checks=(deny,), agent=agent, audit=False).action == pe.DENY
    assert pe.decide(req(actor="agent:rechercheur"), agent=agent, audit=False).allowed   # Lesen ohne Freigabe


# --- Persönlicher Kontext: dieselben Ergebnisse wie vor der Engine -------------------------------------------

GATE_SETTINGS = [
    {}, {"enabled": False}, {"allow_conversation": True}, {"conversation_providers": []},
    {"repo_providers": [], "image_providers": ["openrouter"], "document_providers": []},
]
TASK_TYPES = [*TASK_POLICIES, "", None, "chat", "unbekannt_xyz"]
PROVIDERS = ["groq", "gemini", "openrouter", "anthropic", "", None]


def old_outcome(gate, provider, task_type):
    """Die Logik von DataGate.apply vor der Policy Engine."""
    if not gate.enabled:
        return ("gesendet", None)
    reason = gate.blocked_reason(provider, task_type)
    return ("geblockt", reason) if reason else ("gesendet", None)


@pytest.mark.parametrize("cfg", GATE_SETTINGS)
def test_personal_context_gives_the_same_gate_results_as_before(cfg):
    gate = DataGate({"data_gate": cfg, "memory": {"vault_path": ""}}, log_fn=lambda *a, **k: None)
    for provider in PROVIDERS:
        for task_type in TASK_TYPES:
            try:
                gate.apply(provider, "m", task_type, [{"role": "user", "content": "Wie spät ist es?"}], None)
                new = ("gesendet", None)
            except GateBlocked as exc:
                new = ("geblockt", str(exc))
            assert new == old_outcome(gate, provider, task_type), (cfg, provider, task_type)
    rules = {line["rule_id"] for line in audit_lines()}
    assert rules <= {"data_gate.off", "data_gate.pass", "data_gate.blocked"}
    assert all(line["action"] == "model.call" and line["context"] == "personal" for line in audit_lines())


def test_file_access_gives_the_same_results_as_before(tmp_path):
    read_only = {"file_access": {"folders": [{"path": str(tmp_path), "write": False, "cloud": False}]}}
    writable = {"file_access": {"folders": [{"path": str(tmp_path), "write": True, "cloud": False}]}}
    assert pe.decide(req(), checks=(pe.file_check(read_only, tmp_path),), audit=False).allowed
    assert pe.decide(req(), checks=(pe.file_check(read_only, tmp_path, write=True),),
                     audit=False).rule_id == "file_access.read_only"
    assert pe.decide(req(), checks=(pe.file_check(writable, tmp_path, write=True),), audit=False).allowed
    assert pe.decide(req(), checks=(pe.file_check(writable, tmp_path.parent),), audit=False).rule_id == "file_access.none"

    with pytest.raises(code_agent.CodeAgentError):
        code_agent.CodeSession(tmp_path, {}, None, None, confirm=lambda _c: True, emit=lambda _e: None)
    session = code_agent.CodeSession(tmp_path, read_only, None, None, confirm=lambda _c: True, emit=lambda _e: None)
    assert "nicht freigegeben" in session._change(tmp_path / "a.txt", "neu")
    assert not (tmp_path / "a.txt").exists()
    assert [(line["action"], line["decision"]) for line in audit_lines()] == [
        ("file.open", pe.DENY), ("file.open", pe.ALLOW), ("file.write", pe.DENY)]


@pytest.mark.parametrize("wallet, expected", [("pay", pe.ALLOW), ("ask", pe.ASK), ("refuse", pe.DENY),
                                               ("unsinn", pe.DENY), (None, pe.DENY)])
def test_wallet_decisions_map_onto_the_engine(wallet, expected):
    assert pe.from_wallet(SimpleNamespace(action=wallet, reason="Grund")).action == expected


# --- Audit-Protokoll ------------------------------------------------------------------------------------------

def test_audit_has_every_field_and_no_secrets(tmp_path):
    key = "sk-" + "or-v1-" + "a1b2c3d4" * 4
    pe.decide(req(resource=f"C:\\Users\\Max Muster\\geheim\\{key}", purpose=f"mit {key}", task_id="t1"))
    text = pe.AUDIT_PATH.read_text(encoding="utf-8")
    assert key not in text and "Max Muster" not in text
    entry = audit_lines()[-1]
    for field in ("at", "actor", "context", "task_id", "action", "level", "resource", "purpose", "decision",
                  "rule_id", "policy_version", "approval", "model_or_tool", "result"):
        assert field in entry
    assert entry["task_id"] == "t1" and entry["decision"] == pe.ALLOW
    assert pe.read_audit(5)[0] == entry


def test_audit_is_only_appended(tmp_path):
    for _ in range(3):
        pe.decide(req())
    first = pe.AUDIT_PATH.read_text(encoding="utf-8")
    pe.decide(req(level="admin", action="agent.save"))
    assert pe.AUDIT_PATH.read_text(encoding="utf-8").startswith(first)
    assert len(audit_lines()) == 4 and pe.read_audit(1)[0]["rule_id"] == "actor.user_only"


def test_a_failing_audit_never_changes_the_decision(tmp_path, monkeypatch):
    monkeypatch.setattr(pe, "AUDIT_PATH", tmp_path)   # ein Ordner: Anhängen schlägt fehl
    assert pe.decide(req()).allowed
    assert pe.decide(req(level="nope")).action == pe.DENY


# --- Arbeitskontext: nur freigegebene Anbieter (18.4) ---------------------------------------------------------

def work_gate(providers=("groq",), **cfg):
    return DataGate({"data_gate": cfg, "memory": {"vault_path": ""}, "contexts": {"work_providers": list(providers)}},
                    log_fn=lambda *a, **k: None)


def sends(gate, provider, task_type="chat"):
    try:
        gate.apply(provider, "m", task_type, [{"role": "user", "content": "Wie spät ist es?"}], None)
        return True
    except GateBlocked:
        return False


def test_without_a_scope_everything_stays_in_the_personal_context():
    assert pe.current_scope() == ("personal", ())                  # Gespräch und Stimme (ADR 0001)
    with pe.context_scope("work", [" Groq ", ""]):
        assert pe.current_scope() == ("work", ("groq",))
        with pe.context_scope("personal"):
            assert pe.current_scope() == ("personal", ())
        assert pe.current_scope() == ("work", ("groq",))
    assert pe.current_scope() == ("personal", ())
    assert pe.work_providers({"contexts": {"work_providers": ["Groq", "groq", " gemini "]}}) == ("groq", "gemini")
    assert pe.work_providers({"contexts": {"work_providers": "groq"}}) == ("groq",)
    assert pe.work_providers({"contexts": {"work_providers": 5}}) == () == pe.work_providers(None)


def test_work_lets_only_a_model_call_to_an_approved_provider_out():
    call = dict(context_id="work", level="external", action="model.call", resource="groq/m")
    assert pe.decide(req(**call, provider="groq"), audit=False).rule_id == "context.work.external"
    assert pe.decide(req(**call, provider="Groq"), allowed_providers=("groq",), audit=False).allowed
    assert pe.decide(req(**call, provider="openrouter"), allowed_providers=("groq",),
                     audit=False).rule_id == "context.work.external"
    assert pe.decide(req(**call, provider=""), allowed_providers=("groq",), audit=False).action == pe.DENY
    # jede andere Außenwirkung bleibt im Arbeitskontext gesperrt, auch mit Freigabe
    assert pe.decide(req(context_id="work", level="external", action="probe", provider="groq"),
                     allowed_providers=("groq",), audit=False).rule_id == "context.work.external"
    # die Freigabe öffnet nie die Schleuse: deren Prüfung gilt danach weiter
    deny = lambda _r: (pe.DENY, "Schleuse", "data_gate.blocked")  # noqa: E731
    assert pe.decide(req(**call, provider="groq"), checks=(deny,), allowed_providers=("groq",),
                     audit=False).rule_id == "data_gate.blocked"


def test_work_needs_the_approval_at_start_and_now_even_with_the_gate_off():
    open_gate = {"allow_conversation": True}
    assert sends(work_gate(**open_gate), "gemini")                    # persönlich: wie bisher
    with pe.context_scope("work", ["groq"]):
        assert sends(work_gate(**open_gate), "groq")
        assert not sends(work_gate(**open_gate), "gemini")             # nicht freigegeben
        assert not sends(work_gate(providers=(), **open_gate), "groq")  # inzwischen zurückgezogen: sofort
        assert not sends(work_gate(providers=(), enabled=False), "groq")  # Schleuse aus öffnet Work nicht
        assert sends(work_gate(enabled=False), "groq")
    with pe.context_scope("work", []):                                  # beim Start nicht freigegeben
        assert not sends(work_gate(**open_gate), "groq")                # später freigegeben: nie rückwirkend
    with pe.context_scope("work", ["openrouter"]):
        assert not sends(work_gate(providers=("openrouter",)), "openrouter")   # Gespräch nur zu Groq (Schleuse)
    work = [line for line in audit_lines() if line["context"] == "work"]
    assert work and {line["rule_id"] for line in work} <= {"context.work.external", "data_gate.pass",
                                                         "data_gate.off", "data_gate.blocked"}
    assert any(line["rule_id"] == "context.work.external" for line in work)


def test_work_never_takes_the_memory_along(tmp_path):
    (tmp_path / "Fakten").mkdir()
    (tmp_path / "Fakten" / "trinity-fakten.md").write_text("- Hat am Dienstag einen Termin beim Kardiologen\n",
                                                          encoding="utf-8")
    gate = DataGate({"data_gate": {"conversation_memory": True}, "memory": {"vault_path": str(tmp_path)},
                     "contexts": {"work_providers": ["groq"]}}, log_fn=lambda *a, **k: None)
    message = [{"role": "user", "content": "Hat am Dienstag einen Termin beim Kardiologen"}]
    assert "Kardiologen" in gate.apply("groq", "m", "chat", message, "Du bist Trinity.").messages[0]["content"]
    with pe.context_scope("work", ["groq"]):
        passed = gate.apply("groq", "m", "chat", message, "Du bist Trinity.")
    assert "Kardiologen" not in passed.messages[0]["content"] and passed.system_prompt != "Du bist Trinity."


# --- Code-Module (Marketplace Schritt 7): Akteur module:<id>, nur bekannte Aktionen, nie Freigeben/Verwalten ---

def test_a_module_actor_with_namespace_is_known():
    decision = pe.decide(req(actor="module:acme.lab.reader", action="file.open"), audit=False)
    assert decision.action == pe.ALLOW


@pytest.mark.parametrize("level", ["approve", "admin"])
def test_a_module_never_approves_or_administers(level, monkeypatch):
    monkeypatch.setitem(pe.ACTION_LEVELS, "probe.grant", level)   # heute hat keine Aktion diese Stufen
    decision = pe.decide(req(actor="module:acme.lab", level=level, action="probe.grant"), audit=False)
    assert (decision.action, decision.rule_id) == (pe.DENY, "actor.user_only")


def test_a_module_may_only_ask_for_known_actions():
    decision = pe.decide(req(actor="module:acme.lab", level="read", action="probe"), audit=False)
    assert (decision.action, decision.rule_id) == (pe.DENY, "module.unknown_action")
    assert pe.decide(req(actor="trinity", level="read", action="probe"), audit=False).action == pe.ALLOW


def test_module_actions_have_fixed_levels():
    assert {a: pe.ACTION_LEVELS[a] for a in ("net.fetch", "hardware.use", "notify.user")} == {
        "net.fetch": "external", "hardware.use": "tool_run", "notify.user": "task_write"}
    sneaky = pe.decide(req(actor="module:acme.lab", level="read", action="net.fetch"), audit=False)
    assert sneaky.rule_id == "engine.level_mismatch"
    at_work = pe.decide(req(context_id="work", actor="module:acme.lab", level="external", action="net.fetch"),
                        audit=False)
    assert (at_work.action, at_work.rule_id) == (pe.DENY, "context.work.external")
