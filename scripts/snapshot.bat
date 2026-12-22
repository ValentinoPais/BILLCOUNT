@echo off
REM Guarda el frame EXACTO que esta publicando el detector en reportes\frame.jpg.
REM
REM Para que sirve: una captura de pantalla del preview pasa por el escalado de
REM Tk y por el escalado de Windows, asi que no alcanza para decidir si algo que
REM se ve raro lo dibujo el detector o lo agrego la pantalla. Este archivo es el
REM JPEG tal cual salio del detector, sin intermediarios.
cd /d "%~dp0\.."
if not exist reportes mkdir reportes

for /f "tokens=2 delims==" %%a in ('findstr /b "WEB_PORT=" .env 2^>nul') do set PUERTO=%%a
if "%PUERTO%"=="" set PUERTO=8001

echo Pidiendo el frame a https://localhost:%PUERTO%/snapshot ...
curl -s -k -o reportes\frame.jpg "https://localhost:%PUERTO%/snapshot"

if not exist reportes\frame.jpg goto :error
for %%f in (reportes\frame.jpg) do if %%~zf LSS 1000 goto :error

echo.
echo Listo: reportes\frame.jpg
goto :fin

:error
echo.
echo No pude traer el frame. Chequear que los contenedores esten levantados
echo y que el detector este publicando (pestana 1 del Studio).

:fin
echo.
pause
