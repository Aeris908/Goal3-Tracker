@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0Goal4TrackerDesktop.exe" (
  echo Goal4TrackerDesktop.exe not found in the project folder.
  pause
  exit /b 1
)
start "" "%~dp0Goal4TrackerDesktop.exe" --record --ball-debug --weather-debug --export "export\live_validation_%RANDOM%_%RANDOM%"
