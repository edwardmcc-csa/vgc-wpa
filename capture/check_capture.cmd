@echo off
rem Opens the capture check in your browser: is what your capture card shows good
rem enough to read a practice game from? Close this window when you are done.
setlocal
cd /d "%~dp0.."
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
%PY% -m wpa.capture_page
if errorlevel 1 (echo. & echo It did not start. Copy the lines above and send them to Claude. & pause)
