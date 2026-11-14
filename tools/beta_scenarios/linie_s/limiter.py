"""Anfragen-Limiter für OpenRouter-Free (TRINITY_Zieldatei.md, Linie S, S1.7).

Das Free-Limit ist eine Zahl von Anfragen pro Zeit (20 pro Minute, 1.000 pro Tag beim Nutzer), nicht Tokens:
  - höchstens `per_minute` Anfragen in jedem gleitenden 60-s-Fenster (wartet, statt zu überziehen)
  - Tageszähler (Standard 900, unter dem echten Limit von 1.000), in einer Datei gespeichert, damit ein
    Neustart des Runners ihn nicht zurücksetzt; neuer Tag = UTC-Datum
  - jede gestartete Anfrage zählt, auch eine fehlgeschlagene (so zählt OpenRouter auch)
  - 429: Pause (Retry-After oder 60 s), danach höchstens EIN weiterer Versuch — kein Retry-Sturm
  - 402: sofortiger Abbruch des ganzen Laufs (kein Guthaben/kein Free-Zugang mehr)
Uhr und Schlaf sind einsetzbar, damit die Tests ohne echtes Warten laufen.
"""
from __future__ import annotations

import json
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


class DailyLimitReached(RuntimeError):
    pass


class PaymentRequired(RuntimeError):
    """HTTP 402 — der Lauf muss sofort enden."""


class RateLimiter:
    def __init__(self, state_file: Path | None = None, per_minute: int = 20, daily_limit: int = 900,
                 clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep):
        self.state_file = Path(state_file) if state_file else None
        self.per_minute = max(1, int(per_minute))
        self.daily_limit = max(1, int(daily_limit))
        self.clock, self.sleep = clock, sleep
        self.window: deque[float] = deque()
        self.paused_until = 0.0
        self.day, self.count = self._today(), 0
        self._load()

    def _today(self) -> str:
        return datetime.fromtimestamp(self.clock(), tz=timezone.utc).date().isoformat()

    def _load(self) -> None:
        if self.state_file is None or not self.state_file.is_file():
            return
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if data.get("day") == self.day:
            self.count = int(data.get("count", 0))
            self.paused_until = float(data.get("paused_until", 0.0))

    def _save(self) -> None:
        if self.state_file is None:
            return
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps({"day": self.day, "count": self.count,
                                               "paused_until": self.paused_until}), encoding="utf-8")

    def remaining_today(self) -> int:
        self._roll_day()
        return max(0, self.daily_limit - self.count)

    def _roll_day(self) -> None:
        today = self._today()
        if today != self.day:
            self.day, self.count = today, 0
            self._save()

    def acquire(self) -> None:
        """Vor JEDER Anfrage. Wartet auf Pause/Minutenfenster; wirft DailyLimitReached, wenn heute nichts mehr geht."""
        self._roll_day()
        if self.count >= self.daily_limit:
            raise DailyLimitReached(f"Tageslimit erreicht ({self.count}/{self.daily_limit} Anfragen, UTC-Tag {self.day})")
        now = self.clock()
        if self.paused_until > now:
            self.sleep(self.paused_until - now)
            now = self.clock()
        while self.window and now - self.window[0] >= 60:
            self.window.popleft()
        if len(self.window) >= self.per_minute:
            self.sleep(60 - (now - self.window[0]) + 0.05)
            now = self.clock()
            while self.window and now - self.window[0] >= 60:
                self.window.popleft()
        self.window.append(now)
        self.count += 1
        self._save()

    def on_429(self, retry_after: float | None = None) -> None:
        self.paused_until = self.clock() + (retry_after if retry_after and retry_after > 0 else 60.0)
        self._save()

    @staticmethod
    def on_402(detail: str = "") -> None:
        raise PaymentRequired(f"HTTP 402 — Lauf abgebrochen. {detail}".strip())
