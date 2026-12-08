@echo off
REM Step 1: rebuilds data\sam_bids.csv and data\sam_records.csv from
REM         data\input\Submitted_Bids.xlsx and data\input\sam\*.csv (SAM.gov downloads)
REM Step 2: matches our bids to USAspending awards from data\input\usaspending\FY2026 and FY2027
REM         and writes data\usa_awards.csv, data\usa_winner_stats.csv and data\bid_results.csv
REM Skip step 1 with:  update_data.bat --usa-only
cd /d "%~dp0"
call .venv\Scripts\activate.bat
if /I not "%1"=="--usa-only" (
    python prep\build_data.py
    if errorlevel 1 goto :end
)
if exist "data\input\usaspending" (
    python prep\build_usaspending.py
) else (
    echo No data\input\usaspending folder: USAspending step skipped.
)
:end
pause
