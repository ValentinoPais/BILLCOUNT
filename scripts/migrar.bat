@echo off
REM Aplica las migraciones de base que hagan falta. Idempotente: se puede correr
REM las veces que quieras. NO toca los datos de billetes ya contados.
cd /d "%~dp0\.."
echo Aplicando migraciones...
for %%f in (db\migrations\*.sql) do (
    echo   %%~nxf
    docker compose exec -T mysql mysql -ubillcount_app -pdevapp billcount < "%%f"
)
echo.
echo Listo.
pause
