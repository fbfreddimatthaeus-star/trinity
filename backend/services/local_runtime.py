"""Trinity Deep Local Runtime (Zieldatei 60, Nutzer-Aufträge 2026-11-25).

Stufe Personal 1.0 (60.4): eine einheitliche Runtime-Schnittstelle, grundlegende Modellverwaltung und die Erkennung
und Anzeige der vorhandenen Ressourcen. Es gibt genau einen Adapter, Ollama (Stack).

Deep Local als Prototyp für Personal 2.x (zweiter Auftrag 2026-11-25, Standard AUS über `deep_local.enabled`): der
Speicherplaner `plan()` (60.2 Memory Manager) verteilt ein großes Modell schichtweise auf Grafikspeicher,
Arbeitsspeicher und SSD und schätzt vorher Tempo und Grenzen (60.5). Ausgeführt wird über Ollama selbst: `num_gpu`
legt fest, wie viele Schichten im Grafikspeicher liegen, `use_mmap` lässt den Rest aus der Modelldatei einblenden.
Was nicht in den Arbeitsspeicher passt, lädt das Betriebssystem bei jedem Token von der SSD nach (Layer-Streaming und
Cache über den Seiten-Cache, so weit die Engine das kann). Eine eigene Engine, eigenes Prefetching und weitere Adapter
sind nicht gebaut. Gestartet wird nur auf Befehl über den FuguCoordinator (Modus `deep_local`).

Die Runtime ist kein Agent (60.3): sie liest nur, was Ollama auf diesem PC meldet, und schickt nichts nach außen.
Ohne Ollama oder ohne erkannte Hardware kein Absturz (Regel 10), dann „nicht prüfbar“.
"""
from __future__ import annotations

import logging
from typing import Any

import requests

from backend.services import hardware
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.local_runtime")

RAM_RESERVE_GB = 4.0   # bleibt für Windows, Trinity und das HUD frei, bevor ein Modell in den Arbeitsspeicher ausweicht
VRAM_RESERVE_GB = 1.0  # Rechenpuffer der Engine und Bildschirm, bleibt im Grafikspeicher frei
# shortcut: grobe Lesegeschwindigkeiten (GB/s) für die Tempo-Schätzung, nicht gemessen; genauer erst mit einer
# Messung je PC. Je Token wird jedes Gewicht einmal gelesen, darum Zeit je Token ≈ Summe (Teil / Geschwindigkeit).
VRAM_READ_GBPS = 400.0
RAM_READ_GBPS = 30.0
DEEP_DEFAULTS = {"enabled": False, "model": "", "num_ctx": 4096, "timeout_minutes": 60, "ssd_read_gbps": 1.5}
RUNNABLE = ("gpu", "offload", "stream")

FIT_TEXT = {
    "gpu": "passt in den Grafikspeicher",
    "split": "passt nur teilweise in den Grafikspeicher, der Rest läuft auf dem Prozessor: deutlich langsamer",
    "cpu": "keine Grafikkarte erkannt, läuft nur auf dem Prozessor: langsam",
    "too_big": "zu groß für Grafik- und Arbeitsspeicher dieses PCs",
    "unknown": "nicht prüfbar, Größe oder Hardware unbekannt",
}
DEEP_OFF_TEXT = ("Deep Local ist aus (deep_local.enabled). Prototyp: ein großes Modell liegt dann teils im "
                 "Grafikspeicher, teils im Arbeitsspeicher, der Rest wird von der SSD nachgeladen. Das ist deutlich "
                 "langsamer als ein Modell ganz im Grafikspeicher.")
DEEP_NO_MODEL_TEXT = "Deep Local ist an, aber kein Modell eingetragen (deep_local.model)."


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

    def show(self, model: str) -> dict[str, Any] | None:
        """Aufbau eines Modells für den Speicherplaner: architecture, layers, kv_bytes_per_token, text (kann es Text
        erzeugen). None, wenn nicht lesbar."""
        raise NotImplementedError

    def deep_options(self, plan: dict[str, Any], num_ctx: int) -> dict[str, Any]:
        """Lade-Optionen der Engine für einen Deep-Local-Plan."""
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

    def show(self, model: str) -> dict[str, Any] | None:
        try:
            r = self.session.post(f"{self.base_url}/api/show", json={"model": model}, timeout=10)
            data = r.json() if r.ok else None
        except (requests.RequestException, ValueError) as exc:
            logger.debug("Ollama /api/show %s nicht lesbar: %s", model, exc)
            return None
        if not isinstance(data, dict):
            return None
        mi = data.get("model_info") or {}
        arch = mi.get("general.architecture") or ""

        def num(key):
            value = mi.get(f"{arch}.{key}")
            return value if isinstance(value, (int, float)) and value > 0 else None

        layers, heads, kv_heads = num("block_count"), num("attention.head_count"), num("attention.head_count_kv")
        head_dim = (num("embedding_length") or 0) / heads if heads else 0
        k_len, v_len = num("attention.key_length") or head_dim, num("attention.value_length") or head_dim
        # KV-Cache je Token: Schichten × KV-Köpfe × (Schlüssel + Wert) × 2 Byte (f16)
        kv = int(layers * (kv_heads or heads) * (k_len + v_len) * 2) if layers and heads and k_len else None
        caps = data.get("capabilities")
        return {"architecture": arch or None, "layers": layers, "kv_bytes_per_token": kv,
                "text": "completion" in caps if isinstance(caps, list) else None}

    def deep_options(self, plan: dict[str, Any], num_ctx: int) -> dict[str, Any]:
        # num_gpu: Schichten im Grafikspeicher (Rest auf dem Prozessor); use_mmap: Gewichte aus der Datei einblenden,
        # damit das Betriebssystem nicht gehaltene Teile von der SSD nachladen kann
        options = {"use_mmap": True, "num_ctx": num_ctx}
        if plan.get("num_gpu") is not None:
            options["num_gpu"] = plan["num_gpu"]
        return options


def deep_settings(settings: dict) -> dict[str, Any]:
    out = dict(DEEP_DEFAULTS)
    for key, default in DEEP_DEFAULTS.items():
        value = cfg_get(settings, f"deep_local.{key}", default)
        try:
            out[key] = type(default)(value) if value is not None else default
        except (TypeError, ValueError):
            out[key] = default
    out["model"] = out["model"].strip()
    out["num_ctx"] = max(512, out["num_ctx"])
    return out


def _swap_free_gb() -> float | None:
    """Freie Auslagerungsdatei. Ollama lädt nur, was in freien Arbeitsspeicher plus Auslagerungsdatei passt."""
    try:
        import psutil

        return psutil.swap_memory().free / 2**30
    except Exception as exc:  # noqa: BLE001 — Regel 10: ohne psutil „unbekannt“, nie eine Annahme
        logger.debug("Auslagerungsdatei nicht lesbar: %s", exc)
        return None


def _de(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def _speed_text(seconds_per_token: float) -> str:
    if seconds_per_token <= 0:
        return ""
    tps = 1 / seconds_per_token
    if tps >= 1:
        return f"geschätzt etwa {_de(tps)} Token/s"
    return f"geschätzt etwa {_de(seconds_per_token)} s je Token"


def plan(size_gb: float | None, model_info: dict[str, Any] | None, info: dict[str, Any], usage: dict[str, Any],
         num_ctx: int = 4096, ssd_read_gbps: float = 1.5, swap_free_gb: float | None = None) -> dict[str, Any]:
    """Speicherplaner (60.2 Memory Manager, 60.5): verteilt ein Modell schichtweise auf Grafikspeicher, Arbeitsspeicher
    und SSD, bevor es geladen wird. Was schon belegt ist (das Alltagsmodell, andere Programme), bleibt belegt: die
    Sprachsteuerung behält ihren Platz (60.3 Nutzerprioritäten).

    mode: gpu (alles im Grafikspeicher), offload (Rest im Arbeitsspeicher), stream (Teile kommen bei jedem Token von
    der SSD), too_big, unsupported (kein Textmodell) oder unknown. Nie lauffähig ohne bekannte Größe, Schichtzahl
    und Hardware."""
    model_info = model_info or {}
    layers = model_info.get("layers")
    vram, ram = info.get("vram_gb") or 0, info.get("ram_gb") or 0
    if model_info.get("text") is False:
        return {"mode": "unsupported", "text": "kein Textmodell: Ollama meldet für dieses Modell keine Textgenerierung"}
    if not size_gb or size_gb <= 0 or not layers or not ram or (info.get("gpus") and not vram) \
            or usage.get("ram_used_gb") is None or (vram and usage.get("vram_used_gb") is None):
        return {"mode": "unknown", "text": "nicht prüfbar: Modellaufbau, Größe oder Speicherbelegung unbekannt"}
    kv_total = (model_info.get("kv_bytes_per_token") or 0) * num_ctx / 2**30 or kv_reserve_gb(size_gb)
    per_layer, kv_layer = size_gb / (layers + 1), kv_total / layers    # +1: Ein- und Ausgabeschicht
    vram_free = max(0.0, vram - (usage.get("vram_used_gb") or 0) - VRAM_RESERVE_GB) if vram else 0.0
    ram_free = max(0.0, ram - usage["ram_used_gb"] - RAM_RESERVE_GB)
    base = {"layers": layers, "kv_gb": round(kv_total, 2), "vram_free_gb": round(vram_free, 1),
            "ram_free_gb": round(ram_free, 1)}
    if vram_free and size_gb + kv_total <= vram_free:
        seconds = size_gb / VRAM_READ_GBPS
        return {**base, "mode": "gpu", "num_gpu": None, "gpu_gb": round(size_gb, 1), "ram_gb": 0.0, "ssd_gb": 0.0,
                "seconds_per_token": round(seconds, 3),
                "text": f"passt ganz in den Grafikspeicher, {_speed_text(seconds)}"}
    gpu_layers = min(layers, int(vram_free / (per_layer + kv_layer))) if vram_free else 0
    gpu_gb = gpu_layers * per_layer
    cpu_weights, cpu_kv = size_gb - gpu_gb, kv_layer * (layers - gpu_layers)
    swap = _swap_free_gb() if swap_free_gb is None else swap_free_gb
    if cpu_kv > ram_free or (cpu_weights + cpu_kv > ram_free and swap is None):
        return {**base, "mode": "too_big" if swap is not None or cpu_kv > ram_free else "unknown",
                "text": (f"zu groß: {_de(cpu_weights + cpu_kv)} GB müssten in den Arbeitsspeicher, frei sind "
                         f"{_de(ram_free)} GB" if swap is not None or cpu_kv > ram_free
                         else "nicht prüfbar: freie Auslagerungsdatei unbekannt")}
    ram_gb = min(cpu_weights, ram_free - cpu_kv)
    ssd_gb = max(0.0, cpu_weights - ram_gb)
    if ssd_gb > (swap or 0):
        return {**base, "mode": "too_big",
                "text": (f"zu groß für diesen PC: braucht {_de(size_gb + kv_total)} GB, frei sind {_de(vram_free)} GB "
                         f"Grafikspeicher, {_de(ram_free)} GB Arbeitsspeicher und {_de(swap or 0)} GB "
                         "Auslagerungsdatei")}
    seconds = gpu_gb / VRAM_READ_GBPS + ram_gb / RAM_READ_GBPS + ssd_gb / max(0.1, ssd_read_gbps)
    split = f"{gpu_layers} von {layers} Schichten im Grafikspeicher ({_de(gpu_gb)} GB), {_de(ram_gb)} GB im Arbeitsspeicher"
    if ssd_gb:
        text = (f"{split}, {_de(ssd_gb)} GB werden bei jedem Token von der SSD nachgeladen; {_speed_text(seconds)}. "
                "Sehr langsam: eine Antwort kann Minuten bis Stunden dauern")
    else:
        text = f"{split}; {_speed_text(seconds)}. Deutlich langsamer als ein Modell ganz im Grafikspeicher"
    return {**base, "mode": "stream" if ssd_gb else "offload", "num_gpu": gpu_layers, "gpu_gb": round(gpu_gb, 1),
            "ram_gb": round(ram_gb, 1), "ssd_gb": round(ssd_gb, 1), "seconds_per_token": round(seconds, 3),
            "text": text}


def deep_plan(adapter: RuntimeAdapter, deep: dict[str, Any], info: dict[str, Any] | None = None,
              models: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Plan für das eingetragene Deep-Local-Modell, mit Lade-Optionen, wenn es laufen kann. Liest nur."""
    model = deep["model"]
    if models is None:
        models = adapter.models() if adapter.status()["reachable"] else None
    if models is None:
        return {"model": model, "mode": "unknown", "text": f"nicht prüfbar: {adapter.label} ist nicht erreichbar"}
    row = next((m for m in models if m["name"] == model or m["name"] == f"{model}:latest"), None)
    if row is None:
        return {"model": model, "mode": "missing", "text": f"{model} ist nicht installiert"}
    info = info if info is not None else hardware.detect([m["name"] for m in models])
    result = {"model": row["name"], **plan(row["size_gb"], adapter.show(row["name"]), info, hardware.load(),
                                           deep["num_ctx"], deep["ssd_read_gbps"])}
    if result["mode"] in RUNNABLE:
        result["options"] = adapter.deep_options(result, deep["num_ctx"])
    return result


def deep_status(adapter: RuntimeAdapter, deep: dict[str, Any] | None, info: dict[str, Any] | None = None,
                models: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Deep-Local-Block für die Anzeige: an/aus, Modell, Plan mit Grenzen (60.5). Ohne Plan kein „kompatibel“."""
    deep = deep or dict(DEEP_DEFAULTS)
    out = {"available": True, "prototype": True, "enabled": bool(deep["enabled"]), "model": deep["model"],
           "plan": None}
    if not deep["enabled"]:
        return {**out, "text": DEEP_OFF_TEXT}
    if not deep["model"]:
        return {**out, "text": DEEP_NO_MODEL_TEXT}
    result = deep_plan(adapter, deep, info, models)
    out["plan"] = {k: v for k, v in result.items() if k != "options"}
    return {**out, "text": f"Deep Local mit {result['model']}: {result['text']}."}


def snapshot(adapter: RuntimeAdapter, info: dict[str, Any] | None = None,
             deep: dict[str, Any] | None = None) -> dict[str, Any]:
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
            "deep_local": deep_status(adapter, deep, info, models if status["reachable"] else None)}
