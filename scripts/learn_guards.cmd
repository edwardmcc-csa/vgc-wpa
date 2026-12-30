@echo off
cd /d "%~dp0.."
echo Issue 94: learning from training games when foes guard, then checking on others.
echo About ten minutes. No game is played.
python -m wpa.guards build-check %*
set RESULT=%ERRORLEVEL%
echo.
if not "%RESULT%"=="0" echo The check did not pass, or a file is missing. Keep the switch off.
if "%RESULT%"=="0" echo The check passed. The result is in reports\guards_check.txt.
pause
exit /b %RESULT%
