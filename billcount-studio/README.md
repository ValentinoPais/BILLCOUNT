# BillCount Studio

App de escritorio para correr la app y calibrarla, sin escribir comandos.

- **1 - Correr app** — levantar, parar y reconstruir los contenedores.
- **2 - Fuente y prueba** — qué video o cámara mirar, con qué modelo, y la
  calibración (zona de conteo y línea) dibujada encima del preview en vivo.

Las pestañas de dataset (extraer frames, etiquetar, entrenar) no están: para
entrenar el modelo de billetes se usa Inteliax Studio, que ya las tiene. Acá no
se entrena, se opera.

## Cómo se abre

Doble clic en **`BillCount Studio.bat`**.

No necesita venv. Sigue sin necesitar opencv, torch ni ultralytics: esta app no
procesa video ni corre modelos — lee el frame que el detector ya publicó.

**Pillow es opcional**, y solo para ver el preview dentro del Studio:

```
pip install pillow
```

Sin Pillow todo lo demás funciona igual y el preview se mira en el navegador.

## Qué hace la pantalla

**Izquierda — Contenedores (en vivo).** Se refresca solo cada 3 segundos, leyendo
`docker compose ps`. `●` corriendo, `○` detenido. Es independiente de los botones:
si levantás algo desde una terminal, acá también se ve.

**Derecha — Qué levantar.**

- *Base (siempre)*: base de datos, web y nginx. Es lo mínimo para que la
  aplicación exista.
- *Módulos*: se tildan y destildan. Hoy hay uno, **Conteo de billetes**
  (`bill-counter`).

**Botones.**

| Botón | Qué corre |
|---|---|
| Iniciar | `up -d` de la base + los módulos tildados |
| Reiniciar | `stop` de todo, después `up` de la selección actual |
| Detener | `stop` de todo |
| Reconstruir | `up -d --build` — arregla una imagen rota o aplica cambios del Dockerfile |
| Ver logs | `logs -f` en la consola (se para con el mismo botón) |
| Abrir web | abre `https://localhost:8000` |

Los botones se habilitan según el estado real: detenido → solo *Iniciar*;
corriendo → *Reiniciar* y *Detener*. *Reconstruir* está siempre disponible.

**Nunca** corre `docker compose down -v`: ese flag borra el volumen de la base.

## Agregar un módulo nuevo

Una línea en `app_runner.py`:

```python
MODULES = [
    ("bill-counter",  "Conteo de billetes",   None),
    ("desk-watcher",  "Cámara de mostrador",  "docker-compose.desk.yml"),
]
```

El tercer valor es `None` si el servicio vive en el `docker-compose.yml` base, o
el nombre de un compose aparte. Si ese archivo todavía no existe, la UI muestra
el módulo deshabilitado con "(no disponible aún)" en vez de fallar.


## Pestaña 2 — Fuente y prueba

**Fuente.** *Video* abre un selector; si el archivo está fuera de `data/` el
Studio ofrece copiarlo ahí, porque el contenedor solo puede leer esa carpeta.
*Cámara (RTSP)* es un campo de texto para la URL.

**Modelo.** Lista lo que haya en `bill-counter/app/models/`. `yolo11n.pt` queda
siempre como opción para poder probar sin tener un modelo propio todavía.

**Conteo.** El modo (*track* o *línea*) y los parámetros. Si ponés *Cerrar tras*
en 60 o más, el Studio no te deja: tiene que ser menor que el `track_buffer` de
ByteTrack o los billetes se cuentan dos veces.

**Guardar y aplicar** escribe el `.env` conservando sus comentarios y recrea el
contenedor del detector con `--force-recreate`. Sin ese flag Docker no relee las
variables y el detector seguiría con la fuente vieja — que parece que funcionó y
no funcionó.

**Dibujar.** Arrastrás sobre el preview: *Zona de conteo* marca el rectángulo
donde se cuenta, *Línea* traza la línea de cruce. *Guardar calibración* la manda
a `data/zones.json`; el detector la toma solo, sin reiniciar.
