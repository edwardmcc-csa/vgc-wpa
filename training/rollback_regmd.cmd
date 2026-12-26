@echo off
rem Ticket 106: brings the Reg M-D models back that were in use before
rem promote_regmd.cmd. About a minute. The new ones stay in models_md2.
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
echo This brings the old Reg M-D models back for the bot, the advice and the reviews.
echo.
choice /M "Go on"
if errorlevel 2 exit /b 1
echo.
%PY% -m wpa.promote_regmd rollback
if errorlevel 1 goto stopped
echo.
echo === DONE. You can close this window.
pause
exit /b 0
:stopped
echo.
echo === STOPPED. Read the lines above, or send Claude a picture of this window.
pause
exit /b 1
