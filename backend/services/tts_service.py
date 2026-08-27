"""
TTSService — einziger Zugangspunkt fuer Sprachausgabe.
Architektur-Regel 2: Kein direkter ElevenLabs-Call ausserhalb dieses Service.
Architektur-Regel 4: 3-stufiger Fallback, kein Absturz durch API-Ausfall.

Stufe 1: ElevenLabs (Cloud, beste Qualitaet)
Stufe 2: pyttsx3 (lokal, SAPI5 auf Windows)
Stufe 3: Stiller Fallback — Text wird geloggt, kein Crash
"""
import wave
import winsound
from pathlib import Path

import requests

from .config import load_settings, get_root_dir
from .logger import get_logger

logger = get_logger("tts_service")

OUTPUT_DIR = get_root_dir() / "outputs"
TEMP_WAV = OUTPUT_DIR / "tts_temp.wav"

ELEVENLABS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"


class TTSService:
    def __init__(self):
        settings = load_settings()
        el_cfg = settings.get("elevenlabs", {})
        self._api_key = el_cfg.get("api_key")
        self._voice_id = el_cfg.get("voice_id")
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    def speak(self, text: str) -> bool:
        """Spricht `text`. Gibt True zurueck sobald irgendeine Stufe erfolgreich war."""
        if not text or not text.strip():
            return False

        if self._speak_elevenlabs(text):
            return True
        logger.warning("ElevenLabs fehlgeschlagen, falle zurueck auf pyttsx3.")

        if self._speak_pyttsx3(text):
            return True
        logger.warning("pyttsx3 fehlgeschlagen, falle zurueck auf stillen Modus.")

        self._speak_silent_fallback(text)
        return False

    # --- Stufe 1: ElevenLabs -------------------------------------------------
    def _speak_elevenlabs(self, text: str) -> bool:
        if not self._api_key or not self._voice_id or "DEIN" in str(self._voice_id):
            return False
        try:
            url = ELEVENLABS_URL.format(voice_id=self._voice_id)
            headers = {
                "xi-api-key": self._api_key,
                "Content-Type": "application/json",
                "Accept": "audio/*",
            }
            params = {"output_format": "pcm_24000"}
            payload = {
                "text": text,
                "model_id": "eleven_multilingual_v2",
            }
            resp = requests.post(url, headers=headers, params=params, json=payload, timeout=15)
            if resp.status_code != 200:
                logger.error(f"ElevenLabs HTTP {resp.status_code}: {resp.text[:200]}")
                return False

            pcm_bytes = resp.content
            with wave.open(str(TEMP_WAV), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)  # 16-bit
                wf.setframerate(24000)
                wf.writeframes(pcm_bytes)

            winsound.PlaySound(str(TEMP_WAV), winsound.SND_FILENAME)
            return True
        except requests.RequestException as e:
            logger.error(f"ElevenLabs Netzwerkfehler: {e}")
            return False
        except Exception as e:
            logger.error(f"ElevenLabs unerwarteter Fehler: {e}")
            return False

    # --- Stufe 2: pyttsx3 ------------------------------------------------------
    def _speak_pyttsx3(self, text: str) -> bool:
        try:
            import pyttsx3

            engine = pyttsx3.init()
            engine.say(text)
            engine.runAndWait()
            engine.stop()
            return True
        except Exception as e:
            logger.error(f"pyttsx3 Fehler: {e}")
            return False

    # --- Stufe 3: Stiller Fallback ----------------------------------------------
    def _speak_silent_fallback(self, text: str):
        logger.error(f"Alle TTS-Stufen fehlgeschlagen. Text (nicht gesprochen): {text}")


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.tts_service
    svc = TTSService()
    ok = svc.speak("Hallo, ich bin Trinity. Dies ist ein Test der Sprachausgabe.")
    print("TTS erfolgreich:" , ok)
