@echo off
REM XTTS-Server (deutsche Standardstimme, Nutzerwunsch 2026-09-01) — manueller
REM Start, NIE automatisch. Braucht eine eigene Python-3.12-Umgebung mit
REM ROCm-PyTorch fuer die AMD GPU (XTTS-Test\venv) — siehe XTTS-Test\README.md
REM fuer die Einrichtung. Laeuft NEBEN dem normalen Trinity-Backend
REM (Python 3.11) auf Port 8767. TTSService faellt automatisch auf Piper
REM zurueck, solange dieser Server nicht laeuft — kein Zwang, ihn zu starten.
REM Zum Beenden: Strg+C in diesem Fenster.
title XTTS-Server -- Strg+C zum Beenden
cd /d "%~dp0XTTS-Test"
if not exist venv\Scripts\python.exe (
    echo FEHLER: XTTS-Test\venv fehlt. Siehe XTTS-Test\README.md fuer die Einrichtung.
    pause
    exit /b 1
)
venv\Scripts\python.exe server.py
pause
