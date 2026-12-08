@echo off
REM Opens the SAM.gov Bid Analysis dashboard in your browser.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Run setup.bat first. & pause & exit /b 1)
call .venv\Scripts\activate.bat
streamlit run app.py
