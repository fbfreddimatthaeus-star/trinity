"""Geschützter Schlüsselspeicher (Zieldatei 4.4, 1.0-Kriterium 3; Nutzer-Entscheidung 2026-11-07: Windows-
Anmeldeinformationsverwaltung über eine eigene Anbindung, kein zusätzliches Paket).

settings.json enthält statt eines Geheimnisses nur noch den Verweis REF ("@keystore"). config.load_settings() setzt
beim Lesen die echten Werte ein (resolve), config.save_settings() nimmt sie beim Schreiben wieder heraus (extract) —
der Rest von Trinity liest Schlüssel wie bisher aus dem Settings-Dict. Einträge heißen „Trinity/<Pfad>“ und sind in
der Windows-Anmeldeinformationsverwaltung sichtbar und löschbar; sie gelten nur für diesen Windows-Benutzer.

Migration: Ein Geheimnis im Klartext wird erst in den Speicher geschrieben, dann zurückgelesen und verglichen, erst
danach ersetzt der Verweis den Klartext — ein Abbruch verliert keinen Schlüssel, ein zweiter Lauf macht weiter.
In den echten Speicher schreibt nur, wer die echte config/settings.json schreibt (persist=True); Tests und
Sandkästen (TRINITY_SETTINGS_PATH) lesen höchstens daraus und behalten ihre Werte in ihrer eigenen Datei.

    venv\\Scripts\\python.exe -m backend.services.keystore set <pfad>   # Geheimnis über stdin (Electron, Setup)
"""
from __future__ import annotations

import copy
import ctypes
import logging
import sys
from typing import Any

logger = logging.getLogger("trinity.keystore")

REF = "@keystore"
TARGET_PREFIX = "Trinity/"
FIXED_SECRET_PATHS = ("anthropic.api_key", "telegram.bot_token", "trinity_connect_master_token", "colibri.api_key")
_MAX_BLOB = 2560          # CRED_MAX_CREDENTIAL_BLOB_SIZE


class _WindowsCredentials:
    """CredWriteW/CredReadW/CredDeleteW (advapi32), Typ GENERIC, gespeichert für diesen Benutzer auf diesem PC."""
    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2
    ERROR_NOT_FOUND = 1168

    def __init__(self):
        from ctypes import wintypes

        class FILETIME(ctypes.Structure):
            _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

        class CREDENTIAL(ctypes.Structure):
            _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                        ("Comment", wintypes.LPWSTR), ("LastWritten", FILETIME),
                        ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                        ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                        ("UserName", wintypes.LPWSTR)]

        self.CREDENTIAL = CREDENTIAL
        api = ctypes.WinDLL("advapi32", use_last_error=True)
        self._write, self._read, self._delete, self._free = api.CredWriteW, api.CredReadW, api.CredDeleteW, api.CredFree
        self._write.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
        self._write.restype = wintypes.BOOL
        self._read.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
        self._read.restype = wintypes.BOOL
        self._delete.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self._delete.restype = wintypes.BOOL
        self._free.argtypes = [ctypes.c_void_p]

    def set(self, target: str, value: str) -> bool:
        blob = value.encode("utf-8")
        if len(blob) > _MAX_BLOB:
            return False
        buffer = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        cred = self.CREDENTIAL()
        cred.Type, cred.Persist = self.CRED_TYPE_GENERIC, self.CRED_PERSIST_LOCAL_MACHINE
        cred.TargetName, cred.UserName = target, "trinity"
        cred.Comment = "Trinity — Schlüssel aus config/settings.json (Zieldatei 4.4)"
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))
        return bool(self._write(ctypes.byref(cred), 0))

    def get(self, target: str) -> str | None:
        pointer = ctypes.POINTER(self.CREDENTIAL)()
        if not self._read(target, self.CRED_TYPE_GENERIC, 0, ctypes.byref(pointer)):
            return None
        try:
            cred = pointer.contents
            return ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize).decode("utf-8")
        finally:
            self._free(pointer)

    def delete(self, target: str) -> bool:
        return bool(self._delete(target, self.CRED_TYPE_GENERIC, 0)) or ctypes.get_last_error() == self.ERROR_NOT_FOUND


def _make_backend():
    if sys.platform != "win32":
        return None
    try:
        return _WindowsCredentials()
    except (OSError, AttributeError) as exc:  # Regel 10: ohne Speicher bleibt es beim bisherigen Verhalten
        logger.warning("Windows-Anmeldeinformationsverwaltung nicht nutzbar: %s", exc)
        return None


_backend = _make_backend()


def available() -> bool:
    return _backend is not None


def target(path: str) -> str:
    return TARGET_PREFIX + path


def secret_paths(settings: dict[str, Any]) -> list[str]:
    providers = settings.get("api_providers") if isinstance(settings.get("api_providers"), dict) else {}
    return [*FIXED_SECRET_PATHS, *(f"api_providers.{name}.api_key" for name in providers)]


def _get(settings: dict, path: str):
    node: Any = settings
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _set(settings: dict, path: str, value: str) -> None:
    node = settings
    *parents, last = path.split(".")
    for part in parents:
        node = node.setdefault(part, {})
    node[last] = value


def _is_secret(value) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value != REF and not (
        "DEIN" in value.upper() or "YOUR" in value.upper())       # Platzhalter („sk-ant-DEIN-KEY“) sind keine


def plaintext_paths(settings: dict[str, Any]) -> list[str]:
    """Pfade, an denen settings.json noch ein Geheimnis im Klartext trägt."""
    return [p for p in secret_paths(settings) if _is_secret(_get(settings, p))]


def resolve(settings: dict[str, Any]) -> dict[str, Any]:
    """Setzt für jeden Verweis den Wert aus dem Speicher ein (in place). Fehlt er, bleibt der Slot leer — „Anbieter
    nicht verfügbar“, kein Fehler (Zieldatei ⑤)."""
    for path in secret_paths(settings):
        if _get(settings, path) == REF:
            value = _backend.get(target(path)) if _backend is not None else None
            if value is None:
                logger.warning("Schlüssel %s fehlt in der Windows-Anmeldeinformationsverwaltung — Slot bleibt leer", path)
            _set(settings, path, value or "")
    return settings


def extract(settings: dict[str, Any], persist: bool) -> tuple[dict[str, Any], int]:
    """Kopie fürs Schreiben in settings.json: Geheimnisse wandern in den Speicher (nur mit persist=True, also für die
    echte Datei), stattdessen steht REF da. Erst schreiben, zurücklesen, vergleichen — dann ersetzen. Ein geleerter Slot
    löscht auch den Speicher-Eintrag. Gibt (Kopie, Zahl neu gespeicherter Geheimnisse) zurück."""
    out = copy.deepcopy(settings)
    if not persist or _backend is None:
        return out, 0
    stored = 0
    for path in secret_paths(out):
        value = _get(out, path)
        if _is_secret(value):
            name = target(path)
            if _backend.set(name, value) and _backend.get(name) == value:
                _set(out, path, REF)
                stored += 1
            else:
                logger.error("Schlüssel %s konnte nicht sicher gespeichert werden — bleibt vorerst in settings.json",
                             path)
        elif value == "":
            _backend.delete(target(path))
    return out, stored


def store(path: str, value: str) -> bool:
    """Ein Geheimnis direkt speichern (Electron-Hilfsweg). Nur bekannte Pfade."""
    if _backend is None or not (path in FIXED_SECRET_PATHS or (path.startswith("api_providers.")
                                                                and path.endswith(".api_key") and path.count(".") == 2)):
        return False
    if not value.strip():
        return _backend.delete(target(path))
    return _backend.set(target(path), value.strip()) and _backend.get(target(path)) == value.strip()


KNOWN_PROVIDERS = ("openai", "groq", "mistral", "perplexity", "anthropic", "cohere", "together_ai", "gemini", "openrouter")


def purge(settings: dict[str, Any] | None = None) -> int:
    """Deinstallation (uninstall.bat, nur auf ausdrückliche Wahl): alle Trinity-Einträge löschen. Gibt die Zahl
    gelöschter Einträge zurück."""
    if _backend is None:
        return 0
    providers = set(KNOWN_PROVIDERS) | set((settings or {}).get("api_providers") or {})
    paths = [*FIXED_SECRET_PATHS, *(f"api_providers.{name}.api_key" for name in sorted(providers))]
    removed = 0
    for path in paths:
        if _backend.get(target(path)) is not None and _backend.delete(target(path)):
            removed += 1
    return removed


def main(argv: list[str]) -> int:
    """`set <pfad>`: Geheimnis von stdin lesen und speichern (nie als Argument — das stünde in der Prozessliste).
    `purge`: alle Trinity-Einträge löschen (Deinstallation)."""
    if argv == ["purge"]:
        print(f"{purge()} Einträge gelöscht")
        return 0
    if len(argv) != 2 or argv[0] != "set":
        print("Aufruf: python -m backend.services.keystore set <pfad>  (Geheimnis über stdin) | purge", file=sys.stderr)
        return 2
    ok = store(argv[1], sys.stdin.read())
    print("ok" if ok else "fehler")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
