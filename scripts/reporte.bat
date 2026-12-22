@echo off
REM Corre resultados + analisis y deja TODO en reportes\ultimo.txt.
REM Asi el reporte queda en la carpeta del proyecto y se puede leer o compartir
REM sin tener que copiar y pegar la salida de la consola.
cd /d "%~dp0\.."
if not exist reportes mkdir reportes

echo Generando reporte...
(
  echo ==========================================================
  echo  BillCount - reporte
  echo  %DATE% %TIME%
  echo ==========================================================
  echo.
  echo ##########  RESULTADOS  ##########
) > reportes\ultimo.txt

docker compose exec -T mysql mysql -ubillcount_app -pdevapp --table billcount < scripts\resultados.sql >> reportes\ultimo.txt 2>&1

(
  echo.
  echo ##########  ANALISIS DE CALIDAD  ##########
) >> reportes\ultimo.txt

docker compose exec -T mysql mysql -ubillcount_app -pdevapp --table billcount < scripts\analisis.sql >> reportes\ultimo.txt 2>&1

(
  echo.
  echo ##########  CONFIGURACION  ##########
) >> reportes\ultimo.txt
REM El .env SIN los secretos. El reporte esta hecho para mandarse, y el
REM .env tiene la clave de la web, el token de la API y la SECRET_KEY:
REM volcarlo entero era filtrarlos en cada reporte. findstr /v saca esas
REM lineas; lo que queda es la configuracion, que es lo que se queria ver.
findstr /v /b "WEB_PASSWORD API_TOKEN SECRET_KEY MYSQL_ROOT_PASSWORD MYSQL_PASSWORD DB_PASSWORD" .env >> reportes\ultimo.txt 2>nul

(
  echo.
  echo ##########  SNAPSHOTS EN DISCO  ##########
) >> reportes\ultimo.txt
dir /s /b data\snapshots\*.jpg 2>nul | find /c ".jpg" >> reportes\ultimo.txt 2>&1

(
  echo.
  echo ##########  ULTIMAS 40 LINEAS DEL DETECTOR  ##########
) >> reportes\ultimo.txt
docker compose logs --tail 40 --no-color bill-counter >> reportes\ultimo.txt 2>&1

echo.
echo Listo: reportes\ultimo.txt
echo.
pause
