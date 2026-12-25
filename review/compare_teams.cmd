@echo off
rem Drag two team pastes onto this file together: the old one and the new one.
rem It needs the opposing teams first (docs\TEAM-CHANGE.md).
setlocal
cd /d "%~dp0.."
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
set "OLD=%~1"
set "NEW=%~2"
if "%OLD%"=="" set /p "OLD=The team as it is (drag the file here, then press Enter): "
if "%NEW%"=="" set /p "NEW=The team with your change (drag the file here, then press Enter): "
set "OLD=%OLD:"=%"
set "NEW=%NEW:"=%"
echo.
echo Old: %OLD%
echo New: %NEW%
echo.
%PY% -m wpa.team_change compare "%OLD%" "%NEW%"
echo.
pause
