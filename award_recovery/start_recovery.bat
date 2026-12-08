@echo off
setlocal
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
 echo Existing dashboard Python environment not found.
 pause
 exit /b 1
)
if not exist "data\sam_bids_award_status_unknown.csv" (
 echo Save the current Unknown bids export as data\sam_bids_award_status_unknown.csv first.
 pause
 exit /b 1
)
echo 1 - Local indexed recovery only ^(recommended first^)
echo 2 - Local plus USAspending ^(up to 10 lookup attempts^)
echo 3 - Local plus SAM Contract Awards ^(up to 5 lookup attempts; existing daily cap applies^)
choice /C 123 /N /M "Choose 1, 2 or 3: "
if errorlevel 3 goto sam
if errorlevel 2 goto usa
".venv\Scripts\python.exe" -u award_recovery\recover.py
 goto done
:usa
".venv\Scripts\python.exe" -u award_recovery\recover.py --live --live-limit 10
 goto done
:sam
".venv\Scripts\python.exe" -u award_recovery\recover.py --sam --sam-limit 5
:done
if errorlevel 1 (echo Recovery did not finish. Previous dashboard files are untouched.) else (echo Reports saved under data\award_recovery.)
pause
