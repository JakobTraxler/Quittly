@echo off
cd /d "%~dp0"
title Quittly
where py >nul 2>nul
if errorlevel 1 (
  echo Python ist nicht installiert. Bitte zuerst Python 3.13 von python.org installieren
  echo ^(beim Installieren "Add python.exe to PATH" anhaken^).
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Erster Start: Programmumgebung wird eingerichtet, das dauert 1-2 Minuten ...
  py -3 -m venv .venv
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
)
echo Pruefe Programmbausteine ...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo Installation fehlgeschlagen - bitte Screenshot an Claude schicken.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" main.py
