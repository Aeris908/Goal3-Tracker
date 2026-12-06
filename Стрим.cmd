@echo off
cd /d "%~dp0"
if not exist "%~dp0Goal4TrackerDesktop.exe" (
  echo Goal4TrackerDesktop.exe not found in the project folder.
  pause
  exit /b 1
)
start "" "%~dp0Goal4TrackerDesktop.exe" --stream
