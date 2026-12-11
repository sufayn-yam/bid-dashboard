@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Undo tidy bid-dashboard folder
rem ---------------------------------------------------------------------------
rem undo_tidy_folder.bat - puts back everything tidy_folder.bat moved,
rem using _archive\moved_files_log.txt. Never overwrites a file that is
rem already back in its old place. Close both dashboards first.
rem ---------------------------------------------------------------------------
cd /d "%~dp0"
set "ROOT=%~dp0"
set "LOG=%ROOT%_archive\moved_files_log.txt"

if not exist "%LOG%" goto :nolog
echo This puts every file listed in _archive\moved_files_log.txt back where it was.
choice /c YN /m "Put them back now"
if errorlevel 2 goto :cancel

set /a BACK=0
for /f "usebackq tokens=1-3 delims=|" %%a in ("%LOG%") do if "%%a"=="MOVED" call :back "%%b" "%%c"

set "STAMP=%date:/=-%_%time::=-%"
set "STAMP=%STAMP: =0%"
set "STAMP=%STAMP:,=-%"
set "STAMP=%STAMP:.=-%"
if not exist "%ROOT%_archive\undone_logs" mkdir "%ROOT%_archive\undone_logs"
move "%LOG%" "%ROOT%_archive\undone_logs\moved_files_log_undone_%STAMP%.txt" >nul 2>&1
echo.
echo Done. %BACK% item(s) put back. The old list is in _archive\undone_logs\
pause
exit /b 0

:back
set "ORIG=%~1"
set "NOW=%~2"
if not exist "%ROOT%%NOW%" goto :back_missing
if exist "%ROOT%%ORIG%" goto :back_exists
for %%P in ("%ROOT%%ORIG%") do if not exist "%%~dpP" mkdir "%%~dpP"
move "%ROOT%%NOW%" "%ROOT%%ORIG%" >nul 2>&1
if errorlevel 1 goto :back_failed
set /a BACK+=1
echo   back   %ORIG%
goto :eof
:back_missing
echo   [skip] %NOW% is not in the archive any more
goto :eof
:back_exists
echo   [skip] %ORIG% already exists, the archived copy stays in %NOW%
goto :eof
:back_failed
echo   COULD NOT MOVE BACK %ORIG% - is a dashboard or the file still open?
goto :eof

:nolog
echo No _archive\moved_files_log.txt found, so there is nothing to undo.
pause
exit /b 0

:cancel
echo Cancelled. Nothing was moved.
pause
exit /b 0
