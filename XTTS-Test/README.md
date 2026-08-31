# XTTS-Test

Isolierter Tester: laeuft XTTS v2 auf der AMD RX 6800 XT (ROCm), und wie
klingt die geklonte Stimme? Gebaut nach Nutzer-Vorgabe (2026-08-30), **nicht**
automatisch in Trinity integriert — siehe "Nach dem Test" unten.

**Abweichung vom Original-Prompt:** `pip install torch ... --index-url
.../rocm6.0` ist eine reine Linux-URL (keine Windows-Wheels dort) — exakt
das gleiche Problem, das beim parallelen Qwen3-TTS-Versuch schon aufgetreten
ist. Diese Anleitung nutzt stattdessen den bereits verifizierten
AMD-ROCm-**Nightly**-Build fuer Windows (`rocm.nightlies.amd.com`,
gfx103X-dgpu — deckt RX 6800/6800 XT/6900 XT ab). Gleiche Warnung wie bei
`qwen3_tts_env/README.md`: inoffizielle Nightly-Pakete, AMD kann sie
jederzeit aendern/entfernen.

## Einrichtung

1. **Python 3.12** falls nicht vorhanden (`py -3.12 --version` prüfen):
   https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe

2. **venv anlegen** (in diesem Ordner):
   ```
   py -3.12 -m venv venv
   ```

3. **ROCm-SDK:**
   ```
   venv\Scripts\pip install ^
     https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/rocm-7.12.0a20260204.tar.gz ^
     https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/rocm_sdk_core-7.12.0a20260204-py3-none-win_amd64.whl ^
     https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/rocm_sdk_devel-7.12.0a20260204-py3-none-win_amd64.whl ^
     https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/rocm_sdk_libraries_gfx103x_dgpu-7.12.0a20260204-py3-none-win_amd64.whl
   ```

4. **PyTorch mit ROCm:**
   ```
   venv\Scripts\pip install ^
     "https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/torch-2.10.0+rocm7.12.0a20260204-cp312-cp312-win_amd64.whl" ^
     "https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/torchaudio-2.10.0+rocm7.12.0a20260204-cp312-cp312-win_amd64.whl" ^
     "https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/torchvision-0.25.0+rocm7.12.0a20260204-cp312-cp312-win_amd64.whl"
   ```
   Testen: `venv\Scripts\python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"`
   → erwartet `True AMD Radeon RX 6800 XT`.

5. **Coqui-TTS + Rest:**
   ```
   venv\Scripts\pip install -r requirements.txt
   ```
   (installiert bewusst NICHT torch/torchaudio/torchvision erneut, siehe
   Kommentar oben in requirements.txt)

6. **reference.wav bereitstellen** (30-60s, sauberes Audio, mind. 22kHz,
   Mono oder Stereo) — in diesen Ordner legen. Ohne diese Datei laeuft der
   Test trotzdem (mit einem eingebauten XTTS-Sprecher statt Voice-Clone),
   nur eben nicht mit der gewuenschten Zielstimme.

## Starten

```
venv\Scripts\python test_xtts.py
```

Interaktiv: fragt nach Text, spricht ihn mit der geklonten Stimme (oder dem
eingebauten Ersatz-Sprecher, falls `reference.wav` fehlt), zeigt VRAM
vorher/nachher + Generierungszeit, speichert `output.wav`.

Nicht-interaktiv (fuer einen einzelnen Testsatz): `test_xtts.py --text "..."`.

## Nach dem Test — Integration in Trinity (nur wenn Qualitaet ueberzeugt)

**Bewusst NICHT automatisch gemacht** — `tts_service.py` hier ist eine
eigenstaendige Testklasse, kein Drop-in-Ersatz fuer Trinitys echten
`backend/services/tts_service.py` (der hat 4 Stufen inkl. Piper + die
Punkte 1-5 aus dem letzten Nutzerbatch: Aussprache-Fixes, natuerliche
Pausen, automatische Sprach-Erkennung, Qwen3-TTS-Anbindung — ein simples
Ueberschreiben wuerde das alles verlieren). Falls XTTS ueberzeugt: als
neue Stufe in den bestehenden Fallback einbauen (aehnlich wie
`qwen3_tts_env/`), nicht die Datei ersetzen.
