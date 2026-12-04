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

Schwellen nach Modellgröße (2026-09-26, STATUS.md B2): die beiden Werte sind für
ein 14B-Modell (~9 GB Datei, ~10 GB RAM beim Laden) kalibriert. Kennt der
Aufrufer die Größe des Modells, sinken sie für kleinere Modelle anteilig — das
0,5B-Reflexmodell (0,4 GB) bekam sonst dieselbe Sperre wie ein 14B. Nie unter
MIN_ABORT_GB/MIN_WARN_GB, nie über die eingestellten Werte (größere Modelle
behalten sie). Abschaltbar mit `memory_guard.scale_by_model_size: false`.
"""
from __future__ import annotations

import logging

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.memory_guard")

OK = "ok"
LOW = "low"
CRITICAL = "critical"

_GB = 1024 ** 3
REFERENCE_MODEL_GB = 9.0     # ein 14B-Modell (q4) — daran sind warn/abort kalibriert
MIN_ABORT_GB = 0.5
MIN_WARN_GB = 1.0


class MemoryGuard:
    def __init__(self, settings: dict):
        self.enabled = bool(cfg_get(settings, "memory_guard.enabled", False))
        self.auto_fallback = bool(cfg_get(settings, "memory_guard.auto_fallback", True))
        self.warn_free_gb = self._as_float(cfg_get(settings, "memory_guard.warn_free_gb", 4), 4.0)
        self.abort_free_gb = self._as_float(cfg_get(settings, "memory_guard.abort_free_gb", 2), 2.0)
        self.scale_by_model_size = bool(cfg_get(settings, "memory_guard.scale_by_model_size", True))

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

    def thresholds(self, model_gb: float | None = None) -> tuple[float, float]:
        """(warn, abort) in GB — für ein Modell mit `model_gb` GB anteilig gesenkt
        (siehe Moduldoc), ohne Größe oder ohne Skalierung die eingestellten Werte."""
        if not self.scale_by_model_size or not model_gb or model_gb <= 0:
            return self.warn_free_gb, self.abort_free_gb
        factor = min(1.0, model_gb / REFERENCE_MODEL_GB)
        abort = min(self.abort_free_gb, max(MIN_ABORT_GB, self.abort_free_gb * factor))
        warn = min(self.warn_free_gb, max(MIN_WARN_GB, abort, self.warn_free_gb * factor))
        return warn, abort

    def status(self, model_gb: float | None = None) -> tuple[str, float | None]:
        """(OK|LOW|CRITICAL, verfügbare GB). Ist der Guard aus oder der RAM
        nicht ermittelbar: (OK, None/Wert) — nie eine Blockade ohne Beleg.
        `model_gb`: Größe des Modells, das geladen werden soll (optional)."""
        if not self.enabled:
            return OK, None
        available = self.available_gb()
        if available is None:
            return OK, None
        warn, abort = self.thresholds(model_gb)
        if available < abort:
            return CRITICAL, available
        if available < warn:
            return LOW, available
        return OK, available

    def choose_model_for_ram(
        self,
        requested_model: str,
        fallback_model: str = "qwen2.5:7b",
        model_gb: float | None = None,
        on_fallback=None,
    ) -> tuple[str, bool]:
        """Wählt bei knappem RAM (LOW/CRITICAL) das kleinere Modell, wenn `auto_fallback` aktiv ist.
        Gibt `(gewaehltes_modell, wurde_heruntergestuft)` zurück."""
        if not self.enabled or not self.auto_fallback:
            return requested_model, False
        if not requested_model or not fallback_model or requested_model == fallback_model:
            return requested_model, False
        st, avail = self.status(model_gb)
        if st in (LOW, CRITICAL):
            if on_fallback is not None:
                try:
                    on_fallback(requested_model, fallback_model, avail)
                except Exception:  # noqa: BLE001
                    pass
            return fallback_model, True
        return requested_model, False
