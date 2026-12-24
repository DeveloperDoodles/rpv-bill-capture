@echo off
REM Installs RPV Bill Capture on this PC. Double-click it once the downloads are finished.
setlocal
cd /d "%~dp0"
set "NEED_FOLDER=2-windows-7-sp1-32bit"
set "PY_FILE=python-3.8.10.exe"
set "PY_URL=https://www.python.org/ftp/python/3.8.10/python-3.8.10.exe"
set "PY_SHA=ad07633a1f0cd795f3bf9da33729f662281df196b4567fa795829f3bb38a30ac"
set "PY_TAG=3.8"
set "TESS_FILE=tesseract-ocr-w32-setup-v5.3.0.20221214.exe"
set "TESS_URL=https://digi.bib.uni-mannheim.de/tesseract/tesseract-ocr-w32-setup-v5.3.0.20221214.exe"
set "TESS_SHA=7683df36c38b2173a36e581a47f2143d342385b7c791db9b207c825152ad046e"
set "KB_FILE=Windows6.1-KB3063858-x86.msu"
set "AUTO_DOWNLOAD="
call "..\_shared\install.bat" %*
exit /b %errorlevel%
