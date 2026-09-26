"""
ImageGenService — Langzeit-Ziel "Bild-Generierung" (TRINITY_Zieldatei.md):
lokale Text-zu-Bild-Erzeugung über ein kleines, few-step-optimiertes
Stable-Diffusion-Modell (Standard: stabilityai/sd-turbo, via `diffusers`).

Hardware-Realität (siehe STATUS.md Phase 7 — dasselbe Limit trifft hier
erneut zu): PyTorch hat unter Windows keine ROCm/DirectML-Wheels für die
AMD RX 6800 XT, unabhängig davon dass Ollama dieselbe GPU über ihren eigenen
Runtime sehr wohl nutzt. Ein Wechsel auf `torch-directml` würde eine ältere,
fest gepinnte Torch-Version verlangen und hätte reales Risiko, das im selben
venv bereits funktionierende faster-whisper/coqui-tts-Torch (2.14+cpu) zu
zerbrechen (Regel: keine Stack-Änderung ohne Rücksprache) — deshalb bewusst
NICHT gemacht. Bild-Generierung läuft hier auf CPU; das Turbo-Modell braucht
dafür nur 1-4 Inferenz-Schritte statt der üblichen 20-50, genau um auf
langsamerer Hardware nutzbar zu bleiben. Reale Latenz-Messung siehe STATUS.md.

Wie VisionService/GameModeService: eigener Lebenszyklus für ein
speicherhungriges Modell auf einer 16GB-Maschine mit bereits dokumentiertem
Speicher-Engpass (siehe STATUS.md "Bekannte Probleme"). Die Pipeline wird
lazy geladen und nach JEDER Generierung wieder vollständig freigegeben
(del + gc.collect()) statt dauerhaft im RAM gehalten zu werden — anders als
z.B. bei der Stimme (TTSService) ist Bild-Generierung kein wiederkehrender
Hot-Path, der erneute Ladevorgang beim nächsten Aufruf ist ein akzeptabler
Kompromiss für dauerhaft freien RAM. Vor dem Laden wird best-effort
LocalLLMService.unload_all() aufgerufen, damit Ollama nicht gleichzeitig um
denselben RAM konkurriert (Regel 4: darf die Bild-Generierung nie verhindern,
nur ein Best-Effort-Schritt davor).
"""
from __future__ import annotations

import base64
import gc
import importlib.util
import io
import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.image_gen_service")


@dataclass
class ImageGenResult:
    path: str
    data_url: str
    prompt: str
    elapsed_seconds: float


def _slugify(text: str, max_len: int = 40) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug or "bild")[:max_len]


class ImageGenService:
    def __init__(self, settings: dict, local_llm_service=None):
        self.enabled = cfg_get(settings, "image_gen.enabled", False)
        self.model_id = cfg_get(settings, "image_gen.model", "stabilityai/sd-turbo")
        self.steps = cfg_get(settings, "image_gen.steps", 2)
        self.size = cfg_get(settings, "image_gen.size", 512)
        self.device = cfg_get(settings, "image_gen.device", "cpu")
        self.output_dir = Path(cfg_get(settings, "image_gen.output_dir", "outputs/images"))
        self._local = local_llm_service
        self.last_error: str | None = None

    @staticmethod
    def packages_available() -> bool:
        """torch + diffusers sind seit 2026-09-26 optional (backend/requirements-optional.txt)."""
        return all(importlib.util.find_spec(name) is not None for name in ("torch", "diffusers"))

    # ------------------------------------------------------------------
    def generate(self, prompt: str) -> ImageGenResult | None:
        """Erzeugt ein Bild aus `prompt`. `None` bei Fehler oder wenn
        `image_gen.enabled=false` ist (Regel 4/9/10) — nie eine Exception,
        egal was beim Modell-Laden/der Inferenz schiefgeht."""
        if not self.enabled:
            return None
        prompt = (prompt or "").strip()
        if not prompt:
            return None
        # Ohne die optionalen Pakete gar nicht erst Ollama entladen (B5, 2026-09-26).
        if not self.packages_available():
            self.last_error = "missing_packages"
            logger.warning("Bild-Generierung: torch/diffusers fehlen — optionale Pakete mit install.bat /full nachholen")
            return None
        self.last_error = None

        if self._local is not None:
            try:
                self._local.unload_all()
            except Exception as exc:  # noqa: BLE001 — Regel 4: darf Bild-Gen nie verhindern
                logger.debug("Ollama-Entladen vor Bild-Generierung übersprungen: %s", exc)

        pipe = None
        try:
            start = time.monotonic()
            pipe = self._build_pipeline()
            image = pipe(
                prompt=prompt,
                num_inference_steps=self.steps,
                guidance_scale=0.0,
                height=self.size,
                width=self.size,
            ).images[0]
            elapsed = time.monotonic() - start
            logger.info(
                "Bild erzeugt in %.1fs (%s, %d Schritte, %dx%d)",
                elapsed, self.model_id, self.steps, self.size, self.size,
            )

            self.output_dir.mkdir(parents=True, exist_ok=True)
            filename = f"{time.strftime('%Y%m%d-%H%M%S')}_{_slugify(prompt)}.png"
            path = self.output_dir / filename
            image.save(path, format="PNG")

            buf = io.BytesIO()
            image.save(buf, format="PNG")
            data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

            return ImageGenResult(path=str(path), data_url=data_url, prompt=prompt, elapsed_seconds=elapsed)
        except Exception as exc:  # noqa: BLE001 — Regel 4: nie crashen, Aufrufer bekommt None
            logger.warning("Bild-Generierung fehlgeschlagen (%s): %s", self.model_id, exc)
            return None
        finally:
            # Pipeline nie dauerhaft im RAM halten (siehe Moduldoc) — auf
            # dieser 16GB-Maschine mit bereits dokumentiertem Speicher-Engpass
            # wichtiger als die Neu-Ladezeit beim nächsten Aufruf.
            del pipe
            gc.collect()

    # ------------------------------------------------------------------
    def _build_pipeline(self):
        """Eigene Methode statt Inline-Import in generate() — Tests patchen
        genau diese Stelle (siehe test_image_gen_service.py), damit kein
        echtes `diffusers`/`torch`/Modell-Download in der normalen Testsuite
        nötig ist."""
        import torch
        from diffusers import AutoPipelineForText2Image

        pipe = AutoPipelineForText2Image.from_pretrained(
            self.model_id, torch_dtype=torch.float32,
        )
        pipe.set_progress_bar_config(disable=True)
        return pipe.to(self.device)
