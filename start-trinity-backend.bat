@echo off
rem ============================================================================
rem  Trinity Backend - Standard-Startweg (nur das Backend, ohne Oberflaeche).
rem
rem  Wird von start-trinity.bat und vom Neustart-Button der Oberflaeche benutzt.
rem  Startet IMMER ueber den Supervisor (python -m backend.run_supervised), nie
rem  direkt main.py: nur der Supervisor startet das Backend nach einem Absturz
rem  automatisch neu (nach 3 Sekunden, hoechstens 5 Versuche, danach Telegram-
rem  Alarm), setzt den Crash-Loop-Schutz um und faengt den kontrollierten
rem  Neustart nach einer genehmigten Selbstaenderung bzw. dem Einrichtungs-
rem  assistenten ab (Exit-Code 75).
rem
rem  Diese Datei muss CRLF-Zeilenenden behalten (siehe .gitattributes).
rem ============================================================================
cd /d "%~dp0"
title Trinity Backend

rem Portable-Instanz (make_portable.bat): mitgebrachtes Python statt venv
if exist "portable.flag" if exist "python\python.exe" goto portable
rem Setup-Installation (Trinity-Setup.exe): mitgebrachtes Python ohne venv
if not exist "venv\Scripts\activate.bat" if exist "python\python.exe" goto bundled

if not exist "venv\Scripts\activate.bat" (
    echo.
    echo  Trinity ist noch nicht installiert. Bitte zuerst install.bat ausfuehren.
    echo.
    pause
    exit /b 1
)

call venv\Scripts\activate.bat
python -m backend.run_supervised
exit /b

:bundled
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
if exist "%~dp0.hf_cache" set "HF_HOME=%~dp0.hf_cache"
if exist "%~dp0ms-playwright" set "PLAYWRIGHT_BROWSERS_PATH=%~dp0ms-playwright"
"%~dp0python\python.exe" -m backend.run_supervised
exit /b

:portable
set "TRINITY_PORTABLE=1"
set "HF_HOME=%~dp0.hf_cache"
"%~dp0python\python.exe" -m backend.run_supervised
