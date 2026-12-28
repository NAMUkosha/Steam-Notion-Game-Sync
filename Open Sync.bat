@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" scripts\launch_web.py
) else (
    py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
    if not errorlevel 1 (
        py -3 scripts\launch_web.py
    ) else (
        python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
        if errorlevel 1 (
            echo Python 3.11 or newer is required. Install it from https://www.python.org/downloads/.
            pause
            exit /b 1
        )
        python scripts\launch_web.py
    )
)
if errorlevel 1 (
    echo Sync could not start. See the message above.
    pause
    exit /b 1
)
