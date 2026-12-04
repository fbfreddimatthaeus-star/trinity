"""
SelfDevOrchestrator — Zieldatei Block 5, der eigentliche Zielpunkt der
Zieldatei: "Trinity identifiziert Verbesserungsbedarf, schreibt Code,
testet, präsentiert Beweis, Nutzer genehmigt/lehnt ab, Trinity deployt nur
nach Okay."

State-Machine pro Vorschlag (persistiert als `status`-Feld in
memory/optimize_queue.json über self_optimize.get_suggestion_by_id() /
update_suggestion() — dieses Modul besitzt keine eigene Storage, sondern
delegiert konsequent):

    proposed -> codegen_running -> testing -> awaiting_approval
                    |                  |            |
                    v                  v            v
              codegen_failed     test_failed   approved -> deploying -> deployed
                                                    |
                                                    v
                                          rejected -> rolled_back
                                          (oder: expired nach Timeout)

Genehmigung ist heilig (Regel ④): kein Schritt vor `awaiting_approval`
berührt jemals den Live-Baum (siehe GitWorkspaceService-Docstring) — die
Isolation ist strukturell, nicht nur eine Konvention in diesem Modul.

Ein Vorschlag gleichzeitig in Bearbeitung (`_worker_lock`) — Ollama
parallelisiert Anfragen an sich selbst nicht gut (dieselbe Beobachtung wie
beim Two-Stage-Antwortsystem in backend/main.py).

Crash-Recovery beim Start: alles außer `awaiting_approval` in einem
nicht-terminalen Zustand (der Prozess ist mitten in codegen_running/
testing gestorben) wird verworfen statt blind fortgesetzt — ein
möglicherweise korrupter Zwischenzustand wird nie stillschweigend
weiterverarbeitet. `awaiting_approval` bleibt unangetastet: die Telegram-
Nachricht und ihr Ablauf-Zeitpunkt sind unabhängig vom Prozess, der
persistierte Poll-Offset (siehe telegram_service.py) holt einen während
der Downtime eingegangenen Klick beim nächsten Start automatisch nach.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.services import challenge_service, change_check, dev_mode, self_optimize
from backend.services import extensions as extensions_service
from backend.services.config import get as cfg_get
from backend.services.extensions import ExtensionManager
from backend.services.git_workspace_service import WORKTREES_DIR
from backend.services.task_manager import TaskCancelled

logger = logging.getLogger("trinity.self_dev_orchestrator")

# Von run_supervised.py gelesen — der Crash-Loop-Schutz dort braucht einen
# Zeitpunkt+Commit, um einen Absturz kurz nach dem Start als vermutlich
# deploy-bezogen einzuordnen (siehe dortiger Kopfkommentar).
LAST_DEPLOY_MARKER = WORKTREES_DIR.parent / "last_deploy.json"

# Zustände, in denen garantiert (noch) ein Worktree existieren könnte —
# bei einem Neustart mitten in einem dieser Zustände wird er verworfen.
_RESUMABLE_UNSAFE_STATUSES = ("codegen_running", "testing")
# 7.2 Schritt 3 (2026-11-07): hier liegt eine vorgeschlagene Erweiterung bis zur Genehmigung — nie in extensions/
EXTENSION_STAGING_DIR = WORKTREES_DIR.parent / "extensions"


class SelfDevOrchestrator:
    def __init__(
        self,
        settings: dict,
        model_router,
        telegram_service,
        code_gen_service,
        self_test_service,
        git_workspace_service,
        broadcast_fn,
        restart_fn,
        challenge=None,
    ):
        self.enabled = cfg_get(settings, "self_dev.enabled", False)
        # 2026-10-25: ChallengeService für die Prüfung vor der Genehmigung (None = keine solche Prüfung)
        self.challenge = challenge
        self.canary_mode = cfg_get(settings, "self_dev.canary_mode", False)
        self.canary_target_file = cfg_get(
            settings, "self_dev.canary_target_file", "backend/services/_selfdev_canary.py"
        )
        self.approval_timeout_hours = cfg_get(settings, "self_dev.approval_timeout_hours", 24)
        # 2026-11-11 (Vorschlag 4 der Bestandsaufnahme): Freigabe auch im Dashboard, wenn Telegram fehlt — nur mit
        # dortiger Anmeldung (backend/dashboard/approvals.available). TrinityCore setzt das; None = nur Telegram.
        self.dashboard_approvals: Callable[[], bool] | None = None
        self.codegen_errors: list[str] = []   # Gründe des letzten gescheiterten Codegen-Laufs
        self.unload_models_before_tests = cfg_get(settings, "self_dev.unload_models_before_tests", True)
        # Linie S, S1.8 (2026-10-21): so lange nach einem genehmigten Deploy fragt Trinity per Telegram, ob die
        # Änderung getan hat, was der Nutzer wollte — daraus entsteht die Kennzahl "echte Wirkung".
        try:
            self.effect_check_hours = float(cfg_get(settings, "self_dev.effect_check_hours", 24))
        except (TypeError, ValueError):
            self.effect_check_hours = 24.0

        self.router = model_router
        self.telegram = telegram_service
        self.code_gen = code_gen_service
        self.self_test = self_test_service
        self.git_workspace = git_workspace_service
        self.broadcast = broadcast_fn
        self.restart = restart_fn
        # 7.2 Schritt 3: genehmigte Erweiterungen anlegen und aktivieren (dasselbe settings-Dict wie TrinityCore)
        self.extensions = ExtensionManager(settings)
        self._settings = settings      # dasselbe Dict: der Entwicklermodus aus dem HUD gilt ohne Neustart (6.4)
        # 2026-10-31: TrinityCore setzt hier den Zwischenstand für den TaskManager (stage_fn(label, anteil)); läuft
        # die Pipeline als Aufgabe, darf stage_fn zwischen zwei Schritten TaskCancelled werfen (Nutzer bricht ab)
        self.stage_fn = None

        self._worker_lock = threading.Lock()
        self._recover_on_startup()

    # ------------------------------------------------------------------
    def _safe_broadcast(self, msg: dict) -> None:
        """Ein Broadcast ist eine reine UI-Benachrichtigung, kein Teil der
        Zustandsmaschine selbst. Real beobachtet (2026-09-20, Testskript-
        Artefakt): ein fehlschlagender Broadcast NACH einer bereits
        erfolgreich verschickten Telegram-Anfrage riss (über die generische
        Except-Klausel in _advance_to_proof_locked()) den bereits validen
        `awaiting_approval`-Zustand wieder auf `infra_failed` zurück, samt
        verworfenem Worktree — ein echter Klick des Nutzers wäre danach ins
        Leere gelaufen (handle_decision() ignoriert alles außer
        `awaiting_approval`). Regel 4: ein kaputter Broadcast darf einen
        bereits korrekt persistierten Zustand nie rückgängig machen."""
        try:
            self.broadcast(msg)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Broadcast fehlgeschlagen (Zustand bleibt unberührt): %s", exc)

    def _recover_on_startup(self) -> None:
        for entry in self_optimize.list_suggestions_by_status(*_RESUMABLE_UNSAFE_STATUSES):
            logger.warning(
                "Selbstentwicklungs-Vorschlag %s war beim letzten Absturz mitten in '%s' — verwerfe",
                entry["id"], entry.get("status"),
            )
            self.git_workspace.discard_worktree(entry["id"])
            self_optimize.update_suggestion(entry["id"], status="discarded_after_crash")

    # ------------------------------------------------------------------
    # Vorschlag -> Beweis (Codegen -> Test -> Telegram-Anfrage)
    # ------------------------------------------------------------------
    def advance_to_proof(self, suggestion_id: str) -> None:
        """Startet die Pipeline für einen `proposed`-Vorschlag als
        Hintergrund-Thread — blockiert den Aufrufer nie."""
        threading.Thread(target=self._advance_to_proof_locked, args=(suggestion_id,), daemon=True).start()

    def run_pipeline_now(self, suggestion_id: str) -> None:
        """Wie advance_to_proof(), aber im aufrufenden Thread (Aufgabe im TaskManager, 2026-10-31) — ein Abbruch
        durch den Nutzer (TaskCancelled) verwirft den Worktree und geht nach oben durch."""
        self._advance_to_proof_locked(suggestion_id)

    def _stage(self, label: str, fraction: float) -> None:
        if self.stage_fn is None:
            return
        try:
            self.stage_fn(label, fraction)
        except TaskCancelled:
            raise
        except Exception as exc:  # noqa: BLE001 — eine Anzeige darf die Pipeline nie stören
            logger.debug("Zwischenstand der Selbstentwicklung nicht gemeldet: %s", exc)

    def _advance_to_proof_locked(self, suggestion_id: str) -> None:
        with self._worker_lock:
            try:
                self._run_pipeline(suggestion_id)
            except TaskCancelled:
                logger.info("Selbstentwicklungs-Vorschlag %s vom Nutzer abgebrochen", suggestion_id)
                self.git_workspace.discard_worktree(suggestion_id)
                self_optimize.update_suggestion(suggestion_id, status="cancelled", error="vom Nutzer abgebrochen")
                raise
            except Exception as exc:  # noqa: BLE001 — Regel 4/5: nie crashen
                logger.error("Selbstentwicklungs-Pipeline für %s abgestürzt: %s", suggestion_id, exc)
                self.git_workspace.discard_worktree(suggestion_id)
                self_optimize.update_suggestion(suggestion_id, status="infra_failed", error=str(exc))

    def _run_pipeline(self, suggestion_id: str) -> None:
        suggestion = self_optimize.get_suggestion_by_id(suggestion_id)
        if suggestion is None:
            return
        if suggestion.get("category") == "new_extension":
            self._run_extension_pipeline(suggestion_id, suggestion)
            return
        # Zieldatei 6.4 / Regel ② (2026-11-10): den Kern ändert Trinity nur im Entwicklermodus, sonst nur Erweiterungen
        if not dev_mode.active(self._settings):
            self._fail(suggestion_id, "needs_dev_mode", dev_mode.CORE_LOCKED)
            return

        self._stage("Lege einen Arbeitszweig an", 0.2)
        base_sha = self.git_workspace.snapshot_live_state()
        ok, worktree_path = self.git_workspace.create_worktree(suggestion_id, base_sha)
        if not ok:
            self_optimize.update_suggestion(suggestion_id, status="infra_failed", error=worktree_path)
            return

        self._stage("Schreibe den Code für den Vorschlag", 0.3)
        self_optimize.update_suggestion(suggestion_id, status="codegen_running")
        patch_text = self._generate_applicable_patch(suggestion, worktree_path)
        if patch_text is None:
            # C2 (2026-09-26): WARUM — vorher stand hier nur dieser Satz, eine echte Diagnose war nicht möglich
            reasons = " | ".join(f"{i}. {e}" for i, e in enumerate(self.codegen_errors, start=1))
            self._fail(suggestion_id, "codegen_failed", f"kein anwendbarer Patch nach 2 Versuchen: {reasons}"
                       if reasons else "kein anwendbarer Patch nach 2 Versuchen")
            return

        self._stage("Prüfe den Code", 0.5)
        self_optimize.update_suggestion(suggestion_id, status="testing")
        # Zieldatei 4.9 (2026-10-22): ein Vorschlag darf bis zu drei Dateien ändern; der Kanarienvogel-Modus gilt
        # nur für genau seine eine Wegwerf-Datei
        canary = self.canary_mode and list(suggestion["target_files"]) == [self.canary_target_file]
        if not canary:
            # P1.0 (2026-09-27, echt gefunden): der erste echt genehmigte Vorschlag brachte zwei Methoden,
            # die nichts aufruft — Tests grün, Wirkung null. Statisch, vor der ~2-min-Suite.
            effect = change_check.check_files(worktree_path, list(suggestion["target_files"]))
            self_optimize.update_suggestion(suggestion_id, effect=effect)
            if not effect.get("ok"):
                self._fail(suggestion_id, "test_failed", "Wirkungsprüfung nicht bestanden: " + "; ".join(effect["problems"]))
                return
            suggestion = {**suggestion, "effect": effect}
        if suggestion.get("category") == "new_intent":
            # 4.2a (2026-09-27): die Testsuite ruft den neuen Handler nie auf — der Rauchtest schon.
            # Vor der ~2-min-Suite: scheitert er, braucht es die Suite nicht mehr.
            probe = self._probe_new_intent(suggestion, worktree_path)
            self_optimize.update_suggestion(suggestion_id, probe=probe)
            if not probe.get("ok"):
                problems = "; ".join(probe.get("problems") or []) or "ohne Ergebnis"
                self._fail(suggestion_id, "test_failed", f"Rauchtest nicht bestanden: {problems}")
                return
            suggestion = {**suggestion, "probe": probe}
        self._stage("Tests laufen", 0.6)
        self._free_model_memory()
        test_entry = self.self_test.run_all(suggestion_id, worktree_path)
        self_optimize.update_suggestion(suggestion_id, test=test_entry)
        if not test_entry.get("overall_pass"):
            self._fail(suggestion_id, "test_failed", "Tests nicht bestanden")
            return

        if not canary:
            # 2026-10-25 (Linie S, „≥ 8/10 mit echter Wirkung“): entstand der Vorschlag aus einer Herausforderung,
            # muss er sie im Worktree bestehen — vorher zeigte das erst die Wirkungsprüfung nach dem Deploy.
            self._stage("Trainingslager im Arbeitszweig", 0.8)
            precheck = self._challenge_precheck(suggestion, worktree_path)
            if precheck is not None:
                self_optimize.update_suggestion(suggestion_id, challenge_precheck=precheck)
                suggestion = {**suggestion, "challenge_precheck": precheck}
                if precheck.get("available") and not precheck.get("passed"):
                    self._fail(suggestion_id, "test_failed", "Trainingslager im Worktree nicht bestanden: "
                               + ", ".join(precheck.get("still_failing") or []))
                    return

        if canary:
            # Nutzer-Entscheidung (siehe STATUS.md): abschaltbarer Kanarien-
            # vogel-Testmodus — automatische Genehmigung NUR für die
            # dedizierte Wegwerf-Zieldatei, nie für echte Vorschläge.
            logger.info("Kanarienvogel-Modus: automatische Genehmigung für %s", suggestion_id)
            self._deploy(suggestion_id, worktree_path, suggestion, auto_approved=True)
            return

        self._stage("Frage dich per Telegram nach der Freigabe", 0.95)
        self._request_approval(suggestion_id, worktree_path, suggestion, test_entry)

    # ------------------------------------------------------------------
    # Erweiterung statt Kern-Diff (Zieldatei 7.2 Schritt 3, Kriterium 2; Nutzer-Freigabe 2026-11-07)
    # ------------------------------------------------------------------
    def _run_extension_pipeline(self, suggestion_id: str, suggestion: dict) -> None:
        """Kein Worktree, kein Codegen, kein Neustart: bauen -> prüfen (dieselben Regeln wie für jede Erweiterung,
        dazu ein Rauchtest der Stichwörter) -> Telegram mit Manifest, Rechten und Inhalt -> nach der Genehmigung
        anlegen und genau diesen Stand aktivieren (_install_extension)."""
        self._stage("Baue die Erweiterung", 0.3)
        self_optimize.update_suggestion(suggestion_id, status="testing")
        folder = self._stage_extension(suggestion_id, suggestion.get("extension") or {})
        ext = extensions_service.load_extension(folder) if folder is not None else None
        if ext is None or not ext.valid:
            self._discard_staging(suggestion_id)
            reason = "; ".join(ext.errors) if ext is not None else "Erweiterung unvollständig"
            self._fail(suggestion_id, "test_failed", f"Erweiterung ungültig: {reason}")
            return
        self._stage("Prüfe die Erweiterung", 0.6)
        probe = self._probe_extension(ext, suggestion)
        self_optimize.update_suggestion(suggestion_id, probe=probe, extension_fingerprint=ext.fingerprint)
        if not probe["ok"]:
            self._discard_staging(suggestion_id)
            self._fail(suggestion_id, "test_failed", "Rauchtest nicht bestanden: " + "; ".join(probe["problems"]))
            return
        # Belegte Plätze (Aussehen, Profil, …) fragt der Resolver — die Nachricht sagt, was die Genehmigung ruhen lässt
        replaces = self.extensions.displaced_by(ext)
        self._stage("Frage dich per Telegram nach der Freigabe", 0.95)
        self._request_approval(suggestion_id, "", {**suggestion, "probe": probe, "extension_fingerprint": ext.fingerprint,
                                                   "replaces": replaces}, {})

    @staticmethod
    def _stage_extension(suggestion_id: str, spec: dict) -> Path | None:
        """Schreibt Manifest und Inhaltsdatei nach EXTENSION_STAGING_DIR/<vorschlag>/<id>/. Nur gültige ids und die
        festen Dateinamen der Typen — der Vorschlag kommt aus einer Datei, die ein Modell mitgefüllt hat."""
        ext_id, manifest, files = spec.get("id"), spec.get("manifest"), spec.get("files")
        allowed = set(extensions_service.CONTENT_FILES.values())
        if (not isinstance(ext_id, str) or not extensions_service.ID_RE.match(ext_id) or not isinstance(manifest, dict)
                or not isinstance(files, dict) or not files or not set(files) <= allowed):
            return None
        folder = EXTENSION_STAGING_DIR / suggestion_id / ext_id
        try:
            shutil.rmtree(folder.parent, ignore_errors=True)
            folder.mkdir(parents=True)
            (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            for name, content in files.items():
                text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=2)
                (folder / name).write_text(text, encoding="utf-8")
        except OSError as exc:
            logger.warning("Erweiterung für %s konnte nicht vorbereitet werden: %s", suggestion_id, exc)
            return None
        return folder

    @staticmethod
    def _discard_staging(suggestion_id: str) -> None:
        shutil.rmtree(EXTENSION_STAGING_DIR / suggestion_id, ignore_errors=True)

    @staticmethod
    def _probe_extension(ext, suggestion: dict) -> dict:
        """Rauchtest wie 4.2a, ohne Modell: ein Skill muss mindestens die Hälfte der Anfragen erkennen, aus denen er
        entstand (und die kein eingebauter Befehl abfängt — sonst käme er nie dran), und darf keine fremde Anfrage
        der letzten 14 Tage kapern (gleiche Regel wie beim Erzeugen)."""
        if ext.type != "skill":
            return {"ok": True, "problems": [], "kind": ext.type}
        from backend.agents.orchestrator import classify_intent, keyword_hit

        keywords = list(ext.content["keywords"])
        examples = [str(t) for t in suggestion.get("examples") or [] if str(t).strip()]
        matched = [t for t in examples
                   if classify_intent(t) == "chat" and any(keyword_hit(k, t.lower()) for k in keywords)]
        members = set(examples)
        foreign = [t for t in self_optimize.recent_user_requests() if t not in members]
        _, broad = self_optimize._narrow_keywords(keywords, examples, foreign)
        problems = []
        if len(matched) * 2 < len(examples) or not examples:
            problems.append(f"erkennt nur {len(matched)} von {len(examples)} Beispiel-Anfragen")
        if broad:
            problems.append(f"zu allgemeine Stichwörter: {', '.join(broad)}")
        return {"ok": not problems, "problems": problems, "kind": "skill", "examples_matched": len(matched),
                "examples": len(examples), "foreign_checked": len(foreign), "keywords": keywords}

    @staticmethod
    def _build_extension_proof_text(suggestion: dict) -> str:
        """Was genehmigt wird: Art, Rechte, wirksamer Inhalt, Rauchtest — es ist Konfiguration, kein Code."""
        spec = suggestion.get("extension") or {}
        manifest = spec.get("manifest") or {}
        ext_type = str(manifest.get("type") or "")
        content = next(iter((spec.get("files") or {}).values()), None)
        preview = extensions_service.content_preview(extensions_service.Extension(
            id=str(spec.get("id") or ""), path=Path("."), manifest=manifest, content=content))
        rights = "; ".join(extensions_service.PERMISSIONS.get(p, p) for p in manifest.get("permissions") or [])
        probe = suggestion.get("probe") or {}
        probe_line = ""
        if probe.get("kind") == "skill":
            probe_line = (f"🧪 Rauchtest: erkennt {probe.get('examples_matched', '?')} von {probe.get('examples', '?')} "
                          f"Beispiel-Anfragen, kapert keine von {probe.get('foreign_checked', 0)} anderen Anfragen "
                          "der letzten 14 Tage\n")
        elif probe.get("kind") == "behavior":
            probe_line = (f"🧪 Prüfung: Profil gültig (höchstens {extensions_service.PROFILE_MAX_CHARS} Zeichen, "
                          "hebt keine Regeln auf); gilt nur für lokale Antworten, identity.md bleibt unverändert\n")
        if suggestion.get("replaces"):
            probe_line += (f"↔️ Ersetzt die aktive Erweiterung: {', '.join(suggestion['replaces'])} "
                           "(sie ruht und lässt sich im Panel zurückholen)\n")
        return (
            "🧩 Trinity schlägt eine neue Erweiterung vor\n\n"
            f"Vorschlag: {suggestion.get('description', '')}\n"
            f"Grund: {suggestion.get('rationale', '')}\n"
            f"Art: {extensions_service.TYPE_LABELS.get(ext_type, ext_type)} · Herkunft: selbst erstellt\n"
            f"Rechte: {rights or 'keine'}\n"
            "Datenzugriffe: keine · eigenes Netzwerk: keins\n"
            + "".join(f"{line}\n" for line in preview) + "\n" + probe_line +
            "Am Kern ändert sich nichts, ein Neustart ist nicht nötig. Rückgängig jederzeit im Panel „Add-ons“.\n\n"
            "Soll ich die Erweiterung anlegen und aktivieren?"
        )

    def _install_extension(self, suggestion_id: str, suggestion: dict) -> None:
        """Nach der Genehmigung: in extensions/ kopieren und GENAU den gezeigten Stand aktivieren (Fingerabdruck aus
        der Prüfung) — die Genehmigung gilt als Freigabe (Nutzer-Entscheidung 2026-11-07)."""
        self_optimize.update_suggestion(suggestion_id, status="deploying")
        spec = suggestion.get("extension") or {}
        ext_id = str(spec.get("id") or "")
        name = str((spec.get("manifest") or {}).get("name") or ext_id)
        source = EXTENSION_STAGING_DIR / suggestion_id / ext_id
        target = extensions_service.EXTENSIONS_DIR / ext_id
        error = None
        if not extensions_service.ID_RE.match(ext_id) or not source.is_dir():
            error = "die vorbereitete Erweiterung fehlt"
        elif target.exists():
            error = f"es gibt schon eine Erweiterung „{ext_id}“"
        else:
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(source, target)
            except OSError as exc:
                error = f"konnte nicht anlegen: {exc}"
            else:
                # die Genehmigung nannte, was ruht — sie gilt als „Stattdessen verwenden“
                ok, message = self.extensions.activate(ext_id, str(suggestion.get("extension_fingerprint") or ""),
                                                       choose=True)
                if not ok:
                    error = message
                    shutil.rmtree(target, ignore_errors=True)
        self._discard_staging(suggestion_id)
        if error is not None:
            self_optimize.update_suggestion(suggestion_id, status="deploy_failed", error=error)
            failure = f"⚠️ Erweiterung nicht angelegt: {error}"
            self.telegram.send_message_sync(failure)
            self._safe_broadcast({"type": "notify", "level": "critical", "text": failure})
            return
        self_optimize.update_suggestion(suggestion_id, status="deployed", deploy={
            "deployed_at": datetime.now(timezone.utc).isoformat(), "extension_id": ext_id,
            "auto_approved": False, "restart_triggered": False,
        })
        confirmation = (f"✅ Genehmigt — die Erweiterung „{name}“ ist angelegt und aktiv. Am Kern hat sich nichts "
                        "geändert. Rückgängig: Panel „Add-ons“ → Deaktivieren oder Löschen.")
        self.telegram.send_message_sync(confirmation)
        self._safe_broadcast({"type": "message", "role": "trinity", "text": confirmation})
        self._safe_broadcast(self.extensions.info())

    def _generate_applicable_patch(self, suggestion: dict, worktree_path: str) -> str | None:
        """Ein Versuch + EIN Reparatur-Retry mit dem echten Fehler (nur ein
        tatsächlicher Fehlschlag ist eine verlässliche Grundlage für einen
        zweiten Versuch, siehe CodeGenService)."""
        wt = Path(worktree_path)
        self.codegen_errors = []

        def guarded(patch_text: str) -> tuple[bool, str, bool]:
            # Security-Review 2026-11-11: ein Diff am Entwicklermodus/an den Schutzlisten wird nie angewendet und auch
            # nicht „repariert“ — sonst lernte das Modell im Retry, die Sperre zu umgehen
            violation = self_optimize.patch_violation(patch_text)
            if violation:
                logger.warning("Selbstentwicklung: Diff abgelehnt — %s", violation)
                self.codegen_errors.append(violation)
                return False, violation, True
            ok, detail = self.git_workspace.apply_patch(worktree_path, patch_text)
            return ok, detail, False

        result = self.code_gen.generate_patch(suggestion, base_dir=wt)
        if not result["ok"]:
            logger.info("Codegen-Versuch 1 fehlgeschlagen: %s", result["error"])
            self.codegen_errors.append(str(result["error"])[:300])
            if not result.get("retryable"):
                return None
            # C2 (2026-09-26, echt gefunden): der Reparatur-Retry griff nur bei einem gescheiterten
            # `git apply` — seit der Diff mechanisch entsteht, passiert das nie. Scheitert dagegen die
            # ANTWORT des Modells (Format, kopiertes Beispiel, unbekannte Klasse), gab es keinen zweiten
            # Versuch. Jetzt bekommt das Modell genau diese Meldung und versucht es einmal neu.
            retry = self.code_gen.generate_patch(suggestion, prior_error=result["error"], base_dir=wt)
            if not retry["ok"]:
                logger.info("Codegen auch nach Reparatur-Retry fehlgeschlagen: %s", retry["error"])
                self.codegen_errors.append(str(retry["error"])[:300])
                return None
            ok, detail, _blocked = guarded(retry["patch_text"])
            if not ok:
                logger.info("Patch-Anwendung nach Reparatur-Retry fehlgeschlagen: %s", detail)
                return None
            return retry["patch_text"]

        ok, detail, blocked = guarded(result["patch_text"])
        if ok:
            return result["patch_text"]
        if blocked:
            return None

        logger.info("Patch-Anwendung Versuch 1 fehlgeschlagen, ein Reparatur-Retry: %s", detail)
        retry = self.code_gen.generate_patch(suggestion, prior_error=detail, base_dir=wt)
        if not retry["ok"]:
            return None
        ok2, detail2, _blocked = guarded(retry["patch_text"])
        if not ok2:
            logger.info("Patch-Anwendung auch nach Reparatur-Retry fehlgeschlagen: %s", detail2)
            return None
        return retry["patch_text"]

    def _probe_new_intent(self, suggestion: dict, worktree_path: str) -> dict:
        examples = [str(text) for text in suggestion.get("examples") or []]
        others = [text for text in self_optimize.recent_user_requests() if text not in examples]
        try:
            probe = self.self_test.run_intent_probe(
                worktree_path, str(suggestion.get("intent_name") or ""), examples, others,
            )
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann eben nicht bestanden
            probe = {"ok": False, "problems": [f"Rauchtest abgestürzt: {exc}"]}
        return probe if isinstance(probe, dict) else {"ok": False, "problems": ["Rauchtest ohne Ergebnis"]}

    def _challenge_precheck(self, suggestion: dict, worktree_path: str) -> dict | None:
        """None = nichts zu prüfen (kein Trainingslager-Beleg, kein Dienst). Ein Absturz zählt als „nicht möglich“ —
        dann entscheidet der Nutzer mit einem Hinweis in der Anfrage (Regel 4: die Pipeline läuft weiter)."""
        if self.challenge is None:
            return None
        try:
            return self.challenge.precheck(suggestion.get("evidence"), worktree_path)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Trainingslager-Prüfung im Worktree abgestürzt: %s", exc)
            return {"available": False, "reason": f"abgestürzt: {exc}"[:200],
                    "challenges": challenge_service.evidence_challenges(suggestion.get("evidence"))}

    def _free_model_memory(self) -> None:
        """2026-09-27 (echt gemessen): mit geladenem 14B-Modell bleiben auf der Referenz-
        Hardware nur 1–2 GB Arbeitsspeicher für die ~1.600 Tests im Worktree. Der Codegen ist
        hier fertig — die lokalen Modelle werden entladen, der nächste Chat lädt sie in ein paar
        Sekunden neu. Abschaltbar (self_dev.unload_models_before_tests), nie ein Absturz."""
        if not self.unload_models_before_tests:
            return
        unload = getattr(getattr(self.router, "local", None), "unload_all", None)
        if not callable(unload):
            return
        try:
            names = unload()
            if isinstance(names, list) and names:
                logger.info("Vor der Testsuite entladen: %s", ", ".join(map(str, names)))
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann eben mit geladenem Modell
            logger.debug("Modelle vor der Testsuite nicht entladen: %s", exc)

    def _fail(self, suggestion_id: str, status: str, error: str) -> None:
        self.git_workspace.discard_worktree(suggestion_id)
        self_optimize.update_suggestion(suggestion_id, status=status, error=error)
        logger.info("Selbstentwicklungs-Vorschlag %s beendet: %s (%s)", suggestion_id, status, error)
        self._report_failure(suggestion_id, status)

    def _report_failure(self, suggestion_id: str, status: str) -> None:
        """2026-10-23 (echt): „starte deinen Selbstentwicklungszyklus“ -> „melde mich, falls ja“ -> Tests rot -> Stille;
        der Nutzer sah nur im Log, dass überhaupt etwas gelaufen war. Jetzt ein Satz per Telegram und im HUD.
        Der Zustand steht vorher schon fest — eine fehlgeschlagene Meldung ändert nichts daran (Regel 4)."""
        entry = self_optimize.get_suggestion_by_id(suggestion_id) or {}
        idea = str(entry.get("description") or entry.get("suggestion") or "").strip()
        if len(idea) > 120:
            idea = idea[:117].rstrip() + "…"
        precheck = entry.get("challenge_precheck") or {}
        if status == "needs_dev_mode":
            outcome = "würde den Kern ändern — das geht nur im Entwicklermodus (Panel Settings → Entwicklermodus)"
        elif status == "codegen_failed":
            outcome = "ließ sich nicht in funktionierenden Code umsetzen"
        elif precheck.get("available") and not precheck.get("passed"):
            outcome = (f"hat im Trainingslager nicht gewirkt ({', '.join(precheck.get('still_failing') or [])} "
                       "weiter nicht bestanden)")
        else:
            pytest_run = (entry.get("test") or {}).get("backend_pytest") or {}
            failed, total = pytest_run.get("failed"), pytest_run.get("total")
            outcome = (f"hat die Prüfung nicht bestanden ({failed} von {total} Tests rot)" if failed and total
                       else "hat die Prüfung nicht bestanden")
        text = f"Selbstentwicklung: Mein Vorschlag „{idea}“ {outcome} — verworfen, an mir wurde nichts geändert."
        if self.telegram is not None:
            try:
                self.telegram.send_message_sync(text)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Fehlschlag-Meldung per Telegram nicht zugestellt: %s", exc)
        self._safe_broadcast({"type": "notify", "level": "info", "text": text})

    def _request_approval(self, suggestion_id: str, worktree_path: str, suggestion: dict, test_entry: dict) -> None:
        is_extension = suggestion.get("category") == "new_extension"
        proof_text = (self._build_extension_proof_text(suggestion) if is_extension
                      else self._build_proof_text(suggestion, test_entry))
        message_id = self.telegram.send_approval_request(suggestion_id, proof_text)
        via_dashboard = False
        if self.dashboard_approvals is not None:
            try:
                via_dashboard = bool(self.dashboard_approvals())
            except Exception:  # noqa: BLE001 — Regel 4: dann eben kein zweiter Kanal
                via_dashboard = False

        # App-Inbox (Stufe B via Electron Main) steht immer direkt zur Verfügung — kein Telegram-Zwang.
        channel = "telegram+app" if message_id is not None else ("dashboard+app" if via_dashboard else "app_inbox")
        expires_at = (datetime.now(timezone.utc) + timedelta(hours=self.approval_timeout_hours)).isoformat()
        self_optimize.update_suggestion(
            suggestion_id,
            status="awaiting_approval",
            approval={
                "requested_at": datetime.now(timezone.utc).isoformat(),
                "telegram_message_id": message_id,
                "channel": channel,
                "expires_at": expires_at,
                "decided_at": None,
                "decision": None,
            },
        )
        self._safe_broadcast({"type": "message", "role": "trinity", "text": proof_text})
        self._safe_broadcast({
            "type": "selfdev_approval_pending",
            "suggestion_id": suggestion_id,
            "title": str(suggestion.get("description") or suggestion_id),
            "category": str(suggestion.get("category") or "core"),
            "target_files": list(suggestion.get("target_files") or []),
            "channel": channel,
            "expires_at": expires_at,
        })
        where = "in der App-Inbox" if message_id is None else "in der App-Inbox & per Telegram"
        self._safe_broadcast({"type": "notify", "level": "info", "text": f"Neuer Selbst-Verbesserungsvorschlag wartet {where}"})

    @staticmethod
    def _build_proof_text(suggestion: dict, test_entry: dict) -> str:
        """Zeigt das ERGEBNIS, nicht den Code (Zieldatei-Regel)."""
        bp = test_entry.get("backend_pytest", {})
        target = ", ".join(suggestion["target_files"])
        probe = suggestion.get("probe") or {}
        effect = suggestion.get("effect")
        effect_line = f"🔎 Wirkung: {change_check.describe(effect)}\n" if effect else ""
        effect_line += challenge_service.describe_precheck(suggestion.get("challenge_precheck"))
        probe_lines = ""
        if probe.get("ok"):
            # 4.2a: was der neue Befehl im fertigen Code tut — Erkennung und benutzte Dienste, kein Code.
            uses = ", ".join(probe.get("uses") or []) or "keine weiteren Dienste"
            probe_lines = (
                f"🧪 Rauchtest: erkennt {probe.get('examples_matched', '?')} der Beispiel-Anfragen, fängt keine "
                f"von {probe.get('foreign_checked', 0)} anderen Anfragen der letzten 14 Tage ab; Probelauf "
                f"ohne Fehler (nutzt: {uses})\n"
                f"Stichwörter: {', '.join(probe.get('keywords') or [])}\n"
            )
        return (
            "🔧 Trinity schlägt eine Selbst-Verbesserung vor\n\n"
            f"Vorschlag: {suggestion.get('description', '')}\n"
            f"Grund: {suggestion.get('rationale', '')}\n"
            f"Betroffene Datei{'en' if len(suggestion['target_files']) > 1 else ''}: {target}\n\n"
            f"✅ Tests: {bp.get('passed', 0)}/{bp.get('total', 0)} bestanden\n"
            f"{effect_line}{probe_lines}\n"
            "Soll ich das übernehmen?"
        )

    # ------------------------------------------------------------------
    # Genehmigung / Ablehnung (aus dem Telegram-Poll-Thread aufgerufen)
    # ------------------------------------------------------------------
    def handle_telegram_update(self, update: dict) -> None:
        """An telegram_service.start_polling() übergebener Callback."""
        if self.handle_effect_callback(update):
            return
        parsed = self.telegram.parse_approval_callback(update)
        if parsed is None:
            return
        action, suggestion_id, callback_query_id, _message_id = parsed
        self.telegram.answer_callback_query(callback_query_id)
        self.handle_decision(suggestion_id, "approve" if action == "approve" else "reject")

    def handle_decision(self, suggestion_id: str, decision: str) -> None:
        """Idempotent (Regel: at-least-once Telegram-Zustellung darf nie
        doppelt deployen): wirkt nur, wenn der Vorschlag noch tatsächlich
        auf eine Entscheidung wartet."""
        suggestion = self_optimize.get_suggestion_by_id(suggestion_id)
        if suggestion is None or suggestion.get("status") != "awaiting_approval":
            logger.info("Entscheidung '%s' für %s ignoriert (nicht mehr awaiting_approval)", decision, suggestion_id)
            return

        message_id = suggestion.get("approval", {}).get("telegram_message_id")
        if message_id:
            self.telegram.clear_approval_buttons(message_id)
        # Testplan 2026-09-27: decision/decided_at blieben bei jeder Entscheidung leer (null).
        self_optimize.update_suggestion(suggestion_id, approval={
            **(suggestion.get("approval") or {}), "decision": decision,
            "decided_at": datetime.now(timezone.utc).isoformat(),
        })

        worktree_path = str(WORKTREES_DIR / suggestion_id)
        is_extension = suggestion.get("category") == "new_extension"
        if decision == "approve" and is_extension:
            self._install_extension(suggestion_id, suggestion)
        elif decision == "approve":
            self._deploy(suggestion_id, worktree_path, suggestion, auto_approved=False)
        else:
            if is_extension:
                self._discard_staging(suggestion_id)
            else:
                self.git_workspace.discard_worktree(suggestion_id)
            self_optimize.update_suggestion(
                suggestion_id,
                status="rolled_back",
                rollback={"rolled_back_at": datetime.now(timezone.utc).isoformat(), "reason": "vom Nutzer abgelehnt"},
            )
            reply = "❌ Abgelehnt — verworfen, keine Änderung vorgenommen."
            self.telegram.send_message_sync(reply)
            self._safe_broadcast({"type": "message", "role": "trinity", "text": reply})
        self._safe_broadcast({"type": "selfdev_approval_resolved", "suggestion_id": suggestion_id, "decision": decision})

    def pending_approvals(self) -> list[dict]:
        """Strukturierte Liste aller Vorschläge im Zustand awaiting_approval für die App-Inbox."""
        out: list[dict] = []
        for entry in self_optimize.list_suggestions_by_status("awaiting_approval"):
            approval = entry.get("approval") or {}
            out.append({
                "suggestion_id": str(entry.get("id") or ""),
                "title": str(entry.get("description") or entry.get("suggestion") or entry.get("id") or ""),
                "rationale": str(entry.get("rationale") or ""),
                "category": str(entry.get("category") or "core"),
                "target_files": list(entry.get("target_files") or []),
                "requested_at": approval.get("requested_at"),
                "expires_at": approval.get("expires_at"),
                "channel": approval.get("channel") or "app_inbox",
                "extension_fingerprint": entry.get("extension_fingerprint"),
            })
        return out

    def decide_from_app(self, suggestion_id: str, approved: bool, actor: str = "app_inbox") -> dict:
        """Direkte Genehmigung oder Ablehnung aus der App-Inbox (nach Server-Nonce / Stufe B)."""
        sid = str(suggestion_id or "").strip()
        if not sid:
            return {"ok": False, "status": "invalid", "suggestion_id": "", "message": "Vorschlags-ID fehlt."}
        suggestion = self_optimize.get_suggestion_by_id(sid)
        if suggestion is None:
            return {"ok": False, "status": "not_found", "suggestion_id": sid, "message": "Vorschlag nicht gefunden."}
        if suggestion.get("status") != "awaiting_approval":
            return {
                "ok": False,
                "status": str(suggestion.get("status") or "unknown"),
                "suggestion_id": sid,
                "message": "Vorschlag wartet nicht mehr auf Freigabe.",
            }
        decision = "approve" if approved else "reject"
        self.handle_decision(sid, decision)
        try:
            from backend.services.audit_log import append as audit_append
            audit_append("selfdev.approve_app" if approved else "selfdev.reject_app", actor=actor, target=sid, ok=True)
        except Exception:  # noqa: BLE001
            pass
        return {
            "ok": True,
            "status": "approved" if approved else "rejected",
            "suggestion_id": sid,
            "message": "Vorschlag freigegeben und wird umgesetzt." if approved else "Vorschlag abgelehnt.",
        }

    @staticmethod
    def _write_last_deploy_marker(commit_sha: str) -> None:
        """Für run_supervised.py's Crash-Loop-Schutz (Nutzer-Entscheidung:
        automatischer Rollback). Best-effort — ein fehlgeschlagenes
        Schreiben darf den Deploy selbst nicht rückgängig machen, es
        bedeutet nur, dass ein späterer Crash nicht als deploy-bezogen
        erkannt würde."""
        try:
            LAST_DEPLOY_MARKER.parent.mkdir(parents=True, exist_ok=True)
            LAST_DEPLOY_MARKER.write_text(
                json.dumps({
                    "commit_sha": commit_sha,
                    "deployed_at_epoch": time.time(),
                    "deployed_at": datetime.now(timezone.utc).isoformat(),
                }),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.warning("Konnte last_deploy-Marker nicht schreiben: %s", exc)

    def _deploy(self, suggestion_id: str, worktree_path: str, suggestion: dict, auto_approved: bool) -> None:
        if not dev_mode.active(self._settings):
            # 6.4: die Freigabe gilt nur im Zeitraum — lief er zwischen Vorschlag und Genehmigung ab, wird nichts übernommen
            self.git_workspace.discard_worktree(suggestion_id)
            self_optimize.update_suggestion(suggestion_id, status="needs_dev_mode", error="Entwicklermodus abgelaufen")
            text = ("Der Entwicklermodus ist inzwischen aus — die genehmigte Änderung am Kern habe ich nicht übernommen, "
                    "an mir wurde nichts geändert.")
            try:
                self.telegram.send_message_sync(text)
            except Exception as exc:  # noqa: BLE001 — Regel 4: die Meldung darf den Abbruch nicht verhindern
                logger.warning("Meldung per Telegram nicht zugestellt: %s", exc)
            self._safe_broadcast({"type": "message", "role": "trinity", "text": text})
            return
        self_optimize.update_suggestion(suggestion_id, status="deploying")
        ok, commit_sha_or_error = self.git_workspace.deploy_target_files(
            worktree_path, suggestion["target_files"], suggestion_id, suggestion.get("description", ""),
            auto_approved=auto_approved,
        )
        self.git_workspace.discard_worktree(suggestion_id)

        if not ok:
            self_optimize.update_suggestion(suggestion_id, status="deploy_failed", error=commit_sha_or_error)
            failure_msg = f"⚠️ Deploy fehlgeschlagen: {commit_sha_or_error}"
            self.telegram.send_message_sync(failure_msg)
            self._safe_broadcast({"type": "notify", "level": "critical", "text": failure_msg})
            return

        self_optimize.update_suggestion(
            suggestion_id,
            status="deployed",
            deploy={
                "deployed_at": datetime.now(timezone.utc).isoformat(),
                "commit_sha": commit_sha_or_error,
                "auto_approved": auto_approved,
                "restart_triggered": True,
            },
        )
        self._write_last_deploy_marker(commit_sha_or_error)
        short_sha = commit_sha_or_error[:8] if len(commit_sha_or_error) >= 8 else commit_sha_or_error
        confirmation = (
            f"✅ Genehmigt — deploye jetzt.\nCommit: {short_sha} — {', '.join(suggestion['target_files'])}\n"
            "Trinity startet kurz neu (ca. 5-10s), Verbindung kommt automatisch wieder."
        )
        if not auto_approved:
            self.telegram.send_message_sync(confirmation)
        self._safe_broadcast({"type": "message", "role": "trinity", "text": confirmation})
        self.restart(f"Selbstentwicklung deployed: {suggestion_id} ({commit_sha_or_error})")

    # ------------------------------------------------------------------
    # Linie S, S1.8 — Wirkungs-Rückfrage: "Hat es getan, was du wolltest?"
    # ------------------------------------------------------------------
    def ask_effect_questions(self, now: datetime | None = None) -> int:
        """Für jeden vom Nutzer genehmigten Deploy, der `effect_check_hours` alt ist und noch nicht
        gefragt wurde: eine Telegram-Nachricht mit Ja/Nein. Idempotent (effect_asked_at). Fehlt Telegram,
        bleibt es still (Regel 5) — der nächste Sweep versucht es wieder. Kanarienvogel-Deploys
        (automatisch genehmigt) fragen nie."""
        if self.telegram is None or not getattr(self.telegram, "configured", False):
            return 0
        now = now or datetime.now(timezone.utc)
        asked = 0
        for entry in self_optimize.list_suggestions_by_status("deployed"):
            deploy = entry.get("deploy") or {}
            if entry.get("effect_asked_at") or deploy.get("auto_approved"):
                continue
            try:
                deployed_at = datetime.fromisoformat(str(deploy.get("deployed_at")))
            except ValueError:
                continue
            if now - deployed_at < timedelta(hours=self.effect_check_hours):
                continue
            short_sha = str(deploy.get("commit_sha") or "")[:8]
            text = (f"Vor {self.effect_check_hours:g} h habe ich das eingebaut: {entry.get('description', '')}"
                    f"{f' (Commit {short_sha})' if short_sha else ''}\n\nHat es getan, was du wolltest?")
            message_id = self.telegram.send_inline_buttons(
                text, [("👍 Ja", f"sd:effect:yes:{entry['id']}"), ("👎 Nein", f"sd:effect:no:{entry['id']}")])
            if message_id is None:
                continue
            self_optimize.update_suggestion(entry["id"], effect_asked_at=now.isoformat(), effect_message_id=message_id,
                                            effect_confirmed=None, confirmed_at=None)
            asked += 1
        return asked

    def handle_effect_callback(self, update: dict) -> bool:
        """True, wenn das Update eine Antwort auf die Wirkungs-Rückfrage war (sd:effect:yes|no:<id>). Nur die
        erste Antwort zählt; die Whitelist prüft schon telegram_service._poll_loop."""
        callback = update.get("callback_query") if isinstance(update, dict) else None
        if not callback:
            return False
        match = re.match(r"^sd:effect:(yes|no):(.+)$", str(callback.get("data", "")))
        if not match:
            return False
        answer, suggestion_id = match.group(1), match.group(2)
        entry = self_optimize.get_suggestion_by_id(suggestion_id)
        if entry is None or not entry.get("effect_asked_at") or entry.get("effect_confirmed") is not None:
            self.telegram.answer_callback_query(str(callback.get("id", "")), "Schon notiert.")
            return True
        confirmed = answer == "yes"
        self_optimize.update_suggestion(suggestion_id, effect_confirmed=confirmed,
                                        confirmed_at=datetime.now(timezone.utc).isoformat())
        self.telegram.answer_callback_query(str(callback.get("id", "")), "Notiert, danke.")
        if entry.get("effect_message_id"):
            self.telegram.clear_approval_buttons(entry["effect_message_id"])
        reply = ("👍 Notiert — die Änderung zählt als wirksam." if confirmed else
                 "👎 Notiert — die Änderung zählt als wirkungslos. Sag mir, was fehlt, dann schlage ich etwas vor.")
        self.telegram.send_message_sync(reply)
        self._safe_broadcast({"type": "message", "role": "trinity", "text": reply})
        return True

    @staticmethod
    def effect_summary() -> dict:
        """Kennzahl "echte Wirkung" (Zieldatei Linie S: ≥8/10): genehmigte Deploys, gefragt, ja, nein, offen."""
        deployed = [e for e in self_optimize.list_suggestions_by_status("deployed")
                    if not (e.get("deploy") or {}).get("auto_approved")]
        asked = [e for e in deployed if e.get("effect_asked_at")]
        yes = sum(1 for e in asked if e.get("effect_confirmed") is True)
        no = sum(1 for e in asked if e.get("effect_confirmed") is False)
        return {"deployed": len(deployed), "asked": len(asked), "yes": yes, "no": no, "open": len(asked) - yes - no}

    # ------------------------------------------------------------------
    # Timeout-Sweep — Regel ⑤ angewendet auf den Genehmigungsflow: eine
    # nie beantwortete Telegram-Anfrage darf nicht ewig hängen bleiben.
    # ------------------------------------------------------------------
    def expire_stale_approvals(self) -> int:
        now = datetime.now(timezone.utc)
        expired = 0
        for entry in self_optimize.list_suggestions_by_status("awaiting_approval"):
            expires_at_raw = entry.get("approval", {}).get("expires_at")
            if not expires_at_raw:
                continue
            try:
                expires_at = datetime.fromisoformat(expires_at_raw)
            except ValueError:
                continue
            if now < expires_at:
                continue
            if entry.get("category") == "new_extension":
                self._discard_staging(entry["id"])
            else:
                self.git_workspace.discard_worktree(entry["id"])
            self_optimize.update_suggestion(
                entry["id"], status="expired",
                rollback={"rolled_back_at": now.isoformat(), "reason": "Genehmigungs-Timeout"},
            )
            expired += 1
            logger.info("Selbstentwicklungs-Vorschlag %s abgelaufen (keine Antwort)", entry["id"])
        return expired
