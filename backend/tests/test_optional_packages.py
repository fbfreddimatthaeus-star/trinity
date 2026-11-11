"""Optionale Pakete der Setup-Seite (Nutzer-Entscheidung 2026-11-11). Kein echtes pip, kein echter Download."""
from __future__ import annotations

import hashlib
import subprocess
import sys

import pytest

from backend.services import optional_packages as op


class FakeResponse:
    def __init__(self, data: bytes, url: str):
        self.data, self.url, self.history = data, url, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size):
        yield self.data


def fake_group(monkeypatch, data: bytes, url="https://github.com/x/y/releases/download/v1/model.onnx"):
    monkeypatch.setitem(op.GROUPS, "test", {"label": "Test", "packages": ["paket==1.0"],
                                             "files": [(".tts_models/test/model.onnx", url, len(data),
                                                        hashlib.sha256(data).hexdigest())]})


def ok_run(calls):
    def run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return run


def test_install_uses_pip_of_this_python_and_verifies_model_files(tmp_path, monkeypatch):
    data = b"onnx-modell"
    fake_group(monkeypatch, data)
    calls = []
    results = op.install(["test"], run=ok_run(calls), get=lambda url, **kw: FakeResponse(data, url), root=tmp_path,
                         log=lambda *_: None)
    assert results == {"test": "ok"}
    assert calls[0][:4] == [sys.executable, "-m", "pip", "install"] and "paket==1.0" in calls[0]
    assert (tmp_path / ".tts_models" / "test" / "model.onnx").read_bytes() == data
    calls.clear()                                                    # zweites Mal: Datei schon da, kein Download
    assert op.install(["test"], run=ok_run(calls), get=lambda *a, **k: pytest.fail("kein zweiter Download"),
                      root=tmp_path, log=lambda *_: None) == {"test": "ok"}


@pytest.mark.parametrize("case", ["hash", "host", "pip"])
def test_a_failed_check_leaves_no_file_and_does_not_stop_the_rest(tmp_path, monkeypatch, case):
    data = b"onnx-modell"
    fake_group(monkeypatch, data, url="https://boese.example/model.onnx" if case == "host" else
               "https://github.com/x/y/releases/download/v1/model.onnx")
    served = data + b"x" if case == "hash" else data

    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1 if case == "pip" else 0, "", "kein Netz")

    results = op.install(["test", "gibts-nicht"], run=run, get=lambda url, **kw: FakeResponse(served, url),
                         root=tmp_path, log=lambda *_: None)
    assert results["test"] != "ok" and results["gibts-nicht"] == "unbekannt"
    assert not (tmp_path / ".tts_models" / "test" / "model.onnx").exists()
    assert not list((tmp_path / ".tts_models").rglob("*.part")) if (tmp_path / ".tts_models").exists() else True


def test_constraints_pin_the_tested_versions_when_present(tmp_path):
    constraints = tmp_path / "constraints.txt"
    assert "-c" not in op.pip_command(["opencv-python"], constraints)
    constraints.write_text("opencv-python==5.0.0.93\n", encoding="utf-8")
    assert op.pip_command(["opencv-python"], constraints)[-2:] == ["-c", str(constraints)]
