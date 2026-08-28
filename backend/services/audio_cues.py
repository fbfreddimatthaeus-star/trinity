"""
AudioCueService — kurze Signaltöne fuer akustisches Feedback, damit der Nutzer
auch ohne auf den Bildschirm zu schauen merkt was passiert:
  - activation: Wake-Word erkannt, Trinity nimmt jetzt auf ("ich hoere zu")
  - thinking:   Aufnahme fertig, Trinity verarbeitet die Anfrage ("ich denke nach")
Toene werden einmalig als WAV generiert (keine externen Assets noetig) und per
winsound asynchron abgespielt (blockiert die App nicht).
"""
import math
import struct
import wave
from pathlib import Path

import winsound

from .config import get_root_dir
from .logger import get_logger

logger = get_logger("audio_cues")

TONES_DIR = get_root_dir() / "backend" / "assets" / "tones"
SAMPLE_RATE = 22050


def _generate_tone_wav(path: Path, notes: list):
    """notes: Liste von (frequenz_hz, dauer_s). Erzeugt eine WAV-Datei mit
    weichen Ein-/Ausblendungen (kein Knacken) hintereinander."""
    frames = bytearray()
    for freq, duration in notes:
        n_samples = int(SAMPLE_RATE * duration)
        fade = max(1, int(n_samples * 0.1))
        for i in range(n_samples):
            amp = 0.3
            if i < fade:
                amp *= i / fade
            elif i > n_samples - fade:
                amp *= (n_samples - i) / fade
            sample = amp * math.sin(2 * math.pi * freq * i / SAMPLE_RATE)
            frames += struct.pack("<h", int(sample * 32767))

    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(bytes(frames))


class AudioCueService:
    ACTIVATION_PATH = TONES_DIR / "activation.wav"
    THINKING_PATH = TONES_DIR / "thinking.wav"

    def __init__(self):
        self._ensure_tones()

    def _ensure_tones(self):
        try:
            if not self.ACTIVATION_PATH.exists():
                # Aufsteigender Zwei-Ton-Chime — "ich hoere zu"
                _generate_tone_wav(self.ACTIVATION_PATH, [(660, 0.08), (990, 0.10)])
            if not self.THINKING_PATH.exists():
                # Einzelner weicher Ton — "verstanden, ich denke nach"
                _generate_tone_wav(self.THINKING_PATH, [(440, 0.15)])
        except Exception as e:
            logger.warning(f"Konnte Signaltoene nicht erzeugen: {e}")

    def _play(self, path: Path):
        try:
            if path.exists():
                winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception as e:
            logger.warning(f"Konnte Signalton nicht abspielen ({path.name}): {e}")

    def play_activation(self):
        self._play(self.ACTIVATION_PATH)

    def play_thinking(self):
        self._play(self.THINKING_PATH)


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.audio_cues
    import time

    svc = AudioCueService()
    print("Aktivierungston...")
    svc.play_activation()
    time.sleep(1.5)
    print("Denk-Ton...")
    svc.play_thinking()
    time.sleep(1)
    print("Fertig.")
