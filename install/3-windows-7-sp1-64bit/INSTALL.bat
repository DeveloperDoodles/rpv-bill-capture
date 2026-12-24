@echo off
REM Installs RPV Bill Capture on this PC. Double-click it once the downloads are finished.
setlocal
cd /d "%~dp0"
set "NEED_FOLDER=3-windows-7-sp1-64bit"
set "PY_FILE=python-3.8.10-amd64.exe"
set "PY_URL=https://www.python.org/ftp/python/3.8.10/python-3.8.10-amd64.exe"
set "PY_SHA=7628244cb53408b50639d2c1287c659f4e29d3dfdb9084b11aed5870c0c6a48a"
set "PY_TAG=3.8"
set "TESS_FILE=tesseract-ocr-w64-setup-5.4.0.20240606.exe"
set "TESS_URL=https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe"
set "TESS_SHA=c885fff6998e0608ba4bb8ab51436e1c6775c2bafc2559a19b423e18678b60c9"
set "KB_FILE=Windows6.1-KB3063858-x64.msu"
set "AUTO_DOWNLOAD="
call "..\_shared\install.bat" %*
exit /b %errorlevel%
