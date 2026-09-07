"""
CodeGenService — Zieldatei Block 5 "Code-Generierung: Trinity schreibt Code
über das lokale qwen2.5-coder:14b-Modell, nicht über Claude API".

Format-Entscheidung: Unified Diff (nicht "ganze Datei neu schreiben", nicht
strukturiertes JSON) — ein Diff ist mechanisch verifizierbar (`git apply
--check`, siehe GitWorkspaceService), naturgemäß auf den geänderten
Ausschnitt begrenzt und von 14B-Coding-Modellen gut trainiert. Eine
komplette Datei neu zu generieren riskiert bei einem 14B-Modell, dass
unzusammenhängender Code weiter unten in der Datei beim "aus dem
Gedächtnis" Neuschreiben stillschweigend wegfällt.

Diese Klasse liefert EINEN Versuch pro Aufruf (siehe generate_patch());
die Wiederholung mit Reparatur-Hinweis (bei einem von GitWorkspaceService
tatsächlich fehlgeschlagenen `git apply --check`) orchestriert
self_dev_orchestrator.py — nur der ECHTE Anwendungsversuch ist eine
verlässliche Grundlage für einen zweiten Versuch, nicht eine oberflächliche
Formatprüfung hier.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

logger = logging.getLogger("trinity.code_gen_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]

_FENCE_RE = re.compile(r"```(?:diff|patch)?\s*\n(.*?)```", re.DOTALL)

SYSTEM_PROMPT = (
    "Du bist Trinitys Coding-Agent für Selbst-Verbesserungen. Du bekommst "
    "den aktuellen Inhalt EINER Python-Datei (mit Zeilennummern, Format "
    "'N: <Inhalt>') sowie eine gewünschte Änderung. Antworte AUSSCHLIESSLICH "
    "mit einem gültigen Unified-Diff (git-apply-kompatibel, Header "
    "'--- a/<pfad>' und '+++ b/<pfad>') für GENAU diese eine Datei. Kein "
    "Fließtext, keine Erklärung, keine Markdown-Code-Fences — nur der reine "
    "Diff-Text.\n\n"
    "KRITISCH für die Hunk-Header ('@@ -altStart,altAnzahl +neuStart,"
    "neuAnzahl @@'): altAnzahl MUSS exakt der Anzahl an Kontext- plus "
    "entfernten Zeilen in diesem Hunk entsprechen, neuAnzahl exakt der "
    "Anzahl an Kontext- plus hinzugefügten Zeilen — zähle das nach dem "
    "Schreiben des Hunks nach, bevor du antwortest. Bei einer Datei mit "
    "weniger als 30 Zeilen: nimm die GESAMTE Datei als einen einzigen Hunk "
    "(altStart=1, altAnzahl=Gesamtzeilenzahl alt, neuStart=1, "
    "neuAnzahl=Gesamtzeilenzahl neu) statt einen Teilausschnitt zu wählen — "
    "das macht die Zeilenzählung fehlerfrei.\n\n"
    "Halte die Änderung so klein wie möglich und passend zum bestehenden "
    "Code-Stil (Kommentar-Dichte, Namensgebung, Docstrings — siehe "
    "umgebender Code)."
)


class CodeGenService:
    def __init__(self, model_router):
        self.router = model_router

    def generate_patch(self, suggestion: dict, prior_error: str | None = None, base_dir: Path | None = None) -> dict:
        """
        `suggestion` braucht: description, rationale, target_files (Liste
        mit GENAU einem Pfad, v1-Scope — siehe self_optimize.py Denylist).
        `prior_error`: die echte git-apply-Fehlermeldung eines vorherigen
        Versuchs (Reparatur-Runde) — None beim ersten Versuch.
        `base_dir`: wo die Zieldatei GELESEN wird — im produktiven Ablauf
        immer der Worktree-Pfad (siehe self_dev_orchestrator.py), damit
        garantiert genau der Snapshot-Stand gelesen wird, der auch getestet
        wird (nicht der Live-Baum, der sich zwischenzeitlich ändern
        könnte). Default PROJECT_ROOT nur für Standalone-Aufrufe/Tests.

        Gibt {'ok': bool, 'patch_text': str|None, 'error': str|None}
        zurück. 'ok' bedeutet nur "sieht oberflächlich wie ein Diff aus"
        (beginnt mit '--- '/'+++ '/'@@') — die verlässliche Prüfung ist
        GitWorkspaceService.apply_patch()'s `git apply --check`. Wirft NIE
        (Regel 4/5) — jeder Fehler kommt als {'ok': False, 'error': ...}
        zurück, führt nie zu einem Genehmigungs-Request für nichts.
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

        numbered_content = "\n".join(
            f"{i + 1}: {line}" for i, line in enumerate(current_content.splitlines())
        )
        total_lines = current_content.count("\n") + (0 if current_content.endswith("\n") else 1)
        user_prompt = (
            f"Datei: {target_file} ({total_lines} Zeilen)\n\n"
            f"Aktueller Inhalt:\n{numbered_content}\n\n"
            f"Gewünschte Änderung: {suggestion.get('description', '')}\n"
            f"Begründung: {suggestion.get('rationale', '')}\n"
        )
        if prior_error:
            user_prompt += (
                f"\nDein letzter Versuch war kein gültiger Diff — git apply meldete:\n"
                f"{prior_error}\n\nBitte korrigiere das und liefere einen anwendbaren Diff."
            )

        try:
            result = self.router.ask(SYSTEM_PROMPT, [{"role": "user", "content": user_prompt}], task_type="code")
        except Exception as exc:  # noqa: BLE001 — Regel 4/5: nie crashen
            logger.error("CodeGenService: ModelRouter-Aufruf fehlgeschlagen: %s", exc)
            return {"ok": False, "patch_text": None, "error": str(exc)}

        raw = (result.get("text") or "").strip()
        cleaned = self._extract_diff(raw)
        cleaned = self._strip_leaked_line_numbers(cleaned)
        if not self._looks_like_diff(cleaned):
            return {"ok": False, "patch_text": None, "error": "Antwort sieht nicht wie ein Unified-Diff aus"}
        # `git apply` lehnt einen Patch ohne abschließenden Zeilenumbruch als
        # "corrupt patch" ab (real reproduziert) — lokale Modelle liefern
        # die letzte Zeile oft ohne Newline, weil sie schlicht dort aufhören
        # zu generieren. Rein mechanischer Fix, keine Format-Frage.
        if not cleaned.endswith("\n"):
            cleaned += "\n"
        return {"ok": True, "patch_text": cleaned, "error": None}

    @staticmethod
    def _extract_diff(raw: str) -> str:
        """Manche lokalen Modelle halten sich trotz Anweisung nicht an
        'keine Code-Fences' — hier defensiv entfernen, analog zu
        orchestrator.py's JSON-Fence-Stripping."""
        match = _FENCE_RE.search(raw)
        return match.group(1).strip() if match else raw

    @staticmethod
    def _strip_leaked_line_numbers(text: str) -> str:
        """
        Der Prompt zeigt die Datei mit Zeilennummern ('N: <Inhalt>'), damit
        das Modell die Hunk-Header korrekt auszählt (siehe SYSTEM_PROMPT).
        Real beobachtet: gelegentlich übernimmt das Modell dieses 'N: '-
        Präfix versehentlich als Teil des eigentlichen Zeileninhalts in
        einer Kontext-/Hinzufügen-Zeile (z.B. ' 22:     return "x"' statt
        '     return "x"') — das würde wortwörtlich in die Datei geschrieben.
        Hier defensiv wieder entfernt, NUR bei Kontext-/Add-/Remove-Zeilen
        (ein Zeichen ' '/'+'/'-' gefolgt vom Präfix), NIE bei den '---'/
        '+++'-Datei-Headern oder '@@'-Hunk-Headern selbst.
        """
        leak_re = re.compile(r"^([ +\-])(\d+):\s")
        lines = text.split("\n")
        cleaned_lines = []
        for line in lines:
            if line.startswith(("--- ", "+++ ", "@@")):
                cleaned_lines.append(line)
                continue
            match = leak_re.match(line)
            if match:
                marker = match.group(1)
                rest = line[match.end():]
                cleaned_lines.append(f"{marker}{rest}")
            else:
                cleaned_lines.append(line)
        return "\n".join(cleaned_lines)

    @staticmethod
    def _looks_like_diff(text: str) -> bool:
        return bool(text) and ("--- " in text) and ("+++ " in text) and ("@@" in text)
