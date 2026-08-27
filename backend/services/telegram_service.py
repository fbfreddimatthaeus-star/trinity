"""
TelegramService — einziger Zugangspunkt zur Telegram Bot API (Benachrichtigungen).
Architektur-Regel 4: Try/Except mit Fallback, kein Absturz durch API-Ausfall.
Architektur-Regel 5: Token nur aus config/settings.json.
"""
import time
from typing import Callable, Optional

import requests

from .config import load_settings
from .logger import get_logger

logger = get_logger("telegram_service")

API_BASE = "https://api.telegram.org/bot{token}"
PLACEHOLDER_MARKERS = ("DEIN-", "DEINE-")


class TelegramService:
    def __init__(self):
        settings = load_settings()
        cfg = settings.get("telegram", {})
        self._token = cfg.get("bot_token", "")
        self._chat_id = cfg.get("chat_id", "")
        if any(m in str(self._token) for m in PLACEHOLDER_MARKERS):
            self._token = ""
        if any(m in str(self._chat_id) for m in PLACEHOLDER_MARKERS):
            self._chat_id = ""
        self._last_update_id = 0

    @property
    def configured(self) -> bool:
        return bool(self._token)

    @property
    def chat_id(self) -> Optional[str]:
        return self._chat_id or None

    def _url(self, method: str) -> str:
        return f"{API_BASE.format(token=self._token)}/{method}"

    def get_me(self) -> Optional[dict]:
        """Prueft, ob der Bot-Token gueltig ist. Liefert die Bot-Info oder None."""
        if not self.configured:
            logger.warning("Kein Telegram-Bot-Token konfiguriert.")
            return None
        try:
            resp = requests.get(self._url("getMe"), timeout=10)
            data = resp.json()
            if data.get("ok"):
                return data["result"]
            logger.error(f"getMe fehlgeschlagen: {data}")
            return None
        except requests.RequestException as e:
            logger.error(f"Telegram getMe Netzwerkfehler: {e}")
            return None

    def get_updates(self, timeout: int = 0) -> list:
        """Holt neue Nachrichten (long-polling wenn timeout>0). Aktualisiert den Offset."""
        if not self.configured:
            return []
        try:
            params = {"offset": self._last_update_id + 1, "timeout": timeout}
            resp = requests.get(
                self._url("getUpdates"), params=params, timeout=timeout + 10
            )
            data = resp.json()
            if not data.get("ok"):
                logger.error(f"getUpdates fehlgeschlagen: {data}")
                return []
            updates = data.get("result", [])
            if updates:
                self._last_update_id = max(u["update_id"] for u in updates)
            return updates
        except requests.RequestException as e:
            logger.error(f"Telegram getUpdates Netzwerkfehler: {e}")
            return []

    def send_message(self, text: str, chat_id: Optional[str] = None) -> bool:
        """Sendet eine Nachricht. Gibt False zurueck statt zu crashen wenn etwas fehlschlaegt."""
        target = chat_id or self._chat_id
        if not self.configured or not target:
            logger.warning("Telegram nicht vollstaendig konfiguriert (Token/Chat-ID fehlt).")
            return False
        try:
            resp = requests.post(
                self._url("sendMessage"),
                json={"chat_id": target, "text": text},
                timeout=10,
            )
            data = resp.json()
            if not data.get("ok"):
                logger.error(f"sendMessage fehlgeschlagen: {data}")
                return False
            return True
        except requests.RequestException as e:
            logger.error(f"Telegram sendMessage Netzwerkfehler: {e}")
            return False

    def listen(self, on_message: Callable[[str, str], None], stop_flag: Optional[Callable[[], bool]] = None):
        """Blockierendes Long-Polling. Ruft on_message(text, chat_id) fuer jede
        eingehende Textnachricht auf."""
        if not self.configured:
            logger.warning("Telegram-Listener nicht gestartet: kein Token konfiguriert.")
            return
        logger.info("Telegram Long-Polling gestartet.")
        while True:
            if stop_flag and stop_flag():
                break
            updates = self.get_updates(timeout=25)
            for update in updates:
                message = update.get("message") or {}
                text = message.get("text")
                chat = message.get("chat") or {}
                chat_id = str(chat.get("id", ""))
                if text and chat_id:
                    if not self._chat_id:
                        self._chat_id = chat_id
                        logger.info(f"Chat-ID automatisch erkannt: {chat_id}")
                    try:
                        on_message(text, chat_id)
                    except Exception as e:
                        logger.error(f"Fehler im Telegram-Message-Handler: {e}")
            if not updates:
                time.sleep(1)


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.telegram_service
    svc = TelegramService()
    me = svc.get_me()
    if me:
        print(f"Bot OK: @{me.get('username')} (id={me.get('id')})")
    else:
        print("Bot-Token ungueltig oder nicht konfiguriert.")

    print(f"Konfigurierte Chat-ID: {svc.chat_id or '(keine — noch nicht bekannt)'}")
    updates = svc.get_updates()
    print(f"Ausstehende Updates: {len(updates)}")
    for u in updates:
        msg = u.get("message", {})
        print(" -", msg.get("chat", {}).get("id"), ":", msg.get("text"))
