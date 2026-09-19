@echo off
REM TrinityOS Display — Ambient Display für den zweiten Monitor (siehe
REM CLAUDE.md "Ambient Display"). Eigener Electron-Prozess, unabhängig vom
REM Tray-HUD — braucht `display.enabled: true` in config/settings.json,
REM sonst beendet sich der Prozess sofort mit einer klaren Log-Zeile (kein
REM leeres Fenster). Strg+C in diesem Fenster beendet sauber.
cd /d "%~dp0electron"
call npm run display
