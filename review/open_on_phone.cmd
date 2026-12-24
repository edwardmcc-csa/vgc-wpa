@echo off
rem Shows an address to open on a phone that is on the same Wi-Fi.
setlocal
cd /d "%~dp0.."
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
%PY% -m wpa.review_page --phone
pause
