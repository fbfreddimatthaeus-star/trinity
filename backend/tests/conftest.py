"""Gemeinsame Test-Absicherung: KEIN Test darf je Dateien des echten Projekts
(config/, logs/, memory/) lesen oder schreiben.

Anlass 1 (2026-09-21, Beta-Vorbereitung Block 2): der Begrüßungs-Dialog speichert
`onboarding.completed` über config.update_settings(). Ein einziger Test, der
`hud_ready` auslöste, hat dadurch die ECHTE settings.json des Entwicklers
verändert — unbemerkt, weil der Test selbst grün blieb.

Anlass 2 (Abschluss-Review derselben Beta-Vorbereitung): jeder Testlauf hängte
Testtexte ("Mal mir einen Fuchs.", "Merk dir dass ich Testfakt mag." …) und
Zustandswechsel an die ECHTE logs/interactions.json — die Selbstoptimierung
analysiert genau diese Datei — und `run()` in den Supervisor-Tests hängte einen
Datei-Handler an die ECHTE logs/supervisor.log, der für alle folgenden Tests
aktiv blieb (715 Zeilen Testrauschen).

Jeder Pfad, den ein Dienst als Modulkonstante hält, zeigt deshalb in JEDEM Test
auf eine Wegwerf-Datei. Tests, die einen eigenen Pfad brauchen, überschreiben das
wie bisher per monkeypatch (ihr Patch kommt später und gewinnt).

Anlass 3 (2026-09-25, real passiert): ein Hintergrund-Thread der Goal Engine
schrieb noch, nachdem das Testende die Pfade auf die ECHTEN Dateien
zurückgesetzt hatte — logs/interactions.json (4120 Einträge) wurde mit 4
Testeinträgen überschrieben und musste aus der Windows-Schattenkopie
zurückgeholt werden. Seitdem:
  - zeigen die Pfade für die GANZE Testsitzung auf einen Sitzungs-Sandkasten;
    das Testende setzt sie auf ihn zurück, nie auf die echten Dateien,
  - wartet jeder Test auf die von ihm gestarteten Worker-Threads (Goal Engine,
    Fugu), bevor seine Pfade zurückgesetzt werden,
  - prüft ein Wächter am Sitzungsende, dass keine echte Datei Einträge
    verloren hat (Anhängen ist erlaubt — Trinity darf parallel laufen).
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path

import pytest

from backend import run_supervised
from backend.agents import self_dev_orchestrator
from backend.agents import code_agent
from backend.services import (
    agent_runner,
    audio_mute,
    budget_guard,
    builder_service,
    colibri_service,
    config,
    diagnostics_service,
    extensions,
    keystore,
    fugu_router,
    notice_store,
    policy_engine,
    proactive_agent,
    provider_tests,
    self_optimize,
    self_test_service,
    telegram_service,
    token_log,
    trinity_connect,
    wallet,
    day_cycle,
    dock_client,
    sleep_review,
)

# (Modul, Attribut, Dateiname im Wegwerf-Ordner)
_REDIRECTED_FILES = (
    (config, "SETTINGS_PATH", "settings.json"),
    (builder_service, "SETTINGS_PATH", "settings.json"),   # dieselbe Datei wie config: ein Wegwerf-Stand für alle Schreiber
    (telegram_service, "SETTINGS_PATH", "settings.json"),
    (self_optimize, "INTERACTIONS_PATH", "interactions.json"),
    (self_optimize, "OPTIMIZE_QUEUE_PATH", "optimize_queue.json"),
    (self_optimize, "TRINITY_LOG_PATH", "trinity.log"),          # 2026-10-23: Warnungen als Belege (nur gelesen)
    (self_optimize, "CHALLENGES_PATH", "challenges.json"),       # 2026-10-23: Trainingslager-Belege (nur gelesen)
    (token_log, "TOKENS_PATH", "tokens.json"),
    (code_agent, "HISTORY_DIR", "code_sessions"),                # 2026-11-12: gespeicherte Coding-Sitzungen je Ordner
    (budget_guard, "STATE_PATH", "budget_state.json"),
    (telegram_service, "OFFSET_PATH", "telegram_offset.json"),
    (self_test_service, "SELF_TESTS_LOG_PATH", "self_tests.json"),
    (builder_service, "GRAPH_STATE_PATH", "builder_graph.json"),
    (trinity_connect, "DEVICES_PATH", "connected_devices.json"),  # 2026-09-23: Master-Token + Geräte
    (fugu_router, "STATE_PATH", "fugu_router.json"),              # 2026-09-25: Router-Statistik
    (proactive_agent, "RHYTHM_PATH", "self_dev_rhythm.json"),     # 2026-10-22: wöchentliche Rückfrage (Linie S)
    (colibri_service, "LOG_PATH", "colibri.log"),                 # 2026-09-25: Ausgabe von coli serve
    (diagnostics_service, "OUTPUT_DIR", "diagnose"),              # 2026-09-26 (B4): Diagnose-Pakete
    (diagnostics_service, "LOG_DIR", "logs"),                     # ... und die Logs, die hineinkommen
    (extensions, "EXTENSIONS_DIR", "extensions"),                 # 2026-11-07: Erweiterungen (Zieldatei 5)
    (extensions, "MODULE_DATA_DIR", "module_data"),               # 2026-11-29: Moduldaten (Marketplace 4b)
    (extensions, "BUNDLED_DIR", "modules"),                       # ... und mitgelieferte Module: leer, außer ein Test legt sie an
    (self_dev_orchestrator, "EXTENSION_STAGING_DIR", "extension-staging"),  # ... und vorgeschlagene, bis zur Genehmigung
    (wallet, "LEDGER_PATH", "wallet_ledger.json"),                # 2026-11-10: Buchungen des Wallets (Zieldatei 4.6)
    (day_cycle, "STATE_PATH", "day_cycle.json"),                  # 2026-11-10: Tageszyklus und Schlafbericht (11.6)
    (sleep_review, "BACKUP_DIR", "sleep_backups"),                # ... und die Sicherungen vor dem Schlaf
    (audio_mute, "STATE_PATH", "audio_mute.json"),                # 2026-11-13: Mikrofon/Stimme stumm (Anhang E.1)
    (provider_tests, "STATE_PATH", "provider_tests.json"),        # 2026-11-14: letzter Verbindungstest (Anhang E.3)
    (notice_store, "STATE_PATH", "notices.json"),                 # 2026-11-14: Meldungs-Verlauf (Anhang E.7)
    (policy_engine, "AUDIT_PATH", "audit.jsonl"),                 # 2026-11-18: Audit-Protokoll (ADR 0003, 18.5)
    (agent_runner, "RUNS_PATH", "agent_runs.json"),              # 2026-11-21: Laufprotokoll der Agenten (28.5)
    (dock_client, "ENV_PATH", ".env"),                           # Dock Protocol v1.0: nie echte .env im Test
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Echte Daten, die ein Testlauf nie verlieren darf.
_GUARDED_FILES = (
    "logs/interactions.json", "logs/tokens.json", "config/settings.json",
    "memory/optimize_queue.json", "memory/builder_graph.json", "memory/wallet_ledger.json", "memory/day_cycle.json",
    "memory/agent_runs.json",
)
# Worker-Threads, die nach dem Rückgabewert einer Funktion noch schreiben.
# 2026-10-31: "task-" (TaskManager-Worker) und "presence-" (Abschluss-Meldungen der Presence-Schicht) schreiben
# interactions.json aus eigenen Threads
_WORKER_THREAD_PREFIXES = ("goal-", "fugu-", "memory-", "projection-", "task-", "presence-")
_WORKER_JOIN_SECONDS = 15.0
# Früher fest in test_main.py/test_dashboard_server.py: MemoryService legte diesen Ordner beim
# Schreiben tatsächlich an (Sessions/Fakten voller Testtexte, 2026-09-09 bis 2026-09-26).
_LEAKED_VAULT = Path("C:/nonexistent-vault-for-tests")


def _snapshot(rel: str):
    path = PROJECT_ROOT / rel
    if not path.exists():
        return None
    raw = path.read_bytes()
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        data = None
    return hashlib.sha256(raw).hexdigest(), data


@pytest.fixture(scope="session", autouse=True)
def _session_sandbox_and_data_loss_guard(tmp_path_factory):
    before = {rel: _snapshot(rel) for rel in _GUARDED_FILES}
    leaked_vault_before = _LEAKED_VAULT.exists()
    sandbox = tmp_path_factory.mktemp("session-sandbox")
    patcher = pytest.MonkeyPatch()
    # Ein Vault-Pfad, den es zu Beginn nicht gibt — liegt im Sandkasten, nicht auf C:\.
    patcher.setenv("TRINITY_TEST_VAULT", str(sandbox / "nonexistent-vault-for-tests"))
    for module, attribute, filename in _REDIRECTED_FILES:
        patcher.setattr(module, attribute, sandbox / filename)
    patcher.setattr(run_supervised, "LOG_DIR", sandbox / "logs")
    yield
    patcher.undo()
    problems = []
    for rel, snap in before.items():
        if snap is None:
            continue
        now = _snapshot(rel)
        if now is None:
            problems.append(f"{rel} wurde gelöscht")
        elif now[0] != snap[0]:
            old, new = snap[1], now[1]
            if isinstance(old, list) and isinstance(new, list) and new[:len(old)] == old:
                continue  # nur angehängt (z.B. Trinity lief parallel) — nichts verloren
            if isinstance(old, dict) and isinstance(new, dict) and all(new.get(k) == v for k, v in old.items()):
                continue  # nur ergänzt
            problems.append(f"{rel} hat vorhandene Daten verloren oder verändert")
    if _LEAKED_VAULT.exists() and not leaked_vault_before:
        problems.append(f"{_LEAKED_VAULT} wurde von einem Test angelegt (TRINITY_TEST_VAULT nutzen)")
    assert not problems, "ECHTE Projektdaten verändert: " + "; ".join(problems)


@pytest.fixture(autouse=True)
def _never_touch_real_project_files(tmp_path_factory, monkeypatch):
    sandbox = tmp_path_factory.mktemp("isolated-project")
    for module, attribute, filename in _REDIRECTED_FILES:
        monkeypatch.setattr(module, attribute, sandbox / filename)
    monkeypatch.setattr(run_supervised, "LOG_DIR", sandbox / "logs")
    for env_key in (
        "TRINITY_WORKSPACE_URL",
        "TRINITY_WORKSPACE_WEB_ORIGIN",
        "TRINITY_DOCK_PAIRING_CODE",
        "TRINITY_DOCK_TOKEN",
        "TRINITY_DOCK_WEBHOOK_SECRET",
        "TRINITY_DOCK_BASE_URL",
        "TRINITY_DOCK_EMBED_URL",
        "TRINITY_DOCK_INSTANCE_NAME",
    ):
        monkeypatch.delenv(env_key, raising=False)

    handlers_before = list(run_supervised._file_logger.handlers)
    threads_before = set(threading.enumerate())
    yield
    # Worker-Threads dieses Tests zu Ende laufen lassen, SOLANGE die Pfade noch in
    # den Wegwerf-Ordner zeigen (monkeypatch räumt erst nach diesem Fixture auf).
    deadline = time.monotonic() + _WORKER_JOIN_SECONDS
    for thread in threading.enumerate():
        if thread in threads_before or not thread.name.startswith(_WORKER_THREAD_PREFIXES):
            continue
        thread.join(max(0.0, deadline - time.monotonic()))
    # run() hängt einen Datei-Handler an den Modul-Logger; ohne Aufräumen bliebe er für alle
    # folgenden Tests aktiv (und hielte die Wegwerf-Datei offen).
    for handler in list(run_supervised._file_logger.handlers):
        if handler not in handlers_before:
            run_supervised._file_logger.removeHandler(handler)
            handler.close()


@pytest.fixture
def builtin_intents_only(monkeypatch):
    """4.2a (2026-09-27, echt gefunden): Tests, die einen Test-Intent in INTENT_KEYWORDS eintragen,
    dürfen nicht von selbst gelernten Intents abhängen. Im Worktree stand ein echter gelernter Intent
    „rhein_pegel_koeln“ (Stichwort „rhein+pegel“) VOR dem Test-Eintrag und ließ vier Tests scheitern —
    jede spätere Selbstentwicklung zu diesem Thema wäre daran gescheitert. Eine Kopie nur mit den
    eingebauten Intents (Reihenfolge wie im Original); Einträge des Tests kommen dazu."""
    from backend.agents import orchestrator

    table = {name: list(words) for name, words in orchestrator.INTENT_KEYWORDS.items()
             if name in orchestrator.BUILTIN_INTENTS}
    monkeypatch.setattr(orchestrator, "INTENT_KEYWORDS", table)
    return table


class FakeCredentials:
    """Attrappe der Windows-Anmeldeinformationsverwaltung (2026-11-07, Zieldatei 4.4)."""

    def __init__(self):
        self.data: dict[str, str] = {}

    def set(self, target: str, value: str) -> bool:
        self.data[target] = value
        return True

    def get(self, target: str):
        return self.data.get(target)

    def delete(self, target: str) -> bool:
        self.data.pop(target, None)
        return True


@pytest.fixture(autouse=True)
def _never_restart_the_real_ollama(monkeypatch):
    """Anhang D.9.3: kein Test darf den echten Ollama-Server beenden oder einen neuen starten."""
    from backend.services import ollama_repair

    def refuse(*_args, **_kwargs):
        raise AssertionError("Test wollte echte Ollama-Prozesse anfassen — ollama_repair im Test ersetzen")

    monkeypatch.setattr(ollama_repair, "stop_processes", refuse)
    monkeypatch.setattr(ollama_repair, "spawn", refuse)
    monkeypatch.setattr(ollama_repair, "launch_installer", refuse)


@pytest.fixture(autouse=True)
def _no_real_embeddings(monkeypatch):
    """2026-11-11 (eigener Vektorspeicher): kein Test fragt das echte Ollama nach Embeddings — sonst hinge das
    Ergebnis davon ab, ob qwen3-embedding auf diesem PC installiert ist. Tests des eigenen Speichers setzen einen
    nachgebauten Embedder (test_vector_store.py)."""
    from backend.services import vector_store

    monkeypatch.setattr(vector_store.OllamaEmbedder, "available", lambda self: False)


@pytest.fixture(autouse=True)
def _no_real_piper_voices(monkeypatch, tmp_path_factory):
    """2026-11-12 (Stimmen für 32 Sprachen): kein Test hängt davon ab, welche Stimmen in .tts_models/piper dieses PCs
    liegen — mit einer geladenen englischen Stimme sprach Englisch ohne kokoro sonst plötzlich über Piper."""
    from backend.services import piper_voices

    monkeypatch.setattr(piper_voices, "MODEL_DIR", tmp_path_factory.mktemp("piper"))


@pytest.fixture(autouse=True)
def _no_tour_in_background(monkeypatch):
    """Anhang D.8: die Kurztour läuft in einem eigenen Thread und speichert am Ende tour.completed — in Tests nie
    nebenher (sie könnte nach dem Test die echte settings.json treffen). Tests rufen _run_tour direkt auf."""
    from backend import main

    monkeypatch.setattr(main.TrinityCore, "start_tour", lambda self: False)


@pytest.fixture(autouse=True)
def _fake_credentials(monkeypatch):
    """Kein Test liest oder schreibt die ECHTE Windows-Anmeldeinformationsverwaltung — dort liegen die Schlüssel des
    Nutzers (keystore.py). Tests, die den Speicher brauchen, holen sich die Attrappe über keystore._backend."""
    fake = FakeCredentials()
    monkeypatch.setattr(keystore, "_backend", fake)
    monkeypatch.setattr(keystore, "_audit_seen", {})       # 30.3: Lese-Drossel je Test neu, nie über Tests hinweg
    monkeypatch.setattr(keystore, "_unresolved", set())    # nicht aufgelöste Verweise je Test neu
    return fake


@pytest.fixture(autouse=True)
def _no_real_ollama(monkeypatch):
    """2026-11-12: kein Test spricht das ECHTE Ollama an (Port 11434) — die Suite ließ sonst qwen2.5:7b geladen und
    hing vom Zustand dieses PCs ab. Für Tests wirkt Ollama wie „läuft nicht“. Der eine gewollte Live-Test
    (test_real_codegen_produces_applicable_patch) läuft nur mit TRINITY_LIVE_MODEL_TESTS=1."""
    import os
    import socket

    if os.environ.get("TRINITY_LIVE_MODEL_TESTS"):
        return
    real_connect = socket.socket.connect

    def connect(self, address):
        if isinstance(address, tuple) and len(address) >= 2 and address[1] == 11434:
            raise ConnectionRefusedError("Tests sprechen nie das echte Ollama an (conftest._no_real_ollama)")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
