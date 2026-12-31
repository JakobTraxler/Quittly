@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title Quittly - EXE bauen
echo ============================================================
echo   Quittly als Windows-Programm (EXE) bauen
echo   Deine Daten (Rechnungen, Belege, Logo) kommen NICHT hinein.
echo ============================================================
echo.
rem ---- Gebaut wird in einem lokalen Ordner (nicht in OneDrive): OneDrive sperrt Dateien
rem ---- waehrend des Synchronisierens und die Pfade werden zu lang - daran scheitert pip/PyInstaller.
set "SRC=%~dp0"
set "WORK=%LOCALAPPDATA%\Quittly-Build"
set "VENV=%WORK%\venv"
set "BSRC=%WORK%\src"
if not exist "%WORK%" mkdir "%WORK%"

where py >nul 2>nul
if errorlevel 1 (
  echo Python ist nicht installiert. Bitte zuerst Python 3.13 von python.org installieren.
  pause
  exit /b 1
)
rem Python 3.13 bevorzugen (dafuer gibt es alle Pakete sicher), sonst die neueste Version
set "PYV=-3.13"
py -3.13 -c "print()" >nul 2>nul || set "PYV=-3"

rem alte, kaputte .venv im OneDrive-Ordner (von der ersten Version dieser Datei) entfernen
if exist "%SRC%.venv" (
  echo Entferne alte .venv aus dem OneDrive-Ordner ...
  rmdir /s /q "%SRC%.venv"
)

if not exist "%VENV%\Scripts\python.exe" (
  echo Erstelle Python-Umgebung in %VENV% ...
  py %PYV% -m venv "%VENV%"
  if errorlevel 1 (
    echo Konnte die Python-Umgebung nicht anlegen.
    pause
    exit /b 1
  )
)
echo Installiere/aktualisiere Pakete (kann beim ersten Mal ein paar Minuten dauern) ...
"%VENV%\Scripts\python.exe" -m pip install -q --upgrade pip
"%VENV%\Scripts\python.exe" -m pip install -q -r "%SRC%requirements.txt" pyinstaller
if errorlevel 1 (
  echo.
  echo Fehler beim Installieren der Pakete - bitte Screenshot an Claude schicken.
  pause
  exit /b 1
)

echo Kopiere Programmdateien nach %BSRC% ...
if exist "%BSRC%" rmdir /s /q "%BSRC%"
robocopy "%SRC%." "%BSRC%" /E /XD .venv dist build __pycache__ /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 (
  echo Fehler beim Kopieren der Dateien.
  pause
  exit /b 1
)
cd /d "%BSRC%"

"%VENV%\Scripts\pyinstaller.exe" --noconfirm --windowed --name Quittly --icon app\assets\icon.ico --add-data "app\assets\fonts;app\assets\fonts" --add-data "app\assets\icon.png;app\assets" --add-data "app\assets\zeichen.png;app\assets" --add-data "app\assets\icon.ico;app\assets" --add-data "app\assets\qtbase_de.qm;app\assets" --add-data "app\assets\leaflet;app\assets\leaflet" --add-data "app\assets\anleitung;app\assets\anleitung" --add-data "app\assets\woerterbuch;app\assets\woerterbuch" --add-data "LICENSE;." --collect-data pdfminer --collect-all pi_heif --hidden-import _pi_heif --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets --collect-all webview2 --collect-submodules winrt main.py
if errorlevel 1 (
  echo Fehler beim Bauen - bitte Screenshot an Claude schicken.
  pause
  exit /b 1
)
echo Entferne nicht gebrauchte Teile ...
"%VENV%\Scripts\python.exe" verschlanken.py dist\Quittly
echo Erstelle ZIP zum Weitergeben ...
powershell -NoProfile -Command "Compress-Archive -Path dist\Quittly -DestinationPath dist\Quittly-Windows.zip -Force"

rem ---- Installer mit Inno Setup (falls installiert) ----
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
set "SETUP_OK="
if defined ISCC (
  for /f "delims=" %%v in ('%VENV%\Scripts\python.exe -c "import app.core as c; print(c.VERSION)"') do set "APPVER=%%v"
  echo Erstelle Installer ^(Version !APPVER!^) ...
  "!ISCC!" /Q "/DMyAppVersion=!APPVER!" installer.iss
  if not errorlevel 1 set "SETUP_OK=1"
)

rem ---- Ergebnis zurueck in den Ordner dieser Datei (dist) ----
if not exist "%SRC%dist" mkdir "%SRC%dist"
copy /y "dist\Quittly-Windows.zip" "%SRC%dist\" >nul
if defined SETUP_OK copy /y "dist\Quittly-Setup.exe" "%SRC%dist\" >nul
cd /d "%SRC%"
echo.
echo FERTIG!
echo   Zum Weitergeben: dist\Quittly-Windows.zip
if defined SETUP_OK (
  echo   Installer:       dist\Quittly-Setup.exe   ^<- doppelklicken zum Installieren/Updaten
) else (
  echo   Installer:       NICHT erstellt - Inno Setup 6 fehlt ^(jrsoftware.org^)
)
explorer "%SRC%dist"
pause
