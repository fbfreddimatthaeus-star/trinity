"""Rauchtest für neue Intents (4.2a, 2026-09-27): backend/services/intent_probe.py und
SelfTestService.run_intent_probe. Die Prüf-Logik läuft hier im Testprozess (INTENT_KEYWORDS und
Handler per monkeypatch, wie ein Kandidat sie im Worktree hätte); ein echter Prozess-Lauf gegen den
eingebauten briefing-Intent deckt den Weg über stdin/stdout, die Datei-Sandbox und die Netz-Sperre ab."""
from __future__ import annotations

import subprocess
import sys
from unittest.mock import MagicMock

import pytest

from backend.agents.orchestrator import Orchestrator
from backend.services import intent_probe, self_test_service
from backend.services.intent_probe import probe
from backend.services.self_test_service import PROJECT_ROOT, SelfTestService

PEGEL = [
    "Wie hoch ist der Pegel am Rhein in Köln?",
    "Trinity, wie hoch ist der Rhein-Pegel in Köln heute?",
    "Pegel Rhein Köln bitte",
    "Sag mir den Pegel vom Rhein in Köln",
    "Was ist der aktuelle Pegel am Rhein in Köln?",
]
OTHERS = ["Ich wandere morgen am Rhein, was soll ich einpacken?", "Wie ist der Rheinpegel in Köln heute?", "Öffne Chrome"]


@pytest.fixture
def learned(monkeypatch, builtin_intents_only):
    """Ein gelernter Intent wie aus dem C1-Fall: Stichwort „pegel“, Handler fragt die Web-Recherche.
    Nur neben den eingebauten Intents (conftest) — ein echter gelernter Intent zum selben Thema, den
    die Selbstentwicklung eines Tages ergänzt, darf diese Tests nicht kippen (echt passiert)."""
    def install(keywords=("pegel",), handler=lambda self, text: self.handle_research(text)):
        builtin_intents_only["rhein_pegel"] = list(keywords)
        if handler is not None:
            monkeypatch.setattr(Orchestrator, "handle_rhein_pegel", handler, raising=False)
    return install


def test_a_good_learned_intent_passes_and_reports_what_it_uses(learned):
    learned()
    result = probe("rhein_pegel", PEGEL, OTHERS)
    assert result["ok"] is True and result["problems"] == []
    assert result["examples_matched"] == "5/5" and result["foreign_checked"] == 3
    assert result["foreign_hijacked"] == []          # die Schwester-Frage teilt „köln“ — kein Fremder
    assert result["uses"] == ["Web-Recherche"] and result["keywords"] == ["pegel"]


def test_keywords_that_miss_the_examples_fail(learned):
    learned(keywords=("wasserstand",))
    result = probe("rhein_pegel", PEGEL, [])
    assert result["ok"] is False
    assert result["problems"][0].startswith("erkennt nur 0 von 5 Beispiel-Anfragen")


def test_a_keyword_that_catches_foreign_requests_fails(learned):
    learned(keywords=("rhein",))
    result = probe("rhein_pegel", PEGEL, OTHERS)
    # 2026-10-29: die frühere Wetterfrage gehört jetzt zum Wetter-Intent — die fremde Anfrage hier hat kein Wetter
    assert result["foreign_hijacked"] == ["Ich wandere morgen am Rhein, was soll ich einpacken?"]
    assert any("fängt 1 fremde Anfrage(n) ab" in p for p in result["problems"])


@pytest.mark.parametrize("handler, problem", [
    (lambda self, text: 1 / 0, "handle_rhein_pegel bricht ab bei „Wie hoch ist der Pegel am Rhein in Köln?“: ZeroDivisionError"),
    (lambda self, text: None, "handle_rhein_pegel liefert keinen Text (sondern NoneType)"),
    (lambda self, text: {"chat": "", "speech": ""}, "handle_rhein_pegel liefert keinen Text (sondern dict)"),
    (lambda self, text: "Der Pegel liegt bei 2,45 m (Platzhalter-Wert)", "Antwort enthält einen Platzhalter („platzhalter“)"),
])
def test_a_broken_handler_fails(learned, handler, problem):
    learned(handler=handler)
    result = probe("rhein_pegel", PEGEL, [])
    assert result["ok"] is False and result["problems"][-1].startswith(problem)


def test_a_missing_handler_or_table_entry_fails(learned):
    learned(handler=None)
    assert "Die Klasse Orchestrator hat keine Methode handle_rhein_pegel" in probe("rhein_pegel", PEGEL)["problems"]
    assert probe("gibt_es_nicht", PEGEL)["problems"] == ["INTENT_KEYWORDS hat keinen Eintrag „gibt_es_nicht“"]


def test_a_handler_is_run_with_stand_ins_only(learned):
    """Kein echter Dienst: PC-Steuerung, Sprachmodell usw. sind Attrappen — ihre Nutzung steht in `uses`."""
    def handler(self, text):
        self.control_service.start_app("notepad")
        return self.router.ask("sys", [{"role": "user", "content": text}])["text"]
    learned(handler=handler)
    result = probe("rhein_pegel", PEGEL)
    assert result["ok"] is True and result["uses"] == ["PC-Steuerung", "Sprachmodell"]


# ----------------------------------------------------------------------
# Als eigener Prozess (so läuft es im Worktree)
# ----------------------------------------------------------------------
def test_the_process_mode_runs_against_the_code_in_its_working_directory():
    result = SelfTestService().run_intent_probe(
        str(PROJECT_ROOT), "briefing", ["Gib mir das Briefing", "Was steht heute an?"], ["Öffne Chrome"])
    assert result["ok"] is True, result
    assert result["examples_matched"] == "2/2" and result["foreign_checked"] == 1


def test_umlauts_survive_the_process_pipe():
    """Echt gefunden: ohne PYTHONIOENCODING schrieb das Kind cp1252 — „“ und Umlaute gingen verloren."""
    result = SelfTestService().run_intent_probe(str(PROJECT_ROOT), "briefing", ["Öffne Chrome"])
    assert result["ok"] is False
    assert result["problems"][0] == "erkennt nur 0 von 1 Beispiel-Anfragen („Öffne Chrome“ → windows)"


def test_the_network_is_blocked_in_the_probe_process():
    code = ("from backend.services.intent_probe import block_network\n"
            "block_network()\n"
            "import urllib.request\n"
            "try:\n"
            "    urllib.request.urlopen('http://127.0.0.1:11434', timeout=2)\n"
            "except OSError as exc:\n"
            "    print('gesperrt' if 'gesperrt' in str(exc) else exc)\n")
    out = subprocess.run([sys.executable, "-c", code], cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "gesperrt", out.stderr


def test_process_problems_are_a_failed_probe_not_a_crash(monkeypatch):
    service = SelfTestService()

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="probe", timeout=1)

    monkeypatch.setattr(self_test_service.subprocess, "run", timeout)
    assert "abgebrochen" in service.run_intent_probe(".", "x", [])["problems"][0]
    monkeypatch.setattr(self_test_service.subprocess, "run",
                        MagicMock(return_value=MagicMock(stdout="kein json", stderr="Traceback …", returncode=1)))
    result = service.run_intent_probe(".", "x", [])
    assert result["ok"] is False and "Rauchtest ohne Ergebnis (Exit 1)" in result["problems"][0]


def test_sandbox_redirects_every_listed_file(tmp_path, monkeypatch):
    from backend.services import self_optimize, token_log

    monkeypatch.setattr(self_optimize, "INTERACTIONS_PATH", self_optimize.INTERACTIONS_PATH)
    monkeypatch.setattr(token_log, "TOKENS_PATH", token_log.TOKENS_PATH)
    for module_name, attribute, _ in intent_probe._SANDBOXED_FILES:
        module = __import__(module_name, fromlist=[attribute])
        monkeypatch.setattr(module, attribute, getattr(module, attribute))
    intent_probe.sandbox_files(tmp_path)
    assert self_optimize.INTERACTIONS_PATH == tmp_path / "interactions.json"
    assert token_log.TOKENS_PATH == tmp_path / "tokens.json"
