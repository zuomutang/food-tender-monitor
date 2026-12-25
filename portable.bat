@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\python.exe" (
  echo Extract the entire ZIP before starting.
  pause
  exit /b 1
)
"runtime\python.exe" -B launch.py
pause
