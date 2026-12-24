@echo off
REM Gets the newest version from GitHub. This PC's own files are kept: Kaarya's address,
REM calibration, logs and bills waiting to be sent.
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
    echo Not installed yet. Open the "install" folder and double-click CHECK-MY-WINDOWS.bat
    pause
    exit /b 1
)
venv\Scripts\python.exe -m rpv_app.update
if not "%~1"=="/quiet" pause
