@echo off
rem Adds up the games filed with add_to_my_mistakes.cmd.
setlocal
cd /d "%~dp0.."
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
%PY% -m wpa.mistakes report
echo.
pause
