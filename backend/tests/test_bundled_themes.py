"""Themes als mitgelieferte Module (Marketplace Schritt 5a): `appearance.preset` wählt das Modul, die anderen ruhen,
der Module Manager schreibt das aufgelöste Theme nach `appearance.theme`. Die echten modules/ werden nach tmp
kopiert; geschrieben wird nur die Wegwerf-settings.json aus conftest."""
from __future__ import annotations

import json
import shutil

import pytest

from backend.services import config, extensions, git_tools
from backend.services import extension_points as points
from backend.services.extensions import BUNDLED_THEMES, ExtensionManager
from backend.tests.test_main_panels import ask, make_core
from backend.tests.test_module_manager import activate, write_theme

REAL_MODULES = extensions.PROJECT_ROOT / "modules"
BG = {"titanium": "#10100F", "nocturne": "#161826", "graphit": "#0F1011", "glut": "#110F0E"}


@pytest.fixture
def themes(tmp_path, monkeypatch):
    bundled, local = tmp_path / "modules", tmp_path / "extensions"
    shutil.copytree(REAL_MODULES, bundled, ignore=shutil.ignore_patterns("index.json", "index.sig"))
    local.mkdir()
    monkeypatch.setattr(extensions, "BUNDLED_DIR", bundled)
    monkeypatch.setattr(extensions, "EXTENSIONS_DIR", local)
    monkeypatch.setattr(git_tools, "is_setup_install", lambda *a, **k: False)
    return {"bundled": bundled, "local": local}


def manager(preset=None, **extra):
    settings = {"extensions": {"enabled": True, "active": []}, **extra}
    if preset:
        settings["appearance"] = {"preset": preset}
    return ExtensionManager(settings)


def statuses(mgr):
    return {i["id"]: (i["status"], i["reason"]) for i in mgr.info()["items"]}


def saved():
    return json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8"))


def test_real_theme_modules_are_valid_and_readable(themes):
    mods = {e.id: e for e in manager().scan()}
    assert set(BUNDLED_THEMES.values()) <= set(mods)
    for mod_id in BUNDLED_THEMES.values():
        ext = mods[mod_id]
        assert ext.valid and ext.source == "bundled" and ext.publisher == "trinity", (mod_id, ext.errors)
        data = next(c.data for c in ext.contributions if c.point_name == "ui.theme.global")
        for level, minimum in points.MIN_CONTRAST.items():       # Prüfung der Ladestelle, hier noch einmal sichtbar
            for surface in ("bg", "surface", "surface2"):
                assert points.contrast(data["text"][level]["text"], data[surface]) >= minimum, (mod_id, level)


@pytest.mark.parametrize("preset, expected", [(None, "titanium"), ("nocturne", "nocturne"), ("bogus", "titanium")])
def test_preset_picks_the_theme_module_the_others_rest(themes, preset, expected):
    mgr = manager(preset)
    st = statuses(mgr)
    assert st[BUNDLED_THEMES[expected]][0] == "active"
    for key, mod_id in BUNDLED_THEMES.items():
        if key != expected:
            assert st[mod_id] == ("off", "Ein anderes Aussehen ist gewählt")
    snap = mgr.theme_snapshot()
    assert snap["for"] == expected and snap["tokens"]["bg"] == BG[expected] and snap["vars"] is None
    assert "label" not in snap["tokens"] and set(snap["tokens"]["text"]) == {"normal", "high"}
    assert mgr.info()["theme_vars"] == {}          # mitgelieferte Themes wirken über appearance.theme, nicht v1-Vars


def test_sync_writes_only_on_change(themes):
    mgr = manager("nocturne")
    assert mgr.sync_theme() is True
    assert saved()["appearance"]["theme"]["tokens"]["bg"] == BG["nocturne"]
    before = config.SETTINGS_PATH.read_bytes()
    assert mgr.sync_theme() is False and config.SETTINGS_PATH.read_bytes() == before


def test_activating_a_theme_module_sets_the_preset_and_another_offer_says_active(themes):
    mgr = manager()
    ext = next(e for e in mgr.scan() if e.id == BUNDLED_THEMES["glut"])
    text, extra = mgr.activation_offer(ext.id, ext.fingerprint)
    assert text.startswith("„Glut“ 1.0.0 aktivieren?") and extra == {"paused": []}
    assert activate(mgr, ext.id)[0] is True
    stored = saved()
    assert stored["appearance"]["preset"] == "glut" and stored["appearance"]["theme"]["tokens"]["bg"] == BG["glut"]
    assert stored["extensions"]["slots"].get("ui.theme.global") is None   # gewählt wird über appearance.preset
    assert mgr.activation_offer(ext.id, ext.fingerprint) == "„Glut“ ist schon aktiv."


def test_deactivated_preset_module_falls_back_and_select_brings_it_back(themes):
    mgr = manager("graphit")
    assert mgr.deactivate(BUNDLED_THEMES["graphit"])[0] is True
    assert saved()["appearance"]["theme"] == {"for": "graphit", "tokens": None, "vars": None}
    mgr.settings["appearance"]["preset"] = "nocturne"
    mgr.select_theme()
    assert saved()["appearance"]["theme"]["tokens"]["bg"] == BG["nocturne"]


def test_broken_preset_module_shows_the_fallback_and_start_continues(themes):
    (themes["bundled"] / BUNDLED_THEMES["nocturne"] / "data.json").write_text("{}", encoding="utf-8")
    mgr = manager("nocturne")
    assert statuses(mgr)[BUNDLED_THEMES["nocturne"]][0] == "broken"
    assert mgr.theme_snapshot()["tokens"] is None
    mgr.select_theme()                                # kein Absturz, Rückfall bleibt
    assert saved()["appearance"]["theme"]["tokens"] is None


def test_modules_off_means_fallback_theme(themes):
    mgr = ExtensionManager({"extensions": {"enabled": False}, "appearance": {"preset": "nocturne"}})
    assert mgr.theme_snapshot() == {"for": "nocturne", "tokens": None, "vars": None}
    assert mgr.info()["theme_vars"] == {}


def test_local_theme_needs_a_choice_and_the_preset_takes_the_slot_back(themes):
    write_theme(themes["local"])
    mgr = manager("nocturne")
    assert "Stattdessen verwenden" in activate(mgr, "acme.theme.blau")[1]       # blockieren statt still abschalten
    assert activate(mgr, "acme.theme.blau", choose=True)[0] is True
    st = statuses(mgr)
    assert st["acme.theme.blau"][0] == "active" and st[BUNDLED_THEMES["nocturne"]][0] != "active"
    assert saved()["appearance"]["theme"]["tokens"]["bg"] == "#101418"
    assert mgr.info()["theme_vars"]["--bg"] == "#101418"                        # nur noch Diagnose: Fenster lesen appearance.theme (5a)
    mgr.select_theme()                                                            # Panel „Aussehen“: Nocturne
    assert statuses(mgr)[BUNDLED_THEMES["nocturne"]][0] == "active"
    assert saved()["appearance"]["theme"]["tokens"]["bg"] == BG["nocturne"]


def test_v1_theme_keeps_its_vars_on_the_preset_tokens(themes):
    folder = themes["local"] / "alt"
    folder.mkdir()
    (folder / "theme.json").write_text(json.dumps({"vars": {"--accent": "#00d4ff"}}), encoding="utf-8")
    (folder / "manifest.json").write_text(json.dumps(
        {"id": "alt", "name": "Alt", "version": "1.0.0", "origin": "self", "type": "theme", "description": "v1",
         "permissions": ["ui.theme"], "data_access": [], "network": [], "depends": []}), encoding="utf-8")
    mgr = manager("glut")
    result = activate(mgr, "alt", choose=True)
    assert result[0] is True, result
    snap = saved()["appearance"]["theme"]
    assert snap["tokens"]["bg"] == BG["glut"] and snap["vars"]["--accent"] == "#00d4ff"
    assert set(snap["vars"]) == set(extensions.THEME_VARS)


def test_startup_keeps_nocturne_for_existing_installs_once(themes):
    mgr = manager(setup={"completed": True})
    assert mgr.startup_theme() is True
    stored = saved()["appearance"]
    assert stored["preset"] == "nocturne" and stored["theme"]["tokens"]["bg"] == BG["nocturne"]
    before = config.SETTINGS_PATH.read_bytes()
    assert mgr.startup_theme() is False and config.SETTINGS_PATH.read_bytes() == before


def test_startup_of_a_new_install_uses_titanium_without_writing_a_preset(themes):
    mgr = manager()
    assert mgr.startup_theme() is True
    stored = saved()["appearance"]
    assert "preset" not in stored and stored["theme"]["for"] == "titanium"
    assert mgr.startup_theme() is False


def test_settings_panel_preset_switches_the_module_live(themes):
    core = make_core()
    reply = ask(core, {"type": "settings_update", "key": "appearance.preset", "value": "glut"})[0]
    assert reply["ok"] is True and reply["restart_needed"] is False
    assert saved()["appearance"]["theme"]["tokens"]["bg"] == BG["glut"]
    info = core.broadcast.call_args.args[0]
    assert info["type"] == "extensions_info"
    assert {i["id"]: i["status"] for i in info["items"]}[BUNDLED_THEMES["glut"]] == "active"
    ask(core, {"type": "settings_update", "key": "extensions.enabled", "value": False})
    assert saved()["appearance"]["theme"]["tokens"] is None
