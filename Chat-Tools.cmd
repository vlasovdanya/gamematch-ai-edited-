@echo off
cd /d "%~dp0"
chcp 65001 >nul
set "GAMEMATCH_TOOLS=1"
python start_local.py --chat
pause
