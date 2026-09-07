@echo off
REM Trinity Backend — Standard-Startskript (Terminal 1, siehe README.md Schritt 7).
REM Nutzt run_supervised.py statt main.py direkt: nur der Supervisor kann
REM den Crash-Loop-Schutz und den kontrollierten Selbstentwicklungs-Neustart
REM (Zieldatei Block 5, RESTART_EXIT_CODE) überhaupt greifen lassen.
cd /d "%~dp0"
call venv\Scripts\activate.bat
python -m backend.run_supervised
