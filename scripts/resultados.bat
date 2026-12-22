@echo off
REM Muestra que conto el sistema: totales, por denominacion, por estado, y los
REM ultimos billetes. Es la forma de ver si la cadena entera funciono.
cd /d "%~dp0\.."
docker compose exec -T mysql mysql -ubillcount_app -pdevapp --table billcount < scripts\resultados.sql
echo.
pause
