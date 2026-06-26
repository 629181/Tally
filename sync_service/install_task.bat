@echo off
:: ============================================================================
::  install_task.bat  —  Install Tally Auto-Sync as a Windows Scheduled Task
::
::  Run this script as Administrator (right-click → Run as administrator).
::  It registers a task that runs tally_sync.py --once every 5 minutes so
::  TallyPrime data is pushed to the central backend automatically.
::
::  To change the interval, edit /MO below (value is in minutes).
::  To uninstall, run uninstall_task.bat.
:: ============================================================================
setlocal EnableDelayedExpansion

set TASK_NAME=TallyAutoSync
set SCRIPT_DIR=%~dp0
set SCRIPT_PATH=%SCRIPT_DIR%tally_sync.py

:: --------------------------------------------------------------------------
:: Locate Python — try py launcher first, then plain python
:: --------------------------------------------------------------------------
set PYTHON_EXE=
where py >nul 2>&1 && set PYTHON_EXE=py
if "%PYTHON_EXE%"=="" (
    where python >nul 2>&1 && set PYTHON_EXE=python
)
if "%PYTHON_EXE%"=="" (
    echo ERROR: Python not found on PATH.
    echo        Install Python 3.8+ and make sure it is on your PATH, then retry.
    pause
    exit /b 1
)

:: --------------------------------------------------------------------------
:: Confirm sync_config.json exists
:: --------------------------------------------------------------------------
if not exist "%SCRIPT_DIR%sync_config.json" (
    echo ERROR: sync_config.json not found in %SCRIPT_DIR%
    echo        Copy sync_config.example.json to sync_config.json, fill in your
    echo        backend_url and company names, then run this script again.
    pause
    exit /b 1
)

:: --------------------------------------------------------------------------
:: Remove any existing task of the same name
:: --------------------------------------------------------------------------
schtasks /query /tn "%TASK_NAME%" >nul 2>&1
if !errorlevel! equ 0 (
    echo Removing existing task "%TASK_NAME%"...
    schtasks /delete /tn "%TASK_NAME%" /f >nul
)

:: --------------------------------------------------------------------------
:: Create the scheduled task
::  /SC MINUTE /MO 5   — run every 5 minutes
::  /RL HIGHEST        — run with highest privileges so network shares work
::  /RU SYSTEM         — run as SYSTEM account (no login required)
::  /F                 — force create even if task already exists
:: --------------------------------------------------------------------------
echo Installing scheduled task "%TASK_NAME%"...
schtasks /create ^
    /tn "%TASK_NAME%" ^
    /tr "\"%PYTHON_EXE%\" \"%SCRIPT_PATH%\" --once" ^
    /sc MINUTE ^
    /mo 5 ^
    /rl HIGHEST ^
    /ru SYSTEM ^
    /f

if !errorlevel! neq 0 (
    echo.
    echo FAILED to create the scheduled task.
    echo Make sure you are running this script as Administrator.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  SUCCESS — TallyAutoSync scheduled task installed.
echo ============================================================
echo  Schedule  : every 5 minutes
echo  Script    : %SCRIPT_PATH%
echo  Config    : %SCRIPT_DIR%sync_config.json
echo  Log file  : see log_file setting in sync_config.json
echo.
echo  Useful commands:
echo    Run now  : schtasks /run /tn "%TASK_NAME%"
echo    View log : type "%SCRIPT_DIR%tally_sync.log"
echo    Remove   : run uninstall_task.bat
echo ============================================================
pause
endlocal
