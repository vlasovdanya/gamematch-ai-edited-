@echo off
cd /d "%~dp0"
chcp 65001 >nul
python start_local.py --pilot-only
if errorlevel 1 (echo Запуск не завершён. Проверьте сообщения выше.) else (echo Готово.)
pause
