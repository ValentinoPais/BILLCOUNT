@echo off
REM Por que se apago el conteo de billetes.
REM
REM El detector escribe SUS logs en data\log\detector.log, pero un error no
REM atrapado lo imprime Python por su cuenta y no pasa por ahi: queda solo en la
REM salida del contenedor. Este script la baja a un archivo que se puede abrir,
REM buscar y mandar, sin tener que copiar y pegar de la consola.
REM
REM No levanta ni apaga nada. Se puede correr con el contenedor muerto: docker
REM guarda la salida del contenedor aunque haya terminado.
cd /d "%~dp0\.."
if not exist data\log mkdir data\log

set SALIDA=data\log\docker_bill-counter.log

echo Juntando lo que dijo el contenedor...
(
  echo ==========================================================
  echo  BillCount - por que se apago el conteo
  echo  %DATE% %TIME%
  echo ==========================================================
  echo.
  echo ##########  ESTADO DE LOS CONTENEDORES  ##########
) > "%SALIDA%"

docker compose ps -a >> "%SALIDA%" 2>&1

(
  echo.
  echo ##########  POR QUE TERMINO  ##########
) >> "%SALIDA%"
docker inspect billcount-counter --format "salida={{.State.ExitCode}} estado={{.State.Status}} error={{.State.Error}} oomkilled={{.State.OOMKilled}} reinicios={{.RestartCount}}" >> "%SALIDA%" 2>&1

(
  echo.
  echo ##########  ULTIMAS 200 LINEAS DEL DETECTOR  ##########
  echo  Aca esta el traceback si reviento.
) >> "%SALIDA%"
docker compose logs --tail 200 --no-color bill-counter >> "%SALIDA%" 2>&1

(
  echo.
  echo ##########  QUE VIDEOS HAY EN data  ##########
  echo  La ruta del .env tiene que coincidir EXACTO, con mayusculas y todo:
  echo  Windows no las distingue y Linux si, asi que un video que abre en la PC
  echo  puede no existir adentro del contenedor.
) >> "%SALIDA%"
dir /b data\*.mp4 data\*.mkv data\*.avi data\*.mov >> "%SALIDA%" 2>&1

(
  echo.
  echo ##########  FUENTE CONFIGURADA  ##########
) >> "%SALIDA%"
findstr /b "VIDEO_SOURCE MODO_CONTEO MODEL CONF" .env >> "%SALIDA%" 2>&1

echo.
echo Listo: %SALIDA%
echo.
pause
