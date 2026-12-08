@echo off
setlocal
cd /d "%~dp0"
"%~dp0..\.venv\Scripts\python.exe" prep\scan_company_awards.py
if errorlevel 1 (echo Scan failed. & pause & exit /b 1)
pause
