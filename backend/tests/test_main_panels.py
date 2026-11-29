"""WebSocket-Handler der Panels in der linken HUD-Leiste (2026-09-23,
Aufgaben 1-4). Jede neue WS-Nachricht muss beantwortet werden, darf nur
Whitelist-Einstellungen ändern und nie einen Key ans HUD schicken."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.main import PANEL_SETTINGS, PANEL_WS_HANDLERS, TrinityCore
from backend.services import config, confirm_gate

TEST_KEY = bytes(range(32))     # Bestätigungsschlüssel K nur im Test-Prozess (ADR 0006, Python-Clients)


def make_core(tmp_path=None, **overrides):
    # Ohne tmp_path ein garantiert nicht existierender Pfad (test_main.py nutzt seit
    # 2026-09-26 TRINITY_TEST_VAULT aus conftest.py statt C:\nonexistent-vault-for-tests,
    # das MemoryService._write früher tatsächlich anlegte).
    vault = str(tmp_path / "vault") if tmp_path else str(Path(config.SETTINGS_PATH).parent / "kein-vault")
    settings = {
        "local_llm": {"enabled": False},
        "anthropic": {"api_key": "sk-ant-DEIN-KEY"},
        "telegram": {"bot_token": "", "chat_id": "", "allowed_user_id": ""},
        "memory": {"vault_path": vault},
        "voice_loop": {"enabled": False},
        "wake_word": {"enabled": False},
        "self_dev": {"enabled": False},
        "tts": {"engine": "pyttsx3"},
        "onboarding": {"completed": True},
        "api_providers": {"groq": {"api_key": "gsk-geheim-123456789", "enabled": True}},
    }
    settings.update(overrides)
    core = TrinityCore(settings)
    core._speak_with_interrupt = MagicMock(return_value=True)
    core.wake_word = MagicMock()
    core.broadcast = MagicMock()
    core.confirm_gate = confirm_gate.ConfirmGate(TEST_KEY)    # wie im Betrieb mit Token und K
    return core


def ask(core, payload):
    ws = MagicMock()
    ws.send = AsyncMock()
    asyncio.run(core.handle_ws_message(ws, json.dumps(payload)))
    return [json.loads(call.args[0]) for call in ws.send.call_args_list]


def hud_ws():
    """Verbindung wie das HUD (Marketplace 3b: ?client=hud, nur dort gehen kritische Aktionen)."""
    ws = MagicMock()
    ws.send = AsyncMock()
    ws.request.path = "/?token=t&client=hud"
    return ws


def ask_hud(core, payload, ws=None):
    ws = ws or hud_ws()
    ws.send.reset_mock()
    asyncio.run(core.handle_ws_message(ws, json.dumps(payload)))
    return [json.loads(call.args[0]) for call in ws.send.call_args_list]


def confirmed(core, payload, key=TEST_KEY, ws=None):
    """Kritische Aktion wie das HUD: Angebot holen, Anfrage mit Nonce (Stufe B: Gegenzeichnung mit `key`) zurück."""
    ws = ws or hud_ws()
    offer = ask_hud(core, payload, ws)[-1]
    assert offer["type"] == "confirm_offer", offer
    reply = {**offer["request"], "nonce": offer["nonce"]}
    if offer["tier"] == "B":
        reply["sig"] = confirm_gate.mac(key, "ok", offer["nonce"])
    return ask_hud(core, reply, ws)


def test_every_panel_message_type_has_a_handler_method():
    core = make_core()
    for msg_type, method in PANEL_WS_HANDLERS.items():
        assert callable(getattr(core, method, None)), f"{msg_type} -> {method} fehlt"


def test_identity_get(tmp_path):
    vault = tmp_path / "vault"
    (vault / "Fakten").mkdir(parents=True)
    (vault / "identity.md").write_text("# Trinity\nDirekt und freundlich.", encoding="utf-8")
    (vault / "Fakten" / "trinity-fakten.md").write_text("# Fakten\n\n- Nutzer heißt Frederik\n- Mag Kaffee\n", encoding="utf-8")
    reply = ask(make_core(tmp_path), {"type": "identity_get"})[0]
    assert reply["type"] == "identity_info" and reply["vault_ok"] is True
    assert reply["identity"].startswith("# Trinity") and reply["facts"] == ["Nutzer heißt Frederik", "Mag Kaffee"]


def test_settings_get_lists_only_whitelisted_keys():
    reply = ask(make_core(), {"type": "settings_get"})[0]
    assert reply["type"] == "settings_info"
    assert [s["key"] for s in reply["settings"]] == list(PANEL_SETTINGS)
    engine = next(s for s in reply["settings"] if s["key"] == "tts.engine")
    assert engine["options"] == ["piper", "pyttsx3", "xtts"]   # Piper seit 2026-11-09


def test_settings_update_writes_settings_json_and_applies_live():
    core = make_core()
    reply = ask(core, {"type": "settings_update", "key": "ui.show_token_count", "value": True})[0]
    assert reply == {"type": "settings_saved", "key": "ui.show_token_count", "value": True, "ok": True,
                     "restart_needed": False, "message": "Gespeichert."}
    assert json.loads(Path(config.SETTINGS_PATH).read_text(encoding="utf-8"))["ui"]["show_token_count"] is True
    assert core.show_token_count is True


def test_settings_update_for_restart_only_setting_says_so():
    reply = ask(make_core(), {"type": "settings_update", "key": "voice_loop.enabled", "value": False})[0]
    assert reply["ok"] is True and reply["restart_needed"] is True and "Neustart" in reply["message"]


def test_navigation_v2_is_on_by_default_and_saves_without_backend_restart():
    # Produktreife Schritt 2 (Zieldatei 53): das HUD lädt nach settings_saved selbst neu; Standard an seit 2026-11-25
    core = make_core()
    listed = next(s for s in ask(core, {"type": "settings_get"})[0]["settings"] if s["key"] == "ui.navigation_v2")
    assert listed["value"] is True
    reply = ask(core, {"type": "settings_update", "key": "ui.navigation_v2", "value": False})[0]
    assert reply["ok"] is True and reply["value"] is False and reply["restart_needed"] is False
    assert json.loads(Path(config.SETTINGS_PATH).read_text(encoding="utf-8"))["ui"]["navigation_v2"] is False


@pytest.mark.parametrize("payload", [
    {"key": "anthropic.api_key", "value": "sk-ant-evil"},       # nicht auf der Whitelist
    {"key": "memory.vault_path", "value": "C:\\"},
    {"key": "tts.engine", "value": "evil"},                     # kein erlaubter Wert
    {"key": "proactive.enabled", "value": "true"},              # String statt bool
])
def test_settings_update_rejects_anything_else(payload):
    reply = ask(make_core(), {"type": "settings_update", **payload})[0]
    assert reply["ok"] is False
    assert not Path(config.SETTINGS_PATH).exists()


def test_memory_get_counts_notes_and_skips_hidden_folders(tmp_path):
    vault = tmp_path / "vault"
    (vault / "Sessions").mkdir(parents=True)
    (vault / "Sessions" / "HEUTE.md").write_text("**User:** hi\n**Trinity:** hallo\n", encoding="utf-8")
    (vault / ".trash").mkdir()
    (vault / ".trash" / "alt.md").write_text("x", encoding="utf-8")
    reply = ask(make_core(tmp_path), {"type": "memory_get"})[0]
    assert reply["type"] == "memory_info" and reply["session_messages"] == 2
    assert reply["folders"] == [{"name": "Sessions", "notes": 1}]
    assert all(".trash" not in n["path"] for n in reply["recent_notes"])


def test_open_vault_folder_only_opens_folders_inside_the_vault(tmp_path):
    (tmp_path / "vault" / "Skills" / "rust").mkdir(parents=True)
    core = make_core(tmp_path)
    core.control_service.open_file = MagicMock(return_value=True)
    assert ask(core, {"type": "open_vault_folder", "path": "Skills/rust"})[0]["ok"] is True
    assert ask(core, {"type": "open_vault_folder", "path": "..\\.."})[0]["ok"] is False
    assert ask(core, {"type": "open_vault_folder", "path": "C:\\Windows"})[0]["ok"] is False
    assert core.control_service.open_file.call_count == 1


def test_notices_get_returns_active_and_recent():
    core = make_core()
    core.notice("ollama_down", "Ollama aus", level="warning", sticky=True)
    core.notice("kurz", "Nur ein Hinweis")
    reply = ask(core, {"type": "notices_get"})[0]
    assert [n["code"] for n in reply["active"]] == ["ollama_down"]
    assert [n["code"] for n in reply["recent"]] == ["kurz", "ollama_down"]


def test_privacy_get_summarizes_the_data_gate_without_keys_or_private_terms(tmp_path):
    """Anhang E.1 (2026-11-13): Privacy-Panel liest nur — Betriebsmodell, Ziele je Datenklasse, Dienste nach außen."""
    core = make_core(tmp_path, data_gate={"private_terms": ["Geheimprojekt Kolibri"], "conversation_memory": False},
                     setup={"operating_mode": "local"})
    reply = ask(core, {"type": "privacy_get"})[0]
    assert reply["type"] == "privacy_info"
    assert reply["operating_mode"] == "local" and reply["cloud_active"] == []   # Lokal: nichts geht hinaus
    # nie gewählt (2026-11-14): kein „Lokal“ vortäuschen — Groq mit Key und an darf dann hinaus
    unset_core = make_core(tmp_path)
    unset_core.cloud.sdk_available = lambda name: True
    unset = ask(unset_core, {"type": "privacy_get"})[0]
    assert unset["operating_mode"] == "" and unset["cloud_active"] == ["Groq"]
    assert reply["gate_enabled"] is True and reply["conversation_memory"] is False
    classes = {c["label"]: c for c in reply["classes"]}
    assert classes["Gespräche"]["providers"] == ["groq"] and "ohne Gedächtnis" in classes["Gespräche"]["note"]
    assert classes["Ganze Repositories"]["providers"] == ["gemini"]
    assert classes["Selbstentwicklung (Code)"]["providers"] is None   # jeder Anbieter, aber bereinigt
    assert {o["label"]: o["on"] for o in reply["outbound"]}["Telegram"] is False
    dumped = json.dumps(reply)
    assert "gsk-geheim" not in dumped and "Kolibri" not in dumped


def test_privacy_open_doc_opens_only_datenschutz_md():
    core = make_core()
    core.control_service.open_file = MagicMock(return_value=True)
    reply = ask(core, {"type": "privacy_open_doc", "path": "C:\\Windows\\notepad.exe"})[0]
    assert reply == {"type": "privacy_doc_opened", "ok": True}
    assert core.control_service.open_file.call_args.args[0] == str(config.PROJECT_ROOT / "DATENSCHUTZ.md")


def test_providers_get_never_contains_a_key():
    replies = ask(make_core(), {"type": "providers_get"})
    assert replies[0]["type"] == "providers_info"
    assert "gsk-geheim" not in json.dumps(replies)
    groq = next(p for p in replies[0]["providers"] if p["name"] == "groq")
    assert groq["key_set"] is True and groq["key_hint"] == "…6789"
    assert replies[0]["routing_mode"] == "local_first"


def test_providers_reload_reads_settings_json_fresh():
    core = make_core()
    Path(config.SETTINGS_PATH).write_text(json.dumps({
        "routing_mode": "cloud_first",
        "api_providers": {"openai": {"api_key": "sk-proj-neu-12345", "enabled": True}},
    }), encoding="utf-8")
    reply = ask(core, {"type": "providers_reload"})[0]
    assert reply["routing_mode"] == "cloud_first" and core.router.routing_mode == "cloud_first"
    assert core.cloud.usable_providers() == ["openai"] or core.cloud.usable_providers() == []  # je nach SDK
    assert core.router.llm is core.llm


def test_provider_test_rejects_unknown_provider_and_reports_missing_key():
    core = make_core()
    assert ask(core, {"type": "provider_test", "provider": "evil"})[0]["ok"] is False
    reply = ask(core, {"type": "provider_test", "provider": "mistral"})[0]
    assert reply["type"] == "provider_test_result" and reply["ok"] is False and reply["kind"] in ("no_key", "sdk_missing")


def test_provider_models_answers_with_the_list_and_never_a_key():
    """B-a (2026-09-26): Modell-Vorschläge im Models-Panel."""
    core = make_core()
    assert ask(core, {"type": "provider_models", "provider": "evil"})[0]["ok"] is False
    core.cloud.list_models = MagicMock(return_value={
        "provider": "groq", "ok": True, "models": ["llama-3.3-70b-versatile"], "configured": "llama-3.3-70b-versatile",
        "known": True, "message": "1 Modelle verfügbar."})
    reply = ask(core, {"type": "provider_models", "provider": "groq"})[0]
    assert reply["type"] == "provider_models_result" and reply["models"] == ["llama-3.3-70b-versatile"]
    core.cloud.list_models.assert_called_once_with("groq")
    assert "gsk-geheim" not in json.dumps(reply)


def test_connect_status_includes_telegram_and_dashboard():
    reply = ask(make_core(), {"type": "connect_status"})[0]
    assert reply["type"] == "connect_status" and reply["port"] == 8766
    assert reply["telegram"] == {"configured": False, "chat_id_known": False}
    assert "dashboard" in reply


def test_connect_remove_unknown_device():
    replies = ask(make_core(), {"type": "connect_remove_device", "device_id": "gibtsnicht"})
    assert replies[0] == {"type": "connect_device_removed", "device_id": "gibtsnicht", "ok": False}
    assert replies[1]["type"] == "connect_status"


def test_connect_messages_run_through_process_turn_silently():
    core = make_core()
    core.process_turn = MagicMock(return_value={"reply": "Klar.", "source": "orchestrator"})
    assert core.handle_connect_message({"name": "Handy"}, "Hallo") == "Klar."
    core.process_turn.assert_called_once_with("Hallo", speak=False)


def test_skills_get_and_learn_start_without_vault_is_honest():
    core = make_core()
    info = ask(core, {"type": "skills_get"})[0]
    assert info["type"] == "skills_info" and info["skills"] == [] and info["active_session"] is None
    started = ask(core, {"type": "learn_start", "topic": "Rust", "duration_minutes": 10, "depth": "standard"})[0]
    assert started["type"] == "learn_started" and started["ok"] is False and "Vault" in started["message"]


def test_learn_cancel_without_session():
    assert ask(make_core(), {"type": "learn_cancel"})[0] == {"type": "learn_cancelled", "ok": False}


def test_skill_handlers_with_bad_input_do_not_crash():
    core = make_core()
    assert ask(core, {"type": "skill_details", "slug": 42})[0]["ok"] is False
    assert ask(core, {"type": "skill_delete", "slug": None})[0]["ok"] is False
    assert ask(core, {"type": "skill_activate", "slug": "gibtsnicht", "active": True})[0]["type"] == "skills_info"


def test_a_failing_panel_handler_answers_with_panel_error():
    core = make_core()
    core._identity_info = MagicMock(side_effect=RuntimeError("kaputt"))
    reply = ask(core, {"type": "identity_get"})[0]
    assert reply == {"type": "panel_error", "request": "identity_get", "message": "Das hat nicht geklappt."}


def test_handle_user_text_adds_skill_context_to_the_system_prompt():
    core = make_core()
    core.memory.get_context = MagicMock(return_value={"combined": "IDENTITÄT"})
    core.router = MagicMock()
    core.router.skill_context_for.return_value = "[SKILL-KONTEXT: Rust — gelernt am 23.09.2026]\nOwnership"
    core.router.ask.return_value = {"text": "Antwort", "source": "ollama-qwen2.5:14b"}
    core.handle_user_text("Was ist Ownership in Rust?")
    system_prompt = core.router.ask.call_args_list[0].args[0]  # danach folgt ggf. die Sitzungs-Komprimierung
    assert system_prompt.startswith("IDENTITÄT\n\n[SKILL-KONTEXT: Rust")
    assert "WICHTIG: Deine Antwort wird laut vorgelesen" in system_prompt


# ---- B4 (2026-09-26): Diagnose-Paket aus dem Settings-Panel ----
def test_diagnostics_create_builds_a_bundle_and_says_what_is_left_out():
    core = make_core()
    reply = ask(core, {"type": "diagnostics_create"})[0]
    assert reply["type"] == "diagnostics_result" and reply["ok"] is True
    assert reply["path"].endswith(".zip") and "ohne API-Keys" in reply["message"]
    from backend.services import diagnostics_service
    assert str(diagnostics_service.OUTPUT_DIR) in reply["path"]           # im Test-Sandkasten, nie im Projekt


def test_diagnostics_can_be_switched_off():
    core = make_core(diagnostics={"enabled": False})
    reply = ask(core, {"type": "diagnostics_create"})[0]
    assert reply == {"type": "diagnostics_result", "ok": False,
                     "message": "Das Diagnose-Paket ist ausgeschaltet (diagnostics.enabled)."}


def test_diagnostics_open_only_opens_the_bundle_folder():
    from backend.services import diagnostics_service
    core = make_core()
    core.control_service = MagicMock()
    core.control_service.open_file.return_value = True
    diagnostics_service.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    reply = ask(core, {"type": "diagnostics_open", "path": "C:\\Windows\\System32\\calc.exe"})[0]
    assert reply == {"type": "diagnostics_opened", "ok": True}
    core.control_service.open_file.assert_called_once_with(str(diagnostics_service.OUTPUT_DIR))


# ---- Vorschlag a (2026-11-16): Antwort-Traces im Bereich Verlauf ----
def _answered_core(**overrides):
    core = make_core(**overrides)
    core.memory.get_context = MagicMock(return_value={"combined": "IDENTITÄT"})
    core.router = MagicMock()
    core.router.skill_context_for.return_value = ""
    core.router.ask.return_value = {"text": "Geheime Antwort über Kaffee", "source": "ollama-qwen2.5:7b"}
    return core


def test_traces_get_lists_model_gate_and_duration_but_never_the_content():
    core = _answered_core()
    core.handle_user_text("Was weißt du über meinen Kaffee?")
    reply = ask(core, {"type": "traces_get"})[0]
    assert reply["type"] == "traces_info" and reply["enabled"] is True
    trace = reply["items"][0]
    assert trace["model"] == "qwen2.5:7b · lokal" and trace["where"] == "lokal"
    assert trace["gate"] == "lokal, nichts gesendet"
    assert isinstance(trace["ms"], int) and trace["ms"] >= 0 and len(trace["at"]) == 8
    assert "Kaffee" not in json.dumps(reply)


def test_traces_for_cloud_answers_name_the_gate_rule_read_only():
    core = _answered_core()
    core._record_trace("research", {"source": "cloud-groq"}, 0.0)
    trace = ask(core, {"type": "traces_get"})[0]["items"][0]
    from backend.services.data_gate import DataGate

    assert trace["where"] == "cloud" and trace["gate"].startswith("durchgelassen")
    assert DataGate.policy_for("research") in trace["gate"]


def test_traces_keep_the_newest_fifty_and_can_be_switched_off():
    core = _answered_core()
    for _ in range(60):
        core._record_trace("chat", {"source": "fallback"}, 0.0)
    items = ask(core, {"type": "traces_get"})[0]["items"]
    assert len(items) == 50 and items[0]["model"] == "Fehlertext" and items[0]["where"] == "ohne"
    off = _answered_core(ui={"answer_traces": False})
    off.handle_user_text("Hallo du")
    reply = ask(off, {"type": "traces_get"})[0]
    assert reply["enabled"] is False and reply["items"] == []
    assert not off._answer_traces



# Vorschlag c (2026-11-16): Kontext Personal/Work (ADR 0001) und Workflow-Pilot (ADR 0004).
def test_context_starts_personal_and_work_shows_only_the_folder_name(tmp_path):
    core = make_core(tmp_path, contexts={"work_dir": str(tmp_path / "geheim" / "arbeit")})
    assert ask(core, {"type": "context_get"}) == [
        {"type": "context_info", "context": "personal", "label": "Personal", "data_space": "Vault",
         "processing": "lokal auf diesem PC", "area": "", "area_label": "Allgemein", "areas": []}]
    assert ask(core, {"type": "context_set", "context": "work"}) == []
    sent = core.broadcast.call_args.args[0]
    assert sent == {"type": "context_info", "context": "work", "label": "Work", "data_space": "arbeit",
                    "processing": "lokal auf diesem PC",        # nichts freigegeben (18.4)
                    "area": "", "area_label": "Allgemein", "areas": []}
    assert core.context == "work"
    ask(core, {"type": "context_set", "context": "irgendwas"})
    assert core.context == "personal", "Unbekanntes fällt auf Personal zurück"


def test_workflows_get_and_start_refusals_answer_with_a_sentence(tmp_path):
    core = make_core(tmp_path)
    info = ask(core, {"type": "workflows_get"})[0]
    assert info == {"type": "workflows_info", "enabled": True, "context": "personal", "items": [],
                    "processing": "lokal auf diesem PC", "preview_required": False}
    assert ask(core, {"type": "workflow_start", "kind": "mail", "topic": "x"}) == [
        {"type": "workflow_error", "text": "Im Pilot gibt es nur den Recherche-Bericht."}]
    reply = ask(core, {"type": "workflow_start", "kind": "research", "topic": "Wärmepumpen"})[0]
    assert reply["type"] == "workflow_error" and "Web-Recherche ist aus" in reply["text"]
    assert ask(core, {"type": "workflow_decide", "id": "nix", "accept": True}) == [
        {"type": "workflow_error", "text": "Dieser Workflow wartet nicht auf eine Prüfung."}]
    assert ask(core, {"type": "workflow_cancel", "id": "nix"}) == [
        {"type": "workflow_error", "text": "Dieser Workflow läuft nicht mehr."}]


def test_workflow_start_runs_local_research_in_the_active_context(tmp_path):
    core = make_core(tmp_path, contexts={"work_dir": str(tmp_path / "arbeit")})
    core.web_research_agent.enabled = True
    core.web_research_agent.find_and_summarize = MagicMock(return_value={
        "summary": "Kurz.", "model": "local:qwen2.5:7b", "sources": [{"title": "A", "url": "https://example.org/a"}]})
    ask(core, {"type": "context_set", "context": "work"})
    reply = ask(core, {"type": "workflow_start", "kind": "research", "topic": "Marktüberblick"})[0]
    assert reply["type"] == "workflow_started" and reply["item"]["context"] == "work"
    task_id = core.workflows._items[reply["item"]["id"]]["task_id"]
    assert core.task_manager.wait(task_id, 5) is not None
    assert core.web_research_agent.find_and_summarize.call_args.kwargs == {"local_only": True}
    item = ask(core, {"type": "workflows_get"})[0]["items"][0]
    assert item["status"] == "review" and item["report"].startswith("Workflows/")
    assert list((tmp_path / "arbeit" / "Workflows").glob("*.md"))
    assert not (tmp_path / "vault" / "Workflows").exists()
    broadcasts = [c.args[0] for c in core.broadcast.call_args_list if c.args[0].get("type") == "workflows_info"]
    assert broadcasts and broadcasts[-1]["items"][0]["status"] == "review"
    ask(core, {"type": "workflow_decide", "id": item["id"], "accept": True})
    assert ask(core, {"type": "workflows_get"})[0]["items"][0]["status"] == "completed"


def test_function_test_answers_with_checks_and_can_be_switched_off(tmp_path):
    core = make_core(tmp_path)
    (tmp_path / "vault").mkdir(exist_ok=True)
    model = core.router.primary_model
    core.local.health = MagicMock(return_value={"enabled": True, "reachable": True, "models": [model]})
    core.local.ask = MagicMock(return_value="bereit")
    core.stt.input_available = True
    reply = ask(core, {"type": "function_test"})[0]
    assert reply["type"] == "function_test_result" and reply["ready"] is True
    assert [c["id"] for c in reply["checks"]] == ["ollama", "model", "voice", "microphone", "vault"]
    assert core.local.ask.call_count == 1 and str(tmp_path) not in json.dumps(reply)
    off = make_core(tmp_path, setup={"function_test": False})
    off.local.ask = MagicMock()
    assert ask(off, {"type": "function_test"}) == [
        {"type": "function_test_result", "checks": [], "ready": True, "skipped": True}]
    off.local.ask.assert_not_called()


def test_agents_panel_saves_tests_and_audits_through_the_policy_engine():
    """27.3, 28.1 (2026-11-18): anlegen, aktivieren, testen, exportieren — jede Änderung im Audit-Protokoll."""
    core = make_core()
    info = ask(core, {"type": "agents_get"})[0]
    assert info["type"] == "agents_info" and info["enabled"] is True
    assert {"trinity", "code"} <= {a["id"] for a in info["agents"]} and info["catalog"]["levels"]
    saved = ask(core, {"type": "agent_save", "agent": {"name": "Leser", "levels": ["read"],
                                                         "memory_areas": {"Fakten": "read"}}})[0]
    assert saved["ok"] is True and "Leser" in saved["message"]
    assert json.loads(Path(config.SETTINGS_PATH).read_text(encoding="utf-8"))["agents"]["custom"][0]["id"] == "leser"
    assert ask(core, {"type": "agent_op", "op": "status", "id": "leser", "status": "active"})[0]["ok"] is True
    # PE-5 (27.2): der Memory Explorer nennt je Bereich die Agenten mit Zugriff laut Vertrag
    vault = {"ok": True, "categories": [{"name": "Fakten", "notes": 1}, {"name": "Leer", "notes": 0}]}
    with patch("backend.services.memory_explorer.explore", return_value=vault):
        areas = {c["name"]: c["agents"] for c in ask(core, {"type": "memory_explore"})[0]["categories"]}
    assert {"id": "leser", "name": "Leser", "mode": "read", "status": "active"} in areas["Fakten"]
    assert areas["Leer"] == []
    rows ={r["what"]: r["decision"] for r in ask(core, {"type": "agent_op", "op": "test", "id": "leser"})[0]["rows"]}
    assert rows["Gedächtnis Fakten lesen"] == "allow" and rows["Stufe Daten ändern"] == "deny"
    assert '"trinity_agent": 1' in ask(core, {"type": "agent_op", "op": "export", "id": "leser"})[0]["json"]
    assert ask(core, {"type": "agent_op", "op": "status", "id": "code", "status": "paused"})[0]["ok"] is False
    audit = ask(core, {"type": "audit_get"})[0]
    assert [e["action"] for e in audit["entries"]][:2] == ["agent.status", "agent.save"]
    off = make_core(agents={"enabled": False})
    assert ask(off, {"type": "agent_save", "agent": {"name": "X"}})[0]["ok"] is False


def test_audit_panel_lists_key_accesses_separately(_fake_credentials):
    """30.3 (Schritt 24): Schlüsselzugriffe in eigener Liste — 40 davon verdrängen die letzte Entscheidung nicht."""
    from backend.services import keystore, policy_engine as pe

    core = make_core()
    pe.record(pe.PolicyRequest("personal", "agent:leser", "read", "agent.status"), pe.PolicyDecision(pe.ALLOW, "", "r"))
    for i in range(40):
        assert keystore.store("api_providers.groq.api_key", f"gsk_geheim{i}")
    audit = ask(core, {"type": "audit_get"})[0]
    assert audit["entries"][0]["action"] == "agent.status"
    assert not any(e["action"].startswith("key.") for e in audit["entries"])
    assert len(audit["keys"]) == 10 and {e["action"] for e in audit["keys"]} == {"key.write"}
    assert audit["keys"][0]["resource"] == "api_providers.groq.api_key"
    assert audit["keys"][0]["actor"] == "dienst:test_main_panels"
    assert "gsk_geheim" not in json.dumps(audit)


def test_agents_panel_runs_a_custom_agent_on_button_press():
    """Schritt 20 (27.3, 28.1): „Starten“ läuft als Aufgabe, das Ergebnis kommt als agent_runs und in agents_info."""
    core = make_core()
    core.local.ask = MagicMock(return_value="Drei Punkte.")
    ask(core, {"type": "agent_save", "agent": {"name": "Leser", "levels": ["read"], "models": ["ollama/qwen2.5:7b"],
                                               "goal": "Fasse zusammen."}})
    ask(core, {"type": "agent_op", "op": "status", "id": "leser", "status": "active"})
    reply = ask(core, {"type": "agent_op", "op": "run", "id": "leser", "input": "Was steht an?"})[0]
    assert reply["type"] == "agent_run" and reply["ok"] is True and "läuft" in reply["message"]
    for _ in range(100):
        if "leser" in core.agent_runner.runs():
            break
        time.sleep(0.05)
    run = core.agent_runner.runs()["leser"]
    assert run["status"] == "completed" and run["text"] == "Drei Punkte." and run["origin"] == "Knopfdruck"
    assert core.local.ask.call_args.args[0] == "qwen2.5:7b"
    assert ask(core, {"type": "agents_get"})[0]["runs"]["leser"]["model"] == "ollama/qwen2.5:7b"
    log = ask(core, {"type": "agents_get"})[0]["run_log"]["leser"][0]        # Schritt 23 (28.5)
    assert log["status"] == "completed" and log["acceptance"] == "none" and "text" not in log
    assert ask(core, {"type": "agent_op", "op": "run", "id": "code"})[0]["ok"] is False
