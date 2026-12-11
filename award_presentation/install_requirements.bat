@echo off
REM One-time: installs the extra libraries this app needs into C:\bid-dashboard\.venv
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (set PY=..\.venv\Scripts\python.exe) else (set PY=python)
"%PY%" -m pip install -r requirements.txt
pause
