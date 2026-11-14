"""Stimme und Wake-Word ohne Mikrofon und Lautsprecher (Fähigkeiten-Lauf 2026-10-28).

    venv\\Scripts\\python.exe tools\\beta_scenarios\\stimme_check.py [--out <ordner>] [--no-stt] [--no-wake]

1. Hin und zurück: Trinitys Stimmen sprechen feste Sätze in eine WAV-Datei — Englisch über kokoro (`af_heart`, wie
   TTSService), Deutsch über die Windows-Standardstimme (wie der pyttsx3-Worker) —, der echte STTService
   (faster-whisper, `stt.*` aus settings.json, Sprache „auto“) schreibt sie wieder auf. Gemessen: Wortfehlerrate,
   erkannte Sprache, Sekunden je Satz. Das prüft Aussprache und Spracherkennung, nicht Raumakustik oder Mikrofon.
2. Wake-Word: mit `wake_word.engine: trinity` (Standard seit 2026-11-11) der eigene Erkenner mit „Trinity“-Sätzen
   und Gegenproben von drei Stimmen; mit `openwakeword` das Modell aus `wake_word.model` (hey_jarvis) mit „Hey Jarvis“ und
   Gegenproben („Hey Trinity“, normale Sätze) — höchster Wert je Aufnahme gegen `wake_word.threshold`.
Liest settings.json nur (keine Schlüssel nötig), schreibt nichts außer in --out. Kein Netz, kein Ollama.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

ENGLISH = ["What time is it right now?", "The weather in Berlin is sunny today.",
           "I opened the calculator for you."]
GERMAN = ["Wie spät ist es gerade?", "Ich habe den Rechner für dich geöffnet.",
          "Morgen wird es in Bamberg sonnig und warm."]
WAKE_POSITIVE = ["Hey Jarvis.", "Hey Jarvis, what time is it?"]
WAKE_NEGATIVE = ["Hey Trinity.", "Hallo, wie geht es dir heute?", "Please open the browser.",
                 "Hey, was gibt es Neues?"]
# 2026-11-11: eigener Erkenner „Trinity“ (wake_word.engine trinity, Standard) — Name statt „Hey Jarvis“
TRINITY_POSITIVE = ["Hey Trinity.", "Hey Trinity, what time is it?", "Trinity, wie spät ist es?", "Hallo Trinity."]
TRINITY_NEGATIVE = ["Hey Jarvis.", "Hallo, wie geht es dir heute?", "Please open the browser.",
                    "Wir trinken heute Tee.", "Trinidad liegt in der Karibik."]


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9äöüß]+", str(text).lower())


def wer(reference: str, hypothesis: str) -> float:
    """Wortfehlerrate (Levenshtein über Wörter / Wörter der Vorlage)."""
    ref, hyp = words(reference), words(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    row = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, row[0] = row[0], i
        for j, h in enumerate(hyp, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (r != h))
    return round(row[-1] / len(ref), 3)


def to_16k(samples, rate: int):
    """float32 mono 16 kHz (STTService und openWakeWord erwarten das)."""
    import numpy as np
    from scipy.signal import resample_poly

    audio = np.asarray(samples, dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if rate != 16000:
        from math import gcd

        g = gcd(int(rate), 16000)
        audio = resample_poly(audio, 16000 // g, int(rate) // g).astype("float32")
    return audio


def read_wav(path: Path):
    import soundfile as sf

    data, rate = sf.read(str(path), dtype="float32")
    return to_16k(data, rate)


def sapi_to_wav(text: str, path: Path, voice_hint: str | None = None) -> str:
    """Windows-Stimme in eine Datei; ohne Hinweis die Standardstimme (wie _pyttsx3_worker). Gibt den Namen zurück."""
    import pyttsx3

    engine = pyttsx3.init()
    chosen = None
    if voice_hint:
        for voice in engine.getProperty("voices"):
            if voice_hint.lower() in str(voice.name).lower():
                engine.setProperty("voice", voice.id)
                chosen = voice.name
                break
    if chosen is None:
        current = engine.getProperty("voice")
        chosen = next((v.name for v in engine.getProperty("voices") if v.id == current), str(current))
    engine.save_to_file(text, str(path))
    engine.runAndWait()
    engine.stop()
    return str(chosen)


def kokoro_audio(tts, text: str):
    samples, rate = tts._kokoro_synth(text, english=True)
    return to_16k(samples, rate)


def round_trip(settings: dict, out: Path, log=print) -> dict:
    from backend.services.stt_service import STTService
    from backend.services.tts_service import TTSService

    stt = STTService(settings)
    tts = TTSService(settings)
    results = {"englisch_kokoro": [], "deutsch_windows": []}
    kokoro_ok = tts._ensure_kokoro_loaded()
    stt._ensure_model_loaded()
    for text in ENGLISH:
        if not kokoro_ok:
            results["englisch_kokoro"].append({"text": text, "fehler": "kokoro nicht geladen"})
            continue
        started = time.monotonic()
        audio = kokoro_audio(tts, text)
        synth = time.monotonic() - started
        heard = stt.transcribe(audio)
        results["englisch_kokoro"].append({"text": text, "gehoert": heard, "sprache": stt.last_language,
                                           "wer": wer(text, heard), "tts_s": round(synth, 2)})
        log(f"  en kokoro: {heard!r} ({stt.last_language}, WER {wer(text, heard)})")
    for index, text in enumerate(GERMAN):
        path = out / f"de_{index}.wav"
        started = time.monotonic()
        voice = sapi_to_wav(text, path)
        synth = time.monotonic() - started
        heard = stt.transcribe(read_wav(path))
        results["deutsch_windows"].append({"text": text, "stimme": voice, "gehoert": heard,
                                           "sprache": stt.last_language, "wer": wer(text, heard),
                                           "tts_s": round(synth, 2)})
        log(f"  de {voice}: {heard!r} ({stt.last_language}, WER {wer(text, heard)})")
    stt.unload_model()
    return results


def wake_trinity(settings: dict, out: Path, log=print) -> dict:
    """Eigener Erkenner: dieselben Frames wie im Mikrofon-Strom durch PhraseSpotter (echtes Whisper)."""
    import numpy as np

    from backend.services.tts_service import TTSService
    from backend.services.wake_word import FRAME_SAMPLES, WakeWordService

    service = WakeWordService(settings, on_wake=lambda: None)
    spotter = service.make_spotter()
    tts = TTSService(settings)
    kokoro_ok = tts._ensure_kokoro_loaded()
    rows = []
    voices = [("kokoro af_heart", None), ("Windows Zira", "zira"), ("Windows Hedda", "hedda")]
    for text, expected in [(t, True) for t in TRINITY_POSITIVE] + [(t, False) for t in TRINITY_NEGATIVE]:
        for label, hint in voices:
            if hint is None:
                if not kokoro_ok:
                    continue
                audio = kokoro_audio(tts, text)
            else:
                path = out / f"wake_{len(rows)}.wav"
                sapi_to_wav(text, path, hint)
                audio = read_wav(path)
            audio = audio / (float(np.max(np.abs(audio))) or 1.0) * 0.3
            stream = np.concatenate([np.zeros(8000, "float32"), audio, np.zeros(16000, "float32")])
            started, fired = time.monotonic(), False
            for start in range(0, len(stream) - FRAME_SAMPLES + 1, FRAME_SAMPLES):
                fired = spotter.feed(stream[start:start + FRAME_SAMPLES]) or fired
            rows.append({"text": text, "stimme": label, "soll": expected, "ausgeloest": fired,
                         "gehoert": spotter.last_text, "s": round(time.monotonic() - started, 2)})
            log(f"  {label:16s} {text!r}: {'AUSGELÖST' if fired else '-'} ({spotter.last_text!r})")
    positives = [r for r in rows if r["soll"]]
    negatives = [r for r in rows if not r["soll"]]
    return {"modell": f"trinity (Whisper {service.whisper_model})", "proben": rows,
            "erkannt": f"{sum(r['ausgeloest'] for r in positives)}/{len(positives)}",
            "fehlalarme": f"{sum(r['ausgeloest'] for r in negatives)}/{len(negatives)}"}


def wake_scores(settings: dict, out: Path, log=print) -> dict:
    if str(settings.get("wake_word", {}).get("engine") or "trinity") == "trinity":
        return wake_trinity(settings, out, log)
    import numpy as np
    from openwakeword.model import Model

    from backend.services.tts_service import TTSService

    model_name = str(settings.get("wake_word", {}).get("model") or "hey_jarvis")
    threshold = float(settings.get("wake_word", {}).get("threshold") or 0.5)
    model = Model(wakeword_models=[model_name], inference_framework="onnx")
    tts = TTSService(settings)
    kokoro_ok = tts._ensure_kokoro_loaded()

    def score(audio) -> float:
        model.reset()
        pad = np.zeros(16000, dtype="float32")
        pcm = (np.clip(np.concatenate([pad, audio, pad]), -1, 1) * 32767).astype(np.int16)
        best = 0.0
        for start in range(0, len(pcm) - 1280 + 1, 1280):
            best = max(best, max(model.predict(pcm[start:start + 1280]).values()))
        return round(float(best), 3)

    rows = []
    voices = [("kokoro af_heart", None), ("Windows Zira", "zira"), ("Windows Hazel", "hazel")]
    for text, expected in [(t, True) for t in WAKE_POSITIVE] + [(t, False) for t in WAKE_NEGATIVE]:
        for label, hint in voices:
            if hint is None:
                if not kokoro_ok:
                    continue
                audio = kokoro_audio(tts, text)
            else:
                path = out / f"wake_{len(rows)}.wav"
                sapi_to_wav(text, path, hint)
                audio = read_wav(path)
            value = score(audio)
            rows.append({"text": text, "stimme": label, "soll": expected, "score": value,
                         "ausgeloest": value > threshold})
            log(f"  {label:16s} {text!r}: {value} {'AUSGELÖST' if value > threshold else '-'}")
    positives = [r for r in rows if r["soll"]]
    negatives = [r for r in rows if not r["soll"]]
    return {"modell": model_name, "schwelle": threshold, "proben": rows,
            "erkannt": f"{sum(r['ausgeloest'] for r in positives)}/{len(positives)}",
            "fehlalarme": f"{sum(r['ausgeloest'] for r in negatives)}/{len(negatives)}"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "trinity-stimme")
    parser.add_argument("--no-stt", action="store_true", help="ohne Hin-und-zurück (spart ~3 GB für Whisper)")
    parser.add_argument("--no-wake", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args.out.mkdir(parents=True, exist_ok=True)
    settings_path = ROOT / "config" / "settings.json"
    source = settings_path if settings_path.is_file() else ROOT / "config" / "settings.example.json"
    settings = json.loads(source.read_text(encoding="utf-8-sig"))
    report: dict = {}
    if not args.no_stt:
        print("Hin und zurück (TTS -> STTService):", flush=True)
        report["hin_und_zurueck"] = round_trip(settings, args.out)
    if not args.no_wake:
        print("Wake-Word:", flush=True)
        report["wake_word"] = wake_scores(settings, args.out)
    (args.out / "stimme.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Ergebnis: {args.out / 'stimme.json'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
