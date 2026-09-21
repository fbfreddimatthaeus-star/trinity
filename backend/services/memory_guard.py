"""
MemoryGuard — RAM-Schutz vor dem Laden eines Ollama-Modells (Beta-
Vorbereitung 1.6).

Hintergrund (STATUS.md "Bekannte Probleme"): ein geladenes 14B-Modell belegt
neben dem VRAM auch ~10GB System-RAM. Auf 16GB-Maschinen wurde das Backend
dadurch mehrfach vom Windows-Speicherschutz beendet, mitten in einer
Antwort. Statt das Laden blind zu versuchen, prüft dieser Guard vorher den
tatsächlich verfügbaren Arbeitsspeicher (`psutil.virtual_memory().available`
— inklusive freigebbarem Cache, das ist die Zahl, die Windows selbst für
"passt noch rein" heranzieht, nicht der kleinere "free"-Wert):

    >= warn_free_gb (Standard 4)            -> "ok"
    <  warn_free_gb, >= abort_free_gb       -> "low":  Laden wird versucht, aber
                                               XTTS geht vorübergehend auf CPU
                                               und der Nutzer wird informiert
    <  abort_free_gb (Standard 2)           -> "critical": Laden wird abgebrochen
                                               (kein Prozess-Kill mehr), der
                                               ModelRouter weicht auf Claude aus

Kein Absturz wenn psutil fehlt oder fehlschlägt (Regel 4/10): dann liefert
`status()` "ok", im Zweifel wird das Laden nicht grundlos verhindert.

`memory_guard.enabled` ist im Code standardmäßig AUS (wie `llm.streaming_
enabled`): jeder Test/Aufrufer mit einem Minimal-Settings-Dict verhält sich
exakt wie zuvor. Die echte Aktivierung passiert über settings.json
(`settings.example.json` liefert `true`).
"""
from __future__ import annotations

import logging

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.memory_guard")

OK = "ok"
LOW = "low"
CRITICAL = "critical"

_GB = 1024 ** 3


class MemoryGuard:
    def __init__(self, settings: dict):
        self.enabled = bool(cfg_get(settings, "memory_guard.enabled", False))
        self.warn_free_gb = self._as_float(cfg_get(settings, "memory_guard.warn_free_gb", 4), 4.0)
        self.abort_free_gb = self._as_float(cfg_get(settings, "memory_guard.abort_free_gb", 2), 2.0)

    @staticmethod
    def _as_float(value, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def available_gb(self) -> float | None:
        """Verfügbarer Arbeitsspeicher in GB, None wenn nicht ermittelbar."""
        try:
            import psutil

            return psutil.virtual_memory().available / _GB
        except Exception as exc:  # noqa: BLE001 — Regel 4/10: fehlendes psutil darf nichts blockieren
            logger.debug("RAM-Abfrage nicht möglich: %s", exc)
            return None

    def status(self) -> tuple[str, float | None]:
        """(OK|LOW|CRITICAL, verfügbare GB). Ist der Guard aus oder der RAM
        nicht ermittelbar: (OK, None/Wert) — nie eine Blockade ohne Beleg."""
        if not self.enabled:
            return OK, None
        available = self.available_gb()
        if available is None:
            return OK, None
        if available < self.abort_free_gb:
            return CRITICAL, available
        if available < self.warn_free_gb:
            return LOW, available
        return OK, available
