@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PY%" (echo Shared .venv not found. & pause & exit /b 1)
echo AMAFHH Bid Analysis: http://127.0.0.1:8503
"%PY%" -m streamlit run app.py --server.port 8503 --server.address 127.0.0.1 --server.headless true
pause
