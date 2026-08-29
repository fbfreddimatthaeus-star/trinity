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
title Trinity Display -- Strg+C zum Beenden
cd /d "%~dp0electron"
call npm run display
pause
