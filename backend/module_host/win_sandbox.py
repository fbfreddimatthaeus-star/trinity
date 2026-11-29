"""Windows-Bausteine des Extension Hosts (Marketplace Schritt 7, ADR 0007) — PROTOTYP, nur ctypes, nur Windows.

- Job Object: Speicher je Prozess, CPU-Zeit, höchstens N Prozesse (keine Kindprozesse), Kill-on-close, keine
  Fehlerdialoge, UI-Sperren (Zwischenablage, Desktop, Systemeinstellungen, Abmelden). Die Grenzen werden nach dem
  Setzen zurückgelesen — was nicht gesetzt ist, gilt nicht.
- Integritätsstufe eines Prozesses lesen (der Host prüft, dass das Modul wirklich auf Low läuft).
- Mandatory Label auf einen Ordner setzen: Low für den eigenen Datenordner des Moduls, „No-Read-Up“ für Köder in Tests.

Jeder Rückgabewert wird geprüft; ein Fehler wird zu OSError mit dem Windows-Fehlercode.
"""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

LOW_RID, MEDIUM_RID, HIGH_RID = 0x1000, 0x2000, 0x3000

JOB_OBJECT_LIMIT_PROCESS_TIME = 0x2
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x8
JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x100
JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x400
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
UI_LIMITS = 0xFF          # Handles, Zwischenablage lesen/schreiben, Systemparameter, Anzeige, Atome, Desktop, Abmelden
_BASIC_UI_RESTRICTIONS = 4
_EXTENDED_LIMIT_INFORMATION = 9
_PROCESS_TERMINATE, _PROCESS_SET_QUOTA, _PROCESS_QUERY_LIMITED = 0x0001, 0x0100, 0x1000
_TOKEN_QUERY, _TOKEN_INTEGRITY_LEVEL = 0x0008, 25
_SE_FILE_OBJECT, _LABEL_SECURITY_INFORMATION = 1, 0x10


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD)]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION), ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class JOBOBJECT_BASIC_UI_RESTRICTIONS(ctypes.Structure):
    _fields_ = [("UIRestrictionsClass", wintypes.DWORD)]


class SID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Sid", wintypes.LPVOID), ("Attributes", wintypes.DWORD)]


def _libs():
    if sys.platform != "win32":
        raise OSError("Der Extension Host läuft nur unter Windows.")
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    a = ctypes.WinDLL("advapi32", use_last_error=True)
    H, D, B, P = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.LPVOID
    for fn, args, res in (
            (k.CreateJobObjectW, [P, wintypes.LPCWSTR], H),
            (k.SetInformationJobObject, [H, ctypes.c_int, P, D], B),
            (k.QueryInformationJobObject, [H, ctypes.c_int, P, D, ctypes.POINTER(D)], B),
            (k.AssignProcessToJobObject, [H, H], B),
            (k.TerminateJobObject, [H, wintypes.UINT], B),
            (k.OpenProcess, [D, B, D], H),
            (k.CloseHandle, [H], B),
            (k.LocalFree, [P], P),
            (a.OpenProcessToken, [H, D, ctypes.POINTER(H)], B),
            (a.GetTokenInformation, [H, ctypes.c_int, P, D, ctypes.POINTER(D)], B),
            (a.GetSidSubAuthorityCount, [P], ctypes.POINTER(ctypes.c_ubyte)),
            (a.GetSidSubAuthority, [P, D], ctypes.POINTER(D)),
            (a.ConvertStringSecurityDescriptorToSecurityDescriptorW, [wintypes.LPCWSTR, D, ctypes.POINTER(P),
                                                                     ctypes.POINTER(wintypes.ULONG)], B),
            (a.GetSecurityDescriptorSacl, [P, ctypes.POINTER(B), ctypes.POINTER(P), ctypes.POINTER(B)], B),
            (a.SetNamedSecurityInfoW, [wintypes.LPWSTR, ctypes.c_int, D, P, P, P, P], D)):
        fn.argtypes, fn.restype = args, res
    return k, a


def _check(ok, what: str):
    if not ok:
        code = ctypes.get_last_error()
        raise OSError(f"{what} fehlgeschlagen (Windows-Fehler {code})")
    return ok


def create_job(memory_bytes: int, cpu_seconds: float, active_processes: int = 1) -> int:
    """Job mit Grenzen; zurück kommt der Handle. Schließen (close) beendet alle Prozesse im Job."""
    k, _ = _libs()
    job = _check(k.CreateJobObjectW(None, None), "CreateJobObject")
    try:
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        basic = info.BasicLimitInformation
        basic.LimitFlags = (JOB_OBJECT_LIMIT_PROCESS_TIME | JOB_OBJECT_LIMIT_ACTIVE_PROCESS
                            | JOB_OBJECT_LIMIT_PROCESS_MEMORY | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
                            | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)
        basic.PerProcessUserTimeLimit = int(cpu_seconds * 10_000_000)       # Einheit 100 ns
        basic.ActiveProcessLimit = int(active_processes)
        info.ProcessMemoryLimit = int(memory_bytes)
        _check(k.SetInformationJobObject(job, _EXTENDED_LIMIT_INFORMATION, ctypes.byref(info),
                                         ctypes.sizeof(info)), "SetInformationJobObject")
        ui = JOBOBJECT_BASIC_UI_RESTRICTIONS(UI_LIMITS)
        _check(k.SetInformationJobObject(job, _BASIC_UI_RESTRICTIONS, ctypes.byref(ui), ctypes.sizeof(ui)),
               "SetInformationJobObject(UI)")
    except BaseException:
        k.CloseHandle(job)
        raise
    return job


def query_limits(job: int) -> dict:
    k, _ = _libs()
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    _check(k.QueryInformationJobObject(job, _EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info),
                                       None), "QueryInformationJobObject")
    ui = JOBOBJECT_BASIC_UI_RESTRICTIONS()
    _check(k.QueryInformationJobObject(job, _BASIC_UI_RESTRICTIONS, ctypes.byref(ui), ctypes.sizeof(ui), None),
           "QueryInformationJobObject(UI)")
    basic = info.BasicLimitInformation
    return {"flags": basic.LimitFlags, "cpu_100ns": basic.PerProcessUserTimeLimit,
            "active_processes": basic.ActiveProcessLimit, "memory_bytes": info.ProcessMemoryLimit,
            "peak_memory_bytes": info.PeakProcessMemoryUsed, "ui": ui.UIRestrictionsClass}


def assign(job: int, pid: int) -> None:
    k, _ = _libs()
    process = _check(k.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid), "OpenProcess")
    try:
        _check(k.AssignProcessToJobObject(job, process), "AssignProcessToJobObject")
    finally:
        k.CloseHandle(process)


def close(job: int) -> None:
    """Beendet alle Prozesse im Job (TerminateJobObject, dazu Kill-on-close) und gibt den Handle frei."""
    k, _ = _libs()
    k.TerminateJobObject(job, 1)
    k.CloseHandle(job)


def integrity_rid(pid: int) -> int:
    """Integritätsstufe des Prozesses `pid` (0x1000 Low, 0x2000 Medium, 0x3000 High)."""
    k, a = _libs()
    process = _check(k.OpenProcess(_PROCESS_QUERY_LIMITED, False, pid), "OpenProcess")
    token = wintypes.HANDLE()
    try:
        _check(a.OpenProcessToken(process, _TOKEN_QUERY, ctypes.byref(token)), "OpenProcessToken")
        buffer = ctypes.create_string_buffer(128)
        size = wintypes.DWORD()
        _check(a.GetTokenInformation(token, _TOKEN_INTEGRITY_LEVEL, buffer, len(buffer), ctypes.byref(size)),
               "GetTokenInformation")
        sid = SID_AND_ATTRIBUTES.from_buffer(buffer).Sid
        count = a.GetSidSubAuthorityCount(sid)[0]
        return int(a.GetSidSubAuthority(sid, count - 1)[0])
    finally:
        if token:
            k.CloseHandle(token)
        k.CloseHandle(process)


def set_label(path, sddl: str) -> None:
    """Mandatory Label setzen, z. B. "S:(ML;OICI;NW;;;LW)" (Low, erben) — nur für eigene Ordner und Test-Köder."""
    k, a = _libs()
    descriptor = wintypes.LPVOID()
    _check(a.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor), None),
           "ConvertStringSecurityDescriptor")
    try:
        present, defaulted, sacl = wintypes.BOOL(), wintypes.BOOL(), wintypes.LPVOID()
        _check(a.GetSecurityDescriptorSacl(descriptor, ctypes.byref(present), ctypes.byref(sacl),
                                           ctypes.byref(defaulted)), "GetSecurityDescriptorSacl")
        if not present:
            raise OSError("Label ohne SACL")
        error = a.SetNamedSecurityInfoW(str(path), _SE_FILE_OBJECT, _LABEL_SECURITY_INFORMATION,
                                        None, None, None, sacl)
        if error:
            raise OSError(f"SetNamedSecurityInfo fehlgeschlagen (Windows-Fehler {error})")
    finally:
        k.LocalFree(descriptor)


LOW_DIR_LABEL = "S:(ML;OICI;NW;;;LW)"        # Low darf hier schreiben, Unterordner erben
NO_READ_UP_FILE_LABEL = "S:(ML;;NWNR;;;ME)"   # unter Medium weder lesen noch schreiben
NO_READ_UP_DIR_LABEL = "S:(ML;OICI;NWNR;;;ME)"   # dasselbe für einen Ordner, Dateien darin erben es
NO_LABEL = "S:"                               # Label entfernen: wieder Windows-Standard


def protect_folder(path) -> None:
    """No-Read-Up für einen Ordner mit Geheimnissen (Schritt 9b): Low liest darin nichts, auch keine Datei, die
    später im selben Ordner angelegt oder per os.replace ersetzt wird (so schreibt Trinity Token und Schlüssel).
    Nur für Trinitys eigene Ordner einer Installation und für Test-Köder, nie für Dateien des Nutzers."""
    set_label(path, NO_READ_UP_DIR_LABEL)


def unprotect_folder(path) -> None:
    """Rückweg zu protect_folder: das Label des Ordners und das geerbte seiner Dateien entfallen."""
    set_label(path, NO_LABEL)
