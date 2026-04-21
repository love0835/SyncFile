#!/usr/bin/env bash
# Cross-platform helper for local dev builds (mainly for WSL / mac).
# For Windows users, prefer build.bat.
set -e
VENV=.venv
if [ ! -d "$VENV" ]; then
    python3 -m venv "$VENV"
fi
source "$VENV/bin/activate"
pip install --upgrade pip
pip install -r requirements.txt
pyinstaller --noconfirm --clean --onefile --windowed --name SyncFile run.py
echo "Output: dist/SyncFile"
