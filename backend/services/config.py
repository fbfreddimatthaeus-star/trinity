"""
Zentraler Settings-Loader.

Liest config/settings.json (nicht in Git). Fehlt die Datei, wird
config/settings.example.json als Fallback geladen, damit das Backend nie
wegen einer fehlenden lokalen Config abstürzt (Architektur-Regel 4/9/10).
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

from backend.services import keystore, portable

logger = logging.getLogger("trinity.config")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# TRINITY_SETTINGS_PATH (Beta-Vorbereitung): erlaubt Tests/Diagnose mit einer
# eigenen Config-Datei, ohne die echte config/settings.json anzufassen. Ohne
# die Variable ändert sich nichts.
SETTINGS_PATH = (
    Path(os.environ["TRINITY_SETTINGS_PATH"])
    if os.environ.get("TRINITY_SETTINGS_PATH")
    else PROJECT_ROOT / "config" / "settings.json"
)
SETTINGS_EXAMPLE_PATH = PROJECT_ROOT / "config" / "settings.example.json"

# Linie Z, Schritt 1 (2026-10-21): Standard-Modelle der Ziel-Architektur (TRINITY_Zieldatei.md,
# "Ziel-Architektur — Modell-Routing"): Qwen 2.5 7B Instruct ist der lokale Orchestrator, Llama 3.1 8B
# das lokale Backup. Code-Aufgaben laufen lokal über den 7B, bis der Code-Spezialist (OpenRouter, nur
# durch die Datenschleuse) aktiv ist. Das sind nur die Rückfälle — settings.json gewinnt immer.
DEFAULT_PRIMARY_MODEL = "qwen2.5:7b"
DEFAULT_FALLBACK_MODEL = "llama3.1:8b"
DEFAULT_CODE_MODEL = "qwen2.5:7b"


def _load_json(path: Path) -> dict[str, Any]:
    # utf-8-sig: ältere Windows-Editoren (Notepad, PowerShell 5.1 Set-Content)
    # speichern "UTF-8 mit BOM" — mit plain "utf-8" wäre die Datei für Python
    # "ungültiges JSON" und Trinity würde stillschweigend auf das Example
    # zurückfallen (Keys/Vault-Pfad des Testers wären scheinbar weg).
    with path.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def _is_real_settings_file() -> bool:
    """Nur wer die echte config/settings.json schreibt, darf in die Windows-Anmeldeinformationsverwaltung schreiben —
    Tests und Sandkästen (TRINITY_SETTINGS_PATH, umgebogener SETTINGS_PATH) nie."""
    if os.environ.get("TRINITY_SETTINGS_PATH"):
        return False
    try:
        return SETTINGS_PATH.resolve() == (PROJECT_ROOT / "config" / "settings.json").resolve()
    except OSError:
        return False


# Portable (Zieldatei 7.1 Kriterium 10): diese Pfade stehen in der Datei relativ zum Instanzordner, weil der
# Laufwerksbuchstabe eines Sticks von PC zu PC wechselt; im Programm sind sie immer absolut.
PORTABLE_PATHS = ("memory.vault_path",)


def _portable_paths(settings: dict[str, Any], convert) -> dict[str, Any]:
    if not portable.is_portable() or not _is_real_settings_file():
        return settings
    for dotted in PORTABLE_PATHS:
        *parents, last = dotted.split(".")
        node: Any = settings
        for part in parents:
            node = node.get(part) if isinstance(node, dict) else None
        if isinstance(node, dict) and isinstance(node.get(last), str) and node[last].strip():
            node[last] = convert(node[last])
    return settings


def load_settings() -> dict[str, Any]:
    if SETTINGS_PATH.exists():
        try:
            # 2026-11-07 (Zieldatei 4.4): Verweise „@keystore“ werden durch die geschützten Werte ersetzt
            return _portable_paths(keystore.resolve(_load_json(SETTINGS_PATH)), portable.absolute)
        except (json.JSONDecodeError, OSError) as exc:
            logger.error("config/settings.json ungültig (%s) — falle auf example zurück", exc)
    if SETTINGS_EXAMPLE_PATH.exists():
        logger.warning(
            "config/settings.json fehlt — nutze settings.example.json (Platzhalter-Keys, "
            "externe Dienste laufen im Fallback-Modus)"
        )
        return _load_json(SETTINGS_EXAMPLE_PATH)
    logger.error("Weder settings.json noch settings.example.json gefunden — nutze Leer-Config")
    return {}


# Mehrere Threads schreiben settings.json (Begrüßungs-Flag, Mikrofon-Kalibrierung, Dashboard-Login):
# ein Lese-Ändern-Schreiben ohne Sperre verlöre die Änderung des jeweils anderen.
_SETTINGS_LOCK = threading.RLock()


def _existing_file_is_invalid() -> bool:
    """True, wenn settings.json existiert, aber kein gültiges JSON-Objekt enthält (z.B. ein Tippfehler
    nach Handbearbeitung). load_settings() fällt dann still auf das Example zurück — wer diese
    Rückfall-Werte zurückschriebe, würde die (noch reparierbare) Datei des Nutzers vernichten."""
    if not SETTINGS_PATH.exists():
        return False
    try:
        return not isinstance(_load_json(SETTINGS_PATH), dict)
    except (json.JSONDecodeError, OSError):
        return True


def settings_file_is_invalid() -> bool:
    """Öffentlich: existiert settings.json, ist aber kein gültiges JSON-Objekt? (Dann läuft Trinity still mit den
    Beispielwerten — TrinityCore weist den Nutzer im Chat darauf hin.)"""
    return _existing_file_is_invalid()


def save_settings(settings: dict[str, Any]) -> bool:
    """Schreibt settings.json zurück (Zieldatei 10.4: PIN-Hash/WebAuthn-
    Credentials müssen dort persistiert werden, siehe backend/dashboard/
    auth.py). Einzige Stelle im Backend, die settings.json beschreibt —
    alles andere liest nur über load_settings()/get() (Regel 5/9; der Setup-Wizard schreibt
    über settings-io.js). Kein Absturz bei Schreibfehler (Regel 4/10): Aufrufer bekommen False
    und müssen selbst entscheiden, ob das kritisch ist.

    Atomar (Temp-Datei + os.replace): ein Absturz oder Stromausfall mitten im Schreiben darf
    die Datei nie halb zurücklassen — sonst fiele Trinity beim nächsten Start still auf die
    Beispielwerte zurück und der API Key wäre "weg". Ist die vorhandene Datei bereits
    ungültig, bleibt vorher eine Kopie (settings.json.invalid-<Zeit>) erhalten."""
    with _SETTINGS_LOCK:
        temp = SETTINGS_PATH.with_name(f"{SETTINGS_PATH.name}.{os.getpid()}.tmp")
        try:
            SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            if _existing_file_is_invalid():
                keep = SETTINGS_PATH.with_name(f"{SETTINGS_PATH.name}.invalid-{time.strftime('%Y%m%d-%H%M%S')}")
                keep.write_bytes(SETTINGS_PATH.read_bytes())
                logger.warning("Ungültige settings.json wird ersetzt — Kopie liegt unter %s", keep.name)
            # 2026-11-07 (Zieldatei 4.4): Geheimnisse gehen in die Windows-Anmeldeinformationsverwaltung, in der
            # Datei steht nur der Verweis — erst gespeichert und zurückgelesen, dann ersetzt
            try:
                on_disk = _load_json(SETTINGS_PATH) if SETTINGS_PATH.exists() else {}
            except (json.JSONDecodeError, OSError):
                on_disk = {}
            data, stored = keystore.extract(settings, persist=_is_real_settings_file(),
                                            on_disk=on_disk if isinstance(on_disk, dict) else {})
            data = _portable_paths(data, portable.relative_if_inside)
            if stored:
                logger.info("%d Schlüssel in den geschützten Speicher übernommen (%s)", stored,
                            "config/keys.enc" if portable.is_portable() else "Windows-Anmeldeinformationsverwaltung")
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp, SETTINGS_PATH)
            return True
        except OSError as exc:
            logger.error("config/settings.json konnte nicht geschrieben werden: %s", exc)
            try:
                temp.unlink()
            except OSError:
                pass
            return False


def migrate_secrets() -> int:
    """Zieldatei 4.4: Klartext-Schlüssel aus der echten settings.json in den geschützten Speicher übernehmen.
    Wiederholbar; ein Abbruch verliert nichts (keystore.extract). Gibt die Zahl übernommener Schlüssel zurück."""
    with _SETTINGS_LOCK:
        if not _is_real_settings_file() or not keystore.available() or _existing_file_is_invalid() \
                or not SETTINGS_PATH.exists():
            return 0
        try:
            raw = _load_json(SETTINGS_PATH)
        except (json.JSONDecodeError, OSError):
            return 0
        found = keystore.plaintext_paths(raw)
        if not found:
            return 0
        before = len(found)
        if not save_settings(keystore.resolve(raw)):
            return 0
        left = keystore.plaintext_paths(_load_json(SETTINGS_PATH))
        return before - len(left)


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def update_settings(patch: dict[str, Any]) -> bool:
    """Liest settings.json FRISCH von der Platte (nicht das beim Start
    geladene Dict — Dashboard-Auth oder der Setup-Wizard können seitdem
    geschrieben haben), mergt `patch` rekursiv hinein und speichert.
    Fehlt settings.json noch, dient settings.example.json als Basis, damit nie
    eine Datei mit NUR dem Patch entsteht (die würde beim nächsten Start alle
    anderen Werte verlieren). Für kleine Zustands-Flags wie
    `onboarding.completed` — Aufrufer bekommen False bei Schreibfehler.

    Ist settings.json vorhanden, aber KEIN gültiges JSON, wird NICHTS geschrieben (False): sonst
    ersetzte das Beispiel + Patch die Datei des Nutzers und sein Key/Vault-Pfad wären verloren.
    Der Lese-Ändern-Schreiben-Ablauf läuft unter einer Sperre (kein verlorenes Update)."""
    with _SETTINGS_LOCK:
        if _existing_file_is_invalid():
            logger.error(
                "config/settings.json ist kein gültiges JSON — die Änderung %s wurde NICHT gespeichert, damit "
                "deine Einstellungen nicht durch die Beispielwerte ersetzt werden. Bitte die Datei reparieren.",
                sorted(patch),
            )
            return False
        return save_settings(_deep_merge(load_settings(), patch))


def get(settings: dict[str, Any], dotted_key: str, default: Any = None) -> Any:
    """Liest einen verschachtelten Wert, z.B. get(settings, 'tts.language')."""
    node: Any = settings
    for part in dotted_key.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node
