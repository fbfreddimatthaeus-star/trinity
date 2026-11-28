@echo off
rem ============================================================================
rem  TRINITY - Deinstallation (Zieldatei 7.1 Kriterium 7, 2026-11-07)
rem
rem  Entfernt die Programmteile, die install.bat angelegt hat (venv, Oberflaeche,
rem  Sprachmodelle in .tts_models). Deine Daten bleiben, ausser du waehlst sie
rem  einzeln ausdruecklich ab (Vorgabe ist immer "Nein"):
rem    - Einstellungen (config\settings.json und Kopien)
rem    - geschuetzte Schluessel (Windows-Anmeldeinformationsverwaltung, "Trinity/...")
rem    - Erweiterungen (extensions\)
rem    - Logs, Ausgaben und Laufzeitdaten (logs\, outputs\, memory\, .selfdev\)
rem    - Gedaechtnis-Ordner (Vault) - nur, wenn du den Pfad bestaetigst
rem  Python, Node.js, Ollama und die Ollama-Modelle bleiben installiert.
rem
rem  Aufruf:   uninstall.bat          fragt nach
rem            uninstall.bat /dry     zeigt nur, was passieren wuerde
rem
rem  Diese Datei muss CRLF-Zeilenenden behalten (siehe .gitattributes).
rem ============================================================================
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
set "DRY=0"
if /i "%~1"=="/dry" set "DRY=1"

echo.
echo  ==========================================
echo    TRINITY - Deinstallation
echo  ==========================================
if "%DRY%"=="1" echo    (Probelauf: es wird nichts geloescht)
echo.

rem --- Laeuft Trinity noch? Dann nichts anfassen (Dateien waeren gesperrt) -----
netstat -ano 2>nul | findstr /r /c:":8765 .*LISTENING" >nul
if not errorlevel 1 (
    echo  [ABBRUCH] Trinity laeuft noch. Bitte erst beenden: im Infobereich-Menue
    echo            "Beenden" waehlen und das Fenster "Trinity Backend" schliessen.
    exit /b 1
)

rem --- Vault-Pfad und Schluessel VOR dem Entfernen der Python-Umgebung --------
set "VAULT="
if exist "config\settings.json" (
    for /f "usebackq delims=" %%V in (`powershell -NoProfile -Command "try { (Get-Content -Raw 'config\settings.json' | ConvertFrom-Json).memory.vault_path } catch { '' }"`) do set "VAULT=%%V"
)

echo  Diese Programmteile werden entfernt:
for %%D in ("venv" "electron\node_modules" ".tts_models") do if exist "%%~D" echo    - %%~D
echo.
if "%DRY%"=="0" (
    set "ANSWER="
    set /p ANSWER="  Programmteile jetzt entfernen? [j/N] "
    if /i not "!ANSWER!"=="j" (
        echo  Abgebrochen - nichts geaendert.
        exit /b 0
    )
)

echo  Hinweis: Geloescht werden nur die Eintraege DIESER Installation ("Trinity/<Kennung>/...") und alte
echo  gemeinsame Eintraege mit genau ihren Werten. Andere Trinity-Installationen behalten ihre Schluessel.
call :ask KEYS "Geschuetzte Schluessel in der Windows-Anmeldeinformationsverwaltung - Eintraege Trinity/... - loeschen?"
if "!KEYS!"=="1" (
    if "%DRY%"=="1" (
        echo    [Probelauf] wuerde die Eintraege dieser Installation loeschen
    ) else if exist "venv\Scripts\python.exe" (
        "venv\Scripts\python.exe" -m backend.services.keystore purge
    ) else (
        echo    Python-Umgebung fehlt - Eintraege bitte in der Anmeldeinformationsverwaltung von Hand loeschen.
    )
)

for %%D in ("venv" "electron\node_modules" ".tts_models") do call :remove "%%~D"

call :ask SETTINGS "Einstellungen - config\settings.json und Kopien - loeschen?"
if "!SETTINGS!"=="1" (
    for %%F in ("config\settings.json" "config\settings.json.bak" "config\ws_token" "config\confirm_key" "config\connected_devices.json") do call :remove "%%~F"
)
call :ask EXT "Erweiterungen im Ordner extensions loeschen?"
if "!EXT!"=="1" call :remove "extensions"
call :ask DATA "Logs, Ausgaben und Laufzeitdaten - logs, outputs, memory, .selfdev - loeschen?"
if "!DATA!"=="1" (
    for %%D in ("logs" "outputs" "memory" ".selfdev") do call :remove "%%~D"
)
if defined VAULT if exist "!VAULT!" (
    echo.
    echo  Gedaechtnis-Ordner: !VAULT!
    call :ask VAULTDEL "Diesen Ordner mit allem, was Trinity ueber dich weiss, loeschen? Das ist nicht rueckgaengig zu machen."
    if "!VAULTDEL!"=="1" call :remove "!VAULT!"
)

echo.
echo  Fertig. Python, Node.js, Ollama und die Ollama-Modelle sind weiter installiert
echo  ^(Modelle entfernen: "ollama rm qwen2.5:7b"^). Den Trinity-Ordner selbst kannst
echo  du jetzt von Hand loeschen, falls du alles entfernen willst.
exit /b 0

rem ---------------------------------------------------------------------------
:ask
rem  %1 = Variablenname (1 = ja), %2 = Frage. Vorgabe Nein; im Probelauf immer "ja" anzeigen.
rem  Ohne Klammerbloecke: eine ")" im Text oder Pfad wuerde einen Block vorzeitig schliessen.
set "%~1=0"
if not "%DRY%"=="1" goto :ask_real
echo  [Probelauf] Frage: %~2
set "%~1=1"
exit /b 0
:ask_real
set "REPLY="
set /p REPLY="  %~2 [j/N] "
if /i "!REPLY!"=="j" set "%~1=1"
exit /b 0

:remove
set "TARGET=%~1"
if not exist "!TARGET!" exit /b 0
if not "%DRY%"=="1" goto :remove_real
echo    [Probelauf] wuerde entfernen: !TARGET!
exit /b 0
:remove_real
if exist "!TARGET!\*" rmdir /s /q "!TARGET!"
if exist "!TARGET!" if not exist "!TARGET!\*" del /f /q "!TARGET!"
if exist "!TARGET!" echo    konnte nicht entfernen: !TARGET!
if not exist "!TARGET!" echo    entfernt: !TARGET!
exit /b 0
