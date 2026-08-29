"""
TTSService — einziger Zugangspunkt fuer Sprachausgabe.
Architektur-Regel 2: Kein direkter ElevenLabs-Call ausserhalb dieses Service.
Architektur-Regel 4: 4-stufiger Fallback, kein Absturz durch API-Ausfall.

Deutscher Pfad (speak(text), Standard — Trinitys Haupt-Sprache):
  Stufe 1: ElevenLabs (Cloud, beste Qualitaet, braucht bezahlten Plan fuer Library-Voices)
  Stufe 2: Lokale Stimmdatei (Piper-Format .onnx, kostenlos, neuronale Stimme)
            — Standardstimme in models/piper/, oder eine eigene .onnx unter
            assets/voices/ via config.tts.voice_file (siehe settings.example.json).
  Stufe 3: pyttsx3 (lokal, SAPI5 auf Windows — immer verfuegbar)
  Stufe 4: Stiller Fallback — Text wird geloggt, kein Crash

Englischer Pfad (speak(text, language="en")): Kokoro (lokal, sehr schnell,
RTF ~0.4x auf CPU getestet — schneller als Echtzeit), mit pyttsx3 als
Fallback falls Kokoro fehlt/fehlschlaegt. Kokoro selbst unterstuetzt KEIN
Deutsch (offizielle Sprachliste: en/es/fr/hi/it/pt/ja/zh) — deshalb kein
Ersatz fuer den deutschen Pfad, sondern eine zusaetzliche Option fuer
englische Texte.
"""
import wave
import winsound
from pathlib import Path
from typing import Optional

import numpy as np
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

        # Kokoro (Englisch, siehe Modul-Docstring): Stimme waehlbar ueber
        # tts.kokoro_voice, z.B. 'af_heart', 'am_adam', 'bf_emma', ... .
        self._kokoro_voice = tts_cfg.get("kokoro_voice", "af_heart")
        self._kokoro_pipeline = None  # lazy geladen, siehe _ensure_kokoro_pipeline()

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

    def speak(self, text: str, language: str = "de") -> bool:
        """Spricht `text`. Gibt True zurueck sobald irgendeine Stufe erfolgreich war.
        language="en" nutzt den Kokoro-Pfad (siehe Modul-Docstring) statt der
        deutschen ElevenLabs/Piper-Kette — Trinity antwortet aktuell durchgehend
        auf Deutsch, dieser Pfad ist fuer kuenftige englische Ausgaben vorbereitet."""
        if not text or not text.strip():
            return False

        if language == "en":
            return self._speak_english(text)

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

    def _speak_english(self, text: str) -> bool:
        if self._speak_kokoro(text):
            return True
        logger.warning("Kokoro fehlgeschlagen, falle zurueck auf pyttsx3 (Englisch).")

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

    # --- Kokoro (Englisch, siehe Modul-Docstring) -------------------------------
    def _ensure_kokoro_pipeline(self):
        """Laedt die Kokoro-Pipeline einmalig (schnellere Folgeaufrufe). Nur
        amerikanisches/britisches Englisch werden unterstuetzt ('a'/'b') —
        die Stimme selbst (tts.kokoro_voice) entscheidet welcher Akzent
        genutzt wird (af_/am_ = amerikanisch, bf_/bm_ = britisch)."""
        if self._kokoro_pipeline is not None:
            return self._kokoro_pipeline
        from kokoro import KPipeline

        lang_code = "b" if self._kokoro_voice.startswith(("bf_", "bm_")) else "a"
        self._kokoro_pipeline = KPipeline(lang_code=lang_code)
        logger.info(f"Kokoro-Pipeline geladen (lang_code='{lang_code}', Stimme='{self._kokoro_voice}').")
        return self._kokoro_pipeline

    def _speak_kokoro(self, text: str) -> bool:
        try:
            pipeline = self._ensure_kokoro_pipeline()
            chunks = [audio for _, _, audio in pipeline(text, voice=self._kokoro_voice)]
            if not chunks:
                return False

            audio = np.concatenate(chunks)
            pcm = (audio * 32767).astype(np.int16)
            with wave.open(str(TEMP_WAV), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(24000)
                wf.writeframes(pcm.tobytes())

            winsound.PlaySound(str(TEMP_WAV), winsound.SND_FILENAME)
            return True
        except Exception as e:
            logger.error(f"Kokoro Fehler: {e}")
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
    ok_de = svc.speak("Hallo, ich bin Trinity. Dies ist ein Test der Sprachausgabe.")
    print("Deutsch (Standardpfad) erfolgreich:", ok_de)

    ok_en = svc.speak("Hello, this is a test of the Kokoro voice.", language="en")
    print(f"Englisch (Kokoro, Stimme='{svc._kokoro_voice}') erfolgreich:", ok_en)
