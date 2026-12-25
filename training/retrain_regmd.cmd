@echo off
rem Issue 56: the Reg M-D models trained again, on the games of 2 to 17 December,
rem and compared with the present ones on games neither has learnt from.
rem
rem Double-click it. It plays no games and changes none of the present models: the new
rem ones go to models_md2. Safe to stop: click it again and it carries on with the step
rem it was in. What it finds is in reports\retrain_regmd\comparison.txt.
rem
rem   1. the checks before anything is trained                     minutes
rem   2. the new models                                            about an hour or two
rem   3. the comparison                                            about an hour
rem   4. how strongly players pick their better choices, for the   several hours
rem      new models (needed before the bot can play with them)
setlocal
cd /d "%~dp0.."
set PYTHONUNBUFFERED=1
set PYTHONUTF8=1
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
set D=data_md2
set C=%D%\compare
set F=%D%\features
set M=models_md2
set R=reports\retrain_regmd
set L=%R%\log.txt
set S=%R%\steps
set ALL=--groups ABCDEFGHIJ
set BUILD=--groups ABCDEFGHIJ --usage usage_stats --shards 16 --workers 6
if not exist %S% mkdir %S%
if not exist %M%\regmd mkdir %M%\regmd

powershell -NoProfile -Command "if (Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' -and $_.CommandLine -match 'wpa\.' }) { exit 1 }"
if errorlevel 1 goto running
if not exist %D%\done.txt goto nodata
if not exist wpa\mechanics_diff.py goto norules

echo Started %DATE% %TIME%>> %L%
start "Retraining: the log" powershell -NoExit -NoProfile -Command "Get-Content -Path '%L%' -Wait -Tail 40"
start "Keep awake (close it to let the PC sleep)" /min powershell -NoProfile -Command "$k = Add-Type -MemberDefinition '[DllImport(\"kernel32.dll\")] public static extern uint SetThreadExecutionState(uint f);' -Name Awake -Namespace SP5 -PassThru; $null = $k::SetThreadExecutionState(0x80000001); Start-Sleep -Seconds 108000"

call :say "1 of 4: the checks before anything is trained"
call :do tests "%PY% -m pytest -q -p no:cacheprovider tests/test_compare_models.py tests/test_ensemble.py tests/test_own_models.py tests/test_features.py"
if errorlevel 1 goto stop
call :do prepare "%PY% -m wpa.compare_models prepare --data %D% --out %C%"
if errorlevel 1 goto stop

call :say "2 of 4: the new models"
for %%N in (bring policy leads replace strength) do if not exist %M%\%%N.json copy /y models_v4\%%N.json %M%\%%N.json > nul
call :do bring "%PY% -m wpa.bring --logs %D%\logs --splits %D%\splits.json --out %M%\regmd\bring.json"
if errorlevel 1 goto stop
call :do features "%PY% -m wpa.features --from-logs %D%\logs --splits %D%\splits.json --out %F%\train %BUILD% --bring %M%\regmd\bring.json"
if errorlevel 1 goto stop
call :do win "%PY% -m wpa.ensemble train --features %F%\train --models %M%\win --format regmd"
if errorlevel 1 goto stop
call :do winfinish "%PY% -m wpa.ensemble finish --features %F%\train --models %M%\win --formats regmd"
if errorlevel 1 goto stop
call :do policy "%PY% -m wpa.policy --logs %D%\logs --splits %D%\splits.json --bring %M%\regmd\bring.json --formats regmd --games 2000 --val-games 1000 --out %M%\regmd\policy.json"
if errorlevel 1 goto stop
call :do leads "%PY% -m wpa.lead_model --logs %D%\logs --splits %D%\splits.json --out %M%\regmd\leads.json"
if errorlevel 1 goto stop
call :do replace "%PY% -m wpa.replace_model --logs %D%\logs --splits %D%\splits.json --bring %M%\regmd\bring.json --formats regmd --games 2000 --val-games 1000 --out %M%\regmd\replace.json"
if errorlevel 1 goto stop
call :do hiddenfeatures "%PY% -m wpa.features --from-logs %D%\logs --splits %D%\splits.json --out %F%\train_blank %BUILD% --bring %M%\regmd\bring.json --blank"
if errorlevel 1 goto stop
call :do hidden "%PY% -m wpa.evaluate v2-train --format regmd %ALL% --features %F%\train_blank --models %M%\hidden --one-sided"
if errorlevel 1 goto stop

call :say "3 of 4: the comparison"
call :both val_old val models_v4\regmd\bring.json
if errorlevel 1 goto stop
call :both held_old held models_v4\regmd\bring.json
if errorlevel 1 goto stop
call :both held_new held %M%\regmd\bring.json
if errorlevel 1 goto stop
call :do report "%PY% -m wpa.compare_models report --compare %C% --features %F% --new %M% --out %R%"
if errorlevel 1 goto stop
echo.
type %R%\comparison.txt
echo.
echo The comparison is ready: %R%\comparison.txt. The last step goes on; it can be
echo stopped here and clicked again another night.

call :say "4 of 4: how strongly players pick their better choices"
set FIT=%PY% -m wpa.attribution --fit-strength --spread-hits --models %M%\win --bring %M%\bring.json --policy %M%\policy.json --leads %M%\leads.json --replace %M%\replace.json --moves-dir build --workers 6 --logs %D%\logs --splits %D%\splits.json --formats regmd
call :do strength "%FIT% --sets 40 --strength-samples %R%\strength_samples.jsonl --strength-out %M%\regmd\strength.json"
if errorlevel 1 goto stop
call :do rating "%FIT% --rating-bands 150 --strength-samples %R%\strength_samples_rating.jsonl --strength-out %M%\regmd\strength_by_rating.json"
if errorlevel 1 goto stop

echo === FINISHED %DATE% %TIME%>> %L%
echo.
echo === FINISHED %DATE% %TIME%. Tell Claude.
pause
goto :eof

rem features for one group of games with one bring model, open sheets and hidden
:both
call :do %1 "%PY% -m wpa.features --from-logs %C%\%2\logs --splits %C%\%2\splits.json --out %F%\%1 %BUILD% --bring %3"
if errorlevel 1 exit /b 1
call :do %1_blank "%PY% -m wpa.features --from-logs %C%\%2\logs --splits %C%\%2\splits.json --out %F%\%1_blank %BUILD% --bring %3 --blank"
if errorlevel 1 exit /b 1
exit /b 0

rem one step: left out when it was finished before
:do
if exist %S%\%1.done exit /b 0
echo --- %1, %DATE% %TIME%>> %L%
echo     %1, %TIME%
%~2 >> %L% 2>&1
if errorlevel 1 exit /b 1
echo %DATE% %TIME%> %S%\%1.done
exit /b 0

:say
echo.>> %L%
echo === %~1, %DATE% %TIME%>> %L%
echo.
echo === %~1, %DATE% %TIME%
exit /b 0

:running
echo.
echo Something of the project is still running on this PC. Click this again when it has
echo finished. Nothing was changed.
pause
goto :eof

:nodata
echo.
echo The new games are not read in yet (%D%\done.txt is missing). Tell Claude.
pause
goto :eof

:norules
echo.
echo Pull request 69 (issue 3) is not on this PC yet. The models should learn from the
echo corrected rules, so merge it, bring this PC up to date, and click this again.
echo Nothing was changed.
pause
goto :eof

:stop
echo === STOPPED %DATE% %TIME%>> %L%
echo.
echo === STOPPED with an error. Send Claude the end of %L%.
pause
