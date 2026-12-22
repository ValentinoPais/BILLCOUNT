@echo off
REM Diagnostico de BillCount: recorre la cadena completa del preview y dice
REM en que eslabon se corta. Doble clic, o desde una terminal en la raiz.
cd /d "%~dp0\.."
setlocal

echo ============================================================
echo  BillCount - diagnostico
echo ============================================================
echo.

echo [1] Contenedores
echo ------------------------------------------------------------
docker compose ps
echo.

echo [2] Puerto publicado por nginx
echo ------------------------------------------------------------
docker compose port nginx 8000 2>nul || echo    nginx NO esta publicando. Si dice "port is already allocated", algo mas usa ese puerto.
echo.

echo [3] La web tiene montado /shared?  (si falla, falta Reconstruir)
echo ------------------------------------------------------------
docker compose exec -T web ls -la /shared 2>nul || echo    NO. El contenedor web se creo antes de que existiera ese volumen. Apreta Reconstruir.
echo.

echo [4] La web puede importar el modulo de zonas?
echo ------------------------------------------------------------
docker compose exec -T web python -c "import billsrc.zones; print('    OK - billsrc importa')" 2>nul || echo    NO. Falta el montaje de billsrc. Apreta Reconstruir.
echo.

echo [5] El detector esta publicando frames?
echo ------------------------------------------------------------
docker compose exec -T bill-counter ls -la /shared/live.jpg 2>nul || echo    NO hay frame publicado. Mira el log del detector abajo.
echo.

echo [6] Responde el endpoint del stream?
echo ------------------------------------------------------------
docker compose exec -T web python -c "import urllib.request; r=urllib.request.urlopen('http://localhost:8080/api/status', timeout=5); print('    ', r.read().decode()[:300])" 2>nul || echo    La web no responde adentro del contenedor.
echo.

echo [6b] Que ve la web por dentro (montajes, rutas, base)
echo ------------------------------------------------------------
docker compose exec -T web python -c "import urllib.request,json; print(json.dumps(json.loads(urllib.request.urlopen('http://localhost:8080/api/diag',timeout=8).read()),indent=2,ensure_ascii=False))" 2>nul || echo    No pude consultar /api/diag.
echo.

echo [7] Ultimas 25 lineas del detector
echo ------------------------------------------------------------
docker compose logs --tail 25 bill-counter
echo.

echo ============================================================
echo  Como leerlo
echo ------------------------------------------------------------
echo  3, 4 o 6b     -^> apreta RECONSTRUIR en el Studio.
echo  5 falla       -^> el detector no arranco o no encuentra el video.
echo                   Mira [7]: "no pude abrir la fuente" = ruta mal.
echo  todo OK pero  -^> el detector termino el video y se apago.
echo  sin preview      Ponele LOOP=true en el .env para que repita.
echo ============================================================
pause
