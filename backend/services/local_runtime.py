"""Trinity Deep Local Runtime, Stufe Personal 1.0 (Zieldatei 60.4, Nutzer-Auftrag 2026-11-25).

Für 1.0 gilt nur: eine einheitliche Runtime-Schnittstelle, grundlegende Modellverwaltung und die Erkennung und
Anzeige der vorhandenen Ressourcen. Es gibt genau einen Adapter, Ollama (Stack). Layer-Streaming, Auslagern auf die
SSD, Prefetch, Compute Scheduler und weitere Engines sind Personal 2.x und hier bewusst nicht gebaut. Deep Local
meldet sich darum als „nicht verfügbar“, nie als kompatibel (60.5).

Die Runtime ist kein Agent (60.3): sie liest nur, was Ollama auf diesem PC meldet, startet nichts, lädt nichts und
schickt nichts nach außen. Ohne Ollama oder ohne erkannte Hardware kein Absturz (Regel 10), dann „nicht prüfbar“.
"""
from __future__ import annotations

import logging
from typing import Any

import requests

from backend.services import hardware

logger = logging.getLogger("trinity.local_runtime")

RAM_RESERVE_GB = 4.0   # bleibt für Windows, Trinity und das HUD frei, bevor ein Modell in den Arbeitsspeicher ausweicht

FIT_TEXT = {
    "gpu": "passt in den Grafikspeicher",
    "split": "passt nur teilweise in den Grafikspeicher, der Rest läuft auf dem Prozessor: deutlich langsamer",
    "cpu": "keine Grafikkarte erkannt, läuft nur auf dem Prozessor: langsam",
    "too_big": "zu groß für Grafik- und Arbeitsspeicher dieses PCs",
    "unknown": "nicht prüfbar, Größe oder Hardware unbekannt",
}
DEEP_LOCAL_TEXT = ("Deep Local (große Modelle schrittweise aus Arbeitsspeicher und SSD laden) ist für Personal 2.x "
                   "geplant und in dieser Version nicht verfügbar. Zu große Modelle laufen hier nicht.")


def kv_reserve_gb(size_gb: float) -> float:
    """60.5: Kontext und KV-Cache brauchen zusätzlich Speicher.
    shortcut: pauschal 3 % der Modellgröße, mindestens 0,5 GB (etwa 4.000 Token Kontext); genau erst mit Deep Local."""
    return max(0.5, 0.03 * size_gb)


def fit(size_gb: float | None, info: dict[str, Any]) -> str:
    """Einschätzung vor dem Start (60.5): gpu, split, cpu, too_big oder unknown. Nie „passt“ ohne bekannte Größe und
    Hardware: eine erkannte Grafikkarte ohne lesbaren Grafikspeicher gilt als unbekannt, nicht als „nur Prozessor“."""
    vram, ram = info.get("vram_gb") or 0, info.get("ram_gb") or 0
    if not size_gb or size_gb <= 0 or not ram or (info.get("gpus") and not vram):
        return "unknown"
    need = size_gb + kv_reserve_gb(size_gb)
    if vram and need <= vram:
        return "gpu"
    if need <= vram + max(0.0, ram - RAM_RESERVE_GB):
        return "split" if vram else "cpu"
    return "too_big"


class RuntimeAdapter:
    """Einheitliche Schnittstelle zu einer lokalen Inferenz-Engine (60.2 Runtime Adapter). Weitere Engines bekommen
    eine eigene Unterklasse; Trinity spricht nur über diese drei Aufrufe mit ihnen."""
    name = ""
    label = ""

    def status(self) -> dict[str, Any]:
        """{"reachable": bool, "version": str | None}"""
        raise NotImplementedError

    def models(self) -> list[dict[str, Any]]:
        """Installierte Modelle: name, size_gb, parameters, quantization, family."""
        raise NotImplementedError

    def loaded(self) -> list[dict[str, Any]]:
        """Gerade geladene Modelle: name, size_gb, vram_gb, gpu_share (0–1)."""
        raise NotImplementedError


class OllamaAdapter(RuntimeAdapter):
    name = "ollama"
    label = "Ollama"

    def __init__(self, base_url: str, session=None):
        self.base_url = base_url.replace("://localhost", "://127.0.0.1").rstrip("/")   # localhost kostet hier 2 s
        self.session = session or requests

    def _get(self, path: str) -> dict | None:
        try:
            r = self.session.get(f"{self.base_url}{path}", timeout=3)
            return r.json() if r.ok else None
        except (requests.RequestException, ValueError) as exc:
            logger.debug("Ollama %s nicht lesbar: %s", path, exc)
            return None

    def status(self) -> dict[str, Any]:
        data = self._get("/api/version")
        return {"reachable": data is not None, "version": (data or {}).get("version")}

    def models(self) -> list[dict[str, Any]]:
        rows = []
        for m in (self._get("/api/tags") or {}).get("models") or []:
            details = m.get("details") or {}
            rows.append({"name": m.get("name") or "", "size_gb": round((m.get("size") or 0) / 2**30, 1),
                         "parameters": details.get("parameter_size") or None,
                         "quantization": details.get("quantization_level") or None,
                         "family": details.get("family") or None})
        return [r for r in rows if r["name"]]

    def loaded(self) -> list[dict[str, Any]]:
        rows = []
        for m in (self._get("/api/ps") or {}).get("models") or []:
            size, vram = m.get("size") or 0, m.get("size_vram") or 0
            rows.append({"name": m.get("name") or "", "size_gb": round(size / 2**30, 1),
                         "vram_gb": round(vram / 2**30, 1), "gpu_share": round(vram / size, 2) if size else None})
        return [r for r in rows if r["name"]]


def snapshot(adapter: RuntimeAdapter, info: dict[str, Any] | None = None) -> dict[str, Any]:
    """Alles für die Anzeige (Models-Panel): Runtime, Ressourcen, Modelle mit Einschätzung, geladene Modelle."""
    status = adapter.status()
    models = adapter.models() if status["reachable"] else []
    info = info if info is not None else hardware.detect([m["name"] for m in models])
    usage = hardware.load()
    rows = []
    for m in models:
        verdict = fit(m["size_gb"], info)
        rows.append({**m, "fit": verdict, "fit_text": FIT_TEXT[verdict]})
    return {"adapter": adapter.name, "label": adapter.label, **status,
            "resources": {"gpus": info.get("gpus") or [], "vram_gb": info.get("vram_gb"), "ram_gb": info.get("ram_gb"),
                          "disk_free_gb": info.get("disk_free_gb"), "vram_used_gb": usage.get("vram_used_gb"),
                          "ram_used_gb": usage.get("ram_used_gb")},
            "models": rows, "loaded": adapter.loaded() if status["reachable"] else [],
            "deep_local": {"available": False, "text": DEEP_LOCAL_TEXT}}
