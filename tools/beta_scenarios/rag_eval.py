"""Trefferqualität der Codebase-Suche (RAG) an festen deutschen Selbstfragen messen.

    venv\\Scripts\\python.exe tools\\beta_scenarios\\rag_eval.py --index <ordner> [--set tune|check|all]
                                                         [--top-k 5] [--threshold 0.5] [--details]

Baut bzw. aktualisiert einen EIGENEN Index in <ordner> (nie den echten im Vault — zum Beschleunigen den
echten `rag_index` vorher dorthin kopieren; seit 4.6 werden dann nur geänderte Dateien neu eingebettet)
und stellt jede Frage wie der ModelRouter (`get_relevant_context`, `get_context_for_prompt`).

Gemessen je Frage: Rang der ersten richtigen Datei unter den Treffern, und was im Prompt landen würde
(nur Treffer über der Schwelle): richtige Datei dabei / nur falsche Dateien / gar nichts.
`tune` = die 12 Fragen zum Einstellen, `check` = 12 weitere, erst zum Schluss ansehen (sonst passt man
die Einstellungen nur an die Messfragen an). `neg-tune`/`neg-check`: fremde Programmieraufgaben — dort
ist „richtig“, dass GAR KEIN Kontext angehängt wird. Entstanden 2026-09-27 (P1.3).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

S, A = "backend/services/", "backend/agents/"
QUESTIONS = [
    # --- tune -------------------------------------------------------------------------------------
    ("tune", "Wie funktioniert dein TTS-Service?", [S + "tts_service.py", S + "_pyttsx3_worker.py"]),
    ("tune", "Wie speicherst du Fakten über mich?", [S + "memory_service.py"]),
    ("tune", "Welche Modelle kennt dein Routing?", [S + "model_router.py", S + "local_llm_service.py"]),
    ("tune", "Wie funktioniert deine Spracherkennung?", [S + "stt_service.py"]),
    ("tune", "Wie schickst du mir Nachrichten aufs Handy?", [S + "telegram_service.py"]),
    ("tune", "Wie verhinderst du, dass die Claude-Kosten aus dem Ruder laufen?", [S + "budget_guard.py", S + "token_log.py"]),
    ("tune", "Wie lernst du ein neues Thema selbstständig?", [A + "learn_agent.py"]),
    ("tune", "Wie entwickelst du dich selbst weiter?",
     [A + "self_dev_orchestrator.py", S + "self_optimize.py", S + "code_gen_service.py"]),
    ("tune", "Wie steuerst du Programme auf meinem PC?", [S + "windows_agent.py", S + "control_service.py"]),
    ("tune", "Wie analysierst du einen Screenshot?", [S + "vision_service.py"]),
    ("tune", "Wie arbeitest du auf meine langfristigen Ziele hin?", [A + "goal_agent.py"]),
    ("tune", "Was machst du, wenn ein Spiel im Vollbild läuft?", [S + "game_mode_service.py"]),
    # --- check ------------------------------------------------------------------------------------
    ("check", "Wie erkennst du, was ich von dir will?", [A + "orchestrator.py"]),
    ("check", "Wie reagierst du auf das Wake-Word?", [S + "wake_word.py"]),
    ("check", "Wie erzeugst du Bilder?", [S + "image_gen_service.py"]),
    ("check", "Wie recherchierst du im Internet?",
     [A + "web_research_agent.py", S + "web_search_service.py", S + "web_browser_service.py"]),
    ("check", "Wie kennst du deinen eigenen Code?", [S + "codebase_rag.py", S + "codebase_learner.py"]),
    ("check", "Wie schützt du den Arbeitsspeicher, bevor du ein Modell lädst?", [S + "memory_guard.py"]),
    ("check", "Wie startest du nach einem Absturz wieder?", ["backend/run_supervised.py"]),
    ("check", "Wie funktioniert dein Dashboard fürs Handy?", ["backend/dashboard/server.py", "backend/dashboard/auth.py"]),
    ("check", "Wie meldest du dich von selbst bei mir?", [S + "proactive_agent.py"]),
    ("check", "Wie triffst du interne Entscheidungen mit Wahrscheinlichkeiten?", [S + "decisions.py"]),
    ("check", "Wie testest du deine eigenen Änderungen?",
     [S + "self_test_service.py", S + "intent_probe.py", S + "change_check.py"]),
    ("check", "Wie verbinden sich andere Geräte mit dir?", [S + "trinity_connect.py"]),
    # --- fremde Aufgaben: hier darf KEIN Kontext angehängt werden (neg-tune / neg-check) -------------
    ("neg-tune", "Schreib mir eine Python-Funktion, die Primzahlen bis n findet.", []),
    ("neg-tune", "Erkläre mir, wie ein Quicksort funktioniert.", []),
    ("neg-tune", "Debugge diesen Code: for i in range(10) print(i)", []),
    ("neg-tune", "Schreib ein JavaScript-Skript, das ein Datum formatiert.", []),
    ("neg-check", "Schreib eine Funktion, die eine CSV-Datei einliest und die Spalten summiert.", []),
    ("neg-check", "Was ist der Unterschied zwischen einer Liste und einem Tupel in Python?", []),
    ("neg-check", "Fixe diesen Bug: x = [1, 2, 3]; print(x[3])", []),
    ("neg-check", "Schreib mir ein Bash-Skript, das alle .log-Dateien älter als 7 Tage löscht.", []),
    # --- final / neg-final: erst NACH allen Anpassungen angesehen (check wurde beim Einstellen schon benutzt) --
    ("final", "Wie merkst du dir, worüber wir heute gesprochen haben?", [S + "memory_service.py"]),
    ("final", "Wie entscheidest du, ob du ein lokales Modell oder Claude nimmst?", [S + "model_router.py"]),
    ("final", "Was passiert, wenn Ollama bei dir abstürzt?", [S + "model_router.py", S + "local_llm_service.py"]),
    ("final", "Wie zeigst du Sachen auf dem zweiten Bildschirm an?",
     [A + "orchestrator.py", "electron/trinity-display.js", "electron/renderer/display.js"]),
    ("final", "Wie liest du mir deine Antworten vor?", [S + "tts_service.py", S + "_pyttsx3_worker.py"]),
    ("final", "Wie findest du heraus, ob ich dieselbe Frage öfter stelle?", [S + "self_optimize.py"]),
    ("final", "Wie schreibst du neuen Code für dich selbst?", [S + "code_gen_service.py", A + "self_dev_orchestrator.py"]),
    ("final", "Wie merkst du, dass kein Mikrofon angeschlossen ist?", [S + "stt_service.py", "backend/main.py"]),
    ("neg-final", "Schreib mir eine Klasse für ein Bankkonto in Python.", []),
    ("neg-final", "Wie funktioniert ein Elektromotor?", []),
    ("neg-final", "Erkläre mir diesen regulären Ausdruck: ^[0-9]{3}-[0-9]{4}$", []),
    ("neg-final", "Optimiere diese SQL-Abfrage: SELECT * FROM users WHERE name LIKE '%a%'", []),
]


def evaluate(rag, questions, top_k: int, threshold: float, details: bool) -> dict:
    from backend.services.model_router import is_self_question

    rows = []
    for tag, question, expected in questions:
        chunks = rag.get_relevant_context(question, k=max(top_k, 10))
        files = [c["file"] for c in chunks]
        rank = next((i + 1 for i, f in enumerate(files) if f in expected), None)
        # wie ModelRouter._augment_with_rag_context: Selbstfrage -> gleich die Dateiwahl, sonst erst die Vorprüfung
        prompt = rag.get_context_for_prompt(question, about_self=is_self_question(question))
        context_files = {line[2:].split(":")[0] for line in (prompt or "").splitlines() if line.startswith("# ")}
        in_context = bool(context_files & set(expected))
        verdict = "richtig" if in_context else ("falsch" if context_files else "nichts")
        if not expected:                                   # fremde Aufgabe: richtig ist gar kein Kontext
            verdict = "falsch" if context_files else "richtig"
        rows.append({"set": tag, "question": question, "rank": rank, "verdict": verdict,
                     "top": [(c["file"].split("/")[-1], round(c["score"], 3)) for c in chunks[:3]]})
        if details:
            print(f"{tag:5} {verdict:7} Rang {rank or '-':>2}  {question}\n        {rows[-1]['top']}", flush=True)
    n = len(rows) or 1
    return {
        "fragen": len(rows),
        "treffer@1": sum(1 for r in rows if r["rank"] == 1) / n,
        "treffer@5": sum(1 for r in rows if r["rank"] and r["rank"] <= 5) / n,
        "mrr@10": sum(1 / r["rank"] for r in rows if r["rank"]) / n,
        "kontext_richtig": sum(1 for r in rows if r["verdict"] == "richtig") / n,
        "kontext_falsch": sum(1 for r in rows if r["verdict"] == "falsch") / n,
        "kontext_nichts": sum(1 for r in rows if r["verdict"] == "nichts") / n,
    }


def main() -> None:
    sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", required=True, help="eigener Index-Ordner (nie der echte im Vault)")
    parser.add_argument("--set", default="tune", choices=["tune", "check", "neg-tune", "neg-check", "final", "neg-final", "all"])
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--keep-tests", action="store_true", help="Tests/Werkzeuge mit indexieren (wie vor P1.3)")
    parser.add_argument("--no-cards", action="store_true", help="ohne Steckbrief je Datei (wie vor P1.3)")
    parser.add_argument("--rerank", action="store_true",
                        help="mit Re-Ranking durch das echte lokale Modell (DecisionEngine, wie in main.py)")
    parser.add_argument("--backend", default="ollama", choices=["ollama", "chromadb"],
                        help="2026-11-11: eigener Speicher mit Ollama-Embeddings (Standard) oder der alte Weg")
    args = parser.parse_args()

    from backend.services.codebase_rag import CodebaseRAG

    settings = {"rag": {"enabled": True, "index_path": args.index, "watch_enabled": False,
                        "top_k": args.top_k, "relevance_threshold": args.threshold,
                        "file_cards": not args.no_cards, "backend": args.backend}, "memory": {"vault_path": ""}}
    if args.keep_tests:
        settings["rag"]["extra_skip_dirs"] = []
    rag = CodebaseRAG(settings)
    if args.rerank:
        import tempfile

        from backend.services import self_optimize, token_log
        from backend.services.config import load_settings
        from backend.services.decisions import DecisionEngine
        from backend.services.local_llm_service import LocalLLMService

        scratch = Path(tempfile.mkdtemp(prefix="rag-eval-"))   # Modell-Aufrufe nie in die echten Logs
        token_log.TOKENS_PATH = scratch / "tokens.json"
        self_optimize.INTERACTIONS_PATH = scratch / "interactions.json"
        real = load_settings()
        rag.chooser = DecisionEngine(real, LocalLLMService(real)).choose
    started = time.monotonic()
    stats = rag.index_codebase()
    print(f"Index: {stats} ({time.monotonic() - started:.1f} s)", flush=True)
    questions = [q for q in QUESTIONS if args.set == "all" or q[0] == args.set]
    result = evaluate(rag, questions, args.top_k, args.threshold, args.details)
    print(json.dumps({k: round(v, 3) if isinstance(v, float) else v for k, v in result.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
