"""Coding im Terminal (Nutzer-Auftrag 2026-11-11): Dateizugriff, Orchestrator + Rollen, Werkzeuge, Rückfragen, CLI.

Kein echtes Modell, keine echte settings.json: Modelle sind Attrappen mit festem Drehbuch, Projekte liegen in tmp_path.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend import cli
from backend.agents import code_agent
from backend.services import file_access


def settings_for(folder: Path, write=True, cloud=False, roles=None) -> dict:
    s = {"local_llm": {"primary_model": "qwen2.5:7b"},
         "file_access": {"folders": [{"path": str(folder), "write": write, "cloud": cloud}]}}
    if roles:
        s["code_agent"] = {"roles": roles}
    return s


class FakeLocal:
    """Antwortet je Rolle (am System-Prompt erkannt) mit dem nächsten Eintrag ihres Drehbuchs."""

    def __init__(self, script: dict[str, list], models=("qwen2.5:7b",), fail=()):
        self.script = {k: list(v) for k, v in script.items()}
        self.models, self.fail, self.calls = list(models), set(fail), []

    def health(self):
        return {"models": self.models}

    def ask(self, model, system, messages, **kw):
        self.calls.append((model, system[:40]))
        if model in self.fail:
            raise RuntimeError("kaputt")
        role = "orchestrator" if "Orchestrator" in system else system.split("Your role: ")[1].split(".")[0]
        reply = self.script[role].pop(0)
        reply = reply if isinstance(reply, str) else json.dumps(reply)
        if kw.get("on_chunk"):                                  # wie Ollama im Stream: in Bruchstücken
            for at in range(0, len(reply), 3):
                kw["on_chunk"](reply[at:at + 3])
        return reply


class FakeCloud:
    def __init__(self):
        self.calls = []

    def is_usable(self, provider):
        return provider == "openrouter"

    def call_sync(self, provider, model, messages, system, *a, **kw):
        self.calls.append((provider, model, kw.get("task_type")))
        return {"text": json.dumps({"action": "done", "answer": "aus der Cloud"})}


def session(tmp_path, local, confirm=lambda r: True, cloud=None, **rule):
    events = []
    s = code_agent.CodeSession(tmp_path, settings_for(tmp_path, **rule), local, cloud, confirm=confirm,
                               emit=events.append)
    return s, events


# ---------------------------------------------------------------------- Dateizugriff
def test_folder_rules_inherit_and_refuse_dangerous_folders(tmp_path):
    sub = tmp_path / "a" / "b"
    sub.mkdir(parents=True)
    s = settings_for(tmp_path, write=False)
    s["file_access"]["folders"].append({"path": str(tmp_path / "a"), "write": True, "cloud": True})
    rule = file_access.rule_for(s, sub)
    assert rule.path == (tmp_path / "a").resolve() and rule.write and rule.cloud      # nächster Elternordner gewinnt
    assert file_access.rule_for(s, tmp_path.parent) is None
    assert file_access.forbidden_reason(Path(tmp_path.anchor))                         # Laufwerkswurzel
    assert file_access.forbidden_reason(Path.home())
    assert file_access.forbidden_reason(file_access.PROJECT_ROOT / "config")
    assert file_access.add_patch({}, Path.home(), True, True)[0] is None
    patch, _ = file_access.add_patch(s, tmp_path, True, False)
    assert {"path": str(tmp_path.resolve()), "write": True, "cloud": False} in patch["file_access"]["folders"]
    assert file_access.remove_patch(s, tmp_path)[0]["file_access"]["folders"] == [
        {"path": str((tmp_path / "a").resolve()), "write": True, "cloud": True}]


def test_secret_files_are_never_read(tmp_path):
    for name in (".env", ".env.local", "server.pem", "id_rsa", "ws_token"):
        assert file_access.is_secret_file(tmp_path / name)
    assert file_access.is_secret_file(file_access.PROJECT_ROOT / "config" / "settings.json")
    assert not file_access.is_secret_file(file_access.PROJECT_ROOT / "config" / "settings.example.json")
    assert not file_access.is_secret_file(tmp_path / "app.py")


# ---------------------------------------------------------------------- Agent
def test_orchestrator_plans_roles_and_the_change_needs_a_yes(tmp_path):
    (tmp_path / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    local = FakeLocal({
        "orchestrator": [{"schritte": [{"rolle": "aendern", "auftrag": "Fehler in add beheben"},
                                       {"rolle": "pruefen", "auftrag": "Änderung prüfen"}]},
                         "Fertig: add rechnet jetzt richtig (app.py)."],
        "aendern": [{"action": "read", "path": "app.py"},
                    {"action": "replace", "path": "app.py", "old": "a - b", "new": "a + b"},
                    {"action": "done", "answer": "app.py korrigiert"}],
        "pruefen": [{"action": "read", "path": "app.py"}, {"action": "done", "answer": "passt"}],
    })
    asked = []
    s, events = session(tmp_path, local, confirm=lambda r: asked.append(r) or True)
    result = s.run("Die Funktion add rechnet falsch")
    assert (tmp_path / "app.py").read_text(encoding="utf-8").endswith("return a + b\n")
    assert [r["kind"] for r in asked] == ["write"] and "+    return a + b" in asked[0]["diff"]
    assert result["changed"] == ["app.py"] and result["answer"].startswith("Fertig")
    assert [e["role"] for e in events if e["kind"] == "step"] == ["aendern", "pruefen"]
    assert s.undo().startswith("app.py") and "a - b" in (tmp_path / "app.py").read_text(encoding="utf-8")


def test_no_means_no_and_reading_only_folders_never_change(tmp_path):
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    script = {"orchestrator": [{"schritte": [{"rolle": "aendern", "auftrag": "x auf 2"}]}],
              "aendern": [{"action": "write", "path": "app.py", "content": "x = 2\n"}, {"action": "done", "answer": "ok"}]}
    s, _ = session(tmp_path, FakeLocal(script), confirm=lambda r: False)
    s.run("x auf 2 setzen")
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "x = 1\n"
    asked = []
    s, _ = session(tmp_path, FakeLocal(script), confirm=lambda r: asked.append(r) or True, write=False)
    s.run("x auf 2 setzen")
    assert asked == [] and (tmp_path / "app.py").read_text(encoding="utf-8") == "x = 1\n"


def test_tools_stay_inside_the_project_and_skip_secrets_and_dangerous_commands(tmp_path):
    (tmp_path / ".env").write_text("TOKEN=geheim", encoding="utf-8")
    s, _ = session(tmp_path, FakeLocal({}))
    with pytest.raises(code_agent.CodeAgentError):
        s._path("../draussen.txt")
    with pytest.raises(code_agent.CodeAgentError):
        s._path(".env")
    assert "geheim" not in s._search({"pattern": "TOKEN"})
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    assert s._path(f"{tmp_path.name}/app.py") == (tmp_path / "app.py").resolve()    # Modell setzt den Ordnernamen davor
    assert s._path(".\\app.py") == (tmp_path / "app.py").resolve()
    asked = []
    s.confirm = lambda r: asked.append(r) or True
    assert "nie aus" in s._run({"command": "git push origin main"}) and asked == []
    assert "nie aus" in s._run({"command": "rd /s /q C:\\"})


def test_explaining_role_cannot_write(tmp_path):
    script = {"orchestrator": [{"schritte": [{"rolle": "erklaeren", "auftrag": "Was macht app.py?"}]}],
              "erklaeren": [{"action": "write", "path": "app.py", "content": "kaputt"},
                            {"action": "done", "answer": "app.py ist leer"}]}
    s, _ = session(tmp_path, FakeLocal(script))
    assert s.run("Was macht app.py?")["answer"] == "app.py ist leer"
    assert not (tmp_path / "app.py").exists()


def test_chain_falls_back_and_cloud_only_where_the_folder_allows(tmp_path):
    roles = {"orchestrator": ["ollama:qwen2.5:7b"],
             "erklaeren": ["openrouter:poolside/laguna-s-2.1:free", "ollama:fehlt:1b", "ollama:qwen2.5:7b"]}
    script = {"orchestrator": [{"schritte": [{"rolle": "erklaeren", "auftrag": "erkläre"}]}] * 2,
              "erklaeren": [{"action": "done", "answer": "lokal"}]}
    cloud = FakeCloud()
    local = FakeLocal(script)
    s = code_agent.CodeSession(tmp_path, settings_for(tmp_path, cloud=False, roles=roles), local, cloud,
                               confirm=lambda r: True, emit=lambda e: None)
    assert s.run("erkläre")["answer"] == "lokal" and cloud.calls == []         # Cloud gesperrt, fehlendes Modell übersprungen
    s = code_agent.CodeSession(tmp_path, settings_for(tmp_path, cloud=True, roles=roles), FakeLocal(script), cloud,
                               confirm=lambda r: True, emit=lambda e: None)
    result = s.run("erkläre")
    assert result["answer"] == "aus der Cloud" and cloud.calls == [("openrouter", "poolside/laguna-s-2.1:free", "code")]
    local = FakeLocal({"orchestrator": [{"schritte": [{"rolle": "erklaeren", "auftrag": "x"}]}],
                       "erklaeren": [{"action": "done", "answer": "vom Ersatz"}]}, models=("a:1", "qwen2.5:7b"), fail={"a:1"})
    s = code_agent.CodeSession(tmp_path, settings_for(tmp_path, roles={"erklaeren": ["ollama:a:1", "ollama:qwen2.5:7b"]}),
                               local, None, confirm=lambda r: True, emit=lambda e: None)
    assert s.run("x")["answer"] == "vom Ersatz"                                 # Hierarchie: nächstes Modell


def test_no_access_and_role_settings(tmp_path):
    with pytest.raises(code_agent.CodeAgentError):
        code_agent.CodeSession(tmp_path, {}, FakeLocal({}), None, confirm=lambda r: True, emit=lambda e: None)
    patch, _ = code_agent.roles_patch("aendern", ["ollama:qwen2.5-coder:14b", "openrouter:poolside/laguna-s-2.1:free"])
    assert patch == {"code_agent": {"roles": {"aendern": ["ollama:qwen2.5-coder:14b",
                                                         "openrouter:poolside/laguna-s-2.1:free"]}}}
    assert code_agent.roles_patch("chef", ["ollama:x"])[0] is None
    assert code_agent.roles_patch("aendern", ["nur-modell"])[0] is None
    assert code_agent.chains({"code_agent": {"roles": {"pruefen": "ollama:a, groq:b"}}})["pruefen"] == ["ollama:a", "groq:b"]


def test_unparseable_plan_falls_back_to_one_step(tmp_path):
    script = {"orchestrator": ["kein json"], "erklaeren": [{"action": "done", "answer": "so"}]}
    s, events = session(tmp_path, FakeLocal(script))
    assert s.run("Was macht main.py?")["answer"] == "so"
    assert [e["steps"][0]["rolle"] for e in events if e["kind"] == "plan"] == ["erklaeren"]


# ---------------------------------------------------------------------- Terminal
class FakeWS:
    def __init__(self, incoming):
        self.incoming, self.sent = list(incoming), []

    def send(self, text):
        self.sent.append(json.loads(text))

    def recv(self, timeout=None):
        if not self.incoming:
            raise TimeoutError
        return json.dumps(self.incoming.pop(0))


def test_cli_shows_the_diff_asks_and_reports(monkeypatch, capsys, tmp_path):
    client = cli.Client.__new__(cli.Client)
    client.cwd, client.interactive, client.session = tmp_path, True, "s1"
    client.ws = FakeWS([
        {"type": "state", "state": "idle"},                                     # fremde Nachrichten: übergehen
        {"type": "code_event", "session": "s1", "kind": "tool", "action": "read", "detail": "app.py"},
        {"type": "code_confirm_request", "session": "s1", "id": "r1", "kind": "write", "path": "app.py",
         "diff": "--- a/app.py\n+++ b/app.py\n-x = 1\n+x = 2\n"},
        {"type": "code_done", "session": "s1", "ok": True, "answer": "Erledigt.", "models": ["ollama:qwen2.5:7b"],
         "seconds": 3.0},
    ])
    monkeypatch.setattr("builtins.input", lambda prompt="": "j")
    assert client.run_task("x auf 2") is True
    out = capsys.readouterr().out
    assert "lese app.py" in out and "+x = 2" in out and "Erledigt." in out
    sent = dict(client.ws.sent[0])
    assert set(sent.pop("env")) <= {"PATH", "VIRTUAL_ENV"}                      # Befehle laufen mit dem PATH des Terminals
    assert sent == {"type": "code_start", "session": "s1", "cwd": str(tmp_path), "task": "x auf 2"}
    assert client.ws.sent[1] == {"type": "code_confirm", "id": "r1", "ok": True}


def test_cli_without_terminal_input_says_no(tmp_path):
    client = cli.Client.__new__(cli.Client)
    client.cwd, client.interactive, client.session = tmp_path, False, "s1"
    client.ws = FakeWS([])
    client.confirm({"id": "r9", "kind": "run", "command": "pytest"})
    assert client.ws.sent == [{"type": "code_confirm", "id": "r9", "ok": False}]


def test_code_start_returns_at_once_so_the_terminal_can_answer_questions(tmp_path, monkeypatch):
    """Befund 2026-11-11 (echt): wartete der Handler auf den Auftrag, kam das „j“ der Rückfrage erst danach an."""
    import asyncio
    import threading
    import time as _time
    from types import SimpleNamespace

    from backend import main as trinity_main

    started, release = threading.Event(), threading.Event()

    class SlowSession:
        def __init__(self, root, *a, **kw):
            self.root, self.cancel = Path(root).resolve(), threading.Event()

        def run(self, task):
            started.set()
            release.wait(5)
            return {"answer": "fertig", "changed": [], "commands": [], "models": ["ollama:x"], "seconds": 0}

    monkeypatch.setattr(code_agent, "CodeSession", SlowSession)
    monkeypatch.setattr(trinity_main.self_optimize, "log_interaction", lambda *a, **kw: None)
    sent = []

    async def reply(ws, message):
        sent.append(message)

    core = SimpleNamespace(settings={}, local=None, cloud=None, _code_confirm_fn=lambda ws, sid: None,
                           _code_send=lambda ws, message: sent.append(message), _setup_behavior=lambda: {}, _reply=reply)
    asyncio.run(asyncio.wait_for(trinity_main.TrinityCore._ws_code_start(
        core, object(), {"session": "s", "cwd": str(tmp_path), "task": "t"}), timeout=2))
    assert started.wait(2) and not any(m.get("type") == "code_done" for m in sent)
    release.set()
    end = _time.monotonic() + 5
    while not any(m.get("type") == "code_done" for m in sent) and _time.monotonic() < end:
        _time.sleep(0.05)
    assert [m["answer"] for m in sent if m.get("type") == "code_done"] == ["fertig"]


def test_security_review_symlinks_control_chars_and_revoked_access(tmp_path):
    """Security-Review 2026-11-11: Suche folgt keiner Verknüpfung hinaus, Steuerzeichen nie, entzogene Freigabe sofort."""
    import os

    outside = tmp_path / "draussen"
    outside.mkdir()
    (outside / "geheim.txt").write_text("PASSWORT=123", encoding="utf-8")
    project = tmp_path / "projekt"
    project.mkdir()
    link = project / "link"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except OSError:
        link = None                                    # ohne Symlink-Recht: nur der Rest
    s, _ = session(project, FakeLocal({}))
    if link is not None:
        assert "PASSWORT" not in s._search({"pattern": "PASSWORT"})
    asked = []
    s.confirm = lambda r: asked.append(r) or True
    assert "Steuerzeichen" in s._run({"command": "echo ok\x1b[2K\rdir"}) and asked == []
    assert "Steuerzeichen" in s._run({"command": "dir\ndel /q x"}) and asked == []
    assert cli._clean("echo\x1b[2Kx\r") == "echo\\x1b[2Kx\\x0d"
    s.settings["file_access"]["folders"] = []         # im HUD entzogen
    with pytest.raises(code_agent.CodeAgentError):
        s.run("x")
    with pytest.raises(code_agent.CodeAgentError):
        s._change(project / "a.py", "x = 1\n")


# ---------------------------------------------------------------------------
# 2026-11-12 (Übergabe 11.11., Punkt 11): Antwort läuft live mit, die Sitzung übersteht das Terminal
# ---------------------------------------------------------------------------
def test_answer_stream_passes_only_the_answer_text_with_escapes_resolved():
    out = []
    stream = code_agent.AnswerStream(out.append)
    raw = json.dumps({"action": "done", "answer": 'Zeile 1\n„Zitat“ mit "Anführung" und \\ Pfad', "x": "nie"})
    for at in range(0, len(raw), 2):
        stream.feed(raw[at:at + 2])
    assert "".join(out) == 'Zeile 1\n„Zitat“ mit "Anführung" und \\ Pfad'
    quiet = []
    code_agent.AnswerStream(quiet.append).feed(json.dumps({"action": "read", "path": "app.py"}))
    assert quiet == []


def test_answers_run_live_and_the_session_survives_a_new_terminal(tmp_path):
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    first, events = session(tmp_path, FakeLocal({
        "orchestrator": [{"schritte": [{"rolle": "erklaeren", "auftrag": "app.py erklären"}]}],
        "erklaeren": [{"action": "read", "path": "app.py"}, {"action": "done", "answer": "app.py setzt x auf 1."}]}))
    result = first.run("Was macht app.py?")
    assert "".join(e["text"] for e in events if e["kind"] == "token") == result["answer"] == "app.py setzt x auf 1."
    local = FakeLocal({"orchestrator": [{"schritte": [{"rolle": "erklaeren", "auftrag": "nochmal"}]}],
                       "erklaeren": [{"action": "done", "answer": "Wie gesagt."}]})
    second, _ = session(tmp_path, local)                         # neues Terminal, derselbe Ordner
    assert second.history == [("Was macht app.py?", "app.py setzt x auf 1.")]
    other, _ = session(tmp_path / "sub", local) if (tmp_path / "sub").mkdir() is None else (None, None)
    assert other.history == []                                   # anderer Ordner: eigene Sitzung
    assert "vergessen" in second.forget() and second.history == []
    assert session(tmp_path, local)[0].history == []


def test_cli_prints_the_live_answer_once(capsys, tmp_path):
    client = cli.Client.__new__(cli.Client)
    client.cwd, client.interactive, client.session = tmp_path, True, "s1"
    client.ws = FakeWS([
        {"type": "code_event", "session": "s1", "kind": "tool", "action": "read", "detail": "app.py"},
        {"type": "code_event", "session": "s1", "kind": "token", "text": "app.py setzt "},
        {"type": "code_event", "session": "s1", "kind": "token", "text": "x auf 1.\x1b[2J"},
        {"type": "code_done", "session": "s1", "ok": True, "answer": "app.py setzt x auf 1.\\x1b[2J", "models": [],
         "seconds": 1.0},
    ])
    assert client.run_task("Was macht app.py?") is True
    out = capsys.readouterr().out
    assert out.count("app.py setzt x auf 1.") == 1 and "\x1b[2J" not in out and "\\x1b[2J" in out and "Keine Datei geändert." in out
