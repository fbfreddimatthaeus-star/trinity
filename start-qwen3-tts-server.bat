@echo off
REM Qwen3-TTS-Server (Punkt 5) — manueller Start, NIE automatisch.
REM Braucht eine eigene Python-3.12-Umgebung mit ROCm-PyTorch fuer die AMD
REM GPU (qwen3_tts_env\venv) — siehe qwen3_tts_env\README.md fuer die
REM Einrichtung. Laeuft NEBEN dem normalen Trinity-Backend (Python 3.11) auf
REM Port 8766. TTSService faellt automatisch auf Kokoro/pyttsx3 zurueck,
REM solange dieser Server nicht laeuft — kein Zwang, ihn zu starten.
REM Zum Beenden: Strg+C in diesem Fenster.
title Qwen3-TTS-Server -- Strg+C zum Beenden
cd /d "%~dp0qwen3_tts_env"
if not exist venv\Scripts\python.exe (
    echo FEHLER: qwen3_tts_env\venv fehlt. Siehe qwen3_tts_env\README.md fuer die Einrichtung.
    pause
    exit /b 1
)
set PATH=%~dp0qwen3_tts_env\sox;%PATH%
venv\Scripts\python.exe server.py
pause
