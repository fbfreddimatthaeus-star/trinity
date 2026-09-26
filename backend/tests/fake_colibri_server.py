"""Nachbau eines `coli serve`-Servers für die Tests (OpenAI-kompatibel + Brio).

Als Skript: `python fake_colibri_server.py serve --model <ordner> --host 127.0.0.1 --port <p>`
(genau die Argumente, die ColibriService._command() an coli übergibt)."""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    requests_seen: list = []

    def log_message(self, *args):  # noqa: D401 — keine Konsolenausgabe in Tests
        return

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path == "/health":
            self._json(200, {"status": "ok"})
        elif self.path == "/v1/models":
            self._json(200, {"data": [{"id": "glm-5.2"}]})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        Handler.requests_seen.append((self.path, payload, dict(self.headers)))
        if self.path == "/v1/brio":
            # Antwortform der echten Engine (openai_server.py v1.12.1, live geprüft 2026-09-26):
            # "choices" nach p absteigend sortiert, nicht in der Reihenfolge der Optionen.
            options = payload.get("options", [])
            probs = [0.1] * len(options)
            if probs:
                probs[-1] = 1.0 - 0.1 * (len(options) - 1)
            choices = sorted(({"option": o, "p": p, "logprob": -1.0, "tokens": 1, "mean_logprob": -1.0}
                              for o, p in zip(options, probs)), key=lambda c: -c["p"])
            self._json(200, {"object": "brio.choice", "answer": choices[0]["option"] if choices else "",
                             "entropy": 0.42, "normalize": "mean", "choices": choices})
            return
        if self.path != "/v1/chat/completions":
            self._json(404, {"error": "not found"})
            return
        last = payload["messages"][-1]["content"]
        if "FEHLER" in last:
            self._json(400, {"error": "bad model"})
            return
        answer = f"<think>denke</think>GLM sagt: {last}"
        if payload.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for part in ("GLM ", "sagt: ", last):
                event = {"choices": [{"delta": {"content": part}}]}
                self.wfile.write(f"data: {json.dumps(event)}\n\n".encode("utf-8"))
            self.wfile.write(b'data: {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}}\n\n')
            self.wfile.write(b"data: [DONE]\n\n")
            return
        self._json(200, {
            "choices": [{"message": {"role": "assistant", "content": answer}}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 5},
        })


def start_in_thread(host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    args = sys.argv[1:]
    port = int(args[args.index("--port") + 1]) if "--port" in args else 8000
    host = args[args.index("--host") + 1] if "--host" in args else "127.0.0.1"
    ThreadingHTTPServer((host, port), Handler).serve_forever()
