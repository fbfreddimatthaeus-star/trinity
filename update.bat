@echo off
rem ============================================================================
rem  TRINITY - Update (Zieldatei 7.1 Kriterium 7, 6.4; Nutzer-Entscheidung 2026-11-07: ueber Git, mit Schutz)
rem
rem  Holt den neuen Stand des Programms. Nie angefasst werden: Gedaechtnis (Vault),
rem  config\settings.json, die geschuetzten Schluessel, extensions\, logs\, memory\ -
rem  sie stehen nicht in Git. Bricht ab und zeigt die Dateien, wenn am Programm
rem  lokal etwas geaendert wurde (z.B. per Selbstentwicklung oder von Hand) -
rem  ein Update ueberschreibt nie still eigene Aenderungen.
rem
rem  Aufruf:   update.bat          Update holen und Abhaengigkeiten aktualisieren
rem            update.bat /check   nur pruefen, ob es ein Update gibt
rem
rem  Diese Datei muss CRLF-Zeilenenden behalten (siehe .gitattributes).
rem ============================================================================
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
set "CHECK=0"
if /i "%~1"=="/check" set "CHECK=1"

echo.
echo  ==========================================
echo    TRINITY - Update
echo  ==========================================
echo.

rem --- Setup-Installation (Trinity-Setup.exe, 2026-11-11): Update ueber die latest.json der Update-Adresse ------
if exist "VERSION" if exist "python\python.exe" (
    set "PYTHONHOME="
    set "PYTHONPATH=%~dp0"
    set "PYTHONNOUSERSITE=1"
    "%~dp0python\python.exe" -m backend.services.updater %*
    exit /b !errorlevel!
)

where git >nul 2>nul
if errorlevel 1 (
    echo  [ABBRUCH] Git ist nicht installiert. Updates gibt es nur fuer Git-Installationen.
    exit /b 1
)
if not exist ".git" (
    echo  [ABBRUCH] Dieser Ordner ist keine Git-Installation - bitte neu installieren.
    exit /b 1
)

rem --- Laeuft Trinity noch? Dann nichts tauschen -----------------------------
netstat -ano 2>nul | findstr /r /c:":8765 .*LISTENING" >nul
if not errorlevel 1 (
    echo  [ABBRUCH] Trinity laeuft noch. Bitte erst beenden, dann update.bat erneut starten.
    exit /b 1
)

rem --- Eigene, nicht gesicherte Aenderungen am Programm? ---------------------
set "DIRTY="
for /f "delims=" %%L in ('git status --porcelain --untracked-files^=no') do set "DIRTY=1"
if defined DIRTY (
    echo  [ABBRUCH] Am Programm wurde lokal etwas geaendert - ein Update wuerde es ueberschreiben:
    git status --short --untracked-files=no
    echo.
    echo  Sichern ^(Kopie der Aenderungen^): git stash push -m "vor Update"
    echo  Danach update.bat erneut starten; zurueckholen mit: git stash pop
    exit /b 1
)

echo  - Frage den neuen Stand ab ...
git fetch --quiet
if errorlevel 1 (
    echo  [ABBRUCH] Keine Verbindung zum Update-Server ^(git fetch^). Spaeter erneut versuchen.
    exit /b 1
)
for /f %%N in ('git rev-list --count HEAD..@{u} 2^>nul') do set "INCOMING=%%N"
for /f %%N in ('git rev-list --count @{u}..HEAD 2^>nul') do set "LOCAL=%%N"
if not defined INCOMING (
    echo  [ABBRUCH] Fuer diesen Zweig ist kein Update-Ziel eingetragen ^(kein Upstream^).
    exit /b 1
)
if not "!LOCAL!"=="0" (
    echo  [ABBRUCH] Hier gibt es !LOCAL! eigene Programm-Aenderung^(en^), die es oben nicht gibt
    echo            ^(z.B. genehmigte Selbstentwicklung^). Ein Update koennte sie verdraengen:
    git log --oneline @{u}..HEAD
    echo.
    echo  Sichern: git branch sicherung-vor-update   ^(danach kann ein Entwickler sie zusammenfuehren^)
    exit /b 1
)
if "!INCOMING!"=="0" (
    echo  Trinity ist aktuell - kein Update noetig.
    exit /b 0
)
echo  - !INCOMING! neue Aenderung^(en^) verfuegbar:
git log --oneline HEAD..@{u}
if "%CHECK%"=="1" exit /b 0

for /f %%H in ('git rev-parse HEAD') do set "OLD=%%H"
git pull --ff-only --quiet
if errorlevel 1 (
    echo  [ABBRUCH] Das Update liess sich nicht sauber einspielen ^(git pull --ff-only^). Nichts geaendert.
    exit /b 1
)

rem --- Abhaengigkeiten nur, wenn sich ihre Listen geaendert haben -----------
git diff --quiet !OLD! HEAD -- backend\requirements.txt
if errorlevel 1 (
    echo  - Aktualisiere Python-Pakete ...
    "venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
)
git diff --quiet !OLD! HEAD -- electron\package.json electron\package-lock.json
if errorlevel 1 (
    echo  - Aktualisiere die Oberflaeche ^(npm install^) ...
    pushd electron
    call npm install --no-audit --no-fund
    popd
)

echo.
echo  Update fertig. Starte Trinity wie gewohnt mit start-trinity.bat.
echo  Beim ersten Start uebernimmt Trinity bei Bedarf Einstellungen automatisch.
exit /b 0
