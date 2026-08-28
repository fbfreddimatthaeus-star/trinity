@echo off
REM TRINITY Shell (Phase C) — manueller Start.
REM Startet NIE automatisch mit Windows — bewusst nur per Doppelklick hier.
REM Zum sauberen Beenden: Strg+C in diesem Fenster druecken. Das eigentliche
REM Schliessprotokoll laeuft in trinity-shell.js (Fenster zerstoeren, Klick-
REM Durchleitung zuruecksetzen, Prozess beenden) und schliesst NUR die Shell —
REM Backend und Tray-App laufen unabhaengig weiter.
REM Hinweis: cmd.exe fragt bei Batch-Dateien nach Strg+C manchmal zusaetzlich
REM "Terminate batch job (Y/N)?" — das ist eine normale cmd.exe-Eigenheit,
REM die Shell selbst hat sich bis dahin schon sauber beendet. Einfach mit Y
REM (oder Enter) bestaetigen.
title Trinity Shell -- Strg+C zum Beenden
cd /d "%~dp0electron"
call npm run shell
pause
