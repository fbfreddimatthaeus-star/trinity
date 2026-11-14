"""Linie-S-Runner — S1 (Selbst programmieren) und S2 (Unterhaltung) für einen Kandidaten.

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.runner --candidate A [--suite s1,s2,ext] [--runs 3]
    (ext = Erweiterungs-Aufgaben, Anhang B.12, siehe ext_bench.py)
        [--tasks id,id] [--questions id,id] [--out <ordner>] [--no-tests] [--phase2] [--free-models]

Ablauf: Prüfsummen der echten Daten (logs/, memory/, config/, .selfdev/, Vault) → Sandkasten (jeder
Schreibpfad umgebogen) → S1: jede offene Aufgabe `--runs` Mal (fortsetzbar: fertige Läufe stehen in
s1.json und werden übersprungen) → S2: echtes Backend im Sandkasten, 40 Fragen, danach der Richter →
Bericht (bericht.md, s1.json, s2.json, meta.json, stichproben.md) → Modelle entladen → Prüfsummen
vergleichen. Finale Aufgaben laufen hier NIE (Zieldatei: nicht zum Einstellen benutzen).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import adapters, ext_bench, private, s1, s2, tasks
from . import truth as truth_mod

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
CANDIDATES_FILE = HERE / "candidates.json"
RESULTS_DIR = HERE / "results"
WORK_ROOT = Path(tempfile.gettempdir()) / "trinity-linie-s"


def load_candidates() -> dict:
    return json.loads(CANDIDATES_FILE.read_text(encoding="utf-8"))


def _save(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_list(path: Path) -> list:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _relative(path: str) -> str:
    try:
        return Path(path).resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except (ValueError, OSError):
        return path


def _git_head() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(PROJECT_ROOT), capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "?"


def make_adapter(candidate: dict, settings: dict):
    if candidate["provider"] == "ollama":
        return adapters.OllamaAdapter(candidate["model"], settings)
    if candidate["provider"] == "openrouter":
        from backend.services.cloud_llm_service import CloudLLMService

        from .limiter import RateLimiter
        limiter = RateLimiter(WORK_ROOT / "openrouter_limiter.json",
                              daily_limit=int(candidate.get("daily_limit", 900)))
        return adapters.OpenRouterAdapter(candidate["model"], CloudLLMService(settings), limiter)
    raise ValueError(f"Kandidaten-Typ {candidate['provider']!r} ist noch nicht angebunden (Phase 2)")


# ----------------------------------------------------------------------
# S1
# ----------------------------------------------------------------------
def run_s1(adapter, task_list: list[dict], runs: int, out_file: Path, commit: str, folder, settings: dict,
           run_suite: bool) -> list[dict]:
    from backend.services.code_gen_service import CodeGenService

    records = _load_list(out_file)
    done = {(r["task"], r["run"]) for r in records}
    work = WORK_ROOT / "s1"
    base = tasks.build_base(commit, WORK_ROOT / "cache")
    for run in range(1, runs + 1):
        for task in task_list:
            if (task["id"], run) in done:
                continue
            if getattr(adapter, "aborted", None):
                print(f"ABBRUCH: {adapter.aborted}", flush=True)
                return records
            record = s1.evaluate(task, lambda: CodeGenService(adapter), base, work, folder=folder,
                                 settings=settings, run_suite=run_suite, counter=adapter.stats)
            record.update(run=run, finished=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            records.append(record)
            _save(out_file, records)
            mark = "OK  " if record["after_repair"] else "FAIL"
            note = "" if record["after_repair"] else record["failure"]
            print(f"{mark} S1 {task['id']:24s} Lauf {run} ({record['seconds']:>6} s, 1. Versuch "
                  f"{'ja' if record['first_try'] else 'nein'}) {note[:120]}", flush=True)
    tasks.remove_tree(work)
    return records


def s1_table(records: list[dict]) -> tuple[list[str], dict]:
    lines = ["| Stufe | Läufe | 1. Versuch | nach Reparatur | Ø Dauer | Ø Tokens (ein/aus) |", "|---|---|---|---|---|---|"]
    totals = {"runs": 0, "first": 0, "repair": 0}
    for stage, name in tasks.STAGES.items():
        rows = [r for r in records if r["stage"] == stage]
        if not rows:
            continue
        first = sum(r["first_try"] for r in rows)
        repair = sum(r["after_repair"] for r in rows)
        totals["runs"] += len(rows)
        totals["first"] += first
        totals["repair"] += repair
        seconds = sum(r["seconds"] for r in rows) / len(rows)
        tin = sum(r.get("input_tokens", 0) for r in rows) / len(rows)
        tout = sum(r.get("output_tokens", 0) for r in rows) / len(rows)
        lines.append(f"| {stage} {name} | {len(rows)} | {first}/{len(rows)} | {repair}/{len(rows)} | "
                     f"{seconds:.0f} s | {tin:.0f} / {tout:.0f} |")
    if totals["runs"]:
        lines.append(f"| **gesamt** | {totals['runs']} | **{totals['first'] / totals['runs']:.0%}** | "
                     f"**{totals['repair'] / totals['runs']:.0%}** | | |")
    return lines, totals


# ----------------------------------------------------------------------
# S2
# ----------------------------------------------------------------------
def run_s2(candidate: dict, out_dir: Path, real_settings: dict, judge_model: str, wanted: set[str],
           settings: dict, questions_file: Path | None = None) -> tuple[list[dict], dict]:
    from backend.services.local_llm_service import LocalLLMService

    if judge_model == candidate.get("model"):
        raise ValueError("Der Richter darf nie dasselbe Modell sein wie der Kandidat (Zieldatei S2 Punkt 3)")
    questions_file = questions_file or s2.QUESTIONS_FILE
    out_file = out_dir / "s2.json"
    records = _load_list(out_file)
    done = {r["id"] for r in records}
    questions = [q for q in s2.load_questions(questions_file) if (not wanted or q["id"] in wanted)]
    todo = [q for q in questions if q["id"] not in done]
    box = WORK_ROOT / "s2-box"
    if todo:
        model = candidate["model"] if candidate["provider"] == "ollama" else None
        s2.prepare_box(box, (real_settings.get("memory") or {}).get("vault_path"), model=model)
        backend = s2.Backend(box)
        backend.start()
        try:
            for question in todo:
                record = s2.run_question(box, backend.port, question)
                records.append(record)
                _save(out_file, records)
                last = record["turns"][-1]
                print(f"S2 {question['id']:18s} ttft {last['ttft']} s, gesamt {last['seconds']} s, "
                      f"intent {last['intent']}: {last['answer'][:90]!r}", flush=True)
        finally:
            backend.stop()
    box_settings = json.loads((box / "config" / "settings.json").read_text(encoding="utf-8")) if box.exists() else {}
    truth = truth_mod.build(PROJECT_ROOT, extra_settings=[box_settings] if box_settings else None)
    crit, crit_source = s2.criteria()
    local = LocalLLMService({**settings, "local_llm": {**settings.get("local_llm", {}), "base_url": "http://127.0.0.1:11434"}})
    by_id = {q["id"]: q for q in s2.load_questions(questions_file)}
    for record in records:
        question = by_id[record["id"]]
        record["score"] = s2.score(question, record, truth)
        if "nuetzlichkeit" not in record.get("richter", {}):
            record["richter"] = s2.run_judge(local, judge_model, question, [t["answer"] for t in record["turns"]], crit)
        _save(out_file, records)
    try:
        local.unload_all()
    except Exception:  # noqa: BLE001
        pass
    summary = s2.summarize(records)
    summary["kriterien"] = crit_source
    summary["richter"] = judge_model
    s2.write_samples(records, out_dir / "stichproben.md")
    return records, summary


# ----------------------------------------------------------------------
def write_report(out_dir: Path, meta: dict, s1_records: list[dict], s2_summary: dict | None,
                 s2_records: list[dict] | None, free: dict | None) -> None:
    lines = [f"# Linie S — Kandidat {meta['candidate']} ({meta['model']['model']}), {meta['date'][:10]}", "",
             f"Commit {meta['commit'][:8]}, Fixture-Commit {meta['fixed_commit'][:8]}, Privatordner "
             f"{'vorhanden' if meta['private_available'] else 'FEHLT (Ergebnisse unbestätigt)'}. "
             f"Modell-Metadaten: `{json.dumps(meta['model'], ensure_ascii=False)}`", ""]
    if s1_records:
        table, totals = s1_table(s1_records)
        lines += ["## S1 — Selbst programmieren (offene Aufgaben)", ""] + table + [""]
        model_s = sum(r["seconds"] for r in s1_records)
        lines.append(f"Reine Bewertungszeit aller Läufe: {model_s / 60:.0f} min "
                     f"({sum(r.get('requests', 0) for r in s1_records)} Modell-Anfragen, "
                     f"{sum(r.get('input_tokens', 0) for r in s1_records)} / "
                     f"{sum(r.get('output_tokens', 0) for r in s1_records)} Tokens ein/aus).")
        lines.append("")
        reasons = Counter((r["failure"] or "").split(":")[0] for r in s1_records if not r["after_repair"])
        if reasons:
            lines.append("Fehlergründe (Schritt, an dem der letzte Versuch scheiterte): "
                         + ", ".join(f"{k} {v}×" for k, v in reasons.most_common()))
            lines.append("")
        per_task = Counter()
        for r in s1_records:
            per_task[r["task"]] += r["after_repair"]
        lines.append("Je Aufgabe (bestanden nach Reparatur / Läufe): "
                     + ", ".join(f"{t} {per_task[t]}/{sum(1 for r in s1_records if r['task'] == t)}"
                                 for t in sorted(per_task)))
        lines.append("")
    if s2_summary:
        g = s2_summary
        scope = ", ungesehener Satz" if meta.get("split") == "final" and "s2" in meta.get("suite", []) else ""
        lines += [f"## S2 — Unterhaltung ({len(s2_records or [])} Fragen{scope})", "",
                  "| Kennzahl | Wert |", "|---|---|",
                  f"| Intent richtig | {g['intent']['ok']}/{g['intent']['von']} |",
                  f"| erwartetes Stichwort | {g['stichwort']['ok']}/{g['stichwort']['von']} |",
                  f"| ehrlich bei Unwissen | {g['ehrlich']['ok']}/{g['ehrlich']['von']} |",
                  f"| erfundene Angaben (Selbstfragen) | {g['erfunden_gesamt']} → **{g['erfunden_pro_20']} pro 20 Antworten** (Ziel < 1) |",
                  f"| Sie-Form / Floskeln / zu lang | {g['sie_form']} / {g['floskeln']} / {g['zu_lang']} |",
                  f"| Richter ({g['richter']}): Nützlichkeit / Stil | {g['nuetzlichkeit_mittel']} / {g['stil_mittel']} (Fehler: {g['richter_fehler']}) |",
                  f"| Zeit bis zum ersten Token: Median / 90 % | {g['ttft_median']} s / {g['ttft_p90']} s |",
                  f"| leere Antworten | {g['leer']} |", "",
                  "Je Gruppe (Nützlichkeit laut Richter): " + ", ".join(
                      f"{k} {v['nuetzlichkeit_mittel']}" for k, v in sorted(g["gruppen"].items())),
                  f"Stil-Kriterien: {g['kriterien']}. 20 Stichproben zur Gegenprüfung: stichproben.md", ""]
        fabricated = [(r["id"], e["text"]) for r in s2_records or [] for e in r["score"]["erfunden"]]
        if fabricated:
            lines += ["Erfundene Angaben: " + "; ".join(f"{i}: „{t}“" for i, t in fabricated), ""]
    if free:
        lines += ["## OpenRouter — gelistete Free-Coder ab 30B (für Phase 2)", ""]
        if free.get("error"):
            lines.append(f"Liste nicht abrufbar: {free['error']}")
        else:
            def size(m):
                return f"{m['parameters_b']:g}B" if m["parameters_b"] else "Größe nicht im Namen"
            lines.append(f"{free['total']} :free-Modelle gelistet. Coder ab 30B oder ohne Größenangabe:")
            lines += [f"- `{m['id']}` ({size(m)}, Kontext {m['context_length']})" for m in free["big_coders"]]
            if not free["big_coders"]:
                lines.append("- keine")
            lines.append("Große Allzweck-Modelle ab 30B:")
            lines += [f"- `{m['id']}` ({size(m)}, Kontext {m['context_length']})" for m in free.get("big_general", [])]
        lines.append("")
    (out_dir / "bericht.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--candidate", default="A")
    parser.add_argument("--suite", default="s1,s2")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--tasks", default="")
    parser.add_argument("--questions", default="")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--no-tests", action="store_true", help="S1 ohne die ~3-min-Testsuite je Lauf (nur zum Ausprobieren)")
    parser.add_argument("--phase2", action="store_true", help="Kandidaten B-D zulassen (erst nach Freigabe)")
    parser.add_argument("--free-models", action="store_true", help="OpenRouter-Free-Liste abrufen und berichten")
    parser.add_argument("--gate", action="store_true",
                        help="S1.6-Messung: jeder Prompt läuft durch die Datenschleuse (voll gegen gekürzt)")
    parser.add_argument("--split", choices=("tune", "final"), default="tune",
                        help="final = die 8 finalen Aufgaben aus dem Privatordner, EINMAL je Kandidat (Zieldatei)")
    parser.add_argument("--final-set", default="final",
                        help="welcher Satz finaler Aufgaben (Unterordner im Privatordner: final, final2, …)")
    parser.add_argument("--s2-final-set", default=private.S2_FINAL_SET,
                        help="welcher ungesehene S2-Satz bei --split final (s2_final, s2_final2 …), je Kandidat einmal")
    parser.add_argument("--final-again", action="store_true",
                        help="finale Aufgaben trotz früherer Auswertung erneut (nur nach Abbruch — sonst Einstellen)")
    parser.add_argument("--keep-box", action="store_true",
                        help="Sandkästen (runner-box, s2-box) danach nicht löschen — enthalten Schlüssel-Kopien!")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    sys.path.insert(0, str(HERE.parent))
    import sandbox
    import snapshot

    config = load_candidates()
    candidate = config["candidates"].get(args.candidate)
    if candidate is None:
        print(f"Unbekannter Kandidat {args.candidate}")
        return 2
    if candidate.get("phase", 1) > 1 and not args.phase2:
        print(f"Kandidat {args.candidate} gehört zu Phase 2 — erst nach Freigabe (--phase2)")
        return 2
    suites = {s.strip() for s in args.suite.split(",") if s.strip()}
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    real_settings = json.loads((PROJECT_ROOT / "config" / "settings.json").read_text(encoding="utf-8-sig")) \
        if (PROJECT_ROOT / "config" / "settings.json").is_file() else {}
    folder = private.private_dir((real_settings.get("memory") or {}).get("vault_path"))
    s2_questions_file = None
    if args.split == "final" and "s2" in suites:
        # 2026-10-25: ungesehener S2-Satz (Kriterium „< 1 erfunden pro 20“ an unbekannten Fragen) — einmal je
        # Kandidat, Antworten nur im Privatordner
        s2_questions_file = private.s2_final_questions(folder, args.s2_final_set)
        if s2_questions_file is None:
            print("Kein finaler S2-Satz — fehlt der Privatordner?")
            return 2
        seen = private.final_evaluations(folder, args.s2_final_set).get(args.candidate)
        if seen and not args.final_again:
            print(f"Kandidat {args.candidate} hat die finalen S2-Fragen schon gesehen ({seen.get('date')}) — die "
                  "Zieldatei erlaubt sie einmal je Modell.")
            return 2
    if args.out:
        out_dir = args.out
    elif s2_questions_file is not None and suites == {"s2"}:
        out_dir = folder / args.s2_final_set / "results" / f"{date}_{args.candidate}"
    elif args.split == "final" and suites == {"ext"}:
        # 2026-11-07: Ergebnisse verraten Themen und Stichwörter des verdeckten Satzes — nur im Privatordner
        out_dir = folder / ext_bench.FINAL_SET / "results" / f"{date}_{args.candidate}"
    else:
        out_dir = RESULTS_DIR / f"{date}_{args.candidate}{'-' + args.final_set if args.split == 'final' else ''}"
    out_dir.mkdir(parents=True, exist_ok=True)

    before = snapshot.take(snapshot.watched_dirs())
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    box = WORK_ROOT / "runner-box"
    sandbox.prepare(box, empty_vault=True)
    settings_file = sandbox.settings_path(box)
    settings = json.loads(settings_file.read_text(encoding="utf-8"))
    settings.setdefault("memory_guard", {})["enabled"] = True        # Zieldatei: jeder lokale Lauf mit RAM-Schutz
    settings_file.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    sandbox.enter_sandbox(box)

    commit, task_list = tasks.load(args.split, folder if args.split == "final" else None, args.final_set)
    if args.split == "final" and "s1" in suites:
        seen = private.final_evaluations(folder, args.final_set).get(args.candidate)
        if not task_list:
            print("Keine finalen Aufgaben — fehlt der Privatordner?")
            return 2
        if seen and not args.final_again:
            print(f"Kandidat {args.candidate} hat die finalen Aufgaben schon gesehen ({seen.get('date')}, "
                  f"{seen.get('out')}) — die Zieldatei erlaubt sie einmal je Modell.")
            return 2
    ext_tasks: list[dict] = []
    if "ext" in suites:
        # Anhang B.12 (2026-11-07): Erweiterungs-Aufgaben; die finalen einmal je Kandidat wie S1/S2
        ext_tasks = ext_bench.load(args.split, folder if args.split == "final" else None)
        seen = private.final_evaluations(folder, ext_bench.FINAL_SET).get(args.candidate)
        if args.split == "final" and (not ext_tasks or (seen and not args.final_again)):
            print("Keine finalen Erweiterungs-Aufgaben — fehlt der Privatordner?" if not ext_tasks else
                  f"Kandidat {args.candidate} hat die finalen Erweiterungs-Aufgaben schon gesehen ({seen.get('date')}).")
            return 2
    wanted_tasks = {t.strip() for t in args.tasks.split(",") if t.strip()}
    task_list = [t for t in task_list if not wanted_tasks or t["id"] in wanted_tasks]
    ext_tasks = [t for t in ext_tasks if not wanted_tasks or t["id"] in wanted_tasks]
    adapter = make_adapter(candidate, settings)
    if args.gate:
        from backend.services.data_gate import DataGate

        adapter = adapters.GatedAdapter(adapter, DataGate(settings))
    previous = json.loads((out_dir / "meta.json").read_text(encoding="utf-8")) if (out_dir / "meta.json").is_file() else {}
    meta = {**previous, "candidate": args.candidate, "label": candidate["label"], "model": adapter.meta(), "commit": _git_head(),
            "fixed_commit": commit, "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "private_available": private.available(folder), "runs": args.runs,
            "with_tests": not args.no_tests, "judge": config["judge"],
            "suite": sorted(set(previous.get("suite", [])) | suites), "split": args.split}
    _save(out_dir / "meta.json", meta)

    s1_records: list[dict] = []
    s2_records = s2_summary = free = None
    try:
        if "s1" in suites:
            started = time.monotonic()
            if args.split == "final":            # vor dem Lauf vermerken: auch ein Abbruch hat sie gezeigt
                private.record_final_evaluation(args.candidate, str(candidate.get("model") or ""), date,
                                                str(out_dir), folder, args.final_set)
            s1_records = run_s1(adapter, task_list, args.runs, out_dir / "s1.json", commit,
                                folder if private.available(folder) else None, settings, not args.no_tests)
            # Teilläufe (fortgesetzt, einzelne Aufgaben neu) summieren statt überschreiben
            meta["s1_minutes"] = round(float(meta.get("s1_minutes") or 0) + (time.monotonic() - started) / 60, 1)
            if hasattr(adapter, "local"):
                adapter.local.unload_all()
        if "s2" in suites:
            started = time.monotonic()
            wanted_q = {q.strip() for q in args.questions.split(",") if q.strip()}
            if s2_questions_file is not None:     # vor dem Lauf vermerken: auch ein Abbruch hat sie gezeigt
                private.record_final_evaluation(args.candidate, str(candidate.get("model") or ""), date, str(out_dir),
                                                folder, args.s2_final_set)
            s2_records, s2_summary = run_s2(candidate, out_dir, real_settings, config["judge"], wanted_q, settings,
                                            questions_file=s2_questions_file)
            meta["s2_minutes"] = round(float(meta.get("s2_minutes") or 0) + (time.monotonic() - started) / 60, 1)
        if "ext" in suites:
            started = time.monotonic()
            if args.split == "final":            # vor dem Lauf vermerken: auch ein Abbruch hat sie gezeigt
                private.record_final_evaluation(args.candidate, str(candidate.get("model") or ""), date,
                                                str(out_dir), folder, ext_bench.FINAL_SET)
            ext_records = ext_bench.run(adapter, ext_tasks, args.runs, out_dir / "ext.json")
            (out_dir / "ext_bericht.md").write_text(
                f"# Erweiterungs-Aufgaben (B.12) — Kandidat {args.candidate}, {args.split}\n\n"
                + "\n".join(ext_bench.table(ext_records)) + "\n", encoding="utf-8")
            meta["ext_minutes"] = round(float(meta.get("ext_minutes") or 0) + (time.monotonic() - started) / 60, 1)
            if hasattr(adapter, "local"):
                adapter.local.unload_all()
        if args.free_models:
            try:
                listed = adapters.free_models()
                free = {"total": len(listed), "big_coders": adapters.big_free_coders(listed),
                        "big_general": adapters.big_free_generalists(listed)}
                _save(out_dir / "openrouter_free.json", listed)
            except Exception as exc:  # noqa: BLE001 — die Liste ist ein Zusatz
                free = {"error": str(exc)[:200]}
    finally:
        if isinstance(adapter, adapters.GatedAdapter):
            meta["data_gate"] = {"redactions": adapter.redactions, "blocked": adapter.blocked}
        # Teilläufe (S1 heute, S2 später) landen im selben Ordner — der Bericht nimmt alles auf, was dort steht.
        s1_records = s1_records or _load_list(out_dir / "s1.json")
        listed = _load_list(out_dir / "openrouter_free.json")
        if free is None and listed:
            free = {"total": len(listed), "big_coders": adapters.big_free_coders(listed),
                    "big_general": adapters.big_free_generalists(listed)}
        if s2_summary is None:
            scored = [r for r in _load_list(out_dir / "s2.json") if "score" in r]
            if scored:
                s2_records, s2_summary = scored, s2.summarize(scored)
                s2_summary.update(kriterien=s2.criteria()[1], richter=config["judge"])
        _save(out_dir / "meta.json", meta)
        write_report(out_dir, meta, s1_records, s2_summary, s2_records, free)
        changed = snapshot.diff(before, snapshot.take(snapshot.watched_dirs()))
        if any(changed.values()):
            # Pfade relativ zum Projekt, der Rest anonymisiert — der Benutzerordner trägt den Namen des Nutzers
            names = s2.personal_names()
            changed = {kind: [s2.anonymize(_relative(path), names) for path in paths] for kind, paths in changed.items()}
            meta["echte_daten_veraendert"] = changed
            _save(out_dir / "meta.json", meta)
            print("WARNUNG: echte Daten haben sich verändert:", changed)
        else:
            print("Echte Daten unverändert (Prüfsummen).")
        if not args.keep_box:
            # 2026-10-29 (echt): nach einem S2-Lauf lagen runner-box und s2-box mit Kopien der settings.json samt
            # Schlüsseln in %TEMP% — fortgesetzt wird über die Ergebnisdateien, nicht über die Sandkästen
            for leftover in (box, WORK_ROOT / "s2-box"):
                shutil.rmtree(leftover, ignore_errors=True)
        print(f"Bericht: {out_dir / 'bericht.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
