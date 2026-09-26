"""ColibriService (2026-09-25) gegen einen echten, lokalen Nachbau von `coli serve`
(backend/tests/fake_colibri_server.py) — HTTP, SSE-Streaming, Brio, Autostart
eines echten Kindprozesses über eine coli.cmd-Attrappe."""
from __future__ import annotations

import os
import socket
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

from backend.services import colibri_service, self_optimize
from backend.services.colibri_service import ColibriError, ColibriService
from backend.tests import fake_colibri_server

FAKE_SERVER = Path(fake_colibri_server.__file__)


@pytest.fixture()
def server():
    srv = fake_colibri_server.start_in_thread()
    fake_colibri_server.Handler.requests_seen.clear()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def make(base_url, **extra) -> ColibriService:
    cfg = {"enabled": True, "base_url": base_url, "model": "glm-5.2", **extra}
    return ColibriService({"colibri": cfg})


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_disabled_by_default_and_never_calls_out():
    svc = ColibriService({})
    assert svc.enabled is False and svc.allows("deep") is False
    with pytest.raises(ColibriError) as info:
        svc.chat([{"role": "user", "content": "x"}])
    assert info.value.kind == "disabled"
    assert svc.health()["reachable"] is False
    assert svc.test()["ok"] is False


def test_allows_only_configured_non_interactive_task_types():
    svc = make("http://127.0.0.1:1", allowed_task_types=["deep"])
    assert svc.allows("deep") and not svc.allows("default")
    assert not svc.allows("deep", interactive=True)           # nie ein live gestellter Turn …
    assert make("http://x", allowed_task_types=["*"], allow_interactive=True).allows("default", interactive=True)


def test_health_and_chat_against_the_fake_server(server):
    svc = make(server)
    health = svc.health()
    assert health["reachable"] is True and health["models"] == ["glm-5.2"]
    result = svc.chat([{"role": "user", "content": "Hallo"}], system_prompt="Du bist Trinity.", max_tokens=16)
    assert result["text"] == "GLM sagt: Hallo"                  # <think>-Block entfernt
    assert result["usage"] == {"input": 11, "output": 5} and result["model"] == "glm-5.2"
    path, payload, _headers = fake_colibri_server.Handler.requests_seen[-1]
    assert path == "/v1/chat/completions"
    assert payload["messages"][0] == {"role": "system", "content": "Du bist Trinity."}
    assert payload["max_tokens"] == 16 and payload["stream"] is False
    events = [e for e in self_optimize._read_interactions() if e.get("type") == "colibri_call"]
    assert events and events[-1]["ok"] is True and events[-1]["tokens_out"] == 5


def test_streaming_forwards_every_fragment(server):
    chunks = []
    result = make(server).chat([{"role": "user", "content": "Welt"}], on_chunk=chunks.append)
    assert chunks == ["GLM ", "sagt: ", "Welt"]
    assert result["text"] == "GLM sagt: Welt" and result["usage"] == {"input": 7, "output": 3}


def test_api_key_is_sent_as_bearer(server):
    make(server, api_key="geheim").chat([{"role": "user", "content": "x"}])
    headers = fake_colibri_server.Handler.requests_seen[-1][2]
    assert headers.get("Authorization") == "Bearer geheim"


def test_errors_become_colibri_errors_with_a_kind(server):
    svc = make(server)
    with pytest.raises(ColibriError) as info:
        svc.chat([{"role": "user", "content": "FEHLER bitte"}])
    assert info.value.kind == "bad_request" and svc.last_error == "bad_request"
    with pytest.raises(ColibriError) as info:
        make(f"http://127.0.0.1:{free_port()}").chat([{"role": "user", "content": "x"}])
    assert info.value.kind == "unreachable"                     # auto_start aus -> ehrlich unerreichbar


def test_brio_returns_a_distribution(server):
    result = make(server).brio("Welche?", ["a", "b", "c"], state="Kontext")
    assert result["probabilities"] == pytest.approx([0.1, 0.1, 0.8]) and result["entropy"] == 0.42
    _path, payload, _ = fake_colibri_server.Handler.requests_seen[-1]
    assert payload == {"model": "glm-5.2", "state": "Kontext", "question": "Welche?", "options": ["a", "b", "c"]}


def test_brio_accepts_dict_shaped_answers(monkeypatch, server):
    svc = make(server)
    fake = MagicMock()
    fake.json.return_value = {"probabilities": {"ja": 0.7, "nein": 0.3}}
    monkeypatch.setattr(colibri_service.requests, "post", lambda *a, **k: fake)
    assert svc.brio("?", ["ja", "nein"])["probabilities"] == [0.7, 0.3]


def test_brio_reads_the_real_engines_sorted_choices(monkeypatch, server):
    """Live-Test 2026-09-26 gegen Colibri v1.12.1: die Engine liefert `choices` nach p
    sortiert — vorher kam hier "keine Verteilung", und Jev fiel auf Ollama zurück."""
    svc = make(server)
    fake = MagicMock()
    fake.json.return_value = {"object": "brio.choice", "answer": "nein", "entropy": 0.6,
                              "choices": [{"option": "nein", "p": 0.8, "logprob": -0.2},
                                          {"option": "ja", "p": 0.2, "logprob": -1.6}]}
    monkeypatch.setattr(colibri_service.requests, "post", lambda *a, **k: fake)
    assert svc.brio("?", ["ja", "nein"]) == {"probabilities": [0.2, 0.8], "entropy": 0.6}


def test_autostart_needs_binary_and_model_folder():
    svc = make(f"http://127.0.0.1:{free_port()}", auto_start=True)
    with pytest.raises(ColibriError) as info:
        svc.ensure_running()
    assert info.value.kind == "not_configured"


def test_autostart_refuses_when_ram_is_too_low(tmp_path):
    guard = MagicMock()
    guard.status.return_value = ("ok", 6.0)
    svc = ColibriService({"colibri": {
        "enabled": True, "base_url": f"http://127.0.0.1:{free_port()}", "auto_start": True,
        "binary_path": "coli.cmd", "ssd_path": str(tmp_path), "min_free_ram_gb": 16,
    }}, memory_guard=guard)
    with pytest.raises(ColibriError) as info:
        svc.ensure_running()
    assert info.value.kind == "memory" and "6.0 GB" in str(info.value)


def _fake_coli(tmp_path: Path) -> str:
    if os.name == "nt":
        launcher = tmp_path / "coli.cmd"
        launcher.write_text(f'@echo off\r\n"{sys.executable}" "{FAKE_SERVER}" %*\r\n', encoding="utf-8")
    else:
        launcher = tmp_path / "coli"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_SERVER}" "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)
    return str(launcher)


def test_autostart_launches_coli_serve_and_stop_kills_the_whole_tree(tmp_path):
    port = free_port()
    guard = MagicMock()
    guard.status.return_value = ("ok", 64.0)
    svc = ColibriService({"colibri": {
        "enabled": True, "base_url": f"http://127.0.0.1:{port}", "auto_start": True,
        "binary_path": _fake_coli(tmp_path), "ssd_path": str(tmp_path / "glm52_i4"), "startup_timeout_seconds": 30,
        "idle_stop_minutes": 1,
    }}, memory_guard=guard)
    try:
        result = svc.chat([{"role": "user", "content": "Autostart"}])
        assert result["text"] == "GLM sagt: Autostart"
        assert svc.managed_running() and svc.status()["managed"] is True
        cmd = svc._command()
        assert cmd[cmd.index("serve") + 1:][:6] == ["--model", str(tmp_path / "glm52_i4"), "--host", "127.0.0.1", "--port", str(port)]
        assert svc.maybe_stop_idle() is False                    # gerade benutzt
        svc._last_used -= 120
        assert svc.maybe_stop_idle() is True
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                requests.get(f"http://127.0.0.1:{port}/health", timeout=1)
            except requests.RequestException:
                break
            time.sleep(0.3)
        else:
            pytest.fail("Der Engine-Kindprozess läuft nach stop() noch (nur cmd.exe beendet?)")
        assert (Path(colibri_service.LOG_PATH)).exists()
    finally:
        svc.stop("test")


def test_idle_stop_never_hits_a_running_request(tmp_path):
    svc = make("http://127.0.0.1:1", idle_stop_minutes=1)
    svc._proc = MagicMock()
    svc._proc.poll.return_value = None
    svc._last_used = 0
    svc._active_requests = 1
    assert svc.maybe_stop_idle() is False
    svc._proc = None


def test_hardware_check_flags_this_class_of_machine(monkeypatch, tmp_path):
    svc = make("http://127.0.0.1:8000", ssd_path=str(tmp_path / "fehlt"))
    report = svc.hardware_check()
    assert report["needs_disk_gb"] == 372 and report["needs_ram_gb"] == 16 and report["local_server"] is True
    remote = make("http://192.168.1.50:8000").hardware_check()
    assert remote["local_server"] is False and remote["verdict"] == "unbekannt"
