"""
manos.py -- Contar por el GESTO, no por el billete.

La idea da vuelta el problema. Los billetes van SIEMPRE de la mano que sostiene
a la mano que cuenta, y cada billete es la misma accion repetida. Entonces el
evento a detectar no es "un rectangulo cruzo una linea" --que exige identidades
que duren y un marco de referencia fijo, y no tenemos ninguno de los dos-- sino
"la mano que cuenta fue a buscar otro billete".

Lo que se gana:

  * NO HACEN FALTA IDS. El evento es la mano, no el billete, asi que da
    exactamente igual que ByteTrack le cambie el id a un billete a mitad de
    camino. Ese era el problema original y aca desaparece.
  * NO HACE FALTA UNA LINEA FIJA. El marco de referencia es la otra mano y se
    mueve con ella: la persona puede correrse todo lo que quiera.
  * EL GESTO ES UNA SENAL MAS LENTA. Un billete cruza en tres frames; una mano
    que va y vuelve dura diez o quince. A 13 fps el billete ya es invisible para
    cualquier asociacion por IoU, y la mano todavia se ve.

Lo que NO se gana: la denominacion sigue saliendo de mirar el billete, con los
mismos votos flojos de siempre. Esto arregla CUANTOS, no CUANTO.

TODO EN UNIDADES DE MANO. Las distancias no se miden en pixeles ni en fracciones
del cuadro: se miden en radios de la mano que sostiene. Una mano mas cerca de la
camara se ve mas grande Y sus distancias crecen igual, asi que el umbral no se
mueve. Es lo que permite que la altura de la camara deje de ser una calibracion.

Sin mediapipe adentro a proposito: las manos entran como listas de puntos. Toda
esta logica se prueba sin camara, sin modelo y sin GPU, que es lo unico que
permite iterar sobre el umbral de un gesto.
"""

import logging

log = logging.getLogger("manos")

# Los 21 landmarks de una mano, en el orden de mediapipe. Solo nombramos los que
# usamos: las puntas (el contacto real con el billete) y la palma (el ancla).
PUNTAS = (4, 8, 12, 16, 20)          # pulgar, indice, medio, anular, menique
PALMA = (0, 5, 9, 13, 17)            # muneca y los cuatro nudillos
PUNTOS_POR_MANO = 21

# Cuando la mano que cuenta ENTRA a este radio de la mano que sostiene, agarro
# un billete. Sale recien al cruzar `SALE`. Los dos valores distintos no son un
# detalle: con un solo umbral, una mano que queda temblando justo en el borde
# dispara una vez por frame. Ver GestoDeConteo.
ENTRA = 0.35
SALE = 0.55
# Frames minimos entre dos billetes. A 13 fps y ~4 billetes por segundo, tres
# frames es el piso fisico; abajo de eso no es otro billete, es ruido.
REFRACTARIO = 3
# Hasta donde buscar el billete alrededor de las puntas de los dedos, tambien en
# radios de mano.
ALCANCE = 1.6
# Dos detecciones a menos de esto (en radios de mano) estan, a los efectos de
# elegir, a la misma distancia: ahi si desempata la superficie. Sin una banda de
# empate, un pixel de diferencia decide -- y un pixel de diferencia es ruido del
# detector, no una decision.
EMPATE = 0.15


def _dist(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def distancia_a_caja(punto, centro, tamano):
    """Distancia del punto al RECTANGULO, no a su centro. Cero si cae adentro.

    Contra el centro, un billete grande queda "lejos" aunque el dedo lo este
    tocando en el borde -- y el billete que se esta sacando del fajo es
    justamente uno de los grandes. Contra el rectangulo, tocar es distancia
    cero."""
    if centro is None or tamano is None:
        return float("inf")
    dx = max(abs(punto[0] - centro[0]) - tamano[0] / 2.0, 0.0)
    dy = max(abs(punto[1] - centro[1]) - tamano[1] / 2.0, 0.0)
    return (dx * dx + dy * dy) ** 0.5


class Mano:
    """Una mano detectada, en coordenadas normalizadas 0..1.

    `lado` es lo que dijo el detector ("izq"/"der"/None). No se le cree para
    decidir quien cuenta: mediapipe lo saca de la geometria y se le da vuelta
    cuando ve media mano. Para eso esta Roles."""

    __slots__ = ("puntos", "lado", "score")

    def __init__(self, puntos, lado=None, score=1.0):
        self.puntos = [tuple(p[:2]) for p in puntos]
        self.lado = lado
        self.score = float(score)

    @property
    def valida(self):
        return len(self.puntos) >= PUNTOS_POR_MANO

    @property
    def centro(self):
        """El centro de la PALMA, no de los 21 puntos.

        Con los dedos estirados el promedio de los 21 se va hacia las puntas y
        el ancla se mueve al abrir y cerrar la mano. La palma se queda quieta."""
        ps = [self.puntos[i] for i in PALMA if i < len(self.puntos)]
        if not ps:
            return None
        return (sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps))

    @property
    def puntas(self):
        return [self.puntos[i] for i in PUNTAS if i < len(self.puntos)]

    @property
    def radio(self):
        """El tamano de la mano en el cuadro: su propia unidad de medida."""
        c = self.centro
        if c is None:
            return 0.0
        return max((_dist(c, p) for p in self.puntos), default=0.0)

    def distancia_a(self, otra):
        """Cuan encimada esta ESTA mano sobre `otra`, en radios de `otra`.

        Se mide desde las PUNTAS de los dedos y no desde el centro: la punta es
        el contacto real con el billete, y es lo que se mete adentro del fajo
        mientras la palma todavia esta afuera."""
        if not (self.valida and otra.valida):
            return float("inf")
        radio = otra.radio
        if radio <= 0:
            return float("inf")
        cerca = min((_dist(p, q) for p in self.puntas for q in otra.puntos),
                    default=float("inf"))
        return cerca / radio


class Roles:
    """Quien sostiene el fajo y quien cuenta.

    No se resuelve con la etiqueta izquierda/derecha de mediapipe. Dos motivos:
    hay gente zurda, y esa etiqueta se da vuelta sola cuando la mano entra o sale
    del cuadro -- y un rol que se da vuelta en el medio del conteo parte el
    arqueo al medio sin avisar.

    Se resuelve MIRANDO: la mano que sostiene el fajo se queda casi quieta y la
    que cuenta va y viene. Se acumula cuanto se movio cada una y, cuando hay
    evidencia suficiente, el rol queda FIJADO para toda la corrida. Antes de eso
    se usa la etiqueta como hipotesis provisoria."""

    # Cuanto movimiento acumulado hace falta antes de creerle a la evidencia.
    EVIDENCIA = 1.5

    def __init__(self, sostiene_es="izq"):
        self.sostiene_es = sostiene_es      # la hipotesis provisoria
        self.fijado = False
        self._recorrido = {"izq": 0.0, "der": 0.0}
        self._ultimo = {}
        self._invertido = False

    def observar(self, manos):
        """Acumula cuanto se movio cada mano desde el frame anterior."""
        for m in manos:
            if not m.lado or not m.valida:
                continue
            c = m.centro
            previo = self._ultimo.get(m.lado)
            if previo is not None and c is not None:
                self._recorrido[m.lado] += _dist(previo, c)
            self._ultimo[m.lado] = c
        self._resolver()

    def _resolver(self):
        if self.fijado:
            return
        izq, der = self._recorrido["izq"], self._recorrido["der"]
        if max(izq, der) < self.EVIDENCIA:
            return
        # La que menos se movio es la que sostiene.
        self.sostiene_es = "izq" if izq <= der else "der"
        self.fijado = True
        log.info("roles fijados: sostiene la %s (recorrido izq=%.2f der=%.2f)",
                 "izquierda" if self.sostiene_es == "izq" else "derecha",
                 izq, der)

    def invertir(self):
        """Darlos vuelta a mano y dejarlos fijos. Si el sistema eligio mal, esto
        tiene que poder arreglarse sin reiniciar nada."""
        self.sostiene_es = "der" if self.sostiene_es == "izq" else "izq"
        self.fijado = True
        self._invertido = True

    def repartir(self, manos):
        """(la que sostiene, la que cuenta). Cualquiera de las dos puede ser None.

        Con una sola mano en el cuadro no se inventa la otra: sin las dos no hay
        gesto, y un gesto inventado es un billete inventado."""
        utiles = [m for m in manos if m.valida]
        if len(utiles) < 2:
            return None, None
        con_lado = {m.lado: m for m in utiles if m.lado}
        if len(con_lado) == 2:
            sostiene = con_lado.get(self.sostiene_es)
            cuenta = con_lado.get("der" if self.sostiene_es == "izq" else "izq")
            if sostiene is not None and cuenta is not None:
                return sostiene, cuenta
        # Sin etiquetas confiables: la que menos se movio en este frame no se
        # puede saber, asi que se usa la que esta mas abajo en el cuadro como la
        # que sostiene. Es una heuristica de ultimo recurso y queda anotada como
        # tal: con mediapipe andando no se llega nunca aca.
        utiles.sort(key=lambda m: (m.centro or (0, 0))[1], reverse=True)
        return utiles[0], utiles[1]


class GestoDeConteo:
    """Dispara UNA vez cada vez que la mano que cuenta entra a buscar un billete.

    Es un disparador Schmitt con tiempo muerto, y las tres partes hacen falta:

      * DOS UMBRALES. Entra en `entra` y sale recien en `sale`. Con un umbral
        solo, una mano que queda temblando justo en el borde dispara una vez por
        frame: cincuenta billetes donde hay uno.
      * DISPARA AL ENTRAR, no mientras esta adentro. El billete se agarra una
        vez, no una vez por frame.
      * REFRACTARIO. Un piso de frames entre dos billetes. Sin esto, un frame
        perdido en el medio del gesto lo parte en dos billetes.
    """

    def __init__(self, entra=ENTRA, sale=SALE, refractario=REFRACTARIO):
        if not 0 < entra < sale:
            raise ValueError("entra (%s) tiene que ser menor que sale (%s)"
                             % (entra, sale))
        self.entra = entra
        self.sale = sale
        self.refractario = refractario
        self.adentro = False
        self.distancia = None      # la ultima medida, para dibujarla
        self.gestos = 0
        self._frame = 0
        self._ultimo_gesto = -10 ** 9

    def update(self, sostiene, cuenta):
        """True SOLO en el frame en que se agarro un billete."""
        self._frame += 1
        if sostiene is None or cuenta is None:
            # Sin las dos manos no se sabe nada. No se cierra el estado: una mano
            # que se pierde un frame no es una mano que se fue.
            self.distancia = None
            return False
        d = cuenta.distancia_a(sostiene)
        self.distancia = d
        if self.adentro:
            if d > self.sale:
                self.adentro = False
            return False
        if d > self.entra:
            return False
        # Cruzo hacia adentro.
        self.adentro = True
        if self._frame - self._ultimo_gesto < self.refractario:
            return False
        self._ultimo_gesto = self._frame
        self.gestos += 1
        return True


def es_el_fajo(centro, tamano, sostiene):
    """True si esa deteccion es el FAJO y no un billete suelto.

    El fajo es, literalmente, lo que la mano que sostiene tiene en la mano. Asi
    que la prueba es esa y no un umbral inventado: si la PALMA de esa mano cae
    adentro del rectangulo, el rectangulo es el fajo.

    Hace falta porque el detector no ve "un billete": ve el frente del fajo, y
    le pone una caja enorme con la denominacion del de arriba. Esa caja gana
    cualquier criterio de superficie y muchas veces tambien el de cercania,
    porque los dedos de la mano que cuenta estan justo ahi."""
    if sostiene is None or not getattr(sostiene, "valida", False):
        return False
    palma = sostiene.centro
    if palma is None:
        return False
    return distancia_a_caja(palma, centro, tamano) <= 0.0


def billete_para(mano, observaciones, alcance=ALCANCE, sostiene=None):
    """El indice de la observacion que la mano que CUENTA acaba de agarrar.

    Tres pasos, en este orden:

      1. FUERA EL FAJO. Lo que contiene la palma de la mano que sostiene es el
         fajo, no un billete. Sin esto la regla contaba una y otra vez el
         billete que se queda quieto del lado izquierdo, que es exactamente el
         que NO se esta contando.
      2. CERCA de las puntas de los dedos, medido contra el rectangulo y no
         contra el centro: el dedo toca el billete en el borde.
      3. Gana EL MAS CERCA. La superficie solo desempata entre los que estan
         practicamente a la misma distancia.

    El orden importa y antes estaba al reves: ganaba el mas grande de los que
    estuvieran al alcance, y el mas grande es el fajo casi siempre. Un $500 con
    los dedos adentro de su caja (distancia 0,00) perdia contra un $10.000 a
    0,00 tambien pero con tres veces mas superficie: la caja del fajo entero.

    Si el paso 1 se lleva puestos a TODOS, se ignora: preferimos elegir de mas
    que quedarnos sin contar. El fajo mal elegido se ve en la pelicula; un
    billete que nunca se conto, no."""
    if mano is None or not mano.valida or not observaciones:
        return None
    radio = mano.radio
    if radio <= 0:
        return None
    limite = alcance * radio
    puntas = mano.puntas
    cerca, cerca_sin_fajo = [], []
    for i, obs in enumerate(observaciones):
        centro = obs[4] if len(obs) > 4 else None
        tamano = obs[5] if len(obs) > 5 else None
        if centro is None or tamano is None:
            continue
        d = min(distancia_a_caja(p, centro, tamano) for p in puntas)
        if d > limite:
            continue
        candidato = (d, tamano[0] * tamano[1], i)
        cerca.append(candidato)
        if not es_el_fajo(centro, tamano, sostiene):
            cerca_sin_fajo.append(candidato)
    candidatos = cerca_sin_fajo or cerca
    if not candidatos:
        return None
    minimo = min(c[0] for c in candidatos)
    empatados = [c for c in candidatos if c[0] <= minimo + EMPATE * radio]
    return max(empatados, key=lambda c: c[1])[2]
