"""Hinweis-Steuerung nach Zieldatei 38 (2026-11-21, PROTOTYP): jeder proaktive Hinweis trägt Grund, Datengrundlage
und Ablauf, gleiche Hinweise werden gebündelt, Rückmeldungen sind nur ein Signal. Schlaf, Pause, Ruhezeiten und die
Höchstzahl pro Tag lassen den Hinweis warten (nichts wird verbraucht), Standby und `speak: false` zeigen nur Text.
38.4: ein Hinweis zeigt, spricht und protokolliert — er handelt nie."""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

from backend.services import config, day_cycle, notice_store
from backend.services.proactive_agent import HISTORY, KINDS
from backend.tests.test_main_panels import ask, make_core


def broadcasts(core, kind):
    return [c.args[0] for c in core.broadcast.call_args_list if c.args and c.args[0].get("type") == kind]


def hint_core(**proactive):
    core = make_core(proactive=proactive) if proactive else make_core()
    core.proactive_agent.budget_guard = MagicMock(pending_voice_notice=False)
    return core


def queue_fact(core, text="Lieblingsfarbe ist Grün"):
    core.proactive_agent.memory_service = MagicMock(pending_fact_notice=text)


# ---- Speicher -------------------------------------------------------------
def test_store_keeps_id_reason_basis_and_expiry():
    until = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(timespec="seconds")
    entry = notice_store.add("Hinweis", code="hint-x", category="hinweis", reason="Grund", basis="Quelle", expires=until)
    assert len(entry["id"]) == 12 and entry["category"] == "hinweis"
    assert (entry["reason"], entry["basis"], entry["expires"]) == ("Grund", "Quelle", until)
    plain = notice_store.add("ohne", code="kurz")
    assert "reason" not in plain and "expires" not in plain       # alte Meldungen bleiben wie sie waren
    assert "expired" not in notice_store.recent()[1]


def test_expired_hints_are_marked_not_deleted():
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds")
    notice_store.add("alt", code="hint-idle", expires=past)
    recent = notice_store.recent()
    assert recent[0]["expired"] is True and recent[0]["text"] == "alt"
    on_disk = json.loads(Path(notice_store.STATE_PATH).read_text(encoding="utf-8"))
    assert "expired" not in on_disk[0]                             # berechnet, nicht gespeichert


def test_same_hint_within_a_day_is_bundled_and_keeps_feedback():
    first = notice_store.add("Gleich", code="hint-fakt", bundle=True)
    notice_store.set_feedback(first["id"], "unnötig")
    notice_store.add("Anderes", code="hint-idle", bundle=True)
    again = notice_store.add("Gleich", code="hint-fakt", bundle=True)
    assert again["id"] == first["id"] and again["count"] == 2 and again["feedback"] == "unnötig"
    assert again["first"] == first["timestamp"]
    entries = notice_store.load()
    assert [e["code"] for e in entries] == ["hint-idle", "hint-fakt"]  # nur ein Eintrag, wieder der neueste
    unbundled = notice_store.add("Gleich", code="hint-fakt")
    assert "count" not in unbundled and len(notice_store.load()) == 3


def test_old_hint_is_not_bundled(monkeypatch):
    old = notice_store.add("Gleich", code="hint-fakt")
    entries = notice_store.load()
    entries[-1]["timestamp"] = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat(timespec="seconds")
    Path(notice_store.STATE_PATH).write_text(json.dumps(entries), encoding="utf-8")
    new = notice_store.add("Gleich", code="hint-fakt", bundle=True)
    assert new["id"] != old["id"] and "count" not in new


def test_feedback_only_marks_the_entry():
    entry = notice_store.add("x", code="hint-idle")
    assert notice_store.set_feedback(entry["id"], "falsch")["feedback"] == "falsch"
    assert notice_store.set_feedback(entry["id"], "super") is None
    assert notice_store.set_feedback("gibtsnicht", "hilfreich") is None
    assert notice_store.load()[0]["feedback"] == "falsch"


# ---- Agent ----------------------------------------------------------------
def test_agent_names_reason_and_hides_content_from_history():
    core = hint_core()
    queue_fact(core)
    assert core.proactive_agent.maybe_get_message() == "Kurz notiert: Lieblingsfarbe ist Grün"
    info = core.proactive_agent.last_reason
    assert info["kind"] == "fakt" and info["reason"] == KINDS["fakt"][1] and info["history"] == HISTORY["fakt"]
    assert core.proactive_agent.maybe_get_message() is None and core.proactive_agent.last_reason is None


def test_muted_kind_is_skipped_without_consuming():
    core = hint_core(muted=["fakt", "gibtsnicht"])
    assert core.proactive_agent.muted == {"fakt"}
    queue_fact(core)
    assert core.proactive_agent.maybe_get_message() is None
    assert core.proactive_agent.memory_service.pending_fact_notice == "Lieblingsfarbe ist Grün"


# ---- Kern: Weg eines Hinweises --------------------------------------------
def test_hint_is_shown_spoken_and_logged_with_reason_but_without_fact_text():
    core = hint_core()
    queue_fact(core)
    core._maybe_speak_proactive_message()
    assert broadcasts(core, "message")[0]["text"] == "Kurz notiert: Lieblingsfarbe ist Grün"
    core._speak_with_interrupt.assert_called_once_with("Kurz notiert: Lieblingsfarbe ist Grün")
    entry = notice_store.load()[-1]
    assert entry["category"] == "hinweis" and entry["code"] == "hint-fakt" and entry["priority"] == "niedrig"
    assert entry["text"] == HISTORY["fakt"] and entry["reason"] == KINDS["fakt"][1]
    assert "Grün" not in Path(notice_store.STATE_PATH).read_text(encoding="utf-8")   # Regel 8
    assert datetime.fromisoformat(entry["expires"]) > datetime.now(timezone.utc) + timedelta(hours=23)


def test_hint_does_nothing_but_show_speak_and_log():
    """38.4: kein Tool, keine Datei außer dem Verlauf, keine Einstellung — nur message, notify, notice_logged."""
    core = hint_core()
    core.orchestrator = MagicMock()
    queue_fact(core)
    before = Path(config.SETTINGS_PATH).read_text(encoding="utf-8") if Path(config.SETTINGS_PATH).exists() else None
    core._maybe_speak_proactive_message()
    kinds = {c.args[0].get("type") for c in core.broadcast.call_args_list if c.args}
    assert kinds <= {"message", "notify", "notice_logged", "state"}
    assert core.orchestrator.method_calls == []
    after = Path(config.SETTINGS_PATH).read_text(encoding="utf-8") if Path(config.SETTINGS_PATH).exists() else None
    assert before == after


def test_sleep_defers_without_consuming():
    core = hint_core()
    core.cycle.state = day_cycle.SLEEP
    queue_fact(core)
    core._maybe_speak_proactive_message()
    assert broadcasts(core, "message") == [] and notice_store.load() == []
    assert core.proactive_agent.memory_service.pending_fact_notice      # kommt nach dem Aufwachen
    core.cycle.state = day_cycle.WORK
    core._maybe_speak_proactive_message()
    assert len(broadcasts(core, "message")) == 1


def test_standby_and_speak_off_show_text_only():
    standby = hint_core()
    standby.cycle.state = day_cycle.STANDBY
    for core in (standby, hint_core(speak=False)):
        queue_fact(core)
        core._maybe_speak_proactive_message()
        assert len(broadcasts(core, "message")) == 1
        core._speak_with_interrupt.assert_not_called()


def test_pause_and_quiet_hours_defer():
    until = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(timespec="seconds")
    assert hint_core(paused_until=until)._proactive_gate() == "wait"
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
    assert hint_core(paused_until=past)._proactive_gate() == "speak"
    assert hint_core(paused_until="kaputt")._proactive_gate() == "speak"
    night = datetime(2026, 11, 21, 23, 30).astimezone()
    day = datetime(2026, 11, 21, 12, 0).astimezone()
    quiet = hint_core(quiet_hours="22:00-07:00")
    assert quiet._proactive_gate(night) == "wait" and quiet._proactive_gate(day) == "speak"


def test_daily_limit_defers_but_budget_is_never_capped():
    core = hint_core(max_per_day=2)
    for text in ("eins", "zwei", "drei"):
        queue_fact(core, text)
        core._maybe_speak_proactive_message()
    assert [m["text"] for m in broadcasts(core, "message")] == ["Kurz notiert: eins", "Kurz notiert: zwei"]
    assert core._proactive_prefs()["today"] == 2
    core.proactive_agent.memory_service.pending_fact_notice = None
    core.proactive_agent.budget_guard = MagicMock(pending_voice_notice=True, spent_pct=lambda: 85.0)
    core._maybe_speak_proactive_message()
    assert "Tagesbudgets" in broadcasts(core, "message")[-1]["text"]
    assert hint_core(max_per_day=0)._hint_limit() == 0 and hint_core(max_per_day="x")._hint_limit() == 8


def test_hints_are_never_forwarded_to_telegram():
    core = make_core(notices={"telegram_priority": "niedrig"})
    core.telegram = MagicMock(configured=True)
    sent = threading.Event()
    core.telegram.send_message_sync.side_effect = lambda text: sent.set()
    core.log_event("hint-budget", "Budget knapp", level="warning", priority="normal", category="hinweis")
    assert not sent.wait(0.3)


# ---- Panel ------------------------------------------------------------------
def test_notices_get_carries_proactive_prefs_and_feedback_values():
    reply = ask(hint_core(), {"type": "notices_get"})[0]
    assert reply["feedback"] == ["hilfreich", "unnötig", "falsch"]
    prefs = reply["proactive"]
    assert prefs["enabled"] is True and prefs["speak"] is True and prefs["quiet_hours"] == ""
    assert prefs["max_per_day"] == 8 and prefs["muted"] == [] and prefs["paused_until"] == "" and prefs["today"] == 0
    assert set(prefs["kinds"]) == set(KINDS)


def test_proactive_set_validates_and_applies_live():
    core = hint_core()
    reply = ask(core, {"type": "proactive_set", "pause_hours": 8, "quiet_hours": "23:00-07:00", "max_per_day": 3,
                       "speak": False, "muted": ["idle", "fakt"]})[0]
    assert reply["type"] == "notices_prefs_result" and reply["ok"] is True
    p = reply["proactive"]
    assert p["quiet_hours"] == "23:00-07:00" and p["max_per_day"] == 3 and p["speak"] is False
    assert p["muted"] == ["fakt", "idle"] and p["paused_until"]
    assert core.proactive_agent.muted == {"fakt", "idle"} and core._proactive_gate() == "wait"
    on_disk = json.loads(Path(config.SETTINGS_PATH).read_text(encoding="utf-8"))["proactive"]
    assert on_disk["max_per_day"] == 3 and on_disk["muted"] == ["fakt", "idle"]

    resume = ask(core, {"type": "proactive_set", "pause_hours": 0})[0]
    noon = datetime.now().astimezone().replace(hour=12, minute=0)   # außerhalb der Ruhezeit 23–7, egal wann der Lauf ist
    assert resume["proactive"]["paused_until"] == "" and core._proactive_gate(noon) == "text"   # speak bleibt aus
    off = ask(core, {"type": "proactive_set", "enabled": False})[0]
    assert off["proactive"]["enabled"] is False and core.proactive_agent.enabled is False


def test_proactive_set_rejects_bad_values():
    core = hint_core()
    for bad in ({"pause_hours": -1}, {"pause_hours": True}, {"pause_hours": 10_000}, {"quiet_hours": "spät"},
                {"max_per_day": 99}, {"max_per_day": "5"}, {"muted": ["gibtsnicht"]}, {"enabled": "ja"}, {}):
        reply = ask(core, {"type": "proactive_set", **bad})[0]
        assert reply["ok"] is False, bad
    assert not core.settings.get("proactive")


def test_notice_feedback_marks_entry_and_replies_with_list():
    core = hint_core()
    queue_fact(core)
    core._maybe_speak_proactive_message()
    entry_id = notice_store.load()[-1]["id"]
    before = json.dumps(core.settings, sort_keys=True)
    reply = ask(core, {"type": "notice_feedback", "id": entry_id, "value": "hilfreich"})[0]
    assert reply["type"] == "notices_list" and reply["recent"][0]["feedback"] == "hilfreich"
    assert json.dumps(core.settings, sort_keys=True) == before                  # nur Signal
    bad = ask(core, {"type": "notice_feedback", "id": entry_id, "value": "egal"})[0]
    assert bad["recent"][0]["feedback"] == "hilfreich"
