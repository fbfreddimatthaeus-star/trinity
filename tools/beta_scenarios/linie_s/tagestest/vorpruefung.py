"""Vorprüfung für den Tagestest: läuft ein Spiel, ist genug Speicher frei, läuft Trinity, ist das Repo sauber?

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.tagestest.vorpruefung [--warten MINUTEN]

Gibt eine JSON-Zeile aus. Exit 0 = los, 1 = nicht jetzt (Spiel läuft oder zu wenig Speicher, auch nach dem Warten),
2 = Repo nicht sauber (dann darf der Tagestest nichts ändern). `--warten`: bis zu so viele Minuten auf das Ende
eines Spiels bzw. freien Speicher warten (Prüfung jede Minute).
"""
from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
MIN_FREE_MB = 5000
# Spiele aus Trinitys Spielmodus (game_mode_service.DEFAULT_PROCESS_LIST); Launcher allein (Steam, League-Client) sind
# kein laufendes Spiel. Zusätzlich jedes Unreal-Spiel („…-Win64-Shipping.exe“).
LAUNCHERS = {"steam.exe", "leagueclient.exe"}
# Hilfsprozesse mit Unreal-Namen, die ohne Spiel laufen — echt gefunden 2026-10-27: das Epic-Overlay
# „EOSOverlayRenderer-Win64-Shipping.exe“ läuft dauernd mit dem Launcher und hätte jeden Tagestest blockiert
HELPER_HINTS = ("overlay", "eos", "crashreport", "launcher", "helper", "webhelper", "bootstrap")


def game_names() -> set[str]:
    sys.path.insert(0, str(PROJECT_ROOT))
    try:
        from backend.services.game_mode_service import DEFAULT_PROCESS_LIST
        names = {name.lower() for name in DEFAULT_PROCESS_LIST}
    except Exception:  # noqa: BLE001 — dann eben die feste Liste unten
        names = {"fortniteclient-win64-shipping.exe", "valorant-win64-shipping.exe", "cs2.exe", "eldenring.exe"}
    return names - LAUNCHERS


def running_games(process_names: list[str] | None = None) -> list[str]:
    if process_names is None:
        import psutil

        process_names = [str(p.info.get("name") or "") for p in psutil.process_iter(["name"])]
    known = game_names()
    found = {name for name in (n.lower() for n in process_names)
             if name in known or (name.endswith("-win64-shipping.exe") and not any(h in name for h in HELPER_HINTS))}
    return sorted(found)


def free_ram_mb() -> int:
    import psutil

    return int(psutil.virtual_memory().available / 2**20)


def port_open(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def git_state() -> dict:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=str(PROJECT_ROOT), capture_output=True, text=True).stdout.strip()

    return {"branch": git("rev-parse", "--abbrev-ref", "HEAD"), "head": git("rev-parse", "--short", "HEAD"),
            "unsauber": [line for line in git("status", "--porcelain").splitlines() if line.strip()][:20]}


def check() -> dict:
    return {"spiele": running_games(), "frei_mb": free_ram_mb(), "trinity_laeuft": port_open(8765), **git_state()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--warten", type=int, default=0, help="Minuten, die auf Spielende/Speicher gewartet wird")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    deadline = time.monotonic() + args.warten * 60
    while True:
        state = check()
        busy = bool(state["spiele"]) or state["frei_mb"] < MIN_FREE_MB
        if not busy or time.monotonic() >= deadline:
            break
        time.sleep(60)
    state["los"] = not busy and not state["unsauber"]
    print(json.dumps(state, ensure_ascii=False), flush=True)
    if busy:
        return 1
    return 2 if state["unsauber"] else 0


if __name__ == "__main__":
    sys.exit(main())
