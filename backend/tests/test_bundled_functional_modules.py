"""Tests für Marketplace Schritt 11 (ADR 0009): gebündelte Funktionsmodule, Voice-Registry, Command/Event-IDs."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from backend.services import extension_points as points
from backend.services import extensions, module_resolver, tts_service
from backend.tests.test_main_panels import make_core


def _fake_mod(mid: str, contribs: list[points.Contribution]) -> extensions.Extension:
    return extensions.Extension(
        id=mid,
        path=Path(mid),
        manifest={"manifestVersion": 2, "id": mid, "name": mid, "version": "1.0.0", "kind": "declarative"},
        fingerprint=f"fp-{mid}",
        source="local",
        contributions=contribs,
    )


def test_duplicate_command_and_event_ids_are_rejected():
    errs: list[str] = []
    payloads = {
        "cmd.json": json.dumps({"command": "acme.hello", "label": "Hallo"}).encode("utf-8"),
        "ev.json": json.dumps({"event": "trinity.tick"}).encode("utf-8"),
    }
    cmd_res = points.check_contribution(
        "acme.one",
        {
            "id": "acme.one.cmd",
            "point": "command.register@1",
            "mode": "additive",
            "payload": "cmd.json",
        },
        lambda p: payloads.get(p),
        errs,
    )
    ev_res = points.check_contribution(
        "acme.one",
        {
            "id": "acme.one.ev",
            "point": "event.subscribe@1",
            "mode": "additive",
            "payload": "ev.json",
        },
        lambda p: payloads.get(p),
        errs,
    )
    assert errs == []
    assert cmd_res is not None and ev_res is not None

    m1 = _fake_mod("acme.one", [cmd_res[0], ev_res[0]])
    m2 = _fake_mod(
        "acme.two",
        [
            points.Contribution(
                id="acme.two.cmd",
                point="command.register@1",
                data={"command": "acme.hello", "label": "Anderes Hallo"},
                keys=("command:acme.hello",),
            ),
            points.Contribution(
                id="acme.two.ev",
                point="event.subscribe@1",
                data={"event": "trinity.tick"},
                keys=("event:trinity.tick",),
            ),
        ],
    )

    plan = module_resolver.resolve([m1, m2], {"acme.one": m1.fingerprint, "acme.two": m2.fingerprint}, {})
    assert "command:acme.hello" in plan["modules"]["acme.one"]["collisions"]
    assert "command:acme.hello" in plan["modules"]["acme.two"]["collisions"]
    assert "event:trinity.tick" in plan["modules"]["acme.one"]["collisions"]
    assert "event:trinity.tick" in plan["modules"]["acme.two"]["collisions"]
    assert plan["modules"]["acme.one"]["status"] == "needs_decision"


def test_bundled_functional_modules_follow_settings_and_core_answers_when_all_off(tmp_path, monkeypatch):
    monkeypatch.setattr(extensions, "BUNDLED_DIR", Path(__file__).resolve().parents[2] / "modules")
    expected_new = {
        "trinity.voice.piper-kerstin",
        "trinity.voice.kokoro",
        "trinity.voice.xtts",
        "trinity.input.wake-word",
        "trinity.group.capture",
        "trinity.group.proactivity",
        "trinity.group.self-dev",
        "trinity.group.builder",
        "trinity.group.mobile",
    }
    mods, _state, _reason = extensions.scan_bundled()
    by_id = {m.id: m for m in mods}
    assert expected_new.issubset(by_id.keys())
    for mid in expected_new:
        assert by_id[mid].valid, f"{mid} errors: {by_id[mid].errors}"

    # activation.setting steuert Status im Plan (Single Source of Truth)
    mgr_off = extensions.ExtensionManager({"extensions": {"enabled": True}, "capture": {"enabled": False}})
    plan_off = mgr_off.plan(mods)
    assert plan_off["modules"]["trinity.group.capture"]["status"] == "off"

    mgr_on = extensions.ExtensionManager({"extensions": {"enabled": True}, "capture": {"enabled": True}})
    plan_on = mgr_on.plan(mods)
    assert plan_on["modules"]["trinity.group.capture"]["status"] == "active"

    # Alle Module aus: Core startet sauber mit Fallback-Theme und antwortet ohne Absturz
    core = make_core(
        tmp_path,
        extensions={"enabled": False},
        capture={"enabled": False},
        proactive={"enabled": False},
        self_dev={"enabled": False},
        builder={"enabled": False},
        connect={"enabled": False},
    )
    assert core.extensions.active() == []
    assert core.extensions.theme_snapshot()["tokens"] is None
    assert core.extensions.capabilities() == []


def test_provider_failure_and_missing_hardware_degrade_gracefully():
    tts = tts_service.TTSService({"tts": {"engine": "piper", "english_engine": "same"}})
    assert "pyttsx3" in tts.voice_providers()

    # Core-Fallback pyttsx3 lässt sich nicht überschreiben
    custom_called = []
    tts.register_voice_provider("pyttsx3", lambda *_a: custom_called.append("bad"))
    tts.register_voice_provider("custom_demo", lambda *_a: (custom_called.append("ok") or True))
    assert tts.speak("Hallo Welt", engine="custom_demo") is True
    assert custom_called == ["ok"]

    # Wenn piper ausfällt, springt pyttsx3 als Core-Rückfall ein
    tts._speak_piper = MagicMock(side_effect=RuntimeError("Piper-Modell fehlt"))
    tts._speak_pyttsx3 = MagicMock(return_value=True)
    assert tts.speak("Test Rückfall") is True
    tts._speak_pyttsx3.assert_called_once()

    # Wenn auch Audio-Hardware / pyttsx3 ausfällt, bleibt Trinity stumm ohne Absturz
    tts._speak_pyttsx3 = MagicMock(side_effect=RuntimeError("Kein Audiogerät"))
    assert tts.speak("Test ohne Hardware") is False
