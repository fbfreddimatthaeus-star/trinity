"""Modell je Aufgabenklasse im Models-Panel (Zieldatei 7.1 Kriterium 4, 2026-11-07): wählbar sind installierte
lokale Modelle und Cloud-Anbieter mit Key, soweit die Datenschleuse den Weg für die Aufgabe erlaubt."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

from backend.services import config
from backend.tests.test_main_panels import ask, make_core


def _core():
    core = make_core(api_providers={
        "groq": {"api_key": "gsk-geheim-123456789", "enabled": True},
        "gemini": {"api_key": "AIza-geheim-123456789", "enabled": True, "default_model": "gemini-flash-latest"},
    })
    core.health["models"] = ["qwen2.5:7b", "llama3.1:8b"]
    core.cloud.sdk_available = lambda name: True            # Pakete sind hier egal — es geht um Key und Schleuse
    return core


def _choices(core):
    info = ask(core, {"type": "providers_get"})[0]
    return {c["task"]: c for c in info["task_routing"]}


def _option(choice, provider, model=None):
    return next(o for o in choice["options"] if o["provider"] == provider and (model is None or o["model"] == model))


def test_every_task_class_lists_local_models_and_cloud_with_reasons():
    choices = _choices(_core())
    assert list(choices) == ["default", "quick", "reasoning", "decision", "code", "learn", "goal_planning", "research"]
    default = choices["default"]
    assert _option(default, "ollama", "llama3.1:8b")["available"]
    assert _option(default, "groq")["available"]                                # Gespräch -> Groq erlaubt (4.5)
    gemini = _option(default, "gemini")
    assert not gemini["available"] and "Gespräche" in gemini["reason"]          # Schleuse sperrt Gespräche zu Gemini
    assert _option(choices["code"], "gemini")["available"]                      # Code darf zum Code-Anbieter
    assert _option(default, "openai")["reason"] == "kein Key"
    assert "geheim" not in json.dumps(choices)                                  # nie ein Schlüssel im Panel


def test_choosing_an_available_model_is_saved_and_used_at_once():
    core = _core()
    reply = ask(core, {"type": "routing_set", "task": "reasoning", "provider": "ollama", "model": "llama3.1:8b"})
    assert reply[0]["type"] == "routing_saved" and reply[0]["ok"] is True
    saved = json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8"))
    assert saved["llm_routing"]["reasoning"] == {"provider": "ollama", "model": "llama3.1:8b"}
    assert core.router._routing_entry("reasoning") == ("llama3.1:8b", "ollama")
    assert reply[1]["type"] == "providers_info"


def test_a_blocked_or_unknown_target_is_refused():
    core = _core()
    blocked = ask(core, {"type": "routing_set", "task": "default", "provider": "gemini", "model": "gemini-flash-latest"})[0]
    assert blocked["ok"] is False and "Gespräche" in blocked["message"]
    assert ask(core, {"type": "routing_set", "task": "default", "provider": "ollama", "model": "gibtsnicht:1b"})[0]["ok"] is False
    assert ask(core, {"type": "routing_set", "task": "kaputt", "provider": "ollama", "model": "qwen2.5:7b"})[0]["ok"] is False


def test_a_missing_local_model_and_claude_without_key_are_flagged():
    core = _core()
    core.router.routing["decision"] = "mistral:7b"
    core.router.routing["research"] = "claude"
    choices = _choices(core)
    assert not choices["decision"]["available"] and "nicht installiert" in choices["decision"]["note"]
    assert "ohne Key" in choices["research"]["note"]


def test_operating_mode_local_blocks_every_external_path():
    """Security-Review 2026-11-07: „Lokal“ heißt auch kein Claude-Pfad, selbst mit gespeichertem Key."""
    from backend.services.cloud_llm_service import CloudLLMService
    from backend.services.llm_service import LLMService

    local = {"setup": {"operating_mode": "local"}, "anthropic": {"api_key": "sk-ant-api03-" + "x" * 40},
             "api_providers": {"groq": {"api_key": "gsk-geheim-123456789", "enabled": True}}}
    assert LLMService(local).configured is False
    cloud = CloudLLMService(local)
    assert cloud.provider_config("groq")["enabled"] is False and "groq" not in cloud.usable_providers()
    core = make_core(**{k: v for k, v in local.items() if k != "anthropic"})
    core.health["models"] = ["qwen2.5:7b"]
    choices = {c["task"]: c for c in ask(core, {"type": "providers_get"})[0]["task_routing"]}
    groq = next(o for o in choices["default"]["options"] if o["provider"] == "groq")
    assert not groq["available"] and "Betriebsmodell Lokal" in groq["reason"]
    assert CloudLLMService({**local, "setup": {"operating_mode": "mixed"}}).provider_config("groq")["enabled"] is True


# ---- 2026-11-07 (Kriterium 8): Wohnort und Browser ohne settings.json ----
def test_text_settings_are_validated_saved_and_applied_live():
    core = make_core()
    info = {s["key"]: s for s in ask(core, {"type": "settings_get"})[0]["settings"]}
    assert info["weather.location"]["kind"] == "text"
    # Security-Review 2026-11-07: der Browser nur aus fester Auswahl, nie ein Pfad über WebSocket
    assert info["apps.browser"]["kind"] == "choice" and info["apps.browser"]["options"] == ["", "chrome", "brave", "edge"]
    assert ask(core, {"type": "settings_update", "key": "apps.browser", "value": r"C:\Windows\System32\calc.exe"})[0]["ok"] is False
    saved = ask(core, {"type": "settings_update", "key": "weather.location", "value": "  Kassel  "})[0]
    assert saved["ok"] is True and core.weather.location == "Kassel"
    assert ask(core, {"type": "settings_update", "key": "apps.browser", "value": "brave"})[0]["ok"] is True
    assert core.settings["apps"]["browser"] == "brave"
    stored = json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8"))
    assert stored["weather"]["location"] == "Kassel" and stored["apps"]["browser"] == "brave"
    for bad in ("Kassel<script>", "x" * 81, "Zeile\nzwei"):
        assert ask(core, {"type": "settings_update", "key": "weather.location", "value": bad})[0]["ok"] is False
    assert ask(core, {"type": "settings_update", "key": "weather.location", "value": 42})[0]["ok"] is False


# ---- 2026-11-09 (Anhang D.6): Aussehen im Settings-Panel ----
def test_appearance_settings_are_choices_or_a_checked_color():
    core = make_core()
    info = {s["key"]: s for s in ask(core, {"type": "settings_get"})[0]["settings"]}
    assert info["appearance.preset"]["options"] == ["titanium", "nocturne", "graphit", "nacht", "glut"]   # Titanium Copper Standard (5a)
    assert info["appearance.accent"]["kind"] == "text"
    assert info["appearance.font_scale"]["options"] == ["normal", "large"]
    assert info["appearance.contrast"]["options"] == ["normal", "high"]
    assert info["appearance.core_style"]["options"] == ["particles", "lines", "off"]
    assert ask(core, {"type": "settings_update", "key": "appearance.core_style", "value": "off"})[0]["ok"] is True
    assert ask(core, {"type": "settings_update", "key": "appearance.core_style", "value": "wirbel"})[0]["ok"] is False
    assert ask(core, {"type": "settings_update", "key": "appearance.preset", "value": "glut"})[0]["ok"] is True
    assert ask(core, {"type": "settings_update", "key": "appearance.accent", "value": "#AABBCC"})[0]["ok"] is True
    assert ask(core, {"type": "settings_update", "key": "appearance.accent", "value": ""})[0]["ok"] is True
    for bad in ("red", "#abc", "#AABBCC;}body{", "url(x)"):
        assert ask(core, {"type": "settings_update", "key": "appearance.accent", "value": bad})[0]["ok"] is False
    assert ask(core, {"type": "settings_update", "key": "appearance.preset", "value": "neon"})[0]["ok"] is False


# ---- Hierarchie der Sekretär-Vordertür (Anhang D.2, D.10 Schritt 3b) ----
def _chains(core):
    return {c["klass"]: c for c in ask(core, {"type": "providers_get"})[0]["chains"]}


def test_default_chains_follow_keys_and_keep_personal_local():
    core = _core()
    chains = _chains(core)
    assert list(chains) == ["lokal", "wissen", "denken", "code", "gross"]
    assert [e["provider"] for e in chains["wissen"]["chain"]] == ["groq", "ollama"]   # Groq erlaubt -> zuerst
    assert [e["provider"] for e in chains["denken"]["chain"]] == ["ollama"]
    assert all(not o["available"] for o in chains["lokal"]["options"] if o["provider"] != "ollama")
    gemini = _option(chains["gross"], "gemini")
    assert gemini["available"] or "Dateien" in gemini["reason"]                      # Dokumente nach der Schleuse
    assert not _option(chains["wissen"], "gemini")["available"]                       # Gespräche nie zu Gemini


def test_chain_set_saves_only_allowed_unique_targets(monkeypatch):
    core = _core()
    saved = {}
    monkeypatch.setattr("backend.main.update_settings", lambda patch: saved.update(patch) or True)
    bad = [
        {"klass": "lokal", "chain": [{"provider": "groq", "model": _option(_chains(core)["lokal"], "groq")["model"]}]},
        {"klass": "wissen", "chain": []},
        {"klass": "wissen", "chain": [{"provider": "ollama", "model": "qwen2.5:7b"}] * 2},
        {"klass": "unbekannt", "chain": [{"provider": "ollama", "model": "qwen2.5:7b"}]},
    ]
    for payload in bad:
        reply = ask(core, {"type": "chain_set", **payload})[0]
        assert reply["type"] == "chain_saved" and reply["ok"] is False, payload
    assert saved == {}
    good = [{"provider": "ollama", "model": "llama3.1:8b"}, {"provider": "ollama", "model": "qwen2.5:7b"}]
    reply = ask(core, {"type": "chain_set", "klass": "denken", "chain": good})[0]
    assert reply["ok"] is True and "llama3.1:8b" in reply["message"]
    assert saved == {"front_door": {"chains": {"denken": good}}}
    assert [e["model"] for e in _chains(core)["denken"]["chain"]] == ["llama3.1:8b", "qwen2.5:7b"]


# ---- 2026-11-22 (Nutzer: „ich kann Trinity nicht hören“): Ausgabegerät der Stimme + Testsatz ----
def test_output_device_is_a_device_choice_saved_and_applied_live(monkeypatch):
    from backend import main as main_module

    devices = [{"name": "Kopfhörer (G435)", "index": 3, "default": True}, {"name": "Monitor (HDMI)", "index": 4, "default": False}]
    monkeypatch.setattr(main_module, "list_audio_devices", lambda direction="input": devices if direction == "output" else [])
    core = make_core()
    item = {s["key"]: s for s in ask(core, {"type": "settings_get"})[0]["settings"]}["tts.output_device"]
    assert item["kind"] == "choice" and item["options"] == ["", "Kopfhörer (G435)", "Monitor (HDMI)"] and item["value"] == ""
    assert ask(core, {"type": "settings_update", "key": "tts.output_device", "value": "Monitor (HDMI)"})[0]["ok"] is True
    assert core.tts.output_device == "Monitor (HDMI)"
    assert json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8"))["tts"]["output_device"] == "Monitor (HDMI)"
    for bad in ("Zeile\nzwei", "<script>", 42):
        assert ask(core, {"type": "settings_update", "key": "tts.output_device", "value": bad})[0]["ok"] is False
    devices.pop()                                                   # Monitor abgesteckt: bleibt sichtbar gewählt
    item = {s["key"]: s for s in ask(core, {"type": "settings_get"})[0]["settings"]}["tts.output_device"]
    assert item["options"] == ["", "Kopfhörer (G435)", "Monitor (HDMI)"] and item["value"] == "Monitor (HDMI)"


def test_voice_test_speaks_on_the_device_or_says_why_it_stays_silent():
    core = make_core()
    core.say_when_idle = MagicMock()
    core.voice_muted = True
    muted = ask(core, {"type": "tts_test"})[0]
    assert muted["type"] == "tts_test_result" and muted["ok"] is False and "stummgeschaltet" in muted["message"]
    core.say_when_idle.assert_not_called()
    core.voice_muted = False
    core.tts.output_device = ""
    ok = ask(core, {"type": "tts_test"})[0]
    assert ok["ok"] is True and "Windows-Standard" in ok["message"]
    core.say_when_idle.assert_called_once_with(core.PREVIEW_TEXT["de"])
