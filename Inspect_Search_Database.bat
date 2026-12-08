@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 echo Dashboard Python not found. Extract both diagnostic files into C:\bid-dashboard.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -u "%~dp0inspect_search_database.py" "%CD%"
if errorlevel 1 (
 echo Diagnostic failed. Share the error output.
 pause
 exit /b 1
)
echo Report: %CD%\Search_Database_Diagnostic.txt
pause
