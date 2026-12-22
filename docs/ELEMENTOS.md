# Qué compone la detección, pieza por pieza

Hecho para decidir qué se saca. Cada pieza dice **qué hace**, **de qué depende**
y **si el modo línea la deja sin trabajo**.

La pregunta de fondo es una sola: casi todo lo que está para sacar existe para
sostener que *un track estable es un billete*. Si el billete pasa a ser *un
cruce*, esa maquinaria entera se queda sin razón de ser.

---

## 0 · Lo que ya se borró

Tachado abajo, y acá junto por si alguien lo busca. No estaba puesto en duda por
la línea: no lo usaba nadie, con línea o sin línea.

| Borrado | Por qué |
|---|---|
| `--target-class` / `TARGET_CLASS` | Nunca se usó. El modelo ya distingue denominaciones. |
| `--headless` / `HEADLESS` y la ventana de OpenCV | Adentro del contenedor no hay pantalla. Una corrida se mira en el preview del Studio. |
| `--save-video` / `SAVE_VIDEO` | Nunca se usó. |
| `--max-frames` / `MAX_FRAMES` | Nunca se usó. |
| `geometry.to_px`, `geometry.point_in_zone` | De cuando las zonas eran rectángulos. Los reemplazaron `poligono_a_px` y `punto_en_poligono`. |
| `app_runner.docker_available` | Su propio docstring decía que la UI no lo usaba. |
| `conteo.distancia_mismo_objeto` (config) | Era del criterio de fragmentos viejo. Lo reemplazó `edad`. |
| `conteo.denominaciones` (config) | La versión en config de `--target-class`. |
| Imports y variables sin usar | `defaultdict` en bills, `datetime` en run, `io` en studio_lib, y dos más. |

Lo que **no** se borró y sigue en duda es el modelo por track entero
(`bills.py`, `min_frames`, `close_after`, descarte de fragmentos, parpadeos, el
estado rojo, el contador 3/7). Eso se borra cuando la línea gane una medición
contra el video de prueba, no antes.

---

## 1 · Lo que ve la cámara

| Pieza | Qué hace | ¿Se saca? |
|---|---|---|
| **Fuente** (`--source`) | Video o cámara RTSP, con reconexión | **No.** Es la entrada. |
| **Modelo** (`--model`, `--conf`, `--imgsz`, `--device`) | YOLO encuentra los billetes y dice de cuánto es cada uno | **No.** Es lo único que anda bien. |
| **ByteTrack** (`--tracker`) | Le pone un id a cada detección y lo mantiene entre frames | **Sí, casi entero.** En modo línea la asociación la hace `lineas.asociar` por cercanía, un frame a la vez. El id se sigue guardando en `bills.track_ref` para poder ir a mirar el video, pero **no decide nada**. |
| ~~**Clase objetivo** (`--target-class`)~~ | Contar una sola denominación | **BORRADO.** Nunca se usó: con un modelo entrenado en billetes, todas las clases cuentan. |

## 2 · Dónde se cuenta

| Pieza | Qué hace | ¿Se saca? |
|---|---|---|
| **Zonas** (polígonos, `zones.py`) | Afuera no se cuenta. Filtra el fajo de al lado y lo que el modelo confunda en el fondo | **No**, pero cambia de papel: con línea, la zona deja de ser la defensa principal y pasa a ser un recorte de encuadre. Se puede llegar a no necesitar ninguna. |
| **Multi-zona + `zone_id`** | Separar totales por puesto | **No**, pero está sin usar hasta que haya dos puestos. |
| **Línea de conteo** (`linea_cfg.py`) | Dos puntos y un sentido. Cada cruce es un billete | **Es lo nuevo.** |
| **Banda muerta** (`margen`) | Un billete apoyado justo encima tiembla un píxel; sin banda cada temblor sería un billete | **No.** Sin esto la línea no sirve. |

## 3 · Qué cuenta como un billete — **acá está casi todo lo que se saca**

| Pieza | Qué hace | ¿Se saca? |
|---|---|---|
| **`min_frames`** | Cuántos frames tiene que verse un track para contarlo | **Sí.** Reemplazado por el cruce: un billete que cruza cruzó, no importa cuántos frames se lo vio. |
| **`close_after`** | Frames sin verlo antes de dar el track por terminado | **Sí.** En línea, el billete se cierra cuando pasa la ventana de lectura. |
| **Descarte de fragmentos** (`_es_fragmento`, `_candidatos`, `_nacio_antes`, `_convivieron`) | Si dos tracks son el mismo objeto, descarta uno | **Sí, entero.** Existe sólo porque el tracker inventa ids. Sin ids, no hay fragmentos. |
| **Memoria de emitidos** (`_emitidos`) | Recordar los últimos 64 para reconocer un fragmento cuyo original ya cerró | **Sí.** Es andamiaje del anterior. |
| **`distancia_mismo_objeto`** | Qué tan cerca tienen que estar dos tracks para ser el mismo | **Sí.** Idem. |
| **Contador de «demasiado rápidos»** (`parpadeos`) | Los que se fueron antes de llegar al umbral | **Sí.** Sin umbral no hay parpadeos. |
| **`BillAggregator` entero** (`bills.py`, ~400 líneas) | Todo el modelo «un track es un billete» | **Sí**, salvo `serial_consensus`, que `lineas.py` reusa. |

## 4 · Qué es ese billete — **esto se queda todo**

| Pieza | Qué hace | ¿Se saca? |
|---|---|---|
| **Voto de denominación** | Vota entre los frames del billete en vez de creerle a uno solo | **No.** En línea vota sobre la ventana alrededor del cruce. |
| **Umbral del 70%** (`voto_minimo`) | Un voto flojo cuenta el billete pero lo marca dudoso | **No.** Es lo que hace visible un billete mal leído. |
| **Ventana de lectura** (`ventana`, `ventana_previa`) | Frames alrededor del cruce que votan | **Es lo nuevo.** Reemplaza a «acumular desde que aparece». |
| **Consenso del serial** (`serial_consensus`) | Voto carácter por carácter entre lecturas | **No.** Todavía sin OCR que lo alimente, pero es Bloque C. |
| **Snapshot** | El mejor recorte de cada billete | **No.** Es la trazabilidad del arqueo. |

## 5 · Qué se ve

| Pieza | Qué hace | ¿Se saca? |
|---|---|---|
| **Tres estados** (gris / verde / rojo) | Contando, contado, fallido | **Cambia de significado.** En línea: gris = todavía no cruzó, verde = cruzó. El **rojo se queda sin uso**: sin fragmentos que descartar, no hay nada que pintar de rojo. |
| **Contador `3/7`** | Cuánto le falta para llegar al umbral | **Sí.** No hay umbral que alcanzar: o cruzó o no. |
| **HUD** | Contadores en vivo | **No**, pero cambian los números: cruces en vez de fragmentos y rápidos. |
| **Flecha del sentido** | Para qué lado cuenta la línea | **Es lo nuevo**, y no es decoración: una línea al revés cuenta cero y no avisa. |

## 6 · Qué queda escrito

| Pieza | ¿Se saca? |
|---|---|
| **`bills`, `bill_images`, `zones`, `denominations`** | **No.** |
| **`bills.frames_read`** | Se queda, pero pasa a significar «frames de la ventana», no «frames del track». |
| **`bills.video_frame`** | Se queda y **gana sentido**: pasa a ser *el frame del cruce*, o sea el orden real en que pasaron los billetes. |
| **`count_sessions`** | **No.** Es lo que permite hablar de una corrida. |

---

## Resumen

Si la línea gana, se van **unas 500 líneas**: `bills.py` casi entero, sus tests,
`min_frames`, `close_after`, el descarte de fragmentos y sus parámetros, el
contador de rápidos, el estado rojo y el contador `3/7`.

Lo que **no** se toca: el modelo, las zonas, el voto de denominación, el umbral
del 70%, el consenso del serial, los snapshots y toda la base.

Nada de eso se borra hasta que haya una medición contra el video real. Los dos
modos conviven justamente para eso.
