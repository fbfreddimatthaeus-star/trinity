@echo off
rem ============================================================================
rem  TRINITY - Portable-Instanz bauen (Zieldatei 7.1 Kriterium 10)
rem
rem  Baut einen Ordner (USB-Stick, Mini-PC), der ohne Installation startet:
rem  Programm (nur Dateien aus Git), eigenes Python mit allen Paketen, Electron,
rem  Sprachmodelle. NIE kopiert: deine settings.json, Logs, Gedaechtnis, Vault
rem  und Schluessel. Schluessel traegst du danach mit portable-keys.bat ein
rem  (verschluesselt mit deiner Passphrase).
rem
rem  Aufruf: make_portable.bat E:\trinity-portable
rem  Diese Datei muss CRLF-Zeilenenden behalten (siehe .gitattributes).
rem ============================================================================
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title Trinity - Portable bauen

if not exist "venv\Scripts\python.exe" goto notinstalled
set "TARGET=%~1"
if not defined TARGET set /p "TARGET=Zielordner (z.B. E:\trinity-portable): "
if not defined TARGET goto usage

"venv\Scripts\python.exe" tools\make_portable.py "%TARGET%"
if errorlevel 1 goto failed
echo.
echo  Fertig. Auf dem Ziel-PC start-portable.bat im neuen Ordner ausfuehren.
echo  Ollama muss dort installiert sein, sonst gibt es kein lokales Sprachmodell.
pause
exit /b 0

:notinstalled
echo.
echo  Trinity ist hier noch nicht installiert. Bitte zuerst install.bat ausfuehren.
pause
exit /b 1

:usage
echo.
echo  Aufruf: make_portable.bat E:\trinity-portable
pause
exit /b 2

:failed
echo.
echo  Die Portable-Instanz konnte nicht gebaut werden (siehe Meldung oben).
pause
exit /b 1
