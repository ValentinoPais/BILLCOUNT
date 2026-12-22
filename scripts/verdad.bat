@echo off
REM Compara la ultima corrida contra lo que de verdad hay en el video.
REM Lo esperado se edita arriba de scripts\verdad.sql.
cd /d "%~dp0\.."
if not exist reportes mkdir reportes

docker compose exec -T mysql mysql -ubillcount_app -pdevapp --table billcount < scripts\verdad.sql > reportes\verdad.txt 2>&1
type reportes\verdad.txt
echo.
echo Guardado en reportes\verdad.txt
echo.
pause
