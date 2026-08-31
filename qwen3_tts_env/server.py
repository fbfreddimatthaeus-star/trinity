"""
Qwen3-TTS-Server — Punkt 5 (2026-08-30): laeuft in einer eigenen Python-3.12-
Umgebung (qwen3_tts_env/venv, ROCm-Nightly-PyTorch fuer die AMD RX 6800 XT,
siehe STATUS.md) NEBEN dem normalen Trinity-Backend (Python 3.11). Haelt das
Modell dauerhaft im VRAM (analog zu Ollama fuer das lokale LLM) und beantwortet
Sprachsynthese-Anfragen per HTTP, damit TTSService (im 3.11-Hauptprozess) es
ganz normal wie jede andere lokale TTS-Stufe ansprechen kann.

Start: qwen3_tts_env\venv\Scripts\python.exe qwen3_tts_env\server.py
(oder ueber start-qwen3-tts-server.bat im Projekt-Root)

Startet NIEMALS automatisch mit Trinity — gleiches Prinzip wie Ollama:
optionaler externer Dienst, TTSService faellt sauber auf Kokoro/pyttsx3
zurueck wenn dieser Server nicht laeuft (siehe tts_service.py).
"""
import io
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8766
MODEL_ID = "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
DEFAULT_INSTRUCT = "A warm, thoughtful young woman with a clear voice and a calm, reflective delivery."

model = None


def load_model():
    global model
    import torch
    from qwen_tts import Qwen3TTSModel

    if not torch.cuda.is_available():
        print("FEHLER: Keine GPU (ROCm/CUDA) erkannt — Server startet trotzdem, "
              "meldet sich aber als nicht bereit.", file=sys.stderr)
        return
    print(f"Lade {MODEL_ID} auf {torch.cuda.get_device_name(0)} ...", flush=True)
    model = Qwen3TTSModel.from_pretrained(MODEL_ID, device_map="cuda:0", dtype=torch.bfloat16)
    print("Modell geladen, Server bereit.", flush=True)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"{self.address_string()} - {fmt % args}", flush=True)

    def do_GET(self):
        if self.path == "/health":
            self._send_json(200, {"ready": model is not None})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/synthesize":
            self._send_json(404, {"error": "not found"})
            return
        if model is None:
            self._send_json(503, {"error": "Modell nicht geladen (keine GPU erkannt?)"})
            return

        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
            text = (body.get("text") or "").strip()
            instruct = (body.get("instruct") or DEFAULT_INSTRUCT).strip()
            language = body.get("language") or "English"
            if not text:
                self._send_json(400, {"error": "'text' fehlt"})
                return

            import soundfile as sf

            wavs, sr = model.generate_voice_design(text=text, language=language, instruct=instruct)
            buf = io.BytesIO()
            sf.write(buf, wavs[0], sr, format="WAV")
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
    print(f"Qwen3-TTS-Server laeuft auf http://localhost:{PORT} (bereit: {model is not None})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Server wird beendet.", flush=True)
