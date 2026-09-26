"""
TelegramService — Benachrichtigungen + Empfangen via Telegram Bot API.

Bewusst direkte HTTP-Aufrufe gegen die Bot-API (`requests`) statt der
`python-telegram-bot`-Bibliothek — auch für das Long-Poll-Empfangen reicht
ein einfacher Thread mit `getUpdates`, deren asynchrone `Application`-
Maschinerie wäre unnötige Komplexität für diesen einen Zweck.

Chat-ID-Erkennung (CLAUDE.md: "Chat-ID: einmal Bot anschreiben dann
automatisch"): `chat_id` in settings.json ist anfangs leer. Sobald der
Nutzer den Bot einmal angeschrieben hat, findet `_try_auto_detect_chat_id()`
das über `getUpdates` und schreibt es dauerhaft in `config/settings.json`
zurück — kein manuelles Eintragen nötig.

Empfangen/Polling (Zieldatei Block 3, SUPPORT: "Telegram Bot — sendet UND
empfängt"): `start_polling()` startet einen Daemon-Thread, der per
Long-Poll (`getUpdates`, `timeout=25`) neue Updates abholt und pro Update
den übergebenen Callback aufruft. Der Offset wird in `logs/telegram_offset.
json` persistiert — UND ZWAR BEVOR der Callback aufgerufen wird, damit ein
Absturz mitten im Callback dasselbe Update nicht endlos wiederholt (siehe
`_poll_loop`). Das ist bewusst generische Infrastruktur, unabhängig von
Block 5 (Selbstentwicklungs-Genehmigung) — die nutzt das hier später nur.

Kein Absturz ohne Token/Chat-ID (Regel 4/10) — `send_message()` gibt dann
einfach `False` zurück und loggt, statt zu werfen. Polling ohne Token
startet erst gar nicht (kein Endlos-Fehler-Loop).
"""
from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from typing import Callable

import requests

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.telegram_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.json"
OFFSET_PATH = PROJECT_ROOT / "logs" / "telegram_offset.json"

API_BASE = "https://api.telegram.org/bot{token}/{method}"
POLL_TIMEOUT_SECONDS = 25


def _preview(text: str, limit: int = 80) -> str:
    """Kurze, einzeilige Vorschau für das Log (nie der ganze Text)."""
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


class TelegramService:
    def __init__(self, settings: dict):
        self._settings = settings
        self.bot_token = cfg_get(settings, "telegram.bot_token", "")
        self.chat_id = cfg_get(settings, "telegram.chat_id", "")
        self.allowed_user_id = str(cfg_get(settings, "telegram.allowed_user_id", "") or "")
        self.configured = bool(self.bot_token)

        self._poll_thread: threading.Thread | None = None
        self._poll_stop = threading.Event()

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
            # 2026-09-26: auch Erfolge protokollieren (vorher sah man im Log nur Fehler).
            logger.info("Telegram-Nachricht gesendet: %s", _preview(text))
            return True
        except requests.RequestException as exc:
            logger.warning("Telegram-Nachricht fehlgeschlagen: %s", exc)
            return False

    # ------------------------------------------------------------------
    # Empfangen / Long-Poll (Block 3 SUPPORT, Grundlage für Block 5)
    # ------------------------------------------------------------------
    def _load_offset(self) -> int:
        try:
            data = json.loads(OFFSET_PATH.read_text(encoding="utf-8"))
            return int(data.get("offset", 0))
        except (OSError, ValueError, TypeError):
            return 0

    def _save_offset(self, offset: int) -> None:
        try:
            OFFSET_PATH.parent.mkdir(parents=True, exist_ok=True)
            OFFSET_PATH.write_text(json.dumps({"offset": offset}), encoding="utf-8")
        except OSError as exc:
            logger.warning("Konnte Telegram-Offset nicht speichern: %s", exc)

    def _is_from_allowed_user(self, update: dict) -> bool:
        """
        Sicherheits-Whitelist (Voraussetzung für Block 5, siehe STATUS.md):
        ohne gesetzte `telegram.allowed_user_id` wird NICHTS gefiltert
        (Rückwärtskompatibilität für reines Senden) — sobald eine ID gesetzt
        ist, werden Updates von jeder anderen User-ID stillschweigend
        ignoriert, damit niemand außer dem Nutzer selbst über Telegram
        irgendetwas auslösen kann.
        """
        if not self.allowed_user_id:
            return True
        sender = (update.get("callback_query") or update.get("message") or {}).get("from", {})
        sender_id = str(sender.get("id", ""))
        return sender_id == self.allowed_user_id

    def _poll_loop(self, on_update: Callable[[dict], None]) -> None:
        offset = self._load_offset()
        logger.info("Telegram-Long-Poll gestartet (offset=%d)", offset)
        while not self._poll_stop.is_set():
            try:
                r = requests.get(
                    self._url("getUpdates"),
                    params={"offset": offset + 1, "timeout": POLL_TIMEOUT_SECONDS},
                    timeout=POLL_TIMEOUT_SECONDS + 10,
                )
                r.raise_for_status()
                results = r.json().get("result", [])
            except requests.RequestException as exc:
                logger.warning("Telegram-Poll fehlgeschlagen, versuche es weiter: %s", exc)
                self._poll_stop.wait(5)  # kurze Pause statt Endlos-Fehler-Spam
                continue

            if not results:
                # Normalerweise blockiert getUpdates(timeout=25) server-seitig
                # bis zu 25s bei leeren Ergebnissen (echtes Long-Poll) — diese
                # kurze Pause ist nur ein Sicherheitsnetz, falls ein Proxy
                # o.ä. schneller antwortet, damit hier nie eine Endlos-
                # Schleife ohne jede Wartezeit entsteht.
                self._poll_stop.wait(1)
                continue

            for update in results:
                offset = update["update_id"]
                # Offset SOFORT persistieren, BEVOR der Callback läuft — ein
                # Absturz mitten im Callback (z.B. während eines Deploys,
                # siehe Block 5) darf dasselbe Update nicht erneut zustellen.
                self._save_offset(offset)
                if not self._is_from_allowed_user(update):
                    logger.warning("Telegram-Update von nicht erlaubter User-ID ignoriert")
                    continue
                try:
                    on_update(update)
                except Exception as exc:  # noqa: BLE001 — Regel 5: nie crashen, weiter pollen
                    logger.error("Telegram-Update-Callback fehlgeschlagen: %s", exc)

        logger.info("Telegram-Long-Poll beendet")

    # ------------------------------------------------------------------
    # Genehmigungsflow (Block 5) — Inline-Keyboard senden/auswerten
    # ------------------------------------------------------------------
    def send_approval_request(self, suggestion_id: str, proof_text: str) -> str | None:
        """Sendet den Test-Beweis (Ergebnis, nicht Code — siehe Zieldatei)
        mit [Genehmigen]/[Ablehnen]-Buttons. Gibt die Telegram-message_id
        zurück (zum späteren Entfernen der Buttons) oder None bei Fehler
        (Regel 4 — kein Absturz, der Aufrufer behandelt None als
        'Anfrage nicht zustellbar')."""
        if not self.configured:
            logger.info("Genehmigungs-Anfrage NICHT gesendet (kein Token konfiguriert): %s", suggestion_id)
            return None
        if not self.chat_id and not self._try_auto_detect_chat_id():
            logger.info("Genehmigungs-Anfrage NICHT gesendet — chat_id unbekannt: %s", suggestion_id)
            return None

        payload = {
            "chat_id": self.chat_id,
            "text": proof_text,
            "reply_markup": {
                "inline_keyboard": [[
                    {"text": "✅ Genehmigen", "callback_data": f"sd:approve:{suggestion_id}"},
                    {"text": "❌ Ablehnen", "callback_data": f"sd:reject:{suggestion_id}"},
                ]]
            },
        }
        try:
            r = requests.post(self._url("sendMessage"), json=payload, timeout=10)
            r.raise_for_status()
            message_id = str(r.json()["result"]["message_id"])
            logger.info("Genehmigungs-Anfrage gesendet: %s (message_id %s)", suggestion_id, message_id)
            return message_id
        except (requests.RequestException, KeyError, ValueError) as exc:
            logger.warning("Genehmigungs-Anfrage fehlgeschlagen: %s", exc)
            return None

    def send_inline_buttons(self, text: str, buttons: list[tuple[str, str]]) -> str | None:
        """Allgemeine Variante von send_approval_request() (2026-09-25, Goal
        Engine: "goal:approve:<id>"/"goal:reject:<id>"). `buttons` = [(Beschriftung,
        callback_data)]; callback_data ist bei Telegram auf 64 Bytes begrenzt.
        Gibt die message_id zurück oder None (Regel 4 — kein Absturz)."""
        if not self.configured:
            logger.info("Telegram-Nachricht mit Buttons NICHT gesendet (kein Token konfiguriert)")
            return None
        if not self.chat_id and not self._try_auto_detect_chat_id():
            logger.info("Telegram-Nachricht mit Buttons NICHT gesendet — chat_id unbekannt")
            return None
        row = [{"text": label, "callback_data": data[:64]} for label, data in buttons]
        payload = {"chat_id": self.chat_id, "text": text[:4000], "reply_markup": {"inline_keyboard": [row]}}
        try:
            r = requests.post(self._url("sendMessage"), json=payload, timeout=10)
            r.raise_for_status()
            message_id = str(r.json()["result"]["message_id"])
            logger.info("Telegram-Nachricht mit Buttons gesendet: %s (message_id %s)", _preview(text), message_id)
            return message_id
        except (requests.RequestException, KeyError, ValueError) as exc:
            logger.warning("Telegram-Nachricht mit Buttons fehlgeschlagen: %s", exc)
            return None

    def clear_approval_buttons(self, message_id: str) -> bool:
        """Entfernt die Buttons nach einer Entscheidung (verhindert einen
        zweiten Klick auf eine bereits verarbeitete Anfrage)."""
        if not self.configured or not self.chat_id or not message_id:
            return False
        try:
            r = requests.post(
                self._url("editMessageReplyMarkup"),
                json={"chat_id": self.chat_id, "message_id": message_id, "reply_markup": {"inline_keyboard": []}},
                timeout=10,
            )
            r.raise_for_status()
            return True
        except requests.RequestException as exc:
            logger.warning("Konnte Genehmigungs-Buttons nicht entfernen: %s", exc)
            return False

    def answer_callback_query(self, callback_query_id: str, text: str = "") -> bool:
        """Beendet das Lade-Symbol auf dem gedrückten Button in Telegram —
        rein kosmetisch, kein Absturz falls das mal fehlschlägt."""
        if not self.configured:
            return False
        try:
            r = requests.post(
                self._url("answerCallbackQuery"),
                json={"callback_query_id": callback_query_id, "text": text},
                timeout=10,
            )
            r.raise_for_status()
            return True
        except requests.RequestException as exc:
            logger.debug("answerCallbackQuery fehlgeschlagen (kosmetisch, egal): %s", exc)
            return False

    @staticmethod
    def parse_approval_callback(update: dict) -> tuple[str, str, str, str] | None:
        """Extrahiert (action, suggestion_id, callback_query_id, message_id)
        aus einem 'sd:<approve|reject>:<id>'-Callback, oder None wenn das
        Update kein solcher Callback ist (z.B. eine normale Text-Nachricht
        — start_polling()-Callbacks müssen das selbst abfangen können)."""
        callback = update.get("callback_query")
        if not callback:
            return None
        data = callback.get("data", "")
        match = re.match(r"^sd:(approve|reject):(.+)$", data)
        if not match:
            return None
        action, suggestion_id = match.group(1), match.group(2)
        callback_query_id = str(callback.get("id", ""))
        message_id = str(callback.get("message", {}).get("message_id", ""))
        return action, suggestion_id, callback_query_id, message_id

    def start_polling(self, on_update: Callable[[dict], None]) -> None:
        """Startet das Empfangen als Daemon-Thread. No-op ohne Token/bereits
        laufendem Poll-Thread (Regel 9/10 — kein Absturz, keine doppelten
        Threads)."""
        if not self.configured:
            logger.info("Telegram-Polling nicht gestartet (kein bot_token konfiguriert)")
            return
        if self._poll_thread is not None and self._poll_thread.is_alive():
            return
        self._poll_stop.clear()
        self._poll_thread = threading.Thread(target=self._poll_loop, args=(on_update,), daemon=True)
        self._poll_thread.start()

    def stop_polling(self) -> None:
        self._poll_stop.set()
