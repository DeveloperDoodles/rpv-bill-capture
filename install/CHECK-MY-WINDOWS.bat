@echo off
REM Finds out which Windows this is and opens the right installation page.
setlocal enabledelayedexpansion
cd /d "%~dp0"
call "_shared\windows.bat"
echo.
echo   Windows version : %WIN_NAME%
echo   Service Pack    : %WIN_SP%
echo   Type            : %WIN_BITS%-bit
echo.
if not defined WIN_FOLDER (
    echo   This Windows isn't on the list. Open START-HERE.html and choose the nearest one.
    start "" "START-HERE.html"
    if not "%~1"=="/quiet" pause
    exit /b 1
)
echo   Opening: %WIN_FOLDER%
if not "%~1"=="/quiet" start "" "%WIN_FOLDER%\START-HERE.html"
if not "%~1"=="/quiet" pause
exit /b 0
