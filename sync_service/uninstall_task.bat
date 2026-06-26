@echo off
:: Uninstall the TallyAutoSync scheduled task
setlocal
set TASK_NAME=TallyAutoSync

schtasks /query /tn "%TASK_NAME%" >nul 2>&1
if errorlevel 1 (
    echo Task "%TASK_NAME%" does not exist. Nothing to remove.
    pause
    exit /b 0
)

schtasks /delete /tn "%TASK_NAME%" /f
if errorlevel 1 (
    echo FAILED to remove task. Try running as Administrator.
    pause
    exit /b 1
)
echo Task "%TASK_NAME%" removed successfully.
pause
endlocal
