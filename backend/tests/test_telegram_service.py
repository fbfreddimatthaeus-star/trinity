"""Tests für TelegramService — Senden + Empfangen (Zieldatei Block 3
SUPPORT, Grundlage für Block 5). Monkeypatched Pfade, damit NIE die echte
config/settings.json oder logs/telegram_offset.json des Nutzers berührt
werden."""
from __future__ import annotations

import json
import time
from unittest.mock import MagicMock, patch

import pytest
import requests

from backend.services import telegram_service as ts


@pytest.fixture(autouse=True)
def isolated_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(ts, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(ts, "OFFSET_PATH", tmp_path / "telegram_offset.json")
    yield


def test_not_configured_without_token():
    svc = ts.TelegramService({"telegram": {"bot_token": "", "chat_id": ""}})
    assert svc.configured is False


def test_send_message_sync_false_without_token():
    svc = ts.TelegramService({"telegram": {"bot_token": "", "chat_id": ""}})
    assert svc.send_message_sync("Hallo") is False


def test_send_message_sync_false_on_network_failure():
    svc = ts.TelegramService({"telegram": {"bot_token": "FAKE", "chat_id": "1"}})
    with patch("backend.services.telegram_service.requests.post", side_effect=requests.ConnectionError):
        assert svc.send_message_sync("Hallo") is False


def test_send_message_sync_true_on_success():
    svc = ts.TelegramService({"telegram": {"bot_token": "FAKE", "chat_id": "1"}})
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    with patch("backend.services.telegram_service.requests.post", return_value=resp) as mock_post:
        assert svc.send_message_sync("Hallo") is True
    assert mock_post.call_args.kwargs["json"] == {"chat_id": "1", "text": "Hallo"}


def test_offset_persistence_round_trip(tmp_path):
    svc = ts.TelegramService({"telegram": {"bot_token": "FAKE", "chat_id": "1"}})
    assert svc._load_offset() == 0  # keine Datei -> 0
    svc._save_offset(42)
    assert svc._load_offset() == 42
    assert json.loads(ts.OFFSET_PATH.read_text(encoding="utf-8")) == {"offset": 42}


def test_is_from_allowed_user_no_whitelist_allows_everyone():
    svc = ts.TelegramService({"telegram": {"bot_token": "FAKE", "allowed_user_id": ""}})
    assert svc._is_from_allowed_user({"message": {"from": {"id": 999}}}) is True


def test_is_from_allowed_user_whitelist_blocks_others():
    svc = ts.TelegramService({"telegram": {"bot_token": "FAKE", "allowed_user_id": "12345"}})
    assert svc._is_from_allowed_user({"message": {"from": {"id": 12345}}}) is True
    assert svc._is_from_allowed_user({"message": {"from": {"id": 99999}}}) is False


def test_start_polling_is_noop_without_token():
    svc = ts.TelegramService({"telegram": {"bot_token": ""}})
    svc.start_polling(lambda u: None)
    assert svc._poll_thread is None


# ----------------------------------------------------------------------
# Genehmigungsflow (Block 5)
# ----------------------------------------------------------------------
def test_send_approval_request_builds_correct_inline_keyboard():
    svc = ts.TelegramService({"telegram": {"bot_token": "FAKE", "chat_id": "1"}})
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"result": {"message_id": 555}}
    with patch("backend.services.telegram_service.requests.post", return_value=resp) as mock_post:
        message_id = svc.send_approval_request("sd-abc", "Testvorschlag: ...")
    assert message_id == "555"
    payload = mock_post.call_args.kwargs["json"]
    buttons = payload["reply_markup"]["inline_keyboard"][0]
    assert buttons[0]["callback_data"] == "sd:approve:sd-abc"
    assert buttons[1]["callback_data"] == "sd:reject:sd-abc"


def test_send_approval_request_none_without_token():
    svc = ts.TelegramService({"telegram": {"bot_token": ""}})
    assert svc.send_approval_request("sd-abc", "text") is None


def test_send_approval_request_none_on_network_failure():
    svc = ts.TelegramService({"telegram": {"bot_token": "FAKE", "chat_id": "1"}})
    with patch("backend.services.telegram_service.requests.post", side_effect=requests.ConnectionError):
        assert svc.send_approval_request("sd-abc", "text") is None


def test_clear_approval_buttons_success():
    svc = ts.TelegramService({"telegram": {"bot_token": "FAKE", "chat_id": "1"}})
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    with patch("backend.services.telegram_service.requests.post", return_value=resp):
        assert svc.clear_approval_buttons("555") is True


def test_clear_approval_buttons_false_without_message_id():
    svc = ts.TelegramService({"telegram": {"bot_token": "FAKE", "chat_id": "1"}})
    assert svc.clear_approval_buttons("") is False


def test_parse_approval_callback_extracts_fields():
    update = {
        "callback_query": {
            "id": "cbq123",
            "data": "sd:approve:sd-20260907-abcd",
            "from": {"id": 111},
            "message": {"message_id": 999},
        }
    }
    parsed = ts.TelegramService.parse_approval_callback(update)
    assert parsed == ("approve", "sd-20260907-abcd", "cbq123", "999")


def test_parse_approval_callback_rejects_action():
    update = {"callback_query": {"id": "x", "data": "sd:reject:sd-1", "message": {"message_id": 1}}}
    action, sid, _, _ = ts.TelegramService.parse_approval_callback(update)
    assert action == "reject"
    assert sid == "sd-1"


def test_parse_approval_callback_none_for_non_callback_update():
    assert ts.TelegramService.parse_approval_callback({"message": {"text": "hallo"}}) is None


def test_parse_approval_callback_none_for_unrelated_callback_data():
    update = {"callback_query": {"id": "x", "data": "something:else", "message": {"message_id": 1}}}
    assert ts.TelegramService.parse_approval_callback(update) is None


def test_answer_callback_query_false_without_token():
    svc = ts.TelegramService({"telegram": {"bot_token": ""}})
    assert svc.answer_callback_query("cbq123") is False


def test_polling_dispatches_only_allowed_updates_and_advances_offset():
    svc = ts.TelegramService({"telegram": {"bot_token": "FAKE", "chat_id": "1", "allowed_user_id": "111"}})
    received = []
    call_count = {"n": 0}

    def fake_get(url, params=None, timeout=None):
        call_count["n"] += 1
        resp = MagicMock()
        resp.raise_for_status = lambda: None
        if call_count["n"] == 1:
            resp.json = lambda: {"result": [
                {"update_id": 1, "message": {"from": {"id": 111}, "text": "erlaubt"}},
                {"update_id": 2, "message": {"from": {"id": 222}, "text": "nicht erlaubt"}},
            ]}
        else:
            resp.json = lambda: {"result": []}
        return resp

    with patch("backend.services.telegram_service.requests.get", side_effect=fake_get):
        svc.start_polling(lambda u: received.append(u["update_id"]))
        time.sleep(0.8)
        svc.stop_polling()
        time.sleep(0.3)

    assert received == [1]
    assert svc._load_offset() == 2


# ---- 2026-09-26: erfolgreiche Sendungen stehen jetzt im Log (vorher nur Fehler) ----
def test_successful_sends_are_logged_with_a_short_preview(caplog):
    svc = ts.TelegramService({"telegram": {"bot_token": "FAKE", "chat_id": "1"}})
    resp = MagicMock()
    resp.raise_for_status = lambda: None
    resp.json.return_value = {"result": {"message_id": 77}}
    caplog.set_level("INFO", logger="trinity.telegram_service")
    long_text = "Lernsession fertig:\n" + "x" * 500
    with patch("backend.services.telegram_service.requests.post", return_value=resp):
        svc.send_message_sync(long_text)
        svc.send_approval_request("sd-1", "Beweis")
        svc.send_inline_buttons("Vorschlag zu deinem Ziel", [("Ja", "goal:approve:1")])
    lines = [r.getMessage() for r in caplog.records]
    assert any(line.startswith("Telegram-Nachricht gesendet: Lernsession fertig: xxx") and line.endswith("…")
               and len(line) < 120 for line in lines)
    assert "Genehmigungs-Anfrage gesendet: sd-1 (message_id 77)" in lines
    assert "Telegram-Nachricht mit Buttons gesendet: Vorschlag zu deinem Ziel (message_id 77)" in lines
