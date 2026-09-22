@echo off
rem ============================================================================
rem  TRINITY - Starten (Beta-Vorbereitung 1.1/1.5)
rem
rem  Startet das Backend UND die Oberflaeche in zwei getrennten Fenstern:
rem    Fenster 1 "Trinity Backend"     - python -m backend.run_supervised
rem                                      (der Supervisor startet das Backend nach einem
rem                                       Absturz automatisch neu, nie direkt main.py)
rem    Fenster 2 "Trinity Oberflaeche" - npm start (Electron)
rem
rem  Das Backend-Fenster bitte offen lassen - es zeigt Fehlermeldungen an.
rem  Schliessen beider Fenster beendet Trinity.
rem
rem  Diese Datei muss CRLF-Zeilenenden behalten (siehe .gitattributes).
rem ============================================================================
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
title Trinity - Start

if not exist "venv\Scripts\activate.bat" (
    echo.
    echo  Trinity ist noch nicht installiert. Bitte zuerst install.bat ausfuehren.
    echo.
    pause
    exit /b 1
)
if not exist "electron\node_modules\electron\dist\electron.exe" (
    echo.
    echo  Die Oberflaeche ist noch nicht vollstaendig installiert. Bitte install.bat ausfuehren.
    echo.
    pause
    exit /b 1
)
if not exist "config\settings.json" (
    copy /y "config\settings.example.json" "config\settings.json" >nul
)

rem --- Backend: nur starten, wenn nicht schon eins laeuft (Port 8765) ------------
rem Ein lauschender Port hat als Gegenadresse immer 0.0.0.0:0 (oder [::]:0). Bewusst
rem NICHT nach dem Wort "LISTENING" suchen: netstat uebersetzt es (deutsches Windows:
rem "ABHOEREN"), der Test haette dort nie ein laufendes Backend erkannt.
set "BACKEND_RUNNING=0"
netstat -ano -p tcp | findstr /r /c:":8765  *0\.0\.0\.0:0 " /c:":8765  *\[::\]:0 " >nul 2>nul
if not errorlevel 1 set "BACKEND_RUNNING=1"

if "%BACKEND_RUNNING%"=="1" (
    echo  Ein Trinity-Backend laeuft bereits - es wird nicht doppelt gestartet.
) else (
    echo  Starte Trinity Backend ...
    start "Trinity Backend" cmd /k ""%~dp0start-trinity-backend.bat""
    rem kurz warten, damit das Backend vor der Oberflaeche hochfaehrt (timeout.exe ausdruecklich
    rem aus System32: bei Nutzern mit Git-Unix-Tools im PATH gewinnt sonst ein anderes "timeout")
    "%SystemRoot%\System32\timeout.exe" /t 3 /nobreak >nul
)

echo  Starte Trinity Oberflaeche ...
start "Trinity Oberflaeche" /d "%~dp0electron" cmd /k "npm start"

echo.
echo  Trinity startet. Beim ersten Start erscheint der Einrichtungsassistent.
echo  Dieses Fenster kann geschlossen werden.
"%SystemRoot%\System32\timeout.exe" /t 5 >nul
exit /b 0
