"""
run_supervised.py — Supervisor-Prozess für Trinity's Backend.

Startet `backend.main` in einer Schleife statt es direkt zu starten.
Grund: Zieldatei Block 5 (Selbstentwicklung) kann sich selbst per
TrinityCore.request_restart() neu starten, nachdem eine genehmigte
Änderung deployt wurde (Exit-Code RESTART_EXIT_CODE=75) — ein einzelner
`python -m backend.main`-Prozess kann sich nicht selbst neu starten,
braucht also einen äußeren Wrapper.

Verhalten je Exit-Code:
- 75 (RESTART_EXIT_CODE): kontrollierter Neustart nach genehmigtem
  Deploy oder abgeschlossenem Setup-Wizard — sofort neu starten, KEIN
  Crash-Verdacht, Fehlerzähler wird zurückgesetzt.
- 0: sauberes Beenden (z.B. Strg+C) — Schleife endet.
- alles andere (echter Absturz):
  * Beta-Vorbereitung 1.5 (2026-09-21): automatischer Neustart nach
    `supervisor.restart_delay_seconds` (Standard 3s), höchstens
    `supervisor.max_restarts` (Standard 5) Abstürze in Folge. Läuft ein
    Prozess mindestens STABLE_RUNTIME_SECONDS am Stück, gilt er als
    gesund und der Zähler beginnt neu (ein Absturz pro Woche ist kein
    Crash-Loop). Ist das Limit überschritten, schickt der Supervisor einen
    Telegram-Alert (falls Telegram konfiguriert ist) und beendet sich mit
    Exit-Code 1 — Electron zeigt dann "Trinity antwortet nicht" samt
    Neustart-Button. Früher wurde ein Absturz OHNE Deploy-Bezug bewusst
    NICHT neu gestartet ("kein stilles Endlos-Neustarten"); das Limit
    ersetzt jetzt diese Vorsicht. `supervisor.auto_restart: false` stellt
    das alte Verhalten wieder her (Regel 9).
  * Zusätzlich, unabhängig davon: Crash-Loop-Schutz nach einem
    Selbstentwicklungs-Deploy (Marker-Datei .selfdev/last_deploy.json, von
    self_dev_orchestrator.py gesetzt). Ab CRASH_LOOP_THRESHOLD Abstürzen
    innerhalb von CRASH_LOOP_WINDOW_SECONDS wird der Deploy-Commit
    automatisch per `git revert` zurückgerollt (Nutzer-Entscheidung, siehe
    STATUS.md) — Trinity soll nach einer kaputten Selbst-Änderung nicht
    auf unbestimmte Zeit offline bleiben.

Nutzung: `python -m backend.run_supervised` statt `python -m backend.main`
(start-trinity.bat / start-trinity-backend.bat tun genau das).
"""
from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LAST_DEPLOY_MARKER = PROJECT_ROOT / ".selfdev" / "last_deploy.json"
# Gleiche Datei wie self_optimize.OBSERVATION_MARKER_PATH — bewusst nicht von
# dort importiert (dieser Supervisor bleibt absichtlich dependency-arm, damit
# er auch robust bleibt wenn backend.main/self_optimize kaputt sind).
OBSERVATION_MARKER = PROJECT_ROOT / ".selfdev" / "observation.json"
# Gleiche Auflösung wie backend/services/config.py (TRINITY_SETTINGS_PATH
# überschreibt), aber ohne dessen Import — gleiche Begründung wie oben.
SETTINGS_PATH = (
    Path(os.environ["TRINITY_SETTINGS_PATH"])
    if os.environ.get("TRINITY_SETTINGS_PATH")
    else PROJECT_ROOT / "config" / "settings.json"
)
LOG_DIR = PROJECT_ROOT / "logs"

RESTART_EXIT_CODE = 75
CRASH_LOOP_THRESHOLD = 3
CRASH_LOOP_WINDOW_SECONDS = 120
# Ein Absturz zählt nur dann als (vermutlich) deploy-bezogen, wenn er
# innerhalb dieses Fensters nach dem Deploy passiert — ein Crash Stunden
# später hat vermutlich eine andere Ursache.
DEPLOY_RELEVANCE_WINDOW_SECONDS = 300

# Beta-Vorbereitung 1.5
DEFAULT_MAX_RESTARTS = 5
DEFAULT_RESTART_DELAY_SECONDS = 3.0
# Lief das Backend so lange am Stück, war der Start gesund — der nächste
# Absturz beginnt die Zählung von vorn.
STABLE_RUNTIME_SECONDS = 300

DEFAULT_WEBSOCKET_PORT = 8765

# Eigene Referenz statt time.sleep direkt aufzurufen, damit Tests die
# Wartezeit überspringen können ohne die globale time.sleep zu patchen.
_sleep = time.sleep
_now = time.time

_file_logger = logging.getLogger("trinity.supervisor")


def _log(message: str) -> None:
    print(f"[run_supervised] {message}", flush=True)
    _file_logger.info(message)


def _setup_file_logging() -> None:
    """Regel 7: RotatingFileHandler 5MB x 7. Wird nur beim echten Start
    (`python -m backend.run_supervised`) aufgerufen, nicht beim Import —
    Tests sollen nie eine echte logs/supervisor.log anlegen. Regel 10: ein
    nicht beschreibbares Log-Verzeichnis darf den Supervisor nie stoppen."""
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            LOG_DIR / "supervisor.log", maxBytes=5 * 1024 * 1024, backupCount=7, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        _file_logger.addHandler(handler)
        _file_logger.setLevel(logging.INFO)
        _file_logger.propagate = False
    except OSError:
        pass


def _read_settings() -> dict:
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8-sig"))  # BOM-tolerant wie config.py
    except (OSError, ValueError):
        return {}
    try:
        from backend.services import keystore      # 2026-11-07: Telegram-Token für den Alarm steht im Speicher

        return keystore.resolve(data) if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 — der Supervisor darf nie an einem Zusatz scheitern
        return data if isinstance(data, dict) else {}


def _supervisor_config(settings: dict) -> dict:
    block = settings.get("supervisor") if isinstance(settings.get("supervisor"), dict) else {}
    try:
        max_restarts = int(block.get("max_restarts", DEFAULT_MAX_RESTARTS))
    except (TypeError, ValueError):
        max_restarts = DEFAULT_MAX_RESTARTS
    try:
        delay = float(block.get("restart_delay_seconds", DEFAULT_RESTART_DELAY_SECONDS))
    except (TypeError, ValueError):
        delay = DEFAULT_RESTART_DELAY_SECONDS
    return {
        "auto_restart": bool(block.get("auto_restart", True)),
        "max_restarts": max(0, max_restarts),
        "restart_delay_seconds": max(0.0, delay),
    }


def _send_telegram_alert(text: str, settings: dict) -> bool:
    """Best-effort (Regel 4): ohne Token/Chat-ID oder ohne Netz bleibt es
    beim Log-Eintrag. Bewusst urllib statt TelegramService — dieser
    Supervisor importiert nichts aus backend.*, damit er auch dann noch
    funktioniert, wenn das Backend-Paket selbst kaputt ist."""
    telegram = settings.get("telegram") if isinstance(settings.get("telegram"), dict) else {}
    token = str(telegram.get("bot_token") or "").strip()
    chat_id = str(telegram.get("chat_id") or "").strip()
    if not token or not chat_id:
        _log("Kein Telegram konfiguriert — Absturz-Alert nur im Log.")
        return False
    try:
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 — feste https-URL
            ok = 200 <= response.status < 300
            # 2026-09-26: auch den Erfolg festhalten — vorher stand im Log nur ein Fehlschlag.
            _log("Telegram-Alert gesendet." if ok else f"Telegram-Alert nicht angenommen (HTTP {response.status}).")
            return ok
    except (urllib.error.URLError, OSError, ValueError) as exc:
        _log(f"Telegram-Alert konnte nicht gesendet werden: {exc}")
        return False


def _port_in_use(port: int) -> bool:
    """Lauscht auf 127.0.0.1:<port> schon jemand? Verbindungsversuch statt
    bind(): ein Port im TIME_WAIT-Zustand (Prozess gerade beendet) zählt nicht
    als belegt, ein wirklich laufender Server schon. Das Backend bindet
    "localhost" und ist damit über 127.0.0.1 erreichbar."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(1.0)
            return probe.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        return False


def _websocket_port(settings: dict) -> int:
    websocket = settings.get("websocket") if isinstance(settings.get("websocket"), dict) else {}
    try:
        return int(websocket.get("port", DEFAULT_WEBSOCKET_PORT))
    except (TypeError, ValueError):
        return DEFAULT_WEBSOCKET_PORT


def _read_last_deploy() -> dict | None:
    try:
        return json.loads(LAST_DEPLOY_MARKER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _clear_last_deploy() -> None:
    LAST_DEPLOY_MARKER.unlink(missing_ok=True)


def _mark_observation_crash_loop_reverted() -> None:
    """Best-effort (Regel 4): falls ein 48h-Beobachtungszeitraum läuft
    (self_optimize.start_observation_period()), hält diese Zeile fest, dass
    es dabei NICHT fehlerfrei blieb — proactive_agent.py erwähnt das dann
    bei der 48h-Frage statt einen falschen "alles glatt" Eindruck zu geben.
    Kein Beobachtungszeitraum aktiv -> stiller No-Op."""
    try:
        state = json.loads(OBSERVATION_MARKER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    state["crash_loop_reverted"] = True
    try:
        OBSERVATION_MARKER.write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass


def _revert_deploy(commit_sha: str) -> None:
    _log(f"Crash-Loop nach Deploy {commit_sha} erkannt — rolle automatisch zurück...")
    try:
        from backend.services import git_tools

        git_tools.activate()        # Setup-Installation: das geladene MinGit (2026-11-11)
        subprocess.run(
            ["git", "revert", "--no-edit", commit_sha],
            cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _log(f"Automatischer Rollback fehlgeschlagen: {exc}")
    _clear_last_deploy()
    _mark_observation_crash_loop_reverted()


def _is_deploy_related(last_deploy: dict | None) -> bool:
    if not last_deploy:
        return False
    deployed_at_epoch = last_deploy.get("deployed_at_epoch", 0)
    return (_now() - deployed_at_epoch) < DEPLOY_RELEVANCE_WINDOW_SECONDS


def _portable_passphrase() -> str | None:
    """Portable (2026-11-07): Passphrase EINMAL hier abfragen — ein Neustart nach Absturz soll nicht auf eine Eingabe
    warten. None = keine Portable-Instanz; "" = ohne Schlüssel."""
    from backend.services import keystore

    if not isinstance(keystore._backend, keystore.PassphraseStore):
        return None
    return keystore.ask_passphrase()


def _run_backend(env: dict, passphrase: str | None) -> int:
    command = [sys.executable, "-m", "backend.main"]
    if passphrase is None:
        return subprocess.call(command, cwd=str(PROJECT_ROOT), env=env)
    # über stdin, nie über Umgebung oder Argumente (die sähen andere Prozesse)
    child = subprocess.Popen(command, cwd=str(PROJECT_ROOT), env={**env, "TRINITY_PASSPHRASE_STDIN": "1"},
                             stdin=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        child.stdin.write(passphrase + "\n")
        child.stdin.close()
    except OSError:
        pass
    return child.wait()


def main() -> int:
    """Gibt 0 zurück wenn sauber beendet, 1 wenn der Supervisor nach zu
    vielen Abstürzen in Folge aufgegeben hat."""
    settings = _read_settings()
    config = _supervisor_config(settings)
    # Läuft schon ein Trinity-Backend (z.B. zweiter Doppelklick auf
    # start-trinity-backend.bat), würde ein zweites am belegten Port scheitern
    # und der Neustart-Mechanismus es fünfmal sinnlos wiederholen. Nur EINMAL
    # beim Start prüfen — nach einem Absturz ist der Port kurz noch belegt.
    port = _websocket_port(settings)
    if _port_in_use(port):
        _log(f"Ein Trinity-Backend läuft bereits (Port {port} ist belegt) — nichts zu tun. Dieses Fenster kann geschlossen werden.")
        return 0
    crash_times: deque[float] = deque(maxlen=CRASH_LOOP_THRESHOLD)
    consecutive_failures = 0
    # STATUS.md "Bekannte Probleme" (Log-Pufferung): ohne PYTHONUNBUFFERED
    # puffert Python stdout blockweise statt zeilenweise, sobald es nicht an
    # ein echtes Terminal geht (z.B. in eine Datei umgeleitet) — mehrere
    # self_dev_orchestrator-Logzeilen blieben dadurch real im Puffer hängen
    # und tauchten nie in der Log-Datei auf, obwohl die Aktionen selbst
    # korrekt passiert waren (reines Beobachtbarkeits-Problem, keine
    # Funktionsauswirkung). copy() statt Mutation von os.environ selbst,
    # damit dieser Prozess (run_supervised.py) unangetastet bleibt.
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    passphrase = _portable_passphrase()
    if passphrase is not None:
        settings = _read_settings()                  # jetzt mit Telegram-Token für den Alarm

    while True:
        start = _now()
        code = _run_backend(env, passphrase)
        runtime = _now() - start
        _log(f"backend.main beendet mit Exit-Code {code} nach {runtime:.1f}s")

        if code == RESTART_EXIT_CODE:
            _log("Kontrollierter Neustart (genehmigter Deploy / abgeschlossenes Setup) — starte sofort neu.")
            consecutive_failures = 0
            continue

        if code == 0:
            _log("Sauber beendet.")
            return 0

        last_deploy = _read_last_deploy()
        deploy_related = _is_deploy_related(last_deploy)
        if deploy_related:
            crash_times.append(_now())
            if len(crash_times) == CRASH_LOOP_THRESHOLD and (crash_times[-1] - crash_times[0]) < CRASH_LOOP_WINDOW_SECONDS:
                _revert_deploy(last_deploy["commit_sha"])
                crash_times.clear()
            else:
                _log(
                    f"Absturz {len(crash_times)}/{CRASH_LOOP_THRESHOLD} nach Deploy "
                    f"{last_deploy.get('commit_sha')} — versuche weiter."
                )

        if not config["auto_restart"]:
            if not deploy_related:
                _log("Absturz ohne erkennbaren Deploy-Bezug — kein automatischer Neustart (supervisor.auto_restart=false).")
                return 1
            continue

        if runtime >= STABLE_RUNTIME_SECONDS:
            consecutive_failures = 0
        consecutive_failures += 1

        if consecutive_failures > config["max_restarts"]:
            message = (
                f"Trinity: Das Backend ist {consecutive_failures}x hintereinander abgestürzt "
                f"(letzter Exit-Code {code}) und wird nicht mehr automatisch neu gestartet. "
                "Bitte auf dem PC nachsehen (logs/trinity.log) und start-trinity.bat neu ausführen."
            )
            _log(f"Aufgegeben nach {consecutive_failures} Abstürzen in Folge. {message}")
            _send_telegram_alert(message, settings)
            return 1

        _log(
            f"Absturz {consecutive_failures}/{config['max_restarts']} — "
            f"Neustart in {config['restart_delay_seconds']:g}s..."
        )
        _sleep(config["restart_delay_seconds"])


def run() -> int:
    _setup_file_logging()
    try:
        return main()
    except KeyboardInterrupt:
        _log("Beendet (Strg+C).")
        return 0


if __name__ == "__main__":
    sys.exit(run())
