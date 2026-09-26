"""Werkzeuge unter tools/beta_scenarios/ (STATUS.md B1, 2026-09-26) — sie laufen selten,
deshalb hier in der normalen Suite, damit sie nicht unbemerkt veralten."""
from __future__ import annotations

import importlib.util
import os
import sys
import types
from pathlib import Path

import numpy as np
import pytest

TOOLS = Path(__file__).resolve().parents[2] / "tools" / "beta_scenarios"


def load(name: str, rel: str | None = None):
    spec = importlib.util.spec_from_file_location(f"beta_{name}", TOOLS / (rel or f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_snapshot_detects_changed_missing_and_added_files(tmp_path):
    snap = load("snapshot")
    (tmp_path / "a.json").write_text("1")
    (tmp_path / "b.json").write_text("2")
    before = snap.take([tmp_path])
    (tmp_path / "a.json").write_text("geändert")
    (tmp_path / "b.json").unlink()
    (tmp_path / "c.json").write_text("neu")
    result = snap.diff(before, snap.take([tmp_path]))
    assert [Path(p).name for p in result["changed"]] == ["a.json"]
    assert [Path(p).name for p in result["missing"]] == ["b.json"]
    assert [Path(p).name for p in result["added"]] == ["c.json"]
    assert snap.diff(before, before) == {"changed": [], "missing": [], "added": []}


def test_scan_files_finds_control_chars_mixed_endings_and_broken_batch_files(tmp_path):
    scan = load("scan_files")
    good = tmp_path / "gut.py"
    good.write_bytes(b"a = 1\r\nb = 2\r\n")
    ctrl = tmp_path / "steuer.py"
    ctrl.write_bytes(b"a = 1\nb = '\x1b'\n")
    mixed = tmp_path / "gemischt.js"
    mixed.write_bytes(b"a\r\nb\nc\r\n")
    bat = tmp_path / "start.bat"
    bat.write_bytes(b"@echo off\n\techo \xc3\xa4\r\n")
    assert scan.check(good) == []
    assert scan.check(ctrl) == ["Steuerzeichen 0x1b in Zeile 2"]
    assert scan.check(mixed) == ["gemischte Zeilenenden (2x CRLF, 1x LF)"]
    problems = scan.check(bat)
    assert "Batch-Datei braucht durchgehend CRLF" in problems
    assert "Batch-Datei enthält Nicht-ASCII-Zeichen" in problems and "Batch-Datei enthält Tab-Zeichen" in problems


def test_sandbox_redirects_every_runtime_path_generically(tmp_path):
    sandbox = load("sandbox")
    root = sandbox.PROJECT_ROOT
    fake = types.ModuleType("backend.fake_new_service")
    fake.LOG_PATH = root / "logs" / "neu.log"              # ein Dienst, den keine Liste kennt
    fake.CACHE_DIR = root / "outputs" / "cache"
    fake.CODE_FILE = root / "backend" / "main.py"          # Code bleibt, wo er ist
    fake.OTHER = Path("C:/irgendwo/anders.txt")
    sys.modules[fake.__name__] = fake
    try:
        changed = sandbox.redirect_paths(tmp_path)
        names = {f"{m.__name__}.{a}" for m, a, _ in changed}
        assert {"backend.fake_new_service.LOG_PATH", "backend.fake_new_service.CACHE_DIR"} <= names
        assert fake.LOG_PATH == tmp_path / "logs" / "neu.log" and fake.CACHE_DIR == tmp_path / "outputs" / "cache"
        assert fake.CODE_FILE == root / "backend" / "main.py" and fake.OTHER == Path("C:/irgendwo/anders.txt")
    finally:
        for module, attr, old in changed:
            setattr(module, attr, old)
        del sys.modules[fake.__name__]


def test_after_the_sandbox_no_backend_module_points_into_the_projects_runtime_folders(tmp_path):
    """Gegen die ECHTEN Module: nach redirect_paths zeigt nichts mehr auf logs/, memory/, config/ …"""
    sandbox = load("sandbox")
    sandbox.import_all_backend_modules()
    changed = sandbox.redirect_paths(tmp_path)
    try:
        leftovers = sandbox.redirect_paths(tmp_path / "zweiter-durchlauf")
        assert leftovers == [], [f"{m.__name__}.{a}" for m, a, _ in leftovers]
    finally:
        for module, attr, old in reversed(changed):
            setattr(module, attr, old)


def test_sandbox_prepare_copies_config_but_never_the_real_secrets(tmp_path, monkeypatch):
    sandbox = load("sandbox")
    project = tmp_path / "projekt"
    (project / "config" / "vault_template").mkdir(parents=True)
    (project / "config" / "vault_template" / "identity.md").write_text("# Vorlage")
    (project / "config" / "apps.json").write_text("{}")
    (project / "config" / "ws_token").write_text("geheim")
    (project / "config" / "connected_devices.json").write_text('{"master": "geheim"}')
    (project / "config" / "settings.json").write_text(
        '{"telegram": {"bot_token": "123:geheim"}, "memory": {"vault_path": ""}, "self_dev": {"enabled": true},'
        ' "llm_routing": {"quick": "qwen2.5:14b", "code": "qwen2.5-coder:14b", "research": "claude",'
        ' "learn": {"provider": "gemini"}, "total_vram_gb": 16}}')
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", project)
    box = tmp_path / "box"
    settings_file = sandbox.prepare(box, model="qwen2.5:0.5b")
    settings = __import__("json").loads(settings_file.read_text(encoding="utf-8"))
    assert settings["telegram"]["bot_token"] == "" and settings["self_dev"]["enabled"] is False
    assert settings["local_llm"]["primary_model"] == "qwen2.5:0.5b" and settings["memory"]["vault_path"] == str(box / "vault")
    assert settings["llm_routing"] == {"quick": "qwen2.5:0.5b", "code": "qwen2.5:0.5b", "research": "claude",
                                       "learn": {"provider": "gemini"}, "total_vram_gb": 16}
    assert (box / "config" / "apps.json").exists() and (box / "vault" / "identity.md").exists()
    assert not (box / "config" / "ws_token").exists() and not (box / "config" / "connected_devices.json").exists()


def test_virtual_microphone_delivers_frames_at_the_requested_level(tmp_path, monkeypatch):
    mic = load("virtual_mic", "virtual_mic/sounddevice.py")
    level_file = tmp_path / "pegel.txt"
    monkeypatch.setenv("TRINITY_VIRTUAL_MIC_LEVEL_FILE", str(level_file))
    monkeypatch.setattr(mic.time, "sleep", lambda s: None)
    level_file.write_text("0.05")
    with mic.InputStream(samplerate=16000, channels=1, dtype="float32") as stream:
        frame, overflow = stream.read(16000)
    assert frame.shape == (16000, 1) and frame.dtype == np.float32 and overflow is False
    assert np.sqrt(np.mean(frame ** 2)) == pytest.approx(0.05, rel=0.1)
    with mic.InputStream(samplerate=16000, channels=1, dtype="int16") as stream:
        assert stream.read(1280)[0].dtype == np.int16
    assert mic.query_devices()[0]["max_input_channels"] == 1 and mic.query_hostapis(0)["default_input_device"] == 0
    level_file.write_text("off")
    assert mic.query_devices() == [] and mic.query_hostapis(0)["default_input_device"] == -1
    with pytest.raises(mic.PortAudioError):
        mic.InputStream()


def test_virtual_playback_is_silent_but_takes_as_long_as_the_audio(monkeypatch):
    mic = load("virtual_mic", "virtual_mic/sounddevice.py")
    now = [100.0]
    monkeypatch.setattr(mic.time, "monotonic", lambda: now[0])
    mic.play(np.zeros(8000), 16000)
    assert mic.get_stream().active is True
    now[0] += 0.6
    assert mic.get_stream().active is False
    mic.play(np.zeros(16000), 16000)
    mic.stop()
    assert mic.get_stream().active is False


def test_fresh_copy_knows_a_template_only_vault(tmp_path, monkeypatch):
    fresh = load("fresh_copy")
    project = tmp_path / "projekt"
    (project / "config" / "vault_template" / "Fakten").mkdir(parents=True)
    (project / "config" / "vault_template" / "identity.md").write_text("x")
    (project / "config" / "vault_template" / "Fakten" / "f.md").write_text("x")
    monkeypatch.setattr(fresh, "PROJECT_ROOT", project)
    vault = tmp_path / "vault"
    assert fresh.vault_is_template_only(vault) is None
    (vault / "Fakten").mkdir(parents=True)
    (vault / "identity.md").write_text("x")
    assert fresh.vault_is_template_only(vault) is True
    (vault / "Fakten" / "eigene-notiz.md").write_text("wichtig")
    assert fresh.vault_is_template_only(vault) is False


def test_every_tool_documents_itself_in_the_readme():
    readme = (TOOLS / "README.md").read_text(encoding="utf-8")
    for tool in ("snapshot.py", "sandbox.py", "cdp_check.py", "virtual_mic/sounddevice.py", "fresh_copy.py", "scan_files.py",
                 "crash_loop_check.py", "voice_loop_check.py"):
        assert (TOOLS / tool).is_file(), tool
        assert f"`{tool}`" in readme, tool
    assert os.path.isdir(TOOLS / "virtual_mic")


def test_crash_loop_alarm_never_sends_telegram_without_the_explicit_flag():
    """Der Alarm-Teil schickt eine ECHTE Nachricht — ohne --telegram bricht er ab, bevor er etwas anfasst."""
    check = load("crash_loop_check")
    with pytest.raises(SystemExit, match="--telegram"):
        check.alarm(send_telegram=False)


def test_virtual_microphone_plays_a_sentence_once_then_goes_quiet(tmp_path, monkeypatch):
    """Voice-Loop-Test (2026-09-26): "wav:<pfad>#<nr>" spielt die Datei einmal, danach leises Rauschen."""
    import wave

    mic = load("virtual_mic", "virtual_mic/sounddevice.py")
    monkeypatch.setattr(mic.time, "sleep", lambda s: None)
    wav_path = tmp_path / "satz.wav"
    tone = (np.sin(np.linspace(0, 200 * np.pi, 22050)) * 0.5 * 32767).astype("<i2")   # 1 s bei 22,05 kHz
    with wave.open(str(wav_path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(22050)
        wav.writeframes(tone.tobytes())
    level_file = tmp_path / "pegel.txt"
    monkeypatch.setenv("TRINITY_VIRTUAL_MIC_LEVEL_FILE", str(level_file))
    level_file.write_text(f"wav:{wav_path}#1")
    rms = lambda frame: float(np.sqrt(np.mean(frame ** 2)))  # noqa: E731
    with mic.InputStream(samplerate=16000) as stream:
        loud = [rms(stream.read(1600)[0]) for _ in range(10)]          # 1 s Sprache, auf 16 kHz umgerechnet
        quiet = rms(stream.read(1600)[0])
    assert min(loud) > 0.3 and quiet < 0.002
    with mic.InputStream(samplerate=16000) as stream:                      # neuer Stream, gleicher Satz: kein Neustart
        assert rms(stream.read(1600)[0]) < 0.002
    level_file.write_text(f"wav:{wav_path}#2")                             # neue Nummer: noch einmal
    with mic.InputStream(samplerate=16000) as stream:
        assert rms(stream.read(1600)[0]) > 0.3
