"""Supervisor echt prüfen (run_supervised.py) — in einer Wegwerf-Kopie, das echte Projekt bleibt unberührt.

    python tools/beta_scenarios/crash_loop_check.py revert            # kaputter "Deploy" -> automatischer git revert
    python tools/beta_scenarios/crash_loop_check.py alarm --telegram  # Crash-Schleife -> ECHTE Telegram-Nachricht
    python tools/beta_scenarios/crash_loop_check.py cleanup

revert  klont den committeten Stand nach %TEMP%\\trinity-crashtest, committet dort einen absichtlich
        abstürzenden backend.main samt .selfdev/last_deploy.json und startet den Supervisor (Port 18765,
        ohne Telegram/RAG/Voice). Erwartet: 3 Abstürze -> git revert -> Backend läuft wieder.
alarm   (nach revert) Absturz ohne Deploy-Bezug, max_restarts=1, Bot-Token + Chat-ID aus der echten
        config/settings.json -> der Supervisor gibt auf und schickt EINE Telegram-Nachricht. Nur mit --telegram.
Erstmals 2026-09-26 gelaufen: beide bestanden (Revert nach 3 Abstürzen in 4 s, Alarm angekommen).
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / "venv" / "Scripts" / "python.exe"
BASE = Path(os.environ.get("TEMP", "/tmp")) / "trinity-crashtest"
CLONE = BASE / "Trinity"
PORT = 18765
CRASH_LINE = '    raise RuntimeError("Absichtlicher Absturz (geplanter Supervisor-Test)")\n'


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=CLONE, capture_output=True, text=True, check=True).stdout.strip()


def port_open() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def write_settings(telegram: dict | None = None, max_restarts: int = 10) -> None:
    s = json.loads((CLONE / "config" / "settings.example.json").read_text(encoding="utf-8"))
    vault = BASE / "vault"
    if not vault.exists():
        shutil.copytree(CLONE / "config" / "vault_template", vault)
    s["memory"]["vault_path"] = str(vault)
    s["websocket"]["port"] = PORT
    s["telegram"] = telegram or {"bot_token": "", "chat_id": "", "allowed_user_id": ""}
    for key in ("dashboard", "trinity_connect", "voice_loop", "wake_word", "self_dev", "display", "rag"):
        s.setdefault(key, {})["enabled"] = False
    s["supervisor"] = {"auto_restart": True, "max_restarts": max_restarts, "restart_delay_seconds": 1}
    (CLONE / "config" / "settings.json").write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")


def crash_commit(message: str) -> str:
    main = CLONE / "backend" / "main.py"
    text = main.read_bytes().decode("utf-8")
    nl = "\r\n" if "def main() -> None:\r\n" in text else "\n"
    marker = "def main() -> None:" + nl
    assert text.count(marker) == 1, "backend.main.main() nicht gefunden"
    main.write_bytes(text.replace(marker, marker + CRASH_LINE.replace("\n", nl)).encode("utf-8"))
    git("add", "backend/main.py")
    git("commit", "-q", "-m", message)
    return git("rev-parse", "HEAD")


def supervise(timeout: float, until_port: bool = False) -> tuple[int | None, float, bool]:
    """(Exit-Code oder None wenn noch lief, Sekunden, lauschte das Backend am Ende?)"""
    env = dict(os.environ, TRINITY_SETTINGS_PATH=str(CLONE / "config" / "settings.json"), PYTHONUNBUFFERED="1")
    with open(BASE / "supervisor-run.out", "wb") as log:
        proc = subprocess.Popen([str(PY), "-m", "backend.run_supervised"], cwd=CLONE, env=env, stdout=log,
                                stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        started = time.monotonic()
        listening = False
        while time.monotonic() - started < timeout:
            listening = port_open()
            if (until_port and listening) or proc.poll() is not None:
                break
            time.sleep(1)
        elapsed = time.monotonic() - started
        code = proc.poll()
        if code is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    return code, elapsed, listening


def supervisor_lines() -> list[str]:
    path = CLONE / "logs" / "supervisor.log"
    return path.read_text(encoding="utf-8", errors="replace").splitlines() if path.exists() else []


def revert() -> bool:
    cleanup()
    BASE.mkdir(parents=True)
    subprocess.run([str(PY), str(ROOT / "tools" / "beta_scenarios" / "fresh_copy.py"), "clone", "--target", str(CLONE)],
                   check=True, capture_output=True)
    git("config", "user.name", "Trinity Supervisor-Test")
    git("config", "user.email", "supervisor-test@localhost")
    write_settings()
    sha = crash_commit("test: absichtlich kaputter Deploy (Supervisor-Test)")
    (CLONE / ".selfdev").mkdir(exist_ok=True)
    (CLONE / ".selfdev" / "last_deploy.json").write_text(
        json.dumps({"commit_sha": sha, "deployed_at_epoch": time.time()}), encoding="utf-8")
    code, elapsed, listening = supervise(timeout=240, until_port=True)
    reverted = git("log", "-1", "--format=%s").startswith("Revert")
    for line in supervisor_lines():
        if any(k in line for k in ("Absturz", "Crash-Loop", "beendet mit")):
            print("  log:", line[:160])
    ok = reverted and listening and not (CLONE / ".selfdev" / "last_deploy.json").exists()
    print(f"Revert-Commit: {reverted}, Backend lauschte danach: {listening} ({elapsed:.0f} s) -> "
          f"{'BESTANDEN' if ok else 'NICHT BESTANDEN'}")
    return ok


def alarm(send_telegram: bool) -> bool:
    if not send_telegram:
        raise SystemExit("alarm schickt eine ECHTE Telegram-Nachricht — nur mit --telegram.")
    if not CLONE.exists():
        raise SystemExit("erst 'revert' laufen lassen (legt die Kopie an).")
    real = json.loads((ROOT / "config" / "settings.json").read_text(encoding="utf-8-sig"))
    telegram = {k: str(real.get("telegram", {}).get(k, "")) for k in ("bot_token", "chat_id", "allowed_user_id")}
    if not telegram["bot_token"] or not telegram["chat_id"]:
        raise SystemExit("kein Telegram in der echten config/settings.json")
    write_settings(telegram=telegram, max_restarts=1)
    (CLONE / ".selfdev" / "last_deploy.json").unlink(missing_ok=True)
    crash_commit("test: Absturz ohne Deploy-Bezug (Supervisor-Alarm-Test)")
    before = len(supervisor_lines())
    code, elapsed, _ = supervise(timeout=120)
    new = supervisor_lines()[before:]
    for line in new:
        print("  log:", line[:160])
    sent = any("Telegram-Alert gesendet." in line for line in new)
    print(f"Exit {code} nach {elapsed:.0f} s, Alert gesendet: {sent} -> {'BESTANDEN' if code == 1 and sent else 'NICHT BESTANDEN'}")
    return code == 1 and sent


def _writable(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def cleanup() -> None:
    if BASE.exists():
        shutil.rmtree(BASE, onerror=_writable)


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(errors="replace")
    if len(argv) < 2 or argv[1] not in ("revert", "alarm", "cleanup"):
        print(__doc__)
        return 2
    if argv[1] == "cleanup":
        cleanup()
        return 0
    ok = revert() if argv[1] == "revert" else alarm("--telegram" in argv)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
