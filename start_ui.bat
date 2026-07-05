@echo off
title Kite1 Web Dashboard
cd /d "%~dp0"

echo.
echo  ╔══════════════════════════════════════════╗
echo  ║      Kite1  Web  Dashboard               ║
echo  ╚══════════════════════════════════════════╝
echo.

REM Activate virtual environment
call "%~dp0.venv\Scripts\activate.bat"

REM Install Flask if not already present
python -c "import flask" 2>nul
if errorlevel 1 (
    echo  Installing Flask...
    pip install flask flask-cors -q
)

echo  Starting server at http://localhost:5050
echo  Press Ctrl+C to stop.
echo.

REM Open browser after a short delay (1 second)
start "" /b cmd /c "timeout /t 1 /nobreak >nul && start http://localhost:5050"

python "%~dp0server.py"
