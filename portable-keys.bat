@echo off
rem ============================================================================
rem  TRINITY Portable - Schluessel eintragen
rem
rem  Speichert einen Schluessel verschluesselt in config\keys.enc (scrypt +
rem  Fernet, Passphrase nur im Kopf - sie wird nie gespeichert). Eingaben sind
rem  unsichtbar. In settings.json steht danach nur der Verweis "@keystore".
rem  Leere Eingabe beim Schluessel loescht ihn.
rem
rem  Diese Datei muss CRLF-Zeilenenden behalten (siehe .gitattributes).
rem ============================================================================
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title Trinity Portable - Schluessel

if not exist "portable.flag" goto broken
if not exist "python\python.exe" goto broken
set "TRINITY_PORTABLE=1"

echo.
echo  Welcher Schluessel?
echo    1 = Groq
echo    2 = Gemini
echo    3 = OpenRouter
echo    4 = Telegram-Bot
set "CHOICE="
set /p "CHOICE=Auswahl (1-4): "
set "KEYPATH="
if "%CHOICE%"=="1" set "KEYPATH=api_providers.groq.api_key"
if "%CHOICE%"=="2" set "KEYPATH=api_providers.gemini.api_key"
if "%CHOICE%"=="3" set "KEYPATH=api_providers.openrouter.api_key"
if "%CHOICE%"=="4" set "KEYPATH=telegram.bot_token"
if not defined KEYPATH goto badchoice

"python\python.exe" -m backend.services.keystore portable-set %KEYPATH%
echo.
echo  Cloud-Schluessel wirken nur im Betriebsmodell Gemischt oder Cloud
echo  (Einrichtung in der Oberflaeche). Trinity danach neu starten.
pause
exit /b 0

:badchoice
echo  Unbekannte Auswahl - nichts geaendert.
pause
exit /b 2

:broken
echo.
echo  Das ist keine Portable-Instanz (portable.flag oder python fehlt).
pause
exit /b 1
