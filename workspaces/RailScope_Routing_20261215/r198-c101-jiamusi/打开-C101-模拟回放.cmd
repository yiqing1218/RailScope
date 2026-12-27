@echo off
setlocal
set "RAILSCOPE_NEXT_PACKS=D:\RailScope\data\processed\railscope-next\packs"
set "RAILSCOPE_NEXT_PROFILE=%~dp0isolated-c101\profile-user"
set "RAILSCOPE_NEXT_RESEARCH=%~dp0isolated-c101\research.sqlite"
set "RAILSCOPE_REPAIR_START_SNAPSHOT=china-osm-202609-v3"
set "WEBVIEW2_USER_DATA_FOLDER=%~dp0isolated-c101\profile-user\webview"
set "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="
if not exist "%RAILSCOPE_NEXT_RESEARCH%" exit /b 2
start "" "D:\RailScope\railscope-next\target\release-next\railscope-next.exe"
