"""Zieldatei 60.4, Stufe Personal 1.0 (2026-11-25): einheitliche Runtime-Schnittstelle, Modellverwaltung lesend,
Ressourcen erkennen und anzeigen. Ohne Ollama oder ohne erkannte Hardware kein Absturz (Regel 10)."""
from __future__ import annotations

import requests

from backend.services import local_runtime
from backend.services.local_runtime import OllamaAdapter, fit, kv_reserve_gb, snapshot
from backend.tests.test_main_panels import ask, make_core

PC = {"gpus": [{"name": "Testkarte", "vram_gb": 16}], "vram_gb": 16, "ram_gb": 16, "disk_free_gb": 100}
GB = 2**30


class FakeResponse:
    def __init__(self, data, ok=True):
        self.data, self.ok = data, ok

    def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


class FakeSession:
    def __init__(self, routes):
        self.routes, self.urls = routes, []

    def get(self, url, timeout):
        assert timeout <= 3
        self.urls.append(url)
        for path, value in self.routes.items():
            if url.endswith(path):
                if isinstance(value, BaseException) and not isinstance(value, ValueError):
                    raise value
                return value if isinstance(value, FakeResponse) else FakeResponse(value)
        raise requests.ConnectionError("kein Ollama")

    def post(self, url, json, timeout):
        assert timeout <= 10
        self.urls.append(url)
        value = self.routes.get(f"{url.rsplit('/api/', 1)[-1]}:{json['model']}")
        if value is None:
            raise requests.ConnectionError("kein Ollama")
        return value if isinstance(value, FakeResponse) else FakeResponse(value)


OLLAMA = {
    "/api/version": {"version": "0.12.3"},
    "/api/tags": {"models": [
        {"name": "klein:7b", "size": int(4.4 * GB), "details": {"parameter_size": "7.6B", "quantization_level": "Q4_K_M", "family": "x"}},
        {"name": "riesig:70b", "size": 40 * GB, "details": {}},
        {"name": "", "size": GB},   # ohne Namen nicht anzeigen
    ]},
    "/api/ps": {"models": [{"name": "klein:7b", "size": 5 * GB, "size_vram": 4 * GB}, {"name": "kaputt:1b", "size": 0}]},
}


def test_fit_gpu_split_cpu_too_big():
    assert fit(4.4, PC) == "gpu"
    assert fit(15.6, PC) == "split"          # 15,6 + 0,5 KV passt nicht mehr ganz in 16 GB
    assert fit(27.0, PC) == "split"          # 16 VRAM + 12 RAM (4 GB Reserve)
    assert fit(28.0, PC) == "too_big"
    assert fit(4.4, {"gpus": [], "vram_gb": 0, "ram_gb": 16}) == "cpu"
    assert fit(13.0, {"gpus": [], "vram_gb": 0, "ram_gb": 16}) == "too_big"


def test_fit_never_claims_fit_without_size_or_hardware():
    assert fit(None, PC) == "unknown"
    assert fit(0, PC) == "unknown"
    assert fit(4.4, {"gpus": [], "vram_gb": 0, "ram_gb": 0}) == "unknown"
    # Grafikkarte erkannt, Grafikspeicher nicht lesbar: unbekannt, nicht „nur Prozessor“
    assert fit(4.4, {"gpus": [{"name": "Karte", "vram_gb": None}], "vram_gb": None, "ram_gb": 16}) == "unknown"
    assert fit(4.4, {}) == "unknown"


def test_kv_reserve_has_floor():
    assert kv_reserve_gb(1) == 0.5
    assert kv_reserve_gb(100) == 3.0


def test_ollama_adapter_reads_version_models_and_loaded():
    session = FakeSession(OLLAMA)
    a = OllamaAdapter("http://localhost:11434/", session=session)
    assert a.base_url == "http://127.0.0.1:11434"
    assert a.status() == {"reachable": True, "version": "0.12.3"}
    assert a.models() == [
        {"name": "klein:7b", "size_gb": 4.4, "parameters": "7.6B", "quantization": "Q4_K_M", "family": "x"},
        {"name": "riesig:70b", "size_gb": 40.0, "parameters": None, "quantization": None, "family": None},
    ]
    assert a.loaded() == [
        {"name": "klein:7b", "size_gb": 5.0, "vram_gb": 4.0, "gpu_share": 0.8},
        {"name": "kaputt:1b", "size_gb": 0.0, "vram_gb": 0.0, "gpu_share": None},
    ]
    assert all(u.startswith("http://127.0.0.1:11434/api/") for u in session.urls)


def test_ollama_adapter_unreachable_or_broken_answers_do_not_crash():
    down = OllamaAdapter("http://127.0.0.1:11434", session=FakeSession({}))
    assert down.status() == {"reachable": False, "version": None}
    assert down.models() == [] and down.loaded() == []
    broken = OllamaAdapter("http://127.0.0.1:11434", session=FakeSession({
        "/api/version": FakeResponse(ValueError("kein JSON")), "/api/tags": FakeResponse({}, ok=False), "/api/ps": {"models": None}}))
    assert broken.status()["reachable"] is False
    assert broken.models() == [] and broken.loaded() == []


def test_snapshot_rates_each_model_and_shows_deep_local_off(monkeypatch):
    monkeypatch.setattr(local_runtime.hardware, "load", lambda: {"vram_used_gb": 4.2, "ram_used_gb": 9.1})
    snap = snapshot(OllamaAdapter("http://127.0.0.1:11434", session=FakeSession(OLLAMA)), info=PC)
    assert snap["adapter"] == "ollama" and snap["reachable"] is True
    assert [(m["name"], m["fit"]) for m in snap["models"]] == [("klein:7b", "gpu"), ("riesig:70b", "too_big")]
    assert snap["models"][1]["fit_text"] == local_runtime.FIT_TEXT["too_big"]
    assert snap["resources"] == {"gpus": [{"name": "Testkarte", "vram_gb": 16}], "vram_gb": 16, "ram_gb": 16, "disk_free_gb": 100,
                                 "vram_used_gb": 4.2, "ram_used_gb": 9.1}
    assert snap["loaded"][0]["name"] == "klein:7b"
    assert snap["deep_local"] == {"available": True, "prototype": True, "enabled": False, "model": "", "plan": None,
                                  "text": local_runtime.DEEP_OFF_TEXT}


def test_snapshot_without_ollama_detects_hardware_and_stays_empty(monkeypatch):
    seen = {}

    def detect(installed):
        seen["installed"] = installed
        return {}

    monkeypatch.setattr(local_runtime.hardware, "detect", detect)
    monkeypatch.setattr(local_runtime.hardware, "load", lambda: {})
    snap = snapshot(OllamaAdapter("http://127.0.0.1:11434", session=FakeSession({})))
    assert seen["installed"] == []
    assert snap["reachable"] is False and snap["models"] == [] and snap["loaded"] == []
    assert snap["resources"]["gpus"] == [] and snap["resources"]["vram_used_gb"] is None


def test_ws_runtime_get_uses_configured_ollama_url(monkeypatch):
    calls = []

    def fake_snapshot(adapter, deep=None):
        calls.append((adapter.base_url, deep["enabled"], deep["model"]))
        return {"adapter": adapter.name, "reachable": True, "models": []}

    monkeypatch.setattr(local_runtime, "snapshot", fake_snapshot)
    core = make_core(local_llm={"enabled": False, "base_url": "http://localhost:11500"},
                     deep_local={"enabled": True, "model": " gross:32b "})
    replies = ask(core, {"type": "runtime_get"})
    assert replies == [{"type": "runtime_info", "enabled": True, "adapter": "ollama", "reachable": True, "models": []}]
    assert calls == [("http://127.0.0.1:11500", True, "gross:32b")]


def test_ws_runtime_get_switched_off(monkeypatch):
    monkeypatch.setattr(local_runtime, "snapshot", lambda adapter, **kw: (_ for _ in ()).throw(AssertionError("nicht lesen")))
    replies = ask(make_core(local_runtime={"enabled": False}), {"type": "runtime_get"})
    assert replies == [{"type": "runtime_info", "enabled": False}]


# --- Deep Local (Zieldatei 60, Prototyp 2.x, 2026-11-25) ------------------------------------------------------------
GROSS = {"architecture": "x", "layers": 64, "kv_bytes_per_token": 256 * 1024, "text": True}   # 1 GB KV bei 4096
KLEIN = {"architecture": "x", "layers": 28, "kv_bytes_per_token": 57344, "text": True}
USAGE = {"vram_used_gb": 4.0, "ram_used_gb": 6.0}      # Alltagsmodell im Grafikspeicher bleibt geladen


def test_ollama_adapter_show_reads_layers_kv_and_text_capability():
    a = OllamaAdapter("http://127.0.0.1:11434", session=FakeSession({
        "show:a:14b": {"capabilities": ["completion", "tools"], "model_info": {
            "general.architecture": "x", "x.block_count": 40, "x.attention.head_count": 40,
            "x.attention.head_count_kv": 8, "x.attention.key_length": 128, "x.attention.value_length": 128,
            "x.embedding_length": 5120}},
        # ohne key_length: Kopfgröße = embedding_length / head_count (3584 / 28 = 128)
        "show:b:7b": {"capabilities": ["completion"], "model_info": {
            "general.architecture": "y", "y.block_count": 28, "y.attention.head_count": 28,
            "y.attention.head_count_kv": 4, "y.embedding_length": 3584}},
        "show:emb": {"capabilities": ["embedding"], "model_info": {"general.architecture": "z"}},
        "show:kaputt": FakeResponse(ValueError("kein JSON")),
    }))
    assert a.show("a:14b") == {"architecture": "x", "layers": 40, "kv_bytes_per_token": 163840, "text": True}
    assert a.show("b:7b") == {"architecture": "y", "layers": 28, "kv_bytes_per_token": 57344, "text": True}
    assert a.show("emb") == {"architecture": "z", "layers": None, "kv_bytes_per_token": None, "text": False}
    assert a.show("kaputt") is None and a.show("fehlt") is None


def test_plan_keeps_everyday_model_and_splits_by_layers():
    gpu = local_runtime.plan(4.4, KLEIN, PC, USAGE, swap_free_gb=0)
    assert gpu["mode"] == "gpu" and gpu["num_gpu"] is None and gpu["ssd_gb"] == 0.0
    assert "passt ganz in den Grafikspeicher" in gpu["text"] and "geschätzt" in gpu["text"]
    offload = local_runtime.plan(19.0, GROSS, PC, {**USAGE, "ram_used_gb": 2.0}, swap_free_gb=0)
    # 11 GB frei im Grafikspeicher (16 - 4 belegt - 1 Reserve), je Schicht 19/65 GB + 1/64 GB KV -> 35 Schichten
    assert offload["mode"] == "offload" and offload["num_gpu"] == 35 and offload["vram_free_gb"] == 11.0
    assert (offload["gpu_gb"], offload["ram_gb"], offload["ssd_gb"]) == (10.2, 8.8, 0.0)
    assert offload["text"].startswith("35 von 64 Schichten im Grafikspeicher (10,2 GB), 8,8 GB im Arbeitsspeicher")
    assert "geschätzt etwa 3,1 Token/s" in offload["text"] and "Deutlich langsamer" in offload["text"]
    stream = local_runtime.plan(19.0, GROSS, PC, USAGE, swap_free_gb=20)
    assert stream["mode"] == "stream" and stream["num_gpu"] == 35 and stream["ssd_gb"] == 3.2
    assert "3,2 GB werden bei jedem Token von der SSD nachgeladen" in stream["text"]
    assert "2,4 s je Token" in stream["text"] and "Sehr langsam" in stream["text"]


def test_plan_never_claims_runnable_without_room_or_facts(monkeypatch):
    assert local_runtime.plan(19.0, GROSS, PC, USAGE, swap_free_gb=1.0)["mode"] == "too_big"     # SSD-Rest > Auslagerung
    assert local_runtime.plan(19.0, GROSS, PC, {**USAGE, "ram_used_gb": 11.9}, swap_free_gb=99)["mode"] == "too_big"
    monkeypatch.setattr(local_runtime, "_swap_free_gb", lambda: None)
    assert local_runtime.plan(19.0, GROSS, PC, USAGE)["mode"] == "unknown"       # Auslagerungsdatei unbekannt
    assert local_runtime.plan(None, GROSS, PC, USAGE)["mode"] == "unknown"
    assert local_runtime.plan(19.0, {"layers": None}, PC, USAGE)["mode"] == "unknown"
    assert local_runtime.plan(19.0, None, PC, USAGE)["mode"] == "unknown"
    assert local_runtime.plan(19.0, GROSS, PC, {"ram_used_gb": 6.0})["mode"] == "unknown"   # Grafikspeicher-Belegung fehlt
    assert local_runtime.plan(19.0, GROSS, {"gpus": [{"name": "Karte", "vram_gb": None}], "vram_gb": None, "ram_gb": 16},
                              USAGE)["mode"] == "unknown"
    assert local_runtime.plan(1.0, {**KLEIN, "text": False}, PC, USAGE)["mode"] == "unsupported"
    cpu = local_runtime.plan(19.0, GROSS, {"gpus": [], "vram_gb": 0, "ram_gb": 32}, {"ram_used_gb": 4.0}, swap_free_gb=0)
    assert cpu["mode"] == "offload" and cpu["num_gpu"] == 0 and cpu["gpu_gb"] == 0.0


def test_deep_settings_defaults_and_bad_values():
    assert local_runtime.deep_settings({}) == local_runtime.DEEP_DEFAULTS
    d = local_runtime.deep_settings({"deep_local": {"enabled": True, "model": " g:32b ", "num_ctx": 10, "timeout_minutes": "x"}})
    assert d["enabled"] is True and d["model"] == "g:32b" and d["num_ctx"] == 512 and d["timeout_minutes"] == 60


def test_deep_plan_and_status(monkeypatch):
    monkeypatch.setattr(local_runtime.hardware, "load", lambda: USAGE)
    monkeypatch.setattr(local_runtime, "_swap_free_gb", lambda: 20.0)
    routes = {**OLLAMA, "/api/tags": {"models": [{"name": "gross:latest", "size": 19 * GB, "details": {}}]},
              "show:gross:latest": {"capabilities": ["completion"], "model_info": {
                  "general.architecture": "x", "x.block_count": 64, "x.attention.head_count": 64,
                  "x.attention.head_count_kv": 8, "x.attention.key_length": 128, "x.attention.value_length": 128}}}
    a = OllamaAdapter("http://127.0.0.1:11434", session=FakeSession(routes))
    deep = local_runtime.deep_settings({"deep_local": {"enabled": True, "model": "gross"}})
    result = local_runtime.deep_plan(a, deep, info=PC)
    assert result["model"] == "gross:latest" and result["mode"] == "stream" and result["num_gpu"] == 35
    assert result["options"] == {"use_mmap": True, "num_ctx": 4096, "num_gpu": 35}
    missing = local_runtime.deep_plan(a, {**deep, "model": "fehlt:70b"}, info=PC)
    assert missing == {"model": "fehlt:70b", "mode": "missing", "text": "fehlt:70b ist nicht installiert"}
    down = local_runtime.deep_plan(OllamaAdapter("http://127.0.0.1:11434", session=FakeSession({})), deep, info=PC)
    assert down["mode"] == "unknown" and "options" not in down
    status = local_runtime.deep_status(a, deep, info=PC)
    assert status["enabled"] is True and status["plan"]["mode"] == "stream" and "options" not in status["plan"]
    assert status["text"].startswith("Deep Local mit gross:latest: 35 von 64 Schichten")
    assert local_runtime.deep_status(a, {**deep, "model": ""})["text"] == local_runtime.DEEP_NO_MODEL_TEXT
