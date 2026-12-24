@echo off
REM RPV Bill Capture. Double-click and pick a number.
cd /d "%~dp0"
set PYTHON=venv\Scripts\python.exe
set PYTHONUTF8=1

if not exist "%PYTHON%" (
    echo.
    echo   Not installed yet. Open the "install" folder and double-click CHECK-MY-WINDOWS.bat
    echo.
    pause
    exit /b 1
)

:menu
cls
echo ========================================================
echo                 RPV BILL CAPTURE
echo ========================================================
echo.
echo   1. Start capturing bills
echo   2. Calibrate (first time, or when RPV's zoom or
echo      window has changed)
echo   3. Test reading the bill that RPV shows now
echo   4. Practice (nothing is sent to Kaarya)
echo   5. Kaarya's address
echo   6. Check everything
echo   7. Exit
echo.
set "choice="
set /p choice="Enter a number (1-7): "

if "%choice%"=="1" ( "%PYTHON%" -m rpv_app & pause & goto menu )
if "%choice%"=="2" ( "%PYTHON%" -m rpv_app --calibrate & pause & goto menu )
if "%choice%"=="3" ( "%PYTHON%" -m rpv_app --test & pause & goto menu )
if "%choice%"=="4" ( "%PYTHON%" -m rpv_app --practice & pause & goto menu )
if "%choice%"=="5" ( "%PYTHON%" -m rpv_app --setup & pause & goto menu )
if "%choice%"=="6" ( "%PYTHON%" -m rpv_app --doctor & pause & goto menu )
if "%choice%"=="7" exit /b 0
goto menu
