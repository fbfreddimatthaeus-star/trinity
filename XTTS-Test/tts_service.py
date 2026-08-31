"""
TTSService (XTTS-Test) — isolierter Tester, gebaut nach dem Nutzer-Prompt
vom 2026-08-30. Ziel: pruefen ob XTTS v2 auf der AMD RX 6800 XT (ROCm)
laeuft und wie die Stimmqualitaet ist, mit einer Klassenschnittstelle die
sich 1:1 an Trinitys echtem TTSService orientiert (siehe
backend/services/tts_service.py) — FALLS die Qualitaet ueberzeugt, laesst
sich das Muster von dort uebernehmen (nicht automatisch kopiert, siehe
README.md "Nach dem Test").

Fallback-Reihenfolge: XTTS lokal -> ElevenLabs -> pyttsx3 (immer verfuegbar).

WICHTIG — Abweichung vom Original-Prompt: "pip install torch ... --index-url
.../rocm6.0" ist eine LINUX-ONLY-URL (keine Windows-Wheels dort, exakt das
gleiche Problem wie beim Qwen3-TTS-Versuch vorhin). Diese venv nutzt
stattdessen den bereits verifizierten AMD-ROCm-Nightly-Build fuer Windows
(gfx103X-dgpu, siehe requirements.txt/README.md) — torch.cuda.* meldet sich
darueber transparent als "cuda", genau wie beim Qwen3-TTS-Server.
"""
import json
import time
import wave
from pathlib import Path
from typing import Optional

import requests
import winsound

HERE = Path(__file__).resolve().parent
MIN_FREE_VRAM_GB = 5.0


class TTSService:
    def __init__(self, settings: dict):
        self.settings = settings
        tts_cfg = settings.get("tts", {})
        self.engine_pref = tts_cfg.get("engine", "auto")  # 'auto' | 'xtts' | 'elevenlabs' | 'pyttsx3'

        xtts_cfg = tts_cfg.get("xtts", {})
        self._xtts_model_name = xtts_cfg.get("model", "tts_models/multilingual/multi-dataset/xtts_v2")
        self._xtts_device_pref = xtts_cfg.get("device", "cuda")
        self._xtts_language = xtts_cfg.get("language", "de")
        self._xtts_reference = xtts_cfg.get("reference_audio", "reference.wav")
        self._unload_after_use = tts_cfg.get("unload_after_use", False)

        el_cfg = tts_cfg.get("elevenlabs", {})
        self._el_api_key = el_cfg.get("api_key", "")
        self._el_voice_id = el_cfg.get("voice_id", "")

        self._xtts_model = None
        self._xtts_device = None  # tatsaechlich genutztes Device, erst nach _ensure_xtts() bekannt
        self._active_engine = None  # zuletzt erfolgreich genutzte Engine, fuer get_status()
        self._last_gen_seconds = None

        self._decide_startup_engine()

    # --- Start: welche Engine ist ueberhaupt realistisch nutzbar? --------------
    def _decide_startup_engine(self):
        """Loggt beim Start, welche Engine vermutlich genutzt wird — lädt XTTS
        NICHT schon hier (das passiert lazy beim ersten _speak_xtts()-Aufruf,
        siehe _ensure_xtts()), prüft aber ob genug VRAM frei waere."""
        if self.engine_pref in ("auto", "xtts"):
            free_gb = self._free_vram_gb()
            if free_gb is None:
                print("[TTSService] Keine GPU (ROCm/CUDA) erkannt — XTTS würde auf CPU laufen (langsam).")
            elif free_gb < MIN_FREE_VRAM_GB:
                print(f"[TTSService] Nur {free_gb:.1f} GB VRAM frei (< {MIN_FREE_VRAM_GB} GB) — "
                      f"XTTS wird beim ersten Aufruf übersprungen, direkt Fallback.")
            else:
                print(f"[TTSService] {free_gb:.1f} GB VRAM frei — XTTS wird beim ersten Aufruf geladen.")
        print(f"[TTSService] engine_pref='{self.engine_pref}', ElevenLabs-Key gesetzt: {bool(self._el_api_key)}")

    @staticmethod
    def _free_vram_gb() -> Optional[float]:
        try:
            import torch
            if not torch.cuda.is_available():
                return None
            free, _total = torch.cuda.mem_get_info(0)
            return free / 1e9
        except Exception:
            return None

    # --- Kernmethode -------------------------------------------------------------
    def speak(self, text: str) -> bool:
        if not text or not text.strip():
            return False

        if self.engine_pref in ("auto", "xtts"):
            if self._speak_xtts(text):
                self._active_engine = "xtts"
                return True
            print("[TTSService] XTTS nicht verfügbar/fehlgeschlagen, falle zurück auf ElevenLabs.")

        if self.engine_pref in ("auto", "xtts", "elevenlabs"):
            if self._speak_elevenlabs(text):
                self._active_engine = "elevenlabs"
                return True
            print("[TTSService] ElevenLabs nicht verfügbar/fehlgeschlagen, falle zurück auf pyttsx3.")

        if self._speak_pyttsx3(text):
            self._active_engine = "pyttsx3"
            return True

        print("[TTSService] Alle Stufen fehlgeschlagen.")
        self._active_engine = None
        return False

    # --- Stufe 1: XTTS lokal -----------------------------------------------------
    def _ensure_xtts(self):
        """Laedt XTTS einmalig (lazy). Versucht zuerst das bevorzugte Device
        (Standard 'cuda' — ueber ROCm transparent die AMD-GPU), faellt bei
        jedem Fehler automatisch auf CPU zurueck statt abzustuerzen."""
        if self._xtts_model is not None:
            return self._xtts_model

        free_gb = self._free_vram_gb()
        if self._xtts_device_pref == "cuda" and (free_gb is None or free_gb < MIN_FREE_VRAM_GB):
            reason = "keine GPU erkannt" if free_gb is None else f"nur {free_gb:.1f} GB frei"
            print(f"[TTSService] XTTS: {reason} (< {MIN_FREE_VRAM_GB} GB) — überspringe XTTS für diesen Aufruf.")
            return None

        from TTS.api import TTS

        device = self._xtts_device_pref
        try:
            print(f"[TTSService] Lade XTTS ('{self._xtts_model_name}') auf Device '{device}' ...")
            t0 = time.time()
            model = TTS(self._xtts_model_name).to(device)
            print(f"[TTSService] XTTS geladen in {time.time()-t0:.1f}s auf '{device}'.")
        except Exception as e:
            print(f"[TTSService] Laden auf '{device}' fehlgeschlagen ({e}) — Fallback auf CPU.")
            try:
                device = "cpu"
                t0 = time.time()
                model = TTS(self._xtts_model_name).to(device)
                print(f"[TTSService] XTTS geladen in {time.time()-t0:.1f}s auf 'cpu' (Fallback).")
            except Exception as e2:
                print(f"[TTSService] XTTS-Laden auch auf CPU fehlgeschlagen: {e2}")
                return None

        self._xtts_model = model
        self._xtts_device = device
        return model

    def _speak_xtts(self, text: str) -> bool:
        model = self._ensure_xtts()
        if model is None:
            return False

        ref_path = HERE / self._xtts_reference
        if not ref_path.exists():
            print(f"[TTSService] Referenz-Audio fehlt: {ref_path} — kann nicht klonen. "
                  f"Siehe README.md, wie man reference.wav bereitstellt.")
            return False

        try:
            t0 = time.time()
            model.tts_to_file(
                text=text,
                speaker_wav=str(ref_path),
                language=self._xtts_language,
                file_path=str(HERE / "output.wav"),
            )
            self._last_gen_seconds = time.time() - t0
            print(f"[TTSService] XTTS-Synthese fertig in {self._last_gen_seconds:.1f}s.")

            winsound.PlaySound(str(HERE / "output.wav"), winsound.SND_FILENAME)

            if self._unload_after_use:
                self._unload_xtts()
            return True
        except Exception as e:
            print(f"[TTSService] XTTS-Synthese-Fehler: {e}")
            return False

    def _unload_xtts(self):
        if self._xtts_model is None:
            return
        try:
            import torch
            del self._xtts_model
            self._xtts_model = None
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            print("[TTSService] XTTS aus dem Speicher entladen (unload_after_use=true).")
        except Exception as e:
            print(f"[TTSService] Entladen fehlgeschlagen: {e}")

    # --- Stufe 2: ElevenLabs -------------------------------------------------------
    def _speak_elevenlabs(self, text: str) -> bool:
        if not self._el_api_key or not self._el_voice_id:
            return False
        try:
            url = f"https://api.elevenlabs.io/v1/text-to-speech/{self._el_voice_id}"
            headers = {"xi-api-key": self._el_api_key, "Content-Type": "application/json", "Accept": "audio/*"}
            payload = {"text": text, "model_id": "eleven_multilingual_v2"}
            resp = requests.post(url, headers=headers, params={"output_format": "pcm_24000"}, json=payload, timeout=15)
            if resp.status_code != 200:
                print(f"[TTSService] ElevenLabs HTTP {resp.status_code}: {resp.text[:200]}")
                return False
            out = HERE / "output.wav"
            with wave.open(str(out), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(24000)
                wf.writeframes(resp.content)
            winsound.PlaySound(str(out), winsound.SND_FILENAME)
            return True
        except Exception as e:
            print(f"[TTSService] ElevenLabs-Fehler: {e}")
            return False

    # --- Stufe 3: pyttsx3 (immer verfuegbar) ----------------------------------------
    def _speak_pyttsx3(self, text: str) -> bool:
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.save_to_file(text, str(HERE / "output.wav"))
            engine.runAndWait()
            engine.stop()
            winsound.PlaySound(str(HERE / "output.wav"), winsound.SND_FILENAME)
            return True
        except Exception as e:
            print(f"[TTSService] pyttsx3-Fehler: {e}")
            return False

    # --- Status ---------------------------------------------------------------------
    def get_status(self) -> dict:
        free_gb = self._free_vram_gb()
        status = {
            "active_engine": self._active_engine,
            "xtts_loaded": self._xtts_model is not None,
            "xtts_device": self._xtts_device,
            "vram_free_gb": round(free_gb, 2) if free_gb is not None else None,
            "last_generation_seconds": round(self._last_gen_seconds, 2) if self._last_gen_seconds else None,
        }
        try:
            import torch
            if torch.cuda.is_available():
                status["vram_allocated_gb"] = round(torch.cuda.memory_allocated(0) / 1e9, 2)
        except Exception:
            pass
        return status


if __name__ == "__main__":
    # Direkter Test ohne Referenz-Audio: prueft nur ob die Kette technisch
    # laeuft (faellt ohne reference.wav automatisch auf pyttsx3 zurueck).
    settings = json.loads((HERE / "settings_test.json").read_text(encoding="utf-8"))
    svc = TTSService(settings)
    ok = svc.speak("Dies ist ein Test.")
    print("Erfolgreich:", ok)
    print("Status:", svc.get_status())
