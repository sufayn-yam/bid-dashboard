@echo off
setlocal
cd /d "%~dp0"
if not exist "..\.venv\Scripts\python.exe" (
 echo Dashboard Python environment not found.
 pause
 exit /b 1
)
"..\.venv\Scripts\python.exe" install_award_presentation.py
if errorlevel 1 (
 echo Installation stopped. See the message above.
 pause
 exit /b 1
)
echo Installation complete. Start AMAFHH using start_dashboard.bat.
pause
