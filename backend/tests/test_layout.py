"""Layout an festen Stellen (Zieldatei Anhang D.6 Stufe 2, D.10 Schritt 5): Erweiterungstyp „layout“ und Panel Settings."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from backend.services import config, extensions, layout_profile


def _write(folder, content, permissions=("ui.layout",)):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "layout.json").write_text(json.dumps(content), encoding="utf-8")
    (folder / "manifest.json").write_text(json.dumps({
        "id": folder.name, "name": "Test", "version": "1.0.0", "origin": "self", "type": "layout",
        "description": "x", "permissions": list(permissions), "data_access": [], "network": [], "depends": []}),
        encoding="utf-8")
    return extensions.load_extension(folder)


def test_only_fixed_keys_and_values_pass(tmp_path):
    good = _write(tmp_path / "gut", {"right_column": False, "right_width": "breit", "density": "kompakt", "font": "system",
                                      "hide_sections": ["models", "activity"]})
    assert good.valid and good.content["hide_sections"] == ["activity", "models"]
    for bad in ({"right_width": "500px"}, {"css": "body{display:none}"}, {"hide_sections": ["chat"]},
                {"right_column": "nein"}, {}):
        ext = _write(tmp_path / "schlecht", bad)
        assert not ext.valid, bad
    assert not _write(tmp_path / "rechte", {"density": "kompakt"}, permissions=("ui.layout", "ui.theme")).valid


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(extensions, "EXTENSIONS_DIR", tmp_path / "extensions")
    store: dict = {}
    monkeypatch.setattr(config, "update_settings", lambda patch: store.update(config._deep_merge(store, patch)) or True)
    return store


def test_panel_choice_becomes_an_active_layout_extension(env):
    settings = {"extensions": {"enabled": True, "active": []},
                "layout": {"right_width": "schmal", "show_memory": False, "density": "unsinn"}}
    manager = extensions.ExtensionManager(settings)
    assert layout_profile.apply(settings, manager) is True
    manager.settings = {**settings, **env}
    assert manager.layout() == {"right_column": True, "right_width": "schmal", "density": "normal", "font": "geist",
                                "hide_sections": ["memory"]}
    assert manager.info()["layout"]["right_width"] == "schmal"
    assert layout_profile.apply({"layout": {}}, manager) is False          # nichts eingestellt: nichts schreiben


def test_live_panel_setting_rewrites_the_layout_and_tells_every_hud(monkeypatch):
    from backend import main as main_module
    from backend.tests.test_main_panels import ask, make_core

    core = make_core()
    core.broadcast = MagicMock()
    monkeypatch.setattr(main_module, "update_settings", lambda patch: True)
    applied = []
    monkeypatch.setattr(main_module.layout_profile, "apply", lambda settings, manager: applied.append(dict(settings["layout"])) or True)
    reply = ask(core, {"type": "settings_update", "key": "layout.right_column", "value": False})[0]
    assert reply["ok"] is True and applied == [{"right_column": False}]
    assert core.broadcast.call_args.args[0]["type"] == "extensions_info"
    refused = ask(core, {"type": "settings_update", "key": "layout.right_width", "value": "500px"})[0]
    assert refused["ok"] is False
