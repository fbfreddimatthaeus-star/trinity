"""
TTSService — einziger Zugangspunkt fuer Sprachausgabe.
Architektur-Regel 2: Kein direkter ElevenLabs-Call ausserhalb dieses Service.
Architektur-Regel 4: 4-stufiger Fallback, kein Absturz durch API-Ausfall.

Stufe 1: ElevenLabs (Cloud, beste Qualitaet, braucht bezahlten Plan fuer Library-Voices)
Stufe 2: Lokale Stimmdatei (Piper-Format .onnx, kostenlos, neuronale Stimme)
          — Standardstimme in models/piper/, oder eine eigene .onnx unter
          assets/voices/ via config.tts.voice_file (siehe settings.example.json).
Stufe 3: pyttsx3 (lokal, SAPI5 auf Windows — immer verfuegbar)
Stufe 4: Stiller Fallback — Text wird geloggt, kein Crash
"""
import wave
import winsound
from pathlib import Path
from typing import Optional

import requests

from .config import load_settings, get_root_dir
from .logger import get_logger

logger = get_logger("tts_service")

OUTPUT_DIR = get_root_dir() / "outputs"
TEMP_WAV = OUTPUT_DIR / "tts_temp.wav"
PIPER_MODELS_DIR = get_root_dir() / "models" / "piper"

ELEVENLABS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"


class TTSService:
    def __init__(self):
        settings = load_settings()
        el_cfg = settings.get("elevenlabs", {})
        self._api_key = el_cfg.get("api_key")
        self._voice_id = el_cfg.get("voice_id")

        piper_cfg = settings.get("piper", {})
        self._piper_model_name = piper_cfg.get("model", "de_DE-thorsten-high")
        # tts.voice_file: optionaler Pfad zu einer eigenen Piper-Stimme (.onnx) unter
        # assets/voices/. Leer/nicht gesetzt -> Standard-Piper-Stimme (piper.model,
        # models/piper/) bleibt aktiv, nichts aendert sich. Stimme wechseln = Datei
        # dort ablegen + Pfad hier eintragen + Backend neu starten, kein Code-Change.
        tts_cfg = settings.get("tts", {})
        self._voice_file = tts_cfg.get("voice_file", "")
        self._piper_voice = None  # lazy geladen, siehe _ensure_piper_voice()

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    def _resolve_voice_model_path(self) -> Path:
        """Welche .onnx-Stimmdatei wird geladen? tts.voice_file hat Vorrang,
        sonst die Standard-Piper-Stimme (piper.model)."""
        if self._voice_file:
            custom_path = Path(self._voice_file)
            if not custom_path.is_absolute():
                custom_path = get_root_dir() / custom_path
            if custom_path.exists():
                return custom_path
            logger.warning(
                f"tts.voice_file zeigt auf {custom_path}, Datei fehlt — "
                f"falle zurueck auf Standard-Stimme '{self._piper_model_name}'."
            )
        return PIPER_MODELS_DIR / f"{self._piper_model_name}.onnx"

    def speak(self, text: str) -> bool:
        """Spricht `text`. Gibt True zurueck sobald irgendeine Stufe erfolgreich war."""
        if not text or not text.strip():
            return False

        if self._speak_elevenlabs(text):
            return True
        logger.warning("ElevenLabs fehlgeschlagen, falle zurueck auf Piper.")

        if self._speak_piper(text):
            return True
        logger.warning("Piper fehlgeschlagen, falle zurueck auf pyttsx3.")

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

    # --- Stufe 2: lokale Stimmdatei (Piper, kostenlos, neuronale Stimme) --------
    def _ensure_piper_voice(self):
        """Laedt die aktive Piper-Stimme einmalig und haelt sie im Speicher
        (schnellere Folgeaufrufe). Welche Datei das ist, entscheidet
        _resolve_voice_model_path() (tts.voice_file oder Standard-Stimme)."""
        if self._piper_voice is not None:
            return self._piper_voice
        model_path = self._resolve_voice_model_path()
        if not model_path.exists():
            raise FileNotFoundError(
                f"Stimmdatei fehlt unter {model_path}. Standard-Stimme laden mit: "
                f"python -m piper.download_voices --download-dir models/piper "
                f"{self._piper_model_name}"
            )
        from piper import PiperVoice

        self._piper_voice = PiperVoice.load(str(model_path))
        logger.info(f"Stimme geladen: {model_path}")
        return self._piper_voice

    def _speak_piper(self, text: str) -> bool:
        try:
            voice = self._ensure_piper_voice()
            chunks = list(voice.synthesize(text))
            if not chunks:
                return False

            with wave.open(str(TEMP_WAV), "wb") as wf:
                wf.setnchannels(chunks[0].sample_channels)
                wf.setsampwidth(chunks[0].sample_width)
                wf.setframerate(chunks[0].sample_rate)
                for chunk in chunks:
                    wf.writeframes(chunk.audio_int16_bytes)

            winsound.PlaySound(str(TEMP_WAV), winsound.SND_FILENAME)
            return True
        except FileNotFoundError as e:
            logger.warning(str(e))
            return False
        except Exception as e:
            logger.error(f"Piper Fehler: {e}")
            return False

    # --- Stufe 3: pyttsx3 ------------------------------------------------------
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

    # --- Stufe 4: Stiller Fallback ----------------------------------------------
    def _speak_silent_fallback(self, text: str):
        logger.error(f"Alle TTS-Stufen fehlgeschlagen. Text (nicht gesprochen): {text}")


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.tts_service
    svc = TTSService()
    ok = svc.speak("Hallo, ich bin Trinity. Dies ist ein Test der Sprachausgabe.")
    print("TTS erfolgreich:" , ok)
