@echo off
REM TRINITY Ambient Display (oberer Bildschirm) — manueller Start.
REM Startet NIE automatisch mit Windows — bewusst nur per Doppelklick hier.
REM Zum sauberen Beenden: Strg+C in diesem Fenster druecken. Das eigentliche
REM Schliessprotokoll laeuft in trinity-display.js (Fenster zerstoeren,
REM Prozess beenden) und schliesst NUR das Display (+ ggf. offenes Buehnen-
REM Fenster auf Bildschirm 2) — Backend und Tray-App laufen unabhaengig weiter.
REM Hinweis: cmd.exe fragt bei Batch-Dateien nach Strg+C manchmal zusaetzlich
REM "Terminate batch job (Y/N)?" — normale cmd.exe-Eigenheit, einfach mit Y
REM (oder Enter) bestaetigen.
REM Bewusst "node_modules\.bin\electron.cmd" statt "npm run display": npm haengt
REM auf Windows eine zusaetzliche cmd.exe/node-Prozessebene zwischen Konsole
REM und Electron, die den Strg+C-Konsolen-Event stellenweise nicht zuverlaessig
REM durchreicht (bekannte npm-auf-Windows-Eigenheit). Direkter Aufruf = ein
REM Prozess-Hop weniger = zuverlaessigeres SIGINT in trinity-display.js.
title Trinity Display -- Strg+C zum Beenden
cd /d "%~dp0electron"
call node_modules\.bin\electron.cmd trinity-display.js
pause
