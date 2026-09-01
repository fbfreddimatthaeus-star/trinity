# XTTS-Server — GPU-beschleunigte deutsche Standardstimme

Laeuft in einer eigenen Python-3.12-Umgebung (ROCm-Nightly-PyTorch fuer die
AMD RX 6800 XT), neben dem normalen Trinity-Backend (Python 3.11) — gleiches
Architekturmuster wie `qwen3_tts_env/` und Ollama. Haelt XTTS v2 dauerhaft
im VRAM und beantwortet Sprachsynthese ueber einen lokalen HTTP-Server
(Port 8767), den `backend/services/tts_service.py` als neue Stufe im
deutschen Fallback anspricht (ElevenLabs → **XTTS** → Piper → pyttsx3 →
still — siehe Modul-Docstring dort).

Standardstimme: eingebauter XTTS-Studio-Sprecher **"Ana Florence"** (58
Stimmen sind im Modell eingebaut, zwei davon per Hoerprobe mit dem Nutzer
abgeglichen — siehe STATUS.md). Bewusst **kein Voice-Cloning**: kein
`reference.wav` noetig, der Server ist ohne weitere Einrichtung startklar.

**Ordner umbenennen fehlgeschlagen:** Der urspruengliche Testordner hiess
`XTTS-Test/` (Evaluierung, siehe Git-Historie) und sollte fuer die Namens-
konsistenz mit `qwen3_tts_env/` umbenannt werden — das Verzeichnis war beim
Umbenennen durchgehend "Device or resource busy" (kein Python-Prozess mit
offenem Handle gefunden, vermutlich ein kurzzeitiger AV-/Indexer-Zugriff).
Rein kosmetisch, keine funktionale Auswirkung — kann bei Gelegenheit auf
dem echten PC nachgeholt werden (`ren XTTS-Test xtts_env` + Pfade in
`start-xtts-server.bat` und dieser Doku anpassen).

## Einrichtung (bereits erledigt, hier fuer einen zweiten Rechner)

Identisches Vorgehen wie bei `qwen3_tts_env/` — inoffizielle AMD-ROCm-
**Nightly**-Pakete, AMD kann sie jederzeit aendern/entfernen.

1. **Python 3.12** falls nicht vorhanden:
   https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe

2. **venv anlegen** (in diesem Ordner):
   ```
   py -3.12 -m venv venv
   ```

3. **ROCm-SDK + PyTorch mit ROCm** (identische Wheels wie `qwen3_tts_env/`,
   siehe dortiges README.md Schritt 3+4 fuer die vollstaendigen URLs):
   ```
   venv\Scripts\pip install ^
     https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/rocm-7.12.0a20260204.tar.gz ^
     https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/rocm_sdk_core-7.12.0a20260204-py3-none-win_amd64.whl ^
     https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/rocm_sdk_devel-7.12.0a20260204-py3-none-win_amd64.whl ^
     https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/rocm_sdk_libraries_gfx103x_dgpu-7.12.0a20260204-py3-none-win_amd64.whl
   venv\Scripts\pip install ^
     "https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/torch-2.10.0+rocm7.12.0a20260204-cp312-cp312-win_amd64.whl" ^
     "https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/torchaudio-2.10.0+rocm7.12.0a20260204-cp312-cp312-win_amd64.whl" ^
     "https://rocm.nightlies.amd.com/v2-staging/gfx103X-dgpu/torchvision-0.25.0+rocm7.12.0a20260204-cp312-cp312-win_amd64.whl"
   ```
   Testen: `venv\Scripts\python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"`
   → erwartet `True AMD Radeon RX 6800 XT`.

4. **Coqui-TTS + Rest:**
   ```
   venv\Scripts\pip install -r requirements.txt
   ```
   (installiert bewusst NICHT torch/torchaudio/torchvision erneut, siehe
   Kommentar oben in requirements.txt)

## Starten

```
start-xtts-server.bat
```
(im Projekt-Root, oder direkt `XTTS-Test\venv\Scripts\python.exe XTTS-Test\server.py`)

Laedt das Modell einmalig (~17s auf der RX 6800 XT), haelt es danach im
VRAM. `GET http://localhost:8767/health` → `{"ready": true, "device": "cuda"}`.
Startet **niemals automatisch** mit Trinity (gleiches Prinzip wie Ollama/
Qwen3-TTS) — `TTSService` faellt sauber auf Piper zurueck wenn dieser
Server nicht laeuft.

## Gemessene Charakteristik (real getestet, 2026-09-01)

- Laden: **~17s** (Modell aus Cache, `%LOCALAPPDATA%\tts\`).
- Synthese: **~31s** fuer einen kurzen Testsatz (~10 Woerter) auf der RX
  6800 XT — deutlich langsamer als Echtzeit, in derselben Groessenordnung
  wie Qwen3-TTS (siehe `qwen3_tts_env/README.md`, dort 26-39s). MIOpen
  gibt beim Laden/Synthetisieren "IsEnoughWorkspace"-Warnungen aus
  (fehlende optimierte ROCm-Kernel fuer gfx1030) — harmlos, aber vermutlich
  Hauptursache fuer die Langsamkeit ggue. einer nativen CUDA-GPU.
- **Konsequenz:** Jede Trinity-Antwort auf Deutsch braucht dadurch spuerbar
  laenger bis zur ersten Audio-Ausgabe, solange dieser Server laeuft und
  erreichbar ist. `tts.xtts.enabled: false` in `settings.json` schaltet
  die Stufe sofort ab (zurueck auf Piper, <1s) ohne Server-Neustart noetig.

## Nach einer Aenderung an server.py

Kein Rebuild-Schritt noetig (reines Python) — Server einmal neu starten
(Strg+C im Konsolenfenster, dann `start-xtts-server.bat` erneut).
