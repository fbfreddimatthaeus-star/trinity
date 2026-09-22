@echo off
REM TrinityOS Shell — Vollbild-Overlay über dem Windows-Desktop (siehe
REM CLAUDE.md "TrinityOS Shell"). Eigener Electron-Prozess, unabhängig vom
REM Tray-HUD (start via `npm start` in electron/) — braucht `shell_enabled:
REM true` in config/settings.json, sonst beendet sich der Prozess sofort mit
REM einer klaren Log-Zeile (kein leeres Fenster).
cd /d "%~dp0electron"
call npm run shell
