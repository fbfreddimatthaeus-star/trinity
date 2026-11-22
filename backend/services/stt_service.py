"""
STTService — der EINZIGE Ort im Projekt, der Mikrofon-Aufnahme/Transkription
macht (analog Regel 1/2, hier für Spracheingabe).

- `record_until_silence()`: nimmt auf bis `silence_seconds` Stille erkannt
  wird (einfache RMS-Energie-Schwellwert-Erkennung, kein zusätzliches
  VAD-Modell nur für den Aufnahme-Stopp nötig). `max_utterance_seconds` als
  Sicherheitsnetz, `no_speech_timeout_seconds` lässt die Funktion mit ""
  zurückkehren wenn niemand redet (Voice Loop hört einfach weiter zu).
- `transcribe()`: faster-whisper mit `vad_filter=True` (Silero-VAD) gegen
  Halluzinationen bei Stille/Rauschen.
- `monitor_for_interrupt()`: paralleler, reiner Energie-Check (kein Whisper)
  während Trinity spricht, für Barge-in.

Kein Absturz wenn kein Mikrofon vorhanden ist (Regel 10) — alle Methoden
fangen `sounddevice`-Fehler ab und geben leere/neutrale Ergebnisse zurück.
"""
from __future__ import annotations

import logging
import threading
import time

import numpy as np

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.stt_service")

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = int(SAMPLE_RATE * FRAME_MS / 1000)

# Virtuelle "Standardgerät"-Einträge von Windows — der Wizard bietet dafür
# eine eigene Zeile "Standard-Mikrofon (Windows)" an, sie hier zusätzlich zu
# listen wäre nur Verwirrung (dasselbe Gerät unter drei Namen).
_VIRTUAL_INPUT_PREFIXES = ("microsoft soundmapper", "primärer soundaufnahmetreiber", "primary sound capture")
# 2026-11-22 (Stimme): dasselbe für Ausgabegeräte — die Weiterleitung aufs Windows-Standardgerät heißt im Panel
# „Windows-Standard“ (TTSService nutzt dafür den Soundmapper, siehe tts_service.output_device_index)
_VIRTUAL_OUTPUT_PREFIXES = ("microsoft soundmapper", "primärer soundtreiber", "primary sound driver")


def list_input_devices() -> list[dict]:
    """Beta 1.2 (Setup-Wizard, Mikrofon-Dropdown): echte Eingabegeräte als
    [{'name', 'index', 'default'}]. Nur die Standard-Host-API (unter Windows
    MME) — sounddevice listet dasselbe Mikrofon sonst einmal je Host-API
    (MME/DirectSound/WASAPI/WDM-KS, real 9 Einträge für ein einziges Headset).
    Nach Namen dedupliziert. Leere Liste bei jedem Fehler (Regel 4/10)."""
    return list_audio_devices("input")


def list_audio_devices(direction: str = "input") -> list[dict]:
    """list_input_devices() für "input" oder "output" (2026-11-22: Ausgabegerät der Stimme)."""
    channels = f"max_{direction}_channels"
    virtual = _VIRTUAL_INPUT_PREFIXES if direction == "input" else _VIRTUAL_OUTPUT_PREFIXES
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        default_api = sd.default.hostapi
        try:
            default_index = sd.query_hostapis(default_api).get(f"default_{direction}_device", -1)
        except Exception:  # noqa: BLE001
            default_index = -1
    except Exception as exc:  # noqa: BLE001
        logger.warning("Audio-Geräteliste nicht verfügbar: %s", exc)
        return []

    # MME kürzt Namen auf 31 Zeichen ("Mikrofon (G435 Wireless Gaming"); die
    # anderen Host-APIs kennen den vollen Namen. Für die ANZEIGE (und den
    # gespeicherten Wert, resolve_input_device() gleicht per Präfix ab) wird
    # der volle Name bevorzugt.
    all_input_names = [
        str(d.get("name", "")).strip() for d in devices if d.get(channels, 0) > 0
    ]

    def _full_name(name: str) -> str:
        if len(name) < 30:
            return name
        longer = [n for n in all_input_names if len(n) > len(name) and n.startswith(name)]
        return max(longer, key=len) if longer else name

    result: list[dict] = []
    seen: set[str] = set()
    for index, device in enumerate(devices):
        if device.get(channels, 0) <= 0 or device.get("hostapi") != default_api:
            continue
        name = str(device.get("name", "")).strip()
        if not name or name.lower().startswith(virtual):
            continue
        name = _full_name(name)
        if name in seen:
            continue
        seen.add(name)
        result.append({"name": name, "index": index, "default": index == default_index})
    return result


def resolve_input_device(name: str | None) -> int | None:
    """`stt.input_device` (Gerätename aus dem Wizard) -> sounddevice-Index.
    None/leer = Windows-Standardgerät. Ein gespeicherter Name, der nicht mehr
    existiert (Headset abgesteckt), fällt mit Warnung auf das Standardgerät
    zurück statt die Aufnahme zu verhindern. Namen statt Indizes, weil sich
    Indizes nach Neustart/Umstecken verschieben."""
    return resolve_audio_device(name, "input")


def resolve_audio_device(name: str | None, direction: str = "input") -> int | None:
    """resolve_input_device() für "input" oder "output" (2026-11-22: Ausgabegerät der Stimme)."""
    if not name or not str(name).strip():
        return None
    wanted = str(name).strip()
    devices = list_audio_devices(direction)
    for entry in devices:
        if entry["name"] == wanted:
            return entry["index"]
    for entry in devices:  # MME kürzt lange Namen auf 31 Zeichen
        if entry["name"].startswith(wanted) or wanted.startswith(entry["name"]):
            return entry["index"]
    logger.warning("Konfiguriertes %s '%s' nicht gefunden — nutze das Windows-Standardgerät",
                   "Mikrofon" if direction == "input" else "Ausgabegerät", wanted)
    return None


def probe_input_device(name: str | None = None) -> bool:
    """Beta 1.3/2.2: lässt sich ein Eingabestream tatsächlich öffnen? Zuverlässiger
    als query_devices() — Windows listet auch ohne Mikrofon virtuelle
    Eingabegeräte, nur das Öffnen scheitert dann."""
    try:
        import sounddevice as sd

        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", device=resolve_input_device(name)):
            return True
    except Exception as exc:  # noqa: BLE001
        logger.debug("Mikrofon-Probe fehlgeschlagen: %s", exc)
        return False


class STTService:
    def __init__(self, settings: dict):
        self.model_size = cfg_get(settings, "stt.model", "medium")
        self.device = cfg_get(settings, "stt.device", "cpu")
        self.silence_seconds = cfg_get(settings, "stt.silence_seconds", 1.5)
        self.max_utterance_seconds = cfg_get(settings, "stt.max_utterance_seconds", 20)
        self.no_speech_timeout_seconds = cfg_get(settings, "stt.no_speech_timeout_seconds", 30)
        self.energy_threshold = cfg_get(settings, "stt.energy_threshold", 0.02)
        self.interrupt_energy_threshold = cfg_get(settings, "stt.interrupt_energy_threshold", 0.035)
        # Silero-VAD-Schwelle (0-1) für faster-whisper's internen vad_filter
        # (Phase 7.1.3) — getrennt von energy_threshold oben: energy_threshold
        # entscheidet auf rohem RMS-Pegel, WANN record_until_silence() die
        # Aufnahme beendet; vad_threshold entscheidet, welche der
        # aufgenommenen Frames Whisper beim Transkribieren als "Sprache"
        # zählt (gegen Halluzinationen bei Restrauschen). 0.5 ist
        # faster-whisper/Silero's eigener Standardwert (VadOptions()).
        self.vad_threshold = cfg_get(settings, "stt.vad_threshold", 0.5)
        # Fähigkeiten-Test 2026-10-28 (echt): „Hallo Trinity“ kam als „Trinitill“ an. Ein Hotword hilft Whisper beim
        # Namen und erfand in sechs Probesätzen nichts dazu; leer = aus (Regel 9).
        self.hotwords = str(cfg_get(settings, "stt.hotwords", "Trinity") or "").strip()
        # 2026-10-22 (Nutzer: "ich rede auf Englisch", Ziel-Architektur: Deutsch/Englisch): "auto" lässt
        # faster-whisper die Sprache erkennen, aber nur unter `stt.languages` — die erste ist der Standard und
        # gewinnt, wenn die Erkennung unsicher ist (kurze Wörter wie "Ja"). "de"/"en" legt die Sprache fest.
        self.language = str(cfg_get(settings, "stt.language", "auto") or "auto").strip().lower()
        languages = cfg_get(settings, "stt.languages", ["de", "en"])
        self.languages = [str(x).strip().lower() for x in languages if str(x).strip()] \
            if isinstance(languages, list) else []
        self.languages = self.languages or ["de", "en"]
        self.language_min_confidence = float(cfg_get(settings, "stt.language_min_confidence", 0.5))
        self.last_language: str | None = None
        # Beta 1.2: im Wizard gewähltes Mikrofon (None = Windows-Standard).
        self.input_device_name = cfg_get(settings, "stt.input_device", None)
        # Beta 1.3: konnte der letzte Aufnahmeversuch überhaupt einen Stream
        # öffnen? None = noch nie versucht. TrinityCore nutzt das, um "kein
        # Mikrofon" von "niemand hat gesprochen" zu unterscheiden — beides
        # liefert leeres Audio.
        self.input_available: bool | None = None

        self._whisper_model = None
        self._whisper_lock = threading.Lock()

    # ------------------------------------------------------------------
    def is_model_loaded(self) -> bool:
        """Für den Service-Status-Broadcast der TrinityOS Display (Whisper-
        Statuszeile) — rein lesend, lädt das Modell nicht selbst nach."""
        return self._whisper_model is not None

    def unload_model(self) -> None:
        """Gibt Whisper frei (2026-10-27: nach einer Audiodatei im Chat, wenn kein Voice Loop läuft — medium auf dem
        Prozessor belegt ~3 GB). Beim nächsten transcribe() wird es neu geladen."""
        with self._whisper_lock:
            if self._whisper_model is not None:
                self._whisper_model = None
                import gc

                gc.collect()
                logger.info("faster-whisper Modell entladen")

    def _ensure_model_loaded(self):
        if self._whisper_model is not None:
            return self._whisper_model
        with self._whisper_lock:
            if self._whisper_model is None:
                from faster_whisper import WhisperModel

                logger.info("Lade faster-whisper Modell '%s' (Gerät: %s)...", self.model_size, self.device)
                self._whisper_model = WhisperModel(self.model_size, device=self.device)
            return self._whisper_model

    def _device(self) -> int | None:
        return resolve_input_device(self.input_device_name)

    @staticmethod
    def _rms(frame: np.ndarray) -> float:
        if frame.size == 0:
            return 0.0
        return float(np.sqrt(np.mean(np.square(frame))))

    # ------------------------------------------------------------------
    def record_until_silence(self, abort_check=None) -> np.ndarray:
        """
        Nimmt Audio auf bis silence_seconds Stille NACH erkannter Sprache
        auftritt. Gibt ein float32-Array zurück (leer, falls nie Sprache
        erkannt wurde -> Aufrufer interpretiert das als "nichts gesagt").

        `abort_check` (Beta 2.1): optionaler Callable ohne Argumente. Liefert er
        True, BEVOR Sprache erkannt wurde, endet die Aufnahme sofort mit leerem
        Ergebnis — so muss eine anstehende Ansage (z.B. die Begrüßung) nicht bis
        zu no_speech_timeout_seconds (30s) warten, und Trinity spricht nie in ihr
        eigenes offenes Mikrofon hinein.
        """
        try:
            import sounddevice as sd
        except Exception as exc:  # noqa: BLE001
            logger.error("sounddevice nicht verfügbar (%s) — kein Mikrofonzugriff", exc)
            self.input_available = False
            return np.zeros(0, dtype="float32")

        frames: list[np.ndarray] = []
        speech_started = False
        silence_run = 0.0
        elapsed = 0.0
        start_time = time.monotonic()
        stream_opened = False

        try:
            with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", device=self._device()) as stream:
                stream_opened = True
                self.input_available = True
                while True:
                    frame, _ = stream.read(FRAME_SAMPLES)
                    frame = frame[:, 0]
                    energy = self._rms(frame)
                    elapsed = time.monotonic() - start_time

                    if energy >= self.energy_threshold:
                        speech_started = True
                        silence_run = 0.0
                        frames.append(frame)
                    elif speech_started:
                        silence_run += FRAME_MS / 1000
                        frames.append(frame)
                        if silence_run >= self.silence_seconds:
                            break
                    else:
                        # noch keine Sprache erkannt. Der Abbruch für eine
                        # anstehende Ansage gilt NUR hier: ein lauter Frame
                        # startet zuerst die Äußerung und wird nie abgeschnitten.
                        if abort_check is not None and abort_check():
                            return np.zeros(0, dtype="float32")
                        if elapsed >= self.no_speech_timeout_seconds:
                            return np.zeros(0, dtype="float32")

                    if speech_started and elapsed >= self.max_utterance_seconds:
                        logger.info("max_utterance_seconds erreicht — Aufnahme wird beendet")
                        break
        except Exception as exc:  # noqa: BLE001
            logger.error("Aufnahmefehler (kein Mikrofon?): %s", exc)
            if not stream_opened:
                self.input_available = False
            return np.zeros(0, dtype="float32")

        if not frames:
            return np.zeros(0, dtype="float32")
        return np.concatenate(frames)

    # ------------------------------------------------------------------
    def transcribe(self, audio: np.ndarray) -> str:
        """Text der Äußerung; die erkannte Sprache steht danach in `last_language` ("de"/"en")."""
        self.last_language = None
        if audio.size == 0:
            return ""
        try:
            model = self._ensure_model_loaded()
            fixed = self.language if self.language != "auto" else None
            extra = {"hotwords": self.hotwords} if self.hotwords else {}
            segments, info = model.transcribe(
                audio, language=fixed, vad_filter=True,
                vad_parameters={"threshold": self.vad_threshold}, **extra,
            )
            language = fixed or self._pick_language(info)
            if fixed is None and language != getattr(info, "language", None):
                # erkannt wurde eine andere Sprache (oder unsicher) — noch einmal fest in der gewählten;
                # die Segmente sind lazy, der erste Durchlauf hat also nur die Spracherkennung gekostet
                segments, info = model.transcribe(
                    audio, language=language, vad_filter=True,
                    vad_parameters={"threshold": self.vad_threshold}, **extra,
                )
            text = " ".join(seg.text.strip() for seg in segments).strip()
            self.last_language = language
            return text
        except Exception as exc:  # noqa: BLE001
            logger.error("Transkription fehlgeschlagen: %s", exc)
            return ""

    def _pick_language(self, info) -> str:
        """Erkannte Sprache, beschränkt auf `stt.languages`; unsicher -> die erste (Standard)."""
        primary = self.languages[0]
        detected = getattr(info, "language", None)
        probability = getattr(info, "language_probability", None)
        if isinstance(detected, str) and detected in self.languages and isinstance(probability, (int, float)) \
                and (detected == primary or probability >= self.language_min_confidence):
            return detected
        raw = getattr(info, "all_language_probs", None)
        probs = {str(k): float(v) for k, v in raw if isinstance(v, (int, float))} if isinstance(raw, list) else {}
        best = max(self.languages, key=lambda lang: probs.get(lang, 0.0))
        if best != primary and probs.get(best, 0.0) < self.language_min_confidence:
            return primary
        return best

    # ------------------------------------------------------------------
    def calibrate(self, seconds: float = 5.0) -> dict | None:
        """Beta 2.2 — "Mikrofon kalibrieren": misst `seconds` Sekunden lang die
        Umgebungsgeräusche (der Nutzer ist still) und leitet daraus die beiden
        Schwellen ab, statt den Tester rohe RMS-Werte in settings.json raten zu
        lassen. Median als Grundpegel (robust gegen ein kurzes Räuspern), das
        90. Perzentil fängt gelegentliche Spitzen (Lüfter, Tastatur) ab. Werden
        LIVE übernommen; TrinityCore schreibt sie zusätzlich in settings.json.
        Gibt None zurück, wenn nicht gemessen werden konnte (kein Mikrofon)."""
        try:
            import sounddevice as sd
        except Exception as exc:  # noqa: BLE001
            logger.error("Kalibrierung: sounddevice nicht verfügbar (%s)", exc)
            self.input_available = False
            return None

        levels: list[float] = []
        try:
            with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", device=self._device()) as stream:
                self.input_available = True
                end = time.monotonic() + max(0.5, seconds)
                while time.monotonic() < end:
                    frame, _ = stream.read(FRAME_SAMPLES)
                    levels.append(self._rms(frame[:, 0]))
        except Exception as exc:  # noqa: BLE001 — Regel 4/10
            logger.error("Kalibrierung fehlgeschlagen (kein Mikrofon?): %s", exc)
            self.input_available = False
            return None
        if not levels:
            return None

        ambient = float(np.median(levels))
        peak = float(np.percentile(levels, 90))
        energy = min(0.05, max(0.004, ambient * 3.0, peak * 1.5))
        interrupt = min(0.08, max(0.008, energy * 1.75))
        self.energy_threshold = energy
        self.interrupt_energy_threshold = interrupt
        logger.info(
            "Mikrofon kalibriert: Umgebung %.4f, energy_threshold %.4f, interrupt_energy_threshold %.4f",
            ambient, energy, interrupt,
        )
        return {"ambient": ambient, "energy_threshold": energy, "interrupt_energy_threshold": interrupt}

    # ------------------------------------------------------------------
    def monitor_for_interrupt(self, stop_event: threading.Event) -> threading.Event:
        """
        Startet im Hintergrund einen zweiten Mikro-Stream (nur Energie, kein
        Whisper), der `interrupt_event` setzt sobald 5 aufeinanderfolgende
        laute Frames (~150ms) erkannt werden. `stop_event` beendet den
        Monitor sauber (z.B. wenn Trinity fertig gesprochen hat).
        """
        interrupt_event = threading.Event()

        def _run():
            try:
                import sounddevice as sd
            except Exception as exc:  # noqa: BLE001
                logger.debug("Interrupt-Monitor: sounddevice nicht verfügbar: %s", exc)
                return

            loud_streak = 0
            try:
                with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", device=self._device()) as stream:
                    while not stop_event.is_set():
                        frame, _ = stream.read(FRAME_SAMPLES)
                        energy = self._rms(frame[:, 0])
                        if energy >= self.interrupt_energy_threshold:
                            loud_streak += 1
                            if loud_streak >= 5:
                                interrupt_event.set()
                                return
                        else:
                            loud_streak = 0
            except Exception as exc:  # noqa: BLE001
                logger.debug("Interrupt-Monitor beendet: %s", exc)

        threading.Thread(target=_run, daemon=True).start()
        return interrupt_event
