# BillCount

Conteo de billetes en efectivo por visión: un registro **por billete**, con
denominación, número de serie y trazabilidad al frame que lo leyó.

Estado: **infraestructura base**. Los cuatro contenedores levantan y el detector
corre de punta a punta. Lo que falta, a propósito, es el OCR del número de serie
y un modelo entrenado con billetes.

## Arrancar

Requisitos: Docker Desktop.

```bash
docker compose up -d --build       # los cuatro contenedores
docker compose ps                  # estado
docker compose logs -f             # logs
docker compose down                # apagar.  NUNCA con -v: borra la base.
```

Web: <https://localhost:8001> (certificado self-signed, el navegador avisa una vez).

O sin comandos: doble clic en `billcount-studio/BillCount Studio.bat`.

Para una corrida corta de prueba, poné un video en `data/test.mp4` y:

```bash
MAX_FRAMES=300 docker compose up -d --build bill-counter
docker compose logs -f bill-counter
```

## Los cuatro contenedores

| Servicio | Qué es | Puerto |
|---|---|---|
| `mysql` | Percona 8.4 con el schema de billetes | interno |
| `bill-counter` | YOLO + ByteTrack. Cuenta billetes y los persiste | interno |
| `web` | Preview MJPEG y calibración (el dashboard va acá) | interno 8080 |
| `nginx` | Termina el TLS. El único puerto publicado | **8001** |

## Estructura

```text
BILLCOUNT/
├── docker-compose.yml       los cuatro servicios
├── .env.example             copiar a .env para cambiar algo
├── db/
│   ├── schema.sql           bills, bill_reads, count_sessions, ...
│   └── seed.sql             denominaciones ARS, estados, cámara por defecto
├── bill-counter/            el detector
│   ├── Dockerfile
│   ├── docker/entrypoint.sh env vars -> flags de run.py
│   └── app/
│       ├── run.py           loop principal
│       ├── configs/         bytetrack.yaml
│       └── src/
│           ├── bills.py           tracks -> billetes, consenso multi-frame
│           ├── zones.py           zona-mascara y linea, recarga en caliente
│           ├── publisher.py       publica el frame anotado para el preview
│           ├── overlays.py        lo que se dibuja sobre ese frame
│           ├── serial_reader.py   OCR de la serie  <-- STUB, va acá
│           ├── db_writer.py       persistencia resiliente
│           ├── counter.py         conteo por cruce de línea (reusado)
│           └── geometry.py        coords normalizadas (reusado)
├── web/                     stream MJPEG + pagina de calibracion
├── nginx/                   TLS self-signed
├── data/                    videos de entrada, zones.json (no va al repo)
├── clips/                   snapshots por billete (no va al repo)
└── billcount-studio/        app de escritorio para levantar/parar
```

## Elementos de conteo

Tres piezas, y hacen cosas distintas:

**Track** (sin geometría). Cada track estable es un billete. Es el default, y el
que corresponde al montaje de bandeja: apoyás el billete, se lee, lo sacás.

**Zona** (polígono). Solo se cuenta lo que está adentro. No es una zona de
origen: no le importa de dónde viene el track, solo dónde está. Sin esto el
detector cuenta el fajo que espera al costado, el billete que quedó en el
escritorio, y cualquier cosa que el modelo confunda con un billete en el fondo
del cuadro.

Es un **polígono** y no un rectángulo porque una bandeja apoyada en diagonal, o
una mesa con una esquina ocupada por el monitor, no es un rectángulo: forzarla a
serlo obliga a elegir entre dejar billetes afuera o media oficina adentro. El
rectángulo sigue siendo la forma cómoda de dibujarla —dos movimientos— pero
adentro del sistema es un polígono de cuatro puntos.

Se pueden dibujar **varias**, y cada billete queda asociado a la zona donde se
contó: con una sola zona, dos empleados contando en la misma mesa son un solo
número. Cada zona tiene un **id permanente** aparte de su nombre, así renombrar
«bandeja» a «caja 1» no parte el historial en dos.

Es el único elemento de conteo que hay, a propósito. La línea con dirección se
sacó: servía para billetes que *pasan* por un lugar (una cámara sobre el
transporte de una contadora), y acá los billetes se **apoyan**. Un elemento que
no se usa igual hay que mantenerlo, probarlo y explicarlo.

Si la bandeja ocupa todo el cuadro, no dibujes nada: sin zona se cuenta el
cuadro entero.

La calibración se guarda en `data/zones.json` con coordenadas **normalizadas
0..1**, así no depende de la resolución: si cambiás de cámara o bajás el stream
a 1080p, la zona sigue donde debe. El detector relee el archivo solo cuando
cambia, o sea que podés recalibrar sin reiniciar nada.

## Un solo archivo de configuración

`billcount.example.toml` es el formato en el que va a vivir toda la
configuración: fuente, modelo, parámetros de conteo, zonas y apariencia, hoy
repartidos en `.env`, `data/zones.json` y `data/estilo.json`. La idea es
configurar en una máquina, mandar **un** archivo, y que del otro lado el sistema
se reinterprete entero.

**No lleva secretos adentro.** Ni la URL de la cámara ni la clave de la base: el
archivo está hecho para mandarse, y una URL de RTSP lleva usuario y contraseña.
En su lugar va el NOMBRE de la variable de entorno donde vive el secreto, que se
completa en cada máquina. Así se puede mandar sin revisar nada.

Todo lo geométrico va normalizado 0..1, nunca en píxeles: un config armado
mirando un preview de 960 tiene que servir igual en una cámara de 4K.

`scripts\migrar_config.bat` lo arma a partir de lo que ya está configurado.
**Todavía no está enganchado al detector**, a propósito: así se puede revisar el
formato sin tocar lo que hoy cuenta bien.

## Preview y calibración

Se dibuja en dos lugares equivalentes, los dos sobre el video en vivo:

- **BillCount Studio**, pestaña *2 - Fuente y prueba*.
- **La web**, en `https://localhost:8001`.

Los dos muestran el **mismo frame que publica el detector**. No hay una segunda
inferencia en ningún lado: si el preview muestra una caja, el detector vio esa
caja. Un preview con su propia inferencia puede discrepar del detector, y cuando
discrepa no te enterás.

## Cómo cuenta

El detector no cuenta detecciones, cuenta **tracks**. Un billete se ve en ~30
frames seguidos; ByteTrack le da un id estable y `bills.py` junta todas esas
observaciones. Cuando el track se va, emite un billete con la denominación más
votada y el número de serie por consenso caracter a caracter.

Eso importa por una cuenta concreta: con 99,5% de acierto **por caracter** y 9
caracteres, solo el 95,6% de los billetes sale con la serie perfecta. Votar entre
30 lecturas sube eso mucho, y lo que no llega al umbral sale marcado como
`doubtful` en vez de salir con un número inventado y cara de seguro.

Dos parámetros están acoplados y conviene no tocarlos por separado:
`CLOSE_AFTER` (frames sin ver el track antes de cerrar el billete) tiene que ser
**menor** que `track_buffer` en `bytetrack.yaml`. Si no, se cierra un billete que
el tracker todavía podría re-asociar al mismo id, y se cuenta dos veces.

## Lo que falta

1. **`src/serial_reader.py`** — hoy devuelve `(None, None)`. El pipeline correcto
   está documentado ahí: YOLO con 4 keypoints → homografía a un canvas canónico
   de 155×65 mm → crop de la región de la serie (posición fija en ese espacio) →
   reconocedor con charset restringido. No es OCR sobre el frame.
2. **Modelo entrenado** con billetes argentinos, una clase por denominación,
   nombradas igual que `denominations.code` (`ars_1000`, `ars_10000`, ...). Se
   entrena con Inteliax Studio y el `.pt` va en `bill-counter/app/models/`.
3. **Dashboard** en `web/app.py`.

## Presupuesto de resolución

La restricción que define el montaje físico: los caracteres de la serie miden
~2,5–3 mm y hacen falta 20–25 px de alto por caracter. Eso es ~10 px/mm.

| Montaje | px/mm | ¿Sirve? |
|---|---|---|
| 4K sobre 200 mm de campo | 19 | Sí, sobra |
| 1080p sobre 200 mm | 9,6 | Al límite |
| 4K sobre un escritorio (600 mm) | 6,4 | No |

Ojo además con la compresión: H.264/H.265 a bitrate típico destruye justo las
frecuencias altas donde viven estos caracteres. Se puede tener resolución
geométrica perfecta y recibir un manchón igual.
