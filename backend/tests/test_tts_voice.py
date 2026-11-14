"""Zieldatei Anhang D.7 (2026-11-09): Stimme lokal — Stimme, Tempo, Tonhöhe, Probe sprechen, Mikrofon-Test. Kein Ton."""
from __future__ import annotations

import json
import sys
import threading
import types
from unittest.mock import MagicMock

import numpy as np
import pytest

from backend.services import _pyttsx3_worker as worker
from backend.services import tts_service
from backend.services.tts_service import TTSService
from backend.tests.test_main import make_core


def test_voice_settings_are_sanitized():
    svc = TTSService({"tts": {"engine": "pyttsx3", "voice_de": "TTS_MS_DE-DE_HEDDA_11.0", "rate": "schnell",
                              "pitch": "tief", "kokoro": {"voice_en": "am_michael"}}})
    assert svc._sapi_params() == {"voice": "TTS_MS_DE-DE_HEDDA_11.0", "rate": 2, "pitch": -5}
    assert svc.kokoro_voice_en == "am_michael"
    bad = TTSService({"tts": {"voice_de": "<pitch absmiddle='9'/>", "rate": "turbo", "pitch": 3}})
    assert bad._sapi_params() == {"voice": "", "rate": 0, "pitch": 0}
    bad.apply_voice({"kokoro": {"voice_en": "../../x"}})   # Probe/Setup übernehmen nur die beiden festen Stimmen
    assert bad.kokoro_voice_en == "af_heart"


def test_the_worker_gets_the_voice_as_json(monkeypatch):
    svc = TTSService({"tts": {"engine": "pyttsx3", "rate": "langsam", "pitch": "hoch"}})
    seen = {}

    class Proc:
        returncode = 0
        stdin = MagicMock()
        stderr = None

        def wait(self, timeout=None):
            return 0

    def popen(args, **kwargs):
        seen["args"] = args
        return Proc()

    import subprocess
    monkeypatch.setattr(subprocess, "Popen", popen)
    assert svc._speak_pyttsx3("Hallo", None) is True
    assert json.loads(seen["args"][-1]) == {"voice": "", "rate": -2, "pitch": 5}


def test_kokoro_gets_only_the_tempo():
    svc = TTSService({"tts": {"rate": "schnell", "pitch": "tief"}})
    svc._kokoro = MagicMock()
    svc._kokoro_synth("Hello there.", english=True)
    assert svc._kokoro.create.call_args.kwargs["speed"] == pytest.approx(1.15)


def test_worker_speaks_escaped_xml_with_pitch(monkeypatch):
    spoken = []

    class Token:
        def __init__(self, token_id):
            self.Id = token_id

    class Voice:
        Rate = 0
        Voice = None

        def GetVoices(self):
            return [Token(r"HKEY\...\TTS_MS_EN-US_ZIRA_11.0"), Token(r"HKEY\...\TTS_MS_DE-DE_HEDDA_11.0")]

        def Speak(self, xml, flags):
            spoken.append((xml, flags, self.Rate, self.Voice.Id if self.Voice else None))

    fake = types.ModuleType("win32com.client")
    fake.Dispatch = lambda name: Voice()
    monkeypatch.setitem(sys.modules, "win32com.client", fake)
    package = types.ModuleType("win32com")
    package.client = fake
    monkeypatch.setitem(sys.modules, "win32com", package)
    worker.speak_sapi('Hi <break time="3s"/> & tschüss', {"voice": "tts_ms_de-de_hedda_11.0", "rate": 2, "pitch": 5})
    xml, flags, rate, voice = spoken[0]
    assert xml == '<pitch absmiddle="5">Hi &lt;break time="3s"/&gt; &amp; tschüss</pitch>'
    assert flags == 8 and rate == 2 and voice.endswith("HEDDA_11.0")


def test_worker_keeps_pyttsx3_without_voice_settings(monkeypatch):
    called = []
    monkeypatch.setattr(worker, "speak_sapi", lambda text, params: called.append("sapi"))
    engine = MagicMock()
    monkeypatch.setattr(worker.pyttsx3, "init", lambda: engine)
    monkeypatch.setattr(sys, "stdin", types.SimpleNamespace(read=lambda: "Hallo"))
    monkeypatch.setattr(sys, "argv", ["w", json.dumps({"voice": "", "rate": 0, "pitch": 0})])
    assert worker.main() == 0 and called == [] and engine.say.called
    monkeypatch.setattr(sys, "argv", ["w", json.dumps({"voice": "", "rate": 0, "pitch": -5})])
    assert worker.main() == 0 and called == ["sapi"]


@pytest.mark.skipif(sys.platform != "win32", reason="nur unter Windows")
def test_list_windows_voices_reads_the_registry():
    voices = tts_service.list_windows_voices()
    assert all(set(v) == {"id", "name", "lang", "gender"} for v in voices)


def test_preview_applies_the_choice_and_speaks_without_open_microphone():
    core = make_core()
    core.say_when_idle = MagicMock()
    core._tts_preview({"lang": "en", "voice_de": "", "voice_en": "am_michael", "rate": "langsam", "pitch": "hoch"})
    assert core.tts.kokoro_voice_en == "am_michael" and core.tts.rate == "langsam" and core.tts.pitch == "hoch"
    core.say_when_idle.assert_called_once_with(core.PREVIEW_TEXT["en"])


def test_mic_test_pauses_the_voice_loop_uses_the_chosen_device_and_restores_it():
    core = make_core()
    core.broadcast = MagicMock()
    core.stt = MagicMock()
    core.stt.input_device_name = "Altes Mikro"
    during = {}

    def record(abort_check=None):
        during["paused"] = core._voice_test_active.is_set()
        during["device"] = core.stt.input_device_name
        during["loop_aborts"] = core._recording_should_abort()
        return np.ones(1600, dtype="float32")

    core.stt.record_until_silence = record
    core.stt.transcribe = MagicMock(return_value=" Hallo Trinity ")
    core._mic_test("Headset (USB)")
    assert during == {"paused": True, "device": "Headset (USB)", "loop_aborts": True}
    assert core.stt.input_device_name == "Altes Mikro" and not core._voice_test_active.is_set()
    core.broadcast.assert_called_once_with(
        {"type": "mic_test_result", "ok": True, "text": "Hallo Trinity", "message": "Verstanden: „Hallo Trinity“"})


def test_mic_test_without_speech_or_microphone_says_what_to_do():
    core = make_core()
    core.broadcast = MagicMock()
    core.stt = MagicMock()
    core.stt.record_until_silence = MagicMock(return_value=np.zeros(0, dtype="float32"))
    core._mic_test("")
    assert "richtige Mikrofon" in core.broadcast.call_args.args[0]["message"]
    core.stt.record_until_silence = MagicMock(side_effect=OSError("kein Gerät"))
    core._mic_test(None)
    result = core.broadcast.call_args.args[0]
    assert result["ok"] is False and "ließ sich nicht öffnen" in result["message"]
    assert not core._voice_test_active.is_set() and not core._mic_test_lock.locked()


def test_tempo_and_pitch_change_live_in_the_panel():
    core = make_core()
    core._apply_live_setting("tts.rate", "schnell")
    core._apply_live_setting("tts.pitch", "tief")
    assert core.tts._sapi_params()["rate"] == 2 and core.tts._sapi_params()["pitch"] == -5


def test_setup_info_lists_the_voices(monkeypatch):
    import asyncio

    from backend import main as main_module

    monkeypatch.setattr(tts_service, "list_windows_voices",
                        lambda: [{"id": "TTS_X", "name": "X", "lang": "de", "gender": "female"}])
    monkeypatch.setattr(main_module, "list_input_devices", lambda: [])
    core = make_core()
    ws = MagicMock()
    sent = []

    async def send(text):
        sent.append(json.loads(text))

    ws.send = send
    asyncio.run(core._send_setup_info(ws))
    assert sent[0]["windows_voices"][0]["id"] == "TTS_X"
    assert [v["id"] for v in sent[0]["english_voices"]] == ["af_heart", "am_michael"]
    assert threading.active_count() >= 1


# ---- Piper als Standard für Deutsch (Nutzer-Entscheidung 2026-11-09) ----
def test_piper_is_the_default_and_falls_back_to_the_windows_voice():
    svc = TTSService({})
    assert svc.engine == "piper" and svc.piper_voice == "de_DE-kerstin-low"
    svc._speak_piper = MagicMock(side_effect=RuntimeError("Stimme fehlt"))
    svc._speak_pyttsx3 = MagicMock(return_value=True)
    assert svc.speak("Hallo, wie geht es dir?") is True
    svc._speak_piper.assert_called_once()
    svc._speak_pyttsx3.assert_called_once()


def test_piper_voice_choice_and_tempo():
    svc = TTSService({"tts": {"engine": "piper", "rate": "langsam", "piper": {"voice": "de_DE-thorsten-medium"}}})
    assert svc.piper_voice == "de_DE-thorsten-medium"
    svc._piper = MagicMock()
    svc._piper.generate.return_value = types.SimpleNamespace(samples=[0.1, 0.2], sample_rate=22050)
    samples, rate = svc._piper_synth("Hallo.")
    assert rate == 22050 and samples.dtype == np.float32
    assert svc._piper.generate.call_args.kwargs["speed"] == pytest.approx(0.9)
    svc.apply_voice({"piper": {"voice": "..\\boese"}})   # nur die beiden festen Stimmen
    assert svc.piper_voice == "de_DE-thorsten-medium"


def test_missing_piper_voice_is_not_loaded(monkeypatch):
    from backend.services import piper_voices

    monkeypatch.setattr(piper_voices, "installed", lambda voice: False)
    assert TTSService({})._ensure_piper_loaded() is False


def test_piper_download_checks_the_hash_and_extracts_only_into_its_folder(monkeypatch, tmp_path):
    import io
    import tarfile

    from backend.services import piper_voices

    monkeypatch.setattr(piper_voices, "MODEL_DIR", tmp_path)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:bz2") as tar:
        for name, data in (("vits-piper-de_DE-kerstin-low/de_DE-kerstin-low.onnx", b"m"),
                           ("vits-piper-de_DE-kerstin-low/tokens.txt", b"t"),
                           ("vits-piper-de_DE-kerstin-low/espeak-ng-data/de_dict", b"d"),
                           ("vits-piper-de_DE-kerstin-low/../../ausbruch.txt", b"x")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    body = buffer.getvalue()

    class Response:
        headers = {"content-length": str(len(body))}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield body

    # falscher Hash: verworfen, nichts entpackt
    ok, message = piper_voices.download("de_DE-kerstin-low", get=lambda *a, **k: Response())
    assert not ok and "beschädigt" in message and not (tmp_path / "de_DE-kerstin-low").exists()
    # richtiger Hash, aber ein Eintrag will aus dem Ordner: abgelehnt
    import hashlib
    monkeypatch.setitem(piper_voices.VOICES["de_DE-kerstin-low"], "sha256", hashlib.sha256(body).hexdigest())
    ok, _ = piper_voices.download("de_DE-kerstin-low", get=lambda *a, **k: Response())
    assert not ok and not (tmp_path.parent / "ausbruch.txt").exists()
    assert not list(tmp_path.glob("*.part"))
    assert piper_voices.download("gibt-es-nicht")[0] is False
