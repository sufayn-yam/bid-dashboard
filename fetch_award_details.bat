@echo off
REM Gets offers received / how it was competed for our lost and won awards from USAspending.gov.
REM Needs internet. Saves data\award_details.csv. Refresh the dashboard afterwards.
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python prep\fetch_award_details.py %*
pause
