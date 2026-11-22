"""
TTSService — der EINZIGE Ort im Projekt, der Sprachausgabe erzeugt
(Architektur-Regel 2). Niemand sonst importiert TTS/pyttsx3 direkt.

Kette (Stand 2026-10-31, CLAUDE.md „TTS — Stimmen“): deutsche Antworten über `tts.engine` — Standard pyttsx3
(Windows-Stimme), optional kokoro oder XTTS v2 (auf diesem PC nur auf dem Prozessor, ~20 s je Antwort); englische
Antworten über kokoro (`tts.english_engine`, Stimme `tts.kokoro.voice_en`, Standard af_heart). Danach pyttsx3, dann
still (Regel 4/10: kein Absturz, auch wenn eine Engine fehlt). Früher war XTTS v2 auf der GPU primär — der Absatz zu
Phase 7.1.1 unten erklärt, warum daraus nichts wurde.

Linie Z, Schritt 2 (2026-10-21, Ziel-Architektur): `tts.engine = "kokoro"` — kokoro-onnx (82M, ONNX auf
dem Prozessor) -> pyttsx3 -> still. Satzweise: während ein Satz spielt, wird der nächste schon erzeugt
(erster Ton schnell, Unterbrechung sofort). Stimme = Name aus der Stimmen-Datei (`tts.kokoro.voice`) oder
ein Pfad zu einer eigenen Stil-Datei (.npy, z.B. die deutsche Thorsten-Stimme).

Phase 7.1.1 (real getestet, siehe STATUS.md): auf dieser Maschine liefert
`pip show torch` einen "+cpu"-Build (torch.cuda.is_available() == False,
0 Geräte) — PyTorch hat unter Windows keine offiziellen ROCm/HIP-Wheels für
AMD-GPUs, obwohl Ollama dieselbe RX 6800 XT über seinen eigenen, komplett
separaten HIP-Runtime-Bundle sehr wohl nutzt (bestätigt: `size_vram` in
`ollama ps` zeigt volle GPU-Residenz). Beide Fakten schließen sich nicht
aus — es sind zwei unabhängige Software-Stacks. `_select_device()` prüft das
zur Laufzeit selbst (kein hartkodiertes "geht nicht") und fällt automatisch
auf CPU zurück, sobald entweder keine CUDA/ROCm-GPU sichtbar ist ODER Ollama
gerade ein Modell geladen hat (VRAM-Management, Phase 7.2.8).

`speak()` ist unterbrechbar: übergib ein `threading.Event`, das gesetzt wird
sobald Sprache erkannt wird (siehe STTService.monitor_for_interrupt) — die
Wiedergabe bricht dann sofort ab und `speak()` liefert `False` zurück statt
`True`. Das `tts_done`-WebSocket-Event wird bewusst NICHT hier, sondern vom
aufrufenden Orchestrator/Core gesendet (TTSService kennt keine WebSockets,
Regel 2 bleibt sauber getrennt von der Transport-Schicht).
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from backend.services import language, piper_voices
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.tts_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PRONUNCIATION_MAP_PATH = PROJECT_ROOT / "config" / "pronunciation_map.json"


_MD_HEADER_RE = re.compile(r"^#{1,6}\s*", re.MULTILINE)
_MD_BULLET_RE = re.compile(r"^\s*[-*+]\s+", re.MULTILINE)
_MD_NUMBERED_RE = re.compile(r"^\s*\d+[.)]\s+", re.MULTILINE)
# Bold zuerst (** / __), danach Italic — beide nur bei direkt anliegendem
# Text ohne Leerzeichen (kein "\s" direkt hinter dem öffnenden bzw. vor dem
# schließenden Marker). Ohne diese Einschränkung frisst die Regex echte
# Multiplikationszeichen in Zahlenausdrücken wie "1 * 4 + 0 * 2" (real
# reproduziert: wurde zu "1  4 + 0" statt unverändert zu bleiben) — Sternchen
# als Emphase stehen nie direkt neben einem Leerzeichen, Multiplikation fast
# immer. Einzelnes "_" wird bewusst NICHT angefasst (kommt zu häufig in
# Bezeichnern wie "two_stage_enabled" vor, um sicher zu sein).
_MD_BOLD_RE = re.compile(r"(\*\*|__)(?!\s)(.+?)(?<!\s)\1")
_MD_ITALIC_RE = re.compile(r"\*(?!\s)([^*\n]+?)(?<!\s)\*")
_MD_CODE_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)
_MD_INLINE_CODE_RE = re.compile(r"`([^`]*)`")
# Tagestest 2026-10-29: identity.md bittet um SSML-Pausen, keine der Engines (pyttsx3, kokoro, XTTS) kennt SSML
_SSML_TAG_RE = re.compile(r"<break\b[^>]*>", re.IGNORECASE)


def _strip_markdown_for_speech(text: str) -> str:
    """
    Defensiver zweiter Filter: entfernt übrig gebliebenes Markdown, falls das
    LLM die VOICE_STYLE_INSTRUCTION (siehe main.py) nicht vollständig
    befolgt hat — real beobachtet bei einer ausführlichen Two-Stage-
    Antwort (Überschriften, nummerierte Listen). Wird laut vorgelesen, muss
    also reiner Fließtext sein.
    """
    text = _MD_CODE_BLOCK_RE.sub(" ", text)
    text = _SSML_TAG_RE.sub(" ", text)
    text = _MD_INLINE_CODE_RE.sub(r"\1", text)
    text = _MD_HEADER_RE.sub("", text)
    text = _MD_BULLET_RE.sub("", text)
    text = _MD_NUMBERED_RE.sub("", text)
    text = _MD_BOLD_RE.sub(r"\2", text)
    text = _MD_ITALIC_RE.sub(r"\1", text)
    return text


def _load_pronunciation_map() -> dict[str, str]:
    try:
        return json.loads(PRONUNCIATION_MAP_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("pronunciation_map.json konnte nicht geladen werden: %s", exc)
        return {}


# Phase 7.2.7: liegt hier eine Referenz-Aufnahme, wird sie automatisch fürs
# Stimm-Klonen genutzt, auch OHNE dass tts.speaker_wav in settings.json
# gesetzt ist ("falls vorhanden -> aktivieren, falls nicht -> Standardstimme,
# kein Fehler"). Ein explizit gesetztes tts.speaker_wav hat weiterhin Vorrang
# (siehe __init__). Ordner laut CLAUDE.md "Ordnerstruktur".
DEFAULT_REFERENCE_WAV = "electron/assets/voices/reference.wav"

# Linie Z2: kokoro-onnx-Dateien (nicht in Git, .tts_models/ ist ignoriert und nie im Codebase-RAG).
KOKORO_DEFAULT_MODEL = ".tts_models/kokoro/kokoro-v1.0.onnx"
KOKORO_DEFAULT_VOICES = ".tts_models/kokoro/voices-v1.0.bin"
KOKORO_DEFAULT_VOICE = ".tts_models/kokoro-thorsten/thorsten.npy"
KOKORO_DEFAULT_VOICE_EN = "af_heart"     # beste englische Stimme der kokoro-v1.0-Liste (Note A)
_SENTENCE_END_RE = re.compile(r"(?<=[.!?…])\s+(?=\S)")

# Anhang D.7 (2026-11-09): Stimme im Setup — Tempo und Tonhöhe als feste Stufen. Die Tonhöhe kann nur die
# Windows-Stimme (SAPI-XML im Worker), kokoro bekommt nur das Tempo. Englisch: weibliche oder männliche kokoro-Stimme.
RATES = {"langsam": -2, "normal": 0, "schnell": 2}
KOKORO_SPEED = {"langsam": 0.9, "normal": 1.0, "schnell": 1.15}
PITCHES = {"tief": -5, "normal": 0, "hoch": 5}
ENGLISH_VOICES = {"af_heart": "weiblich", "am_michael": "männlich"}
SAPI_TOKENS = r"SOFTWARE\Microsoft\Speech\Voices\Tokens"


def list_windows_voices() -> list[dict]:
    """Die Windows-Desktop-Stimmen (SAPI5) aus der Registry — nur diese kann der Worker sprechen. Kein COM, kein Ton."""
    try:
        import winreg
    except ImportError:
        return []
    voices: list[dict] = []
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            key = winreg.OpenKey(root, SAPI_TOKENS)
        except OSError:
            continue
        with key:
            index = 0
            while True:
                try:
                    token = winreg.EnumKey(key, index)
                except OSError:
                    break
                index += 1
                try:
                    with winreg.OpenKey(key, token + r"\Attributes") as attrs:
                        values = {}
                        for name in ("Name", "Language", "Gender"):
                            try:
                                values[name] = str(winreg.QueryValueEx(attrs, name)[0])
                            except OSError:
                                values[name] = ""
                except OSError:
                    continue
                try:
                    lcid = int(values["Language"].split(";")[0], 16)
                except ValueError:
                    lcid = 0
                if any(v["id"] == token for v in voices):
                    continue
                voices.append({"id": token, "name": values["Name"] or token,
                               "lang": {0x07: "de", 0x09: "en"}.get(lcid & 0x3FF, ""),
                               "gender": values["Gender"].lower()})
    return voices


def _split_sentences(text: str, max_chars: int = 400) -> list[str]:
    """Sätze für die satzweise Ausgabe; sehr lange Sätze an Kommas geteilt (kokoro liest höchstens
    ~510 Laut-Token am Stück)."""
    parts: list[str] = []
    for sentence in _SENTENCE_END_RE.split(text.strip()):
        sentence = sentence.strip()
        while len(sentence) > max_chars:
            cut = sentence.rfind(", ", 0, max_chars)
            cut = cut + 1 if cut > 0 else max_chars
            parts.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            parts.append(sentence)
    return parts


def output_device_index(name: str | None) -> int | None:
    """2026-11-22 (Nutzer: „ich kann Trinity nicht hören“): `tts.output_device` -> sounddevice-Index. Ein Name wird
    wie beim Mikrofon aufgelöst. Leer (oder ein abgestecktes Gerät) = Windows-Standard über den MME-Soundmapper: der
    folgt dem Standardgerät beim Öffnen jedes Streams. device=None nimmt dagegen das Gerät, das beim Start Standard
    war (PortAudio merkt es sich) — real gefunden: Trinity sprach weiter ins Headset, die Windows-Stimme woanders."""
    from backend.services.stt_service import resolve_audio_device

    index = resolve_audio_device(name, "output")
    if index is not None:
        return index
    try:
        import sounddevice as sd

        for i, device in enumerate(sd.query_devices()):
            if (device.get("max_output_channels", 0) > 0 and device.get("hostapi") == sd.default.hostapi
                    and str(device.get("name", "")).lower().startswith(("microsoft soundmapper", "microsoft sound mapper"))):
                return i
    except Exception as exc:  # noqa: BLE001 — Regel 10: ohne Audio bleibt es beim Standard von PortAudio
        logger.debug("Soundmapper nicht gefunden: %s", exc)
    return None


def _add_ffmpeg_dll_search_dirs() -> None:
    """Python 3.8+ durchsucht unter Windows PATH NICHT mehr automatisch nach
    Abhängigkeiten geladener DLLs (nur noch os.add_dll_directory()-Einträge,
    das Verzeichnis der DLL selbst, System32 oder das Programmverzeichnis) —
    torchcodec (entschlüsselt speaker_wav fürs Stimm-Klonen, siehe
    _speak_xtts()) hängt von den FFmpeg-Shared-DLLs (avcodec/avutil/...) ab,
    die zwar per PATH auffindbar sind, aber ohne diesen Aufruf trotzdem nicht
    geladen werden können. Real reproduziert: `ctypes`/`torch.ops.load_library`
    scheiterte mit "Could not find module libtorchcodec_core9.dll (or one of
    its dependencies)", obwohl `where.exe avcodec-63.dll` das FFmpeg-Verzeichnis
    korrekt fand — ein reines Windows/Python-DLL-Suchpfad-Detail, kein kaputtes
    FFmpeg. Regel 4: jeder Eintrag einzeln versucht, ein ungültiger/nicht
    hinzufügbarer Pfad darf die übrigen nicht verhindern; auf Nicht-Windows
    existiert os.add_dll_directory nicht -> stiller No-Op."""
    add_dir = getattr(os, "add_dll_directory", None)
    if add_dir is None:
        return
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if entry and os.path.isdir(entry):
            try:
                add_dir(entry)
            except OSError:
                pass


class TTSService:
    def __init__(self, settings: dict, local_llm_service=None):
        # "xtts" (Standard, Produktion) oder "pyttsx3" (schnelles Testen ohne
        # ~2GB-Modell-Ladezeit) — vorher totes Feld, hier erstmals ausgelesen.
        self.engine = cfg_get(settings, "tts.engine", "piper")   # Anhang D.7: Piper ist Standard (09.11.)
        self.language = cfg_get(settings, "tts.language", "de")
        self.speaker = cfg_get(settings, "tts.speaker", "Ana Florence")
        self.speaker_wav = cfg_get(settings, "tts.speaker_wav", None)
        if not self.speaker_wav and (PROJECT_ROOT / DEFAULT_REFERENCE_WAV).exists():
            logger.info(
                "tts.speaker_wav nicht gesetzt, aber %s gefunden — Stimm-Klonen "
                "automatisch aktiviert (Phase 7.2.7)", DEFAULT_REFERENCE_WAV,
            )
            self.speaker_wav = DEFAULT_REFERENCE_WAV
        self.requested_device = cfg_get(settings, "tts.device", "cuda")
        # Phase 7.2.8 VRAM-Management: optionale Referenz auf LocalLLMService,
        # damit XTTS weiß ob Ollama gerade ein Modell geladen hat (siehe
        # _select_device()). None (z.B. in Tests) -> Gerätewahl richtet sich
        # nur nach tts.device/Torch-Verfügbarkeit, kein Fehler (Regel 4).
        self._local_llm = local_llm_service

        # Linie Z2: kokoro-onnx — Pfade relativ zum Projekt, alles in settings.json einstellbar.
        self.kokoro_model_path = cfg_get(settings, "tts.kokoro.model_path", KOKORO_DEFAULT_MODEL)
        self.kokoro_voices_path = cfg_get(settings, "tts.kokoro.voices_path", KOKORO_DEFAULT_VOICES)
        self.kokoro_voice = cfg_get(settings, "tts.kokoro.voice", KOKORO_DEFAULT_VOICE)
        self.kokoro_lang = cfg_get(settings, "tts.kokoro.lang", "de")
        # 2026-10-22 (Nutzer: "ich rede auf Englisch"): englische Antworten mit einer englischen kokoro-Stimme
        # aus voices-v1.0.bin (gemessen deutlich verständlicher als die deutsche Windows-Stimme auf Englisch);
        # "same" = wie tts.engine. Deutsche Antworten bleiben bei tts.engine.
        self.english_engine = str(cfg_get(settings, "tts.english_engine", "kokoro") or "same").strip().lower()
        self.kokoro_voice_en = cfg_get(settings, "tts.kokoro.voice_en", KOKORO_DEFAULT_VOICE_EN)
        self.kokoro_lang_en = cfg_get(settings, "tts.kokoro.lang_en", "en-us")
        # Sprache des laufenden Gesprächs (TrinityCore.process_turn) — gilt, wenn eine Antwort zu kurz ist, um
        # ihre Sprache selbst zu zeigen; eindeutig deutsche Texte (Ansagen) bleiben trotzdem deutsch
        self.turn_language: str | None = None
        try:
            self.kokoro_speed = float(cfg_get(settings, "tts.kokoro.speed", 1.0))
        except (TypeError, ValueError):
            self.kokoro_speed = 1.0
        # Anhang D.7 (Nutzer-Entscheidung 2026-11-09): Piper ist Standard für Deutsch, Windows-Stimme der Rückfall
        self.piper_voice = piper_voices.DEFAULT_VOICE
        self.missing_voice: str | None = None       # 2026-11-12: Sprache, für die zuletzt keine Stimme da war
        # 2026-11-22: Ausgabegerät (Name, leer = Windows-Standard), live gesetzt vom Settings-Panel
        self.output_device = str(cfg_get(settings, "tts.output_device", "") or "")
        self._output_resolved: tuple[str, int | None] | None = None
        self._piper = None
        self._piper_loaded_voice = None
        self._piper_lock = threading.Lock()
        self.apply_voice(cfg_get(settings, "tts", {}) or {})
        self._kokoro = None
        self._kokoro_style = None
        self._kokoro_lock = threading.Lock()
        self._kokoro_load_attempted = False

        self._xtts_model = None
        self._xtts_lock = threading.Lock()
        self._xtts_load_attempted = False
        self._xtts_device = "cpu"
        # Beta 1.6: bis zu diesem time.monotonic()-Zeitpunkt erzwingt
        # force_cpu() das CPU-Gerät (bei knappem RAM, siehe memory_guard.py).
        self._force_cpu_until = 0.0
        # Beta 2.3: TrinityCore hängt hier einen Callback (code, **details) ein.
        # "tts_slow" = XTTS synthetisiert gerade auf dem Prozessor (mehrere
        # Sekunden pro Satz) — der Nutzer soll wissen, warum es dauert.
        self.on_event = None

        self._pronunciation_map = _load_pronunciation_map()
        # längste Begriffe zuerst ersetzen (z.B. "Update-Loop" vor "Update"),
        # Wortgrenzen-Regex damit "Browser" nicht auch in "Browserleiste" greift
        self._pronunciation_patterns = [
            (re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE), replacement)
            for term, replacement in sorted(
                self._pronunciation_map.items(), key=lambda kv: -len(kv[0])
            )
        ]

    def apply_voice(self, tts: dict) -> None:
        """Anhang D.7: Stimme, Tempo, Tonhöhe — beim Start aus settings.json und live für „Probe sprechen“.
        Unbekannte Werte werden zum Standard, die Stimme nur als SAPI-Token-Name (kein Pfad, kein XML)."""
        voice = str(tts.get("voice_de") or "")
        self.voice_de = voice if re.fullmatch(r"[A-Za-z0-9_.\-]{1,80}", voice) else ""
        self.rate = tts.get("rate") if tts.get("rate") in RATES else "normal"
        self.pitch = tts.get("pitch") if tts.get("pitch") in PITCHES else "normal"
        voice_en = (tts.get("kokoro") or {}).get("voice_en") if isinstance(tts.get("kokoro"), dict) else None
        if voice_en in ENGLISH_VOICES:
            self.kokoro_voice_en = voice_en
        piper_voice = (tts.get("piper") or {}).get("voice") if isinstance(tts.get("piper"), dict) else None
        if piper_voice in piper_voices.VOICES:
            self.piper_voice = piper_voice

    def engine_ready(self) -> bool | None:
        """Funktionstest im Setup (27.1 Punkt 10): lässt sich die gewählte deutsche Stimme laden? None = nicht
        geprüft, XTTS lädt rund 2 GB. Die Windows-Stimme gilt als bereit, sie ist der Rückfall jeder Engine."""
        if self.engine == "piper":
            return self._ensure_piper_loaded()
        if self.engine == "kokoro":
            return self._ensure_kokoro_loaded()
        if self.engine == "xtts":
            return None
        return True

    def _sapi_params(self) -> dict:
        return {"voice": self.voice_de, "rate": RATES[self.rate], "pitch": PITCHES[self.pitch]}

    def _apply_pronunciation_map(self, text: str) -> str:
        for pattern, replacement in self._pronunciation_patterns:
            text = pattern.sub(replacement, text)
        return text

    # ------------------------------------------------------------------
    # kokoro-onnx (Linie Z2)
    # ------------------------------------------------------------------
    @staticmethod
    def _project_path(value: str) -> Path:
        path = Path(value)
        return path if path.is_absolute() else PROJECT_ROOT / path

    def _ensure_kokoro_loaded(self) -> bool:
        if self._kokoro is not None:
            return True
        if self._kokoro_load_attempted:
            return False
        with self._kokoro_lock:
            if self._kokoro is not None:
                return True
            if self._kokoro_load_attempted:
                return False
            self._kokoro_load_attempted = True
            model, voices = self._project_path(self.kokoro_model_path), self._project_path(self.kokoro_voices_path)
            if not model.is_file() or not voices.is_file():
                logger.warning("kokoro: Modelldateien fehlen (%s, %s) — Fallback pyttsx3", model, voices)
                return False
            try:
                from kokoro_onnx import Kokoro

                started = time.monotonic()
                engine = Kokoro(str(model), str(voices))
                voice = str(self.kokoro_voice or "")
                if voice.lower().endswith(".npy"):
                    import numpy as np

                    try:
                        self._kokoro_style = np.load(self._project_path(voice)).astype("float32")
                    except (OSError, ValueError) as exc:     # Englisch geht trotzdem (Stimme aus voices-v1.0.bin)
                        logger.warning("kokoro: Stil-Datei %s nicht lesbar (%s)", voice, exc)
                self._kokoro = engine
                logger.info("kokoro geladen in %.1f s (Stimme %s, Sprache %s)", time.monotonic() - started,
                            voice, self.kokoro_lang)
                return True
            except Exception as exc:  # noqa: BLE001 — Regel 4/10: fehlendes Paket/kaputte Datei -> Fallback
                logger.warning("kokoro nicht verfügbar (%s) — Fallback pyttsx3", exc)
                return False

    def _kokoro_synth(self, sentence: str, english: bool = False):
        if english:
            return self._kokoro.create(sentence, voice=self.kokoro_voice_en, speed=self.kokoro_speed * KOKORO_SPEED[self.rate],
                                       lang=self.kokoro_lang_en)
        voice = self._kokoro_style if self._kokoro_style is not None else self.kokoro_voice
        return self._kokoro.create(sentence, voice=voice, speed=self.kokoro_speed * KOKORO_SPEED[self.rate],
                                   lang=self.kokoro_lang)

    def _speak_kokoro(self, text: str, interrupt_event: threading.Event | None, english: bool = False) -> bool:
        if not self._ensure_kokoro_loaded():
            raise RuntimeError("kokoro nicht verfügbar")
        return self._speak_sentences(text, interrupt_event, lambda sentence: self._kokoro_synth(sentence, english),
                                     "kokoro")

    # ------------------------------------------------------------------
    # Piper (sherpa-onnx), Anhang D.7
    # ------------------------------------------------------------------
    def _ensure_piper_loaded(self, voice: str | None = None) -> bool:
        """`voice`: eine bestimmte Stimme (2026-11-12, andere Sprachen), sonst die deutsche aus den Einstellungen."""
        voice = voice or self.piper_voice
        if self._piper is not None and self._piper_loaded_voice == voice:
            return True
        with self._piper_lock:
            if self._piper is not None and self._piper_loaded_voice == voice:
                return True
            if not piper_voices.installed(voice):
                logger.warning("Piper: Stimme %s fehlt (.tts_models/piper) — Rückfall Windows-Stimme", voice)
                return False
            try:
                import sherpa_onnx

                paths = piper_voices.files(voice)
                config = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
                    vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=str(paths["model"]), tokens=str(paths["tokens"]),
                                                               data_dir=str(paths["data_dir"])),
                    num_threads=2, provider="cpu"))
                self._piper = sherpa_onnx.OfflineTts(config)
                self._piper_loaded_voice = voice
                logger.info("Piper: Stimme %s geladen", voice)
                return True
            except Exception as exc:  # noqa: BLE001 — Regel 4: Rückfall Windows-Stimme
                logger.warning("Piper nicht ladbar (%s) — Rückfall Windows-Stimme", exc)
                self._piper = None
                return False

    def _piper_synth(self, sentence: str):
        import numpy as np

        audio = self._piper.generate(sentence, sid=0, speed=KOKORO_SPEED[self.rate])
        samples = np.asarray(audio.samples, dtype="float32")
        if samples.size == 0:
            raise RuntimeError("Piper lieferte keinen Ton")
        return samples, audio.sample_rate

    def _speak_piper(self, text: str, interrupt_event: threading.Event | None, voice: str | None = None) -> bool:
        if not self._ensure_piper_loaded(voice):
            raise RuntimeError("Piper nicht verfügbar")
        return self._speak_sentences(text, interrupt_event, self._piper_synth, "piper")

    def _speak_sentences(self, text: str, interrupt_event: threading.Event | None, synth, label: str) -> bool:
        """Satzweise erzeugen und abspielen (erster Ton nach dem ersten Satz), jederzeit unterbrechbar."""
        import queue

        sentences = _split_sentences(text)
        chunks: queue.Queue = queue.Queue(maxsize=2)
        failure: list[Exception] = []

        def produce() -> None:
            try:
                for sentence in sentences:
                    if interrupt_event is not None and interrupt_event.is_set():
                        break
                    chunks.put(synth(sentence))
            except Exception as exc:  # noqa: BLE001 — wird unten weitergereicht
                failure.append(exc)
            finally:
                chunks.put(None)

        threading.Thread(target=produce, name=f"tts-{label}", daemon=True).start()
        played = 0
        while True:
            item = chunks.get()
            if item is None:
                break
            samples, sample_rate = item
            if not self._play_interruptible(samples, sample_rate, interrupt_event):
                return False
            played += 1
        if failure and played == 0:
            raise RuntimeError(f"{label}-Synthese fehlgeschlagen: {failure[0]}")
        if failure:
            logger.warning("%s brach nach %d Sätzen ab: %s", label, played, failure[0])
        return not (interrupt_event is not None and interrupt_event.is_set())

    # ------------------------------------------------------------------
    # XTTS v2
    # ------------------------------------------------------------------
    def _ensure_xtts_loaded(self) -> bool:
        if self._xtts_model is not None:
            return True
        if self._xtts_load_attempted:
            return False
        with self._xtts_lock:
            if self._xtts_model is not None:
                return True
            if self._xtts_load_attempted:
                return False
            self._xtts_load_attempted = True
            _add_ffmpeg_dll_search_dirs()
            try:
                from TTS.api import TTS

                self._xtts_device = self._select_device()
                if self.requested_device == "cuda" and self._xtts_device == "cpu":
                    logger.warning(
                        "tts.device=cuda konfiguriert, XTTS läuft aber auf CPU (%s) — "
                        "das ist für Echtzeit spürbar langsamer.", self._cpu_reason(),
                    )
                logger.info("Lade XTTS v2 (Gerät: %s) — kann beim ersten Start ~2GB laden...", self._xtts_device)
                self._xtts_model = TTS("tts_models/multilingual/multi-dataset/xtts_v2").to(
                    self._xtts_device
                )
                logger.info("XTTS v2 geladen.")
                return True
            except Exception as exc:  # noqa: BLE001
                logger.error("XTTS v2 konnte nicht geladen werden, falle auf pyttsx3 zurück: %s", exc)
                self._xtts_model = None
                return False

    def _select_device(self) -> str:
        """
        Phase 7.1.1 + 7.2.8: welches Gerät soll XTTS JETZT nutzen?

        cpu, wenn: tts.device != "cuda" konfiguriert; ODER torch sieht keine
        CUDA/ROCm-GPU (auf dieser Windows+AMD-Maschine aktuell immer der
        Fall, siehe Moduldoc); ODER Ollama hat gerade ein Modell geladen
        (VRAM-Management — beide Prozesse sollen sich nicht dieselbe GPU
        streitig machen). Sonst cuda. Wird sowohl beim ersten Laden als auch
        vor JEDEM speak()-Aufruf neu ausgewertet (siehe _maybe_swap_device),
        damit "Ollama fertig -> XTTS zurück auf GPU" ohne manuellen Eingriff
        funktioniert.
        """
        if time.monotonic() < self._force_cpu_until:
            return "cpu"
        if self.requested_device != "cuda":
            return "cpu"
        try:
            import torch
            if not torch.cuda.is_available():
                return "cpu"
        except Exception:  # noqa: BLE001 — Regel 4: nie crashen, im Zweifel CPU
            return "cpu"
        if self._local_llm is not None:
            try:
                if self._local_llm.has_loaded_models():
                    return "cpu"
            except Exception:  # noqa: BLE001
                pass
        return "cuda"

    def force_cpu(self, seconds: float = 120.0) -> None:
        """Beta 1.6: XTTS für `seconds` Sekunden auf dem Prozessor halten (der
        MemoryGuard meldet knappen Arbeitsspeicher, während ein Ollama-Modell
        lädt). Danach entscheidet _select_device() wieder normal; ein bereits
        geladenes Modell wechselt beim nächsten speak() per _maybe_swap_device()."""
        self._force_cpu_until = time.monotonic() + max(0.0, seconds)

    def _cpu_reason(self) -> str:
        """Nur für die Log-Meldung in _ensure_xtts_loaded() — erklärt WARUM
        gerade CPU statt der konfigurierten GPU läuft."""
        try:
            import torch
            if not torch.cuda.is_available():
                return (
                    "keine kompatible GPU über torch erkannt — ROCm/AMD unter "
                    "Windows ist über offizielle PyTorch-Wheels nicht unterstützt"
                )
        except Exception:  # noqa: BLE001
            return "torch/GPU-Status konnte nicht geprüft werden"
        return "Ollama hat gerade ein Modell geladen (VRAM-Management)"

    def _maybe_swap_device(self) -> None:
        """Vor jedem speak()-Aufruf: läuft XTTS gerade auf einem anderen
        Gerät als _select_device() jetzt empfiehlt, wechselt das geladene
        Modell live rüber (torch .to() verschiebt die Gewichte, kein
        Neuladen von der Platte nötig). Auf dieser Maschine aktuell immer
        ein No-Op (self._xtts_device bleibt dauerhaft "cpu", siehe Moduldoc)
        — real gegen Mocks getestet (test_tts_service.py) und bereit für
        eine künftige GPU-fähige torch-Umgebung. Fehlschlag beim Wechsel
        (Regel 4): XTTS bleibt einfach auf dem bisherigen Gerät, kein Crash."""
        desired = self._select_device()
        if desired == self._xtts_device or self._xtts_model is None:
            return
        try:
            logger.info("VRAM-Management: XTTS wechselt von %s auf %s", self._xtts_device, desired)
            self._xtts_model.to(desired)
            self._xtts_device = desired
        except Exception as exc:  # noqa: BLE001
            logger.warning("XTTS-Gerätewechsel auf %s fehlgeschlagen, bleibe auf %s: %s", desired, self._xtts_device, exc)

    def _announce_slow(self) -> None:
        if self.on_event is None:
            return
        try:
            self.on_event("tts_slow")
        except Exception as exc:  # noqa: BLE001 — eine Meldung darf nie die Sprachausgabe verhindern
            logger.debug("on_event-Callback fehlgeschlagen: %s", exc)

    def _speak_xtts(self, text: str, interrupt_event: threading.Event | None) -> bool:
        # A3 (2026-09-26, echt gemessen): beim ersten Sprechen importiert und lädt XTTS erst
        # (~35 s auf dem Prozessor) — die Meldung muss VOR dieser Stille kommen, nicht danach.
        announced = False
        if self._xtts_model is None and not self._xtts_load_attempted and self._select_device() == "cpu":
            self._announce_slow()
            announced = True
        if not self._ensure_xtts_loaded():
            raise RuntimeError("XTTS nicht verfügbar")
        self._maybe_swap_device()
        if self._xtts_device == "cpu" and not announced:
            self._announce_slow()

        import numpy as np

        kwargs = {"text": text, "language": self.language}
        if self.speaker_wav:
            wav_path = PROJECT_ROOT / self.speaker_wav
            if wav_path.exists():
                kwargs["speaker_wav"] = str(wav_path)
            else:
                logger.warning("tts.speaker_wav=%s nicht gefunden — nutze Standardstimme", self.speaker_wav)
                kwargs["speaker"] = self.speaker
        else:
            kwargs["speaker"] = self.speaker

        samples = self._xtts_model.tts(**kwargs)
        audio = np.array(samples, dtype="float32")
        sample_rate = getattr(self._xtts_model.synthesizer, "output_sample_rate", 24000)

        return self._play_interruptible(audio, sample_rate, interrupt_event)

    # ------------------------------------------------------------------
    # Wiedergabe (unterbrechbar, für XTTS-Rohsamples)
    # ------------------------------------------------------------------
    def output_index(self) -> int | None:
        """Index des Ausgabegeräts, je eingestelltem Namen nur einmal aufgelöst (sonst je Satz eine Warnung).
        shortcut: PortAudio liest die Geräteliste nur beim Start, ein neu angestecktes Gerät braucht einen
        Backend-Neustart; erst nötig, wenn Nutzer Geräte im Betrieb wechseln (dann sd._terminate/_initialize)."""
        name = self.output_device
        if self._output_resolved is None or self._output_resolved[0] != name:
            self._output_resolved = (name, output_device_index(name))
            logger.info("Sprachausgabe über: %s (Index %s)", name or "Windows-Standard", self._output_resolved[1])
        return self._output_resolved[1]

    def _play_interruptible(self, audio, sample_rate: int, interrupt_event: threading.Event | None) -> bool:
        import sounddevice as sd

        stopped = threading.Event()
        sd.play(audio, sample_rate, device=self.output_index())
        try:
            while sd.get_stream().active:
                if interrupt_event is not None and interrupt_event.is_set():
                    sd.stop()
                    stopped.set()
                    break
                time.sleep(0.05)
        finally:
            if not stopped.is_set():
                sd.wait()
        return not stopped.is_set()

    # ------------------------------------------------------------------
    # pyttsx3 Fallback
    # ------------------------------------------------------------------
    def _speak_pyttsx3(self, text: str, interrupt_event: threading.Event | None) -> bool:
        # Läuft in einem eigenen, frischen OS-PROZESS pro Aufruf (siehe
        # _pyttsx3_worker.py). Grund, real reproduziert: pyttsx3s SAPI5-
        # Treiber kehrt bei einem zweiten engine.say()/runAndWait()-Zyklus
        # im selben Prozess sofort zurück ohne wirklich zu sprechen — das
        # passiert unabhängig davon, ob die Engine-Instanz gecacht, neu
        # erzeugt, oder in einem eigenen Thread mit frischem
        # pythoncom.CoInitialize() läuft (alle drei Varianten wurden isoliert
        # getestet, alle reproduzierten den Bug). Ein komplett neuer Prozess
        # umgeht das zuverlässig UND macht Unterbrechung trivial: statt
        # engine.stop() von außen wird der Prozess einfach terminiert.
        import subprocess
        import sys

        worker_path = Path(__file__).with_name("_pyttsx3_worker.py")
        proc = subprocess.Popen(
            [sys.executable, str(worker_path), json.dumps(self._sapi_params())],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        proc.stdin.write(text)
        proc.stdin.close()

        while True:
            if interrupt_event is not None and interrupt_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                return False
            try:
                proc.wait(timeout=0.05)
                break
            except subprocess.TimeoutExpired:
                continue

        if proc.returncode not in (0, None):
            stderr = proc.stderr.read() if proc.stderr else ""
            raise RuntimeError(f"pyttsx3-Worker fehlgeschlagen (Code {proc.returncode}): {stderr}")
        return True

    # ------------------------------------------------------------------
    # Öffentliche API
    # ------------------------------------------------------------------
    def speak(
        self, text: str, interrupt_event: threading.Event | None = None, engine: str | None = None
    ) -> bool:
        """
        Spricht `text`. Gibt True zurück wenn vollständig abgespielt, False
        wenn unterbrochen. Kein Absturz — bei jedem Fehler wird die nächste
        Fallback-Stufe versucht, im Extremfall bleibt Trinity nur stumm.

        `engine` (Beta 2.2): überschreibt `tts.engine` für DIESEN Aufruf —
        Systemansagen wie "Kein Mikrofon gefunden" sollen sofort über die
        schnelle Windows-Stimme kommen, nicht erst nach dem XTTS-Kaltstart.
        """
        if not text or not text.strip():
            return True

        text = _strip_markdown_for_speech(text)
        turn = self.turn_language or language.GERMAN
        # 2026-11-12: in einem Gespräch auf Französisch & Co. zählt auch dessen Sprache (feste Meldungen kommen
        # dann englisch und sollen englisch klingen)
        reply_language = language.detect_among(text, {turn, language.GERMAN, language.ENGLISH}, default=turn)
        if engine is None and self.english_engine == "kokoro" and reply_language == language.ENGLISH:
            try:
                # ohne pronunciation_map — die schreibt englische Wörter für eine DEUTSCHE Stimme um
                return self._speak_kokoro(text, interrupt_event, english=True)
            except Exception as exc:  # noqa: BLE001 — Regel 4: weiter mit der normalen Kette
                logger.warning("kokoro (Englisch) fehlgeschlagen (%s) — weiter mit %s", exc, self.engine)
        if engine is None and reply_language != language.GERMAN:
            # 2026-11-12: jede andere Sprache (und Englisch ohne kokoro) mit der Piper-Stimme dieser Sprache — nie die
            # deutsche Stimme, die fremden Text verstümmelt
            voice = piper_voices.voice_for(reply_language)
            if voice and piper_voices.installed(voice):
                try:
                    return self._speak_piper(text, interrupt_event, voice=voice)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Piper (%s) fehlgeschlagen: %s", voice, exc)
            if reply_language != language.ENGLISH:
                # keine Stimme für diese Sprache: stumm, die Antwort steht im Chat (der Voice Loop läuft weiter)
                self.missing_voice = reply_language
                logger.info("Keine Stimme für %s geladen — Antwort nur als Text", reply_language)
                return True
        text = self._apply_pronunciation_map(text)

        if (engine or self.engine) == "piper":
            try:
                return self._speak_piper(text, interrupt_event)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Piper-Wiedergabe fehlgeschlagen (%s) — Rückfall Windows-Stimme", exc)
            try:
                return self._speak_pyttsx3(text, interrupt_event)
            except Exception as exc:  # noqa: BLE001
                logger.error("Auch pyttsx3-Rückfall fehlgeschlagen — Trinity bleibt stumm: %s", exc)
                return False

        if (engine or self.engine) == "kokoro":
            try:
                return self._speak_kokoro(text, interrupt_event)
            except Exception as exc:  # noqa: BLE001
                logger.warning("kokoro-Wiedergabe fehlgeschlagen (%s) — Fallback pyttsx3", exc)
            try:
                return self._speak_pyttsx3(text, interrupt_event)
            except Exception as exc:  # noqa: BLE001
                logger.error("Auch pyttsx3-Fallback fehlgeschlagen — Trinity bleibt stumm: %s", exc)
                return False

        if (engine or self.engine) == "pyttsx3":
            # Bewusst gewählter Testmodus (tts.engine in settings.json) —
            # XTTS wird gar nicht erst versucht, kein Kaltstart-Laden.
            try:
                return self._speak_pyttsx3(text, interrupt_event)
            except Exception as exc:  # noqa: BLE001
                logger.error("pyttsx3 (tts.engine=pyttsx3) fehlgeschlagen — Trinity bleibt stumm: %s", exc)
                return False

        try:
            return self._speak_xtts(text, interrupt_event)
        except Exception as exc:  # noqa: BLE001
            logger.warning("XTTS-Wiedergabe fehlgeschlagen (%s) — Fallback pyttsx3", exc)

        try:
            return self._speak_pyttsx3(text, interrupt_event)
        except Exception as exc:  # noqa: BLE001
            logger.error("Auch pyttsx3-Fallback fehlgeschlagen — Trinity bleibt stumm: %s", exc)
            return False
