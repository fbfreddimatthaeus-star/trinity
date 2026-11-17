"""Hardware-Erkennung und Modell-Empfehlung (Zieldatei 7.1 Kriterium 6). Kein Netz, kein Download, kein Modell."""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace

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
    assert info["disk_free_gb"] is None or info["disk_free_gb"] >= 0


def test_free_disk_space_counts_the_models_drive_and_warns_before_a_download(monkeypatch, tmp_path):
    """Zieldatei 27.1 Punkt 2: freier Platz dort, wohin Ollama lädt; fehlt der Ordner noch, zählt sein Laufwerk."""
    seen = []
    monkeypatch.setattr(hardware.shutil, "disk_usage", lambda p: seen.append(p) or SimpleNamespace(free=5 * 2**30))
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path / "noch" / "nicht" / "da"))
    assert hardware._disk_free_gb() == 5.0 and seen == [tmp_path]
    monkeypatch.setattr(hardware.shutil, "disk_usage", lambda p: (_ for _ in ()).throw(OSError("kein Laufwerk")))
    assert hardware._disk_free_gb() is None                                                  # Regel 10
    info = {"vram_gb": 16, "ram_gb": 16, "installed": ["qwen2.5:7b"], "disk_free_gb": 5.0}
    rows = {r["name"]: r for r in hardware.catalog(info)}
    assert rows["llama3.1:8b"]["no_space"] and not rows["qwen2.5:3b"]["no_space"]           # 4.9 + 2 > 5 > 1.9 + 2
    assert not rows["qwen2.5:7b"]["no_space"]                                                # schon geladen
    assert [m["no_space"] for m in hardware.recommend(info)["models"]] == [False, True]
    assert not any(r["no_space"] for r in hardware.catalog({**info, "disk_free_gb": None}))   # unbekannt: kein Hinweis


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


@pytest.mark.parametrize("name, valid", [
    ("qwen2.5:7b", True), ("phi4-mini", True), ("hf.co/nutzer/repo:Q4_K_M", True), ("library/mistral:7b", True),
    ("", False), ("../x", False), ("a/../b", False), ("qwen 2.5", False), ("x;rm", False), (":7b", False),
    ("a/b/c/d", False), ("x" * 101, False), (None, False), ("qwen2.5:7b\n", False),
])
def test_any_well_formed_ollama_name_is_accepted(name, valid):
    """2026-11-17 (Nutzer-Auftrag): jedes Ollama-Modell laden — geprüft wird nur die Form des Namens."""
    assert hardware.valid_model_name(name) is valid


def test_pull_refuses_bad_names_and_reports_ollama_errors():
    assert hardware.pull_model("http://x", "../etc", session=_Session(None)) == (False, "Ungültiger Modellname.")
    error = _Session(_Response([json.dumps({"error": "pull model manifest: file does not exist"}).encode()]))
    ok, message = hardware.pull_model("http://x", "gibtsnicht:70b", session=error)
    assert not ok and "does not exist" in message
    assert error.calls[0][1]["json"]["model"] == "gibtsnicht:70b"


def test_catalog_marks_installed_and_too_big_models():
    rows = {r["name"]: r for r in hardware.catalog({"vram_gb": 8, "ram_gb": 16,
                                                     "installed": ["phi4-mini:latest", "qwen2.5:7b"]})}
    assert set(hardware.RECOMMENDABLE) <= set(rows) and "_hinweis" not in rows   # Liste aus model_catalog.json
    assert rows["phi4-mini"]["installed"] and rows["qwen2.5:7b"]["installed"] and not rows["mistral:7b"]["installed"]
    assert rows["qwen2.5:14b"]["too_big"] and not rows["qwen2.5:7b"]["too_big"]
    no_gpu = {r["name"]: r for r in hardware.catalog({"vram_gb": None, "ram_gb": 16})}
    assert no_gpu["qwen2.5:32b"]["too_big"] and not no_gpu["qwen2.5:14b"]["too_big"]
    assert not any(r["too_big"] for r in hardware.catalog({}))   # nichts erkannt: kein Hinweis


def test_capabilities_come_from_ollama_show():
    class Show:
        status_code = 200

        def __init__(self, body):
            self.body = body

        def json(self):
            return self.body

    session = _Session(Show({"capabilities": ["completion", "vision"]}))
    assert hardware.capabilities("http://localhost:11434", "qwen3-vl:8b", session=session) == ["completion", "vision"]
    assert session.calls[0][0] == "http://127.0.0.1:11434/api/show"
    assert session.calls[0][1]["json"] == {"model": "qwen3-vl:8b"}
    assert hardware.capabilities("http://x", "alt", session=_Session(Show({}))) is None   # alte Ollama-Version
    broken = _Session(None)
    broken.post = lambda *a, **k: (_ for _ in ()).throw(OSError("aus"))
    assert hardware.capabilities("http://x", "m", session=broken) is None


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
    assert {"name", "size_gb", "installed", "too_big"} <= set(info["catalog"][0])
    assert info["roles"] == {"primary": core.router.primary_model, "fallback": core.router.fallback_model,
                             "code": core.router.code_model, "vision": core.vision.model}
    refused = ask(core, {"type": "model_pull", "model": "x; del *"})[0]
    assert refused == {"type": "model_pull_done", "model": "x; del *", "ok": False, "message": "Ungültiger Modellname."}


def test_any_model_name_starts_a_download(monkeypatch):
    import threading

    done = threading.Event()
    monkeypatch.setattr(hardware, "pull_once", lambda base_url, model, progress: (done.set(), (True, "success"))[-1])
    core = make_core()
    core.health["models"] = []
    name = "hf.co/nutzer/repo:Q4_K_M"
    assert ask(core, {"type": "model_pull", "model": f" {name} "})[0] == {"type": "model_pull_started", "model": name}
    assert done.wait(5)
    for thread in threading.enumerate():
        if thread.name == "task-model-pull":
            thread.join(5)
    assert core.health["models"] == [name]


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


_CAPS = {"qwen3-vl:8b": ["completion", "vision"], "llava:13b": ["completion", "vision"], "llama3.1:8b": ["completion"],
         "mistral:7b": ["completion", "tools"], "qwen3-embedding:0.6b": ["embedding"]}


def test_the_vision_model_is_assigned_only_when_installed_and_able_to_see(monkeypatch):
    """2026-11-11: qwen3-vl:8b las Text, Formen und einen Screenshot richtig (3/3), llava:13b nur den Text — der Knopf im
    Panel wechselt, schreibt vision.model und gilt sofort. Seit 2026-11-17 jedes installierte Modell, das laut Ollama
    Bilder versteht (model_assign, Rolle vision)."""
    saved = []
    monkeypatch.setattr("backend.main.update_settings", lambda patch: saved.append(patch) or True)
    monkeypatch.setattr(hardware, "capabilities", lambda base_url, model: _CAPS.get(model))
    core = make_core(vision={"enabled": True, "model": "llava:13b"})
    core.health["models"] = ["llava:13b", "llama3.1:8b"]
    refused = ask(core, {"type": "model_assign", "role": "vision", "model": "qwen3-vl:8b"})[0]   # nicht installiert
    assert refused["ok"] is False and "nicht installiert" in refused["message"]
    assert saved == [] and core.vision.model == "llava:13b"
    blind = ask(core, {"type": "model_assign", "role": "vision", "model": "llama3.1:8b"})[0]
    assert blind["ok"] is False and "keine Bilder" in blind["message"]
    core.health["models"].append("qwen3-vl:8b")
    core.vision._local_missing = True
    replies = ask(core, {"type": "model_assign", "role": "vision", "model": "qwen3-vl:8b"})
    assert replies[0]["ok"] is True and replies[0]["role"] == "vision" and replies[0]["type"] == "model_assigned"
    assert saved == [{"vision": {"model": "qwen3-vl:8b"}}] and core.vision.model == "qwen3-vl:8b"
    assert core.vision._local_missing is False
    assert "recommended" not in replies[1]["local"]["vision"]                              # Empfehlung erfüllt
    # ohne Antwort von Ollama (/api/show): nur die bekannten Bildmodelle
    monkeypatch.setattr(hardware, "capabilities", lambda base_url, model: None)
    assert ask(core, {"type": "model_assign", "role": "vision", "model": "llava:13b"})[0]["ok"] is True
    assert ask(core, {"type": "model_assign", "role": "vision", "model": "llama3.1:8b"})[0]["ok"] is False


def test_a_new_main_model_takes_over_its_tasks_right_away(monkeypatch):
    """2026-11-17 (Nutzer-Auftrag): Hauptmodell, Rückfall und Code-Modell zuweisen. Aufgaben, die in llm_routing noch
    das alte Modell der Rolle nennen, wandern mit — selbst gewählte Ziele und andere Rollen bleiben."""
    saved = []
    monkeypatch.setattr("backend.main.update_settings", lambda patch: saved.append(patch) or True)
    monkeypatch.setattr(hardware, "capabilities", lambda base_url, model: _CAPS.get(model))
    routing = {"quick": "qwen2.5:7b", "default": "qwen2.5:7b", "goal_review": "qwen2.5:7b", "decision": "llama3.1:8b",
               "code": "qwen2.5:7b", "research": "claude", "email": {"provider": "ollama", "model": "qwen2.5:7b"},
               "total_vram_gb": 16}
    core = make_core(local_llm={"enabled": False, "primary_model": "qwen2.5:7b", "fallback_model": "llama3.1:8b",
                                "code_model": "qwen2.5:7b"}, llm_routing=dict(routing))
    monkeypatch.setattr("backend.main.load_settings", lambda: {"local_llm": dict(core.settings["local_llm"]),
                                                               "llm_routing": dict(routing)})
    core.health["models"] = ["qwen2.5:7b", "llama3.1:8b", "mistral:7b", "qwen3-embedding:0.6b"]
    reply = ask(core, {"type": "model_assign", "role": "primary", "model": "mistral:7b"})[0]
    assert reply == {"type": "model_assigned", "role": "primary", "model": "mistral:7b", "ok": True,
                     "message": "Gespeichert — gilt für Gespräche sofort, überall nach dem nächsten Neustart."}
    assert saved == [{"local_llm": {"primary_model": "mistral:7b"},
                      "llm_routing": {"quick": "mistral:7b", "default": "mistral:7b", "goal_review": "mistral:7b"}}]
    router = core.router
    assert router.primary_model == "mistral:7b" and router.code_model == "qwen2.5:7b"
    assert router.routing["default"] == "mistral:7b" and router.routing["code"] == "qwen2.5:7b"
    assert router.routing["decision"] == "llama3.1:8b" and router.routing["research"] == "claude"
    assert router.routing["email"] == {"provider": "ollama", "model": "qwen2.5:7b"}
    assert router._routing_entry("default") == ("mistral:7b", "ollama")
    assert ask(core, {"type": "providers_get"})[0]["local"]["primary"] == "mistral:7b"
    saved.clear()
    assert ask(core, {"type": "model_assign", "role": "fallback", "model": "mistral:7b"})[0]["ok"] is True
    assert saved[0]["llm_routing"] == {"decision": "mistral:7b"} and core.router.fallback_model == "mistral:7b"
    for role, model, why in (("code", "qwen3-embedding:0.6b", "keine Texte"), ("primary", "phi4:14b", "nicht installiert"),
                             ("judge", "mistral:7b", "Unbekannte Rolle")):
        refused = ask(core, {"type": "model_assign", "role": role, "model": model})[0]
        assert refused["ok"] is False and why in refused["message"], refused


def test_a_model_bigger_than_the_memory_is_not_assigned(monkeypatch):
    """2026-11-17: laden darf man jedes Modell, zuweisen nur, was in den Grafikspeicher passt (CLAUDE.md: auf 16 GB
    werden Modelle über 14B nicht geladen) — sonst lädt Trinity es beim nächsten Start."""
    saved = []
    monkeypatch.setattr("backend.main.update_settings", lambda patch: saved.append(patch) or True)
    monkeypatch.setattr(hardware, "capabilities", lambda base_url, model: ["completion"])
    monkeypatch.setattr(hardware, "detect", lambda installed=None: {"vram_gb": 16.0, "ram_gb": 15.9})
    core = make_core(local_llm={"enabled": False, "primary_model": "qwen2.5:7b"})
    monkeypatch.setattr("backend.main.load_settings", lambda: {"local_llm": dict(core.settings["local_llm"])})
    core.health["models"] = ["qwen2.5:7b", "qwen2.5:32b", "qwen2.5:14b", "phi4-mini:latest"]
    refused = ask(core, {"type": "model_assign", "role": "primary", "model": "qwen2.5:32b"})[0]
    assert refused["ok"] is False and "20 GB" in refused["message"] and "zu groß" in refused["message"]
    assert saved == [] and core.router.primary_model == "qwen2.5:7b"
    assert ask(core, {"type": "model_assign", "role": "code", "model": "qwen2.5:14b"})[0]["ok"] is True
    assert ask(core, {"type": "model_assign", "role": "code", "model": "phi4-mini:latest"})[0]["ok"] is True
    assert not hardware.too_big(20.0, {}) and hardware.too_big(9.0, {"ram_gb": 8})   # nichts erkannt: keine Sperre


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
