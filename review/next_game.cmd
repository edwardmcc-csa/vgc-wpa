@echo off
rem Drag the finished games of a best-of-three onto this file (one or two replays).
rem It needs the model first (docs\SET-ADAPT.md).
setlocal
cd /d "%~dp0.."
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
set "GAMES=%*"
if "%~1"=="" set /p "GAMES=The saved replay (drag the file here, then press Enter): "
set /p "PLAYER=Your Showdown name in that set: "
echo.
%PY% -m wpa.set_adapt next %GAMES% --player "%PLAYER%"
echo.
pause
