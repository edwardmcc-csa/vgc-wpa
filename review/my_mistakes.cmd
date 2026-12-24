@echo off
rem Adds up the games filed with add_to_my_mistakes.cmd.
setlocal
cd /d "%~dp0.."
.venv\Scripts\python -m wpa.mistakes report
echo.
pause
