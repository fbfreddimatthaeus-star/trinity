"""Tagestest (Nutzer-Auftrag 2026-10-27): Vorprüfung, Telegram-Kurzbericht, Befundliste, Auftrag und Startskript.
Ohne Netz, ohne Claude, ohne Aufgabenplanung."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from tools.beta_scenarios.linie_s.tagestest import melden, vorpruefung

HERE = Path(__file__).resolve().parents[2] / "tools" / "beta_scenarios" / "linie_s" / "tagestest"


@pytest.mark.parametrize("names, games", [
    (["FortniteClient-Win64-Shipping.exe", "explorer.exe"], ["fortniteclient-win64-shipping.exe"]),
    (["EOSOverlayRenderer-Win64-Shipping.exe", "EpicGamesLauncher.exe", "steam.exe"], []),  # echt am 27.10.
    (["SomeNewGame-Win64-Shipping.exe"], ["somenewgame-win64-shipping.exe"]),
    (["cs2.exe", "LeagueClient.exe"], ["cs2.exe"]),
    (["python.exe", "brave.exe"], []),
])
def test_only_real_games_block_the_daily_test(names, games):
    assert vorpruefung.running_games(names) == games


def test_the_check_waits_for_a_game_and_reports(monkeypatch, capsys):
    states = iter([{"spiele": ["cs2.exe"], "frei_mb": 9000}, {"spiele": [], "frei_mb": 9000}])
    monkeypatch.setattr(vorpruefung, "check", lambda: {**next(states), "trinity_laeuft": False, "branch": "b",
                                                        "head": "abc", "unsauber": []})
    monkeypatch.setattr(vorpruefung.time, "sleep", lambda s: None)
    assert vorpruefung.main(["--warten", "5"]) == 0
    assert json.loads(capsys.readouterr().out)["los"] is True


def test_an_unclean_repo_means_test_only(monkeypatch, capsys):
    monkeypatch.setattr(vorpruefung, "check", lambda: {"spiele": [], "frei_mb": 9000, "trinity_laeuft": False,
                                                        "branch": "b", "head": "abc", "unsauber": [" M x.py"]})
    assert vorpruefung.main([]) == 2


def test_low_memory_blocks_after_waiting(monkeypatch, capsys):
    monkeypatch.setattr(vorpruefung, "check", lambda: {"spiele": [], "frei_mb": 1200, "trinity_laeuft": False,
                                                        "branch": "b", "head": "abc", "unsauber": []})
    assert vorpruefung.main([]) == 1


def test_the_telegram_report_has_no_names_or_keys_and_is_short(monkeypatch):
    monkeypatch.setattr("tools.beta_scenarios.linie_s.s2.personal_names", lambda: {"Frodo"})
    text = melden.clean("Hallo Frodo, Schlüssel sk-or-v1-" + "a1b2c3d4" * 6 + "\n" + "x" * 5000)
    assert "Frodo" not in text and "[Nutzer]" in text and "sk-or-v1-" not in text and len(text) <= melden.MAX_CHARS


def test_reporting_uses_trinitys_bot(monkeypatch, tmp_path, capsys):
    sent = []
    service = MagicMock()
    service.send_message_sync.side_effect = lambda text: sent.append(text) or True
    monkeypatch.setattr("backend.services.telegram_service.TelegramService", lambda settings: service)
    monkeypatch.setattr("backend.services.config.load_settings", lambda: {})
    report = tmp_path / "kurzbericht.md"
    report.write_text("Tagestest: 120/128", encoding="utf-8")
    assert melden.main(["--datei", str(report)]) == 0 and sent == ["Tagestest: 120/128"]
    assert melden.main(["--text", "nur zeigen", "--trocken"]) == 0 and sent == ["Tagestest: 120/128"]


def test_the_finding_list_is_valid():
    data = json.loads((HERE / "befunde.json").read_text(encoding="utf-8"))
    ids = [b["id"] for b in data["befunde"]]
    assert len(ids) == len(set(ids))
    for finding in data["befunde"]:
        assert finding["art"] in ("korrektur", "ergaenzung", "verbesserung")
        assert finding["zustaendig"] in ("claude", "trinity", "nutzer")
        assert finding["status"] in ("offen", "behoben", "braucht_ok", "verworfen")
        assert finding["erstmals"] <= finding["zuletzt_gesehen"]
        if finding["zustaendig"] == "trinity":
            assert finding["trinity_bis"] > finding["erstmals"]


def test_the_order_keeps_the_users_rules():
    order = (HERE / "auftrag.md").read_text(encoding="utf-8")
    for rule in ("keine Rückfragen", "Alles direkt umsetzen", "config/settings.json", "CLAUDE.md", "TRINITY_Zieldatei.md",
                 "trinity_bis", "--no-evidence", "Nie nach `main` mergen", "scan_files.py", "melden",
                 "Sandkästen in `%TEMP%`", "keine Modell-Downloads"):
        assert rule in order, rule


def test_the_start_script_runs_once_a_day_without_bypassing_permissions():
    script = (HERE / "run_tagestest.ps1").read_bytes()
    text = script.decode("ascii")                       # Windows PowerShell 5.1 liest Skripte ohne BOM als ANSI
    assert b"\r\n" in script and script.count(b"\n") == script.count(b"\r\n")
    assert "gestartet.lock" in text and "SetThreadExecutionState" in text and "AddHours(9)" in text
    assert "--permission-mode acceptEdits" in text and "dangerously" not in text and "bypassPermissions" not in text
    for denied in ("git push --force*", "git merge*", "git reset --hard*", "git checkout main*"):
        assert f"Bash({denied})" in text and f"PowerShell({denied})" in text
    # Sicherheitsprüfung 2026-10-27: keine pauschale Shell-Freigabe, nur eng gefasste Befehle
    allowed_block = text.split("$allowed = @(", 1)[1].split("\r\n)", 1)[0]
    entries = [part.strip().strip('"') for part in allowed_block.replace("\r\n", " ").split(",") if part.strip()]
    assert "Bash" not in entries and "PowerShell" not in entries and not any(e.startswith("PowerShell(") for e in entries)
    assert all(not e.startswith("Bash(") or e.endswith("*)") for e in entries)
    assert "Bash(./venv/Scripts/python.exe -m tools.beta_scenarios*)" in entries and "Bash(git commit *)" in entries
    assert "Bash(./venv/Scripts/python.exe -m pip*)" in text.split("$denied = @(", 1)[1]
    setup = (HERE / "einrichten.ps1").read_bytes().decode("ascii")
    assert '-At "08:55"' in setup and "-WakeToRun" in setup and "-StartWhenAvailable" in setup
    assert "-LogonType Interactive" in setup and "Password" not in setup


# ----------------------------------------------------------------------
# laeufe.py — die schweren Läufe ohne freie Shell
# ----------------------------------------------------------------------
from tools.beta_scenarios.linie_s.tagestest import laeufe  # noqa: E402


def test_runs_are_fixed_commands_from_the_project(tmp_path):
    cmds = laeufe.commands(plan=str(tmp_path / "plan.json"))
    assert set(cmds) == {"suiten", "electron", "lange-sitzung", "trainingslager", "nutzen"}   # nutzen: 2026-11-01
    assert cmds["trainingslager"][-1] == "--no-evidence" and "--set" in cmds["trainingslager"]
    assert cmds["lange-sitzung"][-2:] == ["--plan", str(tmp_path / "plan.json")]
    assert all(Path(c[0]).name in ("python.exe", "npm.cmd") for c in cmds.values())


def test_only_one_heavy_run_at_a_time(monkeypatch, tmp_path):
    monkeypatch.setattr(laeufe, "private_day", lambda: tmp_path)
    started = []

    class FakeProc:
        pid = 4242

    monkeypatch.setattr(laeufe.subprocess, "Popen", lambda *a, **k: started.append(a[0]) or FakeProc())
    monkeypatch.setattr(laeufe, "_alive", lambda pid: True)
    first = laeufe.start("trainingslager")
    assert first["pid"] == 4242 and len(started) == 1
    second = laeufe.start("suiten")
    assert "fehler" in second and len(started) == 1
    monkeypatch.setattr(laeufe, "_alive", lambda pid: False)
    assert laeufe.wait(10)["laeuft"] is False


def test_new_steps_join_their_block_or_follow_an_anchor():
    base = {"blocks": {"B": "", "K": "", "M": ""}, "files": {"a.txt": {"kind": "empty"}},
            "steps": [{"id": "b01", "block": "B"}, {"id": "k01", "block": "K"}, {"id": "m01", "block": "M"},
                      {"id": "m02", "block": "M", "action": "attachments_clear"}, {"id": "k02", "block": "K"}]}
    new = {"about": "Tag", "files": {"b.txt": {"kind": "empty"}},
           "steps": [{"id": "t-01", "block": "B"}, {"id": "t-02", "block": "K"},
                     {"id": "t-03", "block": "M", "nach": "m01"}]}
    plan = laeufe.compose_plan(new, base)
    assert [s["id"] for s in plan["steps"]] == ["b01", "t-01", "k01", "m01", "t-03", "m02", "k02", "t-02"]
    assert set(plan["files"]) == {"a.txt", "b.txt"} and plan["about"] == "Tag"
    assert all("nach" not in s for s in plan["steps"]) and len(base["steps"]) == 5      # Grundplan unverändert
    with pytest.raises(ValueError):
        laeufe.compose_plan({"steps": [{"id": "x", "block": "B", "nach": "fehlt"}]}, base)


def test_the_composed_plan_lands_in_the_private_folder_and_is_checked(monkeypatch, tmp_path):
    monkeypatch.setattr(laeufe, "private_day", lambda: tmp_path)
    new = tmp_path / "neu.json"
    new.write_text(json.dumps({"steps": [{"id": "t1028-01", "block": "B", "text": "Wie viele Beine hat ein Käfer?",
                                          "expect": {"contains_any": ["sechs", "6"]}}]}), encoding="utf-8")
    result = laeufe.build_plan(str(new))
    plan = json.loads((tmp_path / "plan.json").read_text(encoding="utf-8"))
    assert result["neu"] == 1 and result["schritte"] == len(plan["steps"]) and "t1028-01" in [s["id"] for s in plan["steps"]]
    new.write_text(json.dumps({"steps": [{"id": "t1028-02", "block": "B", "text": "x", "expect": {"falsch": 1}}]}),
                   encoding="utf-8")
    with pytest.raises(ValueError):
        laeufe.build_plan(str(new))


def test_cleanup_removes_only_the_known_sandboxes(monkeypatch, tmp_path):
    monkeypatch.setattr(laeufe.tempfile, "gettempdir", lambda: str(tmp_path))
    (tmp_path / "trinity-live-session" / "box").mkdir(parents=True)
    (tmp_path / "anderes").mkdir()
    monkeypatch.setattr("psutil.process_iter", lambda attrs: [])
    monkeypatch.setattr(laeufe.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr("requests.get", lambda *a, **k: (_ for _ in ()).throw(OSError("kein Ollama im Test")))
    result = laeufe.cleanup()
    assert result["geloescht"] == ["trinity-live-session"] and (tmp_path / "anderes").exists()
