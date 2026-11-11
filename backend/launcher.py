"""Starter der Setup-Installation (tools/make_setup.py, Zieldatei 7.1 Kriterium 7): Trinity ohne Konsolenfenster.

Die Verknüpfung im Startmenü ruft `python\\pythonw.exe -m backend.launcher` auf. Der Starter
- legt beim ersten Start `config\\settings.json` aus dem Beispiel an (wie start-trinity.bat),
- startet das Backend über den Supervisor unsichtbar, falls noch keins auf dem WebSocket-Port lauscht
  (Ausgabe nach `logs\\backend_console.log`, das Backend selbst loggt wie immer nach `logs\\`),
- startet die Oberfläche und wartet, bis sie beendet wird („Beenden“ im Infobereich),
- beendet dann das Backend, das er selbst gestartet hat. Ein schon laufendes Backend lässt er stehen.

Das mitgelieferte Python soll nichts vom PC des Kunden laden: PYTHONHOME/PYTHONPATH werden geleert und die
Benutzer-Pakete (`%APPDATA%\\Python`) abgeschaltet. Whisper-Modelle liegen im Programmordner (`.hf_cache`), die
Browser für die Recherche in `ms-playwright`.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CREATE_NO_WINDOW = 0x08000000


def bundled_env(root: Path = ROOT, base: dict | None = None) -> dict:
    env = dict(os.environ if base is None else base)
    for name in ("PYTHONHOME", "PYTHONPATH"):
        env.pop(name, None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if (root / ".hf_cache").is_dir():
        env["HF_HOME"] = str(root / ".hf_cache")
    if (root / "ms-playwright").is_dir():
        env["PLAYWRIGHT_BROWSERS_PATH"] = str(root / "ms-playwright")
    return env


def ensure_settings(root: Path = ROOT) -> None:
    settings = root / "config" / "settings.json"
    if not settings.exists():
        shutil.copyfile(root / "config" / "settings.example.json", settings)
    (root / "logs").mkdir(exist_ok=True)


def websocket_port(root: Path = ROOT) -> int:
    try:
        data = json.loads((root / "config" / "settings.json").read_text(encoding="utf-8-sig"))
        return int((data.get("websocket") or {}).get("port") or 8765)
    except (OSError, ValueError, TypeError, AttributeError):
        return 8765


def backend_running(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0):
            return True
    except OSError:
        return False


def python_exe() -> str:
    # pythonw.exe startet den Starter; das Backend läuft mit python.exe (echte stdout/stderr in die Log-Datei)
    candidate = Path(sys.executable).with_name("python.exe")
    return str(candidate if candidate.exists() else sys.executable)


def main() -> int:
    ensure_settings(ROOT)
    env = bundled_env(ROOT)
    backend = None
    if not backend_running(websocket_port(ROOT)):
        log = open(ROOT / "logs" / "backend_console.log", "a", encoding="utf-8")  # noqa: SIM115 — gehört dem Kindprozess
        backend = subprocess.Popen([python_exe(), "-m", "backend.run_supervised"], cwd=ROOT, env=env,
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=CREATE_NO_WINDOW)
    electron = ROOT / "electron" / "node_modules" / "electron" / "dist" / "electron.exe"
    try:
        subprocess.run([str(electron), "."], cwd=ROOT / "electron", env=env, check=False)
    finally:
        if backend is not None and backend.poll() is None:
            # ganzer Baum: Supervisor und backend.main.
            # shortcut: hart beendet wie beim Schließen des Backend-Fensters; sanft erst, wenn das Backend ein Stopp-Signal kennt

            subprocess.run(["taskkill", "/PID", str(backend.pid), "/T", "/F"], capture_output=True,
                           creationflags=CREATE_NO_WINDOW, check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
