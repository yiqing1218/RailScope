@echo off
setlocal
set "CHECK="
if /i "%~1"=="--verify" set "CHECK=-Verify"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Launch-RailScope-Edition.ps1" -Mode Formal -September %CHECK%
if not errorlevel 1 exit /b 0
if /i not "%~1"=="--verify" pause
exit /b 1
