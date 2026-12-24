@echo off
rem Records a practice game from your capture card: the messages of the game, while you
rem play it. Not for official events. Close this window when you are done.
setlocal
cd /d "%~dp0.."
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
%PY% -m wpa.live_capture
if errorlevel 1 (echo. & echo It did not start. Copy the lines above and send them to Claude. & pause)
