@echo off
cd /d "%~dp0"
if not exist "..\.venv\Scripts\python.exe" (
 echo Shared Python environment not found.
 pause
 exit /b 1
)
"..\.venv\Scripts\python.exe" -c "import streamlit,pandas,plotly" || (
 echo Missing dependencies. Install the missing packages in the shared environment only after approval.
 pause
 exit /b 1
)
"..\.venv\Scripts\python.exe" -m streamlit run app.py --server.address 127.0.0.1 --server.port 8504 --browser.gatherUsageStats false
pause
