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


def test_snapshot_rates_each_model_and_marks_deep_local_unavailable(monkeypatch):
    monkeypatch.setattr(local_runtime.hardware, "load", lambda: {"vram_used_gb": 4.2, "ram_used_gb": 9.1})
    snap = snapshot(OllamaAdapter("http://127.0.0.1:11434", session=FakeSession(OLLAMA)), info=PC)
    assert snap["adapter"] == "ollama" and snap["reachable"] is True
    assert [(m["name"], m["fit"]) for m in snap["models"]] == [("klein:7b", "gpu"), ("riesig:70b", "too_big")]
    assert snap["models"][1]["fit_text"] == local_runtime.FIT_TEXT["too_big"]
    assert snap["resources"] == {"gpus": [{"name": "Testkarte", "vram_gb": 16}], "vram_gb": 16, "ram_gb": 16, "disk_free_gb": 100,
                                 "vram_used_gb": 4.2, "ram_used_gb": 9.1}
    assert snap["loaded"][0]["name"] == "klein:7b"
    assert snap["deep_local"]["available"] is False and "nicht verfügbar" in snap["deep_local"]["text"]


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

    def fake_snapshot(adapter):
        calls.append(adapter.base_url)
        return {"adapter": adapter.name, "reachable": True, "models": []}

    monkeypatch.setattr(local_runtime, "snapshot", fake_snapshot)
    core = make_core(local_llm={"enabled": False, "base_url": "http://localhost:11500"})
    replies = ask(core, {"type": "runtime_get"})
    assert replies == [{"type": "runtime_info", "enabled": True, "adapter": "ollama", "reachable": True, "models": []}]
    assert calls == ["http://127.0.0.1:11500"]


def test_ws_runtime_get_switched_off(monkeypatch):
    monkeypatch.setattr(local_runtime, "snapshot", lambda adapter: (_ for _ in ()).throw(AssertionError("nicht lesen")))
    replies = ask(make_core(local_runtime={"enabled": False}), {"type": "runtime_get"})
    assert replies == [{"type": "runtime_info", "enabled": False}]
