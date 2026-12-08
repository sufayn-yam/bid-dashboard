@echo off
setlocal
cd /d "%~dp0"
if not exist "..\.venv\Scripts\python.exe" (echo Parent virtual environment not found. & pause & exit /b 1)
"..\.venv\Scripts\python.exe" detach_from_bid_analysis.py
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%
