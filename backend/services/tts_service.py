"""
TTSService — einziger Zugangspunkt fuer Sprachausgabe.
Architektur-Regel 2: Kein direkter ElevenLabs-Call ausserhalb dieses Service.
Architektur-Regel 4: 4-stufiger Fallback, kein Absturz durch API-Ausfall.

Deutscher Pfad (speak(text), Standard — Trinitys Haupt-Sprache):
  Stufe 1: ElevenLabs (Cloud, beste Qualitaet, braucht bezahlten Plan fuer Library-Voices)
  Stufe 2: XTTS v2 (lokal, GPU via ROCm, siehe unten) — Trinitys eigentliche
            "Standardstimme": ElevenLabs schlaegt im Alltag praktisch immer
            fehl (Free-Plan, siehe Stufe 1), XTTS ist damit real die Stimme,
            die man hoert, solange der Server laeuft.
  Stufe 3: Lokale Stimmdatei (Piper-Format .onnx, kostenlos, neuronale Stimme)
            — Standardstimme in models/piper/, oder eine eigene .onnx unter
            assets/voices/ via config.tts.voice_file (siehe settings.example.json).
            Springt ein wenn XTTS nicht laeuft/fehlschlaegt/deaktiviert ist.
  Stufe 4: pyttsx3 (lokal, SAPI5 auf Windows — immer verfuegbar)
  Stufe 5: Stiller Fallback — Text wird geloggt, kein Crash

XTTS v2 (2026-09-01, "richtig integrieren mit der Standardstimme"): laeuft
wie Qwen3-TTS in einer separaten Python-3.12-ROCm-Umgebung (XTTS-Test/,
siehe dortiges README.md) als eigener HTTP-Server (Port 8767, manueller
Start ueber start-xtts-server.bat, NIE automatisch). Nutzt den eingebauten
XTTS-Studio-Sprecher "Ana Florence" (config.tts.xtts.speaker) statt Voice-
Cloning — kein reference.wav noetig, sofort einsatzbereit. XTTS unterstuetzt
Deutsch nativ (anders als Kokoro/Qwen3-TTS, die nur fuer den englischen Pfad
gedacht sind). Gemessen auf der RX 6800 XT: ~31s Synthesezeit fuer einen
kurzen Satz (siehe XTTS-Test/README.md) — deutlich hoerbare Verzoegerung,
aber auf Nutzerwunsch trotzdem als Standard vorgeschaltet vor Piper.
config.tts.xtts.enabled:false schaltet die Stufe sofort ab (zurueck auf
Piper, keine Wartezeit) ohne den Server anfassen zu muessen. _speak_xtts()
faellt bei jedem Fehler (Server nicht gestartet, Timeout, ...) sauber auf
Piper zurueck (Architektur-Regel 4).

Englischer Pfad (speak(text, language="en")): tts.english_engine waehlt
Kokoro (Standard, lokal, sehr schnell, RTF ~0.4x auf CPU getestet) oder
Qwen3-TTS (Punkt 5, Voice-Design per Text-Beschreibung, GPU-beschleunigt via
ROCm auf der AMD RX 6800 XT — siehe qwen3_tts_env/README.md). Beide koennen
kein Deutsch (Kokoro: en/es/fr/hi/it/pt/ja/zh, Qwen3-TTS-VoiceDesign zwar
technisch mehrsprachig, hier aber bewusst nur fuer den englischen Pfad
genutzt) — deshalb kein Ersatz fuer den deutschen Pfad. pyttsx3 bleibt in
beiden Faellen der letzte Fallback.

Punkt 5 (2026-08-30): Breeze TTS 2 verlangt laut eigener Doku zwingend Linux +
CUDA-NVIDIA-GPU, nicht umsetzbar auf Windows+AMD. Qwen3-TTS zunaechst aus
demselben Grund verworfen (alle Beispiele nutzen device_map="cuda:0", kein
ROCm dokumentiert) — dann aber TROTZDEM zum Laufen gebracht: die installierten
ROCm-PyTorch-Builds mappen "cuda:0" transparent auf die AMD-GPU (HIP), ein
inoffizieller AMD-ROCm-Nightly-Build (rocm.nightlies.amd.com, gfx103X-dgpu)
unterstuetzt RDNA2 auf Windows trotz fehlender offizieller Freigabe. Laeuft
in einer separaten Python-3.12-Umgebung (qwen3_tts_env/, ROCm-Nightly-nur-dort-
kompatibel) als eigener HTTP-Server (Port 8766, manueller Start ueber
start-qwen3-tts-server.bat, NIE automatisch — gleiches Prinzip wie Ollama).
_speak_qwen3() spricht den Server per HTTP an, faellt bei jedem Fehler
(Server nicht gestartet, Timeout, ...) sauber auf pyttsx3 zurueck.

Automatische Sprach-Erkennung (Bugfix 2026-08-30, live beim Nutzertest
gefunden): speak(text) OHNE language-Parameter (der Normalfall — main.py
ruft nirgends explizit language="en" auf) lief bisher IMMER ueber den
deutschen Pfad, selbst wenn das lokale Modell auf eine englische Frage
englisch geantwortet hat — Piper/Thorsten las englischen Text dann falsch
vor. language="auto" (neuer Default) erkennt jetzt per _detect_language()
ob der Text vorwiegend englisch ist und routet automatisch zum englischen
Pfad (Kokoro/Qwen3-TTS je nach tts.english_engine). Explizite Aufrufe mit
language="de"/"en" (z.B. Tests) funktionieren unveraendert wie vorher.

Unterbrechungsschutz (Punkt 1, Nutzerwunsch "Dauer-Gespraechsmodus wie ChatGPT
Voice Mode"): speak(text, interrupt_event=<threading.Event>) spielt die
Ausgabe unterbrechbar ab — main.py startet dafuer parallel einen Mikro-
Ueberwachungs-Thread (STTService.monitor_for_interrupt()), der das Event
setzt sobald der Nutzer zu sprechen beginnt. Alle Wav-basierten Stufen
(ElevenLabs/XTTS/Piper/Kokoro/Qwen3) laufen dafuer ueber die gemeinsame
_play_wav_interruptible() (winsound SND_ASYNC + Polling statt blockierendem
SND_FILENAME), pyttsx3 nutzt engine.stop() aus einem zweiten Thread. Ohne
interrupt_event (alle bisherigen Aufrufstellen wie Zwischenmeldungen/
Briefing) bleibt das Verhalten exakt wie vorher — rein additiv, keine
Regression. Wird eine Stufe unterbrochen, versucht speak() bewusst KEINE
weitere Fallback-Stufe mehr (sonst wuerde Trinity ueber den unterbrechenden
Nutzer hinwegreden) und gibt False zurueck.

Aussprache-Korrektur (Punkt 1, nur deutscher Piper/pyttsx3-Pfad): Piper laedt
ein deutsches Sprachmodell, das englische Fachbegriffe in deutschen Saetzen
falsch ausspricht (z.B. "Update" -> falsch nach deutschen Regeln vorgelesen).
Vor Stufe 3/4 ersetzt _apply_pronunciation_fixes() bekannte Begriffe aus
config/pronunciation_map.json durch ihre phonetisch deutsche Schreibweise
(z.B. "Update" -> "Apdeijt"). Abschaltbar via tts.pronunciation_fixes.enabled.
"""
import json
import re
import threading
import time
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

        # XTTS v2 (Deutsch, GPU via ROCm, siehe Modul-Docstring). Standard-
        # stimme ist ein eingebauter XTTS-Sprecher, kein Voice-Cloning.
        xtts_cfg = tts_cfg.get("xtts", {})
        self._xtts_enabled = xtts_cfg.get("enabled", True)
        self._xtts_server_url = xtts_cfg.get("server_url", "http://localhost:8767")
        self._xtts_speaker = xtts_cfg.get("speaker", "Ana Florence")
        self._xtts_language = xtts_cfg.get("language", "de")

        # Kokoro (Englisch, siehe Modul-Docstring): Stimme waehlbar ueber
        # tts.kokoro_voice, z.B. 'af_heart', 'am_adam', 'bf_emma', ... .
        self._kokoro_voice = tts_cfg.get("kokoro_voice", "af_heart")
        self._kokoro_pipeline = None  # lazy geladen, siehe _ensure_kokoro_pipeline()

        # Punkt 5: Qwen3-TTS (Englisch, GPU via ROCm, siehe Modul-Docstring).
        # 'kokoro' (Standard) oder 'qwen3' fuer tts.english_engine.
        self._english_engine = tts_cfg.get("english_engine", "kokoro")
        self._qwen3_server_url = tts_cfg.get("qwen3_server_url", "http://localhost:8766")
        self._qwen3_voice_prompt = tts_cfg.get(
            "qwen3_voice_prompt",
            "A warm, thoughtful young woman with a clear voice and a calm, reflective delivery.",
        )

        # Aussprache-Fixes (nur deutscher Piper/pyttsx3-Pfad, siehe
        # _apply_pronunciation_fixes()).
        pron_cfg = tts_cfg.get("pronunciation_fixes", {})
        self._pronunciation_enabled = pron_cfg.get("enabled", True)
        self._pronunciation_map_file = pron_cfg.get("map_file", "config/pronunciation_map.json")
        self._pronunciation_patterns = None  # lazy geladen+kompiliert, siehe _ensure_pronunciation_patterns()

        # Punkt 4C (2026-08-30): natuerliche Pausen (nur Piper). Siehe
        # _split_into_pause_fragments()/_speak_piper() fuer die Begruendung,
        # warum das ueber Audio-Fragmentierung statt echtem SSML laeuft.
        pause_cfg = tts_cfg.get("natural_pauses", {})
        self._pauses_enabled = pause_cfg.get("enabled", True)
        self._pause_ms = pause_cfg.get("pause_ms", 220)

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # --- Punkt 1: Aussprache-Korrektur (deutscher Piper/pyttsx3-Pfad) ----------
    def _ensure_pronunciation_patterns(self):
        """Laedt config/pronunciation_map.json einmalig und kompiliert je einen
        case-insensitiven Ganzwort/-phrase-Regex pro Eintrag, laengste Phrasen
        zuerst (damit z.B. 'Pull Request' nicht schon durch eine 'Pull'-Regel
        zerlegt wuerde, gaebe es eine). Fehlt die Datei oder ist sie kaputt:
        leere Liste, Preprocessing wird zum No-Op statt abzustuerzen."""
        if self._pronunciation_patterns is not None:
            return self._pronunciation_patterns

        self._pronunciation_patterns = []
        if not self._pronunciation_enabled:
            return self._pronunciation_patterns

        map_path = Path(self._pronunciation_map_file)
        if not map_path.is_absolute():
            map_path = get_root_dir() / map_path
        try:
            with open(map_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            mapping = data.get("map", {})
            for term, phonetic in sorted(mapping.items(), key=lambda kv: -len(kv[0])):
                pattern = re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE)
                self._pronunciation_patterns.append((pattern, phonetic))
            logger.info(f"Aussprache-Map geladen: {len(self._pronunciation_patterns)} Eintraege aus {map_path}.")
        except FileNotFoundError:
            logger.warning(f"pronunciation_map.json fehlt unter {map_path} — Aussprache-Preprocessing deaktiviert.")
        except Exception as e:
            logger.error(f"pronunciation_map.json konnte nicht geladen werden ({e}) — Aussprache-Preprocessing deaktiviert.")

        return self._pronunciation_patterns

    def _apply_pronunciation_fixes(self, text: str) -> str:
        """Ersetzt bekannte englische Woerter/Phrasen durch ihre phonetisch
        deutsche Schreibweise, damit Piper/pyttsx3 (deutsches Sprachmodell)
        sie nicht falsch vorliest. Nur fuer den deutschen Pfad gedacht —
        ElevenLabs (multilingual) und der englische Kokoro/Breeze-Pfad rufen
        das nicht auf."""
        if not self._pronunciation_enabled:
            return text
        for pattern, phonetic in self._ensure_pronunciation_patterns():
            text = pattern.sub(phonetic, text)
        return text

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

    # Kuerzer als das ist Sprach-Erkennung fuer sehr kurze Texte unzuverlaessig
    # (getestet: "OK" wurde als Portugiesisch erkannt) — dann sicherheitshalber
    # Deutsch (Trinitys Standardsprache), kein Rateversuch.
    MIN_CHARS_FOR_LANG_DETECT = 12

    def _detect_language(self, text: str) -> str:
        """Fuer language='auto' in speak(): 'en' wenn der Text ueberwiegend
        Englisch ist, sonst 'de'. Erkennung schlaegt fehl/Paket fehlt -> 'de'
        (Architektur-Regel 4, und der sichere Standard fuer Trinity)."""
        stripped = text.strip()
        if len(stripped) < self.MIN_CHARS_FOR_LANG_DETECT:
            return "de"
        try:
            from langdetect import detect, DetectorFactory
            DetectorFactory.seed = 0  # deterministisch statt zufaellig bei Mehrdeutigkeit
            return "en" if detect(stripped) == "en" else "de"
        except Exception as e:
            logger.warning(f"Sprach-Erkennung fehlgeschlagen ({e}), falle auf Deutsch zurueck.")
            return "de"

    @staticmethod
    def _interrupted(interrupt_event: Optional[threading.Event]) -> bool:
        return interrupt_event is not None and interrupt_event.is_set()

    def speak(self, text: str, language: str = "auto", interrupt_event: Optional[threading.Event] = None) -> bool:
        """Spricht `text`. Gibt True zurueck sobald irgendeine Stufe erfolgreich war.
        language='auto' (Standard): erkennt automatisch ob der Text englisch
        ist und nutzt dann den Kokoro/Qwen3-Pfad statt der deutschen
        ElevenLabs/Piper-Kette (siehe Modul-Docstring, Bugfix 2026-08-30).
        language='de'/'en' erzwingt den jeweiligen Pfad explizit.
        interrupt_event (Punkt 1, siehe Modul-Docstring): wird die Ausgabe
        waehrenddessen unterbrochen, bricht die komplette Fallback-Kette
        sofort ab (kein Wechsel auf die naechste Stufe) statt einfach
        weiterzureden."""
        if not text or not text.strip():
            return False

        if language == "auto":
            language = self._detect_language(text)

        if language == "en":
            return self._speak_english(text, interrupt_event=interrupt_event)

        if self._speak_elevenlabs(text, interrupt_event=interrupt_event):
            return True
        if self._interrupted(interrupt_event):
            return False

        if self._xtts_enabled:
            logger.warning("ElevenLabs fehlgeschlagen, falle zurueck auf XTTS.")
            if self._speak_xtts(text, interrupt_event=interrupt_event):
                return True
            if self._interrupted(interrupt_event):
                return False
            logger.warning("XTTS fehlgeschlagen/nicht erreichbar, falle zurueck auf Piper.")
        else:
            logger.warning("ElevenLabs fehlgeschlagen, falle zurueck auf Piper (XTTS deaktiviert).")

        if self._speak_piper(text, interrupt_event=interrupt_event):
            return True
        if self._interrupted(interrupt_event):
            return False
        logger.warning("Piper fehlgeschlagen, falle zurueck auf pyttsx3.")

        if self._speak_pyttsx3(text, interrupt_event=interrupt_event):
            return True
        if self._interrupted(interrupt_event):
            return False
        logger.warning("pyttsx3 fehlgeschlagen, falle zurueck auf stillen Modus.")

        self._speak_silent_fallback(text)
        return False

    def _speak_english(self, text: str, interrupt_event: Optional[threading.Event] = None) -> bool:
        if self._english_engine == "qwen3":
            if self._speak_qwen3(text, interrupt_event=interrupt_event):
                return True
            logger.warning("Qwen3-TTS fehlgeschlagen/nicht erreichbar, falle zurueck auf pyttsx3 (Englisch).")
        else:
            if self._speak_kokoro(text, interrupt_event=interrupt_event):
                return True
            logger.warning("Kokoro fehlgeschlagen, falle zurueck auf pyttsx3 (Englisch).")

        if self._interrupted(interrupt_event):
            return False

        if self._speak_pyttsx3(text, language="en", interrupt_event=interrupt_event):
            return True
        logger.warning("pyttsx3 fehlgeschlagen, falle zurueck auf stillen Modus.")

        self._speak_silent_fallback(text)
        return False

    # --- Gemeinsame Wav-Wiedergabe (Punkt 1: unterbrechbar) ---------------------
    def _play_wav_interruptible(self, path: Path, interrupt_event: Optional[threading.Event] = None) -> bool:
        """Spielt eine WAV-Datei ab. Ohne interrupt_event (Normalfall bei allen
        bisherigen Aufrufstellen) exakt der alte, simple blockierende
        winsound-Aufruf — keine Verhaltensaenderung. MIT interrupt_event:
        startet asynchron (SND_ASYNC) und pollt alle 50ms, bis entweder die
        (aus der Wav-Datei berechnete) Dauer erreicht ist ODER interrupt_event
        gesetzt wird — dann wird die Wiedergabe sofort per SND_PURGE
        abgebrochen. Gibt False zurueck wenn unterbrochen, sonst True."""
        if interrupt_event is None:
            winsound.PlaySound(str(path), winsound.SND_FILENAME)
            return True

        try:
            with wave.open(str(path), "rb") as wf:
                duration = wf.getnframes() / float(wf.getframerate())
        except Exception:
            duration = None  # Dauer nicht ermittelbar — Sicherheitsnetz unten greift

        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        start = time.monotonic()
        while True:
            if interrupt_event.is_set():
                winsound.PlaySound(None, winsound.SND_PURGE)
                return False
            elapsed = time.monotonic() - start
            if duration is not None and elapsed >= duration + 0.1:
                return True
            if duration is None and elapsed >= 30:  # Sicherheitsnetz falls Dauer unlesbar war
                return True
            time.sleep(0.05)

    # --- Punkt 5: Qwen3-TTS (Englisch, GPU via ROCm) ---------------------------
    def _speak_qwen3(self, text: str, interrupt_event: Optional[threading.Event] = None) -> bool:
        """Spricht den lokalen Qwen3-TTS-HTTP-Server an (siehe Modul-Docstring
        + qwen3_tts_env/README.md). Server nicht gestartet/erreichbar/Fehler
        -> False, TTSService faellt dann auf pyttsx3 zurueck (Architektur-
        Regel 4). Timeout grosszuegig (60s): Synthese auf dieser GPU dauert
        ca. 25-40s pro kurzem Satz, kein Echtzeit-Modell."""
        try:
            resp = requests.post(
                f"{self._qwen3_server_url}/synthesize",
                json={"text": text, "instruct": self._qwen3_voice_prompt},
                timeout=60,
            )
            if resp.status_code != 200:
                logger.error(f"Qwen3-TTS-Server HTTP {resp.status_code}: {resp.text[:200]}")
                return False

            with open(TEMP_WAV, "wb") as f:
                f.write(resp.content)
            return self._play_wav_interruptible(TEMP_WAV, interrupt_event)
        except requests.RequestException as e:
            logger.warning(f"Qwen3-TTS-Server nicht erreichbar ({e}) — laeuft start-qwen3-tts-server.bat?")
            return False
        except Exception as e:
            logger.error(f"Qwen3-TTS unerwarteter Fehler: {e}")
            return False

    # --- Stufe 2: XTTS v2 (Deutsch, GPU via ROCm) -------------------------------
    def _speak_xtts(self, text: str, interrupt_event: Optional[threading.Event] = None) -> bool:
        """Spricht den lokalen XTTS-Server an (siehe Modul-Docstring +
        XTTS-Test/README.md). Server nicht gestartet/erreichbar/Fehler ->
        False, TTSService faellt dann auf Piper zurueck (Architektur-Regel
        4). Timeout grosszuegig (60s): Synthese auf dieser GPU dauert ca.
        30s pro kurzem Satz, kein Echtzeit-Modell (siehe README.md)."""
        try:
            resp = requests.post(
                f"{self._xtts_server_url}/synthesize",
                json={"text": text, "speaker": self._xtts_speaker, "language": self._xtts_language},
                timeout=60,
            )
            if resp.status_code != 200:
                logger.error(f"XTTS-Server HTTP {resp.status_code}: {resp.text[:200]}")
                return False

            with open(TEMP_WAV, "wb") as f:
                f.write(resp.content)
            return self._play_wav_interruptible(TEMP_WAV, interrupt_event)
        except requests.RequestException as e:
            logger.warning(f"XTTS-Server nicht erreichbar ({e}) — laeuft start-xtts-server.bat?")
            return False
        except Exception as e:
            logger.error(f"XTTS unerwarteter Fehler: {e}")
            return False

    # --- Stufe 1: ElevenLabs -------------------------------------------------
    def _speak_elevenlabs(self, text: str, interrupt_event: Optional[threading.Event] = None) -> bool:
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

            return self._play_wav_interruptible(TEMP_WAV, interrupt_event)
        except requests.RequestException as e:
            logger.error(f"ElevenLabs Netzwerkfehler: {e}")
            return False
        except Exception as e:
            logger.error(f"ElevenLabs unerwarteter Fehler: {e}")
            return False

    # --- Stufe 3: lokale Stimmdatei (Piper, kostenlos, neuronale Stimme) --------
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

    # --- Punkt 4C: natuerliche Pausen -------------------------------------------
    # Anspruch war urspruenglich SSML (<break time="300ms"/>), aber die
    # installierte Python-Bibliothek 'piper-tts' 1.7.0 unterstuetzt gar kein
    # SSML: PiperVoice.synthesize() phonemisiert den Text 1:1 (siehe Quellcode,
    # keine <break>-Erkennung) — echte SSML-Tags wuerden als woertlicher Text
    # mitgelesen ("kleiner als break time gleich...") statt als Pause. Deshalb
    # bewusste Abweichung mit demselben Ziel: der Text wird VOR der Synthese an
    # natuerlichen Stellen (Kommas, vor Gegensatzwoertern) in Fragmente
    # zerlegt, jedes Fragment einzeln synthetisiert, und zwischen den
    # Audio-Fragmenten wird echte Stille eingefuegt — hoerbar dieselbe Wirkung
    # wie eine SSML-Pause, nur auf Audio-Ebene statt per Markup.
    PAUSE_BREAK_WORDS = ("aber", "jedoch", "allerdings", "sondern", "doch")

    def _split_into_pause_fragments(self, text: str) -> list:
        rough = [p.strip() for p in text.split(",")]
        fragments = []
        for i, part in enumerate(rough):
            if not part:
                continue
            # Komma wieder anhaengen (ausser beim letzten Teil) — Piper liest
            # den Satzrhythmus dann noch halbwegs natuerlich vor der Pause.
            piece = part + ("," if i < len(rough) - 1 else "")
            sub_parts = re.split(
                rf"\s+(?=(?:{'|'.join(self.PAUSE_BREAK_WORDS)})\b)", piece, flags=re.IGNORECASE,
            )
            fragments.extend(s.strip() for s in sub_parts if s.strip())
        return fragments or [text]

    @staticmethod
    def _silence_bytes(duration_ms: int, sample_rate: int, channels: int, sample_width: int) -> bytes:
        n_frames = int(sample_rate * duration_ms / 1000)
        return b"\x00" * (n_frames * channels * sample_width)

    def _speak_piper(self, text: str, interrupt_event: Optional[threading.Event] = None) -> bool:
        try:
            voice = self._ensure_piper_voice()
            text = self._apply_pronunciation_fixes(text)
            fragments = self._split_into_pause_fragments(text) if self._pauses_enabled else [text]

            audio_parts = []
            channels = sample_width = sample_rate = None
            for idx, fragment in enumerate(fragments):
                chunks = list(voice.synthesize(fragment))
                if not chunks:
                    continue
                if channels is None:
                    channels = chunks[0].sample_channels
                    sample_width = chunks[0].sample_width
                    sample_rate = chunks[0].sample_rate
                for chunk in chunks:
                    audio_parts.append(chunk.audio_int16_bytes)
                if self._pauses_enabled and idx < len(fragments) - 1:
                    audio_parts.append(self._silence_bytes(self._pause_ms, sample_rate, channels, sample_width))

            if not audio_parts or channels is None:
                return False

            with wave.open(str(TEMP_WAV), "wb") as wf:
                wf.setnchannels(channels)
                wf.setsampwidth(sample_width)
                wf.setframerate(sample_rate)
                for part in audio_parts:
                    wf.writeframes(part)

            return self._play_wav_interruptible(TEMP_WAV, interrupt_event)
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

    def _speak_kokoro(self, text: str, interrupt_event: Optional[threading.Event] = None) -> bool:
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

            return self._play_wav_interruptible(TEMP_WAV, interrupt_event)
        except Exception as e:
            logger.error(f"Kokoro Fehler: {e}")
            return False

    # --- Stufe 4: pyttsx3 ------------------------------------------------------
    def _speak_pyttsx3(
        self, text: str, language: str = "de", interrupt_event: Optional[threading.Event] = None,
    ) -> bool:
        try:
            import pyttsx3

            # Aussprache-Fixes nur auf dem deutschen Pfad (Windows-SAPI5-Stimme
            # liest Deutsch, gleiches Problem wie bei Piper). Der englische
            # Fallback (siehe _speak_english) ruft mit language="en" auf und
            # bekommt unveraenderten Text.
            if language == "de":
                text = self._apply_pronunciation_fixes(text)

            engine = pyttsx3.init()

            if interrupt_event is None:
                engine.say(text)
                engine.runAndWait()
                engine.stop()
                return True

            # Unterbrechbar (Punkt 1): runAndWait() blockiert normalerweise —
            # laeuft deshalb in einem eigenen Thread, waehrend hier auf
            # interrupt_event gewartet wird. engine.stop() ist laut pyttsx3-
            # Doku aus einem anderen Thread heraus sicher aufrufbar.
            engine.say(text)
            done = threading.Event()

            def run():
                try:
                    engine.runAndWait()
                finally:
                    done.set()

            playback_thread = threading.Thread(target=run, daemon=True, name="pyttsx3-playback")
            playback_thread.start()
            while not done.is_set():
                if interrupt_event.is_set():
                    engine.stop()
                    playback_thread.join(timeout=2)
                    return False
                done.wait(timeout=0.05)
            return True
        except Exception as e:
            logger.error(f"pyttsx3 Fehler: {e}")
            return False

    # --- Stufe 5: Stiller Fallback ----------------------------------------------
    def _speak_silent_fallback(self, text: str):
        logger.error(f"Alle TTS-Stufen fehlgeschlagen. Text (nicht gesprochen): {text}")


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.tts_service
    svc = TTSService()
    ok_de = svc.speak("Hallo, ich bin Trinity. Dies ist ein Test der Sprachausgabe.")
    print("Deutsch (Standardpfad) erfolgreich:", ok_de)

    ok_en = svc.speak("Hello, this is a test of the Kokoro voice.", language="en")
    print(f"Englisch (Kokoro, Stimme='{svc._kokoro_voice}') erfolgreich:", ok_en)
