"""Eingebaute Agenten über ihren Vertrag (28.1, Schritt 19): research, learn, goals, code und self_dev fragen an der
Datenschleuse als `agent:<id>` mit ihrem Vertrag. Sie dürfen genau das, was vorher "trinity" durfte — nicht mehr und
nicht weniger —, und ein ausgeschalteter Agent bekommt nichts."""
from __future__ import annotations

import asyncio
import inspect
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.agents import code_agent
from backend.agents.goal_agent import GoalAgent
from backend.agents.learn_agent import LearnAgent
from backend.agents.web_research_agent import WebResearchAgent
from backend.services import agent_registry as ar
from backend.services import code_gen_service as cgs
from backend.services import policy_engine as pe
from backend.services import specialists
from backend.services.cloud_llm_service import PROVIDERS
from backend.services.data_gate import DataGate, GateBlocked

FULL = {"web_research": {"enabled": True}, "learn": {"enabled": True}, "goal_engine": {"enabled": True},
        "code_agent": {"enabled": True}, "self_dev": {"enabled": True}, "memory": {"vault_path": ""},
        "specialists": {"enabled": True, "roles": {"code": {"enabled": True}}}}
AGENTS = ("research", "learn", "goals", "code", "self_dev")
GATES = ({}, {"allow_conversation": True}, {"enabled": False})
TASKS = ("chat", "learn", "goal_review", "code", "research")


@pytest.fixture(autouse=True)
def no_live_settings(monkeypatch):
    monkeypatch.setattr(ar, "_settings_source", None)      # nie die echte settings.json


def gate(cfg=None, settings=None, **extra):
    return DataGate({**(settings or FULL), "data_gate": dict(cfg or {}), **extra}, log_fn=lambda *a, **k: None)


def sends(data_gate, provider, task_type="chat"):
    try:
        data_gate.apply(provider, "m", task_type, [{"role": "user", "content": "Wie spät ist es?"}], None)
        return True
    except GateBlocked:
        return False


def model_call(actor, provider, task_type, resource=None):
    return pe.PolicyRequest("personal", actor, "external", "model.call", resource or f"{provider}/m",
                            provider=provider, purpose=task_type)


def audit_lines():
    path = Path(pe.AUDIT_PATH)
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] \
        if path.exists() else []


def test_builtin_agents_may_exactly_what_trinity_may_at_the_gate():
    """Vergleich vor dem Anschluss: für jeden Agenten, jede Schleusen-Einstellung, jeden Anbieter und jede Aufgabe
    entscheidet die Policy Engine mit Vertrag genauso wie bisher als "trinity"."""
    seen = set()
    for agent_id in AGENTS:
        contract = ar.contract(FULL, agent_id)
        assert contract["status"] == "active"
        for cfg in GATES:
            data_gate = gate(cfg)
            for provider in PROVIDERS:
                for task_type in TASKS:
                    checks = (pe.gate_check(data_gate, task_type),)
                    as_agent = pe.decide(model_call(f"agent:{agent_id}", provider, task_type), checks=checks,
                                         agent=contract, audit=False)
                    as_trinity = pe.decide(model_call("trinity", provider, task_type), checks=checks, audit=False)
                    assert (as_agent.action, as_agent.rule_id) == (as_trinity.action, as_trinity.rule_id), \
                        (agent_id, cfg, provider, task_type)
                    seen.add(as_agent.action)
    assert {pe.ALLOW, pe.DENY} <= seen                         # der Vergleich deckt beides ab


def test_the_gate_lets_agents_through_like_before_and_logs_them_by_name():
    for cfg in GATES:
        data_gate = gate(cfg)
        for provider in ("groq", "openrouter", "gemini", "perplexity"):
            for task_type in ("chat", "learn", "code"):
                before = sends(data_gate, provider, task_type)
                for agent_id in AGENTS:
                    with pe.agent_scope(agent_id):
                        assert sends(data_gate, provider, task_type) == before, (agent_id, cfg, provider, task_type)
    actors = {line["actor"] for line in audit_lines()}
    assert {"trinity", *(f"agent:{a}" for a in AGENTS)} <= actors


def test_a_switched_off_or_unknown_agent_gets_nothing():
    data_gate = gate({"allow_conversation": True}, {**FULL, "web_research": {"enabled": False}})
    assert sends(data_gate, "groq")                            # Trinity selbst: wie bisher
    with pe.agent_scope("research"):
        assert not sends(data_gate, "groq")
    with pe.agent_scope("unbekannt"):
        assert not sends(data_gate, "groq")
    rules = {(line["actor"], line["rule_id"]) for line in audit_lines()}
    assert {("agent:research", "agent.inactive"), ("agent:unbekannt", "agent.no_contract")} <= rules


def test_contracts_follow_the_switch_without_a_restart():
    data_gate = gate({"allow_conversation": True})
    with pe.agent_scope("research"):
        assert sends(data_gate, "groq")
        ar.set_settings_source(lambda: {**FULL, "web_research": {"enabled": False}})
        assert not sends(data_gate, "groq")                    # Schalter aus: gilt sofort
        ar.set_settings_source(lambda: 1 / 0)
        assert sends(data_gate, "groq")                        # unlesbar: die Momentaufnahme gilt
        ar.set_settings_source(lambda: "kaputt")
        assert sends(data_gate, "groq")
    ar.set_settings_source(None)
    assert ar.contract(FULL, "research")["status"] == "active"


def test_in_work_workflows_only_the_research_agent_may_go_out():
    data_gate = gate({"allow_conversation": True}, contexts={"work_providers": ["groq"]})
    with pe.context_scope("work", ["groq"]):
        assert sends(data_gate, "groq")
        with pe.agent_scope("research"):                       # Work-Workflows recherchieren (main.py)
            assert sends(data_gate, "groq")
        for agent_id in ("learn", "goals", "code", "self_dev"):
            with pe.agent_scope(agent_id):
                assert not sends(data_gate, "groq")
    assert any(line["rule_id"] == "agent.context" for line in audit_lines())


def test_the_code_specialist_reaches_only_its_provider_and_model():
    def call(contract, provider, model="m"):
        return pe.decide(model_call("agent:specialist-code", provider, "code", f"{provider}/{model}"),
                         agent=contract, audit=False)

    listed = ar.contract(FULL, "specialist-code")              # Modell aus der Liste des Anbieters
    assert listed["status"] == "active" and listed["models"] == ["openrouter/*"]
    assert call(listed, "openrouter").allowed and call(listed, "groq").rule_id == "agent.model"
    fixed = ar.contract({**FULL, "specialists": {"enabled": True, "roles": {"code": {"enabled": True,
                                                                                      "model": " x "}}}},
                        "specialist-code")
    assert fixed["models"] == ["openrouter/x"]
    assert call(fixed, "openrouter", "x").allowed and call(fixed, "openrouter", "y").rule_id == "agent.model"
    off = ar.contract({**FULL, "specialists": {"enabled": False, "roles": {"code": {"enabled": True}}}},
                      "specialist-code")
    assert call(off, "openrouter").rule_id == "agent.inactive"


def test_agent_scope_nests_and_wildcards_exist_only_in_builtin_contracts():
    assert pe.current_agent() is None
    with pe.agent_scope("self_dev"):
        with pe.agent_scope("specialist-code"):
            assert pe.current_agent() == "specialist-code"
        assert pe.current_agent() == "self_dev"
    with pe.agent_scope("  "):
        assert pe.current_agent() is None
    assert pe.current_agent() is None
    assert pe._model_listed("groq/m", ["groq/*"]) and pe._model_listed("groq/m", ["groq/m"])
    assert not pe._model_listed("openrouter/m", ["groq/*"])
    assert not pe._model_listed("", ["/*"]) and not pe._model_listed("groq/m", None)
    contract, _ = ar.validate({"name": "Eigener", "models": ["groq/*", "groq/m", "*"]})
    assert contract["models"] == ["groq/m"]                    # eigene Verträge nennen Modelle einzeln
    assert not any(m.endswith("/*") for m in ar.catalog(FULL)["models"])
    assert all(f"{p}/*" in ar.contract(FULL, "research")["models"] for p in PROVIDERS)
    assert ar.contract(FULL, "trinity")["models"] == list(ar.LOCAL_MODELS)


# --- die Aufrufstellen fragen als ihr Agent ----------------------------------------------------------------

def recording(seen, text="Zusammenfassung"):
    def ask(*_args, **_kwargs):
        seen.append(pe.current_agent())
        return {"text": text, "source": "ollama-qwen2.5:7b"}
    return ask


def test_research_and_learn_ask_as_themselves():
    seen = []
    router = MagicMock()
    router.ask.side_effect = recording(seen)
    research = WebResearchAgent({}, vision_service=MagicMock(enabled=True), memory_service=None, windows_agent=None,
                                model_router=router)
    assert research._summarize("Thema", "Funde") == "Zusammenfassung"
    learn = LearnAgent({}, router, SimpleNamespace(vault_path=None), web_search=MagicMock())
    asyncio.run(learn._llm(None, "sys", "prompt", 30))
    assert seen == ["research", "learn"] and pe.current_agent() is None


def test_self_dev_asks_as_itself_and_the_specialist_only_for_its_cloud_call(tmp_path, monkeypatch):
    monkeypatch.setattr(cgs, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(specialists, "data_gate_active", lambda *a, **k: True)
    target = tmp_path / "backend" / "services" / "foo.py"
    target.parent.mkdir(parents=True)
    target.write_text("def foo():\n    return 1\n", encoding="utf-8")
    seen = []
    cloud = MagicMock()
    cloud.is_usable.return_value = True
    cloud.call_sync.side_effect = lambda *a, **k: seen.append(("cloud", pe.current_agent())) or {"text": ""}
    local = MagicMock()
    local.ask.side_effect = lambda *a, **k: seen.append(("local", pe.current_agent())) or {
        "text": "FUNKTION: foo\ndef foo():\n    return 2\n", "source": "ollama-qwen2.5:7b"}
    router = specialists.CodeSpecialistRouter(local, cloud, lambda: {
        "specialists": {"enabled": True, "roles": {"code": {"enabled": True, "model": "x"}}}})
    result = cgs.CodeGenService(router).generate_patch(
        {"description": "foo() soll 2 zurückgeben", "rationale": "Test", "target_files": ["backend/services/foo.py"]})
    assert result["ok"] is True
    assert seen[:2] == [("cloud", "specialist-code"), ("local", "self_dev")]   # Rückfall wieder als self_dev


def test_goals_code_and_perplexity_calls_carry_their_agent():
    assert inspect.getsource(GoalAgent._research).count('agent_scope("goals")') == 1
    assert 'agent_scope("goals")' in inspect.getsource(GoalAgent._write_note)
    assert 'agent_scope("code")' in inspect.getsource(code_agent.ModelChain.ask)
    assert 'agent_scope("learn")' in inspect.getsource(LearnAgent._ask_perplexity)
