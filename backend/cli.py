"""`trinity` im Terminal: Coding mit Trinity im aktuellen Ordner (Nutzer-Auftrag 2026-11-11).

    trinity                        Sitzung im aktuellen Ordner (/undo, /rollen, /zugriff, /hilfe, /exit)
    trinity "schreib Tests für x"  Einzelauftrag, endet danach
    trinity --rollen               Modell-Ketten je Rolle und installierte lokale Modelle
    trinity --rolle aendern "ollama:qwen2.5-coder:14b,openrouter:poolside/laguna-s-2.1:free"
    trinity --zugriff              freigegebene Ordner
    trinity --freigeben [--aendern] [--cloud]   aktuellen Ordner freigeben
    trinity --entziehen            Freigabe des aktuellen Ordners entfernen

Das Terminal ist eine weitere Oberfläche des laufenden Trinity (WebSocket wie das HUD, nur auf diesem PC). Den Auftrag
nimmt Trinitys Orchestrator an, verteilt ihn auf die Coding-Rollen und antwortet (backend/agents/code_agent.py).
Jede Dateiänderung und jeder Befehl fragt hier nach [j/N]; ohne „j“ passiert nichts.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GREEN, RED, CYAN, DIM, BOLD, RESET = "\033[32m", "\033[31m", "\033[36m", "\033[2m", "\033[1m", "\033[0m"
ACTIONS = {"list": "schaue in", "read": "lese", "search": "suche", "write": "schreibe", "replace": "ändere",
           "run": "führe aus"}
ROLE_NAMES = {"erklaeren": "Erklären", "aendern": "Ändern", "pruefen": "Prüfen", "orchestrator": "Orchestrator"}
HELP = """Befehle: /undo (letzte Änderung zurück), /neu (frühere Aufträge vergessen), /rollen (Modelle je Rolle),
/zugriff (Freigaben), /exit
Alles andere ist ein Auftrag an Trinity für diesen Ordner."""


class Disconnected(Exception):
    pass


def _clean(text) -> str:
    """Security-Review 11.11.: Steuerzeichen (ESC, CR, …) sichtbar machen — eine Rückfrage darf nichts anderes zeigen,
    als ausgeführt wird."""
    return "".join(ch if ch in "\t" or (ord(ch) >= 0x20 and not 0x7f <= ord(ch) <= 0x9f) else f"\\x{ord(ch):02x}"
                   for ch in str(text or ""))


def _settings_value(path: str, default):
    try:
        node = json.loads((ROOT / "config" / "settings.json").read_text(encoding="utf-8-sig"))
        for part in path.split("."):
            node = node[part]
        return node
    except (OSError, ValueError, KeyError, TypeError):
        return default


def _say(text: str = "", color: str = "") -> None:
    print(f"{color}{text}{RESET}" if color else text, flush=True)


class Client:
    def __init__(self, cwd: Path, interactive: bool):
        from websockets.sync.client import connect

        self.cwd, self.interactive = cwd, interactive
        self.streamed = ""
        self.session = secrets.token_hex(4)
        port = int(_settings_value("websocket.port", 8765))
        try:
            rp_file = ROOT / "config" / "runtime_ports.json"
            if rp_file.exists():
                rp = json.loads(rp_file.read_text(encoding="utf-8"))
                if isinstance(rp, dict) and isinstance(rp.get("ws_port"), int):
                    port = rp["ws_port"]
        except (OSError, ValueError, TypeError):
            pass
        try:
            token = (ROOT / "config" / "ws_token").read_text(encoding="utf-8").strip()
        except OSError:
            token = ""
        url = f"ws://localhost:{port}/" + (f"?token={token}" if token else "")
        try:
            # als Kontext öffnen: websockets 17 warnt sonst sichtbar im Terminal (Kunden-Test 2026-11-11)
            self.ws = connect(url, open_timeout=5, max_size=8 * 1024 * 1024).__enter__()
        except (OSError, TimeoutError) as exc:
            raise Disconnected(f"Trinity läuft nicht (Port {port}). Starte Trinity über das Startmenü, dann nochmal.") \
                from exc

    def send(self, message: dict) -> None:
        self.ws.send(json.dumps(message, ensure_ascii=False))

    def receive(self, timeout: float = 0.5) -> dict | None:
        try:
            return json.loads(self.ws.recv(timeout=timeout))
        except TimeoutError:
            return None
        except Exception as exc:  # noqa: BLE001 — Verbindung weg
            if "ConnectionClosed" in type(exc).__name__:
                raise Disconnected("Die Verbindung zu Trinity ist abgerissen.") from exc
            raise

    def wait_for(self, *types: str, timeout: float = 30) -> dict:
        import time

        end = time.monotonic() + timeout
        while time.monotonic() < end:
            message = self.receive()
            if message and message.get("type") in types:
                return message
        raise Disconnected(f"Keine Antwort von Trinity ({', '.join(types)}).")

    # ------------------------------------------------------------------ Freigabe
    def ensure_access(self) -> bool:
        self.send({"type": "code_open", "cwd": str(self.cwd)})
        access = self.wait_for("code_access")
        if access.get("ok"):
            return True
        if access.get("forbidden"):
            _say(f"Nicht möglich: {access['forbidden']}.", RED)
            return False
        if not self.interactive:
            _say(f"Trinity hat auf {self.cwd} keinen Zugriff. Freigeben mit: trinity --freigeben [--aendern] [--cloud]", RED)
            return False
        _say(f"Trinity hat auf {self.cwd} noch keinen Zugriff.")
        choice = input("Freigeben? [l] nur lesen  [a] lesen und ändern (jede Änderung mit Rückfrage)  [n] nein: ")
        if choice.strip().lower() not in ("l", "a"):
            _say("Nicht freigegeben.")
            return False
        cloud = input("Dürfen Cloud-Modelle Inhalte aus diesem Ordner sehen (durch die Datenschleuse)? [j/N]: ")
        return self.grant(write=choice.strip().lower() == "a", cloud=cloud.strip().lower() == "j")

    def grant(self, write: bool, cloud: bool) -> bool:
        self.send({"type": "file_access_add", "path": str(self.cwd), "write": write, "cloud": cloud})
        saved = self.wait_for("file_access_saved")
        _say(saved.get("message", ""), GREEN if saved.get("ok") else RED)
        return bool(saved.get("ok"))

    # ------------------------------------------------------------------ Auftrag
    def ask_yes(self, question: str) -> bool:
        if not self.interactive:
            _say(f"{question} — ohne Terminal-Eingabe: nein", DIM)
            return False
        try:
            return input(f"{question} [j/N]: ").strip().lower() in ("j", "ja", "y", "yes")
        except EOFError:
            return False

    def confirm(self, request: dict) -> None:
        if request.get("kind") == "write":
            _say(f"\n{BOLD}{'Neue Datei' if request.get('new_file') else 'Änderung'}: {_clean(request.get('path'))}{RESET}")
            for raw in str(request.get("diff") or "").split("\n"):          # ganz, nie gekürzt
                line = _clean(raw.rstrip("\r"))
                color = GREEN if line.startswith("+") and not line.startswith("+++") else \
                    RED if line.startswith("-") and not line.startswith("---") else DIM if line.startswith("@@") else ""
                _say(line, color)
            ok = self.ask_yes("Übernehmen?")
        else:
            _say(f"\n{BOLD}Befehl:{RESET} {_clean(request.get('command'))}")
            ok = self.ask_yes("Ausführen?")
        self.send({"type": "code_confirm", "id": request.get("id"), "ok": ok})

    def show(self, event: dict) -> None:
        kind = event.get("kind")
        if kind == "token":
            # 2026-11-12: die Antwort läuft live mit (Zeilenumbrüche bleiben, andere Steuerzeichen werden sichtbar)
            text = "\n".join(_clean(part) for part in str(event.get("text") or "").split("\n"))
            if text:
                print(("\n" if not self.streamed else "") + text, end="", flush=True)
                self.streamed += text
            return
        if self.streamed:
            print(flush=True)                                    # Zeile der mitgelaufenen Antwort abschließen
            self.streamed = ""
        if kind == "plan" and len(event.get("steps") or []) > 1:
            _say("Plan des Orchestrators:", CYAN)
            for n, step in enumerate(event["steps"], 1):
                _say(f"  {n}. {ROLE_NAMES.get(step['rolle'], step['rolle'])}: {step['auftrag'][:160]}", CYAN)
        elif kind == "step" and event.get("of", 1) > 1:
            _say(f"— Schritt {event['number']}/{event['of']} ({ROLE_NAMES.get(event['role'], event['role'])})", CYAN)
        elif kind == "tool":
            _say(f"  · {ACTIONS.get(event.get('action'), event.get('action'))} {event.get('detail', '')}", DIM)
        elif kind == "output":
            _say("\n".join("    " + line for line in str(event.get("text") or "").splitlines()[-15:]), DIM)
        elif kind == "changed":
            _say(f"  ✓ {event.get('path')} gespeichert", GREEN)

    def run_task(self, task: str) -> bool:
        env = {k: os.environ[k] for k in ("PATH", "VIRTUAL_ENV") if os.environ.get(k)}   # Befehle wie hier getippt
        self.send({"type": "code_start", "session": self.session, "cwd": str(self.cwd), "task": task, "env": env})
        self.streamed = ""
        while True:
            try:
                message = self.receive()
            except KeyboardInterrupt:
                self.send({"type": "code_cancel", "session": self.session})
                _say("\nAbbruch angefordert …", DIM)
                continue
            if not message or message.get("session") not in (self.session, None):
                continue
            kind = message.get("type")
            if kind == "code_event":
                self.show(message)
            elif kind == "code_confirm_request":
                self.confirm(message)
            elif kind == "code_done":
                live = self.streamed.strip()
                if self.streamed:
                    print(flush=True)
                    self.streamed = ""
                if message.get("ok"):
                    if live != str(message.get("answer", "")).strip():   # schon live gezeigt: nicht doppelt
                        _say(f"\n{message.get('answer', '')}")
                    changed = message.get("changed") or []
                    _say(f"Geändert: {', '.join(changed)}" if changed else "Keine Datei geändert.", GREEN if changed else DIM)
                    for item in message.get("commands") or []:
                        _say(f"Befehl: {item.get('command')} → {item.get('result')}", DIM)
                    models = ", ".join(message.get("models") or [])
                    _say(f"({message.get('seconds', 0)} s · {models})", DIM)
                else:
                    _say(f"\n{message.get('error', 'Etwas ist schiefgelaufen.')}", RED)
                return bool(message.get("ok"))

    def undo(self) -> None:
        self.send({"type": "code_undo", "session": self.session})
        _say(self.wait_for("code_undo_result").get("text", ""))

    def roles(self) -> None:
        self.send({"type": "code_roles_get"})
        info = self.wait_for("code_roles")
        installed = set(info.get("installed") or [])
        for role, chain in (info.get("roles") or {}).items():
            marks = [spec + ("" if not spec.startswith("ollama:") or spec[7:] in installed else " (nicht geladen)")
                     for spec in chain]
            _say(f"{ROLE_NAMES.get(role, role):<13} {' → '.join(marks)}")
        if info.get("coder_model") not in installed:
            _say(f"Tipp: das Code-Modell laden mit  ollama pull {info.get('coder_model')}  (ca. 9 GB)", DIM)

    def access(self) -> None:
        self.send({"type": "file_access_get"})
        folders = self.wait_for("file_access_info").get("folders") or []
        if not folders:
            _say("Noch kein Ordner freigegeben.")
        for f in folders:
            _say(f"{f['path']}  — {'lesen und ändern' if f['write'] else 'nur lesen'}, "
                 f"{'auch Cloud' if f['cloud'] else 'nur lokal'}")

    def repl(self) -> None:
        _say(f"{BOLD}Trinity · Coding{RESET} in {self.cwd}   {DIM}(/hilfe, /exit){RESET}")
        while True:
            try:
                line = input(f"{CYAN}du>{RESET} ").strip()
            except (EOFError, KeyboardInterrupt):
                _say()
                return
            if not line:
                continue
            if line in ("/exit", "/quit", "/ende"):
                return
            if line == "/hilfe":
                _say(HELP)
            elif line == "/undo":
                self.undo()
            elif line == "/neu":
                self.send({"type": "code_reset", "session": self.session, "cwd": str(self.cwd)})
                _say(self.wait_for("code_reset_result").get("text", ""))
            elif line == "/rollen":
                self.roles()
            elif line == "/zugriff":
                self.access()
            else:
                self.run_task(line)


def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        os.system("")  # noqa: S605 — fester leerer Befehl, schaltet nur die VT-Farben der klassischen Konsole ein
        for stream in (sys.stdout, sys.stderr):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="trinity", description="Coding mit Trinity im aktuellen Ordner")
    parser.add_argument("auftrag", nargs="*", help="Einzelauftrag (ohne: Sitzung)")
    parser.add_argument("--rollen", action="store_true", help="Modell-Ketten je Rolle anzeigen")
    parser.add_argument("--rolle", nargs=2, metavar=("ROLLE", "MODELLE"), help="Kette einer Rolle setzen")
    parser.add_argument("--zugriff", action="store_true", help="freigegebene Ordner anzeigen")
    parser.add_argument("--freigeben", action="store_true", help="aktuellen Ordner freigeben (nur lesen)")
    parser.add_argument("--aendern", action="store_true", help="mit --freigeben: Ändern erlauben (mit Rückfrage)")
    parser.add_argument("--cloud", action="store_true", help="mit --freigeben: Cloud-Modelle dürfen Inhalte sehen")
    parser.add_argument("--entziehen", action="store_true", help="Freigabe des aktuellen Ordners entfernen")
    args = parser.parse_args(argv)
    task = " ".join(args.auftrag).strip()
    if not task and not sys.stdin.isatty():
        task = sys.stdin.read().strip()                       # `type auftrag.txt | trinity`
    interactive = sys.stdin.isatty()
    try:
        client = Client(Path.cwd(), interactive=interactive)
        if args.rollen:
            client.roles()
        elif args.rolle:
            client.send({"type": "code_roles_set", "role": args.rolle[0], "models": args.rolle[1]})
            saved = client.wait_for("code_roles_saved")
            _say(saved.get("message", ""), GREEN if saved.get("ok") else RED)
        elif args.zugriff:
            client.access()
        elif args.freigeben:
            return 0 if client.grant(write=args.aendern, cloud=args.cloud) else 1
        elif args.entziehen:
            client.send({"type": "file_access_remove", "path": str(Path.cwd())})
            saved = client.wait_for("file_access_saved")
            _say(saved.get("message", ""), GREEN if saved.get("ok") else RED)
        elif not client.ensure_access():
            return 1
        elif task:
            return 0 if client.run_task(task) else 1
        else:
            client.repl()
        return 0
    except Disconnected as exc:
        _say(str(exc), RED)
        return 2


if __name__ == "__main__":
    sys.exit(main())
