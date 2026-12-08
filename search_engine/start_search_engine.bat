@echo off
setlocal
cd /d "%~dp0"
if not exist "..\.venv\Scripts\python.exe" (echo Parent virtual environment not found. & pause & exit /b 1)
echo http://127.0.0.1:8502
"..\.venv\Scripts\python.exe" -m streamlit run app.py --server.address 127.0.0.1 --server.port 8502 --server.headless true --browser.gatherUsageStats false --logger.level error --theme.base light --theme.primaryColor "#167d8d"
if errorlevel 1 pause
