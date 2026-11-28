"""Echtes Trinity im Wegwerf-Sandkasten — ohne echte Daten anzufassen.

    python tools/beta_scenarios/sandbox.py prepare --box C:/tmp/trinity-box [--model qwen2.5:0.5b] [--empty-vault]
    python tools/beta_scenarios/sandbox.py run     --box C:/tmp/trinity-box [--voice] [--virtual-mic 0.02|off]
    python tools/beta_scenarios/sandbox.py electron --box C:/tmp/trinity-box [--cdp-port 9333]
    python tools/beta_scenarios/sandbox.py stop

prepare  kopiert config/ (settings.json mit sicheren Änderungen: Telegram, Dashboard, Trinity Connect,
         Voice Loop, Wake-Word, Selbstentwicklung und Display aus) und den Vault in den Sandkasten.
run      startet das echte Backend; VOR dem Start wird JEDE Modul-Konstante, die auf logs/, memory/,
         config/, outputs/ oder .selfdev/ im Projekt zeigt, in den Sandkasten umgebogen — generisch,
         nicht über eine handgepflegte Liste (ein neuer Pfad in einem neuen Dienst rutscht so nicht
         durch). Sprache ist stumm, außer mit --voice.
electron startet die echte Oberfläche gegen denselben Sandkasten (TRINITY_SETTINGS_PATH) mit CDP-Port.
stop     beendet beides (erkannt an der Kommandozeile).

Für eigene Probe-Skripte: `from sandbox import enter_sandbox; enter_sandbox(box)` vor dem ersten
Import eines Dienstes, danach wie gewohnt importieren. Kontrolle hinterher: snapshot.py compare.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import pkgutil
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIRS = ("logs", "memory", "config", "outputs", ".selfdev", "extensions")   # 2026-11-07: Erweiterungen
# Nie in den Sandkasten kopieren: Geheimnisse und Laufzeitdateien der echten Instanz.
CONFIG_SKIP = {"settings.json", "connected_devices.json", "ws_token", "confirm_key"}
SAFE_OVERRIDES = {
    "telegram": {"bot_token": "", "chat_id": "", "allowed_user_id": ""},
    "dashboard.enabled": False,
    "trinity_connect.enabled": False,
    "voice_loop.enabled": False,
    "wake_word.enabled": False,
    "self_dev.enabled": False,
    "display.enabled": False,
    "goal_engine.telegram": False,
    "fugu.background_eval.enabled": False,
    "local_llm.base_url": "http://127.0.0.1:11434",
}


def _set(settings: dict, dotted: str, value) -> None:
    node = settings
    *parents, last = dotted.split(".")
    for key in parents:
        node = node.setdefault(key, {})
    node[last] = value


def settings_path(box: Path) -> Path:
    return Path(box) / "config" / "settings.json"


def ws_url(box: Path | None, port: int) -> str:
    """Marketplace Schritt 3a (ADR 0006 Punkt 1): das Backend im Sandkasten verlangt seinen Token. Es schreibt
    ihn beim Start nach <box>/config/ws_token (neben die Sandkasten-settings.json). Fehlt er: ohne Token."""
    try:
        token = (settings_path(box).parent / "ws_token").read_text(encoding="utf-8").strip() if box else ""
    except OSError:
        token = ""
    return f"ws://127.0.0.1:{port}/" + (f"?token={token}" if token else "")


def prepare(box: Path, model: str | None = None, empty_vault: bool = False) -> Path:
    box = Path(box)
    if box.exists():
        shutil.rmtree(box)
    for name in RUNTIME_DIRS:
        (box / name).mkdir(parents=True, exist_ok=True)
    for item in (PROJECT_ROOT / "config").iterdir():
        if item.name in CONFIG_SKIP or item.name.startswith(("settings.json.", "connected_devices.json.", "ws_token", "confirm_key")):
            continue
        target = box / "config" / item.name
        shutil.copytree(item, target) if item.is_dir() else shutil.copy2(item, target)
    real = PROJECT_ROOT / "config" / "settings.json"
    source = real if real.is_file() else PROJECT_ROOT / "config" / "settings.example.json"
    settings = json.loads(source.read_text(encoding="utf-8-sig"))
    for dotted, value in SAFE_OVERRIDES.items():
        _set(settings, dotted, value)
    vault = box / "vault"
    configured = str(settings.get("memory", {}).get("vault_path") or "").strip()
    real_vault = Path(configured) if configured else None   # Path("") wäre ".", der aktuelle Ordner!
    template = PROJECT_ROOT / "config" / "vault_template"
    if not empty_vault and real_vault is not None and real_vault.is_absolute() and real_vault.is_dir():
        shutil.copytree(real_vault, vault)
    elif template.is_dir():
        shutil.copytree(template, vault)
    else:
        vault.mkdir()
    _set(settings, "memory.vault_path", str(vault))
    if model:
        _set(settings, "local_llm.primary_model", model)
        _set(settings, "local_llm.fallback_model", model)
        _set(settings, "local_llm.code_model", model)
        # A3 (2026-09-26): llm_routing nennt die Modelle je Aufgabe ausdrücklich und gewinnt gegen
        # primary_model — ohne das lud der Sandkasten trotz --model qwen2.5:14b. Nur lokale
        # Ollama-Namen ("name:tag") ersetzen; "claude" und Provider-Einträge bleiben.
        routing = settings.get("llm_routing")
        if isinstance(routing, dict):
            for key, value in routing.items():
                if isinstance(value, str) and ":" in value:
                    routing[key] = model
    settings_path(box).write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    return settings_path(box)


def import_all_backend_modules() -> list[str]:
    """Jedes Backend-Modul einmal importieren, damit auch später (in Funktionen) importierte
    Module ihre Pfade schon umgebogen haben. Gibt fehlgeschlagene Importe zurück."""
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))
    import backend

    failed = []
    for info in pkgutil.walk_packages(backend.__path__, "backend."):
        if ".tests" in info.name or info.name.endswith("__main__"):
            continue
        try:
            importlib.import_module(info.name)
        except Exception as exc:  # noqa: BLE001 — optionale Pakete fehlen evtl. (z.B. TTS)
            failed.append(f"{info.name}: {type(exc).__name__}")
    return failed


def redirect_paths(box: Path) -> list[tuple[object, str, Path]]:
    """Jede Path-Konstante eines backend.*-Moduls unter <Projekt>/<RUNTIME_DIRS> -> <box>/<gleicher Pfad>.
    Gibt (Modul, Attribut, alter Wert) zurück, damit Tests das rückgängig machen können."""
    root = PROJECT_ROOT.resolve()
    changed = []
    for name, module in list(sys.modules.items()):
        if module is None or not name.startswith("backend.") or ".tests" in name:
            continue
        for attr, value in list(vars(module).items()):
            if not isinstance(value, Path):
                continue
            try:
                rel = value.resolve().relative_to(root)
            except (ValueError, OSError):
                continue
            if not rel.parts or rel.parts[0] not in RUNTIME_DIRS:
                continue
            setattr(module, attr, Path(box) / rel)
            changed.append((module, attr, value))
    return changed


def enter_sandbox(box: Path, mute: bool = True) -> list[str]:
    """Für Probe-Skripte: Einstellungen + alle Schreibpfade in den Sandkasten. Vor jedem Dienst-Import aufrufen."""
    os.environ["TRINITY_SETTINGS_PATH"] = str(settings_path(box))
    failed = import_all_backend_modules()
    changed = redirect_paths(box)
    if mute:
        from backend.services.tts_service import TTSService

        TTSService.speak = lambda self, *a, **k: True
    print(f"[sandbox] {len(changed)} Pfade umgebogen, Einstellungen: {settings_path(box)}", flush=True)
    if failed:
        print("[sandbox] nicht importierbar (optionale Pakete?):", ", ".join(failed), flush=True)
    return [f"{m.__name__}.{a}" for m, a, _ in changed]


def run(box: Path, voice: bool = False, virtual_mic: str | None = None) -> None:
    if virtual_mic is not None:
        level_file = Path(box) / "virtual_mic_level.txt"
        level_file.write_text(virtual_mic, encoding="utf-8")
        os.environ["TRINITY_VIRTUAL_MIC_LEVEL_FILE"] = str(level_file)
        sys.path.insert(0, str(Path(__file__).resolve().parent / "virtual_mic"))
    enter_sandbox(box, mute=not voice)
    from backend import main as backend_main

    backend_main.main()


def electron(box: Path, cdp_port: int = 9333) -> subprocess.Popen:
    exe = PROJECT_ROOT / "electron" / "node_modules" / "electron" / "dist" / "electron.exe"
    env = dict(os.environ, TRINITY_SETTINGS_PATH=str(settings_path(box)))
    return subprocess.Popen([str(exe), ".", f"--remote-debugging-port={cdp_port}"], cwd=PROJECT_ROOT / "electron", env=env)


def stop() -> list[int]:
    import psutil

    killed = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        cmd = " ".join(proc.info["cmdline"] or [])
        if ("sandbox.py" in cmd and " run" in cmd) or ("electron" in (proc.info["name"] or "").lower() and "--remote-debugging-port" in cmd):
            try:
                proc.kill()
                killed.append(proc.info["pid"])
            except psutil.Error:
                pass
    return killed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--box", required=True, type=Path)
    p.add_argument("--model")
    p.add_argument("--empty-vault", action="store_true")
    r = sub.add_parser("run")
    r.add_argument("--box", required=True, type=Path)
    r.add_argument("--voice", action="store_true")
    r.add_argument("--virtual-mic")
    e = sub.add_parser("electron")
    e.add_argument("--box", required=True, type=Path)
    e.add_argument("--cdp-port", type=int, default=9333)
    sub.add_parser("stop")
    args = parser.parse_args()
    if args.cmd == "prepare":
        print("Sandkasten bereit:", prepare(args.box, args.model, args.empty_vault))
    elif args.cmd == "run":
        run(args.box, args.voice, args.virtual_mic)
    elif args.cmd == "electron":
        print("Electron gestartet, PID", electron(args.box, args.cdp_port).pid)
    else:
        print("beendet:", stop())


if __name__ == "__main__":
    main()
