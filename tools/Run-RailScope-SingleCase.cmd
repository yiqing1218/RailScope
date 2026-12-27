@echo off
setlocal
set RS_SINGLE_CASE_OFFICIAL=1
set PYTHONIOENCODING=utf-8
set PYTHONDONTWRITEBYTECODE=1
pushd "%~dp0single-case-lab"
py -3 "%~dp0single-case-lab\full_six_step_train.py" %*
set "RS_RESULT=%ERRORLEVEL%"
popd
exit /b %RS_RESULT%