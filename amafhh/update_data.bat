@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PY%" (echo Shared .venv not found. & pause & exit /b 1)
"%PY%" company_config.py
if errorlevel 1 goto fail
> "..\data\amafhh\build_in_progress.flag" echo Build incomplete
REM Always rebuild company input first. --usa-only is intentionally not supported.
"%PY%" prep\build_data.py
if errorlevel 1 goto fail
if exist "..\data\input\usaspending" (
    "%PY%" prep\build_usaspending.py
    if errorlevel 1 goto fail
) else (
    echo USAspending folder missing. SAM.gov-only data built; previous USAspending results must not be reused.
    for %%F in (bid_results.csv usa_awards.csv usa_winner_stats.csv usa_coverage.csv) do if exist "..\data\amafhh\%%F" del "..\data\amafhh\%%F"
)
del "..\data\amafhh\build_in_progress.flag"
echo AMAFHH build finished.
pause
exit /b 0
:fail
echo AMAFHH build failed. Resolve the error before using the dashboard.
pause
exit /b 1
