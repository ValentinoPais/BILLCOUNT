# AGENTS.md

Arquitectura de BillCount. Leer junto con `README.md` y `CLAUDE.md`.

## Por qué está separado de PROYECTO IA

BillCount reusa la arquitectura de contenedores de vision-lab pero **no** su
modelo de datos ni su lógica de negocio. Contar cafés y contar billetes se
parecen en la infraestructura (YOLO, ByteTrack, Percona, nginx) y no se parecen
en nada más. Mezclarlos habría significado un schema con tablas de baristas al
lado de tablas de denominaciones, y un detector con ramas muertas.

Lo que se reusó y cómo:

| Archivo | Origen | Cambio |
|---|---|---|
| `geometry.py` | vision-lab | ninguno |
| `counter.py` | vision-lab | ninguno |
| `configs/bytetrack.yaml` | vision-lab | ninguno |
| `db_writer.py` | vision-lab | misma resiliencia, modelo de datos nuevo |
| `app_runner.py` | dataset-studio | sin selector de web vieja/nueva |
| `nginx/` | inteliax-web | solo el `CN` del certificado |

## Flujo de datos

```text
VideoSource (con reconexión)
   -> YOLO.track(persist=True, tracker=bytetrack.yaml)
   -> por cada detección: (track_id, clase, conf, read_serial(...))
   -> BillAggregator.update(...)          junta observaciones por track_id
   -> cuando el track se va (CLOSE_AFTER frames):
        - denominación = la más votada entre todos los frames
        - serie        = consenso caracter a caracter
        - estado       = ok | doubtful | unreadable
   -> BillWriter.insert_bill(...)          una fila en `bills`
   -> BillWriter.insert_bill_reads(...)    las lecturas que votaron
```

## Decisiones que no son obvias

**Un billete es un track, no una detección.** Es la diferencia entre contar 30
veces el mismo billete y contarlo una. Todo el diseño sale de ahí.

**`CLOSE_AFTER` < `track_buffer`.** Están acoplados. `track_buffer: 60` en
`bytetrack.yaml` significa que el tracker mantiene vivo un track perdido 60
frames esperando re-asociarlo. Si `CLOSE_AFTER` fuera mayor o igual, se cerraría
un billete que después se re-asocia al mismo id: dos filas para un billete.

**Una clase desconocida no se crea sola.** `db_writer` lo hace distinto del
original a propósito. En cafés, inventar una clase era inofensivo. Acá una
denominación inventada vale 0 y hace que un arqueo de un millón de pesos cierre
mal sin que nadie se entere. Un billete cuya clase no está en `denominations` se
guarda con importe NULL y estado `doubtful`, y se loguea fuerte.

**Los totales de sesión se calculan con `SUM`, no acumulando.** Si un insert se
perdió o se reintentó, el total sigue siendo el de las filas que realmente
quedaron guardadas.

**El `bill_uuid` se genera una vez y se reusa en los reintentos.** Es lo que hace
que `uq_bill_uuid` convierta un intento repetido en no-op. Generarlo por intento
anula esa key y una conexión que muere después de que el servidor commiteó
guarda el mismo billete dos veces.

**`restart: "no"` en el detector.** Con una fuente de archivo el detector termina
solo; reiniciarlo lo dejaría recontando el mismo video para siempre. Con cámara
en vivo hay que cambiarlo a `unless-stopped`.

**El preview no corre inferencia.** El detector escribe el frame que él mismo
dibujó y todos los que miran leen ESE archivo. Por eso el Studio no necesita
torch ni ultralytics, y por eso lo que se ve en pantalla es evidencia de lo que
el detector hizo. Un preview con inferencia propia es un segundo sistema que
puede discrepar del primero, y cuando discrepa nadie se entera.

**El frame va a un volumen nombrado, no a `./data`.** En Windows los
bind-mounts son lentos; escribir un JPEG por frame ahí hace que el preview se
atrase y se congele. `zones.json` sí va a `./data` porque se escribe cada
tanto y tiene que sobrevivir a recrear el contenedor.

**Las coordenadas se guardan normalizadas.** Cambiar de cámara o de resolución
no rompe la calibración.

**La web importa el módulo de zonas del detector**, montado read-only como
`billsrc`. Dos copias del parser de `zones.json` divergen, siempre.

**`detector_heartbeats` existe porque el auditado opera el sistema.** Tapar el
lente con un post-it es el ataque obvio. Sin latido, un detector apagado se ve
igual que un día tranquilo.

## Qué falta y en qué orden

1. `src/serial_reader.py` — el OCR. El pipeline correcto está en su docstring.
2. Modelo entrenado. Una clase por denominación, nombradas igual que
   `denominations.code`.
3. Detección de oclusión/desenfoque en el detector, con alerta.
4. Dashboard en `web/app.py`.
