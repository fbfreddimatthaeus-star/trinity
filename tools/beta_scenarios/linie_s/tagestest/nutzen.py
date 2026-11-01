"""Claude nutzt das ECHTE Trinity — nur Text (Nutzer-Entscheidungen 2026-11-01, Linie S „echte Nutzung“).

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.tagestest.nutzen --plan <privat>.json

Anders als lange Sitzung, S2 und Trainingslager läuft hier KEIN Sandkasten: echte Einstellungen, echte Logs, echter
Vault — so entstehen die Daten, die Linie S braucht (Wochenfrage, Selbstentwicklung, Belege aus „Fordere dich
heraus“). Deshalb:
- nur Text: `nutzen_backend` startet das Backend mit TRINITY_TEXT_ONLY=1 (kein Voice Loop, kein Wake-Word, keine
  Sprachausgabe — das Mikrofon bleibt zu);
- läuft Trinity schon (Port belegt), wird nichts gestartet: dein Trinity hat Vorrang;
- nichts Persönliches: der Plan enthält nur Fragen und Befehle, nie „Merk dir …“ über den Nutzer. Die Faktendatei wird
  vorher gesichert; hat sie sich danach trotzdem geändert, wird sie zurückgesetzt und das gemeldet;
- settings.json darf sich nicht ändern (Prüfsumme vorher/nachher);
- die Wochenfrage („… Sag „starte Selbstentwicklung“, wenn ja.“) beantwortet der Lauf mit der Zusage, wenn der Plan es
  erlaubt (`wochenfrage_zusagen`). Genehmigen tut immer der Nutzer per Telegram — dieser Lauf nie.

Plan (nur im Privatordner): {"about", "wochenfrage_zusagen": true, "steps": [{"id", "text", "warten": Sekunden}]}.
Ergebnis: <Privatordner>/tagestest/<Datum>/nutzen/ (protokoll.json, bericht.md) — Antworten nie ins Repo.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
PORT = 8765
STEP_TIMEOUT = 300
LONG_TIMEOUT = 2400            # Trainingslager (~10 min) und Selbstentwicklung (bis zur Genehmigungsanfrage)
START_TIMEOUT = 240
QUIET_AFTER_REPLY = 20         # ohne Zustandsmeldung: so lange Stille nach der letzten Antwort beendet den Zug
BACKGROUND_POLL_SECONDS = 5
IGNORED_TASKS = {"indexing"}   # Trinitys eigene Hausarbeit, kein Auftrag
WEEKLY_MARKER = "Verbesserungsvorschlag für mich selbst"
WEEKLY_ANSWER = "Starte Selbstentwicklung"
_QUIET_KINDS = {"stream_chunk", "audio_level", "task_update", "graph_state", "telemetry", "status"}


def _sha(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def port_in_use(port: int = PORT) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.0)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def facts_path() -> Path | None:
    sys.path.insert(0, str(PROJECT_ROOT))
    from backend.services.config import get as cfg_get
    from backend.services.config import load_settings

    settings = load_settings()
    vault = str(cfg_get(settings, "memory.vault_path", "") or "").strip()
    if not vault:
        return None
    return Path(vault) / cfg_get(settings, "memory.facts_file", "Fakten/trinity-fakten.md")


def is_weekly_question(text: str) -> bool:
    return WEEKLY_MARKER in str(text or "")


async def ask(port: int, token: str | None, text: str, timeout: float) -> dict:
    """Eine Nachricht wie aus dem Chatfeld. Ende: Zustand idle/listening nach einer Antwort und keine offene
    Hintergrund-Aufgabe (task_id ohne task_final) — oder 20 s Stille, oder `timeout`. Proaktive Nachrichten direkt
    nach dem Zug (Wochenfrage) werden 3 s lang mit eingesammelt."""
    import websockets

    started = time.monotonic()
    replies: list[dict] = []
    pending: set[str] = set()
    url = f"ws://127.0.0.1:{port}/?token={token}" if token else f"ws://127.0.0.1:{port}"
    async with websockets.connect(url, open_timeout=15, max_size=None) as ws:
        await ws.send(json.dumps({"type": "text", "text": text}))
        deadline, last_reply, idle_at = started + timeout, None, None
        while time.monotonic() < deadline:
            if idle_at is not None and time.monotonic() - idle_at > 3:
                break
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.0))
            except asyncio.TimeoutError:
                if last_reply and not pending and time.monotonic() - last_reply > QUIET_AFTER_REPLY:
                    break
                continue
            kind = msg.get("type")
            if kind == "message" and msg.get("role") == "trinity" and msg.get("text"):
                last_reply = time.monotonic()
                replies.append({"text": str(msg["text"]), "model_label": msg.get("model_label"),
                                "task_type": msg.get("task_type"), "seconds": round(last_reply - started, 2)})
                task_id = msg.get("task_id")
                if task_id and not msg.get("proactive"):
                    (pending.discard if msg.get("task_final") else pending.add)(str(task_id))
            elif kind == "state" and msg.get("state") in ("idle", "listening") and last_reply and not pending:
                idle_at = idle_at or time.monotonic()
            elif kind in _QUIET_KINDS:
                continue
    return {"answer": "\n".join(r["text"] for r in replies), "replies": replies,
            "seconds": round(time.monotonic() - started, 2), "offen": sorted(pending)}


async def wait_for_background(port: int, token: str | None, timeout: float = LONG_TIMEOUT) -> dict:
    """Bis keine Hintergrund-Aufgabe mehr läuft (TaskManager, WS `tasks_get` -> `task_update`; der Codebase-Index
    zählt nicht). Erster echter Lauf 2026-11-01: „Fordere dich heraus“ und „Starte Selbstentwicklung“ antworten sofort
    und arbeiten dann weiter — das Werkzeug beendete das Backend mitten im Trainingslager und im Zyklus. Trinitys
    Meldungen in dieser Zeit (Ergebnisse) werden eingesammelt."""
    import websockets

    started = time.monotonic()
    replies: list[dict] = []
    seen: dict[str, str] = {}
    url = f"ws://127.0.0.1:{port}/?token={token}" if token else f"ws://127.0.0.1:{port}"
    async def collect(seconds: float, until_update: bool) -> list | None:
        """Nachrichten einsammeln; mit `until_update` endet es bei der ersten Aufgabenliste (deren aktive Aufgaben)."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=max(0.1, min(1.0, end - time.monotonic()))))
            except asyncio.TimeoutError:
                continue
            if msg.get("type") == "message" and msg.get("role") == "trinity" and msg.get("text"):
                replies.append({"text": str(msg["text"]), "model_label": msg.get("model_label"),
                                "task_type": msg.get("task_type"), "seconds": round(time.monotonic() - started, 2)})
            elif msg.get("type") == "task_update" and until_update:
                active = [t for t in msg.get("tasks") or []
                          if not t.get("finished_at") and t.get("task_type") not in IGNORED_TASKS]
                seen.update({str(t.get("task_id")): str(t.get("task_type")) for t in active})
                return active
        return None

    async with websockets.connect(url, open_timeout=15, max_size=None) as ws:
        quiet_checks = 0
        while time.monotonic() - started < timeout and quiet_checks < 2:
            await ws.send(json.dumps({"type": "tasks_get"}))
            active = await collect(10.0, until_update=True)
            quiet_checks = quiet_checks + 1 if active == [] else 0
            await collect(1.0 if active == [] else BACKGROUND_POLL_SECONDS, until_update=False)
    return {"replies": replies, "seconds": round(time.monotonic() - started, 2), "aufgaben": sorted(set(seen.values())),
            "fertig": quiet_checks >= 2}


def _start_backend(log_path: Path) -> subprocess.Popen:
    env = {**__import__("os").environ, "PYTHONIOENCODING": "utf-8", "TRINITY_TEXT_ONLY": "1"}
    handle = log_path.open("ab")
    return subprocess.Popen([sys.executable, "-u", "-m", "tools.beta_scenarios.linie_s.tagestest.nutzen_backend"],
                            cwd=str(PROJECT_ROOT), stdout=handle, stderr=subprocess.STDOUT, env=env,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _stop_backend(proc: subprocess.Popen) -> None:
    try:
        import psutil

        parent = psutil.Process(proc.pid)
        for child in parent.children(recursive=True):
            child.kill()
        parent.kill()
    except Exception:  # noqa: BLE001 — schon beendet
        pass
    try:
        proc.wait(timeout=30)
    except Exception:  # noqa: BLE001
        pass


def _wait_until_ready(proc: subprocess.Popen, token_file: Path, started: float) -> str | None:
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Backend beendet (Exit {proc.returncode}) — siehe backend.log")
        if port_in_use() and token_file.is_file() and token_file.stat().st_mtime >= started - 1:
            return token_file.read_text(encoding="utf-8").strip() or None
        time.sleep(2)
    raise RuntimeError("Backend nicht rechtzeitig bereit")


def _report(meta: dict, records: list[dict]) -> str:
    lines = [f"# Trinity genutzt — {meta['datum']} (nur Text, echtes Backend)", "",
             f"Züge: {len(records)}, Wochenfrage gesehen: {meta['wochenfrage']}, zugesagt: {meta['zugesagt']}, "
             f"settings.json unverändert: {meta['settings_unveraendert']}, Faktendatei: {meta['fakten']}", ""]
    for rec in records:
        lines.append(f"- **{rec['id']}** ({rec['seconds']} s) „{rec['text']}“"
                     + (f" — offen: {', '.join(rec['offen'])}" if rec.get("offen") else ""))
        for reply in rec["replies"]:
            lines.append(f"  > {reply['text'][:600].replace(chr(10), ' ')}"
                         + (f" · {reply['model_label']}" if reply.get("model_label") else ""))
    return "\n".join(lines) + "\n"


def run(plan_path: Path, out_dir: Path) -> dict:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if port_in_use():
        return {"ausgelassen": "Trinity läuft schon (Port 8765) — dein Trinity hat Vorrang, nichts gestartet"}
    out_dir.mkdir(parents=True, exist_ok=True)
    settings_file = PROJECT_ROOT / "config" / "settings.json"
    settings_before = _sha(settings_file)
    facts = facts_path()
    facts_backup = facts.read_bytes() if facts is not None and facts.is_file() else None
    if facts_backup is not None:
        (out_dir / "fakten_vorher.md").write_bytes(facts_backup)
    started = time.time()
    proc = _start_backend(out_dir / "backend.log")
    records: list[dict] = []
    meta = {"datum": datetime.now().isoformat(timespec="seconds"), "plan": plan_path.name, "wochenfrage": False,
            "zugesagt": False}
    try:
        token = _wait_until_ready(proc, PROJECT_ROOT / "config" / "ws_token", started)
        queue = [dict(step) for step in plan.get("steps", [])]
        while queue:
            step = queue.pop(0)
            result = asyncio.run(ask(PORT, token, step["text"], float(step.get("warten") or STEP_TIMEOUT)))
            background = asyncio.run(wait_for_background(PORT, token, float(step.get("warten") or LONG_TIMEOUT)))
            if background["aufgaben"]:
                result = {**result, "replies": result["replies"] + background["replies"],
                          "hintergrund": background["aufgaben"], "hintergrund_fertig": background["fertig"],
                          "seconds": round(result["seconds"] + background["seconds"], 2)}
            records.append({"id": step.get("id", f"z{len(records) + 1}"), "text": step["text"], **result})
            if any(is_weekly_question(r["text"]) for r in result["replies"]) and not meta["wochenfrage"]:
                meta["wochenfrage"] = True
                if plan.get("wochenfrage_zusagen"):
                    meta["zugesagt"] = True
                    queue.insert(0, {"id": "wochenfrage-zusage", "text": WEEKLY_ANSWER, "warten": LONG_TIMEOUT})
    finally:
        _stop_backend(proc)
        settings_after = _sha(settings_file)
        meta["settings_unveraendert"] = settings_before == settings_after
        meta["fakten"] = "unverändert"
        if facts is not None and facts_backup is not None and facts.read_bytes() != facts_backup:
            (out_dir / "fakten_nachher.md").write_bytes(facts.read_bytes())
            facts.write_bytes(facts_backup)
            meta["fakten"] = "geändert und zurückgesetzt (siehe fakten_nachher.md)"
        meta["sekunden"] = round(time.time() - started, 1)
        (out_dir / "protokoll.json").write_text(json.dumps({"meta": meta, "records": records}, ensure_ascii=False,
                                                           indent=2), encoding="utf-8")
        (out_dir / "bericht.md").write_text(_report(meta, records), encoding="utf-8")
    return {**meta, "zuege": len(records), "bericht": str(out_dir / "bericht.md")}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--out", type=Path, help="Standard: <Privatordner>/tagestest/<Datum>/nutzen")
    args = parser.parse_args()
    if args.out is None:
        from tools.beta_scenarios.linie_s.tagestest.laeufe import private_day

        args.out = private_day() / "nutzen"
    result = run(args.plan, args.out)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 3 if "ausgelassen" in result else 0 if result.get("settings_unveraendert") else 1


if __name__ == "__main__":
    sys.exit(main())
