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

Neuer Ansatz: das Modell liefert NUR den vollständigen neuen Quelltext EINER
benannten Funktion/Methode (Format 'FUNKTION: <name>' + Code) — kein Diff,
keine Zeilennummern, keine Hunk-Arithmetik. `_replace_function()` findet die
Funktion per `ast`-Zeilenbereich (existiert sie nicht: additiver Fall, wird
ans Dateiende angehängt) und baut die neue Datei mechanisch zusammen;
`difflib.unified_diff()` berechnet daraus einen GARANTIERT korrekten,
git-apply-kompatiblen Patch — die alte Seite stammt direkt aus der echten
Datei, kann also nie von der Realität abweichen. Ein `compile()`-Check
verwirft zusätzlich jedes Ergebnis, das kein gültiges Python ist, bevor es
überhaupt als Patch zurückgegeben wird. Trade-off (bewusst akzeptiert):
diese Klasse kann nur EINE Funktion/Methode pro Aufruf ersetzen oder
anfügen — für den v1-Scope (Zieldatei Block 5: "ein Change pro Zyklus",
zusätzlich seit heute in self_optimize.py's Prompt auf additive statt
umstrukturierende Vorschläge hin gebiast) ist das die deutlich häufigere
Änderungsform.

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
from pathlib import Path

logger = logging.getLogger("trinity.code_gen_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]

_CODE_FENCE_RE = re.compile(r"```(?:python)?\s*\n(.*?)```", re.DOTALL)
_FUNCTION_HEADER_RE = re.compile(r"^FUNKTION:\s*(\S+)\s*$", re.MULTILINE)

SYSTEM_PROMPT = (
    "Du bist Trinitys Coding-Agent für Selbst-Verbesserungen. Du bekommst den "
    "aktuellen Inhalt EINER Python-Datei sowie eine gewünschte Änderung. Du "
    "änderst oder ergänzt GENAU EINE Funktion oder Methode dieser Datei.\n\n"
    "Antworte AUSSCHLIESSLICH in diesem Format, sonst nichts:\n"
    "FUNKTION: <exakter Funktions-/Methodenname>\n"
    "<der vollständige neue Quelltext GENAU dieser einen Funktion/Methode, "
    "korrekt eingerückt exakt wie im umgebenden Code>\n\n"
    "Existiert die Funktion/Methode bereits: liefere ihre komplette neue "
    "Fassung (Signatur + kompletter Body), nicht nur den geänderten "
    "Ausschnitt. Existiert sie noch nicht: liefere eine komplett neue, "
    "eigenständige Funktion (wird ans Dateiende angehängt) — kein neuer "
    "Methodenname für eine bestehende Klasse, das kann so nicht platziert "
    "werden. Kein Fließtext, keine Erklärung, keine Markdown-Code-Fences vor "
    "oder nach dem Code. Halte die Änderung so klein wie möglich und passend "
    "zum bestehenden Code-Stil (Kommentar-Dichte, Namensgebung, Docstrings — "
    "siehe umgebender Code)."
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
            f"Aktueller Inhalt:\n{current_content}\n\n"
            f"Gewünschte Änderung: {suggestion.get('description', '')}\n"
            f"Begründung: {suggestion.get('rationale', '')}\n"
        )
        if prior_error:
            user_prompt += (
                f"\nDein letzter Versuch war nicht verwendbar:\n{prior_error}\n\n"
                "Bitte korrigiere das und liefere eine vollständige, korrekte Funktion/Methode."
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
        parsed = self._parse_function_response(raw)
        if parsed is None:
            return {
                "ok": False, "patch_text": None,
                "error": "Antwort hat nicht das erwartete 'FUNKTION: <name>'-Format",
            }
        func_name, new_func_source = parsed

        try:
            new_content = self._replace_function(current_content, func_name, new_func_source)
        except SyntaxError as exc:
            return {"ok": False, "patch_text": None, "error": f"Ergebnis ist kein gültiges Python: {exc}"}

        if new_content == current_content:
            return {"ok": False, "patch_text": None, "error": "Ergebnis ist identisch zur bestehenden Datei"}

        patch_text = self._make_diff(target_file, current_content, new_content)
        return {"ok": True, "patch_text": patch_text, "error": None}

    @staticmethod
    def _parse_function_response(raw: str) -> tuple[str, str] | None:
        """Parst das 'FUNKTION: <name>\\n<code>'-Format (siehe SYSTEM_PROMPT).
        `None` bei jedem Format-Fehler (Regel 4/5: nie crashen, nur sauber
        ablehnen)."""
        match = _FUNCTION_HEADER_RE.search(raw)
        if not match:
            return None
        name = match.group(1)
        body = raw[match.end():].strip()
        fence_match = _CODE_FENCE_RE.search(body)
        if fence_match:
            body = fence_match.group(1).strip()
        if not body:
            return None
        return name, body

    @staticmethod
    def _replace_function(source: str, func_name: str, new_func_source: str) -> str:
        """
        Ersetzt Funktion/Methode `func_name` durch `new_func_source` — per
        `ast`-Zeilenbereich statt Diff/Zeilennummern-Rechnerei (siehe
        Moduldoc für den realen Fund, der diesen Ansatz nötig gemacht hat).
        Existiert `func_name` nicht in `source`, wird der neue Text als
        eigenständige Funktion ans Dateiende angehängt (additiver Fall —
        seit heute auch der von self_optimize.py bevorzugte Vorschlagstyp).

        Wirft `SyntaxError`, wenn `source` selbst kein gültiges Python ist
        ODER das Ergebnis nach dem Einsetzen keins mehr wäre — Regel 4/5:
        nie eine kaputte Datei als vermeintlich gültigen Patch ausgeben.
        """
        tree = ast.parse(source)
        target_node = None
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
                target_node = node
                break

        lines = source.split("\n")
        new_func_lines = new_func_source.rstrip("\n").split("\n")

        if target_node is None:
            # Additiver Fall: neue Top-Level-Funktion ans Dateiende anhängen.
            if lines and lines[-1] == "":
                lines = lines[:-1]
            new_lines = [*lines, "", "", *new_func_lines, ""]
        else:
            start = target_node.lineno
            if target_node.decorator_list:
                start = min(d.lineno for d in target_node.decorator_list)
            end = target_node.end_lineno
            new_lines = [*lines[: start - 1], *new_func_lines, *lines[end:]]

        new_content = "\n".join(new_lines)
        compile(new_content, "<selfdev-patch-check>", "exec")  # wirft SyntaxError bei ungültigem Ergebnis
        return new_content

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
