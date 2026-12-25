@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 goto failed
)
if not exist ".venv\installed-v41" (
  .venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 goto failed
  echo installed > .venv\installed-v41
)
.venv\Scripts\python.exe app.py
pause
exit /b
:failed
echo Check Python 3.12 and network, then try again.
pause
exit /b 1
