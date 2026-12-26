@echo off
setlocal
cd /d "%~dp0.."
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
echo Only continue with explicit PO approval and all jobs stopped.
choice /M "Proceed with Reg M-D rollback"
if errorlevel 2 exit /b 1
%PY% -m wpa.promote_regmd rollback --po-approved
pause
