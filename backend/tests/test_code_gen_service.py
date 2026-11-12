"""Tests für CodeGenService. Die meisten mit gemocktem ModelRouter (schnell,
deterministisch); ein echter End-to-End-Test ganz unten beweist, dass die
Pipeline wirklich funktionierenden Code über das reale lokale
qwen2.5-coder:14b erzeugt — die Kernbehauptung von Zieldatei Block 5.

2026-09-19 komplett auf den neuen Funktions-Ersetzungs-Ansatz umgestellt
(siehe code_gen_service.py Moduldoc) — die alten Diff-Halluzinations-Tests
(geleakte Zeilennummern, falsche Hunk-Header-Zahlen, abweichender Hunk-
Kontext) sind gegenstandslos geworden: das Modell schreibt keinen Diff mehr
selbst, `difflib` berechnet ihn mechanisch aus echtem alten/neuen Inhalt."""
from __future__ import annotations

import os
import subprocess
from unittest.mock import MagicMock

import pytest

from backend.services import code_gen_service as cgs
from backend.services import token_log
from backend.services.code_gen_service import SYSTEM_PROMPT, CodeGenService


@pytest.fixture(autouse=True)
def isolated_token_log(tmp_path_factory, monkeypatch):
    """Der echte E2E-Test unten ruft absichtlich das reale lokale Ollama auf
    (siehe Moduldoc) — LocalLLMService.ask() loggt das seit Zieldatei 9.2.9
    nach logs/tokens.json. Isoliert, damit Testläufe die echte Kosten-
    Report-Grundlage nicht verfälschen (real so passiert, siehe STATUS.md
    Phase 9, bevor dieser Fixture ergänzt wurde) — der Ollama-Call selbst
    bleibt unverändert echt."""
    monkeypatch.setattr(token_log, "TOKENS_PATH", tmp_path_factory.mktemp("tokens") / "tokens.json")
    yield


@pytest.fixture
def target_file(tmp_path, monkeypatch):
    monkeypatch.setattr(cgs, "PROJECT_ROOT", tmp_path)
    path = tmp_path / "backend" / "services" / "foo.py"
    path.parent.mkdir(parents=True)
    path.write_text("def foo():\n    return 1\n", encoding="utf-8")
    return path


def make_suggestion(target="backend/services/foo.py"):
    return {
        "description": "foo() soll 2 statt 1 zurückgeben",
        "rationale": "Test",
        "target_files": [target],
    }


def test_generate_patch_replaces_existing_function(target_file):
    router = MagicMock()
    router.ask.return_value = {"text": 'FUNKTION: foo\ndef foo():\n    return 2\n'}
    svc = CodeGenService(router)
    result = svc.generate_patch(make_suggestion())
    assert result["ok"] is True
    assert "-    return 1" in result["patch_text"]
    assert "+    return 2" in result["patch_text"]
    assert "--- a/backend/services/foo.py" in result["patch_text"]
    assert "+++ b/backend/services/foo.py" in result["patch_text"]
    assert router.ask.call_args.kwargs.get("task_type") == "code"
    # STATUS.md "Bekannte Probleme": Codegen-Antwort braucht auf der
    # Referenz-Hardware manchmal deutlich länger als der 40s-Chat-Standard.
    assert router.ask.call_args.kwargs.get("extended_timeout") is True


def test_generate_patch_strips_markdown_fence(target_file):
    router = MagicMock()
    router.ask.return_value = {"text": 'FUNKTION: foo\n```python\ndef foo():\n    return 2\n```'}
    svc = CodeGenService(router)
    result = svc.generate_patch(make_suggestion())
    assert result["ok"] is True
    assert "```" not in result["patch_text"]
    assert "+    return 2" in result["patch_text"]


def test_generate_patch_appends_new_function_when_not_found(target_file):
    """Additiver Fall (seit heute auch der von self_optimize.py bevorzugte
    Vorschlagstyp, siehe dortigen Prompt-Kommentar) — die Funktion existiert
    noch nicht, wird ans Dateiende angehängt statt etwas zu ersetzen."""
    router = MagicMock()
    router.ask.return_value = {"text": "FUNKTION: bar\ndef bar():\n    return 3\n"}
    svc = CodeGenService(router)
    result = svc.generate_patch(make_suggestion())
    assert result["ok"] is True
    assert "+def bar():" in result["patch_text"]
    assert "+    return 3" in result["patch_text"]
    # bestehender Code bleibt unangetastet (kein "-def foo" im Diff)
    assert "-def foo():" not in result["patch_text"]


def test_generate_patch_rejects_missing_function_header(target_file):
    router = MagicMock()
    router.ask.return_value = {"text": "Klar, ich ändere das für dich!"}
    svc = CodeGenService(router)
    result = svc.generate_patch(make_suggestion())
    assert result["ok"] is False
    assert result["error"]


def test_generate_patch_rejects_invalid_python_result(target_file):
    """Regel 4/5: eine kaputte Datei darf nie als vermeintlich gültiger
    Patch zurückgegeben werden — compile() fängt das ab, bevor irgendein
    git apply überhaupt versucht wird."""
    router = MagicMock()
    router.ask.return_value = {"text": "FUNKTION: foo\ndef foo(:\n    return 2\n"}
    svc = CodeGenService(router)
    result = svc.generate_patch(make_suggestion())
    assert result["ok"] is False
    assert "Python" in result["error"]


def test_generate_patch_rejects_no_op_result(target_file):
    router = MagicMock()
    router.ask.return_value = {"text": "FUNKTION: foo\ndef foo():\n    return 1\n"}
    svc = CodeGenService(router)
    result = svc.generate_patch(make_suggestion())
    assert result["ok"] is False


def test_generate_patch_rejects_multiple_target_files(target_file):
    router = MagicMock()
    svc = CodeGenService(router)
    result = svc.generate_patch({
        "description": "x", "rationale": "y",
        "target_files": ["backend/services/foo.py", "backend/services/bar.py"],
    })
    assert result["ok"] is False
    router.ask.assert_not_called()


def test_generate_patch_fails_cleanly_on_missing_target_file(tmp_path, monkeypatch):
    monkeypatch.setattr(cgs, "PROJECT_ROOT", tmp_path)
    router = MagicMock()
    svc = CodeGenService(router)
    result = svc.generate_patch(make_suggestion("backend/services/does_not_exist.py"))
    assert result["ok"] is False
    router.ask.assert_not_called()


def test_generate_patch_never_raises_on_router_exception(target_file):
    router = MagicMock()
    router.ask.side_effect = RuntimeError("Ollama down")
    svc = CodeGenService(router)
    result = svc.generate_patch(make_suggestion())
    assert result["ok"] is False
    assert "Ollama down" in result["error"]


def test_generate_patch_includes_prior_error_for_repair_attempt(target_file):
    router = MagicMock()
    router.ask.return_value = {"text": "FUNKTION: foo\ndef foo():\n    return 2\n"}
    svc = CodeGenService(router)
    svc.generate_patch(make_suggestion(), prior_error="Ergebnis ist kein gültiges Python: invalid syntax")
    sent_prompt = router.ask.call_args[0][1][0]["content"]
    assert "invalid syntax" in sent_prompt


# ----------------------------------------------------------------------
# _replace_function() / _make_diff() direkt — die neuen Kernmechanismen
# (siehe Moduldoc: ast-Zeilenbereich statt Diff-Zeilennummern-Rechnerei)
# ----------------------------------------------------------------------
def test_replace_function_preserves_surrounding_code():
    source = "def a():\n    return 1\n\n\ndef b():\n    return 2\n\n\ndef c():\n    return 3\n"
    new_source = cgs.CodeGenService._replace_function(source, "b", "def b():\n    return 99\n")
    assert "def a():\n    return 1" in new_source
    assert "def b():\n    return 99" in new_source
    assert "def c():\n    return 3" in new_source
    assert "return 2" not in new_source


def test_replace_function_handles_methods_inside_class():
    source = "class Foo:\n    def bar(self):\n        return 1\n\n    def baz(self):\n        return 2\n"
    new_source = cgs.CodeGenService._replace_function(
        source, "bar", "    def bar(self):\n        return 42\n"
    )
    compile(new_source, "<test>", "exec")  # muss weiterhin gültiges Python sein
    assert "return 42" in new_source
    assert "def baz(self):\n        return 2" in new_source


def test_replace_function_raises_syntax_error_on_broken_result():
    with pytest.raises(SyntaxError):
        cgs.CodeGenService._replace_function("def a():\n    return 1\n", "a", "def a(:\n    return 2\n")


def test_make_diff_is_git_apply_compatible(tmp_path):
    """Der von difflib erzeugte Diff muss ein echtes `git apply --check`
    bestehen — nicht nur oberflächlich wie ein Diff aussehen."""
    from backend.services.git_workspace_service import _run

    old = "def a():\n    return 1\n"
    new = "def a():\n    return 2\n"
    diff = cgs.CodeGenService._make_diff("foo.py", old, new)

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / "foo.py").write_text(old, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    patch_file = tmp_path / "candidate.patch"
    patch_file.write_text(diff, encoding="utf-8")
    ok, detail = _run(["apply", "--check", str(patch_file)], tmp_path)
    assert ok, detail


# ----------------------------------------------------------------------
# Echter End-to-End-Test gegen das reale, lokal laufende qwen2.5-coder:14b
# (siehe backend/services/local_llm_service.py + model_router.py) — beweist
# die Kernbehauptung von Block 5: Trinity kann über das lokale Modell
# tatsächlich anwendbaren Code-Änderungen erzeugen. Wird übersprungen, wenn
# Ollama gerade nicht erreichbar ist (z.B. CI ohne GPU), statt die ganze
# Suite rot zu machen.
# ----------------------------------------------------------------------
def _ollama_available() -> bool:
    from backend.services.local_llm_service import LocalLLMService

    return LocalLLMService({"local_llm": {}}).is_reachable()


@pytest.mark.timeout(90)
@pytest.mark.skipif(bool(os.environ.get("TRINITY_SKIP_LIVE_MODEL_TESTS")),
                    reason="Selbstentwicklungs-Prüfung: testet den Kandidaten-Code, nicht das Modell")
@pytest.mark.skipif(not os.environ.get("TRINITY_LIVE_MODEL_TESTS") or not _ollama_available(),
                    reason="Live-Test gegen das echte Ollama: nur mit TRINITY_LIVE_MODEL_TESTS=1 und laufendem Server")
def test_real_codegen_produces_applicable_patch(tmp_path, monkeypatch):
    from backend.services.config import load_settings
    from backend.services.git_workspace_service import _run
    from backend.services.llm_service import LLMService
    from backend.services.local_llm_service import LocalLLMService
    from backend.services.model_router import ModelRouter

    monkeypatch.setattr(cgs, "PROJECT_ROOT", tmp_path)
    target = tmp_path / "backend" / "services" / "greet.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        'def greet(name):\n    """Gibt einen Gruß zurück."""\n    return "Hallo " + name\n',
        encoding="utf-8",
    )

    settings = load_settings()
    # Dieser Test prüft die Codegen gegen ein ECHTES Ollama — nicht den RAM-
    # Schutz. Ohne diese Zeile hängt das Ergebnis vom freien Arbeitsspeicher der
    # Testmaschine ab (settings.example.json aktiviert den Guard; ein noch
    # geladenes 14B-Modell aus einem früheren Lauf belegt ~9 GB und lässt ihn
    # das Laden des Coder-Modells zu Recht blockieren). Der Guard hat eigene Tests.
    settings.setdefault("memory_guard", {})["enabled"] = False
    router = ModelRouter(settings, LLMService(settings), LocalLLMService(settings))
    svc = CodeGenService(router)

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    suggestion = {
        "description": "Füge ein Ausrufezeichen ans Ende des Grußes an",
        "rationale": "Test des echten Codegen-Pfads",
        "target_files": ["backend/services/greet.py"],
    }
    patch_file = tmp_path / "candidate.patch"

    # Genau der Zwei-Versuche-Ablauf, den self_dev_orchestrator.py später
    # produktiv fährt: ein Versuch kann formatgültig, aber inhaltlich ein
    # No-Op sein (real beobachtet) — der echte Fehler geht als Reparatur-
    # Hinweis in einen zweiten Versuch.
    result = svc.generate_patch(suggestion)
    if not result["ok"]:
        retry = svc.generate_patch(suggestion, prior_error=result["error"])
        assert retry["ok"], retry.get("error")
        result = retry

    patch_file.write_text(result["patch_text"], encoding="utf-8")
    ok, detail = _run(["apply", "--check", str(patch_file)], tmp_path)
    # Der neue Ansatz erzeugt den Diff mechanisch aus echtem Dateiinhalt
    # (siehe Moduldoc) — ein von CodeGenService als 'ok' gemeldetes
    # Ergebnis MUSS jetzt zuverlässig anwendbar sein, kein Skip-Pfad mehr
    # für einen formatgültigen, aber nicht anwendbaren Diff nötig.
    assert ok, detail


# ----------------------------------------------------------------------
# C2 (2026-09-26) — Bausteine METHODE/EINTRAG/IMPORT, Einrückung, Übersicht großer Dateien
# ----------------------------------------------------------------------
CLASS_SOURCE = (
    'import os\n\nTABELLE = {\n    "größe": ["a"],\n    "b": ["c"]\n}\n\n\n'
    "class Foo:\n    \"\"\"Doku.\"\"\"\n\n    def bar(self):\n        return 1\n\n\ndef frei():\n    return 0\n"
)


def _apply(raw):
    return CodeGenService._apply_blocks(CLASS_SOURCE, CodeGenService._parse_blocks(raw))


def test_a_new_method_lands_inside_its_class_even_without_indentation():
    """Echt gemessen vor C2: eine neue Methode landete als lose Funktion am Dateiende."""
    new = _apply("METHODE: Foo.neu\ndef neu(self) -> int:\n    return 2\n")
    assert "    def neu(self) -> int:\n        return 2\n" in new
    namespace = {}
    exec(compile(new, "<t>", "exec"), namespace)
    assert namespace["Foo"]().neu() == 2 and namespace["frei"]() == 0


def test_a_method_whose_first_line_lost_its_indentation_is_repaired():
    """Echt gemessen vor C2: „unindent does not match any outer indentation level“."""
    new = _apply("METHODE: Foo.bar\ndef bar(self):\n        return 42\n")
    assert "    def bar(self):\n        return 42\n" in new and "return 1" not in new
    new = _apply("FUNKTION: bar\n    def bar(self):\n        return 7\n")
    assert "    def bar(self):\n        return 7\n" in new


def test_a_dict_entry_is_added_with_the_missing_comma_even_after_umlauts():
    new = _apply('EINTRAG: TABELLE\n"neu": ["x", "y"]\n')
    assert '    "b": ["c"],\n    "neu": ["x", "y"],\n}' in new
    namespace = {}
    exec(compile(new, "<t>", "exec"), namespace)
    assert namespace["TABELLE"] == {"größe": ["a"], "b": ["c"], "neu": ["x", "y"]}
    # so real von qwen2.5-coder geliefert (2026-09-26) und eindeutig gemeint:
    for variant in ('{"neu": ["x", "y"]}', '`"neu": ["x", "y"]`', 'TABELLE["neu"] = ["x", "y"]'):
        assert '    "neu": ["x", "y"],\n}' in _apply(f"EINTRAG: TABELLE\n{variant}\n"), variant
    with pytest.raises(ValueError, match="schon"):
        _apply('EINTRAG: TABELLE\n"b": ["z"]\n')
    with pytest.raises(ValueError, match="gibt es"):
        _apply('EINTRAG: FEHLT\n"b": ["z"]\n')


def test_a_dict_or_class_name_copied_from_the_prompt_example_falls_back_to_the_named_one():
    """Real gemessen: das Modell schrieb „EINTRAG: TABELLE“ (der Name aus dem Prompt-Beispiel)."""
    source = CLASS_SOURCE.replace("TABELLE", "_LABELS")
    new = CodeGenService._apply_blocks(source, CodeGenService._parse_blocks('EINTRAG: TABELLE\n"neu": ["x"]\n'),
                                       {"_LABELS", "xai"})
    assert '    "neu": ["x"],\n}' in new
    new = CodeGenService._apply_blocks(source, CodeGenService._parse_blocks(
        "METHODE: Orchestrator.neu\ndef neu(self):\n    return 1\n"), set())
    assert "    def neu(self):" in new                          # die einzige Klasse der Datei
    with pytest.raises(ValueError, match="gibt es"):
        CodeGenService._apply_blocks(source, CodeGenService._parse_blocks('EINTRAG: TABELLE\n"neu": 1\n'), set())


def test_entries_listed_without_commas_are_repaired():
    new = _apply('EINTRAG: TABELLE\n"neu": ["x"]\n"noch": ["y"]\n')
    namespace = {}
    exec(compile(new, "<t>", "exec"), namespace)
    assert namespace["TABELLE"]["neu"] == ["x"] and namespace["TABELLE"]["noch"] == ["y"]


def test_an_import_goes_after_the_last_import_and_only_once():
    new = _apply("IMPORT: import random\n")
    assert new.startswith("import os\nimport random\n")
    assert _apply("IMPORT: import os\n") == CLASS_SOURCE
    with pytest.raises(ValueError):
        _apply("IMPORT: print('kein import')\n")


def test_blocks_that_do_not_match_their_header_are_rejected():
    # Linie S Phase 3, Runde 2: der Code ist die Wahrheit — eine einzige Funktion unter falschem Namen
    # wird als das eingesetzt, was sie definiert (real, Laguna: „METHODE: weekly_report“ über format_tokens)
    new = _apply("FUNKTION: frei\ndef anders():\n    return 1\n")
    assert "def anders():" in new and "def frei():\n    return 0" in new
    with pytest.raises(ValueError, match="Klasse Fehlt"):                 # zwei Klassen, keine genannt
        CodeGenService._apply_blocks(CLASS_SOURCE + "\n\nclass Bar:\n    pass\n", CodeGenService._parse_blocks(
            "METHODE: Fehlt.x\ndef x(self):\n    return 1\n"))
    assert CodeGenService._parse_blocks("Klar, mache ich!") == []
    assert CodeGenService._parse_blocks("FUNKTION: foo()\ndef foo():\n    pass\n")[0][1] == "foo"
    assert CodeGenService._parse_blocks("FUNKTION: Foo.bar\ndef bar(self):\n    pass\n")[0][:2] == ("METHODE", "Foo.bar")


def test_a_new_intent_needs_three_blocks_in_one_answer(target_file):
    """Genau der Fall aus C1: Tabellen-Eintrag + Handler-Methode + Import."""
    target_file.write_text(CLASS_SOURCE, encoding="utf-8")
    router = MagicMock()
    router.ask.return_value = {"text": (
        'EINTRAG: TABELLE\n"wuerfeln": ["würfel"]\n\n'
        "METHODE: Foo.handle_wuerfeln\n```python\ndef handle_wuerfeln(self, text):\n"
        '    return f"Ich würfle: {random.randint(1, 6)}."\n```\n\nIMPORT: import random\n'
    )}
    result = CodeGenService(router).generate_patch(make_suggestion())
    assert result["ok"] is True, result["error"]
    patch = result["patch_text"]
    assert '+    "wuerfeln": ["würfel"],' in patch and "+import random" in patch
    assert "+    def handle_wuerfeln(self, text):" in patch


def test_a_large_file_is_sent_as_an_outline_with_the_named_parts_in_full(target_file):
    funcs = "\n\n".join(f'def f{i}(x):\n    """Tut {i}."""\n' + "    y = x  # Füllzeile, damit die Datei groß wird\n" * 40 + "    return y" for i in range(12))
    target_file.write_text("import os\n\n" + funcs + "\n", encoding="utf-8")
    assert len(target_file.read_text(encoding="utf-8")) > cgs.FULL_FILE_MAX_CHARS
    router = MagicMock()
    router.ask.return_value = {"text": "FUNKTION: f3\ndef f3(x):\n    return x + 1\n"}
    result = CodeGenService(router).generate_patch({"description": "f3 soll x + 1 liefern", "rationale": "r",
                                                    "target_files": ["backend/services/foo.py"]})
    prompt = router.ask.call_args[0][1][0]["content"]
    assert "Übersicht" in prompt and len(prompt) < 8000
    assert 'def f5(x):\n    """Tut 5."""\n    ...' in prompt                   # nur die Signatur
    assert prompt.count("    y = x") == 40                                       # f3 vollständig, sonst keine
    assert result["ok"] is True and "+    return x + 1" in result["patch_text"]


def test_a_new_function_with_self_becomes_a_method_of_the_named_class():
    """Real gemessen (C2): „FUNKTION: handle_wuerfeln / def handle_wuerfeln(self, text)“ landete lose am Dateiende."""
    source = CLASS_SOURCE + "\n\nclass Bar:\n    pass\n"
    new = CodeGenService._apply_blocks(source, CodeGenService._parse_blocks(
        "FUNKTION: neu\ndef neu(self):\n    return 5\n"), {"Foo", "neu"})
    namespace = {}
    exec(compile(new, "<t>", "exec"), namespace)
    assert namespace["Foo"]().neu() == 5 and "neu" not in namespace


def test_the_format_example_from_the_prompt_is_refused_as_an_answer():
    """Real gemessen (C2): für eine ganz andere Aufgabe kam wortwörtlich das Beispiel zurück."""
    with pytest.raises(ValueError, match="Format-Beispiel"):
        _apply('EINTRAG: TABELLE\n"neuer_schluessel": ["wert"]\n')
    with pytest.raises(ValueError, match="Format-Beispiel"):
        _apply("FUNKTION: berechne\ndef berechne(x):\n    return x * 2\n")


def test_only_unusable_model_answers_are_marked_for_a_second_try(target_file):
    router = MagicMock()
    router.ask.return_value = {"text": "Klar, mache ich!"}
    assert CodeGenService(router).generate_patch(make_suggestion())["retryable"] is True
    router.ask.return_value = {"text": "Entschuldige, ich habe gerade keine Verbindung zu Claude.", "source": "fallback"}
    assert CodeGenService(router).generate_patch(make_suggestion())["retryable"] is False   # nichts geantwortet
    router.ask.return_value = {"text": "FUNKTION: foo\ndef foo():\n    return 2\n"}
    assert CodeGenService(router).generate_patch(make_suggestion())["retryable"] is False    # Erfolg


def test_an_invented_import_is_refused_so_the_model_gets_a_second_chance(tmp_path):
    """Real gemessen (C2): ein neuer Handler importierte das erfundene backend.services.water_level —
    die Tests merkten es nicht, die Genehmigungsanfrage hätte kaputten Code angeboten."""
    (tmp_path / "backend" / "services").mkdir(parents=True)
    (tmp_path / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "backend" / "services" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "backend" / "services" / "config.py").write_text("def get(s, k):\n    return None\n", encoding="utf-8")

    def apply(raw):
        return CodeGenService._apply_blocks(CLASS_SOURCE, CodeGenService._parse_blocks(raw), {"Foo"}, tmp_path)

    method = "METHODE: Foo.pegel\ndef pegel(self):\n    {imp}\n    return 1\n"
    with pytest.raises(ValueError, match="water_level gibt es nicht"):
        apply(method.format(imp="from backend.services import water_level"))
    with pytest.raises(ValueError, match="hat kein nicht_da"):
        apply(method.format(imp="from backend.services.config import nicht_da"))
    with pytest.raises(ValueError, match="gibt es nicht"):
        apply(method.format(imp="import erfundenes_paket_xyz"))
    with pytest.raises(ValueError, match="gibt es nicht"):
        apply("IMPORT: import erfundenes_paket_xyz\n")
    for fine in ("import random", "from backend.services.config import get", "from backend.services import config"):
        assert "def pegel(self):" in apply(method.format(imp=fine)), fine


def test_invented_values_are_refused_but_existing_todos_do_not_count():
    """Real gemessen (C2): `pegelstand = "2.45 m über NN"  # Platzhalter-Wert` — jedes Mal eine falsche Auskunft."""
    with pytest.raises(ValueError, match="Platzhalter"):
        _apply('METHODE: Foo.pegel\ndef pegel(self):\n    wert = "2.45 m"  # Platzhalter-Wert\n    return wert\n')
    source = CLASS_SOURCE.replace("return 0", "return 0  # TODO später")
    new = CodeGenService._apply_blocks(source, CodeGenService._parse_blocks(
        "FUNKTION: frei\ndef frei():\n    return 1  # TODO später\n"))
    assert "return 1  # TODO später" in new


# ----------------------------------------------------------------------
# Linie S Phase 3 (2026-10-22) — Formfehler, die qwen2.5:7b im Basislauf tatsächlich lieferte
# ----------------------------------------------------------------------
def test_methode_for_a_module_function_is_treated_as_funktion():
    for header in ("METHODE: frei", "METHODE: Orchestrator.frei"):
        namespace = {}
        exec(compile(_apply(f"{header}\ndef frei():\n    return 9\n"), "<t>", "exec"), namespace)
        assert namespace["frei"]() == 9 and namespace["Foo"]().bar() == 1, header


def test_a_bare_methode_with_self_still_goes_into_the_class():
    namespace = {}
    exec(compile(CodeGenService._apply_blocks(CLASS_SOURCE, CodeGenService._parse_blocks(
        "METHODE: neu\ndef neu(self):\n    return 7\n"), {"Foo"}), "<t>", "exec"), namespace)
    assert namespace["Foo"]().neu() == 7 and "neu" not in namespace


def test_self_in_a_file_without_classes_is_dropped():
    source = "def a():\n    return 1\n"
    for raw in ("FUNKTION: neu\ndef neu(self, x):\n    return x\n", "METHODE: ?.neu\ndef neu(self, x):\n    return x\n"):
        namespace = {}
        exec(compile(CodeGenService._apply_blocks(source, CodeGenService._parse_blocks(raw)), "<t>", "exec"), namespace)
        assert namespace["neu"](3) == 3, raw
    namespace = {}
    exec(compile(CodeGenService._apply_blocks(source, CodeGenService._parse_blocks(
        "FUNKTION: leer\ndef leer(self):\n    return 4\n")), "<t>", "exec"), namespace)
    assert namespace["leer"]() == 4


def test_the_dict_example_asks_to_keep_the_value_type():
    assert "Text bleibt Text, Liste bleibt Liste" in SYSTEM_PROMPT



# ----------------------------------------------------------------------
# Linie S Phase 3, Runde 2 (2026-10-22): Format-Fehler von Kandidat B (Laguna S 2.1), echt gemessen
# ----------------------------------------------------------------------
TOKEN_SOURCE = (
    "PRICE_PER_M_INPUT = 3.0\n\n\ndef as_count(value):\n    return int(value)\n\n\n"
    "def weekly_report():\n    return {\"tokens\": as_count(5)}\n"
)


def _apply_to(source, raw, base=None, target=None):
    return CodeGenService._apply_blocks(source, CodeGenService._parse_blocks(raw), set(), base, target)


def test_two_functions_in_one_block_are_split():
    new = _apply_to(TOKEN_SOURCE, "METHODE: weekly_report\ndef _fmt(n):\n    return f\"{n}k\"\n\n"
                                  "def weekly_report():\n    return {\"tokens\": _fmt(as_count(5))}\n")
    namespace = {}
    exec(compile(new, "<t>", "exec"), namespace)
    assert namespace["weekly_report"]() == {"tokens": "5k"} and new.count("def weekly_report") == 1


def test_a_single_function_under_the_wrong_header_keeps_its_own_name():
    new = _apply_to(TOKEN_SOURCE, "METHODE: weekly_report\ndef format_tokens(n):\n    return str(n)\n")
    assert "def format_tokens(n):" in new and 'return {"tokens": as_count(5)}' in new


def test_entry_for_a_missing_dict_becomes_a_constant_only_when_another_block_uses_it():
    raw = ('EINTRAG: _GRENZEN\n10000: "k", 1000000: "M"\n\n'
           "FUNKTION: format_tokens\ndef format_tokens(n):\n    return _GRENZEN.get(n, str(n))\n")
    new = _apply_to(TOKEN_SOURCE, raw)
    assert new.index("_GRENZEN = {") < new.index("def as_count")       # bei den Konstanten, vor den Funktionen
    namespace = {}
    exec(compile(new, "<t>", "exec"), namespace)
    assert namespace["format_tokens"](10000) == "k"
    with pytest.raises(ValueError, match="gibt es"):                    # unbenutzt: eher ein vertippter Name
        _apply_to(TOKEN_SOURCE, 'EINTRAG: _GRENZEN\n10000: "k"\n')


def test_constant_assignments_existing_identical_or_bare_names_are_not_errors():
    raw = ("EINTRAG: PRICE_PER_M_INPUT\nPRICE_PER_M_INPUT = 3.0\n\nEINTRAG: PRICE_PER_M_INPUT\nPRICE_PER_M_INPUT\n\n"
           "FUNKTION: kosten\ndef kosten(n):\n    return n * PRICE_PER_M_INPUT\n")
    new = _apply_to(TOKEN_SOURCE, raw)
    assert new.count("PRICE_PER_M_INPUT = 3.0") == 1 and "def kosten(n):" in new
    with pytest.raises(ValueError, match="gibt es schon"):
        _apply_to(TOKEN_SOURCE, "EINTRAG: PRICE_PER_M_INPUT\nPRICE_PER_M_INPUT = 4.0\n\n"
                                "FUNKTION: kosten\ndef kosten(n):\n    return n * PRICE_PER_M_INPUT\n")
    new = _apply_to(TOKEN_SOURCE, "EINTRAG: RATE\nRATE = 2\n\nFUNKTION: doppelt\ndef doppelt(n):\n    return n * RATE\n")
    assert new.index("RATE = 2") < new.index("def as_count")


def test_two_file_change_imports_from_the_target_itself_and_skips_the_other_files_method(tmp_path):
    """Real (B, Stufe 4): für user_messages.py kamen budget_warning UND „METHODE: BudgetGuard.check_and_warn“
    mit `from backend.services.user_messages import budget_warning` — die Methode gehört nach budget_guard.py."""
    services = tmp_path / "backend" / "services"
    services.mkdir(parents=True)
    (tmp_path / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (services / "__init__.py").write_text("", encoding="utf-8")
    (services / "budget_guard.py").write_text("class BudgetGuard:\n    def check(self):\n        return None\n",
                                              encoding="utf-8")
    source = 'def ollama_down():\n    return "weg"\n'
    (services / "user_messages.py").write_text(source, encoding="utf-8")
    raw = ("FUNKTION: budget_warning\ndef budget_warning(pct):\n    return f\"Budget {pct} %\"\n\n"
           "METHODE: BudgetGuard.check_and_warn\ndef check_and_warn(self):\n"
           "    from backend.services.user_messages import budget_warning\n    return budget_warning(90)\n\n"
           "FUNKTION: budget_hint\ndef budget_hint():\n"
           "    from backend.services.user_messages import budget_warning\n    return budget_warning(1)\n")
    new = _apply_to(source, raw, tmp_path, "backend/services/user_messages.py")
    assert "def budget_warning(pct):" in new and "def budget_hint" in new and "check_and_warn" not in new
    with pytest.raises(ValueError, match="hat kein gibt_es_nicht"):
        _apply_to(source, "FUNKTION: x\ndef x():\n    from backend.services.user_messages import gibt_es_nicht\n"
                          "    return gibt_es_nicht()\n", tmp_path, "backend/services/user_messages.py")


def test_module_function_under_a_foreign_class_header_still_becomes_a_function(tmp_path):
    """Runde 1 bleibt: „METHODE: Orchestrator.weekly_report“ ohne self ist eine Modulfunktion — auch wenn es
    die Klasse Orchestrator in einer anderen Datei gibt, wird nichts übersprungen."""
    agents = tmp_path / "backend" / "agents"
    agents.mkdir(parents=True)
    (agents / "orchestrator.py").write_text("class Orchestrator:\n    pass\n", encoding="utf-8")
    new = _apply_to(TOKEN_SOURCE, "METHODE: Orchestrator.weekly_report\ndef weekly_report():\n    return {}\n",
                    tmp_path, "backend/services/token_log.py")
    assert "def weekly_report():\n    return {}" in new


def test_module_function_under_a_class_header_of_the_same_file_replaces_the_function():
    """Wirkungs-Benchmark 2026-10-25 (2 von 3 Läufen): „METHODE: Orchestrator.classify_intent“ ohne self hängte eine
    zweite classify_intent an die Klasse derselben Datei — die echte Modulfunktion blieb, Wirkung null."""
    source = ("import re\n\n\ndef classify_intent(text):\n    return \"chat\"\n\n\n"
              "class Orchestrator:\n    def handle(self):\n        return classify_intent(\"x\")\n")
    new = _apply_to(source, "METHODE: Orchestrator.classify_intent\ndef classify_intent(text):\n"
                            "    if re.search(r\"\\bmach\\b.*\\bauf\\b\", text.lower()):\n        return \"windows\"\n"
                            "    return \"chat\"\n")
    assert new.count("def classify_intent") == 1
    namespace = {}
    exec(compile(new, "<t>", "exec"), namespace)
    assert namespace["classify_intent"]("Mach den Editor auf") == "windows"
    assert namespace["Orchestrator"]().handle() == "chat"
    # eine echte neue Methode mit self bleibt eine Methode
    with_method = _apply_to(source, "METHODE: Orchestrator.neu\ndef neu(self):\n    return 1\n")
    assert "    def neu(self):" in with_method


# ----------------------------------------------------------------------
# Linie S Runde 3 (2026-10-22, echt aus B2): Erklärsätze zwischen Bausteinen, Funktion unter IMPORT-Kopf
# ----------------------------------------------------------------------
def test_prose_between_blocks_is_not_part_of_the_code():
    raw = ("Ein Trupp funktioniert:\n\nFUNKTION: neu\ndef neu(x):\n    return x + 1\n\n"
           "Als Nächstes aktualisiere ich die zweite Datei:\n\nFUNKTION: frei\ndef frei():\n    return 5\n")
    blocks = CodeGenService._parse_blocks(raw)
    assert blocks[0] == ("FUNKTION", "neu", "def neu(x):\n    return x + 1")
    new = CodeGenService._apply_blocks(CLASS_SOURCE, blocks)
    namespace = {}
    exec(compile(new, "<t>", "exec"), namespace)
    assert namespace["neu"](1) == 2 and namespace["frei"]() == 5


def test_a_function_under_an_import_header_becomes_a_function():
    blocks = CodeGenService._parse_blocks('IMPORT: def idle_check_in() -> str:\n    return "Ich bin noch da."\n\n'
                                          "IMPORT: import random\n")
    assert blocks == [("FUNKTION", "idle_check_in", 'def idle_check_in() -> str:\n    return "Ich bin noch da."'),
                      ("IMPORT", "import random", "import random")]


def test_writing_tests_shows_the_code_under_test(tmp_path):
    """Stufe 6 (finale Aufgaben 0/12 bei allen Modellen): das Modell sah nur die fast leere Testdatei und riet."""
    services, tests = tmp_path / "backend" / "services", tmp_path / "backend" / "tests"
    services.mkdir(parents=True)
    tests.mkdir()
    (services / "texte.py").write_text('GEHEIM = "nie"\n\n\ndef gruss(name):\n    return f"Hallo {name}!"\n',
                                       encoding="utf-8")
    (tests / "test_texte.py").write_text('"""Tests."""\nfrom backend.services.texte import gruss\n', encoding="utf-8")
    router = MagicMock()
    router.ask.return_value = {"text": 'FUNKTION: test_gruss\ndef test_gruss():\n    assert gruss("Ana") == "Hallo Ana!"\n',
                               "source": "ollama-qwen2.5:7b"}
    result = CodeGenService(router).generate_patch(
        {"description": "Tests für gruss schreiben", "rationale": "", "target_files": ["backend/tests/test_texte.py"]},
        base_dir=tmp_path)
    prompt = router.ask.call_args.args[1][0]["content"]
    assert result["ok"] and "Code, den die Tests prüfen" in prompt and 'return f"Hallo {name}!"' in prompt
    assert "GEHEIM" not in prompt                         # nur, was die Testdatei importiert
    router.ask.reset_mock()
    CodeGenService(router).generate_patch(
        {"description": "gruss ändern", "rationale": "", "target_files": ["backend/services/texte.py"]}, base_dir=tmp_path)
    assert "Code, den die Tests prüfen" not in router.ask.call_args.args[1][0]["content"]   # nur bei Testdateien


# ----------------------------------------------------------------------
# Zieldatei 4.9 / Linie S Stufe 4 (2026-10-22): ein Vorschlag, mehrere Zieldateien
# ----------------------------------------------------------------------
def _two_file_repo(tmp_path):
    services = tmp_path / "backend" / "services"
    services.mkdir(parents=True)
    (tmp_path / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (services / "__init__.py").write_text("", encoding="utf-8")
    (services / "texte.py").write_text('def ollama_down():\n    return "weg"\n', encoding="utf-8")
    (services / "waechter.py").write_text("class Waechter:\n    def pruefe(self, pct):\n        return None\n",
                                          encoding="utf-8")
    return tmp_path


def _multi(tmp_path, answer, targets=("backend/services/texte.py", "backend/services/waechter.py")):
    router = MagicMock()
    router.ask.return_value = {"text": answer, "source": "cloud-openrouter"}
    suggestion = {"description": "Budget-Warnung als Text in texte.py, Waechter.pruefe benutzt ihn", "rationale": "",
                  "target_files": list(targets)}
    return CodeGenService(router).generate_patch(suggestion, base_dir=tmp_path), router


def test_two_files_in_one_answer_with_file_markers(tmp_path):
    base = _two_file_repo(tmp_path)
    answer = ("DATEI: backend/services/texte.py\nFUNKTION: budget_warnung\ndef budget_warnung(pct):\n"
              "    return f\"Budget {pct} %\"\n\n"
              "DATEI: backend/services/waechter.py\nIMPORT: from backend.services.texte import budget_warnung\n\n"
              "METHODE: Waechter.pruefe\ndef pruefe(self, pct):\n    return budget_warnung(pct) if pct >= 80 else None\n")
    result, router = _multi(base, answer)
    assert result["ok"], result
    assert result["files"] == ["backend/services/texte.py", "backend/services/waechter.py"]
    assert "+++ b/backend/services/texte.py" in result["patch_text"] and "+++ b/backend/services/waechter.py" in result["patch_text"]
    prompt = router.ask.call_args.args[1][0]["content"]
    assert "Datei: backend/services/texte.py" in prompt and "Datei: backend/services/waechter.py" in prompt
    assert "DATEI: <pfad>" in prompt
    subprocess.run(["git", "init", "-q"], cwd=base, check=True)
    (base / "p.diff").write_text(result["patch_text"], encoding="utf-8", newline="\n")
    assert subprocess.run(["git", "apply", "--check", "p.diff"], cwd=base).returncode == 0


def test_blocks_without_markers_go_where_their_class_lives(tmp_path):
    base = _two_file_repo(tmp_path)
    answer = ("FUNKTION: budget_warnung\ndef budget_warnung(pct):\n    return f\"Budget {pct} %\"\n\n"
              "METHODE: Waechter.pruefe\ndef pruefe(self, pct):\n"
              "    from backend.services.texte import budget_warnung\n    return budget_warnung(pct)\n")
    result, _ = _multi(base, answer)
    assert result["ok"], result
    texte, waechter = result["patch_text"].split("+++ b/backend/services/waechter.py")
    assert "def budget_warnung" in texte and "return budget_warnung(pct)" in waechter


def test_imports_between_the_files_must_exist_in_the_new_state(tmp_path):
    base = _two_file_repo(tmp_path)
    answer = ("DATEI: backend/services/waechter.py\nMETHODE: Waechter.pruefe\ndef pruefe(self, pct):\n"
              "    from backend.services.texte import gibt_es_nicht\n    return gibt_es_nicht(pct)\n")
    result, _ = _multi(base, answer)
    assert not result["ok"] and result["retryable"] and "gibt_es_nicht" in result["error"]
    assert result["error"].startswith("backend/services/waechter.py")
    too_many, _ = _multi(base, answer, targets=("a.py", "b.py", "c.py", "d.py"))
    assert not too_many["ok"] and "1 bis 3" in too_many["error"]


def test_change_check_over_several_files(tmp_path):
    from backend.services import change_check

    base = _two_file_repo(tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=base, check=True)
    subprocess.run(["git", "add", "-A"], cwd=base, check=True)
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x"], cwd=base, check=True)
    (base / "backend" / "services" / "texte.py").write_text(
        'def ollama_down():\n    return "weg"\n\n\ndef budget_warnung(pct):\n    return str(pct)\n', encoding="utf-8")
    (base / "backend" / "services" / "waechter.py").write_text(
        "from backend.services.texte import budget_warnung\n\n\nclass Waechter:\n    def pruefe(self, pct):\n"
        "        return budget_warnung(pct)\n", encoding="utf-8")
    effect = change_check.check_files(str(base), ["backend/services/texte.py", "backend/services/waechter.py"])
    assert effect["ok"] and "budget_warnung" in effect["new"]          # benutzt in der ANDEREN Datei
