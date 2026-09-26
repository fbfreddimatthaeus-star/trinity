"""Virtuelles Mikrofon: ersetzt das echte `sounddevice` für Szenario-Tests.

sandbox.py run --virtual-mic 0.02   legt diesen Ordner vorne in sys.path, das Backend
importiert dann dieses Modul statt des echten. Der Pegel (RMS, 0..1) steht in der Datei
aus TRINITY_VIRTUAL_MIC_LEVEL_FILE und darf sich während des Laufs ändern (Kalibrierung:
erst leise, dann laut). "off" = kein Mikrofon angeschlossen. Wiedergabe ist stumm, dauert
aber so lange wie das Audio (tts_done-Timing bleibt realistisch).

Sprache einspielen (Voice-Loop-Test, 2026-09-26): steht in der Datei "wav:<pfad>#<nr>", spielt das
Mikrofon diese WAV-Datei EINMAL ab (ab dem Moment, in dem der Inhalt neu ist) und liefert danach
leises Rauschen unter jeder Sprach-Schwelle. Derselbe Satz noch einmal: andere "#<nr>".

Nachgebildet ist genau das, was Trinity nutzt: InputStream(...).read(), query_devices,
query_hostapis, default.hostapi, play/stop/wait/get_stream().active.
"""
from __future__ import annotations

import os
import time
import wave

import numpy as np

WAV_BACKGROUND_LEVEL = 0.0005   # zwischen den Sätzen: deutlich unter stt.energy_threshold


class PortAudioError(Exception):
    pass


class _Default:
    hostapi = 0
    device = (0, 0)
    samplerate = 16000


default = _Default()
_DEVICE = {"name": "Virtuelles Mikrofon (Trinity-Test)", "index": 0, "hostapi": 0,
           "max_input_channels": 1, "max_output_channels": 2, "default_samplerate": 16000.0}


def _raw() -> str:
    path = os.environ.get("TRINITY_VIRTUAL_MIC_LEVEL_FILE")
    try:
        return open(path, encoding="utf-8").read().strip() if path else "0"
    except OSError:
        return "0"


def _level() -> float | None:
    raw = _raw()
    if raw.lower() == "off":
        return None
    if raw.startswith("wav:"):
        return WAV_BACKGROUND_LEVEL
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0.0


def load_wav(path: str, samplerate: int) -> np.ndarray:
    """WAV (PCM 16 bit, beliebige Rate/Kanäle) -> float32 mono in `samplerate`."""
    with wave.open(path, "rb") as wav:
        rate, channels, width = wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
        raw = wav.readframes(wav.getnframes())
    if width != 2:
        raise ValueError(f"{path}: nur 16-bit-PCM wird unterstützt")
    data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    if rate != samplerate and data.size:
        positions = np.linspace(0, data.size - 1, int(round(data.size * samplerate / rate)))
        data = np.interp(positions, np.arange(data.size), data).astype(np.float32)
    return data


class _Speech:
    """Welche Sprachdatei gerade läuft — modulweit, weil Trinity je Aufnahme einen neuen Stream öffnet."""
    key: str | None = None
    samples = np.zeros(0, dtype=np.float32)
    pos = 0


def _speech_chunk(frames: int, samplerate: int) -> np.ndarray | None:
    raw = _raw()
    if not raw.startswith("wav:"):
        return None
    if raw != _Speech.key:
        _Speech.key = raw
        _Speech.samples = load_wav(raw[4:].split("#", 1)[0], samplerate)
        _Speech.pos = 0
    chunk = _Speech.samples[_Speech.pos:_Speech.pos + frames]
    _Speech.pos += frames
    return chunk


def query_devices(device=None, kind=None):
    devices = [dict(_DEVICE)] if _level() is not None else []
    if device is None and kind is None:
        return devices
    if not devices:
        raise PortAudioError("Kein Eingabegerät (virtuelles Mikrofon aus)")
    return devices[0]


def query_hostapis(index=None):
    api = {"name": "Virtual", "devices": [0] if _level() is not None else [],
           "default_input_device": 0 if _level() is not None else -1, "default_output_device": 0}
    return [api] if index is None else api


class InputStream:
    def __init__(self, samplerate=16000, channels=1, dtype="float32", device=None, **_kwargs):
        if _level() is None:
            raise PortAudioError("Kein Eingabegerät (virtuelles Mikrofon aus)")
        self.samplerate, self.channels, self.dtype = int(samplerate), int(channels), dtype
        self.active = False
        self._rng = np.random.default_rng()

    def __enter__(self):
        self.active = True
        return self

    def __exit__(self, *exc):
        self.active = False
        return False

    def read(self, frames: int):
        time.sleep(frames / self.samplerate)                      # Echtzeit wie ein echtes Mikrofon
        level = _level() or 0.0
        data = self._rng.normal(0.0, level, (frames, self.channels)).astype(np.float32)
        speech = _speech_chunk(frames, self.samplerate)
        if speech is not None and speech.size:
            data[:speech.size, 0] += speech                        # Satz über dem leisen Grundrauschen
        if self.dtype == "int16":
            data = np.clip(data * 32767, -32768, 32767).astype(np.int16)
        return data, False


class _PlayState:
    until = 0.0


class _Stream:
    @property
    def active(self) -> bool:
        return time.monotonic() < _PlayState.until


def play(data, samplerate=16000, **_kwargs) -> None:
    _PlayState.until = time.monotonic() + len(data) / float(samplerate)


def get_stream() -> _Stream:
    return _Stream()


def stop() -> None:
    _PlayState.until = 0.0


def wait() -> None:
    remaining = _PlayState.until - time.monotonic()
    if remaining > 0:
        time.sleep(remaining)
