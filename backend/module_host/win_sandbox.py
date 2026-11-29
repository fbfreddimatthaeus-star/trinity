"""Windows-Bausteine des Extension Hosts (Marketplace Schritt 7, ADR 0007) — PROTOTYP, nur ctypes, nur Windows.

- Job Object: Speicher je Prozess, CPU-Zeit, höchstens N Prozesse (keine Kindprozesse), Kill-on-close, keine
  Fehlerdialoge, UI-Sperren (Zwischenablage, Desktop, Systemeinstellungen, Abmelden). Die Grenzen werden nach dem
  Setzen zurückgelesen — was nicht gesetzt ist, gilt nicht.
- Integritätsstufe eines Prozesses lesen (der Host prüft, dass das Modul wirklich auf Low läuft).
- Mandatory Label auf einen Ordner setzen: Low für den eigenen Datenordner des Moduls, „No-Read-Up“ für Köder in Tests.
- Restricted Token (Schritt 9c): der Modulprozess startet mit einer eingeschränkten Kopie des eigenen Tokens.
  Administratoren sind darin nur noch zum Verweigern da (deny-only), alle Privilegien außer Traverse sind entfernt,
  die Stufe ist von Anfang an Low. Er startet angehalten, kommt in den Job und läuft erst dann los.

Jeder Rückgabewert wird geprüft; ein Fehler wird zu OSError mit dem Windows-Fehlercode.
"""
from __future__ import annotations

import ctypes
import msvcrt
import os
import subprocess
import sys
import threading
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
_TOKEN_GROUPS = 2
_SE_GROUP_ENABLED, _SE_GROUP_USE_FOR_DENY_ONLY, _SE_GROUP_INTEGRITY = 0x4, 0x10, 0x20
_DISABLE_MAX_PRIVILEGE = 0x1
_TOKEN_ASSIGN_PRIMARY, _TOKEN_DUPLICATE, _TOKEN_ADJUST_DEFAULT = 0x1, 0x2, 0x80
_CREATE_SUSPENDED, _CREATE_UNICODE_ENVIRONMENT = 0x4, 0x400
_EXTENDED_STARTUPINFO_PRESENT, _CREATE_NO_WINDOW = 0x80000, 0x08000000
_STARTF_USESTDHANDLES, _PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x100, 0x20002
_WAIT_TIMEOUT, _INFINITE = 0x102, 0xFFFFFFFF
ADMINISTRATORS_SID = "S-1-5-32-544"
LOCAL_ADMIN_ACCOUNT_SID = "S-1-5-114"        # „Lokales Konto und Mitglied der Gruppe Administratoren“
LOW_SID = "S-1-16-4096"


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


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR)] + [(n, wintypes.DWORD) for n in (
                    "dwX", "dwY", "dwXSize", "dwYSize", "dwXCountChars", "dwYCountChars", "dwFillAttribute",
                    "dwFlags")] + [("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                                  ("lpReserved2", wintypes.LPVOID), ("hStdInput", wintypes.HANDLE),
                                  ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", wintypes.LPVOID)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE), ("dwProcessId", wintypes.DWORD),
                ("dwThreadId", wintypes.DWORD)]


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
            (a.SetNamedSecurityInfoW, [wintypes.LPWSTR, ctypes.c_int, D, P, P, P, P], D),
            (k.GetCurrentProcess, [], H),
            (k.TerminateProcess, [H, wintypes.UINT], B),
            (k.WaitForSingleObject, [H, D], D),
            (k.GetExitCodeProcess, [H, ctypes.POINTER(D)], B),
            (k.ResumeThread, [H], D),
            (k.InitializeProcThreadAttributeList, [P, D, D, ctypes.POINTER(ctypes.c_size_t)], B),
            (k.UpdateProcThreadAttribute, [P, D, ctypes.c_size_t, P, ctypes.c_size_t, P, P], B),
            (k.DeleteProcThreadAttributeList, [P], None),
            (a.ConvertStringSidToSidW, [wintypes.LPCWSTR, ctypes.POINTER(P)], B),
            (a.GetLengthSid, [P], D),
            (a.EqualSid, [P, P], B),
            (a.SetTokenInformation, [H, ctypes.c_int, P, D], B),
            (a.CreateRestrictedToken, [H, D, D, P, D, P, D, P, ctypes.POINTER(H)], B),
            (a.CreateProcessAsUserW, [H, wintypes.LPCWSTR, wintypes.LPWSTR, P, P, B, D, P, wintypes.LPCWSTR, P,
                                      ctypes.POINTER(PROCESS_INFORMATION)], B)):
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


def _sid(a, text: str):
    sid = wintypes.LPVOID()
    _check(a.ConvertStringSidToSidW(text, ctypes.byref(sid)), "ConvertStringSidToSid")
    return sid


class RestrictedProcess:
    """Wie subprocess.Popen, so weit der Host es braucht: pid, stdin, stdout, poll(), kill(), wait()."""

    def __init__(self, handle, pid: int, stdin, stdout):
        self._handle, self.pid, self.stdin, self.stdout = handle, pid, stdin, stdout
        self.returncode = None
        self._lock = threading.Lock()          # stop() ruft poll/kill aus einem anderen Thread

    def poll(self):
        with self._lock:
            if self.returncode is None and self._handle:
                k, _ = _libs()
                if k.WaitForSingleObject(self._handle, 0) != _WAIT_TIMEOUT:
                    code = wintypes.DWORD()
                    k.GetExitCodeProcess(self._handle, ctypes.byref(code))
                    self.returncode = int(code.value)
        return self.returncode

    def kill(self) -> None:
        with self._lock:
            if self._handle and self.returncode is None:
                _libs()[0].TerminateProcess(self._handle, 1)

    def wait(self, timeout: float | None = None):
        handle = self._handle                  # schließen darf nur der Thread, der auch wartet (close)
        if handle and self.returncode is None:
            ms = _INFINITE if timeout is None else int(timeout * 1000)
            if _libs()[0].WaitForSingleObject(handle, ms) == _WAIT_TIMEOUT:
                raise subprocess.TimeoutExpired("module", timeout)
        return self.poll()

    def close(self) -> None:
        with self._lock:
            if self._handle:
                _libs()[0].CloseHandle(self._handle)
                self._handle = None


def spawn_restricted(argv: list[str], cwd, env: dict, job: int) -> RestrictedProcess:
    """Startet argv mit Restricted Token auf Low, angehalten; erst im Job läuft er los. stdin/stdout sind Pipes,
    stderr geht ins Leere. Vererbt wird nur, was in der Handle-Liste steht. Ohne Erfolg: OSError, kein Prozess."""
    k, a = _libs()
    own, token = wintypes.HANDLE(), wintypes.HANDLE()
    sids = [_sid(a, ADMINISTRATORS_SID), _sid(a, LOCAL_ADMIN_ACCOUNT_SID), _sid(a, LOW_SID)]
    fds: list[int] = []
    pi = PROCESS_INFORMATION()
    attrs = None
    try:
        _check(a.OpenProcessToken(k.GetCurrentProcess(), _TOKEN_ASSIGN_PRIMARY | _TOKEN_DUPLICATE | _TOKEN_QUERY
                                  | _TOKEN_ADJUST_DEFAULT, ctypes.byref(own)), "OpenProcessToken")
        disable = (SID_AND_ATTRIBUTES * 2)(SID_AND_ATTRIBUTES(sids[0], 0), SID_AND_ATTRIBUTES(sids[1], 0))
        _check(a.CreateRestrictedToken(own, _DISABLE_MAX_PRIVILEGE, 2, disable, 0, None, 0, None,
                                       ctypes.byref(token)), "CreateRestrictedToken")
        label = SID_AND_ATTRIBUTES(sids[2], _SE_GROUP_INTEGRITY)
        _check(a.SetTokenInformation(token, _TOKEN_INTEGRITY_LEVEL, ctypes.byref(label),
                                     ctypes.sizeof(label) + a.GetLengthSid(sids[2])), "SetTokenInformation")
        in_r, in_w = os.pipe()
        fds += [in_r, in_w]
        out_r, out_w = os.pipe()
        fds += [out_r, out_w]
        null = os.open(os.devnull, os.O_WRONLY)
        fds.append(null)
        child = [msvcrt.get_osfhandle(fd) for fd in (in_r, out_w, null)]
        for handle in child:
            os.set_handle_inheritable(handle, True)
        size = ctypes.c_size_t()
        k.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(size.value)
        _check(k.InitializeProcThreadAttributeList(buffer, 1, 0, ctypes.byref(size)),
               "InitializeProcThreadAttributeList")
        attrs = buffer
        handles = (wintypes.HANDLE * 3)(*child)
        _check(k.UpdateProcThreadAttribute(attrs, 0, _PROC_THREAD_ATTRIBUTE_HANDLE_LIST, handles,
                                           ctypes.sizeof(handles), None, None), "UpdateProcThreadAttribute")
        si = STARTUPINFOEXW()
        si.StartupInfo.cb = ctypes.sizeof(si)
        si.StartupInfo.dwFlags = _STARTF_USESTDHANDLES
        si.StartupInfo.hStdInput, si.StartupInfo.hStdOutput, si.StartupInfo.hStdError = child
        si.lpAttributeList = ctypes.cast(attrs, wintypes.LPVOID)
        block = ctypes.create_unicode_buffer("".join(f"{key}={value}\0" for key, value in
                                                     sorted(env.items(), key=lambda kv: kv[0].upper())) + "\0")
        command = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
        _check(a.CreateProcessAsUserW(token, argv[0], command, None, None, True,
                                      _CREATE_SUSPENDED | _CREATE_UNICODE_ENVIRONMENT | _EXTENDED_STARTUPINFO_PRESENT
                                      | _CREATE_NO_WINDOW, block, str(cwd), ctypes.byref(si), ctypes.byref(pi)),
               "CreateProcessAsUser")
        try:
            _check(k.AssignProcessToJobObject(job, pi.hProcess), "AssignProcessToJobObject")
            if k.ResumeThread(pi.hThread) == 0xFFFFFFFF:
                _check(False, "ResumeThread")
        except BaseException:
            k.TerminateProcess(pi.hProcess, 1)
            k.CloseHandle(pi.hProcess)
            raise
        finally:
            k.CloseHandle(pi.hThread)
        for fd in (in_r, out_w, null):
            os.close(fd)
            fds.remove(fd)
        process = RestrictedProcess(pi.hProcess, int(pi.dwProcessId), open(in_w, "wb"), open(out_r, "rb"))
        fds.clear()
        return process
    finally:
        if attrs is not None:
            k.DeleteProcThreadAttributeList(attrs)
        for fd in fds:
            os.close(fd)
        for handle in (token, own):
            if handle:
                k.CloseHandle(handle)
        for sid in sids:
            k.LocalFree(sid)


def deny_only(pid: int, sid_text: str) -> bool:
    """True, wenn die Gruppe im Token des Prozesses fehlt oder nur zum Verweigern dient (nicht aktiv)."""
    k, a = _libs()
    process = _check(k.OpenProcess(_PROCESS_QUERY_LIMITED, False, pid), "OpenProcess")
    token = wintypes.HANDLE()
    wanted = _sid(a, sid_text)
    try:
        _check(a.OpenProcessToken(process, _TOKEN_QUERY, ctypes.byref(token)), "OpenProcessToken")
        size = wintypes.DWORD()
        a.GetTokenInformation(token, _TOKEN_GROUPS, None, 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(size.value)
        _check(a.GetTokenInformation(token, _TOKEN_GROUPS, buffer, size, ctypes.byref(size)), "GetTokenInformation")
        count = wintypes.DWORD.from_buffer(buffer).value
        offset = ctypes.sizeof(ctypes.c_void_p)              # GroupCount, dann ausgerichtet die Gruppen
        groups = (SID_AND_ATTRIBUTES * count).from_buffer(buffer, offset)
        for group in groups:
            if a.EqualSid(group.Sid, wanted):
                return bool(group.Attributes & _SE_GROUP_USE_FOR_DENY_ONLY) and not (
                    group.Attributes & _SE_GROUP_ENABLED)
        return True
    finally:
        k.LocalFree(wanted)
        if token:
            k.CloseHandle(token)
        k.CloseHandle(process)
