@echo off
rem Drag a saved replay with both team sheets onto this file.
setlocal
cd /d "%~dp0.."
set "GAME=%~1"
if "%GAME%"=="" set /p "GAME=The saved replay (drag the file here, then press Enter): "
set "GAME=%GAME:"=%"
set /p "PLAYER=Your Showdown name in that game: "
set /p "TURN=The turn to look at: "
echo.
.venv\Scripts\python -m wpa.win_conditions "%GAME%" --player "%PLAYER%" --turn %TURN%
echo.
pause
