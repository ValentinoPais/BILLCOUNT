@echo off
REM Arma data\billcount.toml a partir de lo que YA esta configurado y andando:
REM .env + data\zones.json + data\estilo.json.
REM
REM No toca nada de eso: solo lee y escribe el archivo nuevo. El sistema sigue
REM funcionando exactamente igual -- el config todavia no esta enganchado.
REM
REM Los secretos NO se copian. Si la fuente es una camara RTSP, en el config
REM queda el NOMBRE de la variable de entorno y la URL se queda en el .env.
cd /d "%~dp0\.."

python bill-counter\app\src\migrar_config.py
if errorlevel 1 goto :fin

echo.
echo Abrilo con cualquier editor de texto: data\billcount.toml

:fin
echo.
pause
