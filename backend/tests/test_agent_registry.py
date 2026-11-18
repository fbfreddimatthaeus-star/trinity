"""Agentenverwaltung (27.3, 28.1): Verträge anlegen, versionieren, kopieren, exportieren, wiederherstellen —
und ein Agent kann seine Berechtigungen nie selbst erweitern."""
from __future__ import annotations

import json

import pytest

from backend.services import agent_registry as ar
from backend.services import policy_engine as pe

DRAFT = {"name": "Rechercheur", "role": "Recherche", "goal": "Quellen finden", "levels": ["read", "external", "admin"],
         "models": ["groq/openai/gpt-oss-120b", "kein modell"], "tools": ["web_search", "shell"],
         "memory_areas": {"research": "write", "Fakten": "read", "Erfunden": "write", "Ziele": "delete"},
         "approvals": ["external", "approve"], "limits": {"cost_eur_per_day": 500, "runtime_min": 0}, "retries": 9}


def apply(settings, patch):
    assert patch is not None
    return {**settings, "agents": {**settings.get("agents", {}), **patch["agents"]}}


def created(settings=None):
    settings = settings or {}
    patch, message = ar.save(settings, DRAFT)
    return apply(settings, patch), message


def test_memory_access_names_every_agent_per_area_with_mode_and_status():
    """PE-5 (27.2): eingebaute und eigene Agenten, unbekannte Bereiche fallen beim Speichern schon weg."""
    access = ar.area_access(created()[0])
    research = {a["id"]: a for a in access["research"]}
    assert research["rechercheur"]["mode"] == "write" and research["rechercheur"]["status"] == "paused"
    assert {"research", "learn"} <= set(research)
    assert {a["id"]: a["mode"] for a in access["Fakten"]} == {"trinity": "read", "rechercheur": "read"}
    assert "Erfunden" not in access


def test_a_new_agent_keeps_only_known_values_and_starts_paused():
    settings, message = created()
    agent = ar.custom_agents(settings)[0]
    assert "pausiert" in message and agent["status"] == "paused" and agent["version"] == 1
    assert agent["id"] == "rechercheur" and agent["origin"] == "eigen" and agent["owner"] == "Nutzer"
    assert agent["levels"] == ["read", "external"]                 # admin nie im Vertrag
    assert agent["models"] == ["groq/openai/gpt-oss-120b"] and agent["tools"] == ["web_search"]
    assert agent["memory_areas"] == {"research": "write", "Fakten": "read"}
    assert agent["approvals"] == ["external"]
    assert agent["limits"] == {"cost_eur_per_day": 100, "runtime_min": 1} and agent["retries"] == 5


def test_builtin_agents_are_listed_and_read_only():
    ids = {a["id"] for a in ar.builtin_agents({})}
    assert {"trinity", "research", "code", "self_dev", "specialist-fast"} <= ids
    patch, message = ar.save({}, {**DRAFT, "id": "trinity"})
    assert patch is None and "Eingebaute" in message
    assert ar.set_status({}, "code", "paused")[0] is None
    assert ar.find({}, "specialist-fast")["status"] == "disabled"   # Spezialisten aus bis freigeschaltet


def test_memory_areas_cover_every_vault_folder():
    assert {"Fakten", "Sessions", "Kontakte", "Finanzen", "research"} <= set(ar.memory_area_names())


@pytest.mark.parametrize("actor", ["trinity", "agent:rechercheur"])
def test_an_agent_or_trinity_can_never_change_a_contract(actor):
    settings, _ = created()
    attempts = [
        ar.save(settings, {**DRAFT, "id": "rechercheur", "levels": ["read", "data_change"]}, actor=actor),
        ar.save(settings, {**DRAFT, "name": "Neu"}, actor=actor),
        ar.set_status(settings, "rechercheur", "active", actor=actor),
        ar.duplicate(settings, "rechercheur", actor=actor),
        ar.import_agent(settings, ar.export(settings, "rechercheur"), actor=actor),
    ]
    for patch, message in attempts:
        assert patch is None and "Nutzer" in message


def test_every_change_is_a_new_version_and_can_be_restored():
    settings, _ = created()
    patch, message = ar.save(settings, {**DRAFT, "id": "rechercheur", "goal": "Anders"})
    settings = apply(settings, patch)
    agent = ar.find(settings, "rechercheur")
    assert agent["version"] == 2 and "goal" in message and agent["history"][0]["version"] == 1
    assert ar.save(settings, {**agent})[0] is None                  # nichts geändert, keine neue Version
    patch, message = ar.restore(settings, "rechercheur", 1)
    agent = ar.find(apply(settings, patch), "rechercheur")
    assert agent["goal"] == "Quellen finden" and agent["version"] == 3 and "Version 1" in message


def test_duplicate_export_import():
    settings, _ = created()
    patch, _ = ar.duplicate(settings, "rechercheur")
    settings = apply(settings, patch)
    copy = ar.find(settings, "rechercheur-kopie")
    assert copy["origin"] == "Kopie von rechercheur" and copy["status"] == "paused" and copy["version"] == 1
    exported = ar.export(settings, "rechercheur")
    assert json.loads(exported)["trinity_agent"] == 1 and "history" not in exported
    patch, _ = ar.import_agent(settings, exported)
    imported = ar.custom_agents(apply(settings, patch))[-1]
    assert imported["origin"] == "importiert" and imported["id"] == "rechercheur-2"
    assert ar.import_agent(settings, "kein json")[0] is None
    assert ar.import_agent(settings, '{"name": "x"}')[0] is None


def test_file_write_needs_the_data_change_level():
    patch, message = ar.save({}, {"name": "Schreiber", "tools": ["file_write"], "levels": ["read"]})
    assert patch is None and "Daten ändern" in message


def test_the_test_shows_what_the_engine_really_allows():
    settings, _ = created()
    rows = {r["what"]: r["decision"] for r in ar.test(settings, "rechercheur")}
    assert set(rows.values()) == {pe.DENY}                           # pausiert: nichts
    patch, _ = ar.set_status(settings, "rechercheur", "active")
    audited = len(pe.read_audit(1000))
    rows = {r["what"]: r["decision"] for r in ar.test(apply(settings, patch), "rechercheur")}
    assert len(pe.read_audit(1000)) == audited                       # Probe schreibt kein Audit
    assert rows["Stufe Lesen"] == pe.ALLOW and rows["Stufe Verwalten"] == pe.DENY
    assert rows["Modell groq/openai/gpt-oss-120b"] == pe.ASK        # external braucht Freigabe
    assert rows["Gedächtnis research schreiben"] == pe.DENY          # data_change nicht im Vertrag
    assert rows["Gedächtnis Fakten lesen"] == pe.ALLOW
    assert rows["Gedächtnis Kontakte lesen"] == pe.DENY


def test_admin_decisions_are_audited():
    created()
    assert [e["action"] for e in pe.read_audit(5)] == ["agent.save"]
