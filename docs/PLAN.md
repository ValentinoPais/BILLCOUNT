# Plan de BillCount

Hoja de ruta y registro de decisiones. Se actualiza a medida que avanzamos.

---

## Dónde estamos

**Medición de referencia (15/09):** 13 billetes reales, contados en dos pasadas
= 26 esperados. El detector dio **30**: 26 correctos más 4 fragmentos. La
composición por denominación mostró que un umbral fijo de 10 frames acertaba el
total por casualidad — mataba un billete real y dejaba vivo un fantasma. De ahí
sale el autocalibrado.

**Hecho:** infraestructura Docker (4 contenedores), schema de billetes, detector con
YOLO + ByteTrack, agregación por track con consenso multi-frame, persistencia
resiliente, zona-máscara rectangular, publicación del frame anotado, web con stream
MJPEG y calibración, BillCount Studio con 2 pestañas, **dataset y modelo de
denominaciones entrenado** (mAP50 0,968), **test de resolución medido**.

**Sin verificar de punta a punta:** nunca corrió un conteo real con billetes.

**Lo que falta, en una frase:** un lector de números de serie. Todo lo demás es
andamiaje para eso.

---

## Decisiones tomadas

| Tema | Decisión |
|---|---|
| Elementos de conteo | **Uno solo**: zonas poligonales. Línea, zona de origen y zonas nombradas: eliminadas del código |
| Nombres de clase | `denominations.code` == nombre de clase del modelo, exacto. Hoy: `200`, `500`, `1000`, `2000`, `10000` |
| Forma de la zona | Polígono de N puntos, dibujado sobre el video |
| Cantidad de zonas | Varias, con ID permanente en la base |
| Cuándo se cuenta | Al ser **estable**, no al aparecer |
| Ventana de estabilidad | **Autocalibrada**, no fija. El umbral se mide sobre los billetes contados; la ventana de gracia y el voto ≥70% se definen en A3 |
| Recuento | Un billete contado no se vuelve a contar |
| Deduplicación | Por **número de serie**. La guardia espacial se descartó: con billetes apilados confunde unos con otros |
| Confirmación | Los dos seriales del billete coinciden → `confirmado` |
| Sesiones de conteo | **Eliminadas.** Se discrimina por fecha, con offset UTC-3 aplicado en las consultas |
| Trazabilidad | **Snapshot** del billete. Sin `video_frame` ni `video_time_sec` en `bills`: no significan nada con cámara en vivo |
| Operador | Sin software. El frame va al dueño y el dueño reconoce. Cero datos personales en la base |
| Totales | Dos: **total** (todas las filas) y **confirmado** (con `serial_match`). Acercarlos es la métrica de calidad |

### El ciclo de un billete

```
aparece  →  acumula (todavía no cuenta)
              ↓  ≥15 frames, dentro de zona, voto de denominación ≥70%
         SE ESCRIBE EN LA BASE  +  snapshot  →  se pone VERDE ("contado")
              ↓  sigue leyendo seriales mientras esté en cuadro
         los dos seriales coinciden  →  "CONFIRMADO"
```

Lo escrito no se vuelve a contar. El serial se sigue refinando **después** del
commit: por eso el billete se ve contado a los 0,6 segundos pero puede pasar a
confirmado más tarde.

### Estados visuales

El color dice UNA sola cosa: en qué parte del conteo está el billete. El valor
va como texto, no como color — seis colores de denominación era una tabla que
había que aprenderse para leer algo que se puede escribir.

| Estado | Cuándo | Cómo se ve |
|---|---|---|
| Contando | Todavía no llegó a `min_frames` | Caja **gris** + `$10.000` + contador `3/7` |
| Contado | Estable → escrito en la base | Caja **verde** + `$10.000` |
| Fallido | Descartado: hoy = fragmento | Caja **roja** + `$10.000` |

El contador es lo que hace legible el gris: dice cuánto le falta. Un billete que
se queda en `1/7` y desaparece no es un error del sistema, es una mano rápida.

**Confirmado llega con el Bloque C**, cuando haya dos seriales para comparar.
Hasta entonces no hay nada que confirmar, así que no existe el estado.

### Tabla `bills`

```
id            bill_uuid          counted_at
zone_id       camera_id          denomination_id → importe
serial_a      serial_a_conf
serial_b      serial_b_conf
serial_match
denom_conf    status_id          track_ref      frames_read
```

Más `zones` (id permanente, nombre, polígono), `bill_reads` (cada lectura por
frame, para poder recalcular el consenso sobre datos viejos) y `bill_images`
(el snapshot). **Sin `count_sessions`.**

---

## Bloque A — Que el sistema básico funcione

*El andamiaje está hecho pero nunca se lo vio contar. Esto lo cierra.*

**A1 · Arreglar el preview.** ✅ **HECHO.** El video no se ve en «Fuente y prueba». Diagnosticar
y resolver antes de construir encima.

**A2 · Zonas poligonales y multi-zona.** ✅ **HECHO** (0.8.0). La zona es un
polígono de N puntos y se pueden dibujar varias; el rectángulo quedó como el
caso de cuatro puntos, no como una segunda cosa que mantener. Cada zona tiene un
**id permanente** aparte del nombre, para que renombrarla no parta el historial.
Tabla `zones` + `bills.zone_id`, y la zona del billete se vota igual que la
denominación. En el Studio: arrastrar para un rectángulo, click por vértice para
un polígono.

**A3 · Contar al ser estable.** 🟡 **A MEDIAS** (0.9.0). Hecho: el **voto de
denominación ≥70%** (un voto flojo cuenta el billete pero lo marca dudoso, y el
porcentaje queda guardado para ajustar el umbral con datos) y el **snapshot** de
cada billete, sacado del mejor frame mientras está en cuadro.

**Falta a propósito: mover la escritura al momento en que el billete se vuelve
estable**, en vez de cuando su track se cierra. La razón de no hacerlo todavía:
el descarte de fragmentos compara el track contra otros tracks ABIERTOS y se
queda con el más largo. Si se escribe apenas el billete llega al umbral, un
fragmento que nació junto con su original llega al umbral al mismo tiempo,
ninguno de los dos es «más largo», y se cuentan los dos. Escribir antes compra
durabilidad; paga con doble conteo, que es exactamente lo que este sistema
existe para evitar. Se hace cuando haya una forma de reconocer un fragmento que
no dependa de comparar largos — por ejemplo, con el serial (Bloque C): dos
tracks con el mismo número de serie son el mismo billete, sin ambigüedad.

Nota: el billete **ya se ve verde en pantalla** apenas llega al umbral; lo que
espera al cierre del track es sólo la escritura en la base.

**A4 · Limpieza de schema.** Sacar `video_frame` y `video_time_sec` de `bills`
(no significan nada con cámara en vivo) y desdoblar el serial en A y B.
`zone_id` ✅ ya está (A2).

**`count_sessions` SE QUEDA.** El plan decía sacarla y discriminar por fecha,
pero durante las pruebas apareció la necesidad opuesta: poder hablar de UNA
corrida sin borrar la tabla antes de cada prueba. Cada arranque del detector
abre una sesión, y el log deja escrito «CORRIDA #12 → billetes 1184..1209».
Discriminar por fecha no resuelve eso: en un día de pruebas hay quince corridas.

> **Ya hecho aparte:** se eliminaron del código la línea de cruce, la zona de
> origen y la dirección. Y `denominations.code` pasó de `ars_200` a `200` para
> coincidir con los nombres de clase del modelo entrenado — si no coinciden,
> cada billete se guarda sin importe y marcado como dudoso.

---

## Bloque B — Que cuente billetes de verdad

*Hasta acá cuenta tazas de café. Esto lo convierte en un contador de billetes.*

**B0 · Test de resolución.** ✅ **HECHO.** Medido sobre 40 billetes bien alineados
del dataset real: **5,70 px/mm**, caracteres de la serie de **15 a 20 px**, y la
serie **se lee** (verificado a ojo: `69717655` en un $200 gastado y rotado).
Está por debajo del umbral cómodo de 20–25 px, pero el arreglo no es comprar
hardware: el encuadre actual es de ~67 cm de ancho y el billete ocupa el 28% del
cuadro. Achicando el campo de visión a **~34 cm** se llega a 11,4 px/mm y los
caracteres pasan a ~34 px. **La cámara sirve. El Bloque C es viable.**

**B1 · Dataset.** ✅ **HECHO.** 323 imágenes a 3840×2160, 2414 cajas, 5 clases
(200, 500, 1000, 2000, 10000).

**B2 · Entrenar denominaciones.** ✅ **HECHO.** yolo11n a 960 px, 120 épocas.
mAP50 **0,968**, precisión 0,962, recall 0,920. El modelo está en
`bill-counter/app/models/billetes.pt`.

**B2b · Falta el $20.000.** No hay ninguna clase para el billete de mayor valor
en circulación.

**B3 · Validar.** Contar 100 billetes reales y medir: cuántos detectó, cuántos se
le pasaron, cuántos contó dos veces, cuántos clasificó mal.
→ *Acá sabés si el sistema sirve.*

---

## ⚠ El modelo de conteo cambió (2026-09-15)

Estaba equivocado el diagnóstico de más abajo. El problema no era que no se
pudiera contar el gesto de contar en abanico: **el detector encuentra los
billetes bien**. Lo que falla es la identidad — ByteTrack pierde los ids todo el
tiempo, y todo el modelo estaba apoyado en que no los perdiera.

**Ahora se cuenta por línea.** Un billete es un CRUCE, no un track estable. La
identidad sólo tiene que aguantar un frame en vez de toda la vida del billete.
Ver `src/lineas.py`; en simulación aguanta que el tracker cambie el id en cada
frame y sigue contando 26 de 26.

Lo que queda del modelo viejo (descarte de fragmentos, `min_frames`,
`close_after`, la memoria de emitidos) **se borra cuando la línea se pruebe
contra el video real**. Hasta entonces conviven, para poder comparar.

---

## ⚠ Lo que mostraron los datos (2026-09-15)

Con la verdad del video en la mano (26 billetes, $59.400) el sistema contó 25 y
$49.300, pero el desglose no cierra en ningún lado: **+2 de $200, −3 de $500,
+1 de $1.000, −1 de $10.000**. La mitad de los billetes quedó marcada con voto
flojo, y los pares en conflicto son arbitrarios ($200 contra $2.000, $10.000
contra $200) — no es un modelo dudando entre dos billetes parecidos.

**La causa está en los snapshots: de 100 recortes, CERO tienen forma de
billete.** Un billete es 2,38 de ancho sobre alto; la mediana de los recortes es
**0,73** — verticales. El recuadro no está encuadrando un billete: está
encuadrando **una mano con un abanico de billetes**. Por eso el voto se parte
(hay de verdad dos denominaciones adentro), por eso hay tracks de 280 frames
(sigue la mano, no el billete) y por eso se pierden billetes (los de adentro del
abanico nunca son un objeto aparte).

**Esto reordena el plan.** El montaje físico estaba en el Bloque E, al final. Los
datos dicen que es el bloqueante: con el gesto de contar en abanico no hay
conteo confiable *ni* serial posible — el serial encima está movido, curvado y
tapado por el pulgar. Antes de seguir con C hay que resolver **cómo pasa el
billete frente a la cámara**, y volver a medir con `scripts\verdad.bat`.

---

## Bloque C — El número de serie

*El diferencial contra una contadora comercial. También lo más difícil.*

**C1 · Esquinas y rectificado.** YOLO-pose con 4 keypoints (las esquinas del
billete) → homografía a un canvas canónico de 155×65 mm a DPI fijo. El billete
queda siempre plano, derecho y del mismo tamaño.

**C2 · Crop del serial.** En espacio canónico la posición de cada serial es una
**constante** por denominación, no una búsqueda. Dos crops por billete.

**C3 · OCR.** Primero PaddleOCR preentrenado con charset restringido. Si no
alcanza, fine-tune con crops sintéticos + reales.

**C4 · Dos seriales y dos totales.** `serial_a` / `serial_b` / `serial_match`,
refinamiento después del commit, dedup por serial, consultas de total vs
confirmado por día.

**C5 · Medir precisión real.** Comparador lado a lado: dos lecturas independientes
del mismo billete (pasándolo por dos zonas), las dos fotos y las dos lecturas.
Cuántas veces coinciden **es** la precisión del OCR.

---

## Bloque D — Que sea usable

**D1 · Estilos editables.** ✅ **HECHO** (0.6.0–0.7.0). Colores de cada estado,
grosores, textos, HUD: todo persistido y editable desde «Fuente y prueba», al
lado del video, con recarga en caliente del detector.

**D2 · Dashboard.** Totales del día, total vs confirmado, listado de billetes con
su snapshot, búsqueda por número de serie, filtro por zona y por fecha.

**D3 · Antimanipulación.** El sistema lo opera la persona a la que audita:
detección de oclusión y desenfoque (tapar el lente con un post-it es el ataque
obvio), heartbeat, y alerta al teléfono del dueño cuando el detector deja de
reportar. **La ausencia de datos tiene que ser una alarma, no un hueco.**

---

## Bloque E — Producción

**E1 · Montaje físico.** Óptica definitiva, luz difusa sin flicker, polarizador,
vidrio que aplaste el billete, fondo mate contrastante.

**E2 · Deploy.** Equipo en el local, arranque automático, respaldo de la base.

---

## Aparcado

- **Dos bandejas como máquina de estados física** (por contar → contadas). Inmune
  al cambio de ID de ByteTrack porque depende de dónde está el billete, no de su
  identidad. Va después de C4.
- **Recorte del frame a la zona antes de la inferencia.** No cambia qué se guarda:
  cambia qué **ve el modelo**. Hoy YOLO recibe el cuadro entero y lo achica a 640,
  así que un billete que ocupa el 15% del cuadro llega como ~90 px. Recortando la
  bandeja primero, el billete ocupa mucho más de la entrada del modelo: mejor
  detección, menos CPU, y muchos más píxeles por billete para el OCR.
- **Duplicado entre zonas distintas**: ¿error o par de verificación? Previsto en el
  schema, desactivado hasta decidirlo.
- **Cruzar contra lo esperado.** Contar perfecto sirve solo si hay contra qué
  comparar. Hoy no existe: Seba no registra tratamientos. Sin eso el sistema
  audita el conteo, no detecta el robo. Es una conversación con Seba, no código.

---

## Riesgos abiertos

| Riesgo | Estado |
|---|---|
| La cámara no resuelve los caracteres del serial | **Medido: 5,70 px/mm, la serie se lee.** Hay que achicar el encuadre a la mitad |
| La compresión H.264/H.265 destruye el detalle fino | Sin medir. Snapshot vía ISAPI como alternativa |
| Billetes apilados: el serial visible puede ser de otro billete | Mitiga el montaje ordenado + la zona |
| ByteTrack cambia de ID y cuenta dos veces | Mitiga el serial como clave de dedup (C4) |
| No hay "total esperado" contra qué cruzar | Fuera del software |
