"""Hardware-Erkennung und Modell-Empfehlung (Zieldatei 7.1 Kriterium 6). Kein Netz, kein Download, kein Modell."""
from __future__ import annotations

import json
import sys

import pytest

from backend.services import hardware
from backend.tests.test_main_panels import ask, make_core


@pytest.mark.parametrize("vram, ram, mode, models", [
    (16, 16, "local", ["qwen2.5:7b", "llama3.1:8b"]),
    (8, 16, "local", ["qwen2.5:7b"]),
    (2, 16, "mixed", ["qwen2.5:3b"]),
    (None, 8, "mixed", ["qwen2.5:3b"]),
    (None, 4, "mixed", []),   # Anhang D.2: ohne lokales Modell Gemischt empfehlen, nie Cloudbasiert
])
def test_recommendation_follows_graphics_and_main_memory(vram, ram, mode, models):
    rec = hardware.recommend({"vram_gb": vram, "ram_gb": ram, "installed": ["qwen2.5:7b"]})
    assert rec["mode"] == mode and [m["name"] for m in rec["models"]] == models
    assert all(m["installed"] == (m["name"] == "qwen2.5:7b") for m in rec["models"])
    assert rec["text"]


@pytest.mark.skipif(sys.platform != "win32", reason="nur unter Windows")
def test_detect_reads_real_gpu_and_ram_without_failing():
    info = hardware.detect(["qwen2.5:7b"])
    assert info["ram_gb"] and info["ram_gb"] > 1
    assert isinstance(info["gpus"], list) and info["installed"] == ["qwen2.5:7b"]


class _Response:
    def __init__(self, lines, status=200):
        self.lines, self.status_code = lines, status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_lines(self):
        return iter(self.lines)


class _Session:
    def __init__(self, response):
        self.response, self.calls = response, []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def test_pull_streams_progress_and_reports_success():
    lines = [json.dumps(e).encode() for e in (
        {"status": "pulling manifest"}, {"status": "downloading", "total": 100, "completed": 50},
        {"status": "downloading", "total": 100, "completed": 100}, {"status": "success"})]
    session, seen = _Session(_Response(lines)), []
    ok, message = hardware.pull_model("http://localhost:11434", "qwen2.5:3b", lambda f, s: seen.append(f),
                                      session=session)
    assert ok and message == "success" and seen == [0.5, 1.0]
    assert session.calls[0][0] == "http://127.0.0.1:11434/api/pull"           # localhost kostet hier 2 s
    assert session.calls[0][1]["json"] == {"model": "qwen2.5:3b", "stream": True}


def test_pull_refuses_other_models_and_reports_ollama_errors():
    assert hardware.pull_model("http://x", "llama3.1:405b", session=_Session(None)) == (
        False, "llama3.1:405b ist kein empfohlenes Modell")
    error = _Session(_Response([json.dumps({"error": "pull model manifest: file does not exist"}).encode()]))
    ok, message = hardware.pull_model("http://x", "qwen2.5:3b", session=error)
    assert not ok and "does not exist" in message


def test_only_one_download_at_a_time():
    assert hardware._pull_lock.acquire(blocking=False)
    try:
        assert hardware.pull_once("http://x", "qwen2.5:3b", session=_Session(None)) == (
            False, "Es läuft schon ein Download")
    finally:
        hardware._pull_lock.release()


def test_ws_hardware_info_and_pull_refusal():
    core = make_core()
    core.health["models"] = ["qwen2.5:7b"]
    info = ask(core, {"type": "hardware_get"})[0]
    assert info["type"] == "hardware_info" and "recommendation" in info and info["installed"] == ["qwen2.5:7b"]
    refused = ask(core, {"type": "model_pull", "model": "irgendwas:70b"})[0]
    assert refused == {"type": "model_pull_done", "model": "irgendwas:70b", "ok": False,
                       "message": "Dieses Modell lädt das Setup nicht."}


def test_small_model_can_be_switched_to_the_apache_licensed_alternative(monkeypatch):
    """1.0 Schritt 4: qwen2.5:3b ist nur nicht kommerziell lizenziert. hardware.small_model schaltet die
    Empfehlung auf die Instruct-Variante von qwen3:4b (Apache-2.0); Standard und unbekannte Werte bleiben beim
    bisherigen Modell."""
    small = "qwen3:4b-instruct-2507-q4_K_M"
    weak = {"vram_gb": None, "ram_gb": 8}
    assert [m["name"] for m in hardware.recommend(weak, small)["models"]] == [small]
    assert [m["name"] for m in hardware.recommend(weak, "llama3.1:405b")["models"]] == ["qwen2.5:3b"]
    assert "Apache-2.0" in hardware.RECOMMENDABLE[small][1]
    monkeypatch.setattr(hardware, "detect", lambda installed: {**weak, "installed": installed})
    core = make_core()
    core.settings["hardware"] = {"small_model": small}
    rec = ask(core, {"type": "hardware_get"})[0]["recommendation"]
    assert [m["name"] for m in rec["models"]] == [small]


def test_vision_model_can_be_pulled_and_is_used_locally_right_away(monkeypatch):
    """Vorschlag 3 der Bestandsaufnahme (2026-11-11): das Models-Panel lädt llava:13b; danach analysiert Trinity
    sofort wieder lokal zuerst (ohne Neustart), statt beim gemerkten „fehlt“ zu bleiben und Bilder an Gemini zu geben.
    Das Setup empfiehlt das Bildmodell nie von sich aus."""
    import threading

    assert "llava:13b" in hardware.RECOMMENDABLE
    for vram, ram in ((16, 16), (8, 16), (0, 16), (0, 4)):
        names = [m["name"] for m in hardware.recommend({"vram_gb": vram, "ram_gb": ram})["models"]]
        assert "llava:13b" not in names
    done = threading.Event()
    monkeypatch.setattr(hardware, "pull_once", lambda base_url, model, progress: (progress(0.5, "pulling"), done.set(),
                                                                                     (True, "success"))[-1])
    core = make_core(vision={"enabled": True, "model": "llava:13b"})
    core.health["models"] = ["qwen2.5:7b"]
    core.vision._local_missing = True
    vision = ask(core, {"type": "providers_get"})[0]["local"]["vision"]
    assert vision == {"model": "llava:13b", "enabled": True, "installed": False, "size_gb": 8.0,
                      "recommended": {"model": "qwen3-vl:8b", "enabled": True, "installed": False, "size_gb": 6.2}}
    assert ask(core, {"type": "model_pull", "model": "llava:13b"})[0] == {"type": "model_pull_started", "model": "llava:13b"}
    assert done.wait(5)
    for thread in threading.enumerate():
        if thread.name == "task-model-pull":
            thread.join(5)
    sent = [c.args[0] for c in core.broadcast.call_args_list]
    assert {"type": "model_pull_progress", "model": "llava:13b", "fraction": 0.5, "status": "pulling"} in sent
    assert {"type": "model_pull_done", "model": "llava:13b", "ok": True, "message": "llava:13b ist geladen."} in sent
    assert core.vision._local_missing is False
    assert ask(core, {"type": "providers_get"})[0]["local"]["vision"]["installed"] is True


def test_ws_ollama_install_reports_progress_and_result(monkeypatch):
    """Anhang D.11: der Setup-Knopf startet die Installation im Hintergrund, Ergebnis per Broadcast."""
    import threading
    from unittest.mock import MagicMock

    from backend.services import ollama_repair

    done = threading.Event()

    def fake_install(progress):
        progress(0.5)
        done.set()
        return True, "Der Ollama-Installer läuft."

    monkeypatch.setattr(ollama_repair, "install", fake_install)
    monkeypatch.setattr(ollama_repair, "find_exe", lambda: None)
    core = make_core()
    core.broadcast = MagicMock()
    assert ask(core, {"type": "hardware_get"})[0]["ollama_installed"] is False
    assert ask(core, {"type": "ollama_install"})[0] == {"type": "ollama_install_started"}
    assert done.wait(5)
    for thread in threading.enumerate():
        if thread.name == "task-ollama-install":
            thread.join(5)
    sent = [c.args[0] for c in core.broadcast.call_args_list]
    assert {"type": "ollama_install_progress", "fraction": 0.5} in sent
    assert {"type": "ollama_install_done", "ok": True, "message": "Der Ollama-Installer läuft."} in sent
    assert core._ollama_installing is False


def test_embedding_model_is_offered_and_rechecked_right_after_the_download(monkeypatch):
    """2026-11-11 (eigenes Gedächtnis): qwen3-embedding:0.6b lädt das Models-Panel; danach prüft das Code-Wissen sofort
    neu, statt bis zu 5 Minuten auf den nächsten Blick zu warten."""
    import threading

    assert hardware.RECOMMENDABLE["qwen3-embedding:0.6b"][0] == 0.6
    done = threading.Event()
    monkeypatch.setattr(hardware, "pull_once", lambda base_url, model, progress: (done.set(), (True, "success"))[-1])
    core = make_core()
    core.health["models"] = ["qwen2.5:7b"]
    embedding = ask(core, {"type": "providers_get"})[0]["local"]["embedding"]
    assert embedding == {"model": "qwen3-embedding:0.6b", "enabled": True, "installed": False, "size_gb": 0.6}
    core.codebase_rag._own_checked_at = 123.0
    ask(core, {"type": "model_pull", "model": "qwen3-embedding:0.6b"})
    assert done.wait(5)
    for thread in threading.enumerate():
        if thread.name == "task-model-pull":
            thread.join(5)
    assert core.codebase_rag._own_checked_at == 0.0
    assert ask(core, {"type": "providers_get"})[0]["local"]["embedding"]["installed"] is True


def test_the_panel_switches_to_the_recommended_vision_model_only_when_installed(monkeypatch):
    """2026-11-11: qwen3-vl:8b las Text, Formen und einen Screenshot richtig (3/3), llava:13b nur den Text — der Knopf im
    Panel wechselt, schreibt vision.model und gilt sofort. Nur auf ein installiertes, empfohlenes Bildmodell."""
    saved = []
    monkeypatch.setattr("backend.main.update_settings", lambda patch: saved.append(patch) or True)
    core = make_core(vision={"enabled": True, "model": "llava:13b"})
    core.health["models"] = ["llava:13b"]
    refused = ask(core, {"type": "vision_model_set", "model": "qwen3-vl:8b"})[0]          # noch nicht installiert
    assert refused["ok"] is False and saved == [] and core.vision.model == "llava:13b"
    assert ask(core, {"type": "vision_model_set", "model": "llama3.1:8b"})[0]["ok"] is False   # kein Bildmodell
    core.health["models"].append("qwen3-vl:8b")
    core.vision._local_missing = True
    replies = ask(core, {"type": "vision_model_set", "model": "qwen3-vl:8b"})
    assert replies[0] == {"type": "vision_model_saved", "ok": True, "model": "qwen3-vl:8b",
                          "message": "Bilder analysiert jetzt qwen3-vl:8b."}
    assert saved == [{"vision": {"model": "qwen3-vl:8b"}}] and core.vision.model == "qwen3-vl:8b"
    assert core.vision._local_missing is False
    assert "recommended" not in replies[1]["local"]["vision"]                              # Empfehlung erfüllt


# --- Vorschlag b (OE-17, 2026-11-16): Auslastung für die Übersicht

@pytest.mark.skipif(sys.platform != "win32", reason="nur unter Windows")
def test_load_reads_real_cpu_ram_and_gpu_without_failing():
    hardware.load()                       # erster Messpunkt für CPU- und GPU-Raten
    values = hardware.load()
    assert 0 <= values["cpu"] <= 100 and 0 < values["ram"] <= 100
    assert values["ram_total_gb"] > 1 and 0 < values["ram_used_gb"] <= values["ram_total_gb"]
    assert values["gpu"] is None or 0 <= values["gpu"] <= 100
    assert values["vram_used_gb"] is None or values["vram_used_gb"] >= 0


def test_load_without_psutil_and_counters_gives_none_not_an_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "psutil", None)          # import psutil -> ImportError
    monkeypatch.setattr(hardware, "_pdh_failed", True)
    assert hardware.load() == {"cpu": None, "ram": None, "ram_used_gb": None, "ram_total_gb": None,
                               "gpu": None, "vram_used_gb": None}


def test_system_load_loop_broadcasts_and_can_be_switched_off(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from backend import main

    class _Stop(Exception):
        pass

    async def stop_after_one_round(_seconds):
        raise _Stop

    monkeypatch.setattr(hardware, "load", lambda: {"cpu": 12, "ram": 50, "gpu": None})
    monkeypatch.setattr(main.asyncio, "sleep", stop_after_one_round)
    for enabled, expected in ((True, [{"type": "system_load", "cpu": 12, "ram": 50, "gpu": None}]), (False, [])):
        sent = []
        core = SimpleNamespace(settings={"ui": {"system_load": enabled}}, broadcast=sent.append)
        with pytest.raises(_Stop):
            asyncio.run(main._system_load_loop(core))
        assert sent == expected
