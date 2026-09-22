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

import requests

from backend.services.config import get as cfg_get
from backend.services.local_llm_service import LocalLLMMemoryError

logger = logging.getLogger("trinity.vision_service")

DEFAULT_PROMPT = "Beschreibe kurz und auf Deutsch, was auf diesem Bild zu sehen ist."


class VisionService:
    def __init__(self, settings: dict, local_llm_service=None):
        self.enabled = cfg_get(settings, "vision.enabled", False)
        self.model = cfg_get(settings, "vision.model", "llava:13b")
        # Eigener, spürbar höherer Default-Timeout als der normale Chat-Pfad
        # (40s) — ein 13B-Vision-Modell inkl. Bild-Encoding braucht auf
        # dieser Hardware real gemessen deutlich länger als ein reiner
        # Text-Turn (siehe STATUS.md nach dem ersten echten Test).
        self.timeout = cfg_get(settings, "vision.timeout_seconds", 90)
        self._local = local_llm_service
        # Beta 1.6: warum der letzte Aufruf kein Ergebnis lieferte ("memory" =
        # zu wenig Arbeitsspeicher zum Laden von LLaVA), damit der Orchestrator
        # eine ehrliche Antwort statt "nichts erkannt" geben kann.
        self.last_error: str | None = None
        self.base_url = (
            local_llm_service.base_url
            if local_llm_service is not None
            else cfg_get(settings, "local_llm.base_url", "http://localhost:11434")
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
        try:
            if self._local is not None:
                self._local.ensure_memory_for(self.model)  # RAM-Guard (Beta 1.6): LLaVA braucht ~8 GB
            b64 = base64.b64encode(image_bytes).decode("ascii")
            r = requests.post(
                f"{self.base_url}/api/generate",
                json={"model": self.model, "prompt": prompt, "images": [b64], "stream": False},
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
