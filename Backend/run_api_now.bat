@echo off
setlocal
set SCRIPT_DIR=%~dp0
if not exist "%SCRIPT_DIR%.env" (
    echo ERROR: .env not found in %SCRIPT_DIR%
    echo Copy .env.example to .env and fill database credentials first.
    pause
    exit /b 1
)

where node >nul 2>&1
if errorlevel 1 (
    echo ERROR: node.exe not found on PATH.
    pause
    exit /b 1
)

pushd "%SCRIPT_DIR%"
node index.js
popd
endlocal
