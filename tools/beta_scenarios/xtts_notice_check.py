"""XTTS-Langsam-Meldung Ende-zu-Ende: kommt „Sprachausgabe dauert länger …“ rechtzeitig im Chat an?

    python tools/beta_scenarios/xtts_notice_check.py [--model qwen2.5:0.5b] [--keep]

Startet das echte Backend im Sandkasten (Port 18766) mit tts.engine "xtts": echtes XTTS v2 auf
dem Prozessor, Stimme aus electron/assets/voices/reference.wav, Wiedergabe über das virtuelle
Audio-Modul (stumm), die Windows-Stimme (pyttsx3) ebenfalls stumm. Schickt zwei Chat-Nachrichten
über den WebSocket wie das HUD und misst je: Antworttext, system_notice "tts_slow", Ende der
Sprachausgabe (speaking -> idle).

Bestanden, wenn die Meldung beim ersten Satz spätestens LATE_SECONDS nach dem Antworttext kommt:
XTTS importiert und lädt beim ersten Sprechen erst (~25-35 s), die Meldung muss VOR dieser Stille
kommen. Der zweite Satz misst nur die warme Latenz (die Meldung kommt höchstens einmal pro Stunde).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PY = ROOT / "venv" / "Scripts" / "python.exe"
PORT = 18766
LATE_SECONDS = 5.0
QUESTIONS = [
    "Sag mir in einem kurzen Satz, wie das Wetter im Herbst oft ist.",
    "Und im Frühling? Auch nur ein Satz.",
]
sys.path.insert(0, str(HERE))
import sandbox  # noqa: E402


def backend(box: Path) -> None:
    """Läuft im Kindprozess: Sandkasten-Backend mit echtem XTTS, alles stumm."""
    level = box / "virtual_mic_level.txt"
    level.write_text("0.0005", encoding="utf-8")
    os.environ["TRINITY_VIRTUAL_MIC_LEVEL_FILE"] = str(level)
    sys.path.insert(0, str(HERE / "virtual_mic"))            # sounddevice -> stumme Wiedergabe
    sandbox.enter_sandbox(box, mute=False)
    from backend.services.tts_service import TTSService

    TTSService._speak_pyttsx3 = lambda self, text, interrupt_event=None: True   # Windows-Stimme stumm
    from backend import main as backend_main

    backend_main.main()


def listening() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


async def ask(ws, text: str, timeout: float = 400) -> dict:
    await ws.send(json.dumps({"type": "text", "text": text}))
    started, seen = time.monotonic(), {}
    while time.monotonic() - started < timeout:
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=30))
        except asyncio.TimeoutError:
            continue
        t = round(time.monotonic() - started, 1)
        kind = msg.get("type")
        if kind == "system_notice" and msg.get("code") == "tts_slow":
            seen.setdefault("tts_slow", t)
        elif kind == "message" and msg.get("role") == "trinity" and msg.get("text"):
            seen.setdefault("antwort", t)
            seen.setdefault("text", msg["text"][:70])
        elif kind == "state" and msg.get("state") == "speaking":
            seen.setdefault("speaking", t)
        elif kind == "state" and msg.get("state") == "idle" and "speaking" in seen:
            seen["fertig"] = t
            break
    return seen


async def drive(box: Path) -> list[dict]:
    import websockets

    async with websockets.connect(sandbox.ws_url(box, PORT), open_timeout=10) as ws:
        return [await ask(ws, q) for q in QUESTIONS]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="qwen2.5:0.5b")
    parser.add_argument("--box", type=Path, default=Path(os.environ.get("TEMP", "/tmp")) / "trinity-xttsbox")
    parser.add_argument("--keep", action="store_true", help="Sandkasten danach nicht löschen")
    parser.add_argument("--backend", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.backend:
        backend(args.box)
        return 0
    sys.stdout.reconfigure(errors="replace")
    if listening():
        print(f"FAIL Port {PORT} ist schon belegt")
        return 1

    settings_file = sandbox.prepare(args.box, model=args.model)
    settings = json.loads(settings_file.read_text(encoding="utf-8"))
    settings.setdefault("tts", {})["engine"] = "xtts"
    settings.setdefault("websocket", {})["port"] = PORT
    settings_file.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")

    out = open(args.box / "backend.out", "wb")
    proc = subprocess.Popen([str(PY), "-u", str(Path(__file__).resolve()), "--backend", "--box", str(args.box)],
                            cwd=ROOT, stdout=out, stderr=subprocess.STDOUT,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        deadline = time.monotonic() + 180
        while not listening():
            if time.monotonic() > deadline or proc.poll() is not None:
                print("FAIL Backend startet nicht, siehe", args.box / "backend.out")
                return 1
            time.sleep(1)
        cold, warm = asyncio.run(drive(args.box))
    finally:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        out.close()
        if not args.keep:
            import shutil

            shutil.rmtree(args.box, ignore_errors=True)

    for name, seen in (("kalt", cold), ("warm", warm)):
        print(f"{name}: Antwort nach {seen.get('antwort', '—')} s, Meldung nach {seen.get('tts_slow', '—')} s, "
              f"Sprachausgabe fertig nach {seen.get('fertig', '—')} s | „{seen.get('text', '')}“")
    ok = ("antwort" in cold and "fertig" in cold and "tts_slow" in cold
          and cold["tts_slow"] <= cold["antwort"] + LATE_SECONDS and "fertig" in warm)
    print("BESTANDEN" if ok else "NICHT BESTANDEN")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
