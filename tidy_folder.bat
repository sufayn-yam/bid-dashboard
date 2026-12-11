@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Tidy bid-dashboard folder
rem ---------------------------------------------------------------------------
rem tidy_folder.bat - moves leftover files into C:\bid-dashboard\_archive\
rem   * keeps the original sub-folders inside _archive (e.g. _archive\amafhh\amafhh.rar)
rem   * MOVES only, never deletes. Every move is written to _archive\moved_files_log.txt
rem   * undo_tidy_folder.bat puts everything back
rem   * shows the list first and asks before moving anything
rem Close both dashboards before running it.
rem ---------------------------------------------------------------------------
cd /d "%~dp0"
set "ROOT=%~dp0"
set "ARCH=%ROOT%_archive"
set "LOG=%ARCH%\moved_files_log.txt"

if not exist "%ROOT%app.py" goto :wrongfolder
if not exist "%ROOT%amafhh\app.py" goto :wrongfolder

echo.
echo These files and folders will be moved into _archive\ :
echo.
set "MODE=preview"
set /a COUNT=0
call :plan
echo.
if %COUNT%==0 goto :nothing
echo %COUNT% item(s) listed above. Nothing has been moved yet.
choice /c YN /m "Move them now"
if errorlevel 2 goto :cancel

set "MODE=move"
set /a COUNT=0
if not exist "%ARCH%" mkdir "%ARCH%"
>>"%LOG%" echo # tidy_folder.bat run on %date% %time%  (format: MOVED^|original place^|new place)
call :plan
>>"%LOG%" echo # done: %COUNT% item(s) moved
echo.
echo Done. %COUNT% item(s) moved. List saved in _archive\moved_files_log.txt
echo To put everything back, double-click undo_tidy_folder.bat
echo Start the dashboards as usual with start_dashboard.bat
echo.
pause
exit /b 0

rem ===========================================================================
:plan
rem --- main folder (YAM dashboard) ---
call :arch "bid-dashboard.rar"
call :arch "data.py"
call :arch "core\app.py"
call :arch "HOW_TO_INSTALL.md"
call :arch "README_Award_Presentation.txt"
call :arch "sam_search.local.env.txt"
call :arch "Search_Database_Diagnostic.txt"
call :arch "no_data_in_sheet.xlsx"
call :arch "unknown_bids_researched_v1.csv"
call :arch "unknown_bids_researched_v1.xlsx"
call :arch "data\sam_bids_award_status_unknown.csv"
call :arch "removed_pages"

rem Award Presentation leftovers: only if app.py no longer uses that page
set "AP_USED=0"
findstr /i /l /c:"Award_Presentation" "%ROOT%app.py" >nul 2>&1 && set "AP_USED=1"
if "%AP_USED%"=="1" if /i "%MODE%"=="preview" echo   [kept] app.py still shows Award Presentation, so its files stay
if "%AP_USED%"=="0" call :arch "remove_award_presentation.py"
if "%AP_USED%"=="0" for %%F in ("%ROOT%views\*Award_Presentation*.py") do call :arch "views\%%~nxF"

rem The AMAFHH FPDS lookup belongs to AMAFHH: move it next to AMAFHH's other prep scripts
if exist "%ROOT%amafhh\prep\amafhh_unknown_lookup.py" call :arch "amafhh_unknown_lookup.py"
if not exist "%ROOT%amafhh\prep\amafhh_unknown_lookup.py" call :mvto "amafhh_unknown_lookup.py" "amafhh\prep\amafhh_unknown_lookup.py"

rem --- amafhh folder (AMAFHH dashboard) ---
call :arch "amafhh\amafhh.rar"
call :arch "amafhh\amafhh_unknown_bids_resolved_2026-12-08.csv"
call :arch "amafhh\amafhh_unknown_bids_resolved_2026-12-08.xlsx"
call :arch "amafhh\HOW_TO_INSTALL.md"
call :arch "amafhh\install_award_presentation.bat"
call :arch "amafhh\install_award_presentation.py"
call :arch "amafhh\install_submitted_quality.bat"
call :arch "amafhh\install_submitted_quality.py"
call :arch "amafhh\README_Submitted_Bid_Quality.txt"
call :arch "amafhh\UPDATE_v2.8.md"
call :arch "amafhh\prep\build_usaspending_backup.py"
call :arch "amafhh\removed_pages"

set "AP_USED=0"
findstr /i /l /c:"Award_Presentation" "%ROOT%amafhh\app.py" >nul 2>&1 && set "AP_USED=1"
if "%AP_USED%"=="1" if /i "%MODE%"=="preview" echo   [kept] amafhh\app.py still shows Award Presentation, so its files stay
if "%AP_USED%"=="0" call :arch "amafhh\remove_award_presentation.py"
if "%AP_USED%"=="0" for %%F in ("%ROOT%amafhh\views\*Award_Presentation*.py") do call :arch "amafhh\views\%%~nxF"

rem presentation_master.py was only for the removed Award Presentation page.
rem Move it (and its test) only if no page or core module imports it.
set "PM_USED=0"
findstr /m /i /l /c:"presentation_master" "%ROOT%amafhh\app.py" "%ROOT%amafhh\views\*.py" "%ROOT%amafhh\core\*.py" >nul 2>&1 && set "PM_USED=1"
if "%PM_USED%"=="1" if /i "%MODE%"=="preview" echo   [kept] amafhh\core\presentation_master.py is still imported by a page
if "%PM_USED%"=="0" call :arch "amafhh\core\presentation_master.py"
if "%PM_USED%"=="0" call :arch "amafhh\tests\test_presentation_master.py"

rem --- old update notes in the side tools ---
call :arch "competitor_intelligence\UPDATE_v1.1.txt"
call :arch "competitor_intelligence\UPDATE_v1.2.txt"
call :arch "competitor_intelligence\UPDATE_v1.3.txt"
call :arch "search_engine\V161_UPDATE.md"

rem --- any *.bak backup anywhere (not inside .venv or _archive) ---
for /f "delims=" %%F in ('dir /s /b /a-d "%ROOT%*.bak" 2^>nul ^| findstr /v /i /l /c:"venv" /c:"_archive"') do call :archabs "%%F"

rem --- Python cache folders (__pycache__), rebuilt automatically next run ---
for /f "delims=" %%D in ('dir /s /b /ad "%ROOT%__pycache*" 2^>nul ^| findstr /v /i /l /c:"venv" /c:"_archive"') do call :archabs "%%D"
goto :eof

rem ===========================================================================
:archabs
rem full path -> path relative to the main folder
set "ABS=%~1"
call set "REL=%%ABS:%ROOT%=%%"
call :arch "%REL%"
goto :eof

:arch
call :mvto "%~1" "_archive\%~1"
goto :eof

:mvto
set "SRC=%~1"
set "DST=%~2"
if not exist "%ROOT%%SRC%" goto :eof
if exist "%ROOT%%DST%" goto :mvto_exists
set /a COUNT+=1
if /i "%MODE%"=="preview" goto :mvto_preview
for %%P in ("%ROOT%%DST%") do if not exist "%%~dpP" mkdir "%%~dpP"
move "%ROOT%%SRC%" "%ROOT%%DST%" >nul 2>&1
if errorlevel 1 goto :mvto_failed
>>"%LOG%" echo MOVED^|%SRC%^|%DST%
echo   moved  %SRC%
goto :eof
:mvto_preview
echo   %SRC%   -^>   %DST%
goto :eof
:mvto_exists
if /i "%MODE%"=="preview" echo   [skip] %DST% already exists, %SRC% stays where it is
goto :eof
:mvto_failed
set /a COUNT-=1
>>"%LOG%" echo FAILED^|%SRC%^|%DST%
echo   COULD NOT MOVE %SRC% - is a dashboard or the file still open?
goto :eof

rem ===========================================================================
:wrongfolder
echo This file must sit in the main dashboard folder, C:\bid-dashboard,
echo next to app.py and the amafhh folder. Nothing was moved.
pause
exit /b 1

:nothing
echo Nothing to move, the folder is already tidy.
pause
exit /b 0

:cancel
echo Cancelled. Nothing was moved.
pause
exit /b 0
