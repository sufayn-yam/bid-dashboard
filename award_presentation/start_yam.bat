@echo off
REM YAM TECH Award Intelligence dashboard (read-only over C:\bid-dashboard\data)
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
if exist "..\.venv\Scripts\python.exe" (set PY=..\.venv\Scripts\python.exe) else (set PY=python)
"%PY%" -m streamlit run app_yam.py --server.port 8612
pause
