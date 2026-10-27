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
    setup = (HERE / "einrichten.ps1").read_bytes().decode("ascii")
    assert '-At "08:55"' in setup and "-WakeToRun" in setup and "-StartWhenAvailable" in setup
    assert "-LogonType Interactive" in setup and "Password" not in setup
