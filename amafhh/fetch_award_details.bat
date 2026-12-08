@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0..\.venv\Scripts\python.exe"
echo Optional USAspending live requests (not SAM.gov). Use only if authorized.
set /p "GO=Type YES to proceed: "
if /I not "%GO%"=="YES" exit /b 0
"%PY%" prep\fetch_award_details.py
pause
