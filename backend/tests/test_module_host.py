"""Extension Host und Windows-Isolation (Marketplace Schritt 7, ADR 0007) — Belege des PoC. Jede Sperre hat eine
Gegenprobe ohne die Sperre. Nur Wegwerf-Ordner in tmp und wertlose Köder; keine echten Dateien, keine
Systemeinstellungen, kein Firewall-Eingriff."""
from __future__ import annotations

import ctypes
import os
import socket
import subprocess
import sys
import textwrap
import threading
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Extension Host läuft nur unter Windows")

from backend.module_host import win_sandbox as ws  # noqa: E402
from backend.module_host.host import ModuleHost  # noqa: E402
from backend.services import tool_broker as tb  # noqa: E402

MOD = "acme.lab.probe"


def run(tmp_path, body, name="mod", **kw):
    folder = tmp_path / name
    folder.mkdir(exist_ok=True)
    entry = folder / "main.py"
    entry.write_text(textwrap.dedent(body), encoding="utf-8")
    return ModuleHost(MOD, entry, tmp_path / f"data-{name}", **kw).run()


def test_a_module_runs_in_a_job_with_limits_read_back(tmp_path):
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(ws.JOBOBJECT_EXTENDED_LIMIT_INFORMATION) == 144
    result = run(tmp_path, "def run(api):\n    return 1 + 1\n")
    assert (result["ok"], result["result"], result["vertrauen"]) == (True, 2, "untrusted")
    limits = result["limits"]
    for flag in (ws.JOB_OBJECT_LIMIT_PROCESS_TIME, ws.JOB_OBJECT_LIMIT_ACTIVE_PROCESS,
                 ws.JOB_OBJECT_LIMIT_PROCESS_MEMORY, ws.JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION,
                 ws.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE):
        assert limits["flags"] & flag
    assert (limits["memory_bytes"], limits["active_processes"], limits["cpu_100ns"], limits["ui"]) == (
        128 * 1024 * 1024, 1, 10 * 10_000_000, ws.UI_LIMITS)


def test_the_module_runs_at_low_integrity_without_privileges(tmp_path):
    low = run(tmp_path, "def run(api):\n    return 'ok'\n", name="low")
    assert (low["ok"], low["rid"], low["privileges"]) == (True, ws.LOW_RID, 1)
    plain = run(tmp_path, "def run(api):\n    return 'ok'\n", name="plain", low_integrity=False)   # Gegenprobe
    assert low["admin_deny_only"] is True                       # Restricted Token (Schritt 9c)
    assert plain["rid"] == ws.integrity_rid(os.getpid()) and plain["privileges"] > 1


SPAWN = """
import subprocess, sys
def run(api):
    try:
        subprocess.Popen([sys.executable, "-I", "-c", "pass"]).wait()
        return "gestartet"
    except OSError as exc:
        return exc.winerror
"""


def test_starting_a_process_is_blocked(tmp_path):
    assert run(tmp_path, SPAWN, name="eins")["result"] == 1816              # ERROR_NOT_ENOUGH_QUOTA
    assert run(tmp_path, SPAWN, name="zwei", active_processes=2)["result"] == "gestartet"   # Gegenprobe


ALLOC = """
def run(api):
    try:
        bytearray(200 * 1024 * 1024)
        return "ok"
    except MemoryError:
        return "MemoryError"
"""


def test_memory_is_capped(tmp_path):
    assert run(tmp_path, ALLOC, name="klein")["result"] == "MemoryError"
    assert run(tmp_path, ALLOC, name="gross", memory_mb=512)["result"] == "ok"   # Gegenprobe


def test_cpu_time_is_capped(tmp_path):
    busy = "def run(api):\n    while True:\n        pass\n"
    start = time.monotonic()
    capped = run(tmp_path, busy, name="eins", cpu_seconds=1, run_timeout=30)
    assert (capped["ok"], capped["error"]) == (False, "Modulprozess beendet")
    assert time.monotonic() - start < 15 and capped["exit_code"] == 0xC0000044      # STATUS_QUOTA_EXCEEDED
    free = run(tmp_path, busy, name="zwei", cpu_seconds=60, run_timeout=3)      # Gegenprobe: nur die Wanduhr stoppt
    assert free["error"] == "Zeitlimit überschritten"


def test_closing_the_job_kills_its_processes():
    job = ws.create_job(64 * 1024 * 1024, 10)
    proc = subprocess.Popen([getattr(sys, "_base_executable", sys.executable), "-I", "-c",
                             "import time; time.sleep(60)"], creationflags=0x08000000)
    try:
        ws.assign(job, proc.pid)
        assert proc.poll() is None
        kernel32, _ = ws._libs()
        assert kernel32.CloseHandle(job)          # nur schließen, kein TerminateJobObject
        assert proc.wait(timeout=5) is not None
    finally:
        if proc.poll() is None:
            proc.kill()


def test_a_hanging_module_is_stopped(tmp_path):
    result = run(tmp_path, "import time\ndef run(api):\n    time.sleep(60)\n", run_timeout=2)
    assert (result["ok"], result["error"]) == (False, "Zeitlimit überschritten") and result["exit_code"] is not None


@pytest.mark.parametrize("payload, error", [
    ('b"x" * 70000 + b"\\n"', "Protokollverletzung: Zeile zu lang"),
    ('b"kein json\\n"', "Protokollverletzung: keine JSON-Zeile"),
    ('b"[1, 2]\\n"', "Protokollverletzung: keine Nachricht"),
    ('b"[" * 60000 + b"\\n"', "Protokollverletzung: keine JSON-Zeile"),          # RecursionError im Parser
    ('b\'{"t": "hallo"}\\n\'', "Protokollverletzung: unbekannte Nachricht"),
])
def test_a_broken_protocol_stops_the_module(tmp_path, payload, error):
    body = f"import os, time\ndef run(api):\n    os.write(1, {payload})\n    time.sleep(30)\n"
    result = run(tmp_path, body)
    assert (result["ok"], result["error"]) == (False, error) and result["exit_code"] is not None


def _broker(scope):
    grant = [{"name": "fs.read", "text": "", "scope": str(scope)}]
    return tb.ToolBroker({"file_access": {"folders": [{"path": str(scope)}]}},
                         lambda mid: grant if mid == MOD else None)


def test_tools_go_through_the_broker(tmp_path):
    scope = tmp_path / "scope"
    scope.mkdir()
    (scope / "notiz.txt").write_text("Hallo aus dem Scope", encoding="utf-8")
    (tmp_path / "draussen.txt").write_text("KÖDER", encoding="utf-8")
    body = f"""
def run(api):
    return [api.call("fs.read_text", {{"path": {str(scope / "notiz.txt")!r}}}),
            api.call("net.fetch", {{"url": "https://example.invalid"}}),
            api.call("fs.read_text", {{"path": {str(tmp_path / "draussen.txt")!r}}})]
"""
    result = run(tmp_path, body, broker=_broker(scope))
    inside, network, outside = result["result"]
    assert inside["ok"] and inside["data"]["text"] == "Hallo aus dem Scope" and result["calls"] == 3
    assert (network["rule"], outside["rule"]) == ("broker.no_network", "broker.out_of_scope")
    lone = run(tmp_path, body, name="ohne")                          # ohne Broker gibt es kein Werkzeug
    assert {r["rule"] for r in lone["result"]} == {"host.no_broker"}


def test_too_many_tool_calls_stop_the_module(tmp_path):
    body = "def run(api):\n    for _ in range(10):\n        api.call('notify.user', {'text': 'x'})\n    return 'fertig'\n"
    assert run(tmp_path, body, max_calls=3)["error"] == "zu viele Werkzeugaufrufe"
    assert run(tmp_path, body, name="genug", max_calls=10)["result"] == "fertig"   # Gegenprobe


def test_low_integrity_cannot_write_outside_its_own_folder(tmp_path):
    (tmp_path / "fremd").mkdir()
    body = f"""
def run(api):
    out = {{}}
    for name, path in (("eigen", "tmp/x.txt"), ("fremd", {str(tmp_path / "fremd" / "x.txt")!r})):
        try:
            with open(path, "w") as handle:
                handle.write("x")
            out[name] = "ok"
        except OSError as exc:
            out[name] = exc.errno          # open() meldet Zugriff verweigert als errno 13 (EACCES), winerror bleibt leer
    return out
"""
    assert run(tmp_path, body, name="low")["result"] == {"eigen": "ok", "fremd": 13}
    assert run(tmp_path, body, name="plain", low_integrity=False)["result"] == {"eigen": "ok", "fremd": "ok"}


def test_a_no_read_up_label_hides_a_decoy_from_low(tmp_path):
    folder = tmp_path / "geheim"
    folder.mkdir()
    (folder / "ws_token").write_text("KÖDER", encoding="utf-8")
    (folder / "notiz.txt").write_text("normal", encoding="utf-8")
    ws.set_label(folder / "ws_token", ws.NO_READ_UP_FILE_LABEL)
    body = f"""
def run(api):
    out = {{}}
    for name in ("ws_token", "notiz.txt"):
        try:
            open({str(folder)!r} + "\\\\" + name, "rb").read()
            out[name] = "lesbar"
        except OSError as exc:
            out[name] = exc.errno          # 13 = EACCES
    return out
"""
    # Befund: Low liest gewöhnliche Nutzerdateien — Geheimnisse brauchen das Label (ADR 0007, Schritt 9).
    assert run(tmp_path, body, name="low")["result"] == {"ws_token": 13, "notiz.txt": "lesbar"}
    assert run(tmp_path, body, name="plain", low_integrity=False)["result"] == {"ws_token": "lesbar",
                                                                                "notiz.txt": "lesbar"}


def test_the_restricted_token_hides_an_administrators_only_file(tmp_path):
    """Schritt 9c: Administratoren sind im Modul nur deny-only. Eine Datei, die nur Administratoren lesen dürfen,
    bleibt dem Modul verschlossen; die Gegenprobe ohne Restricted Token liest sie."""
    folder = tmp_path / "admin"
    folder.mkdir()
    (folder / "admin_only.txt").write_text("KÖDER", encoding="utf-8")
    subprocess.run(["icacls", str(folder / "admin_only.txt"), "/inheritance:r", "/grant:r",
                    f"*{ws.ADMINISTRATORS_SID}:R"], check=True, capture_output=True)
    try:
        (folder / "admin_only.txt").read_bytes()
    except PermissionError:
        pytest.skip("Test braucht einen Prozess mit Administratorrechten")
    body = _reads(folder, ["admin_only.txt"])
    low = run(tmp_path, body, name="low")
    assert (low["ok"], low["result"], low["admin_deny_only"]) == (True, {"admin_only.txt": 13}, True)
    plain = run(tmp_path, body, name="plain", low_integrity=False)
    assert (plain["result"], plain["admin_deny_only"]) == ({"admin_only.txt": "lesbar"}, False)


def test_without_a_restricted_token_nothing_runs(tmp_path, monkeypatch):
    """Fail closed: lässt sich der Restricted Token nicht bauen, startet kein Modul (kein Rückfall auf Popen)."""
    def broken(*_a, **_k):
        raise OSError("CreateRestrictedToken fehlgeschlagen (Windows-Fehler 5)")
    monkeypatch.setattr(ws, "spawn_restricted", broken)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("Popen darf nicht laufen"))
    out = run(tmp_path, "def run(api):\n    return 'ok'\n")
    assert out["ok"] is False and out["error"].startswith("Isolation nicht verfügbar: CreateRestrictedToken")


def _reads(folder, names) -> str:
    return f"""
def run(api):
    out = {{}}
    for name in {tuple(names)!r}:
        try:
            open({str(folder)!r} + "\\\\" + name, "rb").read()
            out[name] = "lesbar"
        except OSError as exc:
            out[name] = exc.errno          # 13 = EACCES
    return out
"""


def test_a_protected_folder_hides_old_new_and_replaced_files_from_low_until_undone(tmp_path):
    folder = tmp_path / "config"
    folder.mkdir()
    (folder / "alt.txt").write_text("KÖDER alt", encoding="utf-8")
    ws.protect_folder(folder)
    (folder / "neu.txt").write_text("KÖDER neu", encoding="utf-8")
    (folder / "ws_token.tmp").write_text("KÖDER ersetzt", encoding="utf-8")
    os.replace(folder / "ws_token.tmp", folder / "ws_token")          # so schreibt main.write_ws_token
    names = ("alt.txt", "neu.txt", "ws_token")
    assert run(tmp_path, _reads(folder, names), name="zu")["result"] == dict.fromkeys(names, 13)
    assert (folder / "ws_token").read_text(encoding="utf-8") == "KÖDER ersetzt"     # Trinity (Medium) liest weiter
    ws.unprotect_folder(folder)
    assert run(tmp_path, _reads(folder, names), name="auf")["result"] == dict.fromkeys(names, "lesbar")


def test_the_network_is_not_blocked_yet(tmp_path):
    """Befund, kein Schutz: im PoC erreicht ein Modul das Netz (hier nur 127.0.0.1). Darum bleibt net.fetch im Broker
    gesperrt (ADR 0007). Kippt dieser Test, ist eine Netzsperre wirksam — dann ADR 0007 nachziehen."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        server.settimeout(5)
        port = server.getsockname()[1]
        body = (f"import socket\ndef run(api):\n    with socket.create_connection(('127.0.0.1', {port}), timeout=5) "
                "as s:\n        s.sendall(b'hallo')\n    return 'verbunden'\n")
        assert run(tmp_path, body)["result"] == "verbunden"
        connection, _ = server.accept()
        with connection:
            assert connection.recv(16) == b"hallo"


def test_a_foreign_module_data_folder_is_still_reachable_at_os_level(tmp_path):
    """Befund, kein Schutz (Schritt 9c): alle Module laufen mit demselben Benutzer und auf Low, jeder Datenordner trägt
    das Low-Label. Ein Modul erreicht den Datenordner eines anderen darum direkt; nur der Broker verweigert ihn
    (`test_module_data_is_never_opened`). Darum nur ein Modul zugleich und nur Kanal Internal (ADR 0007). Kippt dieser
    Test, trennt das System die Module selbst (z. B. AppContainer je Modul) — dann ADR 0007 nachziehen."""
    first = run(tmp_path, "def run(api):\n    open('notiz.txt', 'w').write('A')\n    return 'ok'\n", name="a")
    assert first["ok"] is True, first
    note, planted = tmp_path / "data-a" / "notiz.txt", tmp_path / "data-a" / "fremd.txt"
    body = (f"def run(api):\n    text = open({str(note)!r}).read()\n"
            f"    open({str(planted)!r}, 'w').write('B')\n    return text\n")
    assert run(tmp_path, body, name="b")["result"] == "A" and planted.read_text() == "B"


def test_without_windows_isolation_nothing_runs(tmp_path, monkeypatch):
    def unavailable(*_a, **_k):
        raise OSError("CreateJobObject fehlgeschlagen (Windows-Fehler 5)")
    monkeypatch.setattr(ws, "create_job", unavailable)
    marker = tmp_path / "gelaufen.txt"
    result = run(tmp_path, f"def run(api):\n    open({str(marker)!r}, 'w').close()\n")
    assert not result["ok"] and result["error"].startswith("Isolation nicht verfügbar") and not marker.exists()


# --- Schritt 9a: Not-Aus, Datenordner, Lese-Bereiche als Hinweis -----------------------------------------------------

def host_for(tmp_path, body, data=None, name="mod", **kw):
    folder = tmp_path / name
    folder.mkdir(exist_ok=True)
    entry = folder / "main.py"
    entry.write_text(textwrap.dedent(body), encoding="utf-8")
    return ModuleHost(MOD, entry, data if data is not None else tmp_path / f"data-{name}", **kw)


SLEEPER = """
import time
def run(api):
    with open("gestartet", "w") as handle:
        handle.write("x")
    time.sleep(60)
"""


def test_stop_ends_a_running_module_at_once(tmp_path):
    host = host_for(tmp_path, SLEEPER, run_timeout=50)
    out = {}
    worker = threading.Thread(target=lambda: out.update(host.run()), daemon=True)
    worker.start()
    deadline = time.monotonic() + 30
    while not (tmp_path / "data-mod" / "gestartet").exists():
        assert worker.is_alive() and time.monotonic() < deadline, out
        time.sleep(0.05)
    stopped = time.monotonic()
    host.stop()
    worker.join(10)
    assert not worker.is_alive() and time.monotonic() - stopped < 5
    assert (out["ok"], out["error"]) == (False, "gestoppt (Not-Aus)") and out["exit_code"] is not None


def test_after_stop_no_module_starts(tmp_path):
    host = host_for(tmp_path, "def run(api):\n    return 1\n")
    host.stop()
    result = host.run()
    assert (result["ok"], result["error"]) == (False, "gestoppt (Not-Aus)")
    assert not (tmp_path / "data-mod").exists()                             # nichts angelegt, nichts gestartet


def test_the_module_sees_its_read_scopes_as_a_hint(tmp_path):
    scope = tmp_path / "scope"
    scope.mkdir()
    body = "def run(api):\n    return api.scopes\n"
    assert run(tmp_path, body, broker=_broker(scope))["result"] == [str(scope.resolve())]
    assert run(tmp_path, body, name="ohne")["result"] == []


def test_the_data_folder_never_overlaps_package_or_module_folders(tmp_path, monkeypatch):
    from backend.services import extensions
    modules = tmp_path / "extensions"
    monkeypatch.setattr(extensions, "EXTENSIONS_DIR", modules)
    body = "def run(api):\n    return 1\n"
    for data, where in ((tmp_path / "mod" / "daten", "Paketordner"), (tmp_path / "mod", "Paketordner"),
                        (tmp_path, "Paketordner"), (modules / "acme.lab.probe", "Modulordner")):
        result = host_for(tmp_path, body, data=data).run()
        assert result["ok"] is False and result["error"] == f"Datenordner überschneidet den {where}", result
    assert not (tmp_path / "mod" / "daten").exists() and not modules.exists()
    assert host_for(tmp_path, body).run()["result"] == 1                    # Gegenprobe: eigener Ordner daneben
