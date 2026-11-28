"""„Schließe <App>“ echt: schließt Trinity höflich und meldet ehrlich, wenn die App nachfragt?

    python tools/beta_scenarios/close_app_check.py [--model qwen2.5:14b] [--keep]

Startet das echte Backend im Sandkasten (Port 18767, Sprachausgabe stumm) mit einem zusätzlichen
apps.json-Eintrag „speichertest“ -> mshta.exe und öffnet zweimal eine kleine HTA-Anwendung:
  1. ohne Rückfrage   -> „Schließe Speichertest“ muss „… geschlossen.“ melden, die App ist weg
  2. mit Rückfrage (onbeforeunload, wie „Änderungen speichern?“ in Word)
                      -> Trinity muss „… noch offen …“ melden, App und Rückfrage bleiben stehen
Geschickt wird über den WebSocket wie vom HUD; die Aktion wählt das echte Modell (windows-Intent),
darum standardmäßig mit den Modellen aus settings.json — danach `ollama stop <modell>`.
Läuft schon ein mshta.exe, bricht es ab (close_app würde auch dessen Fenster ansprechen).
"""
from __future__ import annotations

import argparse
import asyncio
import ctypes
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
MSHTA = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "mshta.exe"
PORT = 18767
COMMAND = "Schließe Speichertest"
HTA = """<html><head><title>Speichertest</title>
<HTA:APPLICATION ID="speichertest" APPLICATIONNAME="Speichertest"/>
<script language="javascript">{script}</script>
</head><body><p>Ungespeicherter Text (Trinity-Test)</p></body></html>
"""
ASK_BEFORE_CLOSING = 'window.onbeforeunload = function () { return "Ungespeicherte Aenderungen"; };'
sys.path.insert(0, str(HERE))
import sandbox  # noqa: E402


def listening() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def mshta_running() -> list[int]:
    import psutil

    return [p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "mshta.exe"]


def windows_of(pid: int) -> list[str]:
    """Sichtbare Fenster eines Prozesses als "Klasse:Titel" (#32770 = Dialog, hier die Rückfrage)."""
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[str] = []

    def callback(hwnd, _lparam):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
            title, cls = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, title, 256)
            user32.GetClassNameW(hwnd, cls, 256)
            found.append(f"{cls.value}:{title.value}")
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(callback), 0)
    return found


def open_hta(path: Path) -> subprocess.Popen:
    proc = subprocess.Popen([str(MSHTA), str(path)])
    deadline = time.monotonic() + 15
    while not windows_of(proc.pid):
        if time.monotonic() > deadline:
            raise RuntimeError("HTA-Fenster erscheint nicht")
        time.sleep(0.3)
    return proc


async def say(box: Path, text: str, timeout: float = 180) -> str:
    import websockets

    async with websockets.connect(sandbox.ws_url(box, PORT), open_timeout=10) as ws:
        await ws.send(json.dumps({"type": "text", "text": text}))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
            except asyncio.TimeoutError:
                continue
            if msg.get("type") == "message" and msg.get("role") == "trinity" and msg.get("text"):
                return str(msg["text"])
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", help="Standard: die Modelle aus settings.json (die Aktion muss das Modell wählen)")
    parser.add_argument("--box", type=Path, default=Path(os.environ.get("TEMP", "/tmp")) / "trinity-closebox")
    parser.add_argument("--keep", action="store_true", help="Sandkasten danach nicht löschen")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    if sys.platform != "win32" or not MSHTA.exists():
        print("FAIL nur unter Windows mit mshta.exe")
        return 1
    if mshta_running():
        print("FAIL es läuft schon ein mshta.exe — erst schließen, sonst spräche Trinity auch dessen Fenster an")
        return 1
    if listening():
        print(f"FAIL Port {PORT} ist schon belegt")
        return 1

    settings_file = sandbox.prepare(args.box, model=args.model)
    settings = json.loads(settings_file.read_text(encoding="utf-8"))
    settings.setdefault("websocket", {})["port"] = PORT
    settings_file.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    apps_file = args.box / "config" / "apps.json"
    apps = json.loads(apps_file.read_text(encoding="utf-8-sig")) if apps_file.exists() else {}
    apps["speichertest"] = str(MSHTA)
    apps_file.write_text(json.dumps(apps, ensure_ascii=False, indent=2), encoding="utf-8")
    plain, asking = args.box / "ohne_rueckfrage.hta", args.box / "mit_rueckfrage.hta"
    plain.write_text(HTA.format(script=""), encoding="utf-8")
    asking.write_text(HTA.format(script=ASK_BEFORE_CLOSING), encoding="utf-8")

    out = open(args.box / "backend.out", "wb")
    backend = subprocess.Popen([str(PY), "-u", str(HERE / "sandbox.py"), "run", "--box", str(args.box)],
                               cwd=ROOT, stdout=out, stderr=subprocess.STDOUT,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    apps_opened: list[subprocess.Popen] = []
    ok = True
    try:
        deadline = time.monotonic() + 180
        while not listening():
            if time.monotonic() > deadline or backend.poll() is not None:
                print("FAIL Backend startet nicht, siehe", args.box / "backend.out")
                return 1
            time.sleep(1)
        for label, hta, expect, stays in (("ohne Rückfrage", plain, "geschlossen", False),
                                          ("mit Rückfrage", asking, "noch offen", True)):
            app = open_hta(hta)
            apps_opened.append(app)
            started = time.monotonic()
            reply = asyncio.run(say(args.box, COMMAND))
            took = time.monotonic() - started
            time.sleep(1)
            alive, wins = app.poll() is None, windows_of(app.pid)
            dialog = any(w.startswith("#32770:") for w in wins)
            case_ok = expect in reply and alive == stays and (dialog if stays else True)
            ok &= case_ok
            print(f"{'OK  ' if case_ok else 'FAIL'} {label} ({took:.0f} s): Trinity „{reply}“ | App läuft noch: {alive}"
                  + (f" | Rückfrage sichtbar: {dialog}" if stays else ""))
    finally:
        for app in apps_opened:
            subprocess.run(["taskkill", "/PID", str(app.pid), "/T", "/F"], capture_output=True)
        subprocess.run(["taskkill", "/PID", str(backend.pid), "/T", "/F"], capture_output=True)
        out.close()
        if not args.keep:
            import shutil

            time.sleep(1)
            shutil.rmtree(args.box, ignore_errors=True)
    print("BESTANDEN" if ok else "NICHT BESTANDEN")
    print("Hinweis: danach `ollama ps` / `ollama stop <modell>`, falls ein 14B-Modell geladen wurde.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
