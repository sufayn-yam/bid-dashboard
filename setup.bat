@echo off
REM One-time setup: creates the .venv in this folder and installs the 3 packages the dashboard needs.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Creating .venv ...
    python -m venv .venv || (echo Python not found. Install Python 3.12+ and tick "Add python.exe to PATH". & pause & exit /b 1)
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
echo.
echo Setup done. Double-click start_dashboard.bat to open the dashboard.
pause
