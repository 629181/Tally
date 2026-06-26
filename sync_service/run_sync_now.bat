@echo off
:: Run one sync cycle right now (for testing / manual trigger).
:: No installation required — just double-click or call from a terminal.
setlocal

set SCRIPT_DIR=%~dp0

set PYTHON_EXE=
where py >nul 2>&1 && set PYTHON_EXE=py
if "%PYTHON_EXE%"=="" (
    where python >nul 2>&1 && set PYTHON_EXE=python
)
if "%PYTHON_EXE%"=="" (
    echo ERROR: Python not found on PATH.
    pause
    exit /b 1
)

if not exist "%SCRIPT_DIR%sync_config.json" (
    echo ERROR: sync_config.json not found. Copy sync_config.example.json and fill it in.
    pause
    exit /b 1
)

echo Running Tally sync now...
"%PYTHON_EXE%" "%SCRIPT_DIR%tally_sync.py" --once
echo.
echo Done. Check tally_sync.log for details.
pause
endlocal
