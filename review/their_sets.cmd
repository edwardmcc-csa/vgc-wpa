@echo off
rem Drag a saved replay onto this file: what their Pokemon probably carried.
rem It needs the book first (docs\SET-INFERENCE.md).
setlocal
cd /d "%~dp0.."
set "GAME=%~1"
if "%GAME%"=="" set /p "GAME=The saved replay (drag the file here, then press Enter): "
set "GAME=%GAME:"=%"
set /p "PLAYER=Your Showdown name in that game: "
set /p "TURN=The turn to look at: "
set "TEAM="
if exist my_team.txt set "TEAM=--team my_team.txt"
echo.
.venv\Scripts\python -m wpa.set_inference show "%GAME%" --player "%PLAYER%" --turn %TURN% %TEAM%
echo.
pause
