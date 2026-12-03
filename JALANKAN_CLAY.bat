@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" (
  echo [CLAY] Folder .venv tidak ditemukan. Buat dulu:
  echo        python -m venv .venv
  echo        .venv\Scripts\activate
  echo        pip install -r requirements.txt
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
python src\web.py
pause
