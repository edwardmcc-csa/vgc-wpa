@echo off
rem Opens the capture check with a clock for your phone: how late does the phone
rem arrive on this PC, by cable or by AirPlay? Close this window when you are done.
setlocal
cd /d "%~dp0.."
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
%PY% -m wpa.capture_page --phone
if errorlevel 1 (echo. & echo It did not start. Copy the lines above and send them to Claude. & pause)
