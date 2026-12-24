@echo off
rem Shows an address to open on a phone that is on the same Wi-Fi.
setlocal
cd /d "%~dp0.."
.venv\Scripts\python -m wpa.review_page --phone
pause
