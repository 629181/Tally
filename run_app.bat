@echo off
cd /d "%~dp0"
set "PYEXE=d:\My programmes\.venv\Scripts\python.exe"

echo Using Python: "%PYEXE%"
"%PYEXE%" -c "import PyQt5, requests" >nul 2>&1
if errorlevel 1 (
    echo Installing required packages...
    "%PYEXE%" -m pip install -r requirements.txt
)

"%PYEXE%" main.py
pause
