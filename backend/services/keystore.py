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

Jeder Zugriff landet im Audit-Protokoll (Zieldatei 30.3, Nutzer-Freigabe 2026-11-21): Name, Dienst und Zeit, nie der
Wert. Lesen höchstens einmal je Stunde je Schlüssel und Dienst, Schreiben und Löschen immer.

    venv\\Scripts\\python.exe -m backend.services.keystore set <pfad>   # Geheimnis über stdin (Electron, Setup)
"""
from __future__ import annotations

import copy
import ctypes
import logging
import sys
import threading
import time
from typing import Any

logger = logging.getLogger("trinity.keystore")

REF = "@keystore"
TARGET_PREFIX = "Trinity/"
FIXED_SECRET_PATHS = (
    "anthropic.api_key",
    "telegram.bot_token",
    "trinity_connect_master_token",
    "colibri.api_key",
    "dock.token",
    "dock.webhook_secret",
)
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


class PassphraseStore:
    """Portable-Instanz (Zieldatei 4.4): der Windows-Speicher ist an Benutzer und PC gebunden und taugt auf einem Stick
    nicht. Stattdessen config/keys.enc im Instanzordner: scrypt (Salz in der Datei) -> Fernet (AES + HMAC,
    `cryptography`). Die Passphrase wird nie gespeichert; ohne sie ist der Speicher gesperrt (get -> None, set -> False)."""

    VERSION = 1
    N, R, P = 2**15, 8, 1

    def __init__(self, path):
        self.path = path
        self._fernet = None
        self._data: dict[str, str] = {}

    @property
    def locked(self) -> bool:
        return self._fernet is None

    def exists(self) -> bool:
        return self.path.exists()

    def _derive(self, passphrase: str, salt: bytes):
        import base64
        import hashlib

        from cryptography.fernet import Fernet

        key = hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=self.N, r=self.R, p=self.P, maxmem=2**26, dklen=32)
        return Fernet(base64.urlsafe_b64encode(key))

    def unlock(self, passphrase: str) -> bool:
        """Öffnet den Speicher; gibt es ihn noch nicht, wird er mit dieser Passphrase angelegt. False bei falscher
        Passphrase oder kaputter Datei — nie eine Exception."""
        import base64
        import json
        import os

        from cryptography.fernet import InvalidToken

        if not passphrase:
            return False
        try:
            if not self.exists():
                salt = os.urandom(16)
                self._fernet, self._data, self._salt = self._derive(passphrase, salt), {}, salt
                return self._save()
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            salt = base64.b64decode(stored["salt"])
            fernet = self._derive(passphrase, salt)
            data = json.loads(fernet.decrypt(stored["data"].encode("ascii")).decode("utf-8"))
        except (InvalidToken, KeyError, ValueError, OSError) as exc:
            logger.warning("Schlüsselspeicher %s nicht geöffnet: %s", self.path.name, type(exc).__name__)
            return False
        self._fernet, self._data, self._salt = fernet, dict(data), salt
        return True

    def _save(self) -> bool:
        import base64
        import json

        payload = {"version": self.VERSION, "kdf": "scrypt", "n": self.N, "r": self.R, "p": self.P,
                   "salt": base64.b64encode(self._salt).decode("ascii"),
                   "data": self._fernet.encrypt(json.dumps(self._data).encode("utf-8")).decode("ascii")}
        temp = self.path.with_name(self.path.name + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp.write_text(json.dumps(payload, indent=1), encoding="utf-8")
            temp.replace(self.path)
            return True
        except OSError as exc:
            logger.error("Schlüsselspeicher konnte nicht geschrieben werden: %s", exc)
            return False

    def set(self, target: str, value: str) -> bool:
        if self.locked:
            return False
        self._data[target] = value
        return self._save()

    def get(self, target: str) -> str | None:
        return None if self.locked else self._data.get(target)

    def delete(self, target: str) -> bool:
        if self.locked:
            return False
        if target in self._data:
            del self._data[target]
            return self._save()
        return True


INSTANCE_FILE = __import__("pathlib").Path(__file__).resolve().parents[2] / "config" / "instance_id"


class _PerInstallation:
    """Datenverlust-Befund 2026-11-11: Alle Installationen eines Windows-Benutzers teilten „Trinity/<Pfad>“. Die
    Probe-Installation vom 09.11. speicherte ihre leeren Slots — und `extract` löschte damit Groq-, Gemini- und
    Telegram-Schlüssel der echten Installation; ein zweites Wallet hätte die Wiederherstellungs-Wörter überschrieben.

    Jetzt hat jede Installation „Trinity/<ID>/<Pfad>“ (ID zufällig, in config/instance_id, nicht in Git — ein frischer
    Klon oder eine Portable-Instanz bekommt eine eigene, ein verschobener Ordner behält sie). Alte gemeinsame Einträge
    werden nur noch GELESEN und einmal in den eigenen Namensraum übernommen; gelöscht oder überschrieben wird nur der
    eigene."""

    def __init__(self, inner):
        self.inner = inner
        self._instance: str | None = None

    def instance(self) -> str:
        if self._instance is None:
            import secrets

            try:
                value = INSTANCE_FILE.read_text(encoding="ascii").strip()
            except OSError:
                value = ""
            if not (len(value) == 12 and all(c in "0123456789abcdef" for c in value)):
                value = secrets.token_hex(6)
                INSTANCE_FILE.parent.mkdir(parents=True, exist_ok=True)
                INSTANCE_FILE.write_text(value, encoding="ascii")
            self._instance = value
        return self._instance

    def own(self, shared_target: str) -> str:
        return f"{TARGET_PREFIX}{self.instance()}/{shared_target[len(TARGET_PREFIX):]}"

    # Security-Review 2026-11-11 (umgesetzt auf Nutzer-Anweisung): Löschen entfernte nur den eigenen Eintrag, ein alter
    # gemeinsamer schien danach wieder durch (z.B. wallet.card). Bleibt einer, steht im eigenen Namen dieser Marker —
    # er heißt „gelöscht“, wird nie als Wert herausgegeben und stoppt den Rückgriff auf den gemeinsamen.
    DELETED = "\u2400trinity:geloescht"

    def get(self, shared_target: str) -> str | None:
        """Eigener Eintrag, sonst der alte gemeinsame — nur lesen. Übernommen wird er erst, wenn diese Installation ihre
        echte settings.json speichert (extract, persist=True); Sandkästen und Tests schreiben so nie etwas.
        Ein Lösch-Marker heißt: gelöscht, auch wenn es den gemeinsamen noch gibt."""
        value = self.inner.get(self.own(shared_target))
        if value == self.DELETED:
            return None
        return value if value is not None else self.inner.get(shared_target)

    def get_own(self, shared_target: str) -> str | None:
        value = self.inner.get(self.own(shared_target))
        return None if value == self.DELETED else value

    def set(self, shared_target: str, value: str) -> bool:
        return self.inner.set(self.own(shared_target), value)

    def delete(self, shared_target: str) -> bool:
        # nie den gemeinsamen — er kann einer anderen Installation gehören; gibt es ihn, bleibt ein Lösch-Marker
        if self.inner.get(shared_target) is not None:
            return self.inner.set(self.own(shared_target), self.DELETED)
        return self.inner.delete(self.own(shared_target))

    def purge(self, shared_target: str) -> bool:
        """Deinstallation: den eigenen Eintrag, den alten gemeinsamen nur, wenn er genau dem eigenen Wert entspricht."""
        own_value = self.inner.get(self.own(shared_target))
        removed = own_value is not None and self.inner.delete(self.own(shared_target))
        if own_value not in (None, self.DELETED) and self.inner.get(shared_target) == own_value:
            removed = self.inner.delete(shared_target) or removed
        return removed


def _make_backend():
    from backend.services import portable

    if portable.is_portable():
        return PassphraseStore(portable.keys_path())
    if sys.platform != "win32":
        return None
    try:
        return _PerInstallation(_WindowsCredentials())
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


_unresolved: set[str] = set()      # Verweise, die der Speicher nicht auflösen konnte (gesperrt oder Eintrag fehlt)
_warned_missing: set[str] = set()


def needs_passphrase() -> bool:
    return isinstance(_backend, PassphraseStore) and _backend.locked


def unlock(passphrase: str) -> bool:
    """Portable: den verschlüsselten Speicher mit der Passphrase öffnen (legt ihn beim ersten Mal an)."""
    if not isinstance(_backend, PassphraseStore):
        return False
    ok = _backend.unlock(passphrase)
    if ok:
        _unresolved.clear()
    return ok


def ask_passphrase(ask=None, tries: int = 3) -> str:
    """Portable, beim Start (Nutzer-Entscheidung 2026-11-07: Passphrase bei jedem Start): verdeckt abfragen, höchstens
    `tries` Versuche, leer = ohne Cloud-Schlüssel weiter. Gibt die passende Passphrase zurück (der Speicher ist dann
    offen) oder "". Ohne vorhandenen Speicher wird nichts gefragt — angelegt wird er erst über portable-keys.bat."""
    import getpass

    if not needs_passphrase() or not _backend.exists():
        return ""
    ask = ask or getpass.getpass
    for _ in range(tries):
        try:
            phrase = ask("Passphrase für die Trinity-Schlüssel (leer = ohne Cloud-Schlüssel starten): ")
        except EOFError:                 # keine Konsole (z.B. versteckt gestartet)
            return ""
        if not phrase:
            return ""
        if unlock(phrase):
            return phrase
        print("Passphrase falsch.")
    print("Starte ohne Cloud-Schlüssel.")
    return ""


def unlock_from_stdin(stream=None) -> bool:
    """Kind des Supervisors: die Passphrase kommt als erste Zeile über stdin (nie über Umgebung oder Argumente —
    die sähen andere Prozesse). Leere Zeile = ohne Schlüssel."""
    phrase = (stream or sys.stdin).readline().rstrip("\r\n")
    return bool(phrase) and unlock(phrase)


# --- Audit (30.3) ---------------------------------------------------------------------------------------------
AUDIT_READ_SECONDS = 3600.0        # load_settings läuft mehrmals in der Minute — Lesen einmal je Stunde reicht
_audit_seen: dict[tuple[str, str], float] = {}
_audit_seen_lock = threading.Lock()
_now = time.monotonic
_AUDIT_LEVELS = {"read": "read", "write": "data_change", "delete": "data_change"}


def _service() -> str:
    """Der Dienst, der den Schlüssel will: das erste Modul außerhalb des Schlüsselspeichers (config, wallet, …)."""
    frame = sys._getframe(1)
    while frame is not None and (frame.f_globals is globals()
                                 or str(frame.f_globals.get("__name__", "")).startswith(("runpy", "importlib"))):
        frame = frame.f_back
    name = str(frame.f_globals.get("__name__", "")) if frame is not None else ""
    return "kommandozeile" if name in ("", "__main__") else name.rsplit(".", 1)[-1]


def _audit(kind: str, name: str) -> None:
    """Eine Zeile ins Audit-Protokoll: Name und Dienst, nie der Wert. Ein Fehler hier blockiert nie den Zugriff."""
    try:
        service = _service()
        if kind == "read":
            now = _now()
            with _audit_seen_lock:
                last = _audit_seen.get((name, service))
                if last is not None and now - last < AUDIT_READ_SECONDS:
                    return
                _audit_seen[(name, service)] = now      # vor record: kein Wiedereintritt über dessen Importe
        from backend.services import policy_engine as pe

        request = pe.PolicyRequest("personal", f"dienst:{service}", _AUDIT_LEVELS[kind], f"key.{kind}",
                                   resource=name, data_class="secret", provider=service, purpose="Schlüsselspeicher")
        pe.record(request, pe.PolicyDecision(pe.ALLOW, "", "keystore.access"))
    except Exception as exc:
        logger.warning("Schlüsselzugriff nicht protokolliert: %s", type(exc).__name__)


def resolve(settings: dict[str, Any]) -> dict[str, Any]:
    """Setzt für jeden Verweis den Wert aus dem Speicher ein (in place). Fehlt er, bleibt der Slot leer — „Anbieter
    nicht verfügbar“, kein Fehler (Zieldatei ⑤)."""
    locked = needs_passphrase()
    for path in secret_paths(settings):
        if _get(settings, path) == REF:
            value = _backend.get(target(path)) if _backend is not None else None
            if value is not None:
                _audit("read", path)
                _unresolved.discard(path)
            else:
                # gesperrt oder fehlend: nicht verloren — extract schreibt den Verweis zurück. 2026-11-29: auch fehlend,
                # denn ein anderer Windows-Nutzer (Tagestest als Administrator) hat einen eigenen Tresor; sein
                # Speichern leerte sonst die Verweise des Besitzers in settings.json
                _unresolved.add(path)
            if value is None and not locked and path not in _warned_missing:
                # 2026-11-11: einmal je Schlüssel — load_settings läuft mehrmals in der Minute (4 Zeilen/min im Log)
                _warned_missing.add(path)
                logger.warning("Schlüssel %s fehlt in der Windows-Anmeldeinformationsverwaltung — Slot bleibt leer", path)
            _set(settings, path, value or "")
    return settings


def extract(settings: dict[str, Any], persist: bool, on_disk: dict | None = None) -> tuple[dict[str, Any], int]:
    """Kopie fürs Schreiben in settings.json: Geheimnisse wandern in den Speicher (nur mit persist=True, also für die
    echte Datei), stattdessen steht REF da. Erst schreiben, zurücklesen, vergleichen — dann ersetzen. Ein geleerter Slot
    löscht auch den Speicher-Eintrag. Gibt (Kopie, Zahl neu gespeicherter Geheimnisse) zurück.
    `on_disk`: der bisherige Dateiinhalt — ein gesperrter Portable-Speicher lässt nur schon vorhandenen Klartext stehen."""
    out = copy.deepcopy(settings)
    if not persist or _backend is None:
        return out, 0
    stored = 0
    portable_store = isinstance(_backend, PassphraseStore)
    # 2026-11-11: nur den EIGENEN Eintrag vergleichen — ein alter gemeinsamer wird so beim ersten echten Speichern
    # übernommen (_PerInstallation)
    current = getattr(_backend, "get_own", _backend.get)
    for path in secret_paths(out):
        value = _get(out, path)
        if _is_secret(value):
            name = target(path)
            if current(name) == value:
                _set(out, path, REF)             # schon so gespeichert: nicht bei jedem Speichern neu schreiben
            elif _backend.set(name, value) and _backend.get(name) == value:
                _set(out, path, REF)
                stored += 1
                _audit("write", path)
            elif portable_store and path in _unresolved:
                _set(out, path, REF)         # Security-Review 2026-11-07: gesperrt — der gespeicherte Schlüssel gilt
            elif portable_store and _get(on_disk or {}, path) != value:
                # Security-Review 2026-11-07: nie ein NEUES Geheimnis im Klartext auf den Stick (z.B. Connect-Token)
                _set(out, path, "")
                logger.warning("Portable-Schlüsselspeicher gesperrt — %s wird nicht im Klartext gespeichert "
                               "(Schlüssel über portable-keys.bat)", path)
            else:
                logger.error("Schlüssel %s konnte nicht sicher gespeichert werden — bleibt vorerst in settings.json",
                             path)
        elif value == "" and path in _unresolved:
            _set(out, path, REF)             # gesperrt gelesen: Verweis behalten, nicht als „gelöscht“ werten
        elif value == "":
            existed = current(target(path)) is not None
            if _backend.delete(target(path)) and existed:
                _audit("delete", path)         # nur was wirklich da war — sonst bei jedem Speichern je leerem Slot
    return out, stored


def store(path: str, value: str) -> bool:
    """Ein Geheimnis direkt speichern (Electron-Hilfsweg, portable_set). Nur bekannte Pfade."""
    if _backend is None or not (path in FIXED_SECRET_PATHS or (path.startswith("api_providers.")
                                                                and path.endswith(".api_key") and path.count(".") == 2)):
        return False
    if not value.strip():
        ok, kind = _backend.delete(target(path)), "delete"
    else:
        ok, kind = _backend.set(target(path), value.strip()) and _backend.get(target(path)) == value.strip(), "write"
    if ok:
        _audit(kind, path)
    return ok


# Zieldatei 4.6 (2026-11-10): Geheimnisse, die NIE in settings.json stehen, auch nicht als Verweis — sie kommen nie ins
# Settings-Dict, das überall im Speicher liegt. Nur ihr eigener Dienst liest sie (wallet.py: Wiederherstellungs-Wörter).
OWN_SECRETS = ("wallet.seed", "wallet.card", "profile.key")   # profile.key: Schlüssel des Profils (profile.py, 5g)
DELETABLE_SECRETS = ("wallet.card", "profile.key")   # die Wiederherstellungs-Wörter löscht Trinity nie (sonst wäre das Geld weg)


def secret_get(name: str) -> str | None:
    if _backend is None or name not in OWN_SECRETS:
        return None
    value = _backend.get(target(name))
    if value is not None:
        _audit("read", name)
    return value


def secret_set(name: str, value: str) -> bool:
    """Schreiben, zurücklesen, vergleichen — erst dann gilt es als gespeichert."""
    if _backend is None or name not in OWN_SECRETS or not value.strip():
        return False
    ok = _backend.set(target(name), value.strip()) and _backend.get(target(name)) == value.strip()
    if ok:
        _audit("write", name)
    return ok


def secret_delete(name: str) -> bool:
    if _backend is None or name not in DELETABLE_SECRETS:
        return False
    ok = _backend.delete(target(name))
    if ok:
        _audit("delete", name)
    return ok


KNOWN_PROVIDERS = ("openai", "groq", "mistral", "perplexity", "anthropic", "cohere", "together_ai", "gemini", "openrouter")


def purge(settings: dict[str, Any] | None = None) -> int:
    """Deinstallation (uninstall.bat, nur auf ausdrückliche Wahl): alle Trinity-Einträge löschen. Gibt die Zahl
    gelöschter Einträge zurück."""
    if _backend is None:
        return 0
    providers = set(KNOWN_PROVIDERS) | set((settings or {}).get("api_providers") or {})
    paths = [*FIXED_SECRET_PATHS, *(f"api_providers.{name}.api_key" for name in sorted(providers))]
    removed = 0
    for path in paths:                           # nie die Wallet-Wörter (OWN_SECRETS) — sonst wäre das Geld weg
        if isinstance(_backend, _PerInstallation):
            gone = bool(_backend.purge(target(path)))   # nur diese Installation (Befund 2026-11-11)
        else:
            gone = _backend.get(target(path)) is not None and _backend.delete(target(path))
        if gone:
            removed += 1
            _audit("delete", path)
    return removed


def portable_set(path: str, ask=None) -> tuple[bool, str]:
    """Portable (portable-keys.bat): Passphrase und Schlüssel verdeckt abfragen, verschlüsselt speichern, in
    settings.json nur den Verweis eintragen. Beim ersten Mal wird die Passphrase zweimal abgefragt."""
    import getpass

    ask = ask or getpass.getpass
    if not isinstance(_backend, PassphraseStore):
        return False, "Das ist keine Portable-Instanz (portable.flag fehlt)."
    first = not _backend.exists()
    phrase = ask("Passphrase für die Schlüssel" + (" (neu, gut merken!)" if first else "") + ": ")
    if first and ask("Passphrase wiederholen: ") != phrase:
        return False, "Die beiden Passphrasen stimmen nicht überein."
    if len(phrase) < 8 or not unlock(phrase):
        return False, "Passphrase falsch (oder kürzer als 8 Zeichen)."
    value = ask(f"Schlüssel für {path} (leer = löschen): ").strip()
    if not store(path, value):
        return False, "Unbekannter Pfad oder Speichern fehlgeschlagen."
    from backend.services import config

    patch: dict = {}
    _set(patch, path, REF if value else "")
    mode = (config.load_settings().get("setup") or {}).get("operating_mode")
    if value and path.startswith("api_providers.") and mode in ("mixed", "cloud"):
        patch["api_providers"][path.split(".")[1]]["enabled"] = True     # wie der Einrichtungsassistent
    if not config.update_settings(patch):
        return False, "settings.json konnte nicht geschrieben werden."
    return True, "Gespeichert (verschlüsselt in config\\keys.enc)."


def main(argv: list[str]) -> int:
    """`set <pfad>`: Geheimnis von stdin lesen und speichern (nie als Argument — das stünde in der Prozessliste).
    `purge`: alle Trinity-Einträge löschen (Deinstallation). `portable-set <pfad>`: Portable-Schlüssel eintragen."""
    if argv == ["purge"]:
        print(f"{purge()} Einträge gelöscht")
        return 0
    if len(argv) == 2 and argv[0] == "portable-set":
        ok, message = portable_set(argv[1])
        print(message)
        return 0 if ok else 1
    if len(argv) != 2 or argv[0] != "set":
        print("Aufruf: python -m backend.services.keystore set <pfad>  (Geheimnis über stdin) | purge", file=sys.stderr)
        return 2
    ok = store(argv[1], sys.stdin.read())
    print("ok" if ok else "fehler")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
