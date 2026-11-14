"""
VisionService — Block C1: Bild-/Screenshot-Analyse über ein lokales
Vision-Modell (LLaVA via Ollama).

Bewusst ein eigener, direkter Ollama-HTTP-Aufruf statt über ModelRouter/
LocalLLMService.ask() — Architektur-Regel 1 ("kein direkter API-Call")
betrifft ausdrücklich nur Claude; für lokale Ollama-Aufrufe ist der
etablierte Präzedenzfall in diesem Projekt (siehe TTSService/
GameModeService), dass ein Service mit andersartigem Request-Shape (hier:
ein `images`-Feld statt eines reinen Chat-Verlaufs) und eigenem VRAM-
Lebenszyklus Ollama direkt ansprechen darf, statt eine zweite, kompliziertere
Chat-Abstraktion um LocalLLMService herumzubauen. Kein Absturz wenn Ollama/
das Modell fehlt (Regel 4/10) — jede Methode gibt `None` statt eine
Exception zu werfen.

Screenshot-Aufnahme bewusst über `pygetwindow` (bereits Projekt-Abhängigkeit,
liefert Position/Größe des aktiven Fensters, siehe windows_agent.py) +
`PIL.ImageGrab` (Pillow ist bereits eine transitive Abhängigkeit über andere
Pakete, siehe requirements.txt) statt einer zusätzlichen `pyautogui`-
Abhängigkeit nur für diesen einen Zweck — identisches Ergebnis, eine
Abhängigkeit weniger im Projekt.
"""
from __future__ import annotations

import base64
import io
import logging
import re
import subprocess

import numpy as np
import requests

from backend.services.config import get as cfg_get
from backend.services.local_llm_service import prefer_ipv4_loopback
from backend.services.local_llm_service import LocalLLMMemoryError
from backend.services.stt_service import SAMPLE_RATE as _STT_SAMPLE_RATE

logger = logging.getLogger("trinity.vision_service")

# Real gemessen (Block C, STATUS.md): eine einzelne LLaVA-Anfrage über Ollama
# dauert auf dieser Hardware ~17,5s — deutlich mehr als die im WebResearchAgent-
# Auftrag angenommenen "2-3 Sekunden auf CPU" (Ollama nutzt hier real die GPU,
# genauso wie bei den Textmodellen). Als Schätzwert für den Vorab-Hinweis in
# analyze_video_frames() verwendet, kein hartes Timeout.
_ESTIMATED_SECONDS_PER_FRAME = 18.0

DEFAULT_PROMPT = "Beschreibe kurz und auf Deutsch, was auf diesem Bild zu sehen ist."
# 2026-11-11, echt gemessen (Text lesen, Formen/Farben, echter Screenshot): qwen3-vl:8b 3/3 in 10–15 s, llava:13b 1/3
# (verweigerte den Screenshot). Apache-2.0, OCR in 32 Sprachen.
RECOMMENDED_MODEL = "qwen3-vl:8b"
VISION_MODELS = ("qwen3-vl:8b", "llava:13b")
# 2026-11-11: typische Verweigerungen lokaler Bildmodelle („ich kann keine Bilder sehen“) — kein Ergebnis
_REFUSAL_RE = re.compile(r"\b(?:kann|könnte) (?:ich )?(?:leider )?keine (?:Bilder|Screenshots|Fotos)|"
                         r"\bkeine (?:Bilder|Screenshots) (?:sehen|bearbeiten|analysieren)|"
                         r"\bI (?:can't|cannot|am unable to) (?:see|view|analy[sz]e|process) (?:images|pictures|screenshots)",
                         re.IGNORECASE)


class VisionService:
    def __init__(self, settings: dict, local_llm_service=None, stt_service=None, cloud_llm_service=None):
        self.enabled = cfg_get(settings, "vision.enabled", False)
        self.model = cfg_get(settings, "vision.model", RECOMMENDED_MODEL)
        # 2026-10-22 (Nutzer-Entscheidung, Ziel-Architektur Rolle 3): Bilder über Gemini. "auto" = lokal (LLaVA), ist
        # das Modell nicht installiert -> Gemini; "gemini" = immer Gemini; "local" = nie in die Cloud.
        self.provider = str(cfg_get(settings, "vision.provider", "auto") or "auto").strip().lower()
        self.cloud_provider = str(cfg_get(settings, "vision.cloud_provider", "gemini") or "gemini").strip().lower()
        # Live gemessen (2026-10-22): gemini-3.8-flash stundenlang HTTP 503 ("high demand"), gemini-3.5-flash und
        # gemini-flash-lite-latest lasen dasselbe Bild in 2,2 s bzw. 0,9 s richtig. "" = Standardmodell des Anbieters;
        # danach Googles stabile Aliase statt fester Versionsnummern.
        models = cfg_get(settings, "vision.cloud_models", ["", "gemini-flash-latest", "gemini-flash-lite-latest"])
        default = str(cfg_get(settings, f"api_providers.{self.cloud_provider}.default_model", "") or "")
        chain = [str(m or "") or default for m in models] if isinstance(models, list) and models else [default]
        self.cloud_models = list(dict.fromkeys(chain))      # Standard = gemini-flash-latest: nicht zweimal versuchen
        self._cloud = cloud_llm_service
        self._local_missing = False
        # Eigener, spürbar höherer Default-Timeout als der normale Chat-Pfad
        # (40s) — ein 13B-Vision-Modell inkl. Bild-Encoding braucht auf
        # dieser Hardware real gemessen deutlich länger als ein reiner
        # Text-Turn (siehe STATUS.md nach dem ersten echten Test).
        self.timeout = cfg_get(settings, "vision.timeout_seconds", 90)
        self._local = local_llm_service
        self.use_mmap = bool(cfg_get(settings, "local_llm.use_mmap", False))
        # WebResearchAgent Feature 3: transcribe_audio() reicht extrahiertes
        # Audio an STTService.transcribe() weiter statt einen zweiten
        # Whisper-Pfad zu bauen (Regel 2: EIN Ort für Transkription) — optional
        # (Default None), damit ältere Konstruktionsaufrufe/Tests ohne
        # STTService unverändert funktionieren; transcribe_audio() meldet dann
        # nur ehrlich "nicht verfügbar" statt zu crashen.
        self._stt = stt_service
        # Wie oft ein Frame aus einem Video gezogen wird (Auftrag: "1 Frame
        # pro 3 Sekunden").
        self.video_frame_interval_seconds = cfg_get(settings, "vision.video_frame_interval_seconds", 3)
        # Beta 1.6: warum der letzte Aufruf kein Ergebnis lieferte ("memory" =
        # zu wenig Arbeitsspeicher zum Laden von LLaVA), damit der Orchestrator
        # eine ehrliche Antwort statt "nichts erkannt" geben kann.
        self.last_error: str | None = None
        self.base_url = (
            local_llm_service.base_url
            if local_llm_service is not None
            else prefer_ipv4_loopback(cfg_get(settings, "local_llm.base_url", "http://localhost:11434"))
        )

    # ------------------------------------------------------------------
    def analyze_image_bytes(self, image_bytes: bytes, prompt: str = DEFAULT_PROMPT) -> str | None:
        """Sendet `image_bytes` (jedes von Ollama/LLaVA akzeptierte Format,
        z.B. PNG/JPEG) an das Vision-Modell. `None` bei Fehler oder wenn
        `vision.enabled=false` ist (Regel 4/9/10) — nie eine Exception.

        Entlädt das Modell danach IMMER wieder aus dem VRAM (auch bei einem
        Fehler mittendrin) — Zieldatei C1.4: "LLaVA und Ollama-LLM teilen
        VRAM, LLaVA nach Analyse sofort entladen". Anders als bei TTS/dem
        Chat-Modell ist Bild-Analyse kein wiederkehrender Hot-Path (max. ein
        paar Mal pro Sitzung) — der erneute Ladevorgang (~30s+) beim
        nächsten Aufruf ist hier ein akzeptabler Kompromiss für dauerhaft
        freies VRAM, anders als z.B. bei der Stimme (siehe TTSService, wo
        genau dieser Tausch bewusst NICHT gemacht wird)."""
        if not self.enabled:
            return None
        self.last_error = None
        if self.provider == "gemini" or (self.provider == "auto" and self._local_missing and self._cloud_usable()):
            return self._analyze_cloud(image_bytes, prompt)
        result = self._analyze_local(image_bytes, prompt)
        if result is not None and _REFUSAL_RE.search(result[:300]):
            # 2026-11-11 (echt gemessen): llava:13b antwortete auf einen Screenshot „Entschuldigung, aber ich kann keine
            # Bilder oder Screenshots … analysieren“ — das ist kein Ergebnis. Wie ein Ausfall behandeln.
            logger.info("Lokales Bildmodell %s hat verweigert — kein Ergebnis", self.model)
            result, self.last_error = None, "local_refused"
            if self.provider == "auto" and self._cloud_usable():
                return self._analyze_cloud(image_bytes, prompt)
            return None
        if result is None and self.last_error in ("model_missing", "memory"):
            if self.last_error == "model_missing":
                self._local_missing = True          # ab jetzt nicht jedes Mal erst lokal scheitern
            # Live-Test 2026-10-27 (echt): mit RAM-Schutz scheiterte schon die Speicherprüfung für das gar nicht
            # installierte LLaVA (~8 GB) — "auto" kam so nie bei Gemini an. Kein Platz lokal ist wie kein Modell.
            if self.provider == "auto" and self._cloud_usable():
                return self._analyze_cloud(image_bytes, prompt)
        return result

    def _cloud_usable(self) -> bool:
        try:
            return self._cloud is not None and bool(self._cloud.is_usable(self.cloud_provider))
        except Exception:  # noqa: BLE001 — Regel 4
            return False

    @staticmethod
    def _shrink(image_bytes: bytes) -> tuple[bytes, str]:
        """Für die Cloud: längste Seite höchstens 1600 px, JPEG — ein Vollbild-PNG wären sonst mehrere MB."""
        try:
            from PIL import Image

            image = Image.open(io.BytesIO(image_bytes))
            image.thumbnail((1600, 1600))
            buf = io.BytesIO()
            image.convert("RGB").save(buf, format="JPEG", quality=85)
            return buf.getvalue(), "image/jpeg"
        except Exception:  # noqa: BLE001 — dann eben unverändert
            return image_bytes, "image/png"

    def _analyze_cloud(self, image_bytes: bytes, prompt: str) -> str | None:
        """Über CloudLLMService (Regel 1/4) und die Datenschleuse (task_type "vision": nur zu image_providers,
        der Begleittext wird bereinigt). Nie eine Exception."""
        if not self._cloud_usable():
            self.last_error = "cloud_unavailable"
            return None
        data, mime = self._shrink(image_bytes)
        content = [{"type": "text", "text": prompt},
                   {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"}}]
        rejected = False
        for model in self.cloud_models:
            try:
                # 20 s je Modell: live brauchten gesunde Modelle < 3 s, ein überlastetes hielt sonst 60 s fest
                result = self._cloud.call_sync(self.cloud_provider, model or None, [{"role": "user", "content": content}],
                                               None, 1024, 20, task_type="vision")
            except Exception as exc:  # noqa: BLE001 — Regel 4: nächstes Modell, am Ende ehrliche Meldung
                logger.warning("Bild-Analyse über %s/%s fehlgeschlagen: %s", self.cloud_provider, model or "Standard", exc)
                rejected = rejected or getattr(exc, "kind", "") == "auth"
                continue
            text = str(result.get("text") or "").strip()
            if text:
                self.last_error = None
                return text
        # 2026-10-29 (Ausfalltest): bei einem abgelehnten Schlüssel half „versuch es gleich noch einmal“ nicht
        self.last_error = "cloud_auth" if rejected else "cloud_failed"
        return None

    def _analyze_local(self, image_bytes: bytes, prompt: str) -> str | None:
        try:
            if self._local is not None:
                self._local.ensure_memory_for(self.model)  # RAM-Guard (Beta 1.6): LLaVA braucht ~8 GB
            b64 = base64.b64encode(image_bytes).decode("ascii")
            # 4.7 (2026-09-27): ohne mmap belegt ein geladenes Modell kaum System-RAM (siehe
            # LocalLLMService.use_mmap) — bewusst nur diese Option, nicht dessen num_ctx.
            r = requests.post(
                f"{self.base_url}/api/generate",
                # think=False: Denk-Modelle wie qwen3-vl schrieben sonst ihr Gedankenprotokoll vor die Antwort
                json={"model": self.model, "prompt": prompt, "images": [b64], "stream": False, "think": False,
                      "options": {"use_mmap": self.use_mmap}},
                timeout=self.timeout,
            )
            r.raise_for_status()
            text = r.json().get("response", "").strip()
            return text or None
        except LocalLLMMemoryError as exc:
            logger.warning("Bild-Analyse abgebrochen: %s", exc)
            self.last_error = "memory"
            return None
        except requests.RequestException as exc:
            # Linie Z1 (2026-10-21): Ollama meldet ein nicht installiertes Modell mit HTTP 404 — das soll
            # Trinity ehrlich sagen statt "nichts erkannt" (die Ziel-Architektur hat kein lokales LLaVA mehr).
            if getattr(getattr(exc, "response", None), "status_code", None) == 404:
                self.last_error = "model_missing"
            logger.warning("Bild-Analyse fehlgeschlagen (%s): %s", self.model, exc)
            return None
        finally:
            if self._local is not None:
                self._local.unload_model(self.model)

    def analyze_screenshot(self, prompt: str = DEFAULT_PROMPT) -> str | None:
        """Screenshot des AKTIVEN Fensters (Zieldatei C1.2: 'macht Screenshot
        des aktiven Fensters'), nicht des ganzen Desktops. Fällt auf einen
        Vollbild-Screenshot zurück, wenn kein aktives Fenster ermittelbar ist
        (Regel 4/10) — lieber ein zu großes Bild als gar keine Antwort."""
        if not self.enabled:
            return None
        try:
            from PIL import ImageGrab
        except ImportError:
            logger.warning("Pillow nicht verfügbar — Screenshot-Analyse nicht möglich")
            return None

        bbox = self._active_window_bbox()
        try:
            image = ImageGrab.grab(bbox=bbox) if bbox else ImageGrab.grab()
        except Exception as exc:  # noqa: BLE001 — Regel 4: z.B. keine Anzeige verfügbar (Remote-Session ohne GPU-Ausgabe)
            logger.warning("Screenshot konnte nicht aufgenommen werden: %s", exc)
            return None

        buf = io.BytesIO()
        image.save(buf, format="PNG")
        return self.analyze_image_bytes(buf.getvalue(), prompt=prompt)

    # ------------------------------------------------------------------
    # WebResearchAgent Feature 3 — Video-/Audio-Analyse
    # ------------------------------------------------------------------
    def analyze_video_frames(self, video_path: str, question: str = "Was passiert in diesem Video?") -> str | None:
        """Extrahiert 1 Frame pro `video_frame_interval_seconds` (Auftrag:
        3s) via opencv-python und schickt jeden Frame einzeln durch
        `analyze_image_bytes()` (keine zweite Ollama-Anbindung — dieselbe
        RAM-Guard-/Timeout-/Unload-Logik gilt automatisch mit). Loggt VORHER
        einen realistischen Zeit-Hinweis (Auftrag) — auf Basis der ECHT
        gemessenen ~18s/Bild dieser Hardware (siehe `_ESTIMATED_SECONDS_
        PER_FRAME`), nicht der im Auftrag angenommenen 2-3s. Bei einem
        30s-Video (10 Frames) sind das grob 3 Minuten, nicht 1.

        None bei `vision.enabled=false`, fehlendem opencv-python, einem
        nicht öffenbaren Video oder wenn kein einziger Frame eine Antwort
        lieferte (Regel 4/10) — nie eine Exception."""
        if not self.enabled:
            return None
        try:
            import cv2
        except ImportError as exc:
            logger.warning("opencv-python nicht installiert — Video-Analyse nicht möglich: %s", exc)
            return None

        capture = cv2.VideoCapture(str(video_path))
        if not capture.isOpened():
            logger.warning("Video konnte nicht geöffnet werden: %s", video_path)
            return None

        try:
            fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
            total_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            frame_interval = max(int(fps * self.video_frame_interval_seconds), 1)
            expected_frames = (total_frames // frame_interval) + 1 if total_frames else 0
            estimated_minutes = (expected_frames * _ESTIMATED_SECONDS_PER_FRAME) / 60
            logger.info(
                "Video-Analyse: %s Frames (alle %ss), ca. %.1f Minuten Wartezeit",
                expected_frames, self.video_frame_interval_seconds, estimated_minutes,
            )

            descriptions: list[str] = []
            index = 0
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                if index % frame_interval == 0:
                    encoded, buf = cv2.imencode(".png", frame)
                    if encoded:
                        description = self.analyze_image_bytes(buf.tobytes(), prompt=question)
                        if description:
                            descriptions.append(f"[{index / fps:.0f}s] {description}")
                index += 1
        finally:
            capture.release()

        if not descriptions:
            return None
        return "\n".join(descriptions)

    def transcribe_audio(self, video_path: str) -> str:
        """Extrahiert den Audiotrack via `ffmpeg` (externe Abhängigkeit, nicht
        pip-installierbar — muss auf PATH liegen, siehe requirements.txt/
        README) als rohes 16kHz-Mono-float32-PCM und reicht es an
        `STTService.transcribe()` weiter (Regel 2: EIN Transkriptions-Pfad,
        keine zweite Whisper-Instanz nur hierfür). Schneller und präziser
        als Frame-für-Frame-Analyse bei gesprochenem Inhalt — sollte
        bevorzugt werden, wenn das Video Ton hat.

        Leerer String bei fehlendem STTService, fehlendem `ffmpeg` oder
        einem Extraktionsfehler (Regel 4/10) — nie eine Exception."""
        if self._stt is None:
            logger.warning("Audio-Transkription nicht möglich — kein STTService verknüpft")
            return ""
        try:
            result = subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(video_path),
                    "-vn", "-ac", "1", "-ar", str(_STT_SAMPLE_RATE), "-f", "f32le", "-",
                ],
                capture_output=True, timeout=self.timeout, check=True,
            )
        except FileNotFoundError:
            logger.warning("ffmpeg nicht auf PATH gefunden — Audio-Extraktion nicht möglich (siehe README)")
            return ""
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            logger.warning("Audio-Extraktion aus %s fehlgeschlagen: %s", video_path, exc)
            return ""

        audio = np.frombuffer(result.stdout, dtype=np.float32)
        if audio.size == 0:
            return ""
        return self._stt.transcribe(audio)

    @staticmethod
    def _active_window_bbox() -> tuple[int, int, int, int] | None:
        try:
            import pygetwindow as gw

            win = gw.getActiveWindow()
            if win is None:
                return None
            # Real beobachtet (Remote-/virtuelle Session): "aktives" Fenster
            # kann mit unplausibler Position gemeldet werden (weit im
            # Negativen, z.B. auf einem nicht sichtbar gerenderten virtuellen
            # Bildschirm) — ein ImageGrab mit so einer Bounding Box liefert
            # dann ein leeres/kaputtes Bild statt eines Fehlers (LLaVA
            # antwortet in dem Fall mit "ich sehe kein Bild", real
            # reproduziert). Lieber sauber auf einen echten Vollbild-
            # Screenshot ausweichen als ein unbrauchbares Bild zu senden.
            if win.left < -100 or win.top < -100 or win.width <= 0 or win.height <= 0:
                logger.debug(
                    "Aktives Fenster hat unplausible Position/Größe (left=%s top=%s w=%s h=%s) — "
                    "nutze Vollbild-Screenshot", win.left, win.top, win.width, win.height,
                )
                return None
            return (win.left, win.top, win.left + win.width, win.top + win.height)
        except Exception as exc:  # noqa: BLE001 — Regel 4: kein Fenstermanager/keine Anzeige verfügbar
            logger.debug("Aktives Fenster nicht ermittelbar, nutze Vollbild-Screenshot: %s", exc)
            return None
