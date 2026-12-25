@echo off
rem Drag a saved replay onto this file: how much of it comes back from its messages.
setlocal
cd /d "%~dp0.."
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
set "GAME=%~1"
if "%GAME%"=="" set /p "GAME=The saved replay (drag the file here, then press Enter): "
set "GAME=%GAME:"=%"
echo.
echo Clean text:
%PY% -m wpa.timeline_check "%GAME%"
echo.
echo With 3 of 100 letters misread and 1 of 10 messages missed:
%PY% -m wpa.timeline_check "%GAME%" --wrong 0.03 --lost 0.1
echo.
pause
