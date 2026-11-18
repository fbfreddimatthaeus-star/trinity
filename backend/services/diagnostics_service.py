"""
DiagnosticsService — Diagnose-Paket für Tester (STATUS.md B4, 2026-09-26).

Tester sollen bei einem Problem EINE Datei schicken können, ohne Logs zu suchen
und ohne ihre settings.json (mit API-Keys) herzugeben. create_bundle() schreibt
eine ZIP nach outputs/diagnose/ mit:

    README.txt            was drin ist und was bewusst fehlt
    logs/*.log            die letzten Zeilen von trinity.log, supervisor.log, colibri.log
    settings_redacted.json  settings.json, Geheimnisse geschwärzt
    system.json           Versionen (Python, Pakete, Electron, Git), RAM, Platte, Ollama-Modelle
    fehlercodes.json      die letzten Fehlercodes (T-…, 27.7) mit Stufe und Zeitpunkt, ohne Meldungstext

Nie enthalten: Gesprächsverlauf (interactions.json), Token-Statistik, Vault-
Inhalte, die echte settings.json, der WebSocket-Token.

Geschwärzt wird doppelt: nach Schlüsselnamen (key, token, secret, pin, hash, salt,
chat_id, …) und nach Wertmustern bekannter Schlüsselformate (sk-ant-…, Telegram-
Bot-Token, AIza…, gsk_…, pplx-…, hf_…, Bearer …). Dazu werden der Windows-Benutzer-
ordner und Tailscale-Adressen unkenntlich gemacht.

Läuft auch OHNE Backend (der häufigste Fall bei Testern: Trinity startet gar
nicht): `diagnose.bat` bzw. `python -m backend.services.diagnostics_service`.
Im laufenden Trinity: Knopf „Diagnose-Paket erstellen“ im Settings-Panel
(`diagnostics.enabled`, Regel 9). Jeder Teilschritt ist einzeln abgesichert —
fehlt etwas (kein Ollama, kein Git), steht das im Paket statt eines Absturzes.
"""
from __future__ import annotations

import importlib.metadata
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

from backend.services import config as config_module
from backend.services import error_codes, notice_store
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.diagnostics")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = PROJECT_ROOT / "logs"
OUTPUT_DIR = PROJECT_ROOT / "outputs" / "diagnose"
KEEP_BUNDLES = 5
LOG_TAILS = {"trinity.log": 400, "supervisor.log": 200, "colibri.log": 100}
PACKAGES = (
    "anthropic", "openai", "websockets", "fastapi", "uvicorn", "requests", "pydantic", "psutil",
    "faster-whisper", "silero-vad", "openwakeword", "sounddevice", "pyttsx3", "coqui-tts", "TTS", "torch",
    "chromadb", "sentence-transformers", "diffusers", "transformers", "playwright", "pygetwindow",
    "pyautogui", "pyperclip", "apscheduler",
)
REDACTED = "***"

# Schlüssel, deren Werte nie ins Paket gehören (ganzer Name oder Teil davon).
_SECRET_KEY = re.compile(
    r"(api_?key|token|secret|passw|pin|hash|salt|credential|chat_id|user_id|webauthn|private)", re.IGNORECASE)
# ... außer diesen harmlosen Zahlen/Schaltern, die bei der Fehlersuche helfen.
_NOT_SECRET = {"max_tokens", "context_token_budget", "show_token_count", "require_token"}
# Wertmuster, falls ein Geheimnis in einem Log oder unter einem harmlosen Schlüssel steht.
_VALUE_PATTERNS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"), "sk-ant-" + REDACTED),
    (re.compile(r"\bsk-(?:proj-|or-v1-)?[A-Za-z0-9_\-]{20,}"), "sk-" + REDACTED),
    (re.compile(r"(?<!\d)\d{6,12}:[A-Za-z0-9_\-]{30,}"), "<telegram-bot-token>"),  # auch in .../bot<token>/...
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"), "AIza" + REDACTED),
    (re.compile(r"\bgsk_[A-Za-z0-9]{20,}"), "gsk_" + REDACTED),
    (re.compile(r"\bpplx-[A-Za-z0-9]{20,}"), "pplx-" + REDACTED),
    (re.compile(r"\bhf_[A-Za-z0-9]{20,}"), "hf_" + REDACTED),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/\-]{16,}=*"), "Bearer " + REDACTED),
    (re.compile(r"(?i)([?&](?:token|key|api_key|access_token)=)[^&\s\"']+"), r"\1" + REDACTED),
    (re.compile(r"(?i)(chat[_ ]?id\D{0,50}?)(-?\d{5,})"), r"\1" + REDACTED),  # "chat_id automatisch erkannt …: 123"
    (re.compile(r"(?i)\b[a-z0-9-]+\.[a-z0-9-]+\.ts\.net\b"), REDACTED + ".ts.net"),
    (re.compile(r"\b0x[0-9a-fA-F]{64}\b"), "0x" + REDACTED),             # Zieldatei 4.6: Wallet-Schlüssel
)


# Jeder Benutzerordner C:\Users\<Name>\… (auch mit / oder JSON-maskiertem \\) — nicht nur
# der des laufenden Prozesses: real gefunden 2026-09-26, das Paket entstand als
# "Administrator", der Vault lag unter C:\Users\Frederik.
_USER_DIR = re.compile(  # Ordnernamen dürfen Leerzeichen enthalten ("Max Mustermann")
    r"(?i)\b([a-z]:(?:\\\\|\\|/)+users(?:\\\\|\\|/)+)(?!public\b|default\b|%username%)([^\\/\"'<>|:*?\r\n,;()\[\]]+)")


def redact_text(text: str) -> str:
    """Wertmuster + Benutzernamen in Pfaden schwärzen (für Logs und das fertige JSON)."""
    from backend.services.data_gate import _RUNTIME_SECRETS     # 4.6: Wiederherstellungs-Wörter, wortgenau

    for secret in sorted(_RUNTIME_SECRETS, key=len, reverse=True):
        text = text.replace(secret, REDACTED)
    for pattern, replacement in _VALUE_PATTERNS:
        text = pattern.sub(replacement, text)
    text = _USER_DIR.sub(lambda m: m.group(1) + "%USERNAME%", text)
    name = Path.home().name
    if len(name) >= 4:  # derselbe Name außerhalb eines Pfades (z.B. in einer Logzeile)
        text = re.sub(rf"(?i)\b{re.escape(name)}\b", "%USERNAME%", text)
    return text


def redact_settings(value: Any, key: str = "") -> Any:
    """Rekursiv: unter geheimen Schlüsseln bleibt nur sichtbar, OB etwas gesetzt ist.
    Wahrheitswerte bleiben (z.B. require_token: true ist kein Geheimnis)."""
    if isinstance(value, dict):
        return {k: redact_settings(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_settings(v, key) for v in value]
    if isinstance(value, bool) or value is None:
        return value
    if key and key not in _NOT_SECRET and _SECRET_KEY.search(key):
        return f"{REDACTED} (gesetzt)" if str(value).strip() else ""
    if isinstance(value, str):
        return redact_text(value)
    return value


def _tail(path: Path, lines: int) -> str | None:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            content = fh.readlines()
    except OSError:
        return None
    return "".join(content[-lines:])


def _run(cmd: list[str]) -> str | None:
    try:
        out = subprocess.run(cmd, cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip() or None


def _package_versions() -> dict[str, str]:
    versions = {}
    for name in PACKAGES:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            continue
    return versions


def _electron_version() -> str | None:
    for candidate in (PROJECT_ROOT / "electron" / "node_modules" / "electron" / "package.json",):
        try:
            return json.loads(candidate.read_text(encoding="utf-8")).get("version")
        except (OSError, ValueError):
            continue
    return None


def _ollama(settings: dict) -> dict:
    base = str(cfg_get(settings, "local_llm.base_url", "http://127.0.0.1:11434") or "http://127.0.0.1:11434")
    base = base.replace("://localhost", "://127.0.0.1").rstrip("/")
    info: dict[str, Any] = {"base_url": base}
    try:
        info["version"] = requests.get(f"{base}/api/version", timeout=3).json().get("version")
        tags = requests.get(f"{base}/api/tags", timeout=3).json().get("models", [])
        info["models"] = [{"name": m.get("name"), "size_gb": round((m.get("size") or 0) / 1024 ** 3, 1)} for m in tags]
        loaded = requests.get(f"{base}/api/ps", timeout=3).json().get("models", [])
        info["loaded"] = [m.get("name") for m in loaded]
    except (requests.RequestException, ValueError) as exc:
        info["error"] = f"nicht erreichbar: {type(exc).__name__}"
    return info


def _system(settings: dict) -> dict:
    data: dict[str, Any] = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "python_executable_in_venv": sys.prefix != getattr(sys, "base_prefix", sys.prefix),
        "git": {"branch": _run(["git", "rev-parse", "--abbrev-ref", "HEAD"]),
                "commit": _run(["git", "rev-parse", "--short", "HEAD"]),
                "local_changes": bool(_run(["git", "status", "--porcelain"]))},
        "electron": _electron_version(),
        "packages": _package_versions(),
        "settings_file": {"exists": Path(config_module.SETTINGS_PATH).is_file(),
                          "valid_json": not config_module.settings_file_is_invalid()},
    }
    try:
        import psutil

        mem = psutil.virtual_memory()
        data["ram_gb"] = {"total": round(mem.total / 1024 ** 3, 1), "available": round(mem.available / 1024 ** 3, 1)}
    except Exception:  # noqa: BLE001 — psutil optional (Regel 10)
        data["ram_gb"] = None
    try:
        data["disk_free_gb"] = round(shutil.disk_usage(PROJECT_ROOT).free / 1024 ** 3, 1)
    except OSError:
        data["disk_free_gb"] = None
    data["ollama"] = _ollama(settings)
    return data


def _error_codes() -> list[dict]:
    """Fehlercodes aus dem Meldungsverlauf, neueste zuerst. Nur Code, Stufe, Zeitpunkt: der Meldungstext kann
    Namen oder Beträge tragen (Zahlungs-Rückfragen) und bleibt draußen."""
    out = []
    for entry in notice_store.recent():
        known = error_codes.lookup(str(entry.get("code") or ""))
        if known:
            out.append({"timestamp": entry.get("timestamp"), "error_code": known[0], "level": entry.get("level")})
    return out


README = """Trinity — Diagnose-Paket
========================

Erstellt: {created}

Drin:
- logs/        die letzten Zeilen von trinity.log, supervisor.log und colibri.log
- settings_redacted.json  deine Einstellungen OHNE API-Keys, Tokens, PIN, Telegram-IDs
- system.json  Versionen (Python, Pakete, Electron, Git-Stand), RAM, Platte, Ollama-Modelle
- fehlercodes.json  die letzten Fehlercodes (T-…) mit Stufe und Zeitpunkt, ohne Meldungstext;
  was ein Code bedeutet, steht in docs/product/fehlercodes.md

Bewusst NICHT drin: dein Gesprächsverlauf, deine Notizen im Vault, die echte
settings.json, API-Keys oder Tokens. Benutzername und Tailscale-Adresse sind
unkenntlich gemacht.

Du kannst die Dateien vor dem Verschicken selbst öffnen und prüfen.
"""


def create_bundle(settings: dict | None = None, output_dir: Path | None = None) -> dict:
    """{"ok", "path", "size_kb", "files"} oder {"ok": False, "error"}. Nie eine Exception."""
    try:
        settings = settings if settings is not None else config_module.load_settings()
        out_dir = Path(output_dir) if output_dir is not None else OUTPUT_DIR
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = out_dir / f"trinity-diagnose-{stamp}.zip"
        files: list[str] = []
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("README.txt", README.format(created=stamp))
            files.append("README.txt")
            for name, lines in LOG_TAILS.items():
                tail = _tail(LOG_DIR / name, lines)
                if tail is not None:
                    zf.writestr(f"logs/{name}", redact_text(tail))
                    files.append(f"logs/{name}")
            redacted = redact_text(json.dumps(redact_settings(settings), ensure_ascii=False, indent=2))
            zf.writestr("settings_redacted.json", redacted)
            files.append("settings_redacted.json")
            zf.writestr("system.json", redact_text(json.dumps(_system(settings), ensure_ascii=False, indent=2)))
            files.append("system.json")
            zf.writestr("fehlercodes.json", json.dumps(_error_codes(), ensure_ascii=False, indent=2))
            files.append("fehlercodes.json")
        _prune(out_dir)
        size_kb = round(target.stat().st_size / 1024, 1)
        logger.info("Diagnose-Paket erstellt: %s (%s KB)", target.name, size_kb)
        return {"ok": True, "path": str(target), "size_kb": size_kb, "files": files}
    except Exception as exc:  # noqa: BLE001 — Regel 4: ein Diagnose-Werkzeug darf nie selbst abstürzen
        logger.error("Diagnose-Paket fehlgeschlagen: %s", exc)
        return {"ok": False, "error": str(exc)[:200]}


def _prune(out_dir: Path) -> None:
    bundles = sorted(out_dir.glob("trinity-diagnose-*.zip"))
    for old in bundles[:-KEEP_BUNDLES]:
        try:
            old.unlink()
        except OSError:
            pass


def main() -> int:
    result = create_bundle()
    if result.get("ok"):
        print(f"Diagnose-Paket erstellt:\n  {result['path']}\n({result['size_kb']} KB — bitte diese Datei schicken)")
        return 0
    print(f"Diagnose-Paket konnte nicht erstellt werden: {result.get('error')}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
