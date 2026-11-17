@echo off
rem ============================================================================
rem  Trinity - Diagnose-Paket fuer Tester (STATUS.md B4, 2026-09-26).
rem
rem  Erstellt eine ZIP-Datei unter outputs\diagnose\ mit den letzten Log-Zeilen,
rem  den Versionen und einer Kopie der Einstellungen OHNE API-Keys, Tokens, PIN
rem  und Telegram-IDs. Funktioniert auch, wenn Trinity selbst nicht startet.
rem  Im laufenden Trinity geht dasselbe ueber Settings -> Diagnose-Paket erstellen.
rem
rem  Diese Datei muss CRLF-Zeilenenden behalten (siehe .gitattributes).
rem ============================================================================
cd /d "%~dp0"
title Trinity Diagnose

rem Installation mit der Setup-Datei: eigenes Python unter python\ statt venv
set "PY=venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python\python.exe"
set "PYTHONNOUSERSITE=1"
if not exist "%PY%" (
    echo.
    echo  Trinity ist noch nicht installiert. Bitte zuerst install.bat oder die Setup-Datei ausfuehren.
    echo.
    pause
    exit /b 1
)

"%PY%" -m backend.services.diagnostics_service
if not errorlevel 1 start "" "%~dp0outputs\diagnose"
echo.
pause
