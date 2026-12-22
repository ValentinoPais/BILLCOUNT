@echo off
REM Analiza la CALIDAD del conteo: busca la firma del doble conteo por cambio
REM de id de ByteTrack. Correr despues de resultados.bat.
cd /d "%~dp0\.."
docker compose exec -T mysql mysql -ubillcount_app -pdevapp --table billcount < scripts\analisis.sql
echo.
pause
