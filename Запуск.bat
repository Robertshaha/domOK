@echo off
cd /d "%~dp0"
echo Запуск ДомОК+. Нужен запущенный Docker Desktop.
docker compose up --build
echo Сайт: http://localhost:8080
pause
