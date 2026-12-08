@echo off
rem Finds awards for bids that are still "Award Status Unknown" / "Not Awarded Yet".
rem Usage: double-click, or  find_awards.bat "D:\search\search.db"
cd /d "%~dp0"
set "DB=%~1"
if "%DB%"=="" set /p "DB=Full path of your search database (.db file), or press Enter to skip: "
if "%DB%"=="" (
  python prep\resolve_unknowns.py
) else (
  python prep\resolve_unknowns.py --db "%DB%"
)
echo.
echo Done. Open the dashboard: the new results are picked up automatically.
pause
