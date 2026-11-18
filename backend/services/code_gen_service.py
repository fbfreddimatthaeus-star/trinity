"""
CodeGenService — Zieldatei Block 5 "Code-Generierung: Trinity schreibt Code
über das lokale qwen2.5-coder:14b-Modell, nicht über Claude API".

Format-Entscheidung (2026-09-19 überarbeitet — siehe STATUS.md für den
realen Anlass): NICHT mehr "Modell schreibt den kompletten Unified-Diff
selbst" — das verlangt von einem 14B-Modell exakte Zeilennummern, exakte
Hunk-Header-Arithmetik UND zeichengenau reproduzierte Kontextzeilen
gleichzeitig. Real beobachtet: bei jeder Änderung, die bestehenden Code in
eine neue Kontrollstruktur verschiebt (z.B. einen Aufruf in eine neue
Retry-Schleife), "vergaß" das Modell wiederholt, die verschobene Zeile im
Hunk als entfernt ('-') zu markieren — der Hunk-Kontext driftete dadurch
von der echten Datei weg, `git apply --check` lehnte ab, auch der
automatische Reparatur-Versuch scheiterte am selben Muster (vier
aufeinanderfolgende `codegen_failed`-Zyklen).

Neuer Ansatz: das Modell liefert NUR den vollständigen neuen Quelltext
benannter Bausteine — kein Diff, keine Zeilennummern, keine Hunk-Arithmetik.
Die Stelle findet `ast` über den Zeilenbereich des Knotens, die neue Datei
entsteht mechanisch; `difflib.unified_diff()` berechnet daraus einen
GARANTIERT korrekten, git-apply-kompatiblen Patch — die alte Seite stammt
direkt aus der echten Datei, kann also nie von der Realität abweichen. Ein
`compile()`-Check verwirft zusätzlich jedes Ergebnis, das kein gültiges
Python ist, bevor es überhaupt als Patch zurückgegeben wird.

C2 (2026-09-26, nach einem echten Fehlschlag in C1: ein Vorschlag für einen
neuen Intent in orchestrator.py — 50 KB, ~14.000 Tokens, füllt das
16k-Kontextfenster fast allein — ließ alle drei lokalen Modelle ins
180-s-Limit laufen, und er hätte ohnehin ZWEI Stellen gebraucht):
1. Bausteine statt nur einer Funktion — FUNKTION (ersetzen/anhängen),
   METHODE Klasse.name (ersetzen oder neu am Klassenende), EINTRAG DICT
   (neuer Eintrag in einer Tabelle wie INTENT_KEYWORDS), IMPORT. Mehrere
   pro Antwort.
2. Große Dateien gehen als Übersicht ins Modell (Importe, Signaturen mit
   erster Docstring-Zeile), vollständig nur die Stellen, deren Namen der
   Vorschlag nennt.
3. Die Einrückung richtet der Dienst selbst (Modelle liefern Methoden oft
   ohne die Einrückung der Klasse).
Die Zeilenbereiche liefert weiter `ast` aus der Standardbibliothek — libcst
(im Plan erwogen) brächte für diese Operationen nichts dazu, wäre aber eine
neue Kern-Abhängigkeit für jede Installation.

Diese Klasse liefert EINEN Versuch pro Aufruf (siehe generate_patch());
die Wiederholung mit Reparatur-Hinweis (bei einem von GitWorkspaceService
tatsächlich fehlgeschlagenen `git apply --check`) orchestriert
self_dev_orchestrator.py.
"""
from __future__ import annotations

import ast
import difflib
import importlib.util
import logging
import re
import textwrap
from pathlib import Path

from backend.services import policy_engine
from backend.services.data_gate import register_safe_system_prompt

logger = logging.getLogger("trinity.code_gen_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Bis hierhin geht die ganze Datei ins Modell (~4.000 Tokens), darüber eine Übersicht.
FULL_FILE_MAX_CHARS = 14000
OUTLINE_MAX_CHARS = 16000
# Stufe 6: so viel Quelltext des geprüften Codes geht beim Test-Schreiben höchstens mit (~2.000 Tokens)
TESTED_CODE_MAX_CHARS = 8000
# Zieldatei 4.9 (Linie S Stufe 4): ein Vorschlag darf bis zu drei Dateien ändern
MAX_TARGET_FILES = 3
_FILE_MARKER_RE = re.compile(r"^[ \t]*(?:#+[ \t]*)?(?:\*\*)?(?:DATEI|Datei|FILE|File)[ \t]*:[ \t]*`?([\w./\\-]+\.py)`?"
                             r"(?:\*\*)?[ \t]*$", re.MULTILINE)
MULTI_FILE_INSTRUCTION = (
    "\nDiese Änderung betrifft MEHRERE Dateien. Schreibe vor die Bausteine jeder Datei eine eigene Zeile "
    "DATEI: <pfad> (genau wie oben angegeben). Eine neue Funktion gehört in die Datei, in der sie definiert werden "
    "soll; in der Datei, die sie benutzt, ergänzt du den Import "
    "(IMPORT: from backend.services.modul import name) und den Aufruf.\n"
)

_CODE_FENCE_RE = re.compile(r"```(?:python)?\s*\n(.*?)```", re.DOTALL)
_FENCE_LINE_RE = re.compile(r"^\s*```\w*\s*$")
_BLOCK_HEADER_RE = re.compile(r"^(FUNKTION|METHODE|EINTRAG|IMPORT):[ \t]*(\S.*?)[ \t]*$", re.MULTILINE)
_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# Die Format-Beispiele aus SYSTEM_PROMPT — real gemessen (C2): qwen2.5-coder schrieb für eine
# ganz andere Aufgabe wortwörtlich „EINTRAG: TABELLE / "neuer_schluessel": ["wert"]“ ab.
# Markierungen für erfundene Werte — real gemessen (C2): ein Pegel-Handler lieferte
# `pegelstand = "2.45 m über NN"  # Platzhalter-Wert`, jedes Mal eine falsche Auskunft, die kein
# Test bemerkt. Gezählt wird nur, was der Patch NEU hinzufügt (bestehende TODOs stören nicht).
_PLACEHOLDER_MARKERS = ("platzhalter", "placeholder", "simuliert", "simulate", "dummy", "todo", "zu ersetzen",
                        "beispielwert", "fake", "mock")
_PROMPT_EXAMPLE_CODE = {'"neuer_schluessel": ["wert"]', "def berechne(x): return x * 2",
                        'def handle_beispiel(self, text): return "Beispiel."'}

SYSTEM_PROMPT = (
    "Du bist Trinitys Coding-Agent für Selbst-Verbesserungen. Du bekommst eine Python-Datei (bei großen "
    "Dateien eine Übersicht mit den vollständigen relevanten Stellen) und eine gewünschte Änderung.\n\n"
    # C2 (2026-09-26, echt gemessen): Platzhalter in spitzen Klammern ("<\"schlüssel\": wert>")
    # übernahm qwen2.5-coder wörtlich ("<xai\": \"xAI\">") — deshalb konkrete Beispiele, und die
    # Erklärung steht VOR jedem Beispiel, damit sie nie als Code-Zeile mitkopiert wird.
    "Antworte AUSSCHLIESSLICH mit einem oder mehreren dieser Bausteine, sonst nichts. So sehen sie aus:\n\n"
    "Eine Funktion ersetzen (auch eine Methode, gefunden über den Namen) oder neu ans Dateiende anhängen:\n"
    "FUNKTION: berechne\n"
    "def berechne(x):\n"
    "    return x * 2\n\n"
    "Eine Methode einer Klasse ersetzen oder neu am Ende der Klasse einfügen:\n"
    "METHODE: Orchestrator.handle_beispiel\n"
    "def handle_beispiel(self, text):\n"
    "    return \"Beispiel.\"\n\n"
    "Einem Dict auf Modulebene (z.B. einer Tabelle wie INTENT_KEYWORDS) einen NEUEN Eintrag hinzufügen — "
    "nur Schlüssel und Wert, ohne geschweifte Klammern; der Wert hat denselben Typ wie die übrigen Einträge "
    "dieses Dicts (Text bleibt Text, Liste bleibt Liste):\n"
    "EINTRAG: TABELLE\n"
    "\"neuer_schluessel\": [\"wert\"]\n\n"
    "Einen fehlenden Import ergänzen (genau eine Zeile):\n"
    "IMPORT: import random\n\n"
    "Regeln: Funktionen und Methoden immer vollständig (Signatur + ganzer Body), nie nur Ausschnitte. "
    "Die Einrückung richtet das System selbst. Kein Fließtext, keine Erklärung, keine Markdown-Code-Fences. "
    "So wenige Bausteine wie möglich, die Änderung so klein wie möglich und passend zum bestehenden "
    "Code-Stil (Kommentar-Dichte, Namensgebung, Docstrings — siehe umgebender Code)."
)


# Fester, unpersönlicher Text — darf durch die Datenschleuse hinaus (Code-Spezialist, Linie S Phase 2).
register_safe_system_prompt(SYSTEM_PROMPT)


class CodeGenService:
    def __init__(self, model_router):
        self.router = model_router

    def generate_patch(self, suggestion: dict, prior_error: str | None = None, base_dir: Path | None = None) -> dict:
        """
        `suggestion` braucht: description, rationale, target_files (Liste
        mit GENAU einem Pfad, v1-Scope — siehe self_optimize.py Denylist).
        `prior_error`: die echte git-apply-Fehlermeldung (oder eine eigene
        Validierungsmeldung, siehe unten) eines vorherigen Versuchs
        (Reparatur-Runde) — None beim ersten Versuch.
        `base_dir`: wo die Zieldatei GELESEN wird — im produktiven Ablauf
        immer der Worktree-Pfad (siehe self_dev_orchestrator.py), damit
        garantiert genau der Snapshot-Stand gelesen wird, der auch getestet
        wird (nicht der Live-Baum, der sich zwischenzeitlich ändern
        könnte). Default PROJECT_ROOT nur für Standalone-Aufrufe/Tests.

        Gibt {'ok': bool, 'patch_text': str|None, 'error': str|None,
        'retryable': bool} zurück — retryable = die ANTWORT des Modells war
        unbrauchbar (Format, Struktur, Syntax), ein zweiter Versuch mit der
        Fehlermeldung kann helfen; nicht bei Zeitlimit/fehlender Datei. Die Rückgabe ist — 'patch_text' ist bei Erfolg ein mechanisch (nicht vom
        Modell) erzeugter, garantiert wohlgeformter Unified-Diff, siehe
        Moduldoc. Wirft NIE (Regel 4/5) — jeder Fehler kommt als
        {'ok': False, 'error': ...} zurück, führt nie zu einem
        Genehmigungs-Request für nichts.
        """
        target_files = suggestion.get("target_files") or []
        if len(target_files) > 1:
            return self._generate_multi(suggestion, list(target_files), prior_error, base_dir)
        if len(target_files) != 1:
            return {"ok": False, "patch_text": None, "error": f"1 bis {MAX_TARGET_FILES} Zieldateien erwartet"}
        target_file = target_files[0]
        base = base_dir if base_dir is not None else PROJECT_ROOT

        try:
            current_content = (base / target_file).read_text(encoding="utf-8")
        except OSError as exc:
            return {"ok": False, "patch_text": None, "error": f"Zieldatei nicht lesbar: {exc}"}

        tested = self._tested_code_context(current_content, base, suggestion) if Path(target_file).name.startswith("test_") \
            else ""
        user_prompt = (
            f"Datei: {target_file}\n\n"
            f"{self._file_context(current_content, suggestion)}\n\n"
            f"{tested}"
            f"Gewünschte Änderung: {suggestion.get('description', '')}\n"
            f"Begründung: {suggestion.get('rationale', '')}\n"
        )
        if prior_error:
            user_prompt += (
                f"\nDein letzter Versuch war nicht verwendbar:\n{prior_error}\n\n"
                "Bitte korrigiere das und liefere vollständige, korrekte Bausteine."
            )

        try:
            # STATUS.md "Bekannte Probleme": die Codegen-Antwort von
            # qwen2.5-coder:14b braucht auf der Referenz-Hardware manchmal
            # deutlich länger als der 40s-Chat-Standard — nur dieser Pfad
            # bekommt mehr Zeit (local_llm.self_dev_timeout_seconds).
            with policy_engine.agent_scope("self_dev"):  # Vertrag (28.1)
                result = self.router.ask(
                    SYSTEM_PROMPT, [{"role": "user", "content": user_prompt}], task_type="code", extended_timeout=True
                )
        except Exception as exc:  # noqa: BLE001 — Regel 4/5: nie crashen
            logger.error("CodeGenService: ModelRouter-Aufruf fehlgeschlagen: %s", exc)
            return {"ok": False, "patch_text": None, "error": str(exc)}

        raw = (result.get("text") or "").strip()
        if not raw or result.get("source") == "fallback":   # kein Modell hat geantwortet (Router-Ersatzsatz)
            return {"ok": False, "patch_text": None, "error": "keine Antwort vom Modell (Zeitlimit?)", "retryable": False}
        blocks = self._parse_blocks(raw)
        if not blocks:
            return {
                "ok": False, "patch_text": None, "retryable": True,
                "error": "Antwort hat nicht das erwartete Baustein-Format (FUNKTION:/METHODE:/EINTRAG:/IMPORT:)",
            }

        try:
            hints = set(_IDENTIFIER_RE.findall(f"{suggestion.get('description', '')} {suggestion.get('rationale', '')}"))
            new_content = self._apply_blocks(current_content, blocks, hints, base, target_file)
        except SyntaxError as exc:
            return {"ok": False, "patch_text": None, "error": f"Ergebnis ist kein gültiges Python: {exc}", "retryable": True}
        except ValueError as exc:
            return {"ok": False, "patch_text": None, "error": str(exc), "retryable": True}

        if new_content == current_content:
            return {"ok": False, "patch_text": None, "error": "Ergebnis ist identisch zur bestehenden Datei",
                    "retryable": True}

        patch_text = self._make_diff(target_file, current_content, new_content)
        return {"ok": True, "patch_text": patch_text, "error": None, "retryable": False}

    # ------------------------------------------------------------------
    # Antwort lesen
    # ------------------------------------------------------------------
    @staticmethod
    def _parse_blocks(raw: str) -> list[tuple[str, str, str]]:
        """Alle Bausteine der Antwort als (art, name, code). Leere Liste bei jedem
        Format-Fehler (Regel 4/5: nie crashen, nur sauber ablehnen)."""
        matches = list(_BLOCK_HEADER_RE.finditer(raw or ""))
        blocks = []
        for index, match in enumerate(matches):
            kind, name = match.group(1), match.group(2).strip()
            head = ""
            if kind == "IMPORT":
                function = re.match(r"(?:async\s+)?def\s+(\w+)", name)
                if function is None:
                    blocks.append((kind, name, name))
                    continue
                # Linie S Runde 3 (B2, echt): "IMPORT: def idle_check_in() -> str:" — eine Funktion unter falschem
                # Kopf; die def-Zeile steht IN der Kopfzeile, der Rumpf darunter
                kind, head, name = "FUNKTION", name, function.group(1)
            name = re.sub(r"\(.*$", "", name).rstrip(":").strip()   # "foo()" -> "foo"
            if kind == "FUNKTION" and "." in name:
                kind = "METHODE"                                     # "FUNKTION: Klasse.name"
            end = matches[index + 1].start() if index + 1 < len(matches) else len(raw)
            body = raw[match.end():end]
            fence = _CODE_FENCE_RE.search(body)
            if fence:
                body = fence.group(1)
            lines = [line for line in body.split("\n") if not _FENCE_LINE_RE.match(line)]
            while lines and not lines[0].strip():
                lines.pop(0)
            while lines and not lines[-1].strip():
                lines.pop()
            if head:
                lines.insert(0, head)
            if not lines:
                return []
            code = "\n".join(line.rstrip() for line in lines)
            if kind in ("FUNKTION", "METHODE"):
                code = CodeGenService._strip_prose(code)
            blocks.append((kind, name, code))
        return blocks

    @staticmethod
    def _module_of(path: str | None) -> str | None:
        if not path or not path.endswith(".py"):
            return None
        return path[:-3].replace("\\", "/").replace("/", ".")

    def _generate_multi(self, suggestion: dict, target_files: list[str], prior_error: str | None,
                        base_dir: Path | None) -> dict:
        """Zieldatei 4.9 / Linie S Stufe 4 (zwei Dateien: offene Aufgaben 0–3 von 6, finale 0–2 von 6 bei allen
        Modellen): EIN Aufruf sieht alle Zieldateien, die Bausteine je Datei stehen hinter "DATEI: <pfad>".
        Bausteine ohne Kennzeichnung kommen dorthin, wo ihre Klasse/Funktion/Tabelle steht. Importe zwischen den
        Zieldateien gelten gegen den NEUEN Stand aller Dateien. Ergebnis: ein Patch über alle geänderten Dateien."""
        if len(target_files) > MAX_TARGET_FILES or len(set(target_files)) != len(target_files):
            return {"ok": False, "patch_text": None, "error": f"1 bis {MAX_TARGET_FILES} verschiedene Zieldateien erwartet"}
        base = base_dir if base_dir is not None else PROJECT_ROOT
        contents: dict[str, str] = {}
        for target in target_files:
            try:
                contents[target] = (base / target).read_text(encoding="utf-8")
            except OSError as exc:
                return {"ok": False, "patch_text": None, "error": f"Zieldatei nicht lesbar ({target}): {exc}"}
        sections = []
        for target, content in contents.items():
            tested = self._tested_code_context(content, base, suggestion) if Path(target).name.startswith("test_") else ""
            sections.append(f"Datei: {target}\n\n{self._file_context(content, suggestion)}\n\n{tested}")
        # Aufgabe ZUERST: wird eine lange Anfrage irgendwo gekürzt, fehlt eher Datei-Kontext als die Aufgabe selbst
        user_prompt = (
            f"Gewünschte Änderung: {suggestion.get('description', '')}\n"
            + f"Begründung: {suggestion.get('rationale', '')}\n"
            + MULTI_FILE_INSTRUCTION + "\n"
            + "".join(sections)
        )
        if prior_error:
            user_prompt += (f"\nDein letzter Versuch war nicht verwendbar:\n{prior_error}\n\n"
                            "Bitte korrigiere das und liefere vollständige, korrekte Bausteine.")
        try:
            with policy_engine.agent_scope("self_dev"):  # Vertrag (28.1)
                result = self.router.ask(
                    SYSTEM_PROMPT, [{"role": "user", "content": user_prompt}], task_type="code", extended_timeout=True
                )
        except Exception as exc:  # noqa: BLE001 — Regel 4/5: nie crashen
            logger.error("CodeGenService: ModelRouter-Aufruf fehlgeschlagen: %s", exc)
            return {"ok": False, "patch_text": None, "error": str(exc)}
        raw = (result.get("text") or "").strip()
        if not raw or result.get("source") == "fallback":
            return {"ok": False, "patch_text": None, "error": "keine Antwort vom Modell (Zeitlimit?)", "retryable": False}
        assigned = self._assign_blocks(raw, contents)
        if not any(assigned.values()):
            return {"ok": False, "patch_text": None, "retryable": True,
                    "error": "Antwort hat nicht das erwartete Baustein-Format (DATEI:, dann FUNKTION:/METHODE:/EINTRAG:/IMPORT:)"}
        hints = set(_IDENTIFIER_RE.findall(f"{suggestion.get('description', '')} {suggestion.get('rationale', '')}"))
        new_contents: dict[str, str] = {}
        current = ""
        try:
            for current, blocks in assigned.items():          # 1. einsetzen (Importe noch nicht prüfen)
                if blocks:
                    new_contents[current] = self._apply_blocks(contents[current], blocks, hints, base, current,
                                                               check_imports=False)
            siblings = {path: new_contents.get(path, contents[path]) for path in target_files}
            for current, blocks in assigned.items():          # 2. Importe gegen den neuen Stand aller Dateien
                if blocks:
                    self._apply_blocks(contents[current], blocks, hints, base, current, siblings=siblings)
        except SyntaxError as exc:
            return {"ok": False, "patch_text": None, "error": f"{current}: Ergebnis ist kein gültiges Python: {exc}",
                    "retryable": True}
        except ValueError as exc:
            return {"ok": False, "patch_text": None, "error": f"{current}: {exc}", "retryable": True}
        changed = [path for path in target_files if path in new_contents and new_contents[path] != contents[path]]
        if not changed:
            return {"ok": False, "patch_text": None, "error": "Ergebnis ist identisch zu den bestehenden Dateien",
                    "retryable": True}
        patch_text = "".join(self._make_diff(path, contents[path], new_contents[path]) for path in changed)
        return {"ok": True, "patch_text": patch_text, "error": None, "retryable": False, "files": changed}

    @classmethod
    def _assign_blocks(cls, raw: str, contents: dict[str, str]) -> dict[str, list[tuple[str, str, str]]]:
        """Bausteine je Zieldatei: hinter "DATEI: <pfad>" gehören sie dorthin; ohne Kennzeichnung in die Datei,
        die ihre Klasse/Funktion/Tabelle enthält, sonst in die erste."""
        targets = list(contents)
        assigned: dict[str, list[tuple[str, str, str]]] = {t: [] for t in targets}

        def target_for(path: str) -> str | None:
            norm = path.replace("\\", "/").lstrip("./")
            for target in targets:
                if target == norm or target.endswith("/" + norm) or Path(target).name == Path(norm).name:
                    return target
            return None

        markers = list(_FILE_MARKER_RE.finditer(raw))
        segments: list[tuple[str | None, str]] = []
        if not markers or raw[:markers[0].start()].strip():
            segments.append((None, raw[:markers[0].start()] if markers else raw))
        for index, marker in enumerate(markers):
            end = markers[index + 1].start() if index + 1 < len(markers) else len(raw)
            segments.append((target_for(marker.group(1)), raw[marker.end():end]))
        for target, text in segments:
            for block in cls._parse_blocks(text):
                assigned[target or cls._home_of(block, contents)].append(block)
        return assigned

    @classmethod
    def _home_of(cls, block: tuple[str, str, str], contents: dict[str, str]) -> str:
        kind, name, _code = block
        wanted = name.partition(".")[0] if kind == "METHODE" else name
        for target, content in contents.items():
            try:
                tree = ast.parse(content)
            except SyntaxError:
                continue
            if kind == "METHODE":
                found = any(isinstance(n, ast.ClassDef) and n.name == wanted for n in ast.walk(tree))
            elif kind == "FUNKTION":
                found = any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == wanted
                            for n in ast.walk(tree))
            elif kind == "EINTRAG":
                found = wanted in cls._module_names(content)
            else:
                found = False
            if found:
                return target
        return next(iter(contents))

    @classmethod
    def _tested_code_context(cls, content: str, base: Path, suggestion: dict | None = None) -> str:
        """Linie S Stufe 6 (Tests schreiben — auf den finalen Aufgaben 0 von 12 Läufen bei allen drei Modellen): das
        Modell sah nur die fast leere Testdatei, nie den Code, den die Tests prüfen sollen, und riet die erwarteten
        Texte und Werte. Jetzt kommt die Quelle jedes Namens mit, den die Testdatei aus backend.* importiert (bei
        `from backend.services import modul`: die im Vorschlag genannten Funktionen daraus)."""
        try:
            tree = ast.parse(content)
        except SyntaxError:
            return ""
        hints = set(_IDENTIFIER_RE.findall(f"{(suggestion or {}).get('description', '')}"))
        parts: list[str] = []
        used = 0

        def definitions(module_file: Path, wanted) -> list[tuple[str, str]]:
            try:
                source = module_file.read_text(encoding="utf-8")
                module = ast.parse(source)
            except (OSError, SyntaxError):
                return []
            lines = source.split("\n")
            found = []
            for item in module.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names = {item.name}
                elif isinstance(item, (ast.Assign, ast.AnnAssign)):
                    targets = item.targets if isinstance(item, ast.Assign) else [item.target]
                    names = {t.id for t in targets if isinstance(t, ast.Name)}
                else:
                    continue
                for name in names & set(wanted):
                    found.append((name, "\n".join(lines[cls._start_line(item) - 1: item.end_lineno])))
            return found

        for node in tree.body:
            if not (isinstance(node, ast.ImportFrom) and node.level == 0 and (node.module or "").startswith("backend")):
                continue
            module_path = cls._module_path(node.module, base)
            for alias in node.names:
                submodule = module_path / f"{alias.name}.py"
                if submodule.is_file():                      # from backend.services import token_log
                    found = [(f"{alias.name}.{n}", text) for n, text in definitions(submodule, hints)]
                else:                                        # from backend.services.token_log import as_count
                    found = definitions(module_path.with_suffix(".py"), [alias.name])
                for name, text in found:
                    block = f"# aus {node.module}: {name}\n{text}"
                    if used + len(block) > TESTED_CODE_MAX_CHARS:
                        break
                    parts.append(block)
                    used += len(block)
        if not parts:
            return ""
        return ("Code, den die Tests prüfen (nur lesen, NICHT ändern — die erwarteten Werte und Texte stehen hier):\n"
                + "\n\n".join(parts) + "\n\n")

    @classmethod
    def _strip_prose(cls, code: str) -> str:
        """Linie S Runde 3 (B2, echt): Erklärsätze zwischen den Bausteinen („Ein Trupp funktioniert:“, „Als Nächstes
        aktualisiere ich …“) landeten im Code -> „invalid syntax“. Nur wenn der Baustein so nicht parst: vorn ab der
        ersten def-/@-Zeile, hinten Zeile für Zeile kürzen, bis eine Funktion übrig bleibt, die parst."""
        def parses(text: str) -> bool:
            try:
                tree = ast.parse(cls._normalized(text))
            except SyntaxError:
                return False
            return any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in tree.body)

        if parses(code):
            return code
        lines = code.split("\n")
        start = next((i for i, line in enumerate(lines) if re.match(r"\s*(?:@|def\s|async\s+def\s)", line)), None)
        if start is None:
            return code
        for end in range(len(lines), start, -1):
            candidate = "\n".join(lines[start:end]).rstrip()
            if parses(candidate):
                logger.info("Baustein: Erklärtext außerhalb der Funktion entfernt (%d Zeilen)", len(lines) - (end - start))
                return candidate
        return code

    @classmethod
    def _parse_function_response(cls, raw: str) -> tuple[str, str] | None:
        """Erster FUNKTION-Baustein als (name, code) — das Format vor C2, für
        bestehende Aufrufer. None, wenn es keinen gibt."""
        for kind, name, code in cls._parse_blocks(raw):
            if kind == "FUNKTION":
                return name, code
        return None

    # ------------------------------------------------------------------
    # Bausteine einsetzen (ast-Zeilenbereiche, mechanisch)
    # ------------------------------------------------------------------
    @classmethod
    def _apply_blocks(
        cls, source: str, blocks: list[tuple[str, str, str]], hints: set[str] | None = None, base: Path | None = None,
        target: str | None = None, siblings: dict[str, str] | None = None, check_imports: bool = True,
    ) -> str:
        """Setzt alle Bausteine nacheinander ein (jeweils auf dem neuen Stand, die
        Zeilen verschieben sich). SyntaxError bei ungültigem Python, ValueError,
        wenn ein Baustein nicht passt (Klasse/Dict fehlt, Name weicht ab, ...).
        `hints`: Namen aus dem Vorschlag — nennt das Modell eine Klasse/ein Dict, das es
        nicht gibt (real: den Beispielnamen aus dem Prompt), gilt der dort genannte.
        `target`: die Zieldatei (relativ zu `base`) — für Bausteine, die erkennbar zu einer
        ANDEREN Datei gehören, und für Importe aus der Zieldatei selbst."""
        hints = hints or set()
        original = source
        blocks = cls._normalize_blocks(source, blocks, hints, base, target)
        for kind, name, code in blocks:
            if " ".join(code.split()) in _PROMPT_EXAMPLE_CODE:
                raise ValueError("Das ist das Format-Beispiel aus der Anleitung, nicht die gewünschte Änderung — "
                                 "liefere die Bausteine für genau diese Aufgabe.")
            if kind in ("FUNKTION", "METHODE"):
                code = cls._drop_stray_self(source, code)
            if kind == "METHODE":
                class_name, _, method_name = name.partition(".")
                target = method_name or class_name
                node = cls._definition(code, target)
                first_arg = node.args.args[0].arg if node.args.args else ""
                known_class = bool(method_name) and any(
                    isinstance(n, ast.ClassDef) and n.name == class_name for n in ast.walk(ast.parse(source)))
                if first_arg not in ("self", "cls") and (not known_class or cls._replaces_module_function(
                        source, class_name, target)):
                    # Linie S (2026-10-22, echt gemessen): qwen2.5:7b schrieb „METHODE: local_timeout“ und
                    # „METHODE: Orchestrator.weekly_report“ für Modulfunktionen (10 von 48 Läufen scheiterten
                    # daran) — eine Funktion ohne self in einer Klasse, die es nicht gibt, ist eine FUNKTION.
                    # Wirkungs-Benchmark 2026-10-25 (2 von 3 Läufen): „METHODE: Orchestrator.classify_intent“ ohne self
                    # hängte eine ZWEITE classify_intent an die (existierende) Klasse — die echte Modulfunktion blieb
                    # unverändert, Tests grün, Wirkung null. Gibt es den Namen auf Modulebene, ist sie gemeint.
                    kind, name = "FUNKTION", target
                elif not method_name:
                    name = f"?.{target}"          # bloßer Name mit self: die Klasse kommt aus dem Vorschlag
            if kind == "FUNKTION":
                node = cls._definition(code, name)
                first_arg = node.args.args[0].arg if node.args.args else ""
                if first_arg in ("self", "cls") and not cls._has_function(source, name):
                    # real gemessen (C2): eine NEUE Handler-Methode kam als FUNKTION statt METHODE und
                    # landete mit `self` lose am Dateiende — sie gehört in die (genannte) Klasse
                    source = cls._put_method(source, f"?.{name}", code, hints)
                else:
                    source = cls._replace_function(source, name, code)
            elif kind == "METHODE":
                source = cls._put_method(source, name, code, hints)
            elif kind == "EINTRAG":
                source = cls._add_dict_entry(source, name, code, hints)
            elif kind == "KONSTANTE":
                source = cls._add_constant(source, code)
            else:
                source = cls._add_import(source, name)
        compile(source, "<selfdev-patch-check>", "exec")  # wirft SyntaxError bei ungültigem Ergebnis
        if check_imports:
            cls._check_imports(blocks, base, target, source, siblings)
        cls._check_no_placeholders(original, source)
        return source

    # ------------------------------------------------------------------
    # Linie S Phase 3, Runde 2 (2026-10-22): Toleranzen aus den echten Format-Fehlern von Kandidat B
    # (Poolside Laguna S 2.1, 7 von 48 Läufen). Der Code im Baustein ist die Wahrheit, die Kopfzeile
    # nur ein Hinweis — eindeutig Gemeintes wird umgeformt statt abgelehnt.
    # ------------------------------------------------------------------
    @classmethod
    def _normalize_blocks(cls, source: str, blocks: list[tuple[str, str, str]], hints: set[str],
                          base: Path | None, target: str | None) -> list[tuple[str, str, str]]:
        result: list[tuple[str, str, str]] = []
        for kind, name, code in blocks:
            if kind in ("FUNKTION", "METHODE"):
                for block in cls._split_definitions(kind, name, code):
                    # nur echte Methoden (self/cls) — „METHODE: Orchestrator.weekly_report“ für eine
                    # Modulfunktion bleibt beim alten Weg (wird unten eine FUNKTION, 2026-10-22 Runde 1)
                    if block[0] == "METHODE" and cls._is_method_code(block[2]) \
                            and cls._belongs_to_other_file(source, block[1], hints, base, target):
                        logger.info("Baustein %s gehört zu einer anderen Datei — übersprungen", block[1])
                        continue
                    result.append(block)
            elif kind == "EINTRAG":
                others = "\n".join(c for k, n, c in blocks if (k, n, c) != (kind, name, code))
                block = cls._entry_or_constant(source, name, code, hints, others)
                if block is not None:
                    result.append(block)
            else:
                result.append((kind, name, code))
        return result

    @classmethod
    def _split_definitions(cls, kind: str, name: str, code: str) -> list[tuple[str, str, str]]:
        """Mehrere Funktionen in einem Baustein -> je ein Baustein (real: „METHODE: weekly_report“ mit
        `_format_tokens` UND `weekly_report`). Eine einzige Funktion unter falschem Namen -> ihr echter Name
        (real: „METHODE: weekly_report“ über `def format_tokens`)."""
        try:
            tree = ast.parse(cls._normalized(code))
        except SyntaxError:
            return [(kind, name, code)]
        defs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        if not defs or len(defs) != len(tree.body):
            return [(kind, name, code)]
        class_name, _, method_name = name.partition(".")
        wanted = method_name or class_name
        if len(defs) == 1:
            if defs[0].name == wanted:
                return [(kind, name, code)]
            logger.info("Baustein heißt %s, definiert aber %s — nehme %s", name, defs[0].name, defs[0].name)
            return [(kind, f"{class_name}.{defs[0].name}" if method_name else defs[0].name, code)]
        lines = cls._normalized(code).split("\n")
        split = []
        for node in defs:
            text = "\n".join(lines[cls._start_line(node) - 1: node.end_lineno])
            is_method = bool(node.args.args) and node.args.args[0].arg in ("self", "cls")
            if node.name == wanted:
                split.append((kind, name, text))
            elif kind == "METHODE" and method_name and is_method:
                split.append(("METHODE", f"{class_name}.{node.name}", text))
            else:
                split.append(("FUNKTION", node.name, text))
        logger.info("Baustein %s enthielt %d Funktionen — aufgeteilt", name, len(defs))
        return split

    @classmethod
    def _is_method_code(cls, code: str) -> bool:
        try:
            tree = ast.parse(cls._normalized(code))
        except SyntaxError:
            return False
        node = tree.body[0] if len(tree.body) == 1 else None
        return isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and bool(node.args.args) \
            and node.args.args[0].arg in ("self", "cls")

    @staticmethod
    def _module_names(source: str) -> dict[str, ast.stmt]:
        names: dict[str, ast.stmt] = {}
        for stmt in ast.parse(source).body:
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target] if isinstance(stmt, ast.AnnAssign) else []
            for target in targets:
                if isinstance(target, ast.Name):
                    names.setdefault(target.id, stmt)
        return names

    @classmethod
    def _entry_or_constant(cls, source: str, dict_name: str, code: str, hints: set[str], others: str = ""):
        """EINTRAG für ein Dict, das es nicht gibt (real, B): eine ganze Zuweisung („PRICE_PER_M_INPUT = 3.0“)
        wird eine neue Modul-Konstante (dieselbe schon vorhanden: nichts zu tun), Einträge ohne Dict
        („10000: "k", 1000000: "M"“) ein neues Dict, ein bloßer Name/Wert ist kein Auftrag und fällt weg.
        Neu angelegt wird nur, was ein anderer Baustein (`others`) auch benutzt — sonst ist ein vertippter
        Name („INTENT_KEYWORD“) wahrscheinlicher, und die alte, hilfreiche Fehlermeldung bleibt. Den
        Beispielnamen TABELLE aus der Anleitung legt es nie an.
        Gibt es das Dict (oder nennt der Vorschlag genau eins), bleibt es ein normaler EINTRAG."""

        def used(name: str) -> bool:
            return name != "TABELLE" and re.search(rf"\b{re.escape(name)}\b", others) is not None

        names = cls._module_names(source)
        dicts = [n for n, stmt in names.items() if isinstance(getattr(stmt, "value", None), ast.Dict)]
        if dict_name in dicts or cls._only_one([n for n in dicts if n in hints]) is not None:
            return ("EINTRAG", dict_name, code)
        text = textwrap.dedent(code).strip()
        try:
            tree = ast.parse(text)
        except SyntaxError:
            tree = None
        if tree is not None and len(tree.body) == 1:
            stmt = tree.body[0]
            if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                assigned = [t.id for t in targets if isinstance(t, ast.Name)]
                if len(assigned) == 1:
                    existing = names.get(assigned[0])
                    if existing is not None:
                        if ast.dump(existing) == ast.dump(stmt):
                            logger.info("EINTRAG %s: steht so schon in der Datei — nichts zu tun", assigned[0])
                            return None
                        raise ValueError(f"{assigned[0]} gibt es schon mit anderem Wert — ändern ist kein EINTRAG.")
                    if not used(assigned[0]):
                        logger.info("EINTRAG %s: neue Konstante, die kein Baustein benutzt — übersprungen", assigned[0])
                        return None
                    return ("KONSTANTE", assigned[0], text)
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, (ast.Name, ast.Constant)):
                logger.info("EINTRAG %s ohne Inhalt (%r) — übersprungen", dict_name, text[:40])
                return None
        try:
            parsed = ast.parse("{\n" + text + "\n}", mode="eval").body
        except SyntaxError:
            parsed = None
        if isinstance(parsed, ast.Dict) and parsed.keys and all(k is not None for k in parsed.keys) \
                and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", dict_name) and used(dict_name):
            entries = cls._indented(text.rstrip(",") + ",", "    ")
            return ("KONSTANTE", dict_name, "\n".join([f"{dict_name} = {{", *entries, "}"]))
        raise ValueError(f"Ein Dict {dict_name} auf Modulebene gibt es in dieser Datei nicht.")

    @staticmethod
    def _add_constant(source: str, code: str) -> str:
        """Neue Modul-Konstante vor die erste Funktion/Klasse (dorthin, wo Konstanten in diesem Projekt stehen)."""
        tree = ast.parse(source)
        first = next((n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))),
                     None)
        lines = source.split("\n")
        new_lines = textwrap.dedent(code).strip("\n").split("\n")
        if first is None:
            body = lines[:-1] if lines and lines[-1] == "" else lines
            return "\n".join([*body, "", *new_lines, ""])
        start = min([first.lineno, *(d.lineno for d in getattr(first, "decorator_list", []) or [])])
        return "\n".join([*lines[: start - 1], *new_lines, "", "", *lines[start - 1:]])

    @classmethod
    def _belongs_to_other_file(cls, source: str, qualified: str, hints: set[str], base: Path | None,
                               target: str | None) -> bool:
        """METHODE Klasse.name, wo die Klasse in dieser Datei fehlt, aber in einer ANDEREN Projektdatei
        steht (real, B, Zwei-Datei-Aufgabe: „METHODE: BudgetGuard.check_and_warn“ in der Antwort für
        user_messages.py) — der Baustein gehört dorthin und kommt beim Erzeugen jener Datei wieder."""
        class_name, _, method_name = qualified.partition(".")
        if not method_name or class_name == "?" or base is None:
            return False
        classes = [n.name for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ClassDef)]
        if class_name in classes or cls._only_one([c for c in classes if c in hints]) is not None:
            return False
        pattern = re.compile(rf"^class {re.escape(class_name)}\b", re.MULTILINE)
        own = (base / target).resolve() if target else None
        for path in (base / "backend").rglob("*.py"):
            if own is not None and path.resolve() == own:
                continue
            try:
                if pattern.search(path.read_text(encoding="utf-8", errors="ignore")):
                    return True
            except OSError:
                continue
        return False

    @staticmethod
    def _check_no_placeholders(old: str, new: str) -> None:
        old_lower, new_lower = old.lower(), new.lower()
        added = [m for m in _PLACEHOLDER_MARKERS if new_lower.count(m) > old_lower.count(m)]
        if added:
            raise ValueError(
                f"Der Code enthält Platzhalter oder erfundene Werte („{added[0]}“). Nichts erfinden: nutze nur "
                "vorhandene Dienste und Daten; sind die nötigen Daten nicht verfügbar, soll der Code das ehrlich "
                "sagen statt einen Wert vorzutäuschen."
            )

    @classmethod
    def _check_imports(cls, blocks: list[tuple[str, str, str]], base: Path | None, target: str | None = None,
                       new_source: str | None = None, siblings: dict[str, str] | None = None) -> None:
        """Jeder Import in einem Baustein muss auflösbar sein (ValueError sonst). Real gemessen (C2,
        2026-09-26): ein neuer Intent-Handler importierte `backend.services.water_level` — ein Modul,
        das das Modell erfunden hatte. Die Tests fanden das nicht (keiner ruft den neuen Handler auf),
        die Genehmigungsanfrage hätte Code angeboten, der beim ersten Aufruf scheitert.
        backend.* wird gegen `base` (den Worktree) geprüft, alles andere gegen das venv. Importe aus der
        Zieldatei selbst (`target`) gelten gegen den NEUEN Stand — real (B): die Funktion, die derselbe
        Baustein-Satz anlegt, galt sonst als „gibt es nicht“."""
        own_module = cls._module_of(target)
        # Zieldatei und (bei mehreren Zieldateien) ihre Geschwister: Modul -> NEUER Quelltext
        new_modules = {cls._module_of(path): text for path, text in (siblings or {}).items() if cls._module_of(path)}
        if own_module and new_source is not None:
            new_modules[own_module] = new_source
        known: dict[str, set[str]] = {}
        for module, text in new_modules.items():
            tree = ast.parse(text)
            names = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
            known[module] = names | set(cls._module_names(text))
        for kind, name, code in blocks:
            try:
                tree = ast.parse(name if kind == "IMPORT" else cls._normalized(code))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        cls._require_module(alias.name, base)
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    if node.module in known:
                        missing = [a.name for a in node.names if a.name != "*" and a.name not in known[node.module]]
                        if missing:
                            raise ValueError(f"{node.module} hat kein {missing[0]} — nur Vorhandenes importieren "
                                             "oder den Code selbst schreiben.")
                        continue
                    cls._require_module(node.module, base)
                    if node.module.split(".")[0] == "backend" and base is not None:
                        for alias in node.names:
                            cls._require_member(node.module, alias.name, base)

    @staticmethod
    def _module_path(module: str, base: Path) -> Path:
        return base.joinpath(*module.split("."))

    @classmethod
    def _require_module(cls, module: str, base: Path | None) -> None:
        missing = f"Den Import {module} gibt es nicht — nur vorhandene Module verwenden oder den Code selbst schreiben."
        if module.split(".")[0] == "backend":
            if base is None:
                return
            path = cls._module_path(module, base)
            if not (path.with_suffix(".py").is_file() or (path / "__init__.py").is_file()):
                raise ValueError(missing)
            return
        try:
            found = importlib.util.find_spec(module.split(".")[0]) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            raise ValueError(missing)

    @classmethod
    def _require_member(cls, module: str, member: str, base: Path) -> None:
        """`from backend.x import y`: y ist ein Untermodul oder auf oberster Ebene von x definiert."""
        path = cls._module_path(module, base)
        if member == "*" or (path / f"{member}.py").is_file() or (path / member / "__init__.py").is_file():
            return
        source_file = path.with_suffix(".py") if path.with_suffix(".py").is_file() else path / "__init__.py"
        try:
            tree = ast.parse(source_file.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            return
        names: set[str] = set()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names.update(t.id for t in targets if isinstance(t, ast.Name))
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                names.update((a.asname or a.name).split(".")[0] for a in node.names)
        if member not in names:
            if source_file.name == "__init__.py":   # Paket: gemeint war ein Untermodul
                raise ValueError(f"Den Import {module}.{member} gibt es nicht — nur vorhandene Module verwenden "
                                 "oder den Code selbst schreiben.")
            raise ValueError(f"{module} hat kein {member} — nur Vorhandenes importieren oder den Code selbst schreiben.")

    @staticmethod
    def _normalized(code: str) -> str:
        """Ohne gemeinsame Einrückung. Kam die Kopfzeile ohne, der Rumpf aber mit der
        Einrückung der Klasse (def ohne, Rumpf mit 8 Leerzeichen), wird der Rumpf auf
        4 zurückgesetzt — gültig wäre beides, lesbar nur das."""
        lines = textwrap.dedent(code).split("\n")
        rest = [line for line in lines[1:] if line.strip()]
        if rest and lines[0].lstrip().startswith(("def ", "async def ")) and not lines[0].startswith((" ", "\t")):
            deepest = min(len(line) - len(line.lstrip(" ")) for line in rest)
            if deepest > 4:
                cut = deepest - 4
                lines = [lines[0]] + [line[cut:] if not line[:cut].strip() else line for line in lines[1:]]
        return "\n".join(lines)

    @classmethod
    def _indented(cls, code: str, indent: str) -> list[str]:
        return [indent + line if line.strip() else "" for line in cls._normalized(code.strip("\n")).split("\n")]

    @classmethod
    def _definition(cls, code: str, name: str):
        """Der Baustein muss GENAU eine Funktion `name` definieren (SyntaxError, wenn
        er kein Python ist; ValueError, wenn er etwas anderes definiert)."""
        tree = ast.parse(cls._normalized(code))
        defs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        if len(tree.body) != 1 or len(defs) != 1:
            raise ValueError(f"Der Baustein für {name} muss genau eine Funktion/Methode enthalten.")
        if defs[0].name != name:
            raise ValueError(f"Der Baustein heißt {name}, definiert aber {defs[0].name}.")
        return defs[0]

    @staticmethod
    def _start_line(node) -> int:
        decorators = getattr(node, "decorator_list", None) or []
        return min([node.lineno, *(d.lineno for d in decorators)])

    @classmethod
    def _replace_function(cls, source: str, func_name: str, new_func_source: str) -> str:
        """
        Ersetzt Funktion/Methode `func_name` (erster Treffer, auch in Klassen) durch
        `new_func_source`, eingerückt wie die alte. Existiert sie nicht, wird sie als
        eigenständige Funktion ans Dateiende angehängt (additiver Fall).

        Wirft `SyntaxError`, wenn `source` selbst kein gültiges Python ist ODER das
        Ergebnis nach dem Einsetzen keins mehr wäre — Regel 4/5: nie eine kaputte
        Datei als vermeintlich gültigen Patch ausgeben.
        """
        tree = ast.parse(source)
        ast.parse(cls._normalized(new_func_source))   # kaputter Baustein -> SyntaxError, bevor etwas passiert
        target_node = None
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
                target_node = node
                break

        lines = source.split("\n")
        if target_node is None:
            if lines and lines[-1] == "":
                lines = lines[:-1]
            new_lines = [*lines, "", "", *cls._indented(new_func_source, ""), ""]
        else:
            start = cls._start_line(target_node)
            indent = " " * target_node.col_offset
            new_lines = [*lines[: start - 1], *cls._indented(new_func_source, indent), *lines[target_node.end_lineno:]]

        new_content = "\n".join(new_lines)
        compile(new_content, "<selfdev-patch-check>", "exec")
        return new_content

    @classmethod
    def _put_method(cls, source: str, qualified: str, code: str, hints: set[str] | None = None) -> str:
        """METHODE Klasse.name: ersetzt die Methode oder fügt sie am Ende der Klasse ein."""
        class_name, _, method_name = qualified.partition(".")
        if not class_name or not method_name or "." in method_name:
            raise ValueError(f"METHODE braucht die Form Klasse.name, nicht „{qualified}“.")
        cls._definition(code, method_name)
        tree = ast.parse(source)
        classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
        klass = next((n for n in classes if n.name == class_name), None)
        if klass is None:
            klass = cls._only_one([n for n in classes if n.name in (hints or set())]) or cls._only_one(classes)
            if klass is None:
                raise ValueError(f"Die Klasse {class_name} gibt es in dieser Datei nicht.")
            logger.info("METHODE %s: Klasse %s gibt es nicht — nehme %s", qualified, class_name, klass.name)
        lines = source.split("\n")
        indent = " " * klass.body[0].col_offset
        existing = next((n for n in klass.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                         and n.name == method_name), None)
        if existing is not None:
            start = cls._start_line(existing)
            lines = [*lines[: start - 1], *cls._indented(code, indent), *lines[existing.end_lineno:]]
        else:
            after = lines[klass.end_lineno:]
            spacer = [""] if after and after[0].strip() else []
            lines = [*lines[: klass.end_lineno], "", *cls._indented(code, indent), *spacer, *after]
        return "\n".join(lines)

    @staticmethod
    def _drop_stray_self(source: str, code: str) -> str:
        """Eine Datei ohne jede Klasse kennt kein self (echt gemessen, Linie S 2026-10-22: „def idle_check_in(self)“
        für user_messages.py) — dann fällt der erste Parameter weg und es wird eine Modulfunktion."""
        try:
            if any(isinstance(n, ast.ClassDef) for n in ast.walk(ast.parse(source))):
                return code
        except SyntaxError:
            return code
        return re.sub(r"^(\s*(?:async\s+)?def\s+\w+\()\s*(?:self|cls)\s*(?:,\s*|(?=\)))", r"\1", code,
                      count=1, flags=re.MULTILINE)

    @staticmethod
    def _has_function(source: str, name: str) -> bool:
        return any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name
                   for n in ast.walk(ast.parse(source)))

    @staticmethod
    def _replaces_module_function(source: str, class_name: str, name: str) -> bool:
        """Gibt es `name` als Modulfunktion, aber nicht als Methode von `class_name`?"""
        tree = ast.parse(source)
        functions = (ast.FunctionDef, ast.AsyncFunctionDef)
        at_module = any(isinstance(n, functions) and n.name == name for n in tree.body)
        in_class = any(isinstance(n, ast.ClassDef) and n.name == class_name
                       and any(isinstance(m, functions) and m.name == name for m in n.body) for n in tree.body)
        return at_module and not in_class

    @staticmethod
    def _only_one(items: list):
        return items[0] if len(items) == 1 else None

    @staticmethod
    def _char_col(line: str, byte_offset: int) -> int:
        """ast zählt Spalten in UTF-8-Bytes — Umlaute davor würden sonst verschieben."""
        return len(line.encode("utf-8")[:byte_offset].decode("utf-8", errors="ignore"))

    @staticmethod
    def _entry_text(dict_name: str, code: str) -> str:
        """Die Einträge als `"schlüssel": wert`-Zeilen. Real geliefert und eindeutig gemeint
        (C2, 2026-09-26): ein ganzes Dict `{"xai": "xAI"}`, Backticks `"xai": "xAI"` und
        die Zuweisung `NAME["xai"] = "xAI"` — die werden umgeformt statt abgelehnt."""
        entry = textwrap.dedent(code).strip().strip("`").strip().rstrip(",").strip()
        assignment = re.fullmatch(rf"{re.escape(dict_name)}\s*\[(.+?)\]\s*=\s*(.+)", entry, re.DOTALL)
        if assignment:
            entry = f"{assignment.group(1).strip()}: {assignment.group(2).strip()}"
        if entry.startswith("{") and entry.endswith("}"):
            try:
                if isinstance(ast.parse(entry, mode="eval").body, ast.Dict):
                    entry = entry[1:-1].strip().rstrip(",").strip()
            except SyntaxError:
                pass
        return entry

    @classmethod
    def _add_dict_entry(cls, source: str, dict_name: str, code: str, hints: set[str] | None = None) -> str:
        """EINTRAG NAME: neue Schlüssel in einem mehrzeiligen Dict auf Modulebene.
        Nur ergänzen — ein vorhandener Schlüssel ist ein Fehler (ändern hieße ersetzen)."""
        tree = ast.parse(source)
        dicts: dict[str, ast.Dict] = {}
        for stmt in tree.body:
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target] if isinstance(stmt, ast.AnnAssign) else []
            for target in targets:
                if isinstance(target, ast.Name) and isinstance(stmt.value, ast.Dict):
                    dicts.setdefault(target.id, stmt.value)
        if dict_name not in dicts:
            named = cls._only_one([name for name in dicts if name in (hints or set())])
            if named is None:
                raise ValueError(f"Ein Dict {dict_name} auf Modulebene gibt es in dieser Datei nicht.")
            logger.info("EINTRAG: Dict %s gibt es nicht — nehme das im Vorschlag genannte %s", dict_name, named)
            dict_name = named
        node = dicts[dict_name]
        entry = cls._entry_text(dict_name, code)
        try:
            parsed = ast.parse("{\n" + entry + "\n}", mode="eval").body
        except SyntaxError:
            # mehrere Einträge untereinander ohne Komma — die wahrscheinlichste Ursache eines echten
            # Fehlschlags im Benchmark („invalid syntax. Perhaps you forgot a comma?“, Zeile 2)
            entry = re.sub(r"([\]\})\"'\w])[ \t]*\n(\s*[\"'])", "\\1,\n\\2", entry)
            parsed = ast.parse("{\n" + entry + "\n}", mode="eval").body
        if not isinstance(parsed, ast.Dict) or not parsed.keys or any(k is None for k in parsed.keys):
            raise ValueError(f"EINTRAG für {dict_name} muss die Form \"schlüssel\": wert haben.")
        existing = {k.value for k in node.keys if isinstance(k, ast.Constant)}
        first_key = next((k for k in node.keys if k is not None), None)
        duplicate = [k.value for k in parsed.keys if isinstance(k, ast.Constant) and k.value in existing]
        if duplicate:
            raise ValueError(f"{dict_name} hat den Eintrag {duplicate[0]!r} schon.")
        lines = source.split("\n")
        if not node.values or node.values[-1].end_lineno == node.end_lineno:
            raise ValueError(f"{dict_name} steht in einer Zeile — dort wird nichts eingefügt.")
        last = node.values[-1]
        line = lines[last.end_lineno - 1]
        col = cls._char_col(line, last.end_col_offset)
        if not line[col:].lstrip().startswith(","):
            lines[last.end_lineno - 1] = line[:col] + "," + line[col:]
        if first_key is None:
            raise ValueError(f"{dict_name} hat keine normalen Einträge, an denen sich die Form ablesen ließe.")
        indent = " " * cls._char_col(lines[first_key.lineno - 1], first_key.col_offset)
        new_lines = cls._indented(entry + ",", indent)
        lines = [*lines[: node.end_lineno - 1], *new_lines, *lines[node.end_lineno - 1:]]
        return "\n".join(lines)

    @staticmethod
    def _add_import(source: str, statement: str) -> str:
        """IMPORT: genau eine import-Zeile, nach dem letzten Import auf Modulebene.
        Steht sie schon da, bleibt alles, wie es ist."""
        statement = statement.strip()
        parsed = ast.parse(statement).body
        if len(parsed) != 1 or not isinstance(parsed[0], (ast.Import, ast.ImportFrom)):
            raise ValueError(f"IMPORT braucht genau eine import-Zeile, nicht „{statement}“.")
        lines = source.split("\n")
        if any(line.strip() == statement for line in lines):
            return source
        tree = ast.parse(source)
        imports = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
        if imports:
            after = imports[-1].end_lineno
        elif tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(getattr(tree.body[0], "value", None), ast.Constant):
            after = tree.body[0].end_lineno   # hinter dem Moduldocstring
        else:
            after = 0
        return "\n".join([*lines[:after], statement, *lines[after:]])

    # ------------------------------------------------------------------
    # Was das Modell von der Datei sieht
    # ------------------------------------------------------------------
    @classmethod
    def _file_context(cls, content: str, suggestion: dict) -> str:
        """Kleine Dateien vollständig. Große als Übersicht: Importe, Signaturen mit
        erster Docstring-Zeile, vollständig nur Funktionen/Methoden/Tabellen, deren
        Namen im Vorschlag stehen — sonst füllt eine 50-KB-Datei das Kontextfenster
        und das Modell läuft ins Zeitlimit (C2, echt gemessen)."""
        if len(content) <= FULL_FILE_MAX_CHARS:
            return f"Aktueller Inhalt:\n{content}"
        try:
            tree = ast.parse(content)
        except SyntaxError:
            return f"Aktueller Inhalt:\n{content}"
        wanted = set(_IDENTIFIER_RE.findall(f"{suggestion.get('description', '')} {suggestion.get('rationale', '')}"))
        lines = content.split("\n")

        def full(node) -> list[str]:
            return lines[cls._start_line(node) - 1: node.end_lineno]

        def signature(node) -> list[str]:
            body_start = node.body[0].lineno if node.body else node.end_lineno
            head = lines[cls._start_line(node) - 1: body_start - 1] or [lines[node.lineno - 1]]
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant) \
                    and isinstance(first.value.value, str):
                head = [*head, lines[first.lineno - 1].rstrip() + (" …" if first.end_lineno > first.lineno else "")]
            return [*head, " " * (node.col_offset + 4) + "..."]

        def assignment(node) -> list[str]:
            names = {t.id for t in getattr(node, "targets", [getattr(node, "target", None)]) if isinstance(t, ast.Name)}
            block = full(node)
            if not names & wanted:
                return block if len(block) <= 3 else [block[0], " " * (node.col_offset + 4) + "# … ausgelassen …", block[-1]]
            if isinstance(node.value, ast.Dict) and len(block) > 14:
                return [*block[:8], " " * (node.col_offset + 4) + "# … weitere Einträge …", *block[-2:]]
            return block

        out: list[str] = []
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                out += full(node)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                out += assignment(node)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out += ["", *(full(node) if node.name in wanted else signature(node))]
            elif isinstance(node, ast.ClassDef):
                out += ["", *lines[cls._start_line(node) - 1: node.lineno]]
                for member in node.body:
                    if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        out += ["", *(full(member) if member.name in wanted else signature(member))]
        text = "\n".join(out)
        if len(text) > OUTLINE_MAX_CHARS:
            text = text[:OUTLINE_MAX_CHARS] + "\n# … (Übersicht gekürzt)"
        return (
            "Die Datei ist groß — hier eine Übersicht: Importe, Signaturen mit erster Docstring-Zeile und "
            "vollständig nur die Stellen, die zur Änderung gehören („…“ = ausgelassen). Ersetze nur "
            "Funktionen/Methoden, die du hier vollständig siehst; neue Bausteine darfst du immer ergänzen.\n\n"
            f"Übersicht:\n{text}"
        )

    @staticmethod
    def _make_diff(target_file: str, old_content: str, new_content: str) -> str:
        """Berechnet einen Unified-Diff mit Python-eigenem `difflib` statt
        das Modell einen schreiben zu lassen — die alte Seite stammt direkt
        aus `old_content`, kann also nie von der echten Datei abweichen
        (siehe Moduldoc)."""
        old_lines = old_content.splitlines(keepends=True)
        new_lines = new_content.splitlines(keepends=True)
        diff_lines = difflib.unified_diff(
            old_lines, new_lines, fromfile=f"a/{target_file}", tofile=f"b/{target_file}",
        )
        text = "".join(diff_lines)
        if not text.endswith("\n"):
            text += "\n"
        return text
