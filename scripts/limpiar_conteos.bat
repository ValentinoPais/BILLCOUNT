@echo off
REM BORRA todos los billetes contados para empezar una medicion limpia.
REM Solo para testing: en produccion esta tabla es el libro contable.
REM NO toca denominaciones, zonas ni camaras.
cd /d "%~dp0\.."
echo.
echo  *** Esto BORRA todos los billetes contados. ***
echo  Sirve para arrancar una prueba con la tabla en cero.
echo.
set /p RESP=Escribi BORRAR y enter para confirmar: 
if /i not "%RESP%"=="BORRAR" (
    echo Cancelado.
    pause
    exit /b
)
docker compose exec -T mysql mysql -ubillcount_app -pdevapp billcount -e "DELETE FROM bills; DELETE FROM detector_heartbeats; SELECT COUNT(*) AS billetes_restantes FROM bills;"

REM Los snapshots tambien: si quedan, son fotos de billetes que ya no existen
REM en la tabla. La proxima corrida escribe ids nuevos y la carpeta se llena de
REM archivos que no le corresponden a nadie.
if exist data\snapshots (
    echo Borrando los snapshots de las corridas anteriores...
    rd /s /q data\snapshots
)

echo.
echo Listo. Reinicia el detector para una corrida limpia.
pause
