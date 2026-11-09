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
