"""Kurztour nach dem Setup (Anhang D.8, D.10 Schritt 4a): feste Texte, du/Sie, warten auf den Nutzer, Überspringen."""
from __future__ import annotations

import threading
from unittest.mock import MagicMock

from backend.services import tour
from backend.tests.test_main import make_core


def test_texts_follow_the_address_and_only_promise_what_works():
    du = tour.steps("du")
    sie = tour.steps("sie")
    assert [s["id"] for s in du] == ["hallo", "sprechen", "aufgabe", "unterbrechen", "entdecken"]
    assert all("Sie" in s["text"] or s["id"] in ("unterbrechen",) for s in sie)
    assert not any(" Sie " in s["text"] for s in du)
    typed = tour.steps("du", microphone=False)[1]["text"]
    assert "Tipp" in typed and "sobald ein Mikrofon" in typed
    assert "aufgabe" not in [s["id"] for s in tour.steps("du", windows=False)]
    total = sum(s["seconds"] for s in du)
    assert 40 <= total <= 120                     # gesprochene Zeit; dazu kommen die Züge des Nutzers


def test_waiting_steps_need_the_right_turn():
    assert tour.matches("turn", "chat") and tour.matches("turn", "windows")
    assert tour.matches("intent:windows", "windows") and not tour.matches("intent:windows", "chat")
    assert not tour.matches(None, "chat")


def _fast(monkeypatch):
    fast = [{"id": "a", "text": "Eins.", "highlight": "core", "wait": None, "timeout": 0, "seconds": 0.01},
            {"id": "b", "text": "Sag was.", "highlight": "composer", "wait": "turn", "timeout": 5, "seconds": 0.01},
            {"id": "c", "text": "Ende.", "highlight": "discover", "wait": None, "timeout": 0, "seconds": 0.01}]
    monkeypatch.setattr(tour, "steps", lambda *a, **k: [dict(s) for s in fast])


def test_the_tour_shows_speaks_waits_for_a_turn_and_is_marked_seen(monkeypatch):
    from backend import main as main_module

    _fast(monkeypatch)
    saved = []
    monkeypatch.setattr(main_module, "update_settings", lambda patch: saved.append(patch) or True)
    core = make_core()
    core.broadcast = MagicMock()
    core.say_when_idle = MagicMock()
    runner = threading.Thread(target=core._run_tour)
    runner.start()
    for _ in range(200):
        if core._tour_wait:
            break
        threading.Event().wait(0.01)
    assert core._tour_wait == "turn"
    core._after_turn("Wie spät ist es?", "chat", {"reply": "Zehn Uhr."})    # der Nutzer macht mit
    runner.join(5)
    sent = [c.args[0] for c in core.broadcast.call_args_list]
    assert [m["id"] for m in sent if m["type"] == "tour_step"] == ["a", "b", "c"]
    assert sent[-1] == {"type": "tour_end", "skipped": False}
    assert [c.args[0] for c in core.say_when_idle.call_args_list] == ["Eins.", "Sag was.", "Ende."]
    assert {"tour": {"completed": True}} in saved and core._tour_running is False


def test_skipping_ends_the_tour_at_once(monkeypatch):
    from backend import main as main_module

    _fast(monkeypatch)
    monkeypatch.setattr(main_module, "update_settings", lambda patch: True)
    core = make_core()
    core.broadcast = MagicMock()
    core.say_when_idle = MagicMock()
    runner = threading.Thread(target=core._run_tour)
    runner.start()
    for _ in range(200):
        if core._tour_wait:
            break
        threading.Event().wait(0.01)
    core.skip_tour()
    runner.join(5)
    assert not runner.is_alive()
    assert core.broadcast.call_args_list[-1].args[0] == {"type": "tour_end", "skipped": True}
    assert core.say_when_idle.call_count == 2                     # „Ende.“ wird nicht mehr gesprochen


# ---- „Entdecken“ (D.10 Schritt 4b) ----
def test_tiles_say_what_is_missing_instead_of_promising():
    from backend.services import discover

    tiles = {t["id"]: t for t in discover.tiles({"display": {"enabled": False}, "web_research": {"enabled": False}})}
    assert list(tiles) == ["kurztour", "aufgaben", "builder", "display", "addons", "recherche", "schleuse", "selbst"]
    assert not tiles["display"]["available"] and tiles["display"]["missing"].startswith("Geht, sobald")
    assert not tiles["recherche"]["available"]
    assert tiles["selbst"]["demo"] is False                                    # nur Teaser
    assert discover.demo_steps("display", {"display": {"enabled": False}}) is None
    assert discover.demo_steps("selbst", {}) is None and discover.demo_steps("gibt-es-nicht", {}) is None
    sie = discover.tiles({"setup": {"behavior": {"address": "sie"}}})
    assert "Sie" in next(t for t in sie if t["id"] == "addons")["text"]


def test_the_gate_station_tells_the_truth_from_the_settings():
    from backend.services import discover

    local = discover.demo_steps("schleuse", {"setup": {"operating_mode": "local"}})[0]["text"]
    assert local.startswith("Gerade geht nichts nach draußen")
    mixed = {"setup": {"operating_mode": "mixed"}, "specialists": {"enabled": True, "roles": {"fast": {"enabled": True}}}}
    assert "Platzhalter" in discover.demo_steps("schleuse", mixed)[0]["text"]
    no_opt_in = {"setup": {"operating_mode": "mixed"}}
    assert discover.demo_steps("schleuse", no_opt_in)[0]["text"].startswith("Gerade geht nichts")


def test_a_demo_uses_the_tour_bar_but_never_marks_the_tour_as_seen(monkeypatch):
    from backend import main as main_module

    saved = []
    monkeypatch.setattr(main_module, "update_settings", lambda patch: saved.append(patch) or True)
    core = make_core()
    core.broadcast = MagicMock()
    core.say_when_idle = MagicMock()
    started = []
    monkeypatch.setattr(core, "_start_steps", lambda items: started.append(items) or True)
    assert core.start_demo("addons") is True and started[0][0]["highlight"] == "addons"
    assert core.start_demo("selbst") is False
    core._run_steps([{"id": "x", "text": "Hallo.", "highlight": "addons", "wait": None, "timeout": 0, "seconds": 0.01}], False)
    assert core.broadcast.call_args_list[-1].args[0] == {"type": "tour_end", "skipped": False}
    assert saved == []


def test_discover_messages_reach_the_backend(monkeypatch):
    from backend.tests.test_main_panels import ask

    core = make_core()
    info = ask(core, {"type": "discover_get"})[0]
    assert info["type"] == "discover_info" and len(info["tiles"]) == 8
    monkeypatch.setattr(core, "_start_steps", lambda items: True)
    assert ask(core, {"type": "discover_start", "id": "builder"})[0] == {"type": "discover_started", "id": "builder", "ok": True}
    assert ask(core, {"type": "discover_start", "id": 5})[0]["ok"] is False


def test_no_greeting_or_tour_from_a_process_that_is_about_to_restart(monkeypatch):
    """Rundgang D.9.1 (2026-11-09, echt im Sandkasten): nach „Fertig“ verband sich das HUD noch mit dem alten Backend —
    Begrüßung und Tour liefen dort, „erledigt“ wurde gespeichert, dann endete der Prozess; der Nutzer sah beides nie."""
    import asyncio

    from backend import main as main_module

    saved = []
    monkeypatch.setattr(main_module, "update_settings", lambda patch: saved.append(patch) or True)
    core = make_core(onboarding={"completed": False})
    core._onboarding_done = False
    core._restart_pending = True
    ws = MagicMock()
    asyncio.run(core._send_onboarding(ws))
    ws.send.assert_not_called()
    assert saved == [] and core._onboarding_done is False
