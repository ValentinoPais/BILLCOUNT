@echo off
REM BillCount Studio - lanzador (doble clic)
REM A diferencia de Inteliax Studio, esta app NO necesita el venv del proyecto:
REM solo le habla a Docker, no procesa video. Alcanza con el Python del sistema.
REM Pillow es OPCIONAL y solo sirve para ver el preview dentro del Studio.
cd /d "%~dp0"
python billcount_studio.py
if errorlevel 1 pause
