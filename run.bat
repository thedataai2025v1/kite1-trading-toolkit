@echo off
REM Kite1 runner — activates venv and passes all arguments to main.py
REM Usage:  run.bat --action connect
REM         run.bat --action holdings
REM         run.bat --action positions
REM         run.bat --action portfolio
REM         run.bat --action screener
call "%~dp0.venv\Scripts\activate.bat"
python "%~dp0main.py" %*
pause
