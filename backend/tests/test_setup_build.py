"""Setup-Installation (tools/make_setup.py, backend/launcher.py, tools/setup/trinity.iss), Nutzer-Auftrag 2026-11-11.

Kein Test baut wirklich ein Setup oder startet Trinity: Prozesse und Dateien sind nachgebildet bzw. liegen in tmp_path.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from backend import launcher
from tools import make_setup

ROOT = Path(__file__).resolve().parents[2]


def _app(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.example.json").write_text('{"websocket": {"port": 8799}}', encoding="utf-8")
    return tmp_path


def test_launcher_env_uses_only_the_bundled_python_and_models(tmp_path):
    (tmp_path / ".hf_cache").mkdir()
    env = launcher.bundled_env(tmp_path, {"PYTHONHOME": "C:/fremd", "PYTHONPATH": "C:/fremd", "PATH": "x"})
    assert "PYTHONHOME" not in env and "PYTHONPATH" not in env
    assert env["PYTHONNOUSERSITE"] == "1" and env["PATH"] == "x"
    assert env["HF_HOME"] == str(tmp_path / ".hf_cache")
    assert "PLAYWRIGHT_BROWSERS_PATH" not in env            # Ordner fehlt: Playwright-Standard bleibt


def test_launcher_creates_settings_once_and_reads_the_port(tmp_path):
    app = _app(tmp_path)
    launcher.ensure_settings(app)
    assert (app / "config" / "settings.json").read_text(encoding="utf-8") == '{"websocket": {"port": 8799}}'
    assert (app / "logs").is_dir()
    (app / "config" / "settings.json").write_text('{"websocket": {"port": 8800}}', encoding="utf-8")
    launcher.ensure_settings(app)                            # nie überschreiben
    assert launcher.websocket_port(app) == 8800
    (app / "config" / "settings.json").write_text("kaputt", encoding="utf-8")
    assert launcher.websocket_port(app) == 8765


class _Proc:
    pid = 4242

    def poll(self):
        return None

    def wait(self, timeout=None):
        return 0


def _no_connection(root):
    raise OSError("kein Backend")


@pytest.mark.parametrize("gentle", [True, False])
def test_launcher_stops_the_backend_gently_and_only_then_by_force(tmp_path, monkeypatch, gentle):
    asked, runs = [], []
    monkeypatch.setattr(launcher, "request_shutdown", (lambda root: asked.append(root)) if gentle else _no_connection)
    monkeypatch.setattr(launcher.subprocess, "run", lambda args, **kw: runs.append(args))
    launcher.stop_backend(_Proc(), tmp_path)
    assert (asked, runs) == (([tmp_path], []) if gentle else ([], [["taskkill", "/PID", "4242", "/T", "/F"]]))


@pytest.mark.parametrize("running", [False, True])
def test_launcher_starts_hidden_backend_only_when_none_runs_and_stops_only_its_own(tmp_path, monkeypatch, running):
    app = _app(tmp_path)
    monkeypatch.setattr(launcher, "ROOT", app)
    monkeypatch.setattr(launcher, "request_shutdown", _no_connection)   # nie ein echtes Trinity auf diesem PC bitten
    monkeypatch.setattr(launcher, "backend_running", lambda port: running)
    popens, runs = [], []
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda args, **kw: popens.append((args, kw)) or _Proc())
    monkeypatch.setattr(launcher.subprocess, "run", lambda args, **kw: runs.append(args))
    assert launcher.main() == 0
    electron = [r for r in runs if str(r[0]).endswith("electron.exe")]
    kills = [r for r in runs if r[0] == "taskkill"]
    assert len(electron) == 1 and electron[0][1] == "."
    if running:
        assert popens == [] and kills == []
    else:
        (args, kw), = popens
        assert args[1:] == ["-m", "backend.run_supervised"]
        assert kw["creationflags"] & launcher.CREATE_NO_WINDOW and kw["cwd"] == app
        assert kw["env"]["PYTHONNOUSERSITE"] == "1"
        assert kills == [["taskkill", "/PID", "4242", "/T", "/F"]]


def test_backend_bat_has_the_bundled_python_branch():
    text = (ROOT / "start-trinity-backend.bat").read_bytes().decode("ascii")
    assert "\r\n" in text
    assert 'if not exist "venv\\Scripts\\activate.bat" if exist "python\\python.exe" goto bundled' in text
    bundled = text.split(":bundled", 1)[1].split(":portable", 1)[0]
    assert 'set "PYTHONNOUSERSITE=1"' in bundled and "TRINITY_PORTABLE" not in bundled
    assert '"%~dp0python\\python.exe" -m backend.run_supervised' in bundled


def test_diagnose_bat_works_in_a_setup_install_without_venv():
    """BETA_TESTPLAN: Tester schicken bei Fehlern das Diagnose-Paket — auch nach der Setup-Datei (17.11.)."""
    text = (ROOT / "diagnose.bat").read_bytes().decode("ascii")
    assert "\r\n" in text
    assert 'if not exist "%PY%" set "PY=python\\python.exe"' in text
    assert '"%PY%" -m backend.services.diagnostics_service' in text
    assert "venv\\Scripts\\python.exe -m" not in text


def test_stage_is_never_inside_the_repo_and_never_a_foreign_folder(tmp_path):
    with pytest.raises(SystemExit):
        make_setup._fresh_stage(ROOT / "outputs" / "stage")
    foreign = tmp_path / "fremd"
    foreign.mkdir()
    (foreign / "wichtig.txt").write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit):
        make_setup._fresh_stage(foreign)
    assert (foreign / "wichtig.txt").exists()
    stage = make_setup._fresh_stage(tmp_path / "stage")
    (stage / "alt.txt").write_text("x", encoding="utf-8")
    make_setup._fresh_stage(stage)                           # eigener alter Bauordner: wird geleert
    assert not (stage / "alt.txt").exists() and (stage / make_setup.STAGE_MARK).exists()


def test_constraints_keep_only_plain_version_pins(tmp_path, monkeypatch):
    frozen = "requests==2.32.3\n-e git+https://x/y.git#egg=y\nfoo @ file:///C:/w.whl\ntorch==2.14.0+cpu\n"
    monkeypatch.setattr(make_setup.subprocess, "run",
                        lambda *a, **kw: subprocess.CompletedProcess(a, 0, stdout=frozen, stderr=""))
    pins = make_setup._constraints(tmp_path / "c.txt").read_text(encoding="utf-8").split()
    assert pins == ["requests==2.32.3", "torch==2.14.0+cpu"]


def test_setup_script_installs_per_user_and_never_deletes_the_vault():
    iss = (ROOT / "tools" / "setup" / "trinity.iss").read_text(encoding="utf-8")
    assert "PrivilegesRequired=lowest" in iss and "DefaultDirName={autopf}\\Trinity" in iss
    assert "DisableWelcomePage=no" in iss and "WelcomeLabel2=" in iss    # Ollama-Hinweis sichtbar
    assert 'Filename: "{app}\\python\\pythonw.exe"; Parameters: "-m backend.launcher"' in iss
    assert "keystore purge" in iss and "MB_DEFBUTTON2, IDNO" in iss    # stille Deinstallation behält alles
    assert "vault" not in iss.split("[Code]", 1)[1].lower().replace("(vault)", "")


def test_github_build_splits_the_same_setup_below_the_release_limit():
    iss = (ROOT / "tools" / "setup" / "trinity.iss").read_text(encoding="utf-8")
    assert iss.count("#ifdef Span") == 1
    block = iss.split("#ifdef Span", 1)[1].split("#endif", 1)[0]
    assert "DiskSpanning=yes" in block
    slice_size = int(block.split("DiskSliceSize=", 1)[1].split()[0])     # fest, "max" ist in Inno 6.7 über 2 GiB
    assert 262144 <= slice_size < 2 ** 31
    assert "DiskSpanning" not in iss.replace(block, "")                 # die normale Setup-Datei bleibt eine Datei
    src = (ROOT / "tools" / "make_setup.py").read_text(encoding="utf-8")
    assert '"/DSpan=1"' in src and '"--github"' in src and "out / 'github'" in src


def test_setup_puts_trinity_on_the_user_path_and_takes_it_back():
    iss = (ROOT / "tools" / "setup" / "trinity.iss").read_text(encoding="utf-8")
    assert 'ValueName: "Path"; ValueData: "{olddata};{app}"' in iss and "Tasks: addtopath" in iss
    assert "NeedsAddPath(ExpandConstant('{app}'))" in iss and "RemoveFromPath(AppDir);" in iss
    assert "ChangesEnvironment=yes" in iss
    cmd = (ROOT / "trinity.cmd").read_bytes().decode("ascii")
    assert "\r\n" in cmd and '-m backend.cli %*' in cmd and 'set "PYTHONPATH=%~dp0"' in cmd


def test_setup_offers_only_commercially_usable_optional_packages():
    """Nutzer-Entscheidung 2026-11-11: Seite für optionale Pakete, nur kommerziell nutzbare Lizenzen."""
    from backend.services import optional_packages

    iss = (ROOT / "tools" / "setup" / "trinity.iss").read_text(encoding="utf-8")
    assert set(optional_packages.GROUPS) == {"kokoro", "video"}                  # kein XTTS, keine Bild-Generierung
    for name in optional_packages.GROUPS:
        assert f'Name: "opt_{name}"' in iss and f"optional_packages install {name}" in iss
    assert iss.count("Flags: unchecked") >= 2                                    # nur auf Wunsch
    run = iss.split("[Run]", 1)[1]
    assert run.index("optional_packages") < run.index("pythonw.exe")             # vor „Trinity jetzt starten“


def test_xtts_is_marked_non_commercial_wherever_it_can_be_chosen():
    """1.0 Schritt 4: XTTS v2 (Coqui CPML) ist nicht im Setup, aber im Assistenten, im Panel und über
    install.bat /full wählbar; überall steht, dass die Lizenz nur nicht kommerzielle Nutzung erlaubt."""
    html = (ROOT / "electron" / "renderer" / "setup.html").read_text(encoding="utf-8")
    desc = html.split('id="xtts-desc">', 1)[1].split("</span>", 1)[0]
    assert "CPML" in desc and "nicht kommerziell" in desc
    assert "nicht kommerziell (CPML)" in (ROOT / "electron" / "renderer" / "panels.js").read_text(encoding="utf-8")
    assert "nicht kommerzielle Nutzung" in (ROOT / "install.bat").read_text(encoding="latin-1")


def test_uninstall_removes_the_loaded_git_but_keeps_the_local_history_unless_asked():
    code = (ROOT / "tools" / "setup" / "trinity.iss").read_text(encoding="utf-8").split("[Code]", 1)[1]
    assert r"DelTree(AppDir + '\git', True, True, True);" in code
    assert r"'\.git'" not in code                     # das lokale Repo bleibt wie die anderen Nutzerdaten
    # Git-Objekte sind schreibgeschützt: vor dem Löschen der Nutzerdaten den Schreibschutz entfernen
    delete_all = code.split("if DeleteData then\n    begin", 1)[1].split("end;", 1)[0]
    assert r"{sys}\attrib.exe" in delete_all and delete_all.index("attrib") < delete_all.index("DelTree(AppDir, True")


def test_backend_ends_itself_on_the_shutdown_message_and_number_format_is_fixed_only_when_unambiguous():
    from unittest.mock import MagicMock

    from backend import main
    from backend.tests.test_main_panels import ask, make_core

    core = make_core()
    core.request_shutdown = MagicMock()                      # der echte beendet den Prozess (os._exit)
    assert ask(core, {"type": "shutdown"}) == []
    core.request_shutdown.assert_called_once_with()

    def fix(text):
        return main._EN_THOUSANDS_RE.sub(lambda m: m.group(0).replace(",", "."), text)

    assert fix("Dort leben 1,234,567 Menschen.") == "Dort leben 1.234.567 Menschen."
    for unchanged in ("Eine Meile sind 1,609 Kilometer.", "Pi ist 3,141.", "Die Werte 1,2,3 und 12,345,67"):
        assert fix(unchanged) == unchanged


def test_setup_script_spares_the_uninstaller_and_warns_before_overwriting_own_changes():
    text = (ROOT / "tools" / "setup" / "trinity.iss").read_text(encoding="utf-8-sig")
    assert "-notlike ''unins*''" in text                       # der Deinstaller beendete sich selbst: Exit-Code -1
    assert "{param:DELETEDATA|0}" in text
    prepare = text.split("function PrepareToInstall", 1)[1].split("procedure CurUninstallStepChanged", 1)[0]
    assert "own_core_changes.txt" in prepare and prepare.index("own_core_changes.txt") < prepare.index("StopTrinity(")


def test_setup_prunes_old_program_files_only_after_copying_and_never_user_data(tmp_path):
    """Befund A (2026-11-22): nach der Rückkehr 21.11 → 17.11 blieben 34 Dateien nur aus 21.11 liegen. Aufgeräumt
    wird erst nach dem Kopieren ([Run], nicht [InstallDelete]): ein abgebrochenes Setup lässt die alte Version stehen."""
    from backend.services import setup_prune

    iss = (ROOT / "tools" / "setup" / "trinity.iss").read_text(encoding="utf-8")
    assert "[InstallDelete]" not in iss
    run = iss.split("[Run]", 1)[1].split("[Code]", 1)[0]
    assert run.index("-m backend.services.setup_prune") < run.index("optional_packages")
    assert "setup_prune.write_list(app)" in (ROOT / "tools" / "make_setup.py").read_text(encoding="utf-8")

    def put(rel, text="x"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")

    new = ["backend/main.py", "backend/services/a.py", "tools/setup/trinity.iss", "electron/main.js",
           "electron/renderer/index.html", "electron/test/a.test.js"]
    for rel in new:
        put(rel)
    setup_prune.write_list(tmp_path)                                            # so baut make_setup.py die Liste
    old = ["backend/services/policy_engine.py", "backend/services/model_catalog.json", "electron/old.js",
           "electron/renderer/panel-old.js", "tools/alt/x.py"]
    user = ["memory/update_pending.json", "config/settings.json", "logs/a.log", "extensions/e/manifest.json",
            ".git/HEAD", "electron/assets/voices/reference.wav", "python/python.exe", "VERSION",
            "backend/services/__pycache__/a.cpython-311.pyc", "electron/node_modules/x/index.js",
            "tools/beta_scenarios/challenge/results/2026-11-22_lauf/bericht.md"]   # Bericht aus dem Trainingslager
    for rel in old + user:
        put(rel)
    assert sorted(setup_prune.prune(tmp_path)) == sorted(old)
    assert all((tmp_path / rel).exists() for rel in new + user)
    assert not (tmp_path / "tools" / "alt").exists()                            # leer gewordener Ordner
    (tmp_path / setup_prune.LIST).write_text("backend/main.py\n", encoding="utf-8")   # kaputte Liste
    put("backend/neu.py")
    assert setup_prune.prune(tmp_path) == [] and (tmp_path / "backend" / "neu.py").exists()
    (tmp_path / setup_prune.LIST).unlink()                                      # Entwickler-Ordner: keine Liste
    assert setup_prune.prune(tmp_path) == []


def test_two_answers_never_speak_at_the_same_time():
    """2026-11-12 (Probe-Installation): zwei Sprachausgaben mit zwei Mikrofon-Wächtern zugleich = Absturz in PortAudio."""
    import threading
    import time
    from unittest.mock import MagicMock

    from backend.tests.test_main_panels import make_core

    core = make_core()
    core.text_only = False
    core._set_state = MagicMock()
    core.broadcast = MagicMock()
    core.stt = MagicMock()
    active, most = [], []

    def speak(text, interrupt_event=None):
        active.append(text)
        most.append(len(active))
        time.sleep(0.05)
        active.remove(text)
        return True

    core.tts = MagicMock(speak=speak)
    threads = [threading.Thread(target=type(core)._speak_with_interrupt, args=(core, f"Antwort {n}")) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert most and max(most) == 1 and core.stt.monitor_for_interrupt.call_count == 4


# ---- Schritt 21 (27.6): die alte latest.json wird zur previous.json ----
def test_a_new_build_keeps_the_old_manifest_as_previous_json(tmp_path):
    import json

    latest = tmp_path / "latest.json"
    assert make_setup.keep_previous(latest, "Trinity-Setup-2026-11-12.exe") is None       # erster Bau
    latest.write_text(json.dumps({"file": "Trinity-Setup-2026-11-11.exe", "build": "b1"}), encoding="utf-8")
    assert make_setup.keep_previous(latest, "Trinity-Setup-2026-11-11.exe") is None       # gleicher Tag: Datei weg
    assert not (tmp_path / "previous.json").exists()
    assert make_setup.keep_previous(latest, "Trinity-Setup-2026-11-12.exe") == tmp_path / "previous.json"
    assert json.loads((tmp_path / "previous.json").read_text(encoding="utf-8"))["build"] == "b1"
    beta = tmp_path / "latest-beta.json"
    beta.write_text(json.dumps({"file": "Trinity-Setup-2026-11-11-beta.exe"}), encoding="utf-8")
    assert make_setup.keep_previous(beta, "Trinity-Setup-2026-11-12-beta.exe") == tmp_path / "previous-beta.json"


# Security-Review 2026-11-21: die neue latest.json nennt ihren Vorgänger unter einer zweiten Signatur
def test_the_new_manifest_names_its_previous_build_under_a_second_signature(tmp_path, monkeypatch):
    import functools
    import json

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from backend.services import updater

    key = Ed25519PrivateKey.generate()
    (tmp_path / "k.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                       serialization.NoEncryption()))
    pub = tmp_path / "k.pub"
    pub.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    verify = updater.verify_signature
    monkeypatch.setattr(make_setup, "SIGNING_KEY", tmp_path / "k.pem")
    monkeypatch.setattr(updater, "verify_signature", functools.partial(verify, public_key=pub))
    old, new = tmp_path / "Trinity-Setup-2026-11-11.exe", tmp_path / "Trinity-Setup-2026-11-12.exe"
    old.write_bytes(b"MZ alt")
    new.write_bytes(b"MZ neu")
    first = json.loads(make_setup.write_manifest(old, "Beta 11.11.2026 (aaa)", "b1", "aaa").read_text(encoding="utf-8"))
    assert first["previous_build"] is None and first["channel"] == "stable"
    latest = json.loads(make_setup.write_manifest(new, "Beta 12.11.2026 (bbb)", "b2", "bbb").read_text(encoding="utf-8"))
    assert latest["previous_build"] == "b1"
    assert json.loads((tmp_path / "previous.json").read_text(encoding="utf-8"))["build"] == "b1"
    verify(latest, public_key=pub)
    verify(latest, public_key=pub, field="link_signature", fields=updater.LINK_FIELDS)
    # am selben Tag noch einmal gebaut: die Setup-Datei ist dieselbe, der Vorgänger bleibt b1
    again = json.loads(make_setup.write_manifest(new, "Beta 12.11.2026 (ccc)", "b3", "ccc").read_text(encoding="utf-8"))
    assert again["previous_build"] == "b1"


# Schritt 22 (27.6): Änderungsnotizen und Kompatibilität unter der dritten Signatur
def _test_key(tmp_path, monkeypatch):
    import functools

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from backend.services import updater

    key = Ed25519PrivateKey.generate()
    (tmp_path / "k.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                       serialization.NoEncryption()))
    pub = tmp_path / "k.pub"
    pub.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    verify = updater.verify_signature
    monkeypatch.setattr(make_setup, "SIGNING_KEY", tmp_path / "k.pem")
    monkeypatch.setattr(updater, "verify_signature", functools.partial(verify, public_key=pub))
    return pub, verify


def test_the_manifest_carries_cut_notes_and_the_compat_list_under_a_third_signature(tmp_path, monkeypatch):
    import json

    from backend.services import updater

    pub, verify = _test_key(tmp_path, monkeypatch)
    setup = tmp_path / "Trinity-Setup-2026-11-21.exe"
    setup.write_bytes(b"MZ neu")
    data = json.loads(make_setup.write_manifest(setup, "Beta 21.11.2026 (ddd)", "b4", "ddd",
                                                notes=["Neue Stimme", *["x" * 300] * 30]).read_text(encoding="utf-8"))
    assert len(data["notes"]) == 20 and data["notes"][0] == "Neue Stimme" and len(data["notes"][1]) == 200
    assert data["compat"] == updater.compat_data()
    verify(data, public_key=pub)
    verify(data, public_key=pub, field="link_signature", fields=updater.LINK_FIELDS)
    verify(data, public_key=pub, field="info_signature", fields=updater.INFO_FIELDS)
    assert updater._signed_info(data, pub) == (data["notes"], updater.compat_data())


def test_release_notes_come_from_feat_and_fix_commits_or_a_notes_file(tmp_path):
    from types import SimpleNamespace

    calls = []

    def run(args, **kw):
        calls.append((args, kw))
        return SimpleNamespace(stdout="feat: Eigene Agenten auf Knopfdruck (Produktreife, Schritt 20)\n"
                                      "docs: STATUS nachgetragen\nfix(updater): Vorversion nur zum genannten Build\n"
                                      "test: mehr Fälle\n")

    assert make_setup.release_notes("aaa1111", "bbb2222", run=run) == ["Eigene Agenten auf Knopfdruck",
                                                                     "Vorversion nur zum genannten Build"]
    assert calls[0][0] == ["git", "log", "--no-merges", "--format=%s", "aaa1111..bbb2222"] and calls[0][1]["check"] is True

    def failing(error):
        def run(args, **kw):
            raise error
        return run

    assert make_setup.release_notes(None, "bbb2222", run=pytest.fail) == []                 # erster Bau
    assert make_setup.release_notes("HEAD~5; rm", "bbb2222", run=pytest.fail) == []         # kein Commit
    assert make_setup.release_notes("aaa1111", "bbb2222", run=failing(subprocess.CalledProcessError(128, "git"))) == []
    assert make_setup.release_notes("aaa1111", "bbb2222", run=failing(FileNotFoundError("git"))) == []
    notes = tmp_path / "notes.txt"
    notes.write_text("  Neue Stimme  \n\nSchnellerer Start\n", encoding="utf-8")
    assert make_setup.release_notes("aaa1111", "bbb2222", notes, run=pytest.fail) == ["Neue Stimme", "Schnellerer Start"]
