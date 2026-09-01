"""
XTTS-Server — richtige Trinity-Integration (Nutzerwunsch 2026-09-01): laeuft
in dieser eigenen Python-3.12-Umgebung (XTTS-Test/venv, ROCm-Nightly-PyTorch
fuer die AMD RX 6800 XT, siehe README.md) NEBEN dem normalen Trinity-Backend
(Python 3.11) — gleiches Architekturmuster wie qwen3_tts_env/server.py und
Ollama: haelt das Modell dauerhaft im VRAM, beantwortet Sprachsynthese-
Anfragen per HTTP, TTSService (im 3.11-Hauptprozess) spricht diesen Server
ganz normal wie jede andere lokale TTS-Stufe an.

Standardstimme: eingebauter XTTS-Studio-Sprecher "Ana Florence" (58 Stimmen
im Modell eingebaut, mit dem Nutzer per Hoerprobe abgeglichen, siehe
STATUS.md) — bewusst KEIN Voice-Cloning (kein speaker_wav noetig), das
haelt den Server ohne Referenz-Audio sofort einsatzbereit. Sprache per
Default Deutsch (XTTS v2 unterstuetzt Deutsch nativ, anders als Kokoro).

Start: XTTS-Test\\venv\\Scripts\\python.exe XTTS-Test\\server.py
(oder ueber start-xtts-server.bat im Projekt-Root)

Startet NIEMALS automatisch mit Trinity — gleiches Prinzip wie Ollama/
Qwen3-TTS: optionaler externer Dienst, TTSService faellt sauber auf Piper
zurueck wenn dieser Server nicht laeuft (siehe backend/services/tts_service.py).
"""
import io
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8767
MODEL_ID = "tts_models/multilingual/multi-dataset/xtts_v2"
DEFAULT_SPEAKER = "Ana Florence"
DEFAULT_LANGUAGE = "de"
FALLBACK_SAMPLE_RATE = 24000  # falls synthesizer.output_sample_rate fehlen sollte

model = None
device = None
sample_rate = FALLBACK_SAMPLE_RATE


def load_model():
    global model, device, sample_rate
    import torch
    from TTS.api import TTS

    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        print("WARNUNG: Keine GPU (ROCm/CUDA) erkannt — XTTS laeuft auf CPU "
              "(deutlich langsamer, siehe README.md/STATUS.md).", file=sys.stderr)
    print(f"Lade {MODEL_ID} auf '{device}' ...", flush=True)
    model = TTS(MODEL_ID).to(device)
    sample_rate = getattr(model.synthesizer, "output_sample_rate", FALLBACK_SAMPLE_RATE)
    if DEFAULT_SPEAKER not in (model.speakers or []):
        print(f"WARNUNG: Standardstimme '{DEFAULT_SPEAKER}' nicht im Modell gefunden "
              f"(gefunden: {len(model.speakers or [])} Stimmen) — /synthesize schlaegt "
              f"ohne expliziten 'speaker' fehl.", file=sys.stderr)
    print(f"Modell geladen (Device={device}, Sample-Rate={sample_rate}Hz, "
          f"{len(model.speakers or [])} Stimmen). Server bereit.", flush=True)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"{self.address_string()} - {fmt % args}", flush=True)

    def do_GET(self):
        if self.path == "/health":
            self._send_json(200, {"ready": model is not None, "device": device})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/synthesize":
            self._send_json(404, {"error": "not found"})
            return
        if model is None:
            self._send_json(503, {"error": "Modell nicht geladen (siehe Server-Log)"})
            return

        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
            text = (body.get("text") or "").strip()
            speaker = (body.get("speaker") or DEFAULT_SPEAKER).strip()
            language = (body.get("language") or DEFAULT_LANGUAGE).strip()
            if not text:
                self._send_json(400, {"error": "'text' fehlt"})
                return

            import numpy as np
            import soundfile as sf

            wav = model.tts(text=text, speaker=speaker, language=language)
            pcm = np.array(wav, dtype=np.float32)

            buf = io.BytesIO()
            sf.write(buf, pcm, sample_rate, format="WAV")
            audio_bytes = buf.getvalue()

            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(audio_bytes)))
            self.end_headers()
            self.wfile.write(audio_bytes)
        except Exception as e:
            print(f"Synthese-Fehler: {e}", file=sys.stderr, flush=True)
            self._send_json(500, {"error": str(e)})

    def _send_json(self, status, payload):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    load_model()
    server = ThreadingHTTPServer(("localhost", PORT), Handler)
    print(f"XTTS-Server laeuft auf http://localhost:{PORT} (bereit: {model is not None})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Server wird beendet.", flush=True)
