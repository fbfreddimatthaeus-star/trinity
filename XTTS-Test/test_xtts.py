"""
test_xtts.py — interaktiver XTTS-Tester (siehe Nutzer-Prompt 2026-08-30).

Normalgebrauch (interaktiv):
    venv\\Scripts\\python test_xtts.py
    -> fragt nach reference.wav (falls vorhanden), dann nach Text, spricht,
       zeigt VRAM vorher/nachher + Generierungszeit, speichert output.wav.

Ohne reference.wav: bietet automatisch einen eingebauten XTTS-Studio-Sprecher
als Ersatz an, um wenigstens die technische Kette (ROCm/VRAM/Ladezeit) zu
pruefen — fuer die eigentliche Stimm-Qualitaets-Bewertung mit der GEWUENSCHTEN
Stimme wird trotzdem eine echte reference.wav gebraucht (siehe README.md).

Nicht-interaktiver Modus (fuer Skripte/Smoke-Tests):
    venv\\Scripts\\python test_xtts.py --text "Hallo, das ist ein Test." [--speaker "Ana Florence"]
"""
import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from tts_service import TTSService  # noqa: E402


def free_vram_gb():
    try:
        import torch
        if not torch.cuda.is_available():
            return None
        free, _ = torch.cuda.mem_get_info(0)
        return free / 1e9
    except Exception:
        return None


def run_builtin_speaker_test(model, text: str, speaker: str, language: str):
    """Fallback wenn reference.wav fehlt: nutzt einen eingebauten XTTS-Studio-
    Sprecher statt Voice-Cloning, damit die technische Kette trotzdem
    ueberprueft werden kann."""
    print(f"\n[Test] Kein reference.wav gefunden — nutze eingebauten Sprecher '{speaker}' stattdessen.")
    print("[Test] Fuer eine echte Qualitaets-Bewertung deiner Wunsch-Stimme bitte reference.wav bereitstellen.\n")

    vram_before = free_vram_gb()
    t0 = time.time()
    model.tts_to_file(text=text, speaker=speaker, language=language, file_path=str(HERE / "output.wav"))
    gen_seconds = time.time() - t0
    vram_after = free_vram_gb()

    import winsound
    winsound.PlaySound(str(HERE / "output.wav"), winsound.SND_FILENAME)

    print(f"\n=== Ergebnis (eingebauter Sprecher, kein Voice-Clone) ===")
    print(f"Generierungszeit: {gen_seconds:.1f}s")
    if vram_before is not None and vram_after is not None:
        print(f"VRAM frei vorher/nachher: {vram_before:.2f} GB -> {vram_after:.2f} GB "
              f"(Modell belegt ca. {vram_before - vram_after:.2f} GB)")
    print(f"Output: {HERE / 'output.wav'}")


def main():
    parser = argparse.ArgumentParser(description="Interaktiver XTTS-Tester")
    parser.add_argument("--text", help="Text fuer einen einzelnen, nicht-interaktiven Testlauf.")
    parser.add_argument("--speaker", default="Ana Florence", help="Eingebauter Sprecher, falls reference.wav fehlt.")
    args = parser.parse_args()

    settings = json.loads((HERE / "settings_test.json").read_text(encoding="utf-8"))
    xtts_cfg = settings["tts"]["xtts"]
    ref_path = HERE / xtts_cfg["reference_audio"]

    print("=== XTTS-Test ===")
    print(f"Modell: {xtts_cfg['model']}")
    print(f"Device (bevorzugt): {xtts_cfg['device']}")
    print(f"Referenz-Audio: {ref_path} ({'gefunden' if ref_path.exists() else 'FEHLT'})")
    vram = free_vram_gb()
    print(f"VRAM frei vor dem Laden: {vram:.2f} GB" if vram is not None else "Keine GPU erkannt.")
    print()

    if not ref_path.exists():
        # Eingebauten Sprecher nutzen, um wenigstens die Kette zu testen.
        from TTS.api import TTS
        t0 = time.time()
        model = TTS(xtts_cfg["model"]).to(xtts_cfg["device"])
        print(f"XTTS geladen in {time.time()-t0:.1f}s auf '{xtts_cfg['device']}'.")
        text = args.text or "Hallo, ich bin ein Test der XTTS Sprachausgabe."
        run_builtin_speaker_test(model, text, args.speaker, xtts_cfg["language"])
        return

    svc = TTSService(settings)

    if args.text:
        texts = [args.text]
    else:
        print("Text eingeben (leere Zeile zum Beenden):")
        texts = iter(lambda: input("> ").strip(), "")

    for text in texts:
        if not text:
            continue
        vram_before = free_vram_gb()
        ok = svc.speak(text)
        vram_after = free_vram_gb()
        status = svc.get_status()

        print(f"\n=== Ergebnis ===")
        print(f"Erfolgreich: {ok}")
        print(f"Aktive Engine: {status['active_engine']}")
        print(f"Genutztes Device: {status['xtts_device']}")
        print(f"Generierungszeit: {status['last_generation_seconds']}s" if status['last_generation_seconds'] else "")
        if vram_before is not None and vram_after is not None:
            print(f"VRAM frei vorher/nachher: {vram_before:.2f} GB -> {vram_after:.2f} GB")
        print(f"Output: {HERE / 'output.wav'}\n")


if __name__ == "__main__":
    main()
