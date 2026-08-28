# Eigene Stimmen

Hier legst du eigene Piper-Stimmdateien (`.onnx` + `.onnx.json`) ab, um die
Standard-Stimme zu ersetzen — ohne Code-Änderung.

## Stimme wechseln

1. Neue Stimme besorgen (z. B. von der [Piper-Voice-Übersicht](https://github.com/rhasspy/piper/blob/master/VOICES.md))
   und als `.onnx` + `.onnx.json` hier in `assets/voices/` ablegen. Beide Dateien
   müssen denselben Namen haben (z. B. `meine-stimme.onnx` + `meine-stimme.onnx.json`).
2. In `config/settings.json` unter `tts.voice_file` den Pfad eintragen, z. B.:
   ```json
   "tts": {
     "voice_file": "assets/voices/meine-stimme.onnx"
   }
   ```
3. Backend neu starten (`python -m backend.main`) — fertig.

Fehlt die Datei oder ist `tts.voice_file` leer, nutzt Trinity automatisch die
Standardstimme aus `models/piper/` weiter (siehe `piper.model` in `settings.json`).

Modelldateien in diesem Ordner sind (wie `models/piper/`) nicht in Git — jeder
Rechner bringt seine eigenen mit.
