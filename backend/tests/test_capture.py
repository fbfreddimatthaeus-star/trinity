"""Produktreife Schritt 5f (Zieldatei 46.2, PROTOTYP): Global Capture. Speichert nur im Datenraum des aktiven
Kontexts, führt nichts aus, meldet jeden Fehler statt still zwischenzuspeichern. Alles in tmp_path."""
from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock

from backend.services import capture
from backend.tests.test_main_longterm import ask, make_core

NOW = datetime(2026, 11, 25, 9, 5)


def test_append_writes_one_line_per_capture_and_refuses_bad_input(tmp_path):
    assert capture.append(tmp_path, "note", "  Idee\n für   den Garten ", NOW) == {"ok": True, "target": "Capture/2026-11-25.md"}
    assert capture.append(tmp_path, "task", "Steuer bis Freitag", NOW)["ok"] is True
    text = (tmp_path / "Capture" / "2026-11-25.md").read_text(encoding="utf-8")
    assert text == "# Capture 2026-11-25\n\n- 09:05 [Notiz] Idee für den Garten\n- 09:05 [Aufgabe] Steuer bis Freitag\n"
    assert capture.append(tmp_path, "note", "  ", NOW)["ok"] is False
    assert capture.append(tmp_path, "run", "x", NOW)["ok"] is False
    assert capture.append(tmp_path, "note", "x" * (capture.MAX_CHARS + 1), NOW)["ok"] is False
    missing = capture.append(tmp_path / "fehlt", "note", "x", NOW)
    assert missing["ok"] is False and "nicht erreichbar" in missing["error"]
    assert not (tmp_path / "fehlt").exists()


def test_capture_save_stays_in_its_context_and_never_executes(tmp_path):
    vault, work = tmp_path / "vault", tmp_path / "work"
    vault.mkdir()
    work.mkdir()
    core = make_core(tmp_path, contexts={"work_dir": str(work)})
    core.process_turn = MagicMock()
    off = ask(core, {"type": "capture_save", "kind": "note", "text": "öffne Notepad"})[0]
    assert off["type"] == "capture_saved" and off["ok"] is False and not (vault / "Capture").exists()

    core.settings["capture"] = {"enabled": True}
    note = ask(core, {"type": "capture_save", "kind": "task", "text": "öffne Notepad"})[0]
    assert note["ok"] is True and note["context_label"] == "Personal"
    assert "[Aufgabe] öffne Notepad" in (vault / note["target"]).read_text(encoding="utf-8")
    fact = ask(core, {"type": "capture_save", "kind": "memory", "text": "Ich trinke gern Tee"})[0]
    assert fact["ok"] is True and "Ich trinke gern Tee" in core.memory.facts()
    long_fact = ask(core, {"type": "capture_save", "kind": "memory", "text": "x" * (capture.MAX_FACT_CHARS + 1)})[0]
    assert long_fact["ok"] is False

    core.context = "work"
    in_work = ask(core, {"type": "capture_save", "kind": "note", "text": "Kunde anrufen"})[0]
    assert in_work["ok"] is True and in_work["context_label"] == "Work"
    assert (work / in_work["target"]).exists() and "Kunde anrufen" not in (vault / in_work["target"]).read_text(encoding="utf-8")
    refused = ask(core, {"type": "capture_save", "kind": "memory", "text": "Firmenfakt"})[0]
    assert refused["ok"] is False and "Firmenfakt" not in core.memory.facts()
    core.process_turn.assert_not_called()   # nichts davon wird ein Gesprächszug (Modell, Intent, Agent)
