@echo off
cd /d "%~dp0.."
echo VGC-98: building from training games and measuring validation only.
python -m wpa.hidden_usage build-check %*
set RESULT=%ERRORLEVEL%
echo.
if not "%RESULT%"=="0" echo Validation did not pass or an input is missing. Keep the switch off.
if "%RESULT%"=="0" echo Validation thresholds passed. Review the report before considering a twin run.
pause
exit /b %RESULT%
