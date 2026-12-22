@echo off
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
set "OPENBLAS_NUM_THREADS=1"
python -u evaluation/verify.py && python -u evaluation/challenge.py
if errorlevel 1 (echo Проверка остановлена. Подробности выше.) else (echo Готово.)
pause
