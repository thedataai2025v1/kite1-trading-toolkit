@echo off
REM Generate a fresh Kite access token (run this every morning)
call "%~dp0.venv\Scripts\activate.bat"
python "%~dp0generate_token.py"
pause
