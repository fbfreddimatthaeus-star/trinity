# Qwen3-TTS-Umgebung (Punkt 5, 2026-08-30)

Separate Python-3.12-Umgebung für Qwen3-TTS-12Hz-1.7B-VoiceDesign mit
GPU-Beschleunigung auf der AMD RX 6800 XT via ROCm. Läuft **nicht** im
normalen Trinity-venv (Python 3.11) — die ROCm-Nightly-Wheels sind an
Python 3.12 gebunden (cp312) und noch nicht offiziell für RDNA2-Karten
(gfx1030) unter Windows freigegeben (siehe STATUS.md für den vollen
Hintergrund).

**Wichtig — inoffizieller Nightly-Build:** Diese Pakete kommen von AMDs
`rocm.nightlies.amd.com`-Staging-Server, nicht aus einem stabilen Release.
AMD kann sie jederzeit ändern oder entfernen. Wenn `pip install` unten mit
"nicht gefunden" fehlschlägt, ist wahrscheinlich eine neuere Nightly-Version
verfügbar — auf https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/
nachsehen und den Versionsstring in den Befehlen unten anpassen.

`venv/` und `sox/` sind (wie das Haupt-`venv/`) nicht in Git — jeder Rechner
richtet das einmalig selbst ein.

## Einrichtung (einmalig, ca. 15-30 Minuten je nach Internetgeschwindigkeit)

1. **Python 3.12 installieren** (falls nicht vorhanden — `py -3.12 --version`
   zum Prüfen): https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe
   ("Add Python to PATH" aktivieren)

2. **venv anlegen** (in diesem Ordner, `qwen3_tts_env/`):
   ```
   py -3.12 -m venv venv
   ```

3. **ROCm-SDK installieren** (gfx103X-dgpu deckt RX 6800/6800 XT/6900 XT ab):
   ```
   venv\Scripts\pip install ^
     https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/rocm-7.12.0a20260204.tar.gz ^
     https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/rocm_sdk_core-7.12.0a20260204-py3-none-win_amd64.whl ^
     https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/rocm_sdk_devel-7.12.0a20260204-py3-none-win_amd64.whl ^
     https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/rocm_sdk_libraries_gfx103x_dgpu-7.12.0a20260204-py3-none-win_amd64.whl
   ```

4. **PyTorch mit ROCm installieren:**
   ```
   venv\Scripts\pip install ^
     "https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/torch-2.10.0+rocm7.12.0a20260204-cp312-cp312-win_amd64.whl" ^
     "https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/torchaudio-2.10.0+rocm7.12.0a20260204-cp312-cp312-win_amd64.whl" ^
     "https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/torchvision-0.25.0+rocm7.12.0a20260204-cp312-cp312-win_amd64.whl"
   ```

5. **Testen, ob die GPU erkannt wird:**
   ```
   venv\Scripts\python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
   ```
   Erwartete Ausgabe: `True AMD Radeon RX 6800 XT`. Falls `False`: Grafiktreiber
   aktuell? (Getestet mit Adrenalin-Treiber 32.0.21030.20012.)

6. **qwen-tts + exakt gepinnte Abhängigkeiten installieren** (transformers 5.x
   bricht die API, deshalb die alte Version erzwingen):
   ```
   venv\Scripts\pip install qwen-tts soundfile --no-deps
   venv\Scripts\pip install accelerate einops librosa onnxruntime sox soundfile
   venv\Scripts\pip install "transformers==4.57.3" "accelerate==1.12.0"
   ```

7. **SoX-Kommandozeilentool** (vom Python-`sox`-Paket zwingend gebraucht,
   sonst `ModuleNotFoundError: No module named 'sox'` bereits beim Import):
   Von https://sourceforge.net/projects/sox/files/sox/14.4.2/sox-14.4.2-win32.zip
   laden, entpacken nach `qwen3_tts_env/sox/` (sodass `qwen3_tts_env/sox/sox.exe`
   existiert).

8. **Kurzer Pfad wichtig:** Diese venv NICHT unter einem tiefen/langen Pfad
   ablegen (z.B. tief verschachtelte Temp-Ordner) — einige ROCm-Bibliotheks-
   dateinamen sind selbst schon >90 Zeichen lang, kombiniert mit einem langen
   Basispfad reißt das Windows' 260-Zeichen-`MAX_PATH`-Limit (Fehler:
   `OSError: [Errno 2] No such file or directory`). `Trinity/qwen3_tts_env/venv`
   ist kurz genug getestet.

## Starten

`start-qwen3-tts-server.bat` im Projekt-Root doppelklicken (oder
`qwen3_tts_env\venv\Scripts\python qwen3_tts_env\server.py`). Lädt das Modell
einmalig ins VRAM (~10s aus dem HuggingFace-Cache, länger beim allerersten
Start wegen Download, ~3.4GB) und beantwortet danach Anfragen auf
`http://localhost:8766` — TTSService verbindet sich automatisch, siehe
`backend/services/tts_service.py`. Startet **nie** automatisch mit Trinity,
gleiches Prinzip wie Ollama: optionaler externer Dienst, sauberer Fallback
auf Kokoro/pyttsx3 wenn er nicht läuft.

## Getestet (2026-08-30)

Voice-Design-Synthese mit dem Prompt "A warm, thoughtful young woman with a
clear voice and a calm, reflective delivery." — 9.7s Ladezeit (aus Cache),
26.5-39.1s Synthesezeit für einen kurzen Satz auf der RX 6800 XT. Kein
CPU-Fallback nötig, `torch.cuda.is_available()` meldet die echte GPU. Deutlich
langsamer als Kokoro (RTF ~0.4x = quasi Echtzeit), da Qwen3-TTS ein größeres
Modell (1.7B) ohne die für dieses Setup fehlende FlashAttention-2-Beschleunigung
ist — für gelegentliche englische Ausgaben nutzbar, nicht für durchgehende
Echtzeit-Konversation gedacht.
