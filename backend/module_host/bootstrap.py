"""Startprogramm eines Code-Moduls im Extension Host (Marketplace Schritt 7, ADR 0007) — PROTOTYP, nur Windows.

Läuft als eigener Prozess: `python -I -B bootstrap.py` (isoliert: keine Umgebungsvariablen, kein site-packages, kein
Skriptordner im Suchpfad, keine .pyc). Nur Standardbibliothek, nichts aus dem Trinity-Backend.

Ablauf: hello → warten auf go (der Host steckt den Prozess vorher in das Job Object) → Rechte abgeben (alle Privilegien
außer Traverse, Integritätsstufe Low) → ready → Modul laden → run(api) → done/error. Bis ready läuft nur dieser Code;
Modulcode erst danach. Alles, was danach kommt, behandelt der Host als untrusted.
"""
import ctypes
import importlib.util
import json
import os
import sys
from ctypes import wintypes

PROTO_IN = sys.stdin.buffer
PROTO_OUT = sys.stdout.buffer
sys.stdout = sys.stderr          # print() eines Moduls landet nie im Protokoll

_TOKEN_QUERY, _TOKEN_ADJUST_PRIVILEGES, _TOKEN_ADJUST_DEFAULT = 0x0008, 0x0020, 0x0080
_TOKEN_PRIVILEGES, _TOKEN_INTEGRITY_LEVEL = 3, 25
_SE_PRIVILEGE_REMOVED, _SE_GROUP_INTEGRITY = 0x4, 0x20
_SE_CHANGE_NOTIFY_PRIVILEGE = 23     # Traverse-Recht, fest in winnt.h — ohne es scheitern Pfade durch fremde Ordner
_ERROR_NOT_ALL_ASSIGNED = 1300
_LOW_SID = "S-1-16-4096"


class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class _LUID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Luid", _LUID), ("Attributes", wintypes.DWORD)]


class _SID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Sid", wintypes.LPVOID), ("Attributes", wintypes.DWORD)]


_k = ctypes.WinDLL("kernel32", use_last_error=True)
_a = ctypes.WinDLL("advapi32", use_last_error=True)
_k.GetCurrentProcess.restype = wintypes.HANDLE
_k.LocalFree.argtypes, _k.LocalFree.restype = [wintypes.LPVOID], wintypes.LPVOID
_a.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
_a.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
                                   ctypes.POINTER(wintypes.DWORD)]
_a.SetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
_a.AdjustTokenPrivileges.argtypes = [wintypes.HANDLE, wintypes.BOOL, wintypes.LPVOID, wintypes.DWORD,
                                     wintypes.LPVOID, wintypes.LPVOID]
_a.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.LPVOID)]
_a.GetLengthSid.argtypes, _a.GetLengthSid.restype = [wintypes.LPVOID], wintypes.DWORD
_a.GetSidSubAuthorityCount.argtypes = [wintypes.LPVOID]
_a.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
_a.GetSidSubAuthority.argtypes = [wintypes.LPVOID, wintypes.DWORD]
_a.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)


def _ok(result, what):
    if not result:
        raise OSError(f"{what} fehlgeschlagen (Windows-Fehler {ctypes.get_last_error()})")
    return result


def _token(access):
    token = wintypes.HANDLE()
    _ok(_a.OpenProcessToken(_k.GetCurrentProcess(), access, ctypes.byref(token)), "OpenProcessToken")
    return token


def _info(token, cls):
    size = wintypes.DWORD()
    _a.GetTokenInformation(token, cls, None, 0, ctypes.byref(size))
    buffer = ctypes.create_string_buffer(size.value)
    _ok(_a.GetTokenInformation(token, cls, buffer, size, ctypes.byref(size)), "GetTokenInformation")
    return buffer


def _privileges(token):
    buffer = _info(token, _TOKEN_PRIVILEGES)
    count = wintypes.DWORD.from_buffer(buffer).value
    return list((_LUID_AND_ATTRIBUTES * count).from_buffer(buffer, ctypes.sizeof(wintypes.DWORD)))


def _rid(token):
    sid = _SID_AND_ATTRIBUTES.from_buffer(_info(token, _TOKEN_INTEGRITY_LEVEL)).Sid
    return int(_a.GetSidSubAuthority(sid, _a.GetSidSubAuthorityCount(sid)[0] - 1)[0])


def drop_rights():
    """Alle Privilegien endgültig entfernen (außer Traverse) und die eigene Integritätsstufe auf Low senken."""
    token = _token(_TOKEN_QUERY | _TOKEN_ADJUST_PRIVILEGES | _TOKEN_ADJUST_DEFAULT)
    remove = [p for p in _privileges(token)
              if not (p.Luid.LowPart == _SE_CHANGE_NOTIFY_PRIVILEGE and p.Luid.HighPart == 0)]
    if remove:
        class _TokenPrivileges(ctypes.Structure):
            _fields_ = [("Count", wintypes.DWORD), ("Privileges", _LUID_AND_ATTRIBUTES * len(remove))]
        state = _TokenPrivileges(len(remove))
        for i, p in enumerate(remove):
            state.Privileges[i] = _LUID_AND_ATTRIBUTES(p.Luid, _SE_PRIVILEGE_REMOVED)
        ctypes.set_last_error(0)
        _ok(_a.AdjustTokenPrivileges(token, False, ctypes.byref(state), 0, None, None), "AdjustTokenPrivileges")
        if ctypes.get_last_error() == _ERROR_NOT_ALL_ASSIGNED:
            raise OSError("AdjustTokenPrivileges: nicht alle Privilegien entfernt")
    sid = wintypes.LPVOID()
    _ok(_a.ConvertStringSidToSidW(_LOW_SID, ctypes.byref(sid)), "ConvertStringSidToSid")
    try:
        label = _SID_AND_ATTRIBUTES(sid, _SE_GROUP_INTEGRITY)      # TOKEN_MANDATORY_LABEL hat nur dieses Feld
        _ok(_a.SetTokenInformation(token, _TOKEN_INTEGRITY_LEVEL, ctypes.byref(label),
                                   ctypes.sizeof(label) + _a.GetLengthSid(sid)), "SetTokenInformation")
    finally:
        _k.LocalFree(sid)


def send(message):
    PROTO_OUT.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
    PROTO_OUT.flush()


def receive():
    line = PROTO_IN.readline()
    if not line:
        raise SystemExit(0)
    return json.loads(line)


class Api:
    """Einzige Verbindung des Moduls nach draußen: Werkzeuge über den Tool Broker des Hosts."""

    def __init__(self, scopes=()):
        self._last = 0
        self.scopes = list(scopes)        # freigegebene Lese-Bereiche, nur als Hinweis: der Broker prüft jeden Aufruf

    def call(self, tool, args):
        self._last += 1
        send({"t": "call", "id": self._last, "tool": tool, "args": args})
        reply = receive()
        if reply.get("t") != "reply" or reply.get("id") != self._last:
            raise RuntimeError("Protokollfehler: Antwort passt nicht zum Aufruf")
        return reply.get("result")


def main():
    send({"t": "hello", "pid": os.getpid()})
    go = receive()
    if go.get("t") != "go":
        return
    if go.get("low"):
        drop_rights()
    token = _token(_TOKEN_QUERY)
    send({"t": "ready", "rid": _rid(token), "privileges": len(_privileges(token))})
    try:
        spec = importlib.util.spec_from_file_location("trinity_module", go["entry"])
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        send({"t": "done", "result": module.run(Api(go.get("scopes") or []))})
    except BaseException as exc:          # auch SystemExit/MemoryError eines Moduls: als Fehler melden
        send({"t": "error", "error": f"{type(exc).__name__}: {exc}"[:300]})


if __name__ == "__main__":
    main()
