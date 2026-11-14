"""Voice Loop Ende-zu-Ende ohne Mikrofon: N gesprochene Sätze hintereinander, kein Einfrieren.

    python tools/beta_scenarios/voice_loop_check.py [--cycles 5] [--model qwen2.5:7b] [--keep]

Erzeugt deutsche Sätze als WAV (Windows-Stimme per pyttsx3), startet das echte Backend im
Sandkasten (sandbox.py, Gesprächsmodus AN, Sprachausgabe stumm) mit dem virtuellen Mikrofon und
spielt jeden Satz erst ein, wenn Trinity wieder zuhört. Geprüft über das Sandkasten-Protokoll:
je Zyklus listening -> thinking -> speaking -> ... -> listening, das Transkript trifft den Satz,
es kommt eine Antwort, und nach dem letzten Satz hört Trinity wieder zu (CLAUDE.md: „Der Loop darf
NIE nach einer Antwort einfrieren“). Echte STT (faster-whisper, stt.model aus settings.json) und
echtes LLM; nicht geprüft werden Raumakustik, echtes Mikrofon und die Unterbrechung beim Sprechen.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PY = ROOT / "venv" / "Scripts" / "python.exe"
sys.path.insert(0, str(HERE))
import sandbox  # noqa: E402

SENTENCES = [
    "Hallo Trinity, wie geht es dir heute?",
    "Nenne mir bitte eine Hauptstadt in Europa.",
    "Was ist zwei plus drei?",
    "Welche Farbe hat der Himmel an einem klaren Tag?",
    "Danke, das war schon alles.",
]


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zäöüß]+", text.lower()) if len(w) > 3}


def make_speech(texts: list[str], out_dir: Path) -> list[Path]:
    import pyttsx3

    out_dir.mkdir(parents=True, exist_ok=True)
    engine = pyttsx3.init()
    german = next((v for v in engine.getProperty("voices") if "de-DE" in str(v.languages) or "German" in v.name), None)
    if german is not None:
        engine.setProperty("voice", german.id)
    paths = []
    for i, text in enumerate(texts):
        path = out_dir / f"satz{i + 1}.wav"
        engine.save_to_file(text, str(path))
        paths.append(path)
    engine.runAndWait()
    return paths


def read_log(box: Path) -> list[dict]:
    path = box / "logs" / "interactions.json"
    for _ in range(5):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            time.sleep(0.2)                      # wird gerade geschrieben
    return []


def wait_for(box: Path, predicate, timeout: float) -> list[dict] | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        log = read_log(box)
        if predicate(log):
            return log
        time.sleep(0.5)
    return None


def states(log: list[dict]) -> list[str]:
    return [e.get("state") for e in log if e.get("type") == "state_transition"]


def interactions(log: list[dict]) -> list[dict]:
    return [e for e in log if e.get("type") == "interaction"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cycles", type=int, default=5)
    # 2026-10-28: qwen2.5:0.5b ist seit dem Modellwechsel (21.10.) nicht mehr installiert — der Lauf scheiterte sonst
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--box", type=Path, default=Path(os.environ.get("TEMP", "/tmp")) / "trinity-voicebox")
    parser.add_argument("--keep", action="store_true", help="Sandkasten danach nicht löschen")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    texts = (SENTENCES * ((args.cycles // len(SENTENCES)) + 1))[:args.cycles]

    settings_file = sandbox.prepare(args.box, model=args.model)
    settings = json.loads(settings_file.read_text(encoding="utf-8"))
    settings["voice_loop"] = {**settings.get("voice_loop", {}), "enabled": True}
    settings_file.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    wavs = make_speech(texts, args.box / "voice")
    level_file = args.box / "virtual_mic_level.txt"

    out = open(args.box / "backend.out", "wb")
    proc = subprocess.Popen([str(PY), "-u", str(HERE / "sandbox.py"), "run", "--box", str(args.box),
                             "--virtual-mic", str(0.0005)], cwd=ROOT, stdout=out, stderr=subprocess.STDOUT,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    results, ok = [], True
    try:
        if wait_for(args.box, lambda log: "listening" in states(log), 120) is None:
            print("FAIL Trinity hört nach dem Start nicht zu")
            return 1
        for i, (text, wav) in enumerate(zip(texts, wavs), start=1):
            before = read_log(args.box)
            n_inter, n_log = len(interactions(before)), len(before)
            level_file.write_text(f"wav:{wav}#{i}", encoding="utf-8")
            started = time.monotonic()
            log = wait_for(args.box, lambda log: len(interactions(log)) > n_inter, 240)
            if log is None:
                print(f"FAIL Zyklus {i}: keine Antwort auf „{text}“")
                ok = False
                break
            answered = time.monotonic() - started
            entry = interactions(log)[n_inter]
            log = wait_for(args.box, lambda log: "listening" in states(log[n_log:])[1:], 120) or log
            seq = states(log[n_log:])
            relistening = seq.count("listening") >= 2 or (seq and seq[-1] == "listening" and "idle" in seq)
            heard = str(entry.get("user_text") or "")
            hit = len(words(text) & words(heard)) >= max(1, len(words(text)) // 2)
            cycle_ok = hit and bool(entry.get("trinity_text")) and "thinking" in seq and "speaking" in seq and relistening
            ok &= cycle_ok
            results.append((i, cycle_ok, answered, text, heard, str(entry.get("trinity_text") or "")[:80], seq))
            print(f"{'OK  ' if cycle_ok else 'FAIL'} Zyklus {i} ({answered:.0f} s): gesagt „{text}“ | gehört „{heard}“ | "
                  f"Antwort „{str(entry.get('trinity_text') or '')[:60]}“ | Zustände {' → '.join(seq)}")
    finally:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        out.close()
        if not args.keep:
            import shutil

            shutil.rmtree(args.box, ignore_errors=True)
    print(f"\n{sum(r[1] for r in results)}/{args.cycles} Zyklen bestanden" + ("" if ok else " — NICHT BESTANDEN"))
    return 0 if ok and len(results) == args.cycles else 1


if __name__ == "__main__":
    sys.exit(main())
