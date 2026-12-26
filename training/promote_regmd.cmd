@echo off
rem Ticket 106: puts the new Reg M-D models (models_md2) into use for the bot, the
rem advice and the reviews. About two minutes. The old models are kept in
rem reports\regmd_before_promotion; rollback_regmd.cmd brings them back.
rem Reg M-A, M-B and M-C are not touched. No game is played.
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
echo This puts the new Reg M-D models into use for the bot, the advice and the reviews.
echo The old ones are kept, and rollback_regmd.cmd brings them back.
echo.
choice /M "Go on"
if errorlevel 2 exit /b 1
echo.
%PY% -m wpa.promote_regmd promote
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
