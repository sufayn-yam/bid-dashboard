@echo off
REM AMAFHH Award Intelligence dashboard (read-only over C:\bid-dashboard\data\amafhh)
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
if exist "..\.venv\Scripts\python.exe" (set PY=..\.venv\Scripts\python.exe) else (set PY=python)
"%PY%" -m streamlit run app_amafhh.py --server.port 8611
pause
