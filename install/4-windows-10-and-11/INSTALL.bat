@echo off
REM Installs RPV Bill Capture on this PC. Double-click it once the downloads are finished.
setlocal
cd /d "%~dp0"
set "NEED_FOLDER=4-windows-10-and-11"
set "PY_FILE=python-3.12.10-amd64.exe"
set "PY_URL=https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
set "PY_SHA=67b5635e80ea51072b87941312d00ec8927c4db9ba18938f7ad2d27b328b95fb"
set "PY_TAG=3.12"
set "TESS_FILE=tesseract-ocr-w64-setup-5.4.0.20240606.exe"
set "TESS_URL=https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe"
set "TESS_SHA=c885fff6998e0608ba4bb8ab51436e1c6775c2bafc2559a19b423e18678b60c9"
set "KB_FILE="
set "AUTO_DOWNLOAD=1"
call "..\_shared\install.bat" %*
exit /b %errorlevel%
