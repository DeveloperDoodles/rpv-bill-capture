@echo off
REM Called by the INSTALL.bat of each Windows folder, which sets the variables. Not to be started by itself.
REM Options: /quiet = no questions and no pauses (for tests).
setlocal enabledelayedexpansion
if not defined PY_FILE (
    echo Open START-HERE.html in the install folder instead.
    pause
    exit /b 1
)
set "QUIET="
if "%~1"=="/quiet" set "QUIET=1"
set "OSDIR=%CD%"
for %%d in ("%OSDIR%\..\..") do set "APP=%%~fd"
echo ==========================================================
echo   RPV Bill Capture - installation
echo ==========================================================
echo.
if not exist "%APP%\rpv_app\__main__.py" (
    echo [ERROR] The program files are missing. Unpack the WHOLE zip first:
    echo         right-click it, Extract All, and start from the unpacked folder.
    goto failed
)

REM ---- 1. The right folder for this Windows? ------------------------------------------------
call "%~dp0windows.bat"
echo   This PC: %WIN_NAME%, Service Pack %WIN_SP%, %WIN_BITS%-bit
if /i not "%WIN_FOLDER%"=="%NEED_FOLDER%" (
    echo.
    echo [ERROR] This folder is for another Windows. Use: install\%WIN_FOLDER%
    goto failed
)

REM ---- 2. Python ----------------------------------------------------------------------------
echo.
echo [1 of 5] Python %PY_TAG%
call :find_python
if defined PY (
    echo   [OK] already installed: !PY!
    goto have_python
)
call :find_file "%PY_FILE%" "%PY_URL%" "%PY_SHA%"
if not defined FOUND goto missing
if defined KB_FILE (
    call :find_file "%KB_FILE%" "" ""
    if defined FOUND (
        echo   Installing the Windows update first. This can take some minutes...
        wusa.exe "!FOUND!" /quiet /norestart
        set "KBRC=!errorlevel!"
        if "!KBRC!"=="0" echo   [OK] Windows update installed.
        if "!KBRC!"=="3010" echo   [OK] Windows update installed. Restart the PC if Python doesn't install.
        if "!KBRC!"=="2359302" echo   [OK] Windows update was already there.
    )
    call :find_file "%PY_FILE%" "%PY_URL%" "%PY_SHA%"
)
echo   Installing Python...
"!FOUND!" /passive InstallAllUsers=0 PrependPath=1 Include_test=0 Include_doc=0
set "RC=!errorlevel!"
call :find_python
if not defined PY (
    echo [ERROR] Python did not install ^(code !RC!^).
    if defined KB_FILE echo         On Windows 7: install the update KB3063858 from this page, restart the PC, and run this again.
    echo         It still doesn't work? Use Way 1 ^(in the browser^): nothing to install.
    goto failed
)
echo   [OK] Python installed.
:have_python

REM ---- 3. Tesseract -------------------------------------------------------------------------
echo.
echo [2 of 5] Tesseract
call :find_tesseract
if defined TESS (
    echo   [OK] already installed: !TESS!
    goto have_tesseract
)
call :find_file "%TESS_FILE%" "%TESS_URL%" "%TESS_SHA%"
if not defined FOUND goto missing
echo   Installing Tesseract. Press Yes if Windows asks...
"!FOUND!" /S
call :find_tesseract
if not defined TESS (
    echo [ERROR] Tesseract did not install. Double-click this file yourself and keep the suggested folder:
    echo         !FOUND!
    echo         Then run INSTALL.bat again.
    goto failed
)
echo   [OK] Tesseract installed.
:have_tesseract
"!TESS!" --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Tesseract is installed but doesn't start on this PC.
    echo         Use Way 1 ^(in the browser^): nothing to install.
    goto failed
)

REM ---- 4. The program -----------------------------------------------------------------------
echo.
echo [3 of 5] The program's own parts
cd /d "%APP%"
if exist venv\Scripts\python.exe (
    venv\Scripts\python.exe -c "import sys" >nul 2>&1
    if errorlevel 1 rmdir /s /q venv
)
if not exist venv\Scripts\python.exe "!PY!" -m venv venv
if not exist venv\Scripts\python.exe (
    echo [ERROR] Could not prepare the program folder. Is it still inside the zip? Unpack it first.
    goto failed
)
REM The packages are in the wheels folder: no internet needed. The internet is only the second try.
venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check --no-index --find-links wheels -r requirements.txt >nul 2>&1
if errorlevel 1 venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
    echo [ERROR] The program's parts did not install.
    goto failed
)
echo   [OK]

echo.
echo [4 of 5] Kaarya's address
if not defined QUIET venv\Scripts\python.exe -m rpv_app --setup
if defined QUIET echo   skipped

echo.
echo [5 of 5] Desktop shortcut
for /f "tokens=2,*" %%a in ('reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders" /v Desktop 2^>nul ^| find "Desktop"') do set "DESK=%%b"
if not defined DESK set "DESK=%USERPROFILE%\Desktop"
if exist "!DESK!\" (
    > "!DESK!\RPV Bill Capture.bat" echo @call "%APP%\run.bat"
    echo   [OK] "RPV Bill Capture" is on the Desktop.
) else (
    echo   Not possible here. Start the program with run.bat in %APP%
)
echo.
echo ==========================================================
echo   FINISHED. Open a bill in RPV, start "RPV Bill Capture"
echo   from the Desktop and choose 2 (Calibrate) first.
echo ==========================================================
if not defined QUIET pause
exit /b 0

:missing
echo.
echo [ERROR] Not downloaded yet: %WANTED%
echo         Click its button on the page that opens now, wait until the download is finished,
echo         and run INSTALL.bat again.
if not defined QUIET start "" "%OSDIR%\START-HERE.html"
:failed
echo.
if not defined QUIET pause
exit /b 1

REM ---- helpers --------------------------------------------------------------------------------
:find_python
REM The Python that fits the packages in the wheels folder. Sets PY.
set "PY="
set "PYDIR=Python%PY_TAG:.=%"
for %%p in ("%LOCALAPPDATA%\Programs\Python\%PYDIR%\python.exe" "%LOCALAPPDATA%\Programs\Python\%PYDIR%-32\python.exe" "%ProgramFiles%\%PYDIR%\python.exe" "%ProgramFiles(x86)%\%PYDIR%-32\python.exe" "C:\%PYDIR%\python.exe") do (
    if not defined PY if exist "%%~p" (
        "%%~p" -c "import sys, tkinter; sys.exit(0 if '%%d.%%d' %% sys.version_info[:2] == '%PY_TAG%' else 1)" >nul 2>&1
        if not errorlevel 1 set "PY=%%~p"
    )
)
if not defined PY for /f "delims=" %%p in ('py -%PY_TAG% -c "import sys, tkinter; print(sys.executable)" 2^>nul') do set "PY=%%p"
exit /b 0

:find_tesseract
set "TESS="
for %%p in ("%ProgramFiles%\Tesseract-OCR\tesseract.exe" "%ProgramFiles(x86)%\Tesseract-OCR\tesseract.exe" "%ProgramW6432%\Tesseract-OCR\tesseract.exe" "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe") do (
    if not defined TESS if exist "%%~p" set "TESS=%%~p"
)
exit /b 0

:find_file
REM %1 = file name, %2 = address, %3 = SHA-256. Looks beside this file, in Downloads and on the Desktop. Sets FOUND.
set "FOUND="
set "WANTED=%~1"
for %%d in ("%OSDIR%" "%OSDIR%\downloads" "%USERPROFILE%\Downloads" "%USERPROFILE%\Desktop") do (
    if not defined FOUND if exist "%%~d\%~1" set "FOUND=%%~d\%~1"
)
if not defined FOUND if defined AUTO_DOWNLOAD if not "%~2"=="" (
    where curl.exe >nul 2>&1
    if not errorlevel 1 (
        echo   Downloading %~1 ...
        if not exist "%OSDIR%\downloads" mkdir "%OSDIR%\downloads"
        curl.exe -fL --retry 3 --progress-bar -o "%OSDIR%\downloads\%~1.part" "%~2"
        if not errorlevel 1 (
            move /y "%OSDIR%\downloads\%~1.part" "%OSDIR%\downloads\%~1" >nul
            set "FOUND=%OSDIR%\downloads\%~1"
        )
    )
)
if not defined FOUND exit /b 0
if "%~3"=="" exit /b 0
REM A damaged download is a common reason for failing installations, so compare its fingerprint.
certutil -hashfile "!FOUND!" SHA256 2>nul > "%TEMP%\rpv_hash.txt"
set "HASH="
for /f "usebackq skip=1 delims=" %%h in ("%TEMP%\rpv_hash.txt") do if not defined HASH set "HASH=%%h"
if defined HASH set "HASH=!HASH: =!"
del "%TEMP%\rpv_hash.txt" >nul 2>&1
if not defined HASH exit /b 0
if /i "!HASH!"=="%~3" exit /b 0
if not "!HASH:~63,1!"=="" (
    echo   [WARNING] !FOUND! is damaged. Delete it and download it again.
    set "FOUND="
)
exit /b 0
