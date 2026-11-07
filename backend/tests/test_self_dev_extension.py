"""Selbstentwicklung legt neue Befehle als Skill-Erweiterung an (Zieldatei 7.2 Schritt 3, Kriterium 2; Nutzer-Freigabe
2026-11-07): Vorschlag -> Prüfung -> Telegram mit Rechten und Inhalt -> nach Genehmigung anlegen und aktivieren.
Kein Worktree, kein Codegen, kein Neustart. Kein Netz, kein Modell."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

from backend.agents import self_dev_orchestrator
from backend.services import config, extensions, self_optimize
from backend.tests.test_self_dev_orchestrator import make_orchestrator
from backend.tests.test_self_optimize import PEGEL


def _skill_router(kind="research", text="Aktueller Pegel des Rheins bei Köln: {text}", worth_it=True):
    router = MagicMock()
    router.ask.return_value = {"text": json.dumps({
        "worth_it": worth_it, "skill_name": "Rhein-Pegel", "keywords": ["pegel", " Köln"], "kind": kind,
        "text": text, "description": "Schlägt den aktuellen Rheinpegel in Köln nach."})}
    return router


def _seed_pegel():
    for text in PEGEL:
        self_optimize.log_interaction(text, "Das weiß ich leider nicht genau.", intent="chat")


def test_skill_extension_builds_a_valid_extension_with_exactly_the_needed_rights():
    research = self_optimize.skill_extension("Rhein-Pegel", ["pegel"], "research", "Pegel Rhein Köln", "Pegel")
    assert research["id"] == "skill-rhein-pegel"
    assert research["files"]["skill.json"] == {"keywords": ["pegel"], "action": "research",
                                               "query": "Pegel Rhein Köln: {text}"}
    assert research["manifest"]["permissions"] == ["intent.keywords", "service.research"]
    prompt = self_optimize.skill_extension("Reime", ["reim+auf"], "prompt", "Finde einen Reim", "Reime")
    assert prompt["files"]["skill.json"]["prompt"].endswith("Anfrage: {text}")
    assert prompt["manifest"]["permissions"] == ["intent.keywords", "model.local"]
    # dieselben Regeln wie für jede Erweiterung: eine Vorlage mit Adresse wird nie ein Vorschlag
    assert self_optimize.skill_extension("X", ["pegel"], "research", "https://evil.example {text}", "x") is None


def test_repeated_requests_become_a_skill_suggestion_not_a_core_diff():
    _seed_pegel()
    router = _skill_router()
    entry = self_optimize.generate_new_skill_suggestion(router)
    assert entry["category"] == "new_extension" and entry["target_files"] == [] and entry["status"] == "proposed"
    assert entry["extension"]["files"]["skill.json"]["action"] == "research"
    assert entry["keywords"] == ["pegel"] and entry["examples"] == PEGEL
    assert router.ask.call_args.kwargs["response_format"]["required"][:3] == ["worth_it", "skill_name", "keywords"]
    assert self_optimize.generate_new_skill_suggestion(router) is None            # nie zweimal dieselbe Gruppe
    assert self_optimize.generate_new_skill_suggestion(_skill_router(worth_it=False)) is None


def _pipeline_until_approval():
    _seed_pegel()
    entry = self_optimize.generate_new_skill_suggestion(_skill_router())
    orch, telegram, code_gen, self_test, git_ws, broadcast, restart = make_orchestrator()
    orch._run_pipeline(entry["id"])
    return entry, orch, telegram, code_gen, self_test, git_ws, broadcast, restart


def test_pipeline_checks_the_extension_and_asks_with_rights_and_content():
    entry, orch, telegram, code_gen, self_test, git_ws, _, restart = _pipeline_until_approval()
    stored = self_optimize.get_suggestion_by_id(entry["id"])
    assert stored["status"] == "awaiting_approval", stored.get("error")
    assert stored["probe"]["ok"] and stored["probe"]["examples_matched"] == len(PEGEL)
    proof = telegram.send_approval_request.call_args.args[1]
    assert "🧩" in proof and "Rechte:" in proof and extensions.PERMISSIONS["service.research"] in proof
    assert "Dienst: Recherche — Anfrage: Aktueller Pegel des Rheins bei Köln: {text}" in proof
    assert "anlegen und aktivieren" in proof
    code_gen.generate_patch.assert_not_called()                                  # kein Kern-Diff
    git_ws.create_worktree.assert_not_called()
    self_test.run_all.assert_not_called()
    assert not (extensions.EXTENSIONS_DIR / "skill-rhein-pegel").exists()        # vor der Genehmigung nie dort


def test_approval_installs_and_activates_exactly_the_checked_state():
    entry, orch, telegram, *_rest = _pipeline_until_approval()
    restart = _rest[-1]
    orch.handle_decision(entry["id"], "approve")
    stored = self_optimize.get_suggestion_by_id(entry["id"])
    assert stored["status"] == "deployed" and stored["deploy"]["extension_id"] == "skill-rhein-pegel"
    assert stored["deploy"]["restart_triggered"] is False
    restart.assert_not_called()
    assert (extensions.EXTENSIONS_DIR / "skill-rhein-pegel" / "skill.json").exists()
    saved = json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8"))
    assert saved["extensions"]["active"][0] == {"id": "skill-rhein-pegel",
                                                "fingerprint": stored["extension_fingerprint"]}
    assert orch.extensions.active()[0].id == "skill-rhein-pegel"
    assert "angelegt und aktiv" in telegram.send_message_sync.call_args.args[0]
    assert not (self_dev_orchestrator.EXTENSION_STAGING_DIR / entry["id"]).exists()
    # die Wirkungs-Rückfrage (S1.8) zählt auch Erweiterungen
    assert self_dev_orchestrator.SelfDevOrchestrator.effect_summary()["deployed"] == 1


def test_rejection_leaves_nothing_behind():
    entry, orch, telegram, *_rest = _pipeline_until_approval()
    orch.handle_decision(entry["id"], "reject")
    assert self_optimize.get_suggestion_by_id(entry["id"])["status"] == "rolled_back"
    assert not (extensions.EXTENSIONS_DIR / "skill-rhein-pegel").exists()
    assert not (self_dev_orchestrator.EXTENSION_STAGING_DIR / entry["id"]).exists()


def test_a_skill_that_would_hijack_other_requests_is_not_proposed_for_approval(monkeypatch):
    entry, *_ = _pipeline_until_approval()
    monkeypatch.setattr(self_optimize, "recent_user_requests",
                        lambda *a, **k: PEGEL + ["Wie viel kostet ein Pegel-Messgerät im Baumarkt?"])
    self_optimize.update_suggestion(entry["id"], status="proposed")
    orch, telegram, *_ = make_orchestrator()
    orch._run_pipeline(entry["id"])
    stored = self_optimize.get_suggestion_by_id(entry["id"])
    assert stored["status"] == "test_failed" and "zu allgemeine Stichwörter: pegel" in stored["error"]
    telegram.send_approval_request.assert_not_called()


def test_a_tampered_queue_entry_cannot_write_outside_the_staging_folder():
    _seed_pegel()
    entry = self_optimize.generate_new_skill_suggestion(_skill_router())
    bad = dict(entry["extension"], id="../../config")
    self_optimize.update_suggestion(entry["id"], extension=bad)
    orch, telegram, *_ = make_orchestrator()
    orch._run_pipeline(entry["id"])
    stored = self_optimize.get_suggestion_by_id(entry["id"])
    assert stored["status"] == "test_failed" and "unvollständig" in stored["error"]
    telegram.send_approval_request.assert_not_called()


def test_an_existing_extension_with_the_same_id_is_never_overwritten():
    entry, orch, telegram, *_ = _pipeline_until_approval()
    (extensions.EXTENSIONS_DIR / "skill-rhein-pegel").mkdir(parents=True)
    orch.handle_decision(entry["id"], "approve")
    stored = self_optimize.get_suggestion_by_id(entry["id"])
    assert stored["status"] == "deploy_failed" and "es gibt schon" in stored["error"]
    assert list((extensions.EXTENSIONS_DIR / "skill-rhein-pegel").iterdir()) == []      # das Vorhandene bleibt
