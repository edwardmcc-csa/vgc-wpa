@echo off
rem Double-click this to review a recording of your own. The page opens in your browser.
setlocal
cd /d "%~dp0.."
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
%PY% --version >nul 2>&1
if errorlevel 1 (
  echo Python was not found on this computer. Tell Claude.
  pause
  exit /b 1
)
%PY% -c "import PIL" >nul 2>&1
if errorlevel 1 (
  echo Getting Pillow, which reads pictures. Only needed once.
  %PY% -m pip install "Pillow>=10"
)
%PY% -m wpa.recording_page
if errorlevel 1 (echo. & echo NOT FINISHED. Copy the lines above and send them to Claude.)
pause
