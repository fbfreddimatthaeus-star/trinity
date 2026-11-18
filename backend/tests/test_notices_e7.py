"""Meldungen nach Zieldatei Anhang E.7 (2026-11-14): Priorität, Verlauf über Neustarts in memory/notices.json,
Präferenzen (Mindeststufe im Chat, Telegram-Weiterleitung), Aufgaben-, Ziel- und Sicherheitsereignisse.
Freigaben dürfen von keiner Präferenz versteckt oder an Telegram kopiert werden."""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from backend.main import SecurityLogWatcher
from backend.services import config, notice_store
from backend.tests.test_main_panels import ask, make_core


def broadcasts(core, kind):
    return [c.args[0] for c in core.broadcast.call_args_list if c.args and c.args[0].get("type") == kind]


def telegram_core(threshold):
    core = make_core(notices={"telegram_priority": threshold})
    core.telegram = MagicMock(configured=True)
    sent = threading.Event()
    core.telegram.send_message_sync.side_effect = lambda text: sent.set()
    return core, sent


# ---- Speicher -------------------------------------------------------------
def test_store_survives_restart_and_keeps_newest_first():
    notice_store.add("erste", code="a")
    notice_store.add("zweite", code="b", level="warning")
    on_disk = json.loads(Path(notice_store.STATE_PATH).read_text(encoding="utf-8"))
    assert [e["code"] for e in on_disk] == ["a", "b"]
    assert [e["code"] for e in notice_store.recent()] == ["b", "a"]  # neu gelesen aus der Datei


def test_store_caps_at_max_entries():
    for i in range(notice_store.MAX_ENTRIES + 5):
        notice_store.add(f"m{i}", code=f"c{i}")
    entries = notice_store.load()
    assert len(entries) == notice_store.MAX_ENTRIES
    assert entries[-1]["code"] == f"c{notice_store.MAX_ENTRIES + 4}"


def test_store_tolerates_broken_file():
    Path(notice_store.STATE_PATH).parent.mkdir(parents=True, exist_ok=True)
    Path(notice_store.STATE_PATH).write_text("{kaputt", encoding="utf-8")
    assert notice_store.recent() == []
    assert notice_store.add("geht wieder")["text"] == "geht wieder"


def test_priority_and_category_rules():
    assert notice_store.priority_for("info") == "niedrig"
    assert notice_store.priority_for("warning") == "normal"
    assert notice_store.priority_for("error") == "hoch"
    assert notice_store.priority_for("info", has_choices=True) == "hoch"
    assert notice_store.category_for("payment-123") == "freigabe"
    assert notice_store.category_for("budget-warn") == "freigabe"
    assert notice_store.category_for("goal-fitness") == "ziel"
    assert notice_store.category_for("task-research") == "aufgabe"
    assert notice_store.category_for("security-ws") == "sicherheit"
    assert notice_store.category_for("ollama_down") == "system"


# ---- Präferenzen ------------------------------------------------------------
def test_notice_below_min_priority_is_quiet_but_kept():
    core = make_core(notices={"min_priority": "hoch"})
    core.notice("kurz", "Nur ein Hinweis")
    message = broadcasts(core, "system_notice")[0]
    assert message["quiet"] is True and message["priority"] == "niedrig" and message["category"] == "system"
    assert notice_store.recent()[0]["code"] == "kurz"


def test_questions_are_never_quiet():
    core = make_core(notices={"min_priority": "hoch"})
    choice = {"type": "payment_decide", "id": "x", "approve": True, "label": "Ja"}
    core.notice("payment-x", "Zahlung freigeben?", level="info", choices=[choice], priority="niedrig")
    core.notice("hinweis", "Mit Knopf", action="open_settings")
    assert all("quiet" not in m for m in broadcasts(core, "system_notice"))


def test_default_prefs_show_everything_and_forward_nothing():
    core = make_core()
    core.telegram = MagicMock(configured=True)
    core.notice("ollama_down", "Ollama aus", level="error")
    assert "quiet" not in broadcasts(core, "system_notice")[0]
    core.telegram.send_message_sync.assert_not_called()


def test_telegram_forwarding_respects_threshold():
    core, sent = telegram_core("normal")
    core.notice("leise", "Unwichtig")  # niedrig -> nein
    assert not sent.wait(0.2)
    core.notice("ollama_down", "Ollama aus", level="warning")  # normal -> ja
    assert sent.wait(2)
    text = core.telegram.send_message_sync.call_args.args[0]
    assert text == "Trinity · Hardware & Anbieter: Ollama aus"


def test_approvals_and_goals_are_never_forwarded():
    core, sent = telegram_core("niedrig")
    choice = {"type": "budget_decide", "id": "b", "approve": True, "label": "Ja"}
    core.notice("budget-b", "Budget erhöhen?", choices=[choice])
    core._goal_broadcast({"type": "goal_proposal", "slug": "lauf", "goal_title": "Laufen", "title": "Plan"})
    assert not sent.wait(0.3)


def test_prefs_set_validates_and_writes_isolated_settings():
    core = make_core()
    reply = ask(core, {"type": "notices_prefs_set", "min_priority": "normal", "telegram_priority": "hoch"})[0]
    assert reply["ok"] is True and reply["prefs"] == {"min_priority": "normal", "telegram_priority": "hoch"}
    on_disk = json.loads(Path(config.SETTINGS_PATH).read_text(encoding="utf-8"))
    assert on_disk["notices"] == {"min_priority": "normal", "telegram_priority": "hoch", "error_codes": True}  # andere Schlüssel bleiben

    bad = ask(core, {"type": "notices_prefs_set", "min_priority": "alles", "telegram_priority": "sofort"})[0]
    assert bad["ok"] is False and bad["prefs"]["min_priority"] == "normal"


def test_notices_get_sends_history_prefs_and_categories():
    core = make_core()
    core.notice("ollama_down", "Ollama aus", level="warning", sticky=True)
    reply = ask(make_core(), {"type": "notices_get"})[0]  # neuer Kern = Neustart
    assert reply["active"] == []
    assert reply["recent"][0]["code"] == "ollama_down"
    assert reply["prefs"] == {"min_priority": "niedrig", "telegram_priority": "aus"}
    assert reply["categories"]["sicherheit"] == "Sicherheit"


# ---- Ereignisse -------------------------------------------------------------
def test_finished_task_is_logged():
    core = make_core()
    core._on_task_event("finished", SimpleNamespace(status="failed", description="Recherche Akkus", task_type="research"))
    entry = notice_store.recent()[0]
    assert entry["code"] == "task-research" and entry["category"] == "aufgabe"
    assert entry["text"] == "Recherche Akkus fehlgeschlagen" and entry["priority"] == "normal"
    assert broadcasts(core, "notice_logged")[0]["entry"] == entry


def test_running_task_is_not_logged():
    core = make_core()
    core._on_task_event("started", SimpleNamespace(status="running", description="x", task_type="research"))
    assert notice_store.recent() == []


def test_goal_proposal_is_logged_without_buttons():
    core = make_core()
    core._goal_broadcast({"type": "goal_proposal", "slug": "lauf", "goal_title": "Laufen", "title": "Plan A"})
    entry = notice_store.recent()[0]
    assert entry["category"] == "ziel" and "Plan A" in entry["text"] and "choices" not in entry
    assert broadcasts(core, "goal_proposal")  # die Karte selbst geht weiter ans HUD


def test_security_watcher_turns_rejections_into_high_notices():
    core = make_core()
    watcher = SecurityLogWatcher(core.notice).attach()
    try:
        logging.getLogger("trinity.telegram_service").warning("Telegram-Update von nicht erlaubter User-ID ignoriert")
        logging.getLogger("trinity.telegram_service").warning("etwas anderes")
    finally:
        watcher.detach()
    entries = notice_store.recent()
    assert [e["code"] for e in entries] == ["security-telegram"]
    assert entries[0]["priority"] == "hoch" and entries[0]["category"] == "sicherheit"
    logging.getLogger("trinity.telegram_service").warning("Telegram-Update von nicht erlaubter User-ID ignoriert")
    assert len(notice_store.recent()) == 1  # nach detach kein Beobachter mehr


def test_hud_ready_sends_activity_history():
    core = make_core()
    core.log_event("task-x", "Aufgabe fertig", level="ok")
    replies = ask(core, {"type": "hud_ready"})
    history = [m for m in replies if m["type"] == "activity_history"]
    assert history and history[0]["items"][0]["text"] == "Aufgabe fertig"
