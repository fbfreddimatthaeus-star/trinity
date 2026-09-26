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
import logging
import re
import textwrap
from pathlib import Path

logger = logging.getLogger("trinity.code_gen_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Bis hierhin geht die ganze Datei ins Modell (~4.000 Tokens), darüber eine Übersicht.
FULL_FILE_MAX_CHARS = 14000
OUTLINE_MAX_CHARS = 16000

_CODE_FENCE_RE = re.compile(r"```(?:python)?\s*\n(.*?)```", re.DOTALL)
_FENCE_LINE_RE = re.compile(r"^\s*```\w*\s*$")
_BLOCK_HEADER_RE = re.compile(r"^(FUNKTION|METHODE|EINTRAG|IMPORT):[ \t]*(\S.*?)[ \t]*$", re.MULTILINE)
_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

SYSTEM_PROMPT = (
    "Du bist Trinitys Coding-Agent für Selbst-Verbesserungen. Du bekommst eine Python-Datei (bei großen "
    "Dateien eine Übersicht mit den vollständigen relevanten Stellen) und eine gewünschte Änderung.\n\n"
    "Antworte AUSSCHLIESSLICH mit einem oder mehreren dieser Bausteine, sonst nichts:\n\n"
    "FUNKTION: <name>\n<vollständiger Quelltext der Funktion>\n"
    "  -> ersetzt die Funktion/Methode mit diesem Namen, oder hängt eine neue Funktion ans Dateiende an\n\n"
    "METHODE: <Klasse>.<name>\n<vollständiger Quelltext der Methode>\n"
    "  -> ersetzt diese Methode, oder fügt sie neu am Ende der Klasse ein\n\n"
    "EINTRAG: <NAME_DES_DICTS>\n<\"schlüssel\": wert>\n"
    "  -> fügt einem Dict auf Modulebene (z.B. einer Tabelle wie INTENT_KEYWORDS) einen NEUEN Eintrag hinzu\n\n"
    "IMPORT: <genau eine import-Zeile, z.B. import random>\n"
    "  -> ergänzt einen fehlenden Import oben in der Datei\n\n"
    "Regeln: Funktionen und Methoden immer vollständig (Signatur + ganzer Body), nie nur Ausschnitte. "
    "Die Einrückung richtet das System selbst. Kein Fließtext, keine Erklärung, keine Markdown-Code-Fences. "
    "So wenige Bausteine wie möglich, die Änderung so klein wie möglich und passend zum bestehenden "
    "Code-Stil (Kommentar-Dichte, Namensgebung, Docstrings — siehe umgebender Code)."
)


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

        Gibt {'ok': bool, 'patch_text': str|None, 'error': str|None}
        zurück — 'patch_text' ist bei Erfolg ein mechanisch (nicht vom
        Modell) erzeugter, garantiert wohlgeformter Unified-Diff, siehe
        Moduldoc. Wirft NIE (Regel 4/5) — jeder Fehler kommt als
        {'ok': False, 'error': ...} zurück, führt nie zu einem
        Genehmigungs-Request für nichts.
        """
        target_files = suggestion.get("target_files") or []
        if len(target_files) != 1:
            return {"ok": False, "patch_text": None, "error": "genau 1 Zieldatei erwartet (v1-Scope)"}
        target_file = target_files[0]
        base = base_dir if base_dir is not None else PROJECT_ROOT

        try:
            current_content = (base / target_file).read_text(encoding="utf-8")
        except OSError as exc:
            return {"ok": False, "patch_text": None, "error": f"Zieldatei nicht lesbar: {exc}"}

        user_prompt = (
            f"Datei: {target_file}\n\n"
            f"{self._file_context(current_content, suggestion)}\n\n"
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
            result = self.router.ask(
                SYSTEM_PROMPT, [{"role": "user", "content": user_prompt}], task_type="code", extended_timeout=True
            )
        except Exception as exc:  # noqa: BLE001 — Regel 4/5: nie crashen
            logger.error("CodeGenService: ModelRouter-Aufruf fehlgeschlagen: %s", exc)
            return {"ok": False, "patch_text": None, "error": str(exc)}

        raw = (result.get("text") or "").strip()
        blocks = self._parse_blocks(raw)
        if not blocks:
            return {
                "ok": False, "patch_text": None,
                "error": "Antwort hat nicht das erwartete Baustein-Format (FUNKTION:/METHODE:/EINTRAG:/IMPORT:)",
            }

        try:
            new_content = self._apply_blocks(current_content, blocks)
        except SyntaxError as exc:
            return {"ok": False, "patch_text": None, "error": f"Ergebnis ist kein gültiges Python: {exc}"}
        except ValueError as exc:
            return {"ok": False, "patch_text": None, "error": str(exc)}

        if new_content == current_content:
            return {"ok": False, "patch_text": None, "error": "Ergebnis ist identisch zur bestehenden Datei"}

        patch_text = self._make_diff(target_file, current_content, new_content)
        return {"ok": True, "patch_text": patch_text, "error": None}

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
            if kind == "IMPORT":
                blocks.append((kind, name, name))
                continue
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
            if not lines:
                return []
            blocks.append((kind, name, "\n".join(line.rstrip() for line in lines)))
        return blocks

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
    def _apply_blocks(cls, source: str, blocks: list[tuple[str, str, str]]) -> str:
        """Setzt alle Bausteine nacheinander ein (jeweils auf dem neuen Stand, die
        Zeilen verschieben sich). SyntaxError bei ungültigem Python, ValueError,
        wenn ein Baustein nicht passt (Klasse/Dict fehlt, Name weicht ab, ...)."""
        for kind, name, code in blocks:
            if kind == "FUNKTION":
                cls._definition(code, name)
                source = cls._replace_function(source, name, code)
            elif kind == "METHODE":
                source = cls._put_method(source, name, code)
            elif kind == "EINTRAG":
                source = cls._add_dict_entry(source, name, code)
            else:
                source = cls._add_import(source, name)
        compile(source, "<selfdev-patch-check>", "exec")  # wirft SyntaxError bei ungültigem Ergebnis
        return source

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
    def _put_method(cls, source: str, qualified: str, code: str) -> str:
        """METHODE Klasse.name: ersetzt die Methode oder fügt sie am Ende der Klasse ein."""
        class_name, _, method_name = qualified.partition(".")
        if not class_name or not method_name or "." in method_name:
            raise ValueError(f"METHODE braucht die Form Klasse.name, nicht „{qualified}“.")
        cls._definition(code, method_name)
        tree = ast.parse(source)
        klass = next((n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == class_name), None)
        if klass is None:
            raise ValueError(f"Die Klasse {class_name} gibt es in dieser Datei nicht.")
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
    def _char_col(line: str, byte_offset: int) -> int:
        """ast zählt Spalten in UTF-8-Bytes — Umlaute davor würden sonst verschieben."""
        return len(line.encode("utf-8")[:byte_offset].decode("utf-8", errors="ignore"))

    @classmethod
    def _add_dict_entry(cls, source: str, dict_name: str, code: str) -> str:
        """EINTRAG NAME: neue Schlüssel in einem mehrzeiligen Dict auf Modulebene.
        Nur ergänzen — ein vorhandener Schlüssel ist ein Fehler (ändern hieße ersetzen)."""
        entry = textwrap.dedent(code).strip().rstrip(",")
        parsed = ast.parse("{\n" + entry + "\n}", mode="eval").body
        if not isinstance(parsed, ast.Dict) or not parsed.keys or any(k is None for k in parsed.keys):
            raise ValueError(f"EINTRAG für {dict_name} muss die Form \"schlüssel\": wert haben.")
        tree = ast.parse(source)
        node = None
        for stmt in tree.body:
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target] if isinstance(stmt, ast.AnnAssign) else []
            if any(isinstance(t, ast.Name) and t.id == dict_name for t in targets) and isinstance(stmt.value, ast.Dict):
                node = stmt.value
                break
        if node is None:
            raise ValueError(f"Ein Dict {dict_name} auf Modulebene gibt es in dieser Datei nicht.")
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
