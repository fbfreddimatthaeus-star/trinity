@echo off
rem ============================================================================
rem  TRINITY - Installation (Beta-Vorbereitung 1.1)
rem
rem  Prueft Python, Node.js und Ollama, richtet die Python-Umgebung (venv) und
rem  die Oberflaeche ein und legt config\settings.json an.
rem
rem  Aufruf:   install.bat            Installation, fragt nach den optionalen Paketen
rem            install.bat /full      mit optionalen Paketen (XTTS, Bilder, Code-Wissen), ohne Frage
rem            install.bat /core      nur der Kern, ohne Frage
rem            install.bat /check     nur Voraussetzungen pruefen, nichts installieren
rem
rem  Diese Datei muss CRLF-Zeilenenden behalten (siehe .gitattributes) - mit
rem  reinen LF-Zeilenenden koennen cmd-Sprungmarken und Klammerbloecke brechen.
rem ============================================================================
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
title Trinity - Installation

set "CHECK_ONLY=0"
if /i "%~1"=="/check" set "CHECK_ONLY=1"
if /i "%~1"=="--check" set "CHECK_ONLY=1"
rem Optionale Pakete (STATUS.md B5, 2026-09-26): ask = nachfragen, yes/no = ohne Frage.
set "OPTIONAL=ask"
if /i "%~1"=="/full" set "OPTIONAL=yes"
if /i "%~1"=="--full" set "OPTIONAL=yes"
if /i "%~1"=="/core" set "OPTIONAL=no"
if /i "%~1"=="--core" set "OPTIONAL=no"

echo.
echo  ==========================================
echo    TRINITY - Installation
echo  ==========================================
if "%CHECK_ONLY%"=="1" echo    (Nur Pruefung - es wird nichts installiert)
echo.

rem --- 1/4 Python 3.11 bis 3.14 -------------------------------------------------
rem Reihenfolge = Praeferenz: 3.11/3.12 sind die Versionen, mit denen Trinity
rem entwickelt und getestet wird; das normale "python" (kann jede Version 3.11-3.14
rem sein) und neuere Versionen kommen erst danach.
echo [1/4] Suche Python 3.11 oder neuer ...
set "PYTHON_CMD="
for %%C in ("py -3.11" "py -3.12" "python" "py -3.13" "py -3.14") do (
    if not defined PYTHON_CMD (
        %%~C -c "import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] < (3,15) else 1)" >nul 2>nul
        if not errorlevel 1 set "PYTHON_CMD=%%~C"
    )
)
if not defined PYTHON_CMD (
    echo.
    echo  [FEHLER] Python 3.11 bis 3.14 wurde nicht gefunden.
    echo.
    echo    Bitte installiere Python von:  https://www.python.org/downloads/
    echo    WICHTIG: Beim Installieren unten "Add python.exe to PATH" anhaken.
    echo    Danach diese install.bat erneut ausfuehren.
    echo.
    pause
    exit /b 1
)
for /f "delims=" %%V in ('%PYTHON_CMD% --version 2^>^&1') do echo        gefunden: %%V  (%PYTHON_CMD%)

rem --- 2/4 Node.js 18 oder neuer -----------------------------------------------
echo [2/4] Suche Node.js ...
where node >nul 2>nul
if errorlevel 1 (
    echo.
    echo  [FEHLER] Node.js wurde nicht gefunden.
    echo.
    echo    Bitte installiere Node.js ^(LTS-Version^) von:  https://nodejs.org/
    echo    Danach diese install.bat erneut ausfuehren.
    echo.
    pause
    exit /b 1
)
for /f "delims=" %%V in ('node --version') do set "NODE_VERSION=%%V"
set "NODE_MAJOR=!NODE_VERSION:~1!"
for /f "tokens=1 delims=." %%M in ("!NODE_MAJOR!") do set "NODE_MAJOR=%%M"
if !NODE_MAJOR! LSS 18 (
    echo.
    echo  [FEHLER] Node.js !NODE_VERSION! ist zu alt - Trinity braucht Version 18 oder neuer.
    echo    Bitte aktualisieren von:  https://nodejs.org/
    echo.
    pause
    exit /b 1
)
echo        gefunden: Node.js !NODE_VERSION!

rem --- 3/4 Ollama (nur Hinweis, blockiert die Installation nicht) ---------------
echo [3/4] Suche Ollama (lokales KI-Modell) ...
set "OLLAMA_FOUND=0"
where ollama >nul 2>nul
if not errorlevel 1 set "OLLAMA_FOUND=1"
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_FOUND=1"
if "%OLLAMA_FOUND%"=="0" (
    echo.
    echo  [HINWEIS] Ollama ist nicht installiert.
    echo    Ohne Ollama hat Trinity kein lokales KI-Modell und kann nur ueber die
    echo    Claude API antworten ^(dafuer brauchst du einen API Key^).
    echo    Download:  https://ollama.com/download
    echo.
) else (
    set "OLLAMA_UP=0"
    curl.exe -s -m 3 http://localhost:11434/api/tags >nul 2>nul
    if not errorlevel 1 set "OLLAMA_UP=1"
    if "!OLLAMA_UP!"=="1" (
        echo        Ollama laeuft.
        set "MISSING_MODEL=0"
        ollama list 2>nul | findstr /b /i /c:"qwen2.5:7b" >nul
        if errorlevel 1 set "MISSING_MODEL=1"
        if "!MISSING_MODEL!"=="1" (
            echo.
            echo  [HINWEIS] Das Standard-Modell fehlt noch. Bitte in einer Eingabeaufforderung ausfuehren:
            echo        ollama pull qwen2.5:7b
            echo        ollama pull llama3.1:8b
            echo    ^(ca. 4,7 + 4,9 GB Download; llama3.1:8b ist das lokale Backup, siehe README^)
            echo.
        )
    ) else (
        echo.
        echo  [HINWEIS] Ollama ist installiert, laeuft aber gerade nicht.
        echo    Bitte Ollama ueber das Startmenue starten ^(Symbol erscheint im Infobereich^).
        echo    Trinity meldet sich spaeter selbst, sobald Ollama erreichbar ist.
        echo.
    )
)

if "%CHECK_ONLY%"=="1" (
    echo [4/4] Uebersprungen ^(nur Pruefung^).
    echo.
    echo  Pruefung abgeschlossen - alle Voraussetzungen fuer die Installation sind erfuellt.
    echo.
    exit /b 0
)

rem --- 4/4 Einrichten ----------------------------------------------------------
echo [4/4] Richte Trinity ein ...
echo.

if not exist "venv\Scripts\python.exe" (
    echo  - Erstelle Python-Umgebung ^(venv^) ...
    %PYTHON_CMD% -m venv venv
    if errorlevel 1 (
        echo.
        echo  [FEHLER] Die Python-Umgebung konnte nicht erstellt werden.
        echo    Bitte pruefe, ob genug Speicherplatz frei ist und der Ordner beschreibbar ist.
        pause
        exit /b 1
    )
) else (
    echo  - Python-Umgebung ^(venv^) ist schon vorhanden.
)

echo  - Installiere Python-Pakete (Kern, das kann einige Minuten dauern) ...
"venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>nul
"venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
if errorlevel 1 (
    echo.
    echo  [FEHLER] Die Python-Pakete konnten nicht installiert werden.
    echo    Haeufige Ursachen: keine Internetverbindung, zu wenig Speicherplatz.
    echo    Einfach install.bat noch einmal ausfuehren - bereits Geladenes wird wiederverwendet.
    echo.
    pause
    exit /b 1
)

rem Optionale Pakete: alles rund um PyTorch (ca. 2 GB) - Stimm-Klonen/XTTS, Bild-
rem Generierung, Code-Wissen (RAG), Video-Analyse. Ohne sie laeuft Trinity vollstaendig,
rem jede dieser Funktionen faellt sauber zurueck. Ohne Tastatur (z.B. unbeaufsichtigt)
rem gilt nach 30 Sekunden die Vorgabe N.
if "%OPTIONAL%"=="ask" (
    echo.
    echo  Optionale Pakete ^(ca. 2 GB, 5-10 Minuten^):
    echo    natuerlichere Stimme und Stimm-Klonen ^(XTTS^), Bild-Generierung,
    echo    "Trinity kennt ihren eigenen Code", Video-Analyse.
    echo    Ohne sie laeuft Trinity vollstaendig - nur diese Funktionen fehlen dann.
    echo    Nachholen geht jederzeit mit:  install.bat /full
    choice /C JN /T 30 /D N /M "  Jetzt mitinstallieren"
    if errorlevel 2 (set "OPTIONAL=no") else (set "OPTIONAL=yes")
)
if "%OPTIONAL%"=="yes" (
    echo  - Installiere optionale Pakete ^(ca. 2 GB^) ...
    "venv\Scripts\python.exe" -m pip install -r backend\requirements-optional.txt
    if errorlevel 1 (
        echo    [HINWEIS] Die optionalen Pakete konnten nicht vollstaendig installiert werden -
        echo    Trinity laeuft trotzdem. Spaeter erneut versuchen mit:  install.bat /full
    )
) else (
    echo  - Optionale Pakete uebersprungen ^(nachholen mit install.bat /full^).
)

rem Anhang D.7: deutsche Standardstimme (Piper, ca. 67 MB, Hash-geprueft). Schlaegt das fehl,
rem spricht Trinity mit der Windows-Stimme - im Setup laesst sich die Stimme spaeter laden.
echo  - Lade deutsche Stimme ^(Piper Kerstin, ca. 67 MB^) ...
"venv\Scripts\python.exe" -m backend.services.piper_voices de_DE-kerstin-low
if errorlevel 1 (
    echo    [HINWEIS] Die Stimme konnte nicht geladen werden - Trinity spricht solange mit der Windows-Stimme.
)

rem Optional: gesprochenes Wake-Word "Hey Jarvis". Schlaegt die Installation fehl,
rem bleibt Win+J als Einstieg - deshalb nur eine Warnung, kein Abbruch.
echo  - Installiere optionales Wake-Word-Paket ...
"venv\Scripts\python.exe" -m pip install openwakeword >nul 2>nul
if errorlevel 1 (
    echo    [HINWEIS] Wake-Word ^(Hey Jarvis^) konnte nicht installiert werden - kein Problem, Win+J funktioniert trotzdem.
)

echo  - Installiere Oberflaeche (Node-Pakete) ...
pushd electron
call npm install --no-audit --no-fund
set "NPM_RESULT=!errorlevel!"
popd
if not "!NPM_RESULT!"=="0" (
    echo.
    echo  [FEHLER] Die Oberflaeche konnte nicht installiert werden ^(npm install^).
    echo    Bitte pruefe deine Internetverbindung und fuehre install.bat erneut aus.
    echo.
    pause
    exit /b 1
)

rem Electron laedt sein Programm seit Version 44 NICHT mehr beim "npm install",
rem sondern erst beim allerersten Start (stumm, ca. 130 MB) - fuer einen Tester
rem sieht das wie ein haengender oder kaputter erster Start aus. Deshalb hier
rem ausdruecklich herunterladen, mit Fortschritt und verstaendlicher Fehlermeldung.
echo  - Lade die Oberflaeche herunter ^(Electron, ca. 130 MB - das dauert einen Moment^) ...
if not exist "logs" mkdir "logs"
pushd electron
node node_modules\electron\install.js 2>..\logs\install-electron.log
set "ELECTRON_RESULT=!errorlevel!"
popd
if not "!ELECTRON_RESULT!"=="0" (
    echo.
    echo  [FEHLER] Die Oberflaeche konnte nicht heruntergeladen werden.
    echo    Bitte pruefe deine Internetverbindung ^(Firmennetzwerke blockieren manchmal github.com^)
    echo    und fuehre install.bat erneut aus - Bereits Geladenes bleibt erhalten.
    echo    Technische Details: logs\install-electron.log
    echo.
    pause
    exit /b 1
)
if not exist "electron\node_modules\electron\dist\electron.exe" (
    echo.
    echo  [FEHLER] Die Oberflaeche wurde nicht vollstaendig installiert ^(electron.exe fehlt^).
    echo    Bitte fuehre install.bat erneut aus.
    echo.
    pause
    exit /b 1
)

if not exist "config\settings.json" (
    copy /y "config\settings.example.json" "config\settings.json" >nul
    echo  - Einstellungen angelegt: config\settings.json
) else (
    echo  - Einstellungen sind schon vorhanden ^(config\settings.json bleibt unveraendert^).
)

echo.
echo  ==========================================
echo    Installation abgeschlossen.
echo    Starte Trinity mit start-trinity.bat
echo  ==========================================
echo.
echo    Beim ersten Start hilft dir ein kurzer Einrichtungsassistent.
echo.
pause
exit /b 0
