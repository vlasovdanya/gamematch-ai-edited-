@echo off
cd /d "%~dp0"
chcp 65001 >nul
docker compose version
if errorlevel 1 goto missing
docker compose -f compose.ragas.yml build evaluate
if errorlevel 1 goto fail
docker compose -f compose.ragas.yml run --rm evaluate --pull --limit 1 --out results/pilot.json
if errorlevel 1 goto fail
docker compose -f compose.ragas.yml run --rm evaluate
if errorlevel 1 goto fail
docker compose -f compose.ragas.yml down
echo Готово. Результаты сохранены в results\full.json
pause
exit /b 0
:missing
echo Нужен запущенный Docker Desktop с Docker Compose.
pause
exit /b 1
:fail
docker compose -f compose.ragas.yml down
echo Проверка завершена не полностью. Проверьте сообщения выше и папку results.
pause
exit /b 1
