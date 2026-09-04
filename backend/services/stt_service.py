"""
STTService — lokale Spracherkennung via faster-whisper.
Architektur-Regel 4: Try/Except mit Fallback, kein Absturz durch Fehler.
"""
import queue
import threading
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

from .config import load_settings, get_root_dir
from .logger import get_logger

logger = get_logger("stt_service")

SAMPLE_RATE = 16000

# Silero-VAD-Parameter (in faster-whisper eingebaut, kein zusaetzliches Modell noetig).
# min_silence_duration_ms niedriger als Standard (2000ms), damit kurze Sprechpausen
# nicht faelschlich als Segmentende gewertet werden, aber Stille zuverlaessig erkannt wird.
VAD_PARAMETERS = dict(threshold=0.5, min_silence_duration_ms=500, speech_pad_ms=300)


class STTService:
    def __init__(self):
        settings = load_settings()
        whisper_cfg = settings.get("whisper", {})
        self._model_size = whisper_cfg.get("model", "small")
        self._language = whisper_cfg.get("language", "de")
        # Vokabular-Hint (faster-whisper initial_prompt): Whisper "haert" auf
        # den Prompt-Kontext und trifft Schreibweisen aus einer genannten Liste
        # deutlich zuverlaessiger, statt englische Fachbegriffe in Alltagsdeutsch
        # falsch zu verhoeren (getestet 2026-08-30: "Pull Request" -> "Polarikfest"
        # ohne Hint, korrekt MIT Hint — Sprache auf 'de' erzwingen oder auto-detect
        # machte dagegen keinen messbaren Unterschied, siehe STATUS.md).
        self._vocab_hint = whisper_cfg.get("vocab_hint", "") or None
        self._model: Optional[WhisperModel] = None
        # Schuetzt gegen gleichzeitiges Laden aus zwei Threads (z.B. eine echte
        # Transkription + der periodische Healthcheck, siehe main.py
        # start_health_check_thread) — beide riefen sonst parallel den
        # (langsamen) WhisperModel()-Konstruktor auf.
        self._model_lock = threading.Lock()

    def _ensure_model(self):
        if self._model is not None:
            return
        with self._model_lock:
            if self._model is not None:  # waehrend des Wartens auf den Lock geladen?
                return
            logger.info(f"Lade faster-whisper Modell '{self._model_size}' ...")
            # CPU by default (AMD GPU wird ueber ROCm/Ollama fuer das lokale LLM genutzt,
            # nicht fuer Whisper — int8 auf CPU ist fuer STT schnell genug).
            self._model = WhisperModel(self._model_size, device="cpu", compute_type="int8")

    def health_check(self) -> bool:
        """Ambient Display Service-Status (bisher Platzhalter, siehe STATUS.md):
        laedt das faster-whisper-Modell (falls noch nicht geschehen) und gibt
        True zurueck wenn das funktioniert hat. Testet bewusst NUR das Laden,
        keine echte Mikrofon-Aufnahme — waere sonst ein wiederkehrender
        Audio-Zugriff nur fuer eine Status-Anzeige, unnoetig invasiv. Einmal
        geladen bleibt das Modell im Speicher (self._model), jeder weitere
        Aufruf ist praktisch kostenlos."""
        try:
            self._ensure_model()
            return True
        except Exception as e:
            logger.warning(f"Whisper-Healthcheck fehlgeschlagen: {e}")
            return False

    def transcribe_file(self, path: str) -> str:
        """Transkribiert eine bestehende Audiodatei (wav/mp3/...)."""
        try:
            self._ensure_model()
            segments, _info = self._model.transcribe(
                path, language=self._language,
                vad_filter=True, vad_parameters=VAD_PARAMETERS,
                initial_prompt=self._vocab_hint,
            )
            text = " ".join(seg.text.strip() for seg in segments)
            return text.strip()
        except Exception as e:
            logger.error(f"Transkription fehlgeschlagen: {e}")
            return ""

    def record_and_transcribe(self, duration_seconds: float = 5.0) -> str:
        """Nimmt `duration_seconds` vom Standard-Mikrofon auf und transkribiert.
        Nutzt Whisper's eingebauten Silero-VAD-Filter (vad_filter=True), damit
        Stille/Rauschen erst gar nicht ans Sprachmodell geht — das verhindert die
        bekannten Whisper-Halluzinationen bei Stille (z.B. wiederholtes
        "Vielen Dank")."""
        try:
            logger.info(f"Nehme {duration_seconds}s Audio auf ...")
            audio = sd.rec(
                int(duration_seconds * SAMPLE_RATE),
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
            )
            sd.wait()
            self._ensure_model()
            segments, _info = self._model.transcribe(
                audio.flatten(), language=self._language,
                vad_filter=True, vad_parameters=VAD_PARAMETERS,
                initial_prompt=self._vocab_hint,
            )
            text = " ".join(seg.text.strip() for seg in segments)
            return text.strip()
        except Exception as e:
            logger.error(f"Aufnahme/Transkription fehlgeschlagen: {e}")
            return ""

    # --- Punkt 1: Dauerhafter Gespraechsmodus (Nutzerwunsch "wie ChatGPT
    # Voice Mode") -------------------------------------------------------------
    # record_and_transcribe() oben nimmt eine FESTE Dauer auf — passend fuer
    # den einmaligen Wake-Word/Win+J-Trigger, aber nicht fuer einen Dauer-Loop:
    # dort soll die Aufnahme enden, SOBALD der Nutzer wirklich fertig
    # gesprochen hat (echtes Sprechpausen-Ende), nicht nach einer festen Zeit.
    # record_until_silence() macht genau das: einfache Energie-Schwellwert-
    # Erkennung (RMS pro ~30ms-Frame, kein zusaetzliches VAD-Modell noetig
    # NUR fuer den Aufnahme-Stopp) haelt fest, wann Sprache beginnt/aufhoert.
    # Kurze Sprechpausen (< silence_seconds) werden NICHT als Ende gewertet —
    # Trinity wartet einfach weiter, genau wie gewuenscht. Whisper's
    # eingebauter Silero-VAD (vad_filter=True) filtert danach zusaetzlich noch
    # verbleibendes Rauschen aus dem fertigen Audio, wie bisher.
    _FRAME_MS = 30

    def record_until_silence(
        self,
        silence_seconds: float = 1.5,
        max_seconds: float = 20.0,
        no_speech_timeout: float = 30.0,
        energy_threshold: float = 0.02,
        stop_flag: Optional[Callable[[], bool]] = None,
    ) -> str:
        """Nimmt Audio auf bis der Nutzer `silence_seconds` lang still ist
        (echtes Ende der Sprechpause statt fixer Aufnahmedauer). Gibt "" zurueck
        wenn nie Sprache ueber der Schwelle erkannt wurde (no_speech_timeout
        erreicht, z.B. niemand redet gerade) oder bei einem Fehler — der
        Aufrufer (main.py _run_followup_listening) behandelt "" bereits als
        "einfach weiter zuhoeren", kein Sonderfall noetig (Architektur-Regel 4).
        `stop_flag`: optionale Abbruchbedingung (z.B. Zuhoeren wurde waehrenddessen
        abgestellt), wird zwischen jedem Frame geprueft."""
        frame_samples = int(SAMPLE_RATE * self._FRAME_MS / 1000)
        try:
            buffer = []
            speech_started = False
            silence_run = 0.0
            no_speech_elapsed = 0.0
            elapsed = 0.0
            frame_seconds = frame_samples / SAMPLE_RATE

            with sd.InputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=frame_samples
            ) as stream:
                while True:
                    if stop_flag and stop_flag():
                        break
                    frame, _overflow = stream.read(frame_samples)
                    frame = frame.flatten()
                    energy = float(np.sqrt(np.mean(np.square(frame)))) if frame.size else 0.0

                    if energy >= energy_threshold:
                        speech_started = True
                        silence_run = 0.0
                        no_speech_elapsed = 0.0
                        buffer.append(frame)
                    elif speech_started:
                        # Kurze Pause: bleibt Teil der Aufnahme (klingt beim
                        # Transkribieren natuerlicher als ein hartes Abschneiden),
                        # zaehlt aber gegen die silence_seconds-Schwelle.
                        silence_run += frame_seconds
                        buffer.append(frame)
                    else:
                        no_speech_elapsed += frame_seconds

                    elapsed += frame_seconds

                    if speech_started and silence_run >= silence_seconds:
                        break
                    if speech_started and elapsed >= max_seconds:
                        logger.info("Max. Aufnahmedauer im Gespraechsmodus erreicht, breche Aufnahme ab.")
                        break
                    if not speech_started and no_speech_elapsed >= no_speech_timeout:
                        return ""  # Niemand hat gesprochen — Aufrufer hoert einfach weiter zu

            if not buffer:
                return ""
            audio = np.concatenate(buffer)
            self._ensure_model()
            segments, _info = self._model.transcribe(
                audio, language=self._language,
                vad_filter=True, vad_parameters=VAD_PARAMETERS,
                initial_prompt=self._vocab_hint,
            )
            text = " ".join(seg.text.strip() for seg in segments)
            return text.strip()
        except Exception as e:
            logger.error(f"Silence-basierte Aufnahme/Transkription fehlgeschlagen: {e}")
            return ""

    def monitor_for_interrupt(
        self,
        interrupt_event: threading.Event,
        energy_threshold: float = 0.035,
        sustained_frames: int = 5,
        stop_flag: Optional[Callable[[], bool]] = None,
    ):
        """Unterbrechungsschutz (Punkt 1): laeuft in einem eigenen Thread WAEHREND
        Trinity spricht (siehe main.py _speak_with_interrupt), mit einem eigenen,
        parallelen Mikro-Stream — bewusst NUR eine Energie-Pruefung, KEIN
        Whisper-Aufruf/keine Transkription (waere fuer eine reine Ja/Nein-
        Erkennung 'redet gerade jemand?' unnoetig teuer). Setzt `interrupt_event`
        sobald `sustained_frames` aufeinanderfolgende ~30ms-Frames ueber der
        Schwelle liegen (~150ms echte Sprache, damit ein kurzes Raeuspern/
        Atmen nicht sofort unterbricht). Schwelle standardmaessig hoeher als
        bei record_until_silence, da waehrend TTS abspielt auch die eigene
        Stimme aus den Lautsprechern leise ins Mikro einstreuen kann (kein
        Echo-Cancelling in dieser einfachen Energie-Erkennung) — auf dem
        echten PC ggf. per conversation.interrupt_energy_threshold anpassen.
        Fehler (z.B. Mikro schon durch einen anderen Stream belegt) werden
        abgefangen: kein Barge-in fuer diese eine Ausgabe, aber kein Absturz
        (Architektur-Regel 4) — main.py spricht die Ausgabe dann normal zu Ende."""
        frame_samples = int(SAMPLE_RATE * self._FRAME_MS / 1000)
        try:
            run = 0
            with sd.InputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=frame_samples
            ) as stream:
                while not interrupt_event.is_set():
                    if stop_flag and stop_flag():
                        return
                    frame, _overflow = stream.read(frame_samples)
                    frame = frame.flatten()
                    energy = float(np.sqrt(np.mean(np.square(frame)))) if frame.size else 0.0
                    if energy >= energy_threshold:
                        run += 1
                        if run >= sustained_frames:
                            interrupt_event.set()
                            return
                    else:
                        run = 0
        except Exception as e:
            logger.warning(f"Unterbrechungs-Erkennung fehlgeschlagen ({e}) — kein Barge-in fuer diese Ausgabe.")


if __name__ == "__main__":
    # Direkter Test ohne Mikrofon: erzeugt via pyttsx3 eine Test-WAV und transkribiert sie.
    import pyttsx3

    test_wav = get_root_dir() / "outputs" / "stt_test.wav"
    test_wav.parent.mkdir(parents=True, exist_ok=True)
    test_text = "Hallo Trinity, das ist ein Test der Spracherkennung."

    engine = pyttsx3.init()
    engine.save_to_file(test_text, str(test_wav))
    engine.runAndWait()

    svc = STTService()
    result = svc.transcribe_file(str(test_wav))
    print(f"Erwartet : {test_text}")
    print(f"Erkannt  : {result}")
