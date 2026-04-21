@echo off
setlocal

REM ==========================================================
REM  SyncFile - Windows exe build script
REM  Requires: Python 3.10+ on PATH
REM ==========================================================

set VENV=.venv

if not exist %VENV% (
    echo [build] Creating virtual environment...
    python -m venv %VENV% || goto :error
)

call %VENV%\Scripts\activate.bat || goto :error

echo [build] Upgrading pip...
python -m pip install --upgrade pip >nul

echo [build] Installing requirements...
pip install -r requirements.txt || goto :error

echo [build] Running PyInstaller...
pyinstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --windowed ^
    --name SyncFile ^
    run.py || goto :error

echo.
echo [build] Done. Output: dist\SyncFile.exe
exit /b 0

:error
echo [build] FAILED.
exit /b 1
