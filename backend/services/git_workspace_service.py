"""
GitWorkspaceService — einziger Besitzer aller Git-Operationen für die
Selbstentwicklungs-Pipeline (Zieldatei Block 5). Kein anderer Teil des
Codes ruft `git` selbst auf.

Isolationsprinzip (siehe STATUS.md/Plan-Notizen zu Block 5): kein von
Trinity generierter Code berührt jemals den laufenden Baum vor expliziter
Genehmigung.

    1. snapshot_live_state()  — ein Commit ohne Branch aus einem Wegwerf-
       Index macht eine Momentaufnahme des TATSÄCHLICH LAUFENDEN Stands
       inkl. neuer Dateien (der Live-Baum kann dirty sein — ein reines
       HEAD-Checkout würde veralteten Code testen). Das LIEST nur, verändert
       weder den Live-Baum noch den echten Index.
    2. create_worktree(...)   — `git worktree add` checkt genau diesen
       Snapshot in einem komplett separaten Verzeichnis aus
       (`.selfdev/worktrees/<id>/`), das der laufende Backend-Prozess nie
       anfasst.
    3. apply_patch(...)       — Kandidaten-Diff (von CodeGenService) wird
       NUR im Worktree angewendet, mit `--check`-Trockenlauf zuerst.
    4. Tests laufen im Worktree (SelfTestService).
    5. Erst bei Genehmigung: deploy_target_files(...) kopiert NUR die
       explizit benannten Zieldateien in den Live-Baum und committet NUR
       diese — alle anderen (auch bereits vorhandenen, nicht mit dieser
       Änderung zusammenhängenden) Unterschiede im Live-Baum bleiben
       unangetastet.
    6. Bei Ablehnung: discard_worktree(...) löscht Worktree + Branch — es
       gab nie einen Zeitpunkt, an dem der Live-Baum etwas Ungeprüftes
       enthielt. "Rollback bei Ablehnung" ist dadurch strukturell erfüllt,
       nicht nachträglich implementiert.

v1-Scope: nur `backend/`-Dateien (siehe SELF_DEV_PROTECTED_PATHS in
self_optimize.py) — kein `electron/`-Test-Lauf, kein node_modules-Handling
nötig.

Jede Methode gibt `(ok: bool, detail: str)` zurück und wirft NIE (Regel 4/5,
gleiche Konvention wie local_llm_service.py) — ein kaputter/hängender
Git-Aufruf darf die Pipeline nie zum Absturz bringen, nur diesen einen
Schritt scheitern lassen.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

logger = logging.getLogger("trinity.git_workspace_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKTREES_DIR = PROJECT_ROOT / ".selfdev" / "worktrees"
GIT_TIMEOUT_SECONDS = 30


def _run(args: list[str], cwd: Path, timeout: int = GIT_TIMEOUT_SECONDS, env: dict | None = None) -> tuple[bool, str]:
    """
    Gibt (ok, text) zurück. Real gefundener Bug: bei Erfolg NUR stdout
    zurückgeben, nie stdout+stderr vermischt — git schreibt auf einem
    core.autocrlf=true-Repo (Windows-Standardempfehlung) bei praktisch
    jedem Befehl, der eine Datei berührt, Hinweiszeilen wie "warning: ...
    LF will be replaced by CRLF ..." nach STDERR. Ein Aufrufer, der den
    Rückgabewert als reinen Wert parst (z.B. snapshot_live_state() erwartet
    von `stash create` NUR den Commit-SHA), bekam durch die Vermischung
    Warnzeilen VOR dem eigentlichen SHA und übergab diesen kompletten
    Textblock an `git worktree add` — das schlug mit "invalid reference"
    fehl, obwohl der eigentliche stash-Befehl erfolgreich war. Bei einem
    Fehlschlag (returncode != 0) bleibt stdout+stderr kombiniert, damit
    Fehlermeldungen (die git meist nach stderr schreibt) für Menschen
    lesbar in den Rückgabewert einfließen.
    """
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        if result.returncode == 0:
            return True, (result.stdout or "").strip()
        combined = (result.stdout or "") + (result.stderr or "")
        return False, combined.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        logger.error("git %s fehlgeschlagen: %s", " ".join(args), exc)
        return False, str(exc)


class GitWorkspaceService:
    def __init__(self):
        WORKTREES_DIR.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    def snapshot_live_state(self) -> str:
        """Gibt einen Commit-SHA zurück, der exakt dem entspricht, was
        gerade im Live-Baum liegt (committet oder nicht, auch neue Dateien).
        Fällt bei einem sauberen Baum oder bei einem Fehler auf HEAD
        zurück — nie ein leerer/ungültiger Rückgabewert.

        2026-09-27 (echt gefunden): vorher `git stash create --include-untracked`
        — `stash create` kennt die Option gar nicht und nahm sie als Stash-
        NACHRICHT ("On <branch>: --include-untracked"). Neue, noch nicht
        committete Dateien fehlten so im Worktree (der Rauchtest aus 4.2a fand
        sein eigenes Modul nicht). Jetzt nimmt ein Wegwerf-Index
        (GIT_INDEX_FILE) den ganzen Live-Baum auf (`add -A`, .gitignore gilt),
        daraus wird ein Commit ohne Branch — der echte Index und der Live-Baum
        bleiben unberührt."""
        ok_head, head = _run(["rev-parse", "HEAD"], PROJECT_ROOT)
        head = head.strip() if ok_head else ""
        return self._commit_working_tree(head) or head

    def _commit_working_tree(self, head: str) -> str:
        folder = Path(tempfile.mkdtemp(prefix="trinity-index-"))
        env = {**os.environ, "GIT_INDEX_FILE": str(folder / "index")}
        try:
            if head and not _run(["read-tree", head], PROJECT_ROOT, env=env)[0]:
                return ""
            pathspec = ["."]
            try:
                # Frühere Worktrees liegen (außer im Sandkasten) unter .selfdev/ im Projekt — nie mit aufnehmen.
                worktrees = WORKTREES_DIR.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
                # Testplan 2026-09-27 (echt): im echten Repo ignoriert .gitignore den Ordner schon — ein
                # ausdrücklicher Ausschluss eines ignorierten Pfads lässt `git add` mit Fehler abbrechen.
                if not _run(["check-ignore", "-q", worktrees], PROJECT_ROOT)[0]:
                    pathspec.append(f":(exclude){worktrees}")
            except ValueError:
                pass
            ok, detail = _run(["add", "-A", "--", *pathspec], PROJECT_ROOT, timeout=120, env=env)
            if not ok:
                logger.warning("Momentaufnahme des Live-Baums fehlgeschlagen: %s", detail)
                return ""
            ok, tree = _run(["write-tree"], PROJECT_ROOT, env=env)
            if not ok or not tree:
                return ""
            if head and _run(["rev-parse", f"{head}^{{tree}}"], PROJECT_ROOT)[1] == tree:
                return head   # nichts geändert
            parents = ["-p", head] if head else []
            ok, sha = _run(["commit-tree", tree, *parents, "-m", "selfdev: Momentaufnahme des Live-Baums"],
                           PROJECT_ROOT, env=env)
            return sha if ok else ""
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def create_worktree(self, suggestion_id: str, base_sha: str) -> tuple[bool, str]:
        """Gibt (ok, worktree_path_als_str oder Fehlermeldung) zurück."""
        if not base_sha:
            return False, "kein gültiger Basis-Commit (snapshot_live_state fehlgeschlagen)"
        worktree_path = WORKTREES_DIR / suggestion_id
        if worktree_path.exists():
            return False, f"Worktree existiert bereits: {worktree_path}"
        branch = f"selfdev/{suggestion_id}"
        ok, output = _run(
            ["worktree", "add", "-b", branch, str(worktree_path), base_sha], PROJECT_ROOT
        )
        if not ok:
            return False, output
        return True, str(worktree_path)

    def apply_patch(self, worktree_path: str, patch_text: str) -> tuple[bool, str]:
        """Wendet einen Unified-Diff-Patch NUR im Worktree an. Trockenlauf
        (`--check`) zuerst — ein von qwen2.5-coder erzeugter, nicht
        anwendbarer Patch scheitert hier sauber, statt den Worktree in
        einen halb-gepatchten Zustand zu bringen."""
        wt = Path(worktree_path)
        patch_file = wt / ".selfdev_candidate.patch"
        try:
            # newline="\n" erzwingen (statt Path.write_text()'s Default, das
            # unter Windows \n -> \r\n übersetzt): real reproduziert, dass
            # `git apply` sonst gegen Kontextzeilen scheitert, die durch
            # core.autocrlf=true im Worktree als CRLF ausgecheckt wurden —
            # git selbst arbeitet intern immer LF-normalisiert, eine per
            # Windows-Textmodus CRLF-verseuchte .patch-Datei passt dann
            # nicht mehr exakt. Der Diff-INHALT (patch_text) kommt ohnehin
            # schon LF-basiert vom Modell, hier wird nur die Übersetzung
            # beim Schreiben unterbunden.
            with open(patch_file, "w", encoding="utf-8", newline="\n") as f:
                f.write(patch_text)
        except OSError as exc:
            return False, f"Patch konnte nicht geschrieben werden: {exc}"

        ok_check, detail_check = _run(["apply", "--check", str(patch_file)], wt)
        if not ok_check:
            patch_file.unlink(missing_ok=True)
            return False, f"Patch nicht anwendbar (--check): {detail_check}"

        ok_apply, detail_apply = _run(["apply", str(patch_file)], wt)
        patch_file.unlink(missing_ok=True)
        if not ok_apply:
            return False, f"Patch-Anwendung fehlgeschlagen: {detail_apply}"
        return True, "Patch angewendet"

    def deploy_target_files(
        self, worktree_path: str, target_files: list[str], suggestion_id: str, description: str,
        auto_approved: bool = False,
    ) -> tuple[bool, str]:
        """Kopiert NUR die benannten Zieldateien vom Worktree in den Live-
        Baum und committet NUR diese Pfade — alle anderen, unabhängig
        davon im Live-Baum vorhandenen Änderungen bleiben unberührt (real
        relevant: der Live-Baum hat i.d.R. weitere, unabhängige laufende
        Arbeit). Gibt (ok, commit_sha oder Fehlermeldung) zurück."""
        wt = Path(worktree_path)
        for rel_path in target_files:
            src = wt / rel_path
            dst = PROJECT_ROOT / rel_path
            if not src.exists():
                return False, f"Zieldatei fehlt im Worktree: {rel_path}"
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
            except OSError as exc:
                return False, f"Kopieren fehlgeschlagen ({rel_path}): {exc}"

        ok_add, detail_add = _run(["add", "--", *target_files], PROJECT_ROOT)
        if not ok_add:
            return False, f"git add fehlgeschlagen: {detail_add}"

        approval_line = (
            "Automatisch generiert und getestet, per Kanarienvogel-Testmodus automatisch genehmigt "
            "(self_dev.canary_mode) — KEIN echter Nutzer-Genehmigungsschritt."
            if auto_approved else
            "Automatisch generiert und getestet, vom Nutzer per Telegram genehmigt."
        )
        commit_msg = (
            f"Selbstentwicklung: {description}\n\n"
            f"{approval_line}\n"
            f"Vorschlag-ID: {suggestion_id}\n\n"
            f"Co-Authored-By: Trinity Self-Dev <noreply@trinity.local>"
        )
        ok_commit, detail_commit = _run(["commit", "-m", commit_msg, "--", *target_files], PROJECT_ROOT)
        if not ok_commit:
            return False, f"git commit fehlgeschlagen: {detail_commit}"

        ok_sha, sha = _run(["rev-parse", "HEAD"], PROJECT_ROOT)
        return (True, sha.strip()) if ok_sha else (True, "committet, SHA nicht ermittelbar")

    def discard_worktree(self, suggestion_id: str) -> tuple[bool, str]:
        """Löscht Worktree + Branch. Wird für Ablehnung UND für
        fehlgeschlagene Codegen-/Test-Läufe genutzt — in beiden Fällen war
        im Live-Baum nie etwas davon sichtbar."""
        worktree_path = WORKTREES_DIR / suggestion_id
        branch = f"selfdev/{suggestion_id}"

        ok, detail = _run(["worktree", "remove", "--force", str(worktree_path)], PROJECT_ROOT)
        if not ok:
            # Windows-Datei-Locks sind ein bekanntes Randproblem — best-effort
            # Fallback statt die Pipeline daran scheitern zu lassen.
            shutil.rmtree(worktree_path, ignore_errors=True)
            _run(["worktree", "prune"], PROJECT_ROOT)

        ok_branch, detail_branch = _run(["branch", "-D", branch], PROJECT_ROOT)
        if not ok_branch:
            logger.warning("Branch %s konnte nicht gelöscht werden: %s", branch, detail_branch)
        return True, "Worktree verworfen"

    def revert_last_deploy(self, commit_sha: str) -> tuple[bool, str]:
        """Für den Crash-Loop-Schutz (siehe self_dev_orchestrator.py) —
        rollt EINEN genehmigten Deploy-Commit zurück, wenn der Prozess
        danach wiederholt abstürzt."""
        if not commit_sha:
            return False, "kein Commit-SHA angegeben"
        return _run(["revert", "--no-edit", commit_sha], PROJECT_ROOT)
