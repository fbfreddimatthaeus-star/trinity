@echo off
rem ============================================================================
rem  TRINITY Portable - Starten (ohne Installation, Zieldatei 7.1 Kriterium 10)
rem
rem  Startet Backend und Oberflaeche aus diesem Ordner mit dem mitgebrachten
rem  Python und Electron. Sind Schluessel hinterlegt (config\keys.enc), fragt
rem  das Backend-Fenster nach der Passphrase - sie wird nie gespeichert.
rem
rem  Diese Datei muss CRLF-Zeilenenden behalten (siehe .gitattributes).
rem ============================================================================
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title Trinity Portable - Start

if not exist "portable.flag" goto broken
if not exist "python\python.exe" goto broken
if not exist "electron\node_modules\electron\dist\electron.exe" goto broken
set "TRINITY_PORTABLE=1"
set "HF_HOME=%~dp0.hf_cache"

echo  Starte Trinity Backend ...
start "Trinity Backend" cmd /k ""%~dp0start-trinity-backend.bat""
if exist "config\keys.enc" echo  Bitte im Fenster "Trinity Backend" die Passphrase eingeben.
"%SystemRoot%\System32\timeout.exe" /t 3 /nobreak >nul

echo  Starte Trinity Oberflaeche ...
start "Trinity Oberflaeche" /d "%~dp0electron" "%~dp0electron\node_modules\electron\dist\electron.exe" .
"%SystemRoot%\System32\timeout.exe" /t 5 >nul
exit /b 0

:broken
echo.
echo  Das ist keine vollstaendige Portable-Instanz. Bitte mit make_portable.bat neu bauen.
pause
exit /b 1
