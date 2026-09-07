"""
TelegramService — Benachrichtigungen via Telegram Bot API.

Bewusst direkte HTTP-Aufrufe gegen die Bot-API (`requests`) statt der
`python-telegram-bot`-Bibliothek — für reines Senden von Nachrichten (kein
Empfangen/Polling nötig) ist deren asynchrone `Application`-Maschinerie
unnötige Komplexität für diesen einen Zweck.

Chat-ID-Erkennung (CLAUDE.md: "Chat-ID: einmal Bot anschreiben dann
automatisch"): `chat_id` in settings.json ist anfangs leer. Sobald der
Nutzer den Bot einmal angeschrieben hat, findet `_try_auto_detect_chat_id()`
das über `getUpdates` und schreibt es dauerhaft in `config/settings.json`
zurück — kein manuelles Eintragen nötig.

Kein Absturz ohne Token/Chat-ID (Regel 4/10) — `send_message()` gibt dann
einfach `False` zurück und loggt, statt zu werfen.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import requests

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.telegram_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.json"

API_BASE = "https://api.telegram.org/bot{token}/{method}"


class TelegramService:
    def __init__(self, settings: dict):
        self._settings = settings
        self.bot_token = cfg_get(settings, "telegram.bot_token", "")
        self.chat_id = cfg_get(settings, "telegram.chat_id", "")
        self.configured = bool(self.bot_token)

        if not self.configured:
            logger.info("Telegram nicht konfiguriert (kein bot_token in settings.json) — Benachrichtigungen aus")

    def _url(self, method: str) -> str:
        return API_BASE.format(token=self.bot_token, method=method)

    def _try_auto_detect_chat_id(self) -> bool:
        try:
            r = requests.get(self._url("getUpdates"), timeout=10)
            r.raise_for_status()
            results = r.json().get("result", [])
            if not results:
                return False
            chat_id = str(results[-1]["message"]["chat"]["id"])
            self.chat_id = chat_id
            self._persist_chat_id(chat_id)
            logger.info("Telegram chat_id automatisch erkannt und gespeichert: %s", chat_id)
            return True
        except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
            logger.debug("Telegram chat_id noch nicht automatisch erkennbar: %s", exc)
            return False

    def _persist_chat_id(self, chat_id: str) -> None:
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8")) if SETTINGS_PATH.exists() else {}
            data.setdefault("telegram", {})["chat_id"] = chat_id
            SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            logger.warning("Konnte chat_id nicht in settings.json speichern: %s", exc)

    def send_message_sync(self, text: str) -> bool:
        if not self.configured:
            logger.info("Telegram-Nachricht NICHT gesendet (kein Token konfiguriert): %s", text)
            return False

        if not self.chat_id and not self._try_auto_detect_chat_id():
            logger.info(
                "Telegram-Nachricht NICHT gesendet — chat_id unbekannt, bitte den Bot "
                "einmal anschreiben, dann wird sie automatisch erkannt: %s",
                text,
            )
            return False

        try:
            r = requests.post(
                self._url("sendMessage"), json={"chat_id": self.chat_id, "text": text}, timeout=10
            )
            r.raise_for_status()
            return True
        except requests.RequestException as exc:
            logger.warning("Telegram-Nachricht fehlgeschlagen: %s", exc)
            return False
