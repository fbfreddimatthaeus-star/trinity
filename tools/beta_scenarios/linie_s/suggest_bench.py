"""Wirkungs-Benchmark (Linie S, S1 „Vorschlags-Benchmark“, 2026-10-25): wie oft macht die Selbstentwicklung aus einem
Trainingslager-Beleg einen Vorschlag, der bis zur Genehmigung kommt UND seinen Anlass im Worktree behebt?

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.suggest_bench --evidence-run 2026-10-25_125403
        [--runs 3] [--only befehl-windows,e05] [--out <ordner>]

Je Beleg und Lauf genau Trinitys Weg, nur im Sandkasten und mit Telegram-Attrappe:
  generate_structured_suggestion (Planer Groq durch die Datenschleuse, Rückfall lokal)
  -> SelfDevOrchestrator._run_pipeline (Code-Spezialist, Wirkungsprüfung, Testsuite im Worktree,
     Trainingslager im Worktree) -> Genehmigungsanfrage an die Attrappe.
Nichts wird deployt, jeder Worktree wird verworfen. Eingabe sind die Fehlschläge eines gespeicherten Trainingslager-
Laufs (offen aus challenge/results, die Anzahlen des verdeckten Satzes aus dem Privatordner) — sie werden als Belege
in den Sandkasten geschrieben, nie nach logs/challenges.json. Echte logs/, memory/, config/, .selfdev/ und der Vault
bleiben unberührt (Prüfsummen vorher/nachher). Fortsetzbar: fertige Läufe stehen in laeufe.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from . import private, s2

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
RESULTS_DIR = HERE / "results"
WORK_ROOT = Path(tempfile.gettempdir()) / "trinity-suggest-bench"
CHALLENGE_RESULTS = PROJECT_ROOT / "tools" / "beta_scenarios" / "challenge" / "results"


def _save(path: Path, data) -> None:
    path.write_text(json.dumps(anonymized(data), ensure_ascii=False, indent=2), encoding="utf-8")


def anonymized(data, names: set[str] | None = None):
    """Ergebnisse liegen im Repo — Testausgaben enthalten Pfade mit dem Benutzernamen (echt 2026-10-25), Antworten
    den Namen aus identity.md. Wie s2.run_question: jeder Text durch s2.anonymize."""
    names = s2.personal_names() if names is None else names
    if isinstance(data, str):
        return s2.anonymize(data, names)
    if isinstance(data, list):
        return [anonymized(item, names) for item in data]
    if isinstance(data, dict):
        return {key: anonymized(value, names) for key, value in data.items()}
    return data


def cause_of(evidence: dict) -> str:
    """„herausforderung:befehl-windows:backend/…:classify_intent“ -> „befehl-windows“."""
    return str(evidence.get("key") or "").split(":")[1] if ":" in str(evidence.get("key") or "") else ""


def load_run_records(run_id: str) -> list[dict]:
    """Offene Ergebnisse aus dem Repo, verdeckte aus dem Privatordner (nur für deren Anzahl im Laufeintrag)."""
    records = []
    for folder in (CHALLENGE_RESULTS / run_id, private.private_dir() / "challenge" / "results" / run_id):
        file = folder / "ergebnisse.json"
        if file.is_file():
            records += json.loads(file.read_text(encoding="utf-8"))
    if not any(not r.get("hidden") for r in records):
        raise SystemExit(f"Kein gespeicherter Trainingslager-Lauf {run_id} mit offenen Ergebnissen")
    return records


class FakeTelegram:
    """Nimmt Genehmigungsanfragen und Meldungen entgegen, schickt nichts."""

    def __init__(self):
        self.approvals: list[str] = []
        self.messages: list[str] = []

    def send_approval_request(self, suggestion_id: str, text: str) -> str:
        self.approvals.append(text)
        return f"bench-{suggestion_id}"

    def send_message_sync(self, text: str) -> bool:
        self.messages.append(text)
        return True

    def __getattr__(self, name):            # clear_approval_buttons & Co. — im Benchmark nie nötig
        return lambda *args, **kwargs: None


def build_pipeline():
    """Dieselben Dienste wie TrinityCore (backend/main.py), ohne Oberfläche, Stimme und RAG."""
    from backend.agents.self_dev_orchestrator import SelfDevOrchestrator
    from backend.main import TrinityCore
    from backend.services.budget_guard import BudgetGuard
    from backend.services.challenge_service import ChallengeService
    from backend.services.cloud_llm_service import CloudLLMService
    from backend.services.code_gen_service import CodeGenService
    from backend.services.config import DEFAULT_PRIMARY_MODEL, load_settings
    from backend.services.config import get as cfg_get
    from backend.services.data_gate import local_query_shortener
    from backend.services.git_workspace_service import GitWorkspaceService
    from backend.services.llm_service import LLMService
    from backend.services.local_llm_service import LocalLLMService
    from backend.services.model_router import ModelRouter
    from backend.services.self_test_service import SelfTestService
    from backend.services.specialists import CodeSpecialistRouter

    settings = load_settings()
    budget = BudgetGuard(settings)
    llm = LLMService(settings, budget_guard=budget)
    local = LocalLLMService(settings)
    cloud = CloudLLMService(settings, budget_guard=budget)
    shortener = local_query_shortener(local, cfg_get(settings, "local_llm.primary_model", DEFAULT_PRIMARY_MODEL))
    cloud.set_gate_shortener(shortener)
    llm.data_gate.shortener = shortener
    router = ModelRouter(settings, llm, local, cloud_llm_service=cloud)
    telegram = FakeTelegram()
    orch = SelfDevOrchestrator(settings, router, telegram, CodeGenService(CodeSpecialistRouter(router, cloud, load_settings)),
                               SelfTestService(settings), GitWorkspaceService(), lambda msg: None,
                               lambda *a, **k: None, challenge=ChallengeService(settings))

    def planner(system_prompt: str, prompt: str):
        return TrinityCore._self_dev_planner(SimpleNamespace(cloud=cloud), system_prompt, prompt)

    return SimpleNamespace(router=router, local=local, orch=orch, telegram=telegram, planner=planner)


def run_once(pipe, evidence: dict, number: int) -> dict:
    """Ein Lauf zu genau einem Beleg: Vorschlag -> Pipeline -> Ergebnis. Danach ist kein Worktree mehr übrig."""
    from backend.services import self_optimize

    original = self_optimize.collect_evidence
    self_optimize.OPTIMIZE_QUEUE_PATH.write_text("[]", encoding="utf-8")       # jeder Lauf ohne frühere Vorschläge
    self_optimize.collect_evidence = lambda now=None, days=self_optimize.EVIDENCE_LOOKBACK_DAYS: [
        item for item in original(now=now, days=days) if item["key"] == evidence["key"]]
    patches: list[str | None] = []
    generate = pipe.orch._generate_applicable_patch

    def capture(suggestion, worktree_path):
        patch = generate(suggestion, worktree_path)
        patches.append(patch)
        return patch

    pipe.orch._generate_applicable_patch = capture
    pipe.telegram.approvals.clear()
    pipe.telegram.messages.clear()
    started = time.monotonic()
    record = {"cause": cause_of(evidence), "challenges": list(evidence.get("challenges") or []), "lauf": number}
    try:
        suggestion = self_optimize.generate_structured_suggestion(model_router=pipe.router, planner=pipe.planner)
        record["vorschlag"] = None if suggestion is None else {
            k: suggestion.get(k) for k in ("description", "rationale", "target_files", "category", "planned_by")}
        if suggestion is not None:
            pipe.orch._run_pipeline(suggestion["id"])
            entry = self_optimize.get_suggestion_by_id(suggestion["id"]) or {}
            if entry.get("status") == "awaiting_approval":
                pipe.orch.git_workspace.discard_worktree(suggestion["id"])
            record.update(status=entry.get("status"), error=str(entry.get("error") or "")[:400] or None,
                          patch=patches[-1] if patches else None, tests=(entry.get("test") or {}).get("backend_pytest"),
                          precheck=entry.get("challenge_precheck"),
                          anfrage=pipe.telegram.approvals[-1] if pipe.telegram.approvals else None,
                          meldung=pipe.telegram.messages[-1] if pipe.telegram.messages else None)
    except Exception as exc:  # noqa: BLE001 — ein kaputter Lauf soll die übrigen nicht verhindern
        record["absturz"] = f"{type(exc).__name__}: {exc}"[:400]
    finally:
        self_optimize.collect_evidence = original
        pipe.orch._generate_applicable_patch = generate
    record["sekunden"] = round(time.monotonic() - started, 1)
    record["wirksam"] = record.get("status") == "awaiting_approval" and bool((record.get("precheck") or {}).get("passed"))
    return record


def summarize(records: list[dict]) -> dict:
    def share(key):
        return sum(1 for r in records if key(r))

    tests_ok = share(lambda r: (r.get("tests") or {}).get("failed") == 0 and (r.get("tests") or {}).get("total"))
    return {"laeufe": len(records), "vorschlag": share(lambda r: r.get("vorschlag")),
            "code": share(lambda r: r.get("status") not in (None, "codegen_failed", "infra_failed")),
            "tests_gruen": tests_ok,
            "anlass_bestanden": share(lambda r: (r.get("precheck") or {}).get("passed")),
            "wirksam": share(lambda r: r.get("wirksam")),
            "rueckschritte": sum(len((r.get("precheck") or {}).get("regressions") or []) for r in records),
            "minuten": round(sum(r.get("sekunden") or 0 for r in records) / 60, 1)}


def report(meta: dict, records: list[dict]) -> str:
    total = summarize(records)
    lines = [f"# Wirkungs-Benchmark {meta['date'][:10]} — Belege aus Trainingslager-Lauf {meta['evidence_run']}", "",
             f"**Wirksam bis zur Genehmigung: {total['wirksam']} von {total['laeufe']}** (Vorschlag gemacht, Code "
             "angewendet, Tests grün, Anlass im Worktree bestanden)", "",
             "| Beleg | Läufe | Vorschlag | Code | Tests grün | Anlass bestanden | wirksam | Rückschritte |",
             "|---|---|---|---|---|---|---|---|"]
    for cause in dict.fromkeys(r["cause"] for r in records):
        s = summarize([r for r in records if r["cause"] == cause])
        lines.append(f"| {cause} | {s['laeufe']} | {s['vorschlag']} | {s['code']} | {s['tests_gruen']} | "
                     f"{s['anlass_bestanden']} | {s['wirksam']} | {s['rueckschritte']} |")
    lines += ["", f"Dauer: {total['minuten']} min. Commit {meta['commit'][:7]}.", "", "## Vorschläge", ""]
    for r in records:
        idea = (r.get("vorschlag") or {}).get("description") or "— kein Vorschlag —"
        pre = r.get("precheck") or {}
        outcome = "✅ wirksam" if r.get("wirksam") else (r.get("absturz") or r.get("status") or "kein Vorschlag")
        if pre.get("available") and not pre.get("passed"):
            outcome += f" (weiter rot: {', '.join(pre.get('still_failing') or [])})"
        lines.append(f"- **{r['cause']} #{r['lauf']}** ({(r.get('vorschlag') or {}).get('planned_by') or '—'}): "
                     f"{idea[:300]} → {outcome}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--evidence-run", required=True, help="gespeicherter Trainingslager-Lauf (challenge/results)")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--only", default="", help="nur diese Belege (Anlass, z.B. befehl-windows,e05)")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.path.insert(0, str(HERE.parent))
    import sandbox
    import snapshot
    from tools.beta_scenarios.challenge import run as challenge_run

    out_dir = args.out or RESULTS_DIR / f"{datetime.now().strftime('%Y-%m-%d')}_wirkung"
    out_dir.mkdir(parents=True, exist_ok=True)
    before = snapshot.take(snapshot.watched_dirs())
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    box = WORK_ROOT / "box"
    sandbox.prepare(box, empty_vault=True)
    sandbox.enter_sandbox(box)
    from backend.services import self_optimize

    records_in = load_run_records(args.evidence_run)
    open_records = [r for r in records_in if not r.get("hidden")]
    challenge_run.write_evidence(records_in, args.evidence_run, challenge_run.summarize(open_records),
                                 path=self_optimize.CHALLENGES_PATH)
    wanted = {c.strip() for c in args.only.split(",") if c.strip()}
    evidence = [e for e in self_optimize.collect_evidence() if e["kind"] == "herausforderung"
                and (not wanted or cause_of(e) in wanted)]
    print(f"{len(evidence)} Belege: " + ", ".join(f"{cause_of(e)} ({', '.join(e.get('challenges') or [])})"
                                                  for e in evidence), flush=True)
    done_file = out_dir / "laeufe.json"
    records = json.loads(done_file.read_text(encoding="utf-8")) if done_file.is_file() else []
    meta = {"date": datetime.now(timezone.utc).isoformat(timespec="seconds"), "evidence_run": args.evidence_run,
            "commit": _git_head(), "runs": args.runs,
            "belege": [{"cause": cause_of(e), "challenges": e.get("challenges"), "file": e["file"],
                        "function": e["function"]} for e in evidence]}
    pipe = build_pipeline()
    try:
        for item in evidence:
            for number in range(1, args.runs + 1):
                if any(r["cause"] == cause_of(item) and r["lauf"] == number for r in records):
                    continue
                record = run_once(pipe, item, number)
                records.append(record)
                _save(done_file, records)
                print(f"{record['cause']:16s} #{number}  {record.get('status') or record.get('absturz') or 'kein Vorschlag'}"
                      f"  wirksam={record['wirksam']}  {record['sekunden']:.0f}s", flush=True)
    finally:
        try:
            pipe.local.unload_all()
        except Exception:  # noqa: BLE001 — nur Aufräumen
            pass
        meta["summary"] = summarize(records)
        _save(out_dir / "meta.json", meta)
        (out_dir / "bericht.md").write_text(report(meta, records), encoding="utf-8")
        changed = snapshot.diff(before, snapshot.take(snapshot.watched_dirs()))
        if any(changed.values()):
            print("WARNUNG: echte Daten haben sich verändert:", changed)
            meta["echte_daten_veraendert"] = {k: len(v) for k, v in changed.items()}
            _save(out_dir / "meta.json", meta)
        else:
            print("Echte Daten unverändert (Prüfsummen).")
        challenge_run.remove_box(box)
        print(f"Bericht: {out_dir / 'bericht.md'}")
    return 0


def _git_head() -> str:
    import subprocess

    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(PROJECT_ROOT), capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "?"


if __name__ == "__main__":
    sys.exit(main())
