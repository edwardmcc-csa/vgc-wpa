@echo off
rem Drag a saved replay onto this file, or double-click it and type the file's name.
setlocal
cd /d "%~dp0.."
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
set "GAME=%~1"
if "%GAME%"=="" set /p "GAME=The saved replay (drag the file here, then press Enter): "
set "GAME=%GAME:"=%"
set /p "PLAYER=Your Showdown name in that game: "
echo.
echo This takes about 10 minutes. Leave the window open.
echo.
%PY% -m wpa.review_page "%GAME%" --player "%PLAYER%"
if errorlevel 1 (echo. & echo NOT FINISHED. Copy the lines above and send them to Claude.) else (echo. & echo FINISHED. The page has opened in your browser.)
pause
