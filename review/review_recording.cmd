@echo off
rem Double-click this to review a recording of your own. The page opens in your browser.
setlocal
cd /d "%~dp0.."
python --version >nul 2>&1
if errorlevel 1 (
  echo Python was not found on this computer. Tell Claude.
  pause
  exit /b 1
)
python -c "import PIL" >nul 2>&1
if errorlevel 1 (
  echo Getting Pillow, which reads pictures. Only needed once.
  python -m pip install "Pillow>=10"
)
python -m wpa.recording_page
if errorlevel 1 (echo. & echo NOT FINISHED. Copy the lines above and send them to Claude.)
pause
