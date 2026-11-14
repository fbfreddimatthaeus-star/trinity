"""Zieldatei Anhang D.9.3 (2026-11-09): hängenden Ollama-Server erkennen und neu starten — ohne echte Prozesse."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.services import ollama_repair as orp

LOCAL = {"local_llm": {"enabled": True, "base_url": "http://localhost:11434"}}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def fake(monkeypatch):
    calls = {"stopped": [], "spawned": []}
    monkeypatch.setattr(orp, "find_exe", lambda: r"C:\Ollama\ollama.exe")
    monkeypatch.setattr(orp, "server_processes", lambda: ["haengt"])
    monkeypatch.setattr(orp, "stop_processes", lambda procs: calls["stopped"].append(list(procs)))
    monkeypatch.setattr(orp, "spawn", lambda exe: calls["spawned"].append(exe))
    return calls


def test_only_a_local_installed_enabled_ollama_is_restarted(fake, monkeypatch):
    assert orp.OllamaRepair(LOCAL).due()
    assert not orp.OllamaRepair({"local_llm": {"enabled": True, "auto_restart": False}}).due()   # Regel 9
    assert not orp.OllamaRepair({"local_llm": {"enabled": False}}).due()
    assert not orp.OllamaRepair({"local_llm": {"base_url": "http://192.168.1.20:11434"}}).due()  # fremder Rechner
    monkeypatch.setattr(orp, "find_exe", lambda: None)
    assert not orp.OllamaRepair(LOCAL).due()                                                      # nicht installiert


def test_restart_stops_the_hanging_server_starts_a_new_one_and_waits(fake):
    clock = Clock()
    answers = iter([False, False, True])
    repair = orp.OllamaRepair(LOCAL, clock=clock, sleep=clock.sleep)
    assert repair.restart(lambda: next(answers)) is True
    assert fake["stopped"] == [["haengt"]] and fake["spawned"] == [r"C:\Ollama\ollama.exe"]
    assert clock.now == 1003.0


def test_at_most_three_attempts_and_five_minutes_apart(fake):
    clock = Clock()
    repair = orp.OllamaRepair(LOCAL, clock=clock, sleep=clock.sleep)
    for attempt in range(orp.MAX_ATTEMPTS):
        assert repair.due(), attempt
        assert repair.restart(lambda: False) is False          # wartet 20 s, kommt nicht hoch
        assert not repair.due()                                 # gleich danach: nein
        clock.now += orp.MIN_GAP_SECONDS
    assert not repair.due()                                     # nach drei Versuchen Schluss für diese Sitzung
    assert len(fake["spawned"]) == orp.MAX_ATTEMPTS


def test_a_failing_restart_never_raises(fake, monkeypatch):
    def broken(_exe):
        raise OSError("Zugriff verweigert")

    monkeypatch.setattr(orp, "spawn", broken)
    assert orp.OllamaRepair(LOCAL).restart(lambda: True) is False


def test_only_ollama_serve_counts_as_server(monkeypatch):
    import psutil

    procs = [
        SimpleNamespace(info={"name": "ollama.exe", "cmdline": ["C:\\o\\ollama.exe", "serve"]}),
        SimpleNamespace(info={"name": "ollama app.exe", "cmdline": ["C:\\o\\ollama app.exe"]}),   # Tray-App: nie
        SimpleNamespace(info={"name": "ollama.exe", "cmdline": ["ollama", "run", "qwen2.5:7b"]}),  # Nutzer-Sitzung
        SimpleNamespace(info={"name": "python.exe", "cmdline": ["python", "serve"]}),
    ]
    monkeypatch.setattr(psutil, "process_iter", lambda _attrs: iter(procs))
    assert orp.server_processes() == [procs[0]]


def test_is_local():
    for url in ("http://localhost:11434", "http://127.0.0.1:11434", "http://[::1]:11434"):
        assert orp.is_local(url), url
    assert not orp.is_local("http://ollama.example:11434")


# ---- D.11: Setup installiert Ollama auf Knopfdruck ----
class FakeResponse:
    def __init__(self, urls, body=b"x" * 300, status=200):
        self.history = [SimpleNamespace(url=u) for u in urls[:-1]]
        self.url = urls[-1]
        self.headers = {"content-length": str(len(body))}
        self.body = body
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError(self.status)

    def iter_content(self, chunk_size):
        for i in range(0, len(self.body), 100):
            yield self.body[i:i + 100]


OFFICIAL = ["https://ollama.com/download/OllamaSetup.exe",
            "https://github.com/ollama/ollama/releases/latest/download/OllamaSetup.exe",
            "https://release-assets.githubusercontent.com/github-production-release-asset/1"]


@pytest.fixture
def installer(monkeypatch, tmp_path):
    state = {"launched": [], "signer": "CN=Ollama Inc., O=Ollama Inc., L=Toronto"}
    monkeypatch.setattr(orp, "find_exe", lambda: None)
    monkeypatch.setattr(orp, "signer", lambda path: state["signer"])
    monkeypatch.setattr(orp, "launch_installer", lambda path: state["launched"].append(path))
    state["dest"] = tmp_path / "OllamaSetup.exe"
    return state


def test_install_downloads_checks_the_signature_and_starts_the_installer(installer):
    seen = []
    ok, message = orp.install(seen.append, dest=installer["dest"], get=lambda *a, **k: FakeResponse(OFFICIAL))
    assert ok and "folge seinen Schritten" in message
    assert installer["launched"] == [installer["dest"]] and installer["dest"].read_bytes() == b"x" * 300
    assert seen == [0.33, 0.66, 1.0]


def test_install_refuses_a_foreign_download_host(installer):
    ok, message = orp.install(lambda _f: None, dest=installer["dest"],
                              get=lambda *a, **k: FakeResponse([OFFICIAL[0], "https://boese.example/Setup.exe"]))
    assert not ok and "ollama.com" in message
    assert installer["launched"] == [] and not installer["dest"].exists()


def test_install_deletes_an_unsigned_installer_and_never_starts_it(installer):
    for subject in ("", "CN=Irgendwer, O=Ollama Inc."):
        installer["signer"] = subject
        ok, message = orp.install(lambda _f: None, dest=installer["dest"], get=lambda *a, **k: FakeResponse(OFFICIAL))
        assert not ok and "keine gültige Signatur" in message
        assert installer["launched"] == [] and not installer["dest"].exists()


def test_install_does_nothing_when_ollama_is_there(installer, monkeypatch):
    monkeypatch.setattr(orp, "find_exe", lambda: r"C:\Ollama\ollama.exe")
    assert orp.install(lambda _f: None, get=lambda *a, **k: pytest.fail("kein Download")) == (True, "Ollama ist schon installiert.")


def test_install_survives_a_broken_download(installer):
    ok, message = orp.install(lambda _f: None, dest=installer["dest"],
                              get=lambda *a, **k: FakeResponse(OFFICIAL, status=503))
    assert not ok and "Internetverbindung" in message and installer["launched"] == []


_REAL_SPAWN = orp.spawn                             # conftest ersetzt spawn in jedem Test — hier das echte


def test_spawned_server_never_keeps_trinitys_folder_as_working_directory(monkeypatch, tmp_path):
    """Probe-Installation 12.11.: der Server überlebt Trinity und hielt den Programmordner nach der Deinstallation fest."""
    calls = []
    monkeypatch.setattr(orp.subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    _REAL_SPAWN(str(tmp_path / "ollama.exe"))
    assert calls[0][0][1] == "serve" and calls[0][1]["cwd"] == str(tmp_path)
