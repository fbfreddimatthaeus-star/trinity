@echo off
rem ============================================================================
rem  trinity - Coding mit Trinity im aktuellen Ordner (backend\cli.py)
rem
rem  Aufruf aus jedem Projektordner:  trinity  oder  trinity "Auftrag"
rem  Trinity muss laufen (Startmenue). Das Setup traegt diesen Ordner in den PATH ein.
rem
rem  Diese Datei muss CRLF-Zeilenenden behalten (siehe .gitattributes).
rem ============================================================================
setlocal
set "PYTHONPATH=%~dp0"
set "PYTHONHOME="
set "PYTHONNOUSERSITE=1"
set "PYTHONIOENCODING=utf-8"
if exist "%~dp0venv\Scripts\python.exe" goto venv
if exist "%~dp0python\python.exe" goto bundled
echo  Trinity ist hier nicht installiert (weder venv noch python\ gefunden).
exit /b 1

:venv
"%~dp0venv\Scripts\python.exe" -m backend.cli %*
exit /b %errorlevel%

:bundled
"%~dp0python\python.exe" -m backend.cli %*
exit /b %errorlevel%
