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
        cleaned = self._extract_diff(raw)
        cleaned = self._strip_leaked_line_numbers(cleaned)
        cleaned = self._fix_hunk_header_counts(cleaned)
        if not self._looks_like_diff(cleaned):
            return {"ok": False, "patch_text": None, "error": "Antwort sieht nicht wie ein Unified-Diff aus"}
        # Real gefundener Fehlschlag-Grund (2026-09-19, drei aufeinander-
        # folgende codegen_failed-Zyklen auf denselben Vorschlag/dieselbe
        # Datei — durch direktes Reproduzieren des Codegen-Aufrufs
        # diagnostiziert): verschiebt eine Änderung eine BESTEHENDE Zeile in
        # einen neuen Block (z.B. einen Aufruf in eine neue Retry-Schleife),
        # "vergisst" das Modell manchmal, diese Zeile im Hunk als entfernt
        # ('-') zu markieren — sie fehlt dann einfach auf der alten Seite,
        # der restliche Hunk-Kontext verschiebt sich um eine Zeile und passt
        # ab da nicht mehr zur echten Datei. `git apply --check` meldet das
        # nur als opakes "patch failed: <datei>:<zeile>"; hier wird
        # stattdessen die konkret abweichende Zeile benannt — ein deutlich
        # besserer Reparatur-Hinweis für den zweiten Versuch (siehe
        # self_dev_orchestrator.py) als die rohe git-Fehlermeldung.
        mismatch = self._hunk_context_mismatch(cleaned, current_content)
        if mismatch:
            return {"ok": False, "patch_text": None, "error": mismatch}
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
    def _fix_hunk_header_counts(text: str) -> str:
        """
        Real häufigster Fehlschlag-Grund (siehe STATUS.md Block-5-
        Kanarienvogel-Zyklen): das Modell zählt die alt/neu-Zeilenanzahl im
        Hunk-Header ('@@ -altStart,altAnzahl +neuStart,neuAnzahl @@') trotz
        expliziter Anweisung ("zähle nach dem Schreiben nach") gelegentlich
        falsch — ein reiner Arithmetik-Fehler, den Python zuverlässiger
        macht als ein 14B-Modell. Die Start-Positionen (altStart/neuStart)
        werden unangetastet gelassen (git apply verträgt kleine Abweichungen
        dort per Kontext-Matching), nur altAnzahl/neuAnzahl werden aus den
        TATSÄCHLICHEN Zeilen des Hunks neu berechnet und die Header-Zeile
        bei Abweichung ersetzt.
        """
        hunk_header_re = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")
        lines = text.split("\n")
        result_lines: list[str] = []
        i = 0
        while i < len(lines):
            match = hunk_header_re.match(lines[i])
            if not match:
                result_lines.append(lines[i])
                i += 1
                continue

            old_start, _old_count, new_start, _new_count, trailer = match.groups()
            body_start = i + 1
            j = body_start
            old_count = new_count = 0
            while j < len(lines) and (lines[j][:1] in (" ", "+", "-") or lines[j].startswith("\\")):
                if lines[j].startswith("\\"):
                    j += 1
                    continue
                marker = lines[j][0]
                if marker in (" ", "-"):
                    old_count += 1
                if marker in (" ", "+"):
                    new_count += 1
                j += 1

            result_lines.append(f"@@ -{old_start},{old_count} +{new_start},{new_count} @@{trailer}")
            result_lines.extend(lines[body_start:j])
            i = j
        return "\n".join(result_lines)

    @staticmethod
    def _hunk_context_mismatch(patch_text: str, base_content: str) -> str | None:
        """
        Prüft für JEDEN Hunk, ob dessen alte Seite (Kontext-'  '- und
        entfernte '-'-Zeilen) tatsächlich mit `base_content` an der laut
        Hunk-Header behaupteten Position übereinstimmt — BEVOR `git apply
        --check` das ohnehin täte. Gibt `None` zurück wenn alles passt,
        sonst eine konkrete, an der abweichenden Zeile festgemachte
        Fehlermeldung (siehe generate_patch()-Aufrufstelle für den realen
        Fund, der das nötig gemacht hat). Läuft nach `_fix_hunk_header_
        counts()` (das nur die Zeilen-ANZAHL korrigiert, nicht den
        tatsächlichen INHALT prüft) — beide Mechanismen ergänzen sich.
        """
        base_lines = base_content.split("\n")
        hunk_header_re = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
        lines = patch_text.split("\n")
        i = 0
        while i < len(lines):
            match = hunk_header_re.match(lines[i])
            if not match:
                i += 1
                continue
            cursor = int(match.group(1)) - 1  # 0-indexiert
            i += 1
            while i < len(lines) and (lines[i][:1] in (" ", "+", "-") or lines[i].startswith("\\")):
                line = lines[i]
                if line.startswith("\\"):
                    i += 1
                    continue
                marker, content = line[0], line[1:]
                if marker in (" ", "-"):
                    actual = base_lines[cursor] if 0 <= cursor < len(base_lines) else None
                    if actual != content:
                        return (
                            f"Hunk-Kontext stimmt nicht mit der echten Datei überein (Zeile {cursor + 1}): "
                            f"dein Patch erwartet dort {content!r}, tatsächlich steht dort {actual!r}. "
                            "Wahrscheinliche Ursache: eine bestehende Zeile wurde beim Verschieben in "
                            "einen neuen Block (z.B. eine neue Schleife/Bedingung) nicht korrekt mit "
                            "einem führenden '-' als entfernt markiert."
                        )
                    cursor += 1
                i += 1
        return None

    @staticmethod
    def _looks_like_diff(text: str) -> bool:
        return bool(text) and ("--- " in text) and ("+++ " in text) and ("@@" in text)
