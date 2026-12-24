@echo off
REM Sets WIN_NAME, WIN_SP (0, 1 ...), WIN_BITS (32 or 64) and WIN_FOLDER. Uses only what every Windows has.
set "WIN_SP=0"
set "WIN_FOLDER="
set "WIN_BITS=32"
if /i "%PROCESSOR_ARCHITECTURE%"=="AMD64" set "WIN_BITS=64"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "WIN_BITS=64"
if defined PROCESSOR_ARCHITEW6432 set "WIN_BITS=64"
for /f "tokens=2 delims=[]" %%v in ('ver') do set "WIN_VER=%%v"
for /f "tokens=2" %%v in ("%WIN_VER%") do set "WIN_VER=%%v"
for /f "tokens=1,2 delims=." %%a in ("%WIN_VER%") do set "WIN_MM=%%a.%%b"
for /f "tokens=2,*" %%a in ('reg query "HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion" /v ProductName 2^>nul ^| find "ProductName"') do set "WIN_NAME=%%b"
for /f "tokens=2,*" %%a in ('reg query "HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion" /v CSDVersion 2^>nul ^| find "CSDVersion"') do for %%s in (%%b) do set "WIN_SP=%%s"
if not defined WIN_NAME set "WIN_NAME=Windows %WIN_VER%"
if "%WIN_MM%"=="6.1" if "%WIN_SP%"=="0" set "WIN_FOLDER=1-windows-7-without-service-pack"
if "%WIN_MM%"=="6.1" if not "%WIN_SP%"=="0" if "%WIN_BITS%"=="32" set "WIN_FOLDER=2-windows-7-sp1-32bit"
if "%WIN_MM%"=="6.1" if not "%WIN_SP%"=="0" if "%WIN_BITS%"=="64" set "WIN_FOLDER=3-windows-7-sp1-64bit"
if "%WIN_MM%"=="10.0" set "WIN_FOLDER=4-windows-10-and-11"
REM Only for the automatic tests: pretend to be another Windows.
if defined RPV_TEST_FOLDER set "WIN_FOLDER=%RPV_TEST_FOLDER%"
exit /b 0
