@echo off
REM Runs the unit tests for the KPI calculations
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (set PY=..\.venv\Scripts\python.exe) else (set PY=python)
"%PY%" -m pytest -q tests
pause
