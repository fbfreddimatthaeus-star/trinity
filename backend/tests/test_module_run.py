"""Marketplace Schritt 9b: ein Code-Modul über den WebSocket (`module_run`) im Extension Host laufen lassen.

Nur hinter `extensions.code_modules`, nur aus dem HUD, nie im Not-Aus und nur ein Modul zugleich. `stop_all` beendet
ein laufendes Modul sofort. Die Module sind synthetisch, gelesen wird nur ein Ordner in tmp."""

from __future__ import annotations

import sys
import threading
import time

import pytest

from backend.services import catalog
from backend.services import extensions
from backend.services import junior
from backend.tests.test_extensions import write_ext
from backend.tests.test_main_panels import ask, ask_hud, confirmed, make_core
from tools import make_modules
from tools.beta_scenarios.marketplace_lab import katalog

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Extension Host braucht Windows-Isolation")

NOW = catalog.utc_now().replace(microsecond=0)
META = {"license": "MIT", "homepage": "https://example.org/lab", "support": "https://example.org/lab/hilfe",
        "security_contact": "security@example.org"}
MOD = "acme.zaehler"
COUNT = "def run(api):\n    return len(api.call('fs.list', {'path': api.scopes[0]})['data']['entries'])\n"
SLEEP = "def run(api):\n    while True:\n        pass\n"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    root = tmp_path / "root.json"
    repo = make_modules.Repo.init(tmp_path / "repo", tmp_path / "keys", NOW, setup_root=root,
                                  publishers={"acme": ["acme.*"]})
    monkeypatch.setattr(catalog, "ROOT_PATH", root)
    scope = tmp_path / "notizen"
    scope.mkdir()
    for name in ("a.md", "b.md", "c.md"):
        (scope / name).write_text("Synthetische Notiz.", encoding="utf-8")
    return tmp_path, repo, scope


def installed_core(lab, source=COUNT, code_modules=True):
    tmp_path, repo, scope = lab
    out = tmp_path / "src"
    out.mkdir()
    for rel, data in katalog.code_module(MOD, source, scope=str(scope), **META).items():
        (out / rel).write_bytes(data)
    make_modules.build(out, repo, NOW, bundled=[])
    return activated_core(repo, MOD, scope, code_modules)


def activated_core(repo, mod_id, scope, code_modules=True):
    """Aus dem signierten Lab-Katalog installieren und mit Stufe B freigeben, wie im Betrieb."""
    core = make_core(extensions={"enabled": True, "active": [], "code_modules": code_modules},
                     marketplace={"channel": "internal", "sources": [str(repo.dir)]},
                     file_access={"folders": [{"path": str(scope)}]})
    mgr = core.extensions
    assert mgr.catalog_refresh(NOW)["status"] == "ok"
    offer = mgr.catalog_check(f"{mod_id}-1.0.0.zip", NOW)
    assert isinstance(offer, tuple), offer
    assert mgr.install_package(offer[1]["token"], offer[1]["fingerprint"])[0] is True
    fingerprint = next(i for i in mgr.info()["items"] if i["id"] == mod_id)["fingerprint"]
    assert confirmed(core, {"type": "extension_activate", "id": mod_id, "fingerprint": fingerprint})[-1]["ok"] is True
    return core


def run(core, mod_id=MOD, hud=True):
    replies = (ask_hud if hud else ask)(core, {"type": "module_run", "id": mod_id})
    assert len(replies) == 1 and replies[0]["type"] == "module_result", replies
    return replies[0]


def test_an_approved_code_module_runs_once_and_its_result_stays_untrusted(lab):
    core = installed_core(lab)
    out = run(core)
    assert (out["ok"], out["result"], out["vertrauen"], out["herkunft"]) == (True, 3, "untrusted", f"module:{MOD}")
    assert (extensions.MODULE_DATA_DIR / MOD).is_dir() and core._module_hosts == {}


def test_off_by_default_and_only_from_the_hud(lab):
    core = installed_core(lab, code_modules=False)
    assert "ausgeschaltet" in run(core)["message"]
    core.settings["extensions"]["code_modules"] = True
    assert run(core, hud=False) == {"type": "module_result", "id": MOD, "ok": False,
                                    "message": "Code-Module starten nur aus dem HUD."}
    assert not (extensions.MODULE_DATA_DIR / MOD).exists()


def test_never_during_the_kill_switch_and_never_two_at_once(lab):
    core = installed_core(lab)
    core._module_hosts["anderes"] = object()
    assert run(core)["message"].startswith("Es läuft schon ein Modul")
    core._module_hosts.clear()
    core.stop_all("test")
    assert run(core)["message"].startswith("Not-Aus aktiv")
    assert not (extensions.MODULE_DATA_DIR / MOD).exists()
    core.resume_all("test")                              # nach „weiter“ läuft das Modul wieder
    assert run(core)["ok"] is True


def test_code_modules_run_only_in_the_internal_channel(lab):
    """ADR 0007: bis Restricted Token und No-Read-Up belegt sind, nur im Kanal Internal (fail closed)."""
    core = installed_core(lab)
    for channel in ("preview", "beta", "stable"):
        core.settings["marketplace"]["channel"] = channel
        assert run(core)["message"] == "Code-Module laufen bis zum Nachweis der Isolation nur im Kanal Internal (ADR 0007)."
    del core.settings["marketplace"]["channel"]                    # fehlt: Standard „stable“
    assert "nur im Kanal Internal" in run(core)["message"]
    assert not (extensions.MODULE_DATA_DIR / MOD).exists()


def test_only_active_code_modules_from_the_catalog(lab, monkeypatch):
    core = installed_core(lab)
    assert run(core, "acme.fehlt")["message"] == "Dieses Modul ist nicht eingeschaltet."
    assert run(core, "../x")["message"] == "Dieses Modul ist nicht eingeschaltet."
    write_ext(extensions.EXTENSIONS_DIR, "blau")
    fingerprint = next(i for i in core.extensions.info()["items"] if i["id"] == "blau")["fingerprint"]
    assert confirmed(core, {"type": "extension_activate", "id": "blau", "fingerprint": fingerprint})[-1]["ok"] is True
    assert run(core, "blau")["message"] == "Das ist kein Code-Modul."
    live = core.extensions.active()                       # Doppelboden: wirksam, aber anderer Stand freigegeben
    monkeypatch.setattr(core.extensions, "active", lambda: live)
    monkeypatch.setattr(core.extensions, "_approved", lambda: {MOD: "anderer-stand"})
    assert run(core)["message"] == "Dieser Stand des Moduls ist nicht freigegeben."


def test_stop_all_ends_a_running_module_at_once(lab):
    core = installed_core(lab, source=SLEEP)
    box = {}
    worker = threading.Thread(target=lambda: box.update(out=run(core)), daemon=True)
    worker.start()
    deadline = time.monotonic() + 20
    while not core._module_hosts and time.monotonic() < deadline:
        time.sleep(0.05)
    assert core._module_hosts, "Modul ist nicht angelaufen"
    time.sleep(0.5)
    started = time.monotonic()
    core.stop_all("test")
    worker.join(10)
    assert not worker.is_alive() and time.monotonic() - started < 5
    assert box["out"]["ok"] is False and box["out"]["message"] == "gestoppt (Not-Aus)"
    assert core._module_hosts == {}


def test_junior_mode_blocks_module_run(lab):
    core = installed_core(lab)
    core.settings["junior"] = {"enabled": True}
    assert ask_hud(core, {"type": "module_run", "id": MOD})[0] == {
        "type": "panel_error", "request": "module_run", "message": junior.BLOCKED_REPLY}


FIRST_PARTY = make_modules.ROOT / "tools" / "module_src" / "trinity.ordner-zaehler"


def test_the_first_party_module_from_module_src_runs_in_internal_and_promotes_to_preview(tmp_path, monkeypatch):
    """Schritt 9c: das erste First-Party-Modul (`tools/module_src`) geht unverändert durch die echte Pipeline, wird im
    Lab-Katalog signiert, installiert, mit Stufe B freigegeben und läuft im Extension Host mit Restricted Token. Sein
    Scope `~/Documents` zeigt hier auf einen Ordner in tmp. Danach geht es genau eine Stufe weiter nach Preview."""
    root = tmp_path / "root.json"
    repo = make_modules.Repo.init(tmp_path / "repo", tmp_path / "keys", NOW, setup_root=root,
                                  publishers={"trinity": ["trinity.*"]})
    monkeypatch.setattr(catalog, "ROOT_PATH", root)
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))            # ~ des Backends, nur für diesen Test
    docs = tmp_path / "home" / "Documents"
    (docs / "Projekte").mkdir(parents=True)
    for name in ("a.md", "b.txt"):
        (docs / name).write_text("Synthetisch.", encoding="utf-8")
    mod = "trinity.ordner-zaehler"
    entry = make_modules.build(FIRST_PARTY, repo, NOW)
    assert (entry["id"], entry["version"], entry["channel"]) == (mod, "1.0.0", "internal")
    core = activated_core(repo, mod, docs)
    out = run(core, mod)
    assert out["ok"] is True, out
    assert out["result"] == {"dateien": 2, "ordner": 1, "gekuerzt": False}
    assert (out["notices"], out["vertrauen"]) == (["2 Dateien, 1 Ordner"], "untrusted")
    repo.promote(mod, "1.0.0", "preview", NOW)
    assert next(p for p in repo.entries() if p["id"] == mod)["channel"] == "preview"
    core.settings["marketplace"]["channel"] = "preview"                  # laufen darf es dort bis zum Nachweis nicht
    assert "nur im Kanal Internal" in run(core, mod)["message"]
