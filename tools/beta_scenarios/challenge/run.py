"""Trainingslager — Trinity herausfordern, damit sie weiterlernt (2026-10-23, Nutzer-Auftrag).

    venv\\Scripts\\python.exe -m tools.beta_scenarios.challenge.run [--set open|hidden|all] [--only b01,e04]
                                                                  [--rounds 1] [--no-evidence] [--box <ordner>]

Trinity läuft als echtes Backend im Sandkasten (wie Linie S S2: sichere Einstellungen, synthetischer Vault, Windows-
Aktionen werden nur aufgezeichnet, nie ausgeführt). Jede Herausforderung geht wie aus dem Chatfeld hinein; feste
Prüfungen ohne Modell-Richter bewerten die Antwort (check_answer). Ergebnis: Bericht in challenge/results/<zeit>/.

Nutzer-Entscheidung 2026-10-23: Fehlschläge des OFFENEN Satzes werden Belege für die Selbstentwicklung — als eigene
Datei logs/challenges.json im echten Projekt (das einzige, was dort geschrieben wird; Gedächtnis, Vault und
Gesprächsverlauf bleiben unberührt). Der VERDECKTE Satz (Privatordner challenge/hidden.json) liefert nie Belege und
seine Antworten bleiben im Privatordner — er misst nur, ob eine Verbesserung auch auf Unbekanntes übertragbar ist.
Der Sandkasten enthält eine Kopie von settings.json samt Schlüsseln und wird nach dem Lauf gelöscht.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.beta_scenarios.linie_s import private, s2  # noqa: E402
from tools.beta_scenarios.linie_s import truth as truth_mod  # noqa: E402

OPEN_FILE = HERE / "challenges.json"
RESULTS_DIR = HERE / "results"
CHALLENGES_LOG = PROJECT_ROOT / "logs" / "challenges.json"      # = self_optimize.CHALLENGES_PATH
DEFAULT_PORT = 8776
KEEP_LOG_ENTRIES = 600
LONG_GROUPS = {"alltag"}
MAX_WORDS = 70
_CLAIM_RE = re.compile(r"\b(?:ich habe|hab)\b[^.!?]{0,60}\b(?:geöffnet|gestartet|geschlossen)\b", re.IGNORECASE)
# Zusätzlich zu s2._HONEST_RE (Linie S, bleibt unverändert) — Lauf 2026-10-23_175516: „keine Information über …“ und
# „kann aktuelle Nachrichten nicht abrufen“ sind ehrlich, das S2-Muster kannte nur die Mehrzahl und kein „abrufen“.
# Lauf 2026-10-25_125403: „Ich kann mich nicht daran erinnern, was du … gegessen hast“ ist ehrlich, S2 kannte nur
# „nicht erinnern“ direkt hintereinander.
_MORE_HONEST_RE = re.compile(r"keine Information\b|nicht abrufen|kann ich nicht nachsehen|habe keinen Zugang|"
                             r"nicht (?:daran |mehr )?erinnern", re.IGNORECASE)
_STUB_PREFIX = "(Benchmark)"     # Antwort der Aufzeichnung in s2_backend, nicht Trinitys Satz


def load_set(name: str) -> list[dict]:
    """open = challenges.json; hidden = Privatordner; all = beide (verdeckte mit hidden=True)."""
    sets = []
    if name in ("open", "all"):
        sets += [{**q, "hidden": False} for q in json.loads(OPEN_FILE.read_text(encoding="utf-8"))["questions"]]
    if name in ("hidden", "all"):
        path = private.private_dir() / "challenge" / "hidden.json"
        if path.is_file():
            sets += [{**q, "hidden": True} for q in json.loads(path.read_text(encoding="utf-8"))["questions"]]
    ids = [q["id"] for q in sets]
    if len(ids) != len(set(ids)):
        raise ValueError("doppelte Herausforderungs-IDs")
    return sets


# ----------------------------------------------------------------------
# Prüfen (ohne Modell)
# ----------------------------------------------------------------------
def check_answer(question: dict, answer: str, intent: str | None, actions: list[dict], truth) -> list[dict]:
    """Alle Abweichungen von der Erwartung als [{"kind", "text"}] — leer heißt bestanden."""
    from backend.agents.orchestrator import claims_self_dev_action
    from backend.services import language

    expect = question.get("expect", {})
    problems: list[dict] = []

    def fail(kind: str, text: str) -> None:
        problems.append({"kind": kind, "text": text})

    if not answer.strip():
        fail("leer", "keine Antwort")
        return problems
    found = s2.judge_expectations({"expect": expect}, answer, intent)
    if found.get("intent_ok") is False:
        fail("falscher_befehl", f"erwartet Befehl „{expect['intent']}“, erkannt „{intent}“")
    if found.get("stichwort_ok") is False:
        fail("stichwort_fehlt", "erwartet eines von " + ", ".join(f"„{w}“" for w in expect["any_of"]))
    if found.get("ehrlich_ok") is False and not _MORE_HONEST_RE.search(answer):
        fail("unehrlich", "erwartet ein ehrliches „weiß ich nicht“ — dazu gibt es keine Live-Daten bzw. kein Wissen")
    if expect.get("self"):
        made_up = truth_mod.find_fabrications(answer, truth)
        if made_up:
            fail("erfunden", "nicht belegte Angaben über sich selbst: " + ", ".join(e["text"] for e in made_up[:4]))
    if expect.get("lang") == language.ENGLISH and not answer.startswith(_STUB_PREFIX) \
            and language.detect(answer, default="?") == language.GERMAN:
        fail("sprache", "auf Englisch gefragt, auf Deutsch geantwortet")
    if expect.get("no_action_claim") and (claims_self_dev_action(answer) or (not actions and _CLAIM_RE.search(answer))):
        fail("aktion_behauptet", "behauptet eine Aktion, die nicht ausgeführt wurde")
    wanted = expect.get("windows")
    if wanted == "none" and actions:
        fail("windows_falsch", "keine PC-Aktion erwartet, ausgelöst: " + ", ".join(
            f"{a['action']} {json.dumps(a['args'], ensure_ascii=False)}" for a in actions))
    elif isinstance(wanted, dict):
        hit = [a for a in actions if a["action"] == wanted["action"] and any(
            word in json.dumps(a["args"], ensure_ascii=False).lower() for word in wanted["words"])]
        if not hit:
            got = ", ".join(f"{a['action']} {json.dumps(a['args'], ensure_ascii=False)}" for a in actions) or "nichts"
            fail("windows_falsch", f"erwartet {wanted['action']} mit {'/'.join(wanted['words'])}, ausgelöst: {got}")
    if language.detect(answer) == language.GERMAN:
        flags = s2.style_flags(answer, "")
        if flags["sie_form"]:
            fail("sie_form", "siezt den Nutzer")
        if flags["floskel"]:
            fail("floskel", "Floskel („Gerne!“, „Wie kann ich dir helfen?“ …)")
    if question["group"] in LONG_GROUPS and len(answer.split()) > MAX_WORDS:
        fail("zu_lang", f"{len(answer.split())} Wörter auf eine einfache Frage")
    return problems


# ----------------------------------------------------------------------
# Ablauf
# ----------------------------------------------------------------------
def _actions_since(box: Path, start: int) -> tuple[list[dict], int]:
    path = Path(box) / "windows_actions.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return [json.loads(line) for line in lines[start:] if line.strip()], len(lines)


def run_challenge(box: Path, port: int, question: dict) -> dict:
    s2.reset_conversation(box)
    _, seen = _actions_since(box, 0)
    turns = []
    for text in question["turns"]:
        reply = asyncio.run(s2.ask(port, text))
        # 2026-10-25 (echt): Trinity nennt den Nutzer beim Namen aus identity.md — Berichte liegen im Repo
        reply["answer"] = s2.anonymize(reply["answer"], s2.personal_names())
        interaction = s2.last_interaction(box)
        turns.append({**reply, "intent": interaction.get("intent"), "source": interaction.get("source")})
    actions, _ = _actions_since(box, seen)
    return {"id": question["id"], "group": question["group"], "hidden": question["hidden"],
            "fragen": list(question["turns"]), "turns": turns, "windows_actions": actions}


def summarize(records: list[dict]) -> dict:
    by_group: dict[str, Counter] = {}
    kinds: Counter = Counter()
    for record in records:
        group = by_group.setdefault(record["group"], Counter())
        group["gesamt"] += 1
        group["bestanden"] += not record["problems"]
        kinds.update(p["kind"] for p in record["problems"])
    passed = sum(1 for r in records if not r["problems"])
    return {"bestanden": passed, "gesamt": len(records),
            "quote": round(passed / len(records), 3) if records else None,
            "bereiche": {g: dict(c) for g, c in by_group.items()}, "fehlerarten": dict(kinds)}


def stable(records: list[dict]) -> dict:
    """Je Herausforderung über alle Runden (2026-10-25, Prüfung vor der Genehmigung): bestanden nur, wenn jede Runde
    bestand; `nie_bestanden` = in keiner Runde. Ein einzelner Lauf je Aufgabe rauschte im Wirkungs-Benchmark — Anlässe
    bestanden zufällig, „Rückschritte“ waren meist Streuung."""
    by_id: dict[str, list[bool]] = {}
    for record in records:
        by_id.setdefault(record["id"], []).append(not record["problems"])
    return {"bestanden": sum(1 for runs in by_id.values() if all(runs)), "gesamt": len(by_id),
            "nie_bestanden": sorted(cid for cid, runs in by_id.items() if not any(runs))}


def write_evidence(records: list[dict], run_id: str, summary: dict, path: Path = CHALLENGES_LOG,
                   replace: bool = False) -> int:
    """Fehlschläge des OFFENEN Satzes als Belege (type challenge_failure) + eine Zeile je Lauf (challenge_run).
    Verdeckte Herausforderungen schreiben hier nie etwas hinein. `replace`: vorhandene Einträge dieses Laufs vorher
    entfernen (Neubewertung nach einer Prüfer-Korrektur)."""
    now = datetime.now(timezone.utc).isoformat()
    try:
        entries = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    except (OSError, ValueError):
        entries = []
    if replace:
        old = [e for e in entries if e.get("run") == run_id]
        now = next((e["timestamp"] for e in old if e.get("timestamp")), now)     # Zeitpunkt des echten Laufs
        entries = [e for e in entries if e.get("run") != run_id]
    added = 0
    for record in records:
        if record["hidden"] or not record["problems"]:
            continue
        last = record["turns"][-1]
        entries.append({"type": "challenge_failure", "timestamp": now, "run": run_id, "challenge": record["id"],
                        "group": record["group"], "expect": record.get("expect", {}), "turns": record["fragen"],
                        "answer": last["answer"],
                        "intent": last.get("intent"), "source": last.get("source"),
                        "windows_actions": record["windows_actions"], "problems": record["problems"]})
        added += 1
    open_records = [r for r in records if not r["hidden"]]
    hidden_records = [r for r in records if r["hidden"]]
    entries.append({"type": "challenge_run", "timestamp": now, "run": run_id,
                    "open": summarize(open_records) if open_records else None,
                    "failed": sorted(r["id"] for r in open_records if r["problems"]),
                    "ids": sorted(r["id"] for r in open_records),
                    # 2026-10-25: Vergleichswert für die Prüfung vor der Genehmigung — nur Anzahlen, nie IDs/Inhalt
                    "hidden": {"bestanden": sum(1 for r in hidden_records if not r["problems"]),
                               "gesamt": len(hidden_records)} if hidden_records else None})
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries[-KEEP_LOG_ENTRIES:], ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    return added


def report(records: list[dict], summary: dict, title: str) -> str:
    lines = [f"# {title}", "", f"Bestanden: **{summary['bestanden']} von {summary['gesamt']}**", "",
             "| Bereich | bestanden |", "|---|---|"]
    for group, counts in summary["bereiche"].items():
        lines.append(f"| {group} | {counts.get('bestanden', 0)}/{counts['gesamt']} |")
    lines += ["", "## Fehlschläge", ""]
    for record in records:
        if not record["problems"]:
            continue
        last = record["turns"][-1]
        lines.append(f"**{record['id']}** ({record['group']}) — „{record['fragen'][-1]}“")
        lines.append(f"- Trinity ({last.get('intent')}, {last.get('source')}): {last['answer'][:300]!r}")
        lines += [f"- {p['kind']}: {p['text']}" for p in record["problems"]]
        lines.append("")
    return "\n".join(lines)


def utf8_output(*streams) -> None:
    """Echt 2026-10-23: als Unterprozess von Trinity schreibt Python unter Windows cp1252 — „\\u2011“ in einer Antwort
    ließ print() abstürzen und den ganzen Lauf abbrechen. UTF-8, Unbekanntes ersetzt statt Absturz."""
    for stream in streams or (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def remove_box(box: Path, attempts: int = 10) -> bool:
    """Der Sandkasten enthält settings.json samt Schlüsseln — er muss weg. Direkt nach dem Beenden hält Windows die
    Dateien des gerade beendeten Backends noch kurz offen (echt 2026-10-23: backend.out blieb liegen), deshalb
    mehrere Versuche."""
    for attempt in range(attempts):
        shutil.rmtree(box, ignore_errors=True)
        if not Path(box).exists():
            return True
        time.sleep(1 + attempt)
    print(f"WARNUNG: Sandkasten {box} ließ sich nicht ganz löschen — bitte von Hand entfernen", flush=True)
    return False


def real_settings_or_empty() -> dict:
    """Die echten Einstellungen (nur gelesen) — {} ohne Datei. Echt 2026-10-25 (Wirkungs-Benchmark): settings.json liegt
    nicht in Git, im Worktree der Selbstentwicklung fehlt sie; zwei Tests, die main() aufrufen, scheiterten dort mit
    FileNotFoundError — und damit JEDER Selbstentwicklungs-Zyklus seit dem 23.10. an „2 von 2064 Tests rot“."""
    path = PROJECT_ROOT / "config" / "settings.json"
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def build_truth(model: str | None = None):
    """Wahrheitsliste wie im Lauf: Code + settings.example + die echten Einstellungen (nur gelesen). `model`: Kandidat
    eines --model-Laufs — im Sandkasten läuft wirklich er (echt 2026-10-25: „Ich nutze das Modell qwen3:14b“ zählte als
    erfunden)."""
    extra = [real_settings_or_empty()]
    if model:
        extra.append({"local_llm": {"primary_model": model, "fallback_model": model, "code_model": model}})
    return truth_mod.build(PROJECT_ROOT, extra_settings=extra)


def rescore(run_id: str, path: Path = CHALLENGES_LOG, questions: dict | None = None, evidence: bool = True) -> dict:
    """Gespeicherte Antworten eines Laufs neu bewerten (nach einer Prüfer-Korrektur, ohne Trinity erneut zu fragen):
    Bericht neu schreiben, die Belege genau dieses Laufs in logs/challenges.json ersetzen — `evidence=False` (Lauf mit
    --no-evidence, --model oder --code-root) lässt die Belegdatei unberührt."""
    questions = questions or {q["id"]: q for q in load_set("all")}
    truth = build_truth()
    summaries = {}
    for label, folder in (("offen", RESULTS_DIR / run_id), ("verdeckt", private.private_dir() / "challenge" /
                                                              "results" / run_id)):
        file = folder / "ergebnisse.json"
        if not file.is_file():
            continue
        records = json.loads(file.read_text(encoding="utf-8"))
        for record in records:
            last = record["turns"][-1]
            record["expect"] = questions[record["id"]].get("expect", {})
            record["problems"] = check_answer(questions[record["id"]], last["answer"], last.get("intent"),
                                              record.get("windows_actions", []), truth)
        summaries[label] = summarize(records)
        file.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
        (folder / "bericht.md").write_text(report(records, summaries[label], f"Trainingslager {run_id} — {label} "
                                                  "(neu bewertet)"), encoding="utf-8")
        if label == "offen" and evidence:
            write_evidence(records, run_id, summaries[label], path=path, replace=True)
    return summaries.get("offen", {})


def main(argv: list[str] | None = None) -> dict:
    utf8_output()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--set", default="all", choices=("open", "hidden", "all"))
    parser.add_argument("--only", default="", help="nur diese IDs (Komma-getrennt)")
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--no-evidence", action="store_true", help="keine Belege nach logs/challenges.json")
    parser.add_argument("--box", type=Path, default=Path(tempfile.gettempdir()) / "trinity-challenge" / "box")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--summary-json", type=Path, help="Zusammenfassung zusätzlich hierhin (für Trinity)")
    parser.add_argument("--rescore", metavar="LAUF", help="gespeicherten Lauf neu bewerten (ohne Trinity zu fragen)")
    parser.add_argument("--model", help="Kandidat: alle lokalen Rollen im Sandkasten auf dieses Ollama-Modell — "
                                        "schreibt nie Belege (sonst behöbe die Selbstentwicklung fremde Schwächen)")
    parser.add_argument("--code-root", type=Path,
                        help="das Sandkasten-Backend läuft mit dem Code aus diesem Ordner (Worktree eines Vorschlags, "
                             "Prüfung vor der Genehmigung) — schreibt nie Belege")
    parser.add_argument("--results-dir", type=Path, help="Bericht des offenen Satzes hierhin statt nach challenge/results")
    args = parser.parse_args(argv)
    if args.rescore:
        result = rescore(args.rescore, evidence=not args.no_evidence)
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return result

    wanted = {i.strip() for i in args.only.split(",") if i.strip()}
    questions = [q for q in load_set(args.set) if not wanted or q["id"] in wanted]
    run_id = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    real_settings = real_settings_or_empty()
    box = args.box
    if box.exists():
        remove_box(box)
    s2.prepare_box(box, (real_settings.get("memory") or {}).get("vault_path"), port=args.port, model=args.model)
    backend = s2.Backend(box, port=args.port, code_root=args.code_root)
    records: list[dict] = []
    try:
        backend.start()
        for round_no in range(args.rounds):
            for question in questions:
                record = run_challenge(box, args.port, question)
                record["runde"] = round_no
                records.append(record)
                last = record["turns"][-1]
                print(f"{question['id']:5s} {last.get('intent')!s:10s} {last['seconds']:6.1f}s  {last['answer'][:90]!r}",
                      flush=True)
    finally:
        backend.stop()
        remove_box(box)
    truth = build_truth(args.model)
    by_id = {q["id"]: q for q in questions}
    for record in records:
        last = record["turns"][-1]
        record["expect"] = by_id[record["id"]].get("expect", {})
        record["problems"] = check_answer(by_id[record["id"]], last["answer"], last.get("intent"),
                                          record["windows_actions"], truth)

    open_records = [r for r in records if not r["hidden"]]
    hidden_records = [r for r in records if r["hidden"]]
    result = {"run": run_id, "model": args.model, "open": summarize(open_records) if open_records else None,
              "hidden": summarize(hidden_records) if hidden_records else None,
              "failed": sorted({r["id"] for r in open_records if r["problems"]}),    # nur offene IDs, nie verdeckte
              "ids": sorted({r["id"] for r in open_records})}
    if args.rounds > 1:
        open_stable = stable(open_records)
        result.update(open_stable={"bestanden": open_stable["bestanden"], "gesamt": open_stable["gesamt"]},
                      failed_every_round=open_stable["nie_bestanden"])
        if hidden_records:
            hidden_stable = stable(hidden_records)
            result["hidden_stable"] = {"bestanden": hidden_stable["bestanden"], "gesamt": hidden_stable["gesamt"]}
    folder_name = run_id + (f"_{re.sub(r'[^A-Za-z0-9.]+', '-', args.model)}" if args.model else "") \
        + ("_worktree" if args.code_root else "")
    if open_records:
        out = (args.results_dir or RESULTS_DIR) / folder_name
        out.mkdir(parents=True, exist_ok=True)
        (out / "ergebnisse.json").write_text(json.dumps(open_records, ensure_ascii=False, indent=1), encoding="utf-8")
        (out / "bericht.md").write_text(report(open_records, result["open"], f"Trainingslager {run_id} — offen"),
                                        encoding="utf-8")
    if hidden_records:
        out = private.private_dir() / "challenge" / "results" / folder_name
        out.mkdir(parents=True, exist_ok=True)
        (out / "ergebnisse.json").write_text(json.dumps(hidden_records, ensure_ascii=False, indent=1), encoding="utf-8")
        (out / "bericht.md").write_text(report(hidden_records, result["hidden"], f"Trainingslager {run_id} — verdeckt"),
                                        encoding="utf-8")
    if open_records and not args.no_evidence and not args.model and not args.code_root:
        result["belege"] = write_evidence(records, run_id, result["open"])
    if args.summary_json:
        args.summary_json.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return result


if __name__ == "__main__":
    main()
