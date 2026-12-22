# Changelog

## 0.27.0

**«Se contó un 200 pero lo guardó como un 10.000, que es el siguiente».** Era
verdad que algo estaba corrido, pero no el conteo: **el corrido era la
película**. El billete #1741 está bien guardado — es el $10.000 y lo votaron
5 frames al 100%. Lo que no era suyo eran las fotos.

La corrida de las 21:42 contó 11 billetes, y cada película mostraba el conteo
del billete **anterior**:

| billete | denominación | frames de la película | qué se veía entrar |
|---------|--------------|----------------------|--------------------|
| #1740   | $200         | 34–45                | un **$500**        |
| #1741   | $10.000      | 50–58                | un **$200**        |
| #1742   | $1.000       | 69–77                | un **$10.000**     |
| #1743   | $2.000       | 85–93                | un **$1.000**      |
| #1744   | $500         | 96–104               | un **$2.000**      |

Dos causas, las dos con la misma forma: algo que se llenaba antes de tiempo.

**1. La tira se quedaba con los PRIMEROS frames, y el que importa es el
último.** En modo zona la película empieza a juntarse en cuanto la detección
aparece arriba de la mesa, veinte o treinta frames antes de que entre a la
zona. El tope por billete son nueve. Para cuando el billete entraba, el
`append` ya no entraba más: se guardaban los nueve primeros — el billete
todavía en la mano, esperando — y el frame del conteo, que es el único que
contesta *por qué se contó éste*, caía siempre afuera. Y en esos nueve frames
lo que entra a la zona es el billete de antes.

Ahora la ventana **rueda**: entra el nuevo y sale el más viejo. El tope no se
movió — el disco no se movió — pero la ventana acompaña al billete en vez de
quedarse clavada donde apareció. En modo gesto sigue guardando los primeros, y
a propósito: ahí el billete nace con el gesto y el frame que lo explica es el
primero de todos.

**2. El verde era de cualquiera.** `estado` es un dato del *frame*, no de la
película: en modo zona todas las tiras de ese frame llevan el «contado» de la
detección que entró, sea de quien sea. La pantalla lo pintaba verde igual, así
que el conteo del billete de al lado aparecía adentro de esta película. Ahora
el verde sale **sólo** de `elegido`, que sí es de este billete y quiere decir
«acá se contó ESTE».

**El «por qué se contó» ya no explica una regla que no corrió.** En modo zona
no hay mano que elija — elige la zona —, y la nota igual recitaba lo de los
dedos y la superficie. Ahora dice lo que pasó: «acá entró a la zona, y acá
subió el contador; cuánto vale no lo decide este frame solo».

**Un estado por detección, en su lugar.** `run.py` hace
`zip(detecciones, estados)`: el estado número *i* pinta la detección número
*i*. Los contadores de zona y de línea filtran las observaciones sin centro
antes de mirarlas, y las salteaban **sin dejar el hueco** — con lo cual todos
los estados que seguían se corrían uno y el verde caía sobre el billete de al
lado. Hoy `run.py` siempre manda el centro, así que no se veía; el día que no,
se caía en silencio. Es el mismo corrimiento que acabamos de arreglar, así que
ahora está escrito y con test.

**El aviso de la columna que falta ahora también sale en modo zona.** Se
chequeaba sólo en gesto, y como la película ahora la usan los dos, el modo
zona descubría la columna faltante de a un billete por vez.

**Las películas viejas siguen corridas.** Lo que está en disco se guardó con
la tira vieja y no se puede recuperar: hay que volver a correr el video. Los
conteos, en cambio, están bien y no hace falta tocarlos.

**Y la miniatura, primero.** El modal abría tapando con un cartel de
«Cargando…» una foto que ya se veía perfecto — la del muro, que está en
memoria — y la dejaba en negro hasta que bajara el primer frame de la
película. Ahora la miniatura se pone antes de pedir nada y la película la
reemplaza cuando llega; el cartel quedó absoluto, así que no puede volver a
empujar la imagen ni aparecer encima de ella.

## 0.26.1

**Los billetes sin corrida quedaban amontonados con la corrida de arriba.** El
separador saltaba cuando `corrida` venía en `null` — y los billetes que se
guardaron sin sesión (los de antes del arreglo del orden de las migraciones)
vienen justo así. Resultado: el encabezado de la corrida #92 y debajo, pegados,
los cincuenta de antes, que es exactamente la confusión que estos separadores
existen para evitar.

**Sin corrida es un grupo como cualquier otro.** Ahora abre el suyo y lo dice:
«billetes guardados sin sesión: no se sabe de qué corrida son ni con qué
parámetros se contaron».

## 0.26.0

**La corrida entera quedó «sin base» por un orden mal puesto, y fue mío.** El
log lo dice completo:

```
db_writer: fallo la escritura (1054: Unknown column 'config' in 'field list')
 CORRIDA #sin base
```

La fila de la sesión pasó a guardar la configuración, y esa columna la agrega
una migración. Pero **la sesión se abría ANTES de correr las migraciones**. En
la primera corrida después de agregar la migración el INSERT falla, el writer
se marca caído — y con el writer caído las migraciones, que son justo lo que lo
arreglaría, ni se corren. La corrida sigue contando y guarda los 44 billetes
**sin sesión**, así que en el muro no hay corridas que separar y el selector
queda vacío.

Un círculo cerrado, igual que el del modo zona sin preview. Tres arreglos, de
adentro hacia afuera:

- **Primero el esquema, después los datos.** Las migraciones corren, y recién
  ahí se abre la sesión. Un test lee `run.py` y falla si el orden se invierte.
- **La sesión se abre aunque falte la columna**: si el INSERT con `config`
  rebota, se reintenta sin ella y se avisa. Perder la config es aceptable;
  perder la sesión entera significa perder la corrida.
- **La web no se queda en blanco por una columna que es un extra**: si
  `cs.config` no existe, las corridas se listan igual y dicen «sin config
  guardada».

**Y la página se tragaba el error.** `/api/corridas` devolvía 500 y el `catch`
estaba vacío: el síntoma era un selector vacío y separadores sin datos, dos
cosas que NO se ven. Ahora avisa y dice dónde mirar.

- 376 tests en el detector, 69 en el Studio.

## 0.25.1

**El separador de corrida es una línea que cruza todo el muro.** Antes la línea
era un pedacito al costado del encabezado, y el corte entre una corrida y la
siguiente lo tenía que deducir el que miraba. De punta a punta se lee sin leer
nada: acá termina una y empieza otra.

El primero no lleva línea — no separa nada, no hay corrida arriba suyo.

## 0.25.0

**Cada corrida se separa en el muro.** Un encabezado a lo ancho antes del primer
billete de cada arqueo: el número, cuántos billetes, cuánta plata, la hora y
**con qué parámetros corrió**. Tres pruebas seguidas eran una sola tira de
cuadraditos y la única forma de distinguirlas era borrar la base entre una y
otra — que es justamente borrar lo que se quería comparar.

Ahora se lee de un vistazo qué cambió entre una y la siguiente:

    CORRIDA #83  5 billetes · $12.000 · 20:41  modo=zona ventana_previa=3  ventana_post=3
    CORRIDA #82  5 billetes · $9.000  · 20:19  modo=zona ventana_previa=10 ventana_post=0

Los billetes traen su corrida desde la consulta (`bills.session_id`), y los
separadores se recalculan enteros después de cada cambio en vez de insertarse
junto con cada cuadradito: los billetes entran por arriba (los nuevos) y por
abajo (los viejos), y mantener los separadores en su lugar frente a las dos
puntas es mucho más fácil de romper que barrer una lista de doscientos.

- El encabezado ocupa la fila entera del grid: media fila vacía al costado se
  lee como «falta algo», no como «empieza otra cosa».
- La línea de config es la misma que muestra el selector de arriba, ahora en un
  solo lugar del código.
- 373 tests en el detector, 69 en el Studio.

## 0.24.0

**Un solo modal.** Clickear un billete abre directo la revisión frame por
frame. Antes abría una vista con la foto y había que pedir la película desde
ahí: un paso de más para llegar a lo único que contesta «¿por qué contó ESTE
billete?», que es la pregunta por la que uno hace click. La vista intermedia no
agregaba nada — el visor ya muestra la foto sola cuando no hay película.

**Carets para cambiar de billete**, pegados a los bordes de la pantalla y no
adentro del modal, para que no se confundan con los que pasan frames. Dos ejes,
dos lugares, y ahora también dos teclas: las flechas pasan **frames**, los
corchetes pasan **billetes**. Antes las flechas hacían una cosa u otra según
qué se estuviera mirando, que es justo lo que no se puede recordar.

**El modal de «¿Por qué se contó?» quedaba DEBAJO del otro.** Estaba en
z-index 60 y el modal del billete en 100: se abría y no se veía, que desde
afuera es idéntico a que no ande. Ahora va en 200.

**La zona de conteo se dibuja sobre el video**, con línea de trazos y su
etiqueta, debajo de todo lo demás — es el escenario, no un actor. Va como dato
en cada frame, igual que las cajas: quemarla en los píxeles sería decidir de
una vez y para siempre qué se ve, y además la zona se puede redibujar con el
detector andando, así que cada frame queda con la que estaba vigente cuando se
contó ese billete. Se prende y se apaga con el interruptor **Zona**.

**Y el verde marca UN SOLO frame: el del conteo.** Estaba pintando de verde
todos los frames del billete, y así se borraba el único dato que se busca al
abrir la película — cuál fue el frame que disparó el conteo. Ahora sólo el de
la entrada dice «contado»; los de la ventana de votos dicen «contando», porque
eso es lo que están haciendo.

- Un checkbox que no existe ya no apaga una capa entera: si una pantalla decide
  no ofrecer el interruptor, la capa se dibuja igual.
- 373 tests en el detector, 69 en el Studio.

## 0.23.1

**El compose no levantaba: `VENTANA_PREVIA` quedó definida dos veces.** Ya
existía más abajo en el archivo con default 10 y le agregué otra arriba con
default 3, sin verla.

Lo que falló no fue el descuido, fue la revisión. Lo verifiqué con
`yaml.safe_load`, y **PyYAML acepta una clave repetida sin decir nada**: se
queda con la última. El parser de Go que usa docker la rechaza. O sea que mi
chequeo daba verde justo en el caso en que docker no arranca.

Ahora hay un test que lee el compose con un loader que **falla** ante una clave
repetida — que es lo que hace docker, y lo único que sirve para revisar un
archivo que va a leer docker. Probado al revés poniéndole la duplicada: falla.

Y las tres ventanas quedaron **juntas y una sola vez**, con el comentario que
explica cuál es cuál. Estaban repartidas en dos lugares del archivo, que es
exactamente lo que llevó a duplicar una:

    VENTANA         frames DESPUÉS del cruce (modo línea)
    VENTANA_POST    frames DESPUÉS de entrar (modo zona)
    VENTANA_PREVIA  frames de ANTES — en modo zona, los mejores

- 371 tests en el detector, 69 en el Studio.

## 0.23.0

**Cada corrida es un arqueo aparte, y se guarda con qué corrió.** Borrar la base
entre pruebas era la única forma de saber qué billetes eran de cuál — y con la
base borrada no se puede comparar nada. Ahora conviven: un selector arriba del
muro elige la corrida y filtra todo, con sus billetes y su total.

Al lado, **la configuración con la que corrió**: modo, confianza, voto mínimo,
ventanas, mínimos, zonas, modelo. Se guarda en la fila del arqueo
(`count_sessions.config`, migración nueva que se aplica sola). Va como JSON y no
en columnas por lo mismo que `bill_images.datos`: lo que hace falta guardar va a
cambiar, y cambiar la página tiene que alcanzar. **La fuente va enmascarada**: una
URL RTSP lleva usuario y clave, y esta config se muestra en la web.

**El modo zona guardaba UN frame por billete: la foto.** La película sólo se
armaba en modo gesto, así que el visor abría con «1 / 1» y sin datos. Ahora el
cuadro se le ofrece a todas las detecciones, no sólo a las que ya son billete:
cuando una entra a la zona, los frames que valen son los de **antes** —el
billete todavía sin la mano encima— y esos hay que haberlos venido guardando.
`VENTANA_PREVIA` pasa a **3** por defecto; con los 3 de después, cada billete
queda con ~7 frames.

Y cada frame dice de qué carpeta se sirve: los de la película viven en
`/data/tira` y la foto del billete en `/data/snapshots`. La página los pedía
todos a `/tira` y la única imagen que había —la foto— daba 404. Por eso se veía
el recuadro roto.

**El visor completo, portado al modal del muro.** La versión reducida perdía la
mitad: vuelven el reproducir, la barra de tiempo, los interruptores de capas, el
alcance de los dedos dibujado, la lista de detecciones con distancia, superficie
y confianza, el «por qué ganó», los votos de la tira y el segundo modal.

Está en `/static/pelicula.js` y `/static/pelicula.css`, una sola copia usada por
el modal. Cuando este código estuvo duplicado en dos pantallas, las dos
dibujaron lo mismo de manera distinta y hubo que arreglar cada cosa dos veces.

- La foto y la película se tapaban entre sí: `display:flex` le gana a `[hidden]`.
- 368 tests en el detector, 69 en el Studio.
- El muro, probado en un navegador de verdad: elegir corrida, ver su config,
  abrir el billete, pasar a la película, carets, reproducir, el segundo modal y
  volver a la foto. Cero errores.

## 0.22.0

**La revisión frame por frame vive adentro del modal del muro.** Era una página
aparte; ahora es más detalle del MISMO billete, no otro lugar al que hay que ir
y del que hay que volver. «Frame por frame» cambia la foto por la película en el
mismo lugar, con los carets a los costados, la línea de tiempo y las miniaturas
abajo, y vuelve con «Ver la foto».

`/billete/<id>` redirige al muro con ese billete abierto, así los enlaces viejos
siguen llevando a algún lado. **La página vieja se fue** (quedó en
`web/_to_delete/`, para borrarla del repo): dos pantallas que dibujan lo mismo
terminan dibujándolo distinto, y eso ya nos pasó dos veces esta semana.

**La ficha, resumida.** Ocho cuadraditos ocupaban media pantalla para decir lo
que entra en dos renglones de pastillas — y lo que hay que mirar es el video. En
su lugar, debajo del visor, una línea que explica el frame que se está mirando:
qué detecciones vio, cuál eligió, a cuántos radios de los dedos estaba, su
superficie y su confianza. Con las flechas del teclado: si la película está
abierta pasan **frames**; si no, pasan **billetes**.

**Y el conteo por zona vuelve a votar después de entrar.** La entrada decide
CUÁNDO se cuenta —y que se cuente una sola vez—; los frames de alrededor deciden
QUÉ es. Son dos preguntas distintas y mezclarlas fue lo que hacía contar de más.

El frame exacto de la entrada es justo el peor candidato para leer la
denominación: es el frame en que la mano está en movimiento y el billete sale
movido. Ahora se vota entre los frames de afuera —donde se ve entero, sin la
mano encima— y los **3 siguientes** a la entrada (`VENTANA_POST`, configurable;
con 0 se decide sólo con el frame de la entrada, como hasta ahora).

La excepción de mirar adentro de la zona es a propósito acotada: sólo esos
frames, sólo de la detección que acaba de entrar, y **sólo para votar la
denominación, nunca para contar**. Todo lo demás que está adentro sigue siendo
invisible. `entradas` sube en el frame de la entrada pase lo que pase después,
así que el número que hay que auditar no depende de la votación.

- 364 tests en el detector, 69 en el Studio.
- El muro y su modal, probados en un navegador de verdad: abrir el billete,
  pasar a la película, avanzar con los carets, volver a la foto, cero errores.

## 0.21.0

**La revisión de un billete pasó a ser un modal.** Era una página con el video
a la izquierda y una columna de cinco cajas a la derecha; la mitad de la
pantalla la ocupaba texto que se lee una vez por billete, y el video —lo único
que hay que mirar frame por frame— quedaba chico.

Ahora es un modal arriba del muro, con la misma paleta, la misma tipografía y
los mismos radios que el resto:

- **Header** con el título del billete y sus chips a la izquierda, y a la
  derecha los pasos de billete anterior/siguiente y la **X de cerrar**.
- **El video, grande**, y todo lo que se opera va ENCIMA de él: los dos
  **carets** a los costados pasan de frame, y la barra de tiempo va abajo con
  un degradado que la despega de la imagen. Poner esos controles afuera empuja
  la imagen hacia arriba y en una notebook el billete deja de verse.
- **La tira de frames abajo y a lo ancho**: la línea de tiempo con una marca
  por frame y las miniaturas para saltar al que interese.
- **«¿Por qué se contó?»**, abajo a la derecha sobre el video, abre un
  **segundo modal por encima** con todo lo que antes vivía en la columna: la
  explicación, qué vio en ese frame con su distancia y su superficie, qué votó
  cada frame, las manos y la ficha del billete. Se lee cuando se pregunta; el
  resto del tiempo estorbaba.

Dos ejes, dos lugares: los carets grandes de los costados cambian de **frame**,
las flechitas del header cambian de **billete**. `Esc` cierra de a un nivel —
primero la explicación, después el billete.

- Probado en un navegador de verdad: se abre el segundo modal, `Esc` lo cierra,
  los carets avanzan frames, y en pantalla de teléfono no aparece scroll
  horizontal.

## 0.20.0

**Contó diez billetes y los perdió todos.** La corrida #81 los cuenta bien y la
base los rechaza uno por uno:

```
billete #1 clase=500 ... voto=100%
ERROR db_writer: billete RECHAZADO por la base y PERDIDO
  (1452: foreign key fk_bill_session -> count_sessions)
```

La sesión de conteo había desaparecido de la tabla. Eso pasa cuando se aprieta
**«Resetear la base» con el detector prendido**: `DELETE FROM count_sessions` se
lleva la fila, el detector sigue con el id viejo en memoria, y a partir de ahí
**todos** los billetes rebotan contra la foreign key — hasta que alguien lo
reinicie. Una corrida entera perdida por un botón apretado en el momento
equivocado, y en el video no se ve nada raro: los cuenta, los muestra, y no
llegan.

Ahora el detector se cura solo: reconoce ese rechazo (por el nombre de la
constraint, no solo por el código — `bills` tiene varias foreign keys), abre una
sesión nueva y reintenta el billete una vez. Peor caso, la corrida queda partida
en dos sesiones, que es infinitamente mejor que no guardar nada. Y el Studio
avisa al resetear que el detector va a seguir en una sesión nueva, para que ese
número no aparezca de la nada.

**El modo zona, simplificado hasta el hueso.** Un billete es una entrada, y se
cuenta **en el frame en que entra**. No hay ventana después, no hay billete
«abierto», no se acumula nada adentro de la zona.

**Adentro de la zona no se mira nada.** Ni para contar ni para votar. Todo lo
que ya está adentro es cosa contada o cosa que nunca entró; en los dos casos
mirarlo solo agrega maneras de confundirse. La denominación sale de los frames
de **afuera** —donde el billete se ve entero, sin la mano encima— más el frame
de la entrada.

Lo que eso compra: no hay identidad que sostener más allá de un frame, no hay
ventana que calibrar ni que dependa de los fps, y un billete tapado, movido o
reordenado **dentro** de la zona no puede cambiar un conteo que ya se hizo.

- Se fue el parámetro `ventana` de este modo. Un parámetro que ya no hace nada
  es peor que no tenerlo: alguien lo toca, no cambia nada, y no hay forma de
  saber si el sistema lo ignora o si nunca sirvió.
- El HUD dice «mirando afuera: N», que es lo que de verdad está haciendo.
- El modo gesto no se tocó.
- 359 tests en el detector, 69 en el Studio.

## 0.19.1

**El modo zona se cerraba la puerta desde adentro.** Sin zona dibujada, el
detector abortaba. Pero la zona **se dibuja arriba del preview**, y el preview
lo publica ese mismo proceso: sin detector no hay preview, sin preview no se
puede dibujar, y sin zona el detector no arranca. El log de las corridas #78 y
#79 es la vuelta completa del círculo.

Ahora avisa y **sigue corriendo**: publica el preview, no cuenta nada, y lo dice
en el video con todas las letras — «SIN ZONA: dibujala arrastrando sobre este
preview». `zones.json` se relee solo cuando le cambia el mtime, así que apenas
la dibujás el conteo arranca, sin reiniciar. Los otros dos modos sí siguen
abortando, y está bien: el modelo de manos no se arregla desde la interfaz
mientras corre.

**Y el Studio no dejaba dibujar aunque hubiera preview.** Hasta que no llega un
frame, el lienzo no sabe dónde está el video adentro suyo: `rect_img` vale
(0,0,1,1) y **cualquier** click se traduce a la esquina (1,1). O sea que sin
frame la zona salía de un tamaño imposible, sin decir nada. Ahora el lienzo sabe
si llegó un frame, y si no llegó lo dice en vez de guardar una zona equivocada.

**El HUD armaba las líneas del modo equivocado.** Era una cadena de ternarios —
`A if modo_linea else B if modo_zona else C if modo_gesto else D` — y al agregar
el modo nuevo las condiciones quedaron corridas un lugar: en modo zona se
armaban las del modo gesto, que le piden `aggregator.gesto` a un contador que no
lo tiene. Un `AttributeError` por frame en el único modo nuevo, escondido detrás
del aborto. Ahora es un `if` común, y un test lee el árbol de `run.py` y
comprueba que cada rama solo le pida a su agregador atributos que existen.

- **La cadena de la zona, probada de punta a punta**: el Studio escribe
  `zones.json`, el detector lo lee, y un billete que entra se cuenta. El formato
  es un contrato entre dos programas que no se importan entre sí — cada uno
  puede estar perfecto por separado y la zona no contar nada.
- 349 tests en el detector, 69 en el Studio.

## 0.19.0

**Se contaba el fajo, no el billete.** Es lo que se veía en la película: la
caja elegida era la que envuelve la mano izquierda, la que se queda quieta. El
detector no ve «un billete»: ve el frente del fajo y le pone una caja enorme
con la denominación del de arriba. Esa caja ganaba por superficie siempre, y
muchas veces también por cercanía, porque los dedos de la mano que cuenta están
justo ahí encima — en el frame de la captura, un $500 con los dedos **adentro**
de su caja (d 0,00) perdía contra un $10.000 a d 0,00 también pero con tres
veces más superficie.

La regla nueva, en este orden:

1. **Fuera el fajo.** Una caja que contiene la **palma de la mano que sostiene**
   es el fajo, no un billete. No es un umbral inventado: es literalmente lo que
   esa mano tiene agarrado.
2. **Cerca de las puntas de los dedos**, medido contra el rectángulo y no
   contra el centro.
3. **Gana el más cerca.** La superficie solo desempata entre los que están
   prácticamente a la misma distancia.

Antes el orden estaba al revés y la superficie decidía. Si el paso 1 se lleva
puestos a todos, se ignora: preferimos elegir de más que quedarnos sin contar —
un fajo mal elegido se ve en la película, un billete que nunca se contó no.

**Modo ZONA: se cuenta cada billete que ENTRA.** La línea obliga a acertar dos
cosas a la vez, dónde ponerla y para qué lado cuenta, y el sentido es un número
en un archivo: la mitad de las veces queda al revés, cuenta cero y no avisa. Una
zona no tiene sentido que errarle.

Un billete es una **entrada**, no «algo que está adentro» — eso contaría el
mismo billete una vez por frame mientras siga ahí. **Lo que aparece ya adentro
no cuenta**: si contara, cada vez que una mano pasa por encima de la zona y
destapa lo que había debajo, el total subiría solo. Y hay que haber estado
afuera dos frames seguidos para que volver a entrar valga, así un billete
temblando sobre el borde no es veinte billetes.

En el Studio: el modo aparece en el selector y la zona **se dibuja arrastrando
sobre el preview**. Se guarda sola al soltar, en el mismo `zones.json` que relee
el detector, sin pisar la línea que hubiera. Un test ata los modos que ofrece el
Studio con los que acepta `run.py`: ofrecer uno que el detector rechaza es una
corrida que no sale.

**El muro mostraba dieciséis cuadraditos por billete.** `bill_images` pasó a
tener un renglón por frame cuando se guardó la película, y el `LEFT JOIN`
multiplicaba cada billete por sus frames — quince de ellos sin miniatura. Ahora
una subconsulta trae la foto elegida y devuelve una fila por billete.

- **Anterior y siguiente** en la pantalla del billete, con `[` y `]`. Revisar un
  conteo es mirar billetes en fila; volver al muro y buscar el siguiente entre
  trescientos cuadraditos convierte una revisión de dos minutos en una de veinte.
- La película marca ahora cuál detección era el fajo, para que descartarla se
  vea en vez de que una detección desaparezca sin explicación.
- 339 tests en el detector, 69 en el Studio.

## 0.18.0

**La base se pone al día sola.** `db/schema.sql` se corre una sola vez — el
entrypoint de MySQL mira la carpeta `initdb` nada más cuando el volumen está
vacío. O sea que en una base que ya existe, una columna nueva solo aparece si
alguien se acuerda de correr la migración a mano. Y cuando no se acuerda, no
falla nada visible: los billetes se cuentan, la fila se guarda, y lo único que
se apaga es la pantalla que usa la columna nueva.

Eso es exactamente lo que pasó: la corrida #75 contó 17 billetes, guardó 726
imágenes en disco y no pudo escribir ni una fila de la película —
`Unknown column 'datos'` — así que el frame por frame estaba vacío. **El
arreglo no es acordarse mejor: es que no haya que acordarse.** Ahora el
detector corre `db/migrations/*.sql` al arrancar, en orden de nombre, en cada
arranque. Son idempotentes por diseño (preguntan a `information_schema` antes
de tocar nada), así que correrlas de nuevo cuesta unas consultas a un catálogo
que está en memoria. No hay tabla de control a propósito: una tabla de control
es una segunda fuente de verdad que se puede desincronizar de la base que dice
describir. Si una falla, se dice con nombre y motivo y la corrida sigue.

**Las anotaciones también se escriben al disco.** Los JPEG ya estaban ahí y lo
que explica la decisión viajaba solo a la base; cuando la base los rechazó
quedaron 726 imágenes sin una sola anotación, irrecuperables sin volver a
correr el video. Ahora cada billete deja un `datos.json` al lado de sus frames.
Unos kilobytes, y la carpeta se explica sola.

**Y la película ahora dice POR QUÉ eligió, no solo qué eligió.** De cada
detección viajan los dos números con los que se decide: la **distancia a las
puntas de los dedos** —en radios de la mano que cuenta, la misma unidad del
umbral— y la **superficie**. La pantalla los muestra ordenados por cercanía,
marca en gris lo que quedó fuera del alcance, dibuja el alcance de cada dedo
sobre la foto y escribe la regla aplicada: «ganó $1.000 por ser la más grande
de las 2 que estaban al alcance; la más cercana a los dedos era $500, a d 0.00
contra d 0.42».

Sin eso, mirar la película mostraba la decisión pero no dejaba discutirla.

- **Qué votó cada frame**: el conteo de la tira entera, y una línea de tiempo
  con una marca por frame del color de lo que eligió. Un billete bien contado
  es una banda de un solo color; dos colores alternados son dos billetes
  peleándose la misma tira.
- **La alarma de fotos decía cualquier cosa.** Un solo contador sumaba los
  fallos de la foto y los de la película, así que 17 películas que no se
  pudieron guardar se anunciaban como «17 fotos fallaron» al lado de «17 filas
  en la base», dos frases que se contradicen. Una alarma que miente es una
  alarma que se deja de mirar. Ahora son dos contadores.
- La página se probó de verdad: renderizada en un navegador headless con datos
  de la forma exacta que produce el detector, con captura y con los paneles
  leídos del DOM.
- 323 tests en el detector, 60 en el Studio.

## 0.17.3

**Las manos no se veían porque nadie las dibujaba.** `dibujar_manos` estaba
escrita, con los 21 puntos, los huesos, las puntas de los dedos marcadas en la
mano que cuenta y la distancia entre manos en radios — y `run.py` nunca la
llamaba. El video mostraba las cajas de los billetes y ninguna mano, que es
justo lo único que explica por qué contó. Ya se dibuja, y cuando el gesto está
disparado la mano que cuenta cambia de color.

**El HUD del modo gesto hablaba de otra cosa.** Decía «fragmentos» y «rápidos»,
que en este modo son siempre cero. Ahora dice los **gestos** y la **distancia
entre manos ahora mismo**, al lado del umbral con el que se compara: es el
número exacto que hay que mirar para elegir el umbral en vez de adivinarlo. Sin
dos manos dice «–» y no «nan», que hace dudar del sistema entero por algo que
solo quiere decir «todavía no hay dos manos».

**Los billetes se guardaban sin foto, y algunos con la foto de otro.** En modo
gesto el billete no se llama como el track de YOLO: se llama como el **gesto**
(1, 2, 3…). `run.py` ofrecía la foto por track y al cerrar la buscaba por
gesto, así que casi ninguna aparecía — y cuando un número de gesto coincidía
por casualidad con un id de track, salía **la foto de otro billete**, que es
peor que no tener ninguna. Encima la red de seguridad de cada 120 frames barría
todo lo guardado por track, porque ninguna de esas claves estaba en la lista de
billetes abiertos.

Ahora la foto se ofrece con la clave del billete y con la detección que la mano
tiene delante — la misma que vota la denominación y la misma que va a la
película. Una sola numeración de punta a punta.

**Y si la película no se va a poder guardar, se dice al arrancar.** A
`bill_images` la columna `datos` se la agrega una migración. Sin ella cada
billete guarda bien su fila y su foto, la tira falla en silencio y la página de
frame por frame queda vacía sin decir por qué. Ahora el detector pregunta antes
de contar y, si falta, lo dice en una línea arriba de todo, con el nombre del
archivo que hay que correr.

- Los tests leen el **árbol** de `run.py`, no el texto: las dos claves son
  variables y la diferencia entre el error y el arreglo es cuál de las dos se
  usa. Probados al revés con el `run.py` de 0.17.2: fallan los tres.
- 304 tests en el detector, 60 en el Studio.

## 0.17.2

**Contó el primer billete y se cortó en el frame siguiente.** Lo bueno primero:
el log de la corrida #72 dice `detector de manos listo
(/opt/mediapipe/hand_landmarker.task)` y abajo `billete #1 clase=500
voto=100%`. Las manos se ven, el gesto dispara y el voto cierra. El modelo
andaba; lo que faltaba era el entorno, y eso quedó arreglado en 0.17.1.

Lo que la cortó fue mío, dos líneas más abajo:

```
TypeError: 'int' object is not iterable
  File "/app/src/frames.py", line 73, in ofrecer
    for clave in claves:
```

`Frames.ofrecer` recibe la **lista** de billetes abiertos — así codifica el JPEG
una sola vez y lo comparte, que era todo el punto — y `run.py` la llamaba una
vez por billete, pasándole la clave suelta. Con un entero se corta la corrida
entera; **con una clave de texto hubiera sido peor**, porque `for c in "abc"` no
se queja: guarda tres tiras, una por letra, y nadie se entera. Ahora `ofrecer`
acepta las dos formas, y hay tests para las dos.

**La película guardaba un rectángulo en vez de lo que pasó en el frame.**
`datos_del_frame` no estaba ni importado en `run.py`: se guardaba
`cajas[elegido]`, cuatro números en píxeles. O sea que el visor frame por frame
—que existe justo para mostrar las manos, el gesto y cuál de todas las
detecciones se eligió— no tenía nada de eso. Ahora se arma de verdad, y
**después** de repartir los estados: antes de eso todas las detecciones dicen
«contando» y la película no muestra cuál se contó.

Y el «fuera de zona» de cada frame es el de ESE frame. Venía el acumulado de
toda la corrida, que en la ficha de un frame no quiere decir nada.

**Se fue la línea de conteo del video.** Se dibujaba siempre, apagada, con un
cartel que además mentía: decía «el detector cuenta por track» estando en modo
gesto. Dibujarla tenía sentido cuando la línea se calibraba mirando el video;
hoy el Studio ni siquiera la dibuja. En los otros modos lo único que hacía era
cruzar el cuadro con una diagonal verde que no significa nada.

- Los tres tests del cableado leen el **árbol** de `run.py`, no el texto. La
  primera versión buscaba `tracks_abiertos` cerca del llamado y daba verde con
  el bug adentro, porque la palabra aparecía tres líneas más abajo en otra
  cosa. Un test que pasa con el error puesto es peor que no tenerlo.
- 285 tests en el detector, 60 en el Studio.

## 0.17.1

**El modo gesto contaba cero porque el modelo de manos nunca estuvo ahí en
tiempo de ejecución.** El log lo decía con todas las letras — «no encuentro el
modelo de manos en models/hand_landmarker.task» — y aun así el detector se
comía los 40 segundos de video para terminar en 0.

El Dockerfile bajaba `hand_landmarker.task` a `/app/models`, y el compose monta
`./bill-counter/app/models` justo ahí. **Un bind-mount TAPA lo que la imagen
haya puesto en ese lugar**: el modelo se bajaba bien al construir y en tiempo de
ejecución no existía. Los `.pt` son tuyos y van al mount; éste es de la imagen y
ahora vive en `/opt/mediapipe/`, fuera de cualquier montaje.

- **El error lista lo que SÍ hay en la carpeta.** «No encuentro X» obliga a
  entrar al contenedor a mirar; con el contenido al lado, una carpeta tapada se
  ve de una.
- **Un modo que no puede contar corta antes de empezar**, cierra la sesión de
  conteo y devuelve 2. Una corrida de 0 billetes parece que el conteo falló,
  cuando en realidad nunca arrancó. Vale igual para el modo línea sin línea.
- Tres tests atan las tres rutas (Dockerfile, compose y código) y fallan si
  alguna vuelve a caer adentro de un montaje.

**Y detrás había un segundo motivo para contar cero, del mismo tipo.**
mediapipe no carga su librería nativa cuando se lo importa: la carga cuando se
arma el primer objeto. `libmediapipe.so` pide `libEGL.so.1` y `libGLESv2.so.2`
aunque corra entera en CPU, y la imagen traía `libgl1` — que es `libGL.so.1`,
otra cosa. O sea: la imagen se construía perfecto, el import andaba, y el
detector de manos se caía en el primer frame. Otra vez cero billetes y una sola
línea de ERROR.

Ahora la imagen instala `libegl1` y `libgles2`, y **el Dockerfile arma un
`HandLandmarker` de verdad al construir** (`docker/prueba_mediapipe.py`): si
algo falta, falla la construcción, que es el único momento en el que alguien
está mirando la salida. Dos veces seguidas el síntoma fue «no cuenta» y el
motivo estuvo en el entorno, no en el conteo.

**Un gesto cierra el billete anterior.** Cuando la mano vuelve al fajo, al
billete de antes ya no le queda nada por mirar: todo lo que se vea de ahí en
adelante es el siguiente. Antes la ventana era un número fijo de frames, y
cuántos billetes entran en esos quince frames depende de dos cosas que cambian
solas: qué tan rápido cuenta la persona y a cuántos fps va el detector. Con la
cámara en vivo a 8 fps, quince frames son casi dos segundos — o sea cuatro o
cinco billetes votando la denominación del primero. Ahora la ventana es un tope
para el último billete, no el criterio.

- 278 tests en el detector, 60 en el Studio.

## 0.17.0

**Limpieza pesada del Studio, y el visor frame por frame de verdad.**

El visor no cargaba: `/api/billete/<id>` usaba tres nombres de columna que no
existen (`value_cents` por `value_minor`, `denom_vote` por `denom_votes`,
`d.code` por `d.label`). Lo escribí de memoria en vez de copiar el molde de la
consulta que ya andaba. La consulta fallaba, Flask devolvía un 500 en HTML, y la
página mostraba «no pude cargar el billete» — que no dice nada. Ahora un error
de consulta contesta en JSON con el motivo, y la tira aguanta que la migración
todavía no haya corrido en vez de tirar la pantalla abajo.

**La película guarda el CUADRO ENTERO con todo anotado**, no el recorte del
billete. El recorte muestra el billete y esconde lo único que explica la
decisión: dónde estaban las manos, qué más había en la mesa, cuál de todas las
detecciones se eligió.

Al lado de cada imagen va el JSON de lo que pasó en ese frame: cada detección
con su caja, clase, confianza y estado; las dos manos con sus 21 puntos y su
rol; la distancia entre manos, los dos umbrales y si el gesto estaba disparado.
Los datos van aparte y no dibujados encima de la imagen — dibujarlos sería
decidir de una vez y para siempre qué se ve. La pantalla prende y apaga capas
(detecciones, manos, gesto, etiquetas), va frame por frame con las flechas y
tiene un reproducir.

**El modo, siempre a la vista en el video.** Mirando una corrida no había forma
de saber cuál estaba corriendo: la línea se dibuja siempre, y en track y gesto
no hay línea que mirar. O sea que los tres modos se veían parecido y contaban
distinto. Ahora el HUD lo dice.

**El Studio: se fue todo lo que no se usa.**

- El dibujo de zonas y el de la línea de conteo, con sus herramientas, su lista
  y sus manejadores de mouse. El modo gesto no usa ninguno de los dos: cuenta
  manos.
- La sección entera de Apariencia: veinte controles para elegir de qué verde es
  un rectángulo.
- El modo «Cada cruce de la línea» sale del selector — se calibraba con el
  dibujo que ya no está, así que ofrecerlo sería ofrecer un modo imposible de
  configurar. El detector lo sigue aceptando por `MODO_CONTEO` en el `.env`.
- «¿Qué levantar?»: el conteo de billetes es el único módulo que hay y siempre
  tiene que estar arriba. Era una casilla que nadie destildó nunca.
- «Correr de nuevo» se fusionó con **Reiniciar**, que ahora RECREA los
  contenedores. `restart` a secas reusa el contenedor: no relee el `.env`
  —docker sólo lo mira al crearlo— y con un video como fuente la corrida sigue
  donde estaba. O sea que hacía justo lo contrario de lo que se espera del
  botón. Dos botones parecidos que hacen cosas distintas son peor que uno solo
  que hace la que sirve.
- «Ver logs» y «Abrir carpeta de logs».
- El titilante de arriba de la consola: la consola ya dice todo línea por línea
  y el resultado queda en la barra de estado. Era una tercera copia, moviéndose.

Queda: Iniciar · Reiniciar · Detener · Reconstruir · Abrir web · Resetear la
base, más Contenedores (en vivo) y Consola. Y del otro lado: Fuente, Modelo y
Conteo. `source_tab.py` bajó de 1052 a 483 líneas.

- 267 tests en el detector, 60 en el Studio.

## 0.16.1

**«Reconstruir: falló (rc=1)» con la consola vacía.** Docker estaba bien. El que
se rompía era el Studio leyéndolo.

`run_stream` abría el proceso con `text=True` y sin decir en qué codificación,
así que Python usaba la del sistema — en Windows en español, cp1252 — y docker
escribe UTF-8. Mientras las construcciones venían de caché no se notaba; la
primera vez que pip bajó un paquete nuevo de verdad dibujó su barra de progreso,
que trae un guion largo (U+2501 = E2 94 81), cp1252 no supo qué hacer con el
0x81, y el hilo que lee reventó con UnicodeDecodeError.

Lo peor era cómo se veía: consola vacía y un código de error que parecía de
Docker. Estuvo latente desde el principio.

- `encoding="utf-8", errors="replace"` explícito. Un carácter partido al final
  del buffer ya no puede llevarse puesta una construcción de diez minutos.
- Si leer la salida falla igual, ahora se dice qué pasó en vez de dejar un
  `rc=1` mudo.
- **`--progress=plain` al construir.** Buildkit dibujaba barras que reescribe en
  el lugar: ilegibles en una consola que existe para leerse, y el log que
  quedaba después de una construcción fallida no servía para nada.
- Un test de caja blanca fija el `encoding`. Los tests de comportamiento pasan
  igual sin el arreglo en cualquier máquina cuya codificación ya sea UTF-8 — o
  sea, en todas menos justo en la que corre el Studio.

**Una sola distribución de OpenCV.** mediapipe depende de `opencv-contrib-python`
y el detector pedía `opencv-python`: dos paquetes peleándose el mismo namespace
`cv2` en el mismo entorno. contrib es un superconjunto, así que queda una sola.

- 257 tests en el detector, 88 en el Studio.

## 0.16.0

**Se cuenta el GESTO, no el billete.** La idea es de Valen y da vuelta el
problema entero. Los billetes van siempre de la mano que sostiene a la mano que
cuenta, y cada billete es la misma acción repetida. Entonces el evento a
detectar no es "un rectángulo cruzó una línea" —que exige identidades que duren
y un marco de referencia fijo, y no teníamos ninguno de los dos— sino "la mano
que cuenta fue a buscar otro billete".

Lo que se gana, y por qué importa cada cosa:

- **No hacen falta ids.** El evento es la mano. Que ByteTrack le cambie el id a
  un billete a mitad de camino deja de importar por completo. Ese era el
  problema original de todo el proyecto.
- **No hace falta una línea fija.** El marco de referencia es la otra mano y se
  mueve con ella: la persona puede correrse todo lo que quiera.
- **El gesto es una señal más lenta que el billete.** Un billete cruza en tres
  frames; una mano que va y vuelve dura diez o quince. A 13 fps el billete ya es
  invisible para cualquier asociación por IoU, y la mano todavía se ve.

**Medido en simulación contra el video de prueba** (26 billetes, dos tandas de
13, a 13 fps): **26/26 en las cinco semillas** y 26/26 también con el tracker
cambiando el id TODOS los frames, con el modelo equivocándose 1 de cada 2
frames, con el triple de ruido en los landmarks, y contando a 4 frames por
billete (~3 billetes por segundo). El conteo no se rompió en ninguna condición.
Lo que sí falla es la denominación: 22 a 25 de 26 correctas. **Esto arregla
CUÁNTOS, no CUÁNTO.**

Piezas nuevas:

- **`src/manos.py`** — la geometría, los roles y el disparador. Todo en unidades
  de mano: las distancias se miden en radios de la mano que sostiene, así que la
  altura de la cámara deja de ser una calibración. Sin mediapipe adentro a
  propósito: las manos entran como listas de puntos, y toda la lógica se prueba
  sin cámara, sin modelo y sin GPU.
- **Quién sostiene no se decide por la etiqueta izquierda/derecha.** Hay gente
  zurda, y mediapipe da vuelta esa etiqueta sola cuando ve media mano — un rol
  que se da vuelta a mitad del conteo parte el arqueo al medio sin avisar. Se
  decide mirando: la mano que sostiene el fajo se queda casi quieta. Una vez
  fijado no cambia más, y se puede dar vuelta a mano desde el Studio.
- **El disparador es un Schmitt con tiempo muerto**, y las tres partes hacen
  falta: dos umbrales (con uno solo, una mano temblando en el borde dispara una
  vez por frame: cincuenta billetes donde hay uno), disparo al ENTRAR (el
  billete se agarra una vez, no una vez por frame) y refractario (sin él, un
  frame perdido parte un gesto en dos billetes).
- **El billete se elige desde las PUNTAS de los dedos**, y la distancia se mide
  contra el rectángulo del billete y no contra su centro: el dedo lo toca en el
  borde, y contra el centro un billete grande queda "lejos" justo cuando se lo
  está sacando del fajo. De los que están cerca gana el más grande, que es el
  que se está separando; los que asoman por debajo aparecen como recortes
  chicos. No resuelve la oclusión, pero la ordena bien en el caso que importa.
- **El billete se lee DESPUÉS del gesto.** En el momento de agarrarlo la mano lo
  tapa; un par de frames más tarde ya está separado del fajo y es cuando mejor
  se ve.

**Y el debugger.** `src/frames.py` guarda TODOS los frames de la vida de cada
billete, no sólo el mejor, con la caja de la detección relativa a su propio
recorte. La web tiene `/billete/<id>`: frame por frame con flechas, la detección
pintada encima, y en castellano por qué se contó. Es lo que contesta "¿por qué
contó ESTE billete?", que es la pregunta que aparecía cuando algo salía mal y el
sistema no sabía contestar.

- `src/voto.py`: el voto de denominación y el consenso de serie salieron de
  `lineas.py` a un módulo compartido. Estaban a punto de quedar duplicados en
  dos contadores, y eso es un arqueo que cambia según el modo sin que nada avise.
- Tercer modo en el Studio, con la mano que sostiene como control aparte.
- Migración `2026-09-19_tira_de_frames.sql`, idempotente.
- mediapipe en requirements; el Dockerfile baja el modelo de manos al construir.

- 257 tests en el detector, 80 en el Studio.

## 0.15.0

**El conteo de billetes arrancaba y se apagaba solo.** Y el log no decía por
qué: se veía la sesión abriéndose, el encabezado de la corrida, la sesión
cerrándose por el `finally`… y nada más. Ni el error ni el pie de corrida.

El error era chico y estaba escondido: `ContadorPorLinea` no tenía
`fragmentos_descartados` ni `parpadeos`. Los dos son del modelo por track —un
fragmento es «el mismo billete con dos ids», un parpadeo es «un track más corto
que el umbral»—, así que al escribirlo por línea no tenía sentido ponerlos. Pero
el que escribe `status.json` los pide UNA VEZ POR SEGUNDO sin mirar el modo, así
que el detector reventaba con un AttributeError al segundo de arrancar, en cada
corrida en modo línea. Por eso las corridas #57 y #58 no tienen ni una línea de
«frame N»: no llegaron.

- Los dos agregadores exponen lo mismo, y hay **un test que los ata**: run.py
  elige uno por el modo y después le pide los contadores sin volver a preguntar
  cuál eligió.
- **Los errores no atrapados van al archivo de log.** Un error no atrapado lo
  imprime Python por su cuenta y no pasa por el logger: quedaba sólo en la
  salida del contenedor. Ahora el traceback va a `detector.log`, que es donde se
  lo busca.
- **Un archivo de video que no existe se dice.** Antes `is_stream` era
  `not os.path.isfile(...)`, así que una ruta que no existía —una mayúscula de
  más, un video renombrado— pasaba por «stream» y el detector se quedaba
  reconectando a un archivo. Ahora se mira el esquema (`rtsp://`, `http://`…),
  y si falta el archivo se dice y se listan los videos que SÍ están al lado.
  Windows no distingue mayúsculas y Linux sí, así que un video que abre en la PC
  puede no existir adentro del contenedor.
- **`scripts\porque_se_apago.bat`**: baja la salida del contenedor, el estado y
  el código de salida a `data\log\docker_bill-counter.log`. Sirve con el
  contenedor ya muerto.

**Limpieza de lo que no se usa más.** Nada de esto estaba en duda por la línea:
no lo usaba nadie.

- Borrados del detector: `--target-class`, `--headless` y la ventana de OpenCV
  (adentro del contenedor no hay pantalla), `--save-video`, `--max-frames`, y
  sus variables en el compose y el entrypoint.
- Borrados de la geometría: `to_px` y `point_in_zone`, de cuando las zonas eran
  rectángulos.
- Borrado del Studio: `docker_available`, que en su propio docstring decía que
  la UI no lo usaba.
- Imports y variables sin usar en cinco archivos. El repo queda limpio de
  pyflakes.

**El config ya puede describir el sistema que hay.** Tenía `frames_minimos`,
`cerrar_despues_de` y `descartar_fragmentos` —las tres del modelo viejo— y ni el
modo de conteo ni la línea.

- `[conteo] modo`, `ventana`, `ventana_previa`, `voto_minimo`, y la sección
  `[linea]` entera.
- Fuera `distancia_mismo_objeto` (era del criterio de fragmentos viejo, que
  reemplazó `edad`) y `denominaciones` (la versión en config de
  `--target-class`).
- Valida **modo línea sin línea dibujada**, que es el error que peor avisa: el
  detector arranca, mira y no cuenta nada, igual que si la cámara estuviera mal
  puesta.
- Un test ata el default de `conteo.modo` al de `--modo` en run.py: los defaults
  del config son lo que pasa cuando uno no dice nada, así que si no coinciden,
  el config miente.

**En el Studio, «Frames mínimos» y «Cerrar tras» se apagan en modo línea.** Los
dos cuentan frames del mismo id, que es justo lo que la línea dejó de necesitar.
Se apagan en vez de esconderse: el hueco no se explicaría solo, y dejarlos
prendidos es peor —se toca un número, no cambia nada, y no hay forma de saber si
el sistema lo ignoró o si nunca sirvió para esto.

**`scripts\reporte.bat` ya no vuelca los secretos.** Volcaba el `.env` entero,
con la clave de la web, el token de la API y la `SECRET_KEY`, en un archivo
hecho para mandarse.

Dos tests dependían de correr como un usuario sin permisos (escribían en
`/no/se/puede/escribir/aca`, que como root se crea sin drama). Ahora usan una
carpeta colgada adentro de un archivo común, que falla con cualquier usuario.

- 209 tests en el detector, 73 en el Studio.

## 0.14.2

**La línea seguía sin verse al dibujarla.** El 0.14.1 hizo que la dibujara el
detector, y con eso no alcanza: la línea se calibra justo cuando el video está
QUIETO —el archivo que terminó, el detector apagado, el contenedor todavía sin
recrear—, y sin frames nuevos no hay nada donde dibujar. El segundo click
guardaba la línea y borraba la goma elástica, así que lo último que pasaba en
pantalla era que desaparecía.

- **El Studio dibuja la línea guardada**, punteada y con las dos puntas
  marcadas. Es distinto del trazo lleno del detector a propósito: si las dos no
  coinciden se ven las dos, y eso avisa que el detector todavía no releyó la
  calibración.
- **La flecha del sentido también se dibuja en el Studio**, con la misma cuenta
  que `linea_cfg.flecha_px`. Hay un test que ata las dos: si se separan, el
  Studio mostraría el sentido al revés que el video y no habría forma de saber
  cuál de los dos miente.
- Al guardar aparecen **las tres confirmaciones**: el trazo, la fila con el
  botón de borrar, y el archivo. Antes sólo pasaba la última.
- La ayuda avisa **«ya hay una línea»** en vez de invitar a dibujar una como si
  no hubiera ninguna.
- *Dar vuelta el sentido* repinta en el acto.

Arreglado también un test que dependía del `.env`: daba por sentado que el modo
guardado era `track`, así que empezó a fallar el día que el modo pasó a `linea`.

- 198 tests en el detector, 69 en el Studio.

## 0.14.1

**La línea se dibujaba bien y no se veía.** El Studio la guardaba correctamente
—estaba en `zones.json`— pero nadie la dibujaba: el Studio no muestra lo
guardado a propósito (para no duplicar lo que dibuja el detector) y el detector
sólo la dibujaba en modo línea. Con el modo en `track`, dibujarla no producía
ningún cambio en la pantalla, que es indistinguible de que no funcione.

- **El detector dibuja la línea siempre**, y cuando no la está usando la pinta
  apagada con el cartel «dibujada, pero el detector cuenta por track».
- **Goma elástica** entre el primer click y el segundo: se ve para dónde va.
  Antes el primer click no dejaba ninguna marca de lo que estaba pasando.
- **El modo de conteo pasó al Studio**, en «Conteo» → *Un billete es:*. Dibujar
  la línea no sirve de nada si el detector sigue contando por track, y esa
  decisión estaba escondida en el `.env`.
- Los billetes **pasan de gris a verde al cruzar** (ya estaba en el modo línea;
  lo que faltaba era poder entrar al modo).

**`docs/ELEMENTOS.md`**: inventario de todas las piezas de la detección, con qué
hace cada una y si la línea la deja sin trabajo. Son ~500 líneas para borrar, y
casi todas existen para sostener que un track estable es un billete.

- 198 tests en el detector, 59 en el Studio.

## 0.14.0

**Vuelve la línea de conteo, y con ella cambia el modelo entero.** Se había
sacado cuando un billete era «un track estable»; ahí no aportaba nada. Ese
modelo se cayó contra los datos: el detector encuentra los billetes bien
—demasiado bien, le reconoce un $500 por una esquinita que asoma detrás de
otro— y lo que falla es la **identidad**. Pasa una mano y el track cambia de id;
se reordena el fajo y un billete tapado aparece como nuevo; un id se queda
pegado a un lugar de la mesa por donde pasan dos billetes distintos y el voto
sale partido al medio.

Las tres son la misma pregunta mal planteada. *«¿Este objeto es el mismo de
antes?»* hay que contestarla durante toda la vida del billete, y cuanto más
dura, más chances de equivocarse. La línea la cambia por *«¿algo cruzó por acá
recién?»*, que sólo necesita saber dónde estaba ese algo **un frame antes**. La
identidad pasa de global a local, y local es lo único que se puede resolver bien.

Y el orden se invierte: el **cruce decide cuándo** se cuenta, y los frames de
alrededor deciden **qué** es.

- **No se usa el id del tracker.** Se probó y se perdían billetes: si el id
  cambia *justo* mientras el billete cruza, el id nuevo no tiene posición
  anterior contra qué comparar y el cruce se vuelve invisible. En su lugar, cada
  frame se asocian las detecciones con las del anterior **por cercanía**. No es
  un tracker peor: es exactamente el pedacito de tracking que hace falta.
- **Banda muerta** a cada lado de la línea. Un billete apoyado justo encima
  tiembla un píxel: sin banda, cada temblor es un billete. Y el que de verdad
  pasa sale de la banda del otro lado y se cuenta una vez.
- **Sentido**, con una flecha dibujada sobre el video. Un billete que va y
  vuelve cruza dos veces; sin sentido, mover el fajo para atrás sumaría de
  nuevo. La flecha no es decoración: el sentido es un número en un archivo y sin
  verlo la mitad de las veces está al revés.
- **En el Studio**: una tercera herramienta al lado de Rectángulo y Polígono.
  Dos clicks y listo, más un botón para dar vuelta el sentido.
- Convive con el modo anterior (`MODO_CONTEO=track|linea`, arranca en `track`)
  para poder correr los dos sobre el mismo video y comparar.

**Medido en simulación** contra el video real (26 billetes, dos tandas de 13),
con el tracker cambiando ids y el modelo equivocándose:

| escenario | contados |
|---|---|
| normal | 26 / 26 |
| el tracker cambia el id 1 de cada 3 frames | 26 / 26 |
| **el tracker cambia el id EN CADA FRAME** | **26 / 26** |
| el modelo se equivoca 1 de cada 3 frames | 26 / 26 |
| manos rápidas | 26 / 26 |

Y los dos límites que sí tiene, medidos: si la mano mueve el billete más de
0,25 del cuadro por frame (≈2 m/s a 12 fps) deja de asociarse y se pierde; y si
hay billetes **pegados al que cruza**, cruzan con él y se cuentan. La línea hay
que ponerla donde pase el billete solo.

- 198 tests en el detector, 51 en el Studio. Los tres casos que rompieron el
  modelo anterior están escritos como test, tal cual pasan frente a la cámara.

## 0.13.0

**Gana el track más viejo, y punto.** Se midió contra la misma corrida: `largo`
y `edad` dieron **exactamente lo mismo**, billete por billete (corridas #53 y
#54: 25 billetes, 3 fragmentos, 3 rápidos, 12 votos flojos en las dos). Cambiar
no costó nada, y de paso se fue el agujero del criterio viejo —dos tracks de
largo parecido contaban dos veces— y quedó destrabado poder decidir sin esperar
a que el track termine.

- Se borró el switch entero: `CRITERIO_FRAGMENTO` del compose, del entrypoint,
  del `.env` y el selector del Studio. Un parámetro con una sola respuesta
  correcta no es un parámetro, es una pregunta que alguien va a contestar mal.

**`scripts\verdad.bat`: compara la última corrida contra lo que de verdad hay
en el video.** «Contó 25» no dice nada solo; «contó 25 y tenía que contar 26, y
además inventó dos $200 y perdió tres $500» dice exactamente dónde mirar. Lo
esperado se edita arriba de `verdad.sql`. Incluye los billetes **en orden de
aparición** (por `video_frame`, no por cuándo se cerró el track), para poder
comparar contra el orden real del video y ver *cuál* billete salió mal.

## 0.12.0

**El muro es el feed.** Decía «72 billetes hoy» arriba y mostraba 24 — dos
números distintos para la misma cosa, en la misma pantalla. Ahora están todos:
el muro scrollea, y al llegar al fondo pide los siguientes.

- **Se fue la tira de «últimos contados»**: era la misma información dos veces.
  Los últimos contados son, simplemente, los de arriba del feed.
- **Se fue el video en vivo de la web** — y con él 222 líneas de una página que
  el Studio ya hacía mejor, más grande y con el dibujo de zonas encima. Las
  rutas `/stream` y `/snapshot` quedan: son las que consume el Studio.

**Optimizado donde importaba**: el muro **ya no se redibuja entero** en cada
refresco. Rehacer el `innerHTML` cada dos segundos descarta y vuelve a pedir
todas las imágenes, corta la animación del que acaba de llegar y tira el scroll
al principio. Ahora los que llegan se insertan adelante y los viejos se agregan
atrás; hay un test que marca un nodo y verifica que sobreviva al refresco.

- Las columnas las calcula el navegador (`auto-fill`), no javascript en cada
  `resize`.
- Un solo listener de click para todo el muro, en vez de uno por tile.
- Techo de 600 tiles en el DOM; más atrás se vuelven a pedir.
- Con la pestaña de fondo no se pide nada: el timer igual dispara, y pedir cada
  dos segundos algo que nadie mira es gasto puro, también del lado del server.
- La API acepta `hasta=` además de `desde=`, para ir hacia atrás sin traer todo.

**A3c queda detrás de un switch** (`CRITERIO_FRAGMENTO=largo|edad`), y escribir
los tests destapó algo que no esperaba: **el criterio de siempre tiene un
agujero**. El descarte se decide cuando el track CIERRA, comparando los frames
que cada uno lleva *en ese momento* — no los que va a terminar teniendo. Y el
track que nació primero es también el que cierra primero: si todavía no es el
más largo no descarta a nadie, y cuando cierra el otro, el primero ya no está
entre los abiertos. Dos filas para un billete.

`edad` no tiene ese problema —la edad es definitiva desde el primer frame— y
recuerda los últimos 64 emitidos para reconocer un fragmento cuyo original ya
cerró. Con una prueba de convivencia, para no descartar billetes apoyados
*después* en el mismo punto de la bandeja.

- `largo` sigue siendo el default: hay que medirlo contra una corrida real
  antes de cambiarlo.
- **Se elige desde el Studio**, en «Conteo» → *Si dos detecciones se pisan*.
  Va como lista y no como texto libre: son dos opciones, y escribirlas mal
  dejaría al detector con el criterio de siempre sin avisar. Debajo, una línea
  que dice **qué hace** cada una — la diferencia no se adivina del nombre y
  elegir mal cambia cuántos billetes se cuentan.
- 207 tests, entre ellos dos que dejan el agujero de `largo` escrito a la vista.

## 0.11.0

**Los logs van a un archivo.** `docker compose logs` muestra lo último y se
pierde al recrear el contenedor, y la pregunta sobre una corrida llega siempre
*después*. Ahora el detector y la web escriben además a `data\log\`, con
rotación por tamaño, y se pueden abrir, buscar, comparar y mandar.

**Y cada corrida deja su marca.** Al arrancar, el detector escribe un encabezado
con el número de corrida y toda su configuración; al terminar, un pie con lo que
contó y **el rango de ids**:

```
======================================================================
 CORRIDA #12
  fuente         = /data/ejemplo.mp4      voto minimo    = 70%
  frames minimos = 5                      snapshots      = /data/snapshots
----------------------------------------------------------------------
 FIN DE LA CORRIDA #12
  billetes       = 26  (ok=0  dudosos=3  ilegibles=23)
  ids            = 1184..1209
  snapshots      = 26 en disco  |  26 filas en la base
```

Eso es lo que permite hablar de *una* prueba sin borrar la tabla antes: «la
corrida 12 contó 26 billetes, del 1184 al 1209» se verifica mirando la base. El
reporte ahora trae **las últimas 8 corridas** con sus ids, total, dudosos y
cobertura de fotos.

- **`count_sessions` se queda.** El plan decía sacarla y discriminar por fecha;
  las pruebas mostraron lo contrario — en un día de pruebas hay quince corridas
  y la fecha no las separa.

**Dos botones nuevos en el Studio**, para que probar no cueste una vuelta de
comandos a mano:

- **Correr de nuevo**: recrea el contenedor del detector y nada más
  (`--no-deps`, así no puede tirar abajo la base). *Reiniciar* no servía: reusa
  el contenedor y, con un video como fuente, la corrida sigue donde estaba en
  vez de empezar de nuevo.
- **Resetear la base**, con confirmación **escrita**. Un sí/no se contesta sin
  leer — el dedo llega al botón antes que los ojos al texto. Hay que escribir
  BORRAR. Borra billetes, lecturas, fotos y corridas; no toca denominaciones,
  zonas ni cámaras, y **nunca** usa `down -v`. Opcionalmente borra también los
  JPEG de `data\snapshots`, que si no quedan como fotos de billetes que ya no
  existen.
- Y un **Abrir carpeta de logs**, que abre `data\log` en el explorador.

- 193 tests, 42 de ellos abriendo la ventana del Studio de verdad.

## 0.10.0

**La web dejó de ser un video y pasó a ser el registro.** Antes mostraba el
video en vivo; ahora muestra los billetes que el detector **ya contó**, con la
foto de cada uno, en tiempo real. La diferencia importa: el video muestra lo que
está pasando, el muro muestra lo que quedó **registrado**, que es lo que después
hay que poder defender cuando la caja no cierra.

- **Muro de billetes** que se acomoda solo al tamaño de la ventana, con el
  último contado entrando con un flash: se ve *llegar* cada billete.
- **Tira de clips en el borde**, con los últimos 60, para recorrer hacia atrás
  sin perder el muro de vista.
- **Modal al clickear**: la foto grande, importe, hora, zona, frames, confianza,
  voto, serie y estado. Si el voto quedó abajo del 70%, el dato se pinta y una
  nota explica **por qué** hay que mirar ese billete. Se navega con las flechas.
- **Arriba**: billetes de hoy, total contado, cuántos hay para revisar, y si el
  detector está contando o detenido.
- La página pide **sólo lo nuevo** en cada refresco (por id). Con mil billetes
  por día, traer la lista entera cada dos segundos serían megabytes por minuto.
- El video en vivo sigue estando, en `/vivo`: para dibujar una zona hay que ver
  la cámara.
- Mismo lenguaje visual que inteliax-web —colores, tipografía, sidebar, modal,
  la persiana del login— con un signo de peso en lugar del logo.

**La web ya no está abierta.** Mostraba cuánta plata se contó y fotos de los
billetes a cualquiera que llegara al puerto.

- Login «¡Bienvenido a BillCount!» con usuario y clave del `.env`, sesión por
  cookie firmada, y comparación en tiempo constante (comparar strings corta en
  la primera letra distinta, y esa diferencia alcanza para adivinar la clave
  letra por letra).
- El **Studio entra con un token**, no con usuario y clave: no es un navegador,
  no tiene dónde escribirlos. Lo lee del mismo `.env`. Si no hay token, la
  calibración queda abierta y **la web lo dice fuerte en el log** en vez de
  cerrarle el Studio a alguien sin explicar por qué.
- Las APIs devuelven **401 y no un redirect**: un redirect le entrega al
  javascript el HTML del login con código 200, y el error aparece después, en
  otro lado, como un JSON que no parsea.

**Un bug que el reporte destapó**: los 24 snapshots de la última corrida se
escribieron en disco pero **ninguno llegó a la base**. El sha256 iba en hex (64
caracteres) contra una columna `BINARY(32)`, MySQL rechazaba la fila con «Data
too long», y como la foto es best-effort el error se tragaba fila por fila. Ya
va el digest crudo, se valida el largo antes de insertar, y el detector avisa al
terminar si quedaron fotos sin fila. Best-effort quiere decir que un error no
puede voltear el conteo, **no** que el error se pueda perder.

- `limpiar_conteos.bat` también borra los snapshots: si no, quedan fotos de
  billetes que ya no existen en la tabla.
- 27 chequeos nuevos sobre la web (login, sesión, token, API, imágenes,
  recorridos de `..`, base caída), corridos contra la app de verdad.

## 0.9.0

**El voto de la denominación tiene que ser claro.** `denom_conf` dice lo seguro
que estaba el modelo en cada frame, que es otra cosa: un billete puede tener 85%
de confianza promedio y aun así haber salido $1.000 en la mitad de los frames y
$2.000 en la otra mitad — el modelo muy seguro, dos veces, de cosas distintas.
Ahí es donde se cuela un error de mil pesos.

Ahora, si la clase ganadora no llega al **70%** de los votos del track, el
billete **se cuenta igual** —el billete existe— pero queda marcado `dudoso`, y
el porcentaje se guarda en `bills.denom_votes` para poder ajustar el umbral
mirando datos en vez de a ojo. `VOTO_MINIMO=0` lo apaga para medir cuántos hay.

**Snapshot de cada billete contado.** La tabla dice «un $10.000 a las 14:32»; el
snapshot es lo que permite **mirarlo**. Sin eso, cuando la caja no cierra la
única respuesta posible es «el sistema dice que sí», que no le sirve a nadie.

- Se guarda el **mejor frame** de cada billete (el de mayor confianza) mientras
  está en cuadro, porque cuando el track se cierra y se escribe la fila el
  billete ya no está y no hay nada que recortar.
- Van a `data\snapshots\AAAA-MM-DD\<id>.jpg`, con la fecha adelante: mil
  billetes por día en un solo directorio plano se vuelve imposible de abrir en
  unos meses. El archivo se llama como el id del billete, así la foto y su fila
  se encuentran sin ninguna tabla de por medio.
- **En la base no queda ninguna imagen**, sólo la ruta, el sha256 y el tamaño.
  Y ningún dato personal: el frame va al dueño y el dueño reconoce.
- **Una foto que falla nunca se lleva puesto un billete.** Primero la fila,
  después la foto; si la base estaba caída y el billete quedó en el buffer, no
  se escribe una foto huérfana. Hay un test de integración que corre la función
  `persist` real contra dobles para verificar justo eso.

**Un hallazgo revisando el config**: a las zonas les faltaba el `id` permanente
que sí tenía el detector, así que renombrar una zona en el archivo la hubiera
convertido en otra. Ahora lo lleva, se deriva del nombre cuando no está, y la
validación detecta dos nombres distintos que dan el mismo id («Caja N° 1» y
«Caja N 1»), que es la forma silenciosa de mezclar los totales de dos puestos.

- En el reporte: **por zona**, **denominación dudosa** (ordenada por voto, con
  el snapshot al lado) y **cobertura de snapshots** en MB.
- 183 tests.

## 0.8.0

**Zonas poligonales y varias a la vez.** Una bandeja apoyada en diagonal, o una
mesa con una esquina ocupada por el monitor, no es un rectángulo: forzarla a
serlo obliga a elegir entre dejar billetes afuera o media oficina adentro. Ahora
la zona es un **polígono** de los puntos que hagan falta, y el rectángulo pasó a
ser el caso de cuatro puntos — una sola forma que mantener, probar y explicar.

Y se pueden dibujar **varias**. Cada billete queda asociado a la zona donde se
contó, que es lo que después permite separar los totales por puesto: con una
sola caja, dos empleados contando en la misma mesa son un solo número.

- **En el Studio**: «Rectángulo» sigue siendo arrastrar, «Polígono» es click por
  vértice y se cierra con doble click o click derecho (Escape descarta). Cada
  zona tiene su nombre editable y su botón de borrar, y todo se guarda solo.
- **La zona tiene un id permanente, aparte del nombre.** Renombrar «bandeja» a
  «caja 1» no puede partir el historial en dos zonas que son la misma: sin un id
  aparte, eso es exactamente lo que pasa y ningún total por zona vuelve a cerrar.
- **Tabla `zones` y `bills.zone_id`** (migración `2026-09-15_zonas.sql`). Las
  zonas se crean solas al aparecer: al revés que las denominaciones, una zona
  nueva no cambia ningún total, sólo agrupa.
- **La zona del billete se vota**, igual que la denominación. Un billete apoyado
  sobre el borde entra y sale mientras la mano lo acomoda; quedarse con el
  último frame lo mandaría a donde justo estaba cuando la mano se fue.
- **El oscurecido de afuera se hace con UNA máscara para todas las zonas.** Con
  dos zonas, oscurecer dos veces dejaría la intersección el doble de oscura —
  un dibujo que miente sobre dónde se cuenta.
- **Si todavía no llegó video, el Studio lo dice** en vez de dejarte arrastrando
  el mouse sin entender por qué no pasa nada.
- El formato viejo de `zones.json` se sigue leyendo: una calibración que ya
  estaba hecha y andando no se pierde por cambiar el formato.

**Un archivo de configuración portable** (`billcount.example.toml`). Todo lo que
hoy está partido en `.env`, `zones.json` y `estilo.json` en un solo archivo con
comentarios, para configurar en una máquina y mandarlo a otra.

- **No lleva secretos adentro, a propósito.** Ni la URL de la cámara ni la clave
  de la base: el archivo está hecho para mandarse, y una URL de RTSP lleva
  usuario y contraseña. En su lugar va el NOMBRE de la variable de entorno donde
  vive el secreto. Hay tests que comprueban que una URL no pueda colarse.
- `scripts\migrar_config.bat` lo arma a partir de lo que ya está configurado y
  andando. No toca nada de lo viejo.
- Validación que dice **por qué** importa cada problema, y todos juntos en vez
  de uno por vuelta.
- **Todavía NO está enganchado al detector**, a propósito: así se puede revisar
  el formato sin tocar lo que hoy cuenta bien.

**El texto del overlay ya no deja sombra.** Se dibujaba DOS VECES —una en negro
más grueso, de borde, y otra encima con el color— y el avance de cada glifo en
OpenCV cambia con el grosor, así que las dos pasadas se separaban una fracción
de píxel **por letra**: al final del renglón quedaba una sombra corrida a la
derecha. Ahora es un solo trazo, con un recuadro oscuro opcional detrás
(`label_fondo`, 0 = ninguno), y un test cuenta los trazos: un texto = un
`putText`.

- `scripts\snapshot.bat` guarda el frame **tal cual lo dibujó el detector** en
  `reportes\frame.jpg`. Una captura de pantalla pasa por el escalado de Tk y el
  de Windows, así que no sirve para decidir de dónde viene algo que se ve raro.
- 146 tests, 36 de ellos abriendo la ventana de verdad.

## 0.7.0

**Tres estados, y el valor va escrito.** Antes el color decía la denominación y
el estado a la vez, así que había que acordarse de seis colores para leer una
sola cosa. Ahora el color dice UNA cosa — en qué parte del conteo está el
billete — y el valor va como texto arriba del recuadro:

- **GRIS + contador** (`$10.000  3/7`): lo estoy viendo, todavía no lo conté.
- **VERDE**: contado, entra en el total.
- **ROJO**: descartado — hoy eso significa fragmento, el mismo billete con dos
  ids de ByteTrack.

El contador es la parte importante: dice cuánto le falta. Un billete que se
queda en `1/7` y desaparece no fue un error del sistema, fue una mano rápida.

- **El "fondo negro raro" de los textos era un contorno fijo** de 2 px que se
  dibujaba siempre. Ahora es `label_outline` y se puede poner en 0.
- **"zona de conteo" aparecía dos veces**: el detector la dibuja sobre el video
  y el Studio la volvía a dibujar encima, corrida unos píxeles. Ahora el Studio
  sólo dibuja el rectángulo mientras se arrastra el mouse; lo que se ve fijo es
  siempre lo que el detector tiene cargado de verdad.
- **El HUD mide el ancho del texto** con `getTextSize` en vez de estimar 8 px
  por caracter, que se pasaba de largo con las líneas más largas.
- **La pestaña "Configuración" ya no existe.** Todo lo que se toca —fuente,
  modelo, parámetros de conteo, apariencia— está en "Fuente y prueba", al lado
  del video: cambiar un color sin ver el video es cambiarlo a ciegas.
- **Eliminada la muestra de cómo se va a ver.** Nunca se pareció al resultado.
  El video ES la muestra.
- **Al cerrar el Studio se guarda lo que estaba pendiente** y se cortan los
  hilos de red de los preview. El autoguardado espera 700 ms después de la
  última tecla; cerrar dentro de esa ventana perdía el cambio en silencio.
- **La sección de apariencia ya no queda en un cartel de error** cuando el
  detector todavía no contesta: dibuja los controles con los valores de fábrica,
  **desactivados**, y se activa sola cuando el detector aparece. Desactivados a
  propósito — si se pudieran tocar sin conexión, el primer cambio después le
  escribiría los valores de fábrica encima de los suyos.
- Eliminado `close_track()`, que era del modo línea, y los comentarios que
  todavía hablaban del autocalibrado.
- **Contador de billetes «demasiado rápidos»**, el agujero que dejaban los tres
  estados: un billete que se va antes de llegar al umbral no se cuenta, y como
  se fue en gris tampoco se ve en rojo. Desaparecía sin avisar. Ahora va en el
  panel al lado de los fragmentos: si ese número sube, la mano va más rápido de
  lo que el sistema aguanta.
- **Test de humo de la ventana**: abre el Studio de verdad y lo cierra. Ningún
  test de lógica agarra un widget colgado del padre equivocado ni una pestaña
  borrada a medias; eso sólo aparece al construir la ventana.
- 66 tests, entre ellos uno que prueba que **ningún track desaparece en
  silencio**: todo track que abre ByteTrack termina en exactamente uno de los
  tres contadores (contado, fragmento, demasiado rápido).

## 0.6.0

**El overlay se dibujaba sobre el frame de 4K y se publicaba achicado 4 veces.**
Por eso los recuadros se veían finitos: un grosor de 2 px terminaba en 0,5.
Ahora se achica PRIMERO y se dibuja después — 2 px son 2 px de los que se ven, y
dibujar sobre 960 en vez de 4K es varias veces más barato.

- **Video fluido**: se publican todos los frames (antes 1 de cada 3) y a 960 px
  (antes 4K). El JPEG pesa ~10× menos: más barato de codificar, de transferir y
  de decodificar.
- **El preview se veía diminuto**: en Tk, `bind()` REEMPLAZA el handler anterior.
  La pestaña 2 ataba su propio `<Configure>` al canvas y dejaba al preview sin
  medirse, clavado en 480×270. Ahora se mide en cada frame.
- **El panel derecho quedaba cortado**: con `pack`, el que se empaqueta primero
  reserva su espacio. Iba después del panel con `expand=True`, que se comía todo.
- **La muestra de colores es 1:1 con el video**: un billete a tamaño real sobre
  un recorte del frame, con la escala de texto de OpenCV convertida a puntos de
  Tk. La anterior dibujaba seis cajas apretadas con el texto a un tamaño
  inventado y no se parecía en nada al resultado.
- **La distancia para detectar fragmentos ahora es relativa al tamaño del
  billete.** Con el umbral fijo de 0,12, dos $500 apoyados uno al lado del otro
  quedaban a 0,117 y se descartaban como fragmentos: en una corrida real
  faltaban 4 de 10 billetes de $500.
- **Estado por contenedor**: cada uno dice lo suyo, con un girito y
  "levantando…" / "apagando…" mientras cambia.
- La zona de conteo se guarda sola al soltar el mouse. Sin botón.
- **Eliminado el autocalibrado** y todo lo que quedó sin uso: `calibracion.py`,
  `/api/calibracion`, sus tests, y las secciones de `analisis.sql` que existían
  solo para buscar el umbral. El detector descarta fragmentos por su cuenta.
- 52 tests.

## 0.5.0

**El umbral de frames deja de ser la defensa principal.** No se puede calibrar
bien: depende de los fps, de la velocidad de las manos y de si la persona se
frenó a mirar algo. Ahora el detector descarta fragmentos **billete por
billete**: un track que está en el mismo lugar, al mismo tiempo y con la misma
denominación que otro más largo es el mismo billete con dos ids de ByteTrack.
Cuesta recorrer ~8 tracks abiertos al cerrar un billete. `MIN_FRAMES` baja a 3 y
queda solo como red contra ruido.

- Studio mucho más rápido: la decodificación y el escalado del JPEG pasaron al
  hilo de red. Antes se hacían en el hilo de la interfaz, 15 veces por segundo
  sobre 4K, y por eso se trababa toda la ventana.
- Un solo video, no dos: solo transmite la pestaña visible.
- La muestra de colores usa **un frame real de la cámara** de fondo, con las
  cajas a escala real (28% del ancho, relación 155:65). Ajustar un grosor sobre
  un rectángulo gris y descubrir después que en el video se ve finito era perder
  el tiempo dos veces.
- **Todos** los campos del estilo son editables, y la pantalla se genera sola a
  partir de lo que devuelve la API: un campo nuevo aparece sin tocar la UI, y es
  imposible que quede uno afuera por olvido.
- Panel de colores con scroll (antes no entraba sin maximizar).
- Indicador de estado de los contenedores: círculo verde creciendo al levantar,
  ámbar achicándose al apagar, con texto.
- `/snapshot`: un frame suelto, para la muestra.
- Se acabaron los botones de guardar en las dos pestañas: todo automático, con
  un único "Aplicar al detector" que aparece solo cuando hace falta.
- 58 tests.

## 0.4.0

- **Pestaña 3 · Configuración**: todos los parámetros del detector en un solo
  lugar, con valores en vivo al lado.
- **Autocalibrado de MIN_FRAMES**. El umbral no es una constante del software:
  depende de la cámara, de los fps y de cómo se mueven las manos. Ahora se mide
  sobre los billetes ya contados, detectando *fragmentos* (un mismo billete con
  dos ids de seguimiento a la vez). Cuando los rangos se pisan lo dice en vez de
  inventar un número preciso.
- **`bills.pos_x` / `pos_y`**: la posición del billete en el cuadro. Es lo que
  permite distinguir "dos $500 juntos en la mesa" de "un $500 con dos ids".
  Sin ella el autocalibrado marcaba de más. Incluye migración.
- **Colores configurables**: por denominación y por estado del billete
  (acumulando · dudando · contado · confirmado · dudoso), más grosores y textos.
  Se guardan en `estilo.json` y el detector los relee solo — el cambio se ve en
  el preview al instante, sin reiniciar.
- **Progreso en vivo sobre cada caja** (`8/15`): se ve cuál track nunca llega al
  umbral (un fragmento) y cuál lo pasa holgado.
- La web accede a la base (para el autocalibrado y, más adelante, el dashboard).
- **Corregido**: un billete sin denominación se guardaba como "serie ilegible",
  escondiendo lo importante — que no suma a ningún total. Ahora es siempre
  `dudoso`.
- 53 tests (27 detector · 17 Studio · 9 web).

## 0.3.0

- **Modelo de billetes cargado**: `models/billetes.pt` (mAP50 0,968) y puesto por
  defecto. Botón *Cargar modelo…* en el Studio para traer cualquier `.pt`.
- **`denominations.code` alineado con las clases del modelo** (`ars_200` → `200`).
  Sin esto cada billete se guardaba sin importe y como dudoso. Incluye migración
  para bases ya inicializadas (`scripts/migrar.bat`).
- **Eliminados** la línea de cruce, la zona de origen y la dirección: del
  detector, de la web y del Studio. Descartados en el plan por describir un
  objeto que viaja, no un billete apoyado.
- **B0 resuelto**: 5,70 px/mm sobre el dataset real, la serie se lee.
- Preview: backoff exponencial en la reconexión del stream (antes lanzaba ~15
  hilos por segundo con la web caída) y mensajes que distinguen "no hay web" de
  "el detector no publica".
- `scripts/diagnostico.bat`: recorre la cadena del preview y dice dónde se corta.

## 0.2.0

Fuente, calibración y preview.

- **Zona-máscara**: rectángulo que limita dónde se cuenta. Lo de afuera se
  descarta antes del agregador.
- **Modo línea**: el cruce decide cuándo cerrar el billete; el agregador sigue
  decidiendo qué es (denominación votada, serie por consenso).
- `src/zones.py` — calibración en coords normalizadas, con recarga en caliente
  por mtime: se recalibra sin reiniciar el detector.
- `src/publisher.py` + `src/overlays.py` — el detector publica el frame anotado
  (escritura atómica) a un volumen compartido.
- Web: `/stream` (MJPEG), `/api/zones`, `/api/status` y la página de
  calibración. Importa el módulo de zonas del detector, sin duplicar el formato.
- BillCount Studio, pestaña *2 - Fuente y prueba*: elegir video o RTSP, elegir
  modelo, modo y parámetros, preview en vivo y dibujo de zona y línea.
  Pillow es opcional: sin él todo lo demás funciona.
- `WEB_PORT` configurable (default **8001**): el proyecto de cafés usa el 8000 y
  el puerto del host es global a la máquina.
- 50 tests (33 del detector, 17 del Studio).

## 0.1.0

Infraestructura base.

- `docker-compose.yml` con cuatro servicios: `mysql`, `bill-counter`, `web`, `nginx`.
- Schema de billetes: `bills`, `bill_reads`, `bill_images`, `count_sessions`,
  `denominations`, `cameras`, `detector_heartbeats`.
- Detector `bill-counter`: YOLO + ByteTrack, agregación por track, consenso
  multi-frame, persistencia resiliente, apagado ordenado con drenaje.
- `serial_reader.py` como stub documentado (el OCR va ahí).
- Web placeholder vacía detrás de nginx con TLS self-signed.
- BillCount Studio: pantalla para levantar y parar la app sin comandos.

Reusado de vision-lab sin cambios: `geometry.py`, `counter.py`, `configs/bytetrack.yaml`.
Reusado con adaptación: `db_writer.py` (modelo de datos nuevo), `app_runner.py`.
