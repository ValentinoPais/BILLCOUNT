"""
lineas.py -- Contar billetes que CRUZAN una linea.

EL CAMBIO DE MODELO. Hasta acá un billete era "un track estable": ByteTrack le
daba un id, se juntaban sus observaciones y al cerrarse el track salia un
billete. Ese modelo se cayo contra los datos. El detector encuentra los billetes
bien -- demasiado bien, le reconoce un $500 por una esquinita que asoma detras
de otro -- y lo que falla es la IDENTIDAD:

  * pasa una mano por encima y el track cambia de id;
  * se reordena el fajo y un billete que estaba tapado aparece como nuevo;
  * un id se queda pegado a un lugar de la mesa por donde pasan dos billetes
    distintos, y el voto de denominacion sale partido a la mitad.

Ninguna se arregla afinando umbrales: las tres son la misma pregunta mal
planteada. "¿Este objeto es el mismo de antes?" hay que contestarla durante toda
la vida del billete, y cuanto mas dura, mas chances de equivocarse.

La linea cambia la pregunta por "¿algo cruzo por aca recien?", que solo necesita
saber donde estaba ese algo UN frame antes. La identidad pasa de global a local,
y local es lo unico que se puede resolver bien.

Y el orden se invierte: antes el billete se acumulaba desde que aparecia y se
decidia al final; ahora el CRUCE decide CUANDO se cuenta y los frames de
alrededor deciden QUE es.

NO SE USA EL ID DEL TRACKER. Se probo y se perdian billetes: si el id cambia
JUSTO mientras el billete cruza, el id nuevo no tiene posicion anterior, no hay
contra que comparar, y el cruce se vuelve invisible. Cambiar de id mientras una
mano pasa por encima es exactamente lo que este tracker hace todo el tiempo.

En su lugar, cada frame se asocian las detecciones con las del frame anterior
por CERCANIA. A 12 fps un billete se mueve unos pocos centesimos de cuadro, asi
que la deteccion mas cercana es la misma. No es un tracker peor: es exactamente
el pedacito de tracking que hace falta, y nada mas.
"""

import logging

from . import voto

log = logging.getLogger("lineas")

# Cuantos frames despues del cruce se sigue mirando el billete para votar su
# denominacion y juntar lecturas del serial. A ~12 fps son ~1,2 segundos: lo que
# tarda un billete en terminar de pasar.
VENTANA = 15
# Y cuantos ANTES. El cruce es el instante en que el billete pasa la linea, pero
# ya venia entrando en cuadro: esos frames tambien son votos validos, y a menudo
# los mejores, porque todavia no lo tapa la mano que lo empuja.
VENTANA_PREVIA = 10
# Cuanto se puede haber movido un billete entre dos frames, normalizado.
#
# Es el unico numero delicado de todo el modulo, y tiene dos filos: demasiado
# chico y un billete empujado rapido no se asocia con el frame anterior, no se
# ve el cruce y no se cuenta; demasiado grande y dos billetes distintos que
# pasan cerca se confunden entre si.
#
# Medido en simulacion: con 0,18 se pierden billetes recien cuando la mano los
# mueve mas de 0,25 del cuadro por frame -- a 12 fps eso son casi dos metros por
# segundo. 0,25 deja margen sin llegar a confundir billetes separados, que en
# una bandeja estan a mas de un lado corto (~0,12) de distancia.
SALTO_MAXIMO = 0.25


def asociar(ahora, antes, salto=SALTO_MAXIMO):
    """Empareja cada deteccion de este frame con la mas cercana del anterior.

    `ahora` y `antes` son listas de centros. Devuelve {indice_ahora:
    indice_antes}. Uno a uno y por distancia creciente: si dos detecciones se
    pelean el mismo origen gana la mas cercana y la otra queda sin par, que es
    lo correcto porque una de las dos es nueva.

    Sin ids y sin memoria, a proposito. Todo lo que hace falta para saber si
    algo cruzo la linea es donde estaba un frame antes."""
    if not ahora or not antes:
        return {}
    pares = []
    for i, ca in enumerate(ahora):
        for j, cb in enumerate(antes):
            d = ((ca[0] - cb[0]) ** 2 + (ca[1] - cb[1]) ** 2) ** 0.5
            if d <= salto:
                pares.append((d, i, j))
    pares.sort()
    salida, usados = {}, set()
    for _d, i, j in pares:
        if i in salida or j in usados:
            continue
        salida[i] = j
        usados.add(j)
    return salida


class _Pista:
    """El rastro de UNA deteccion entre frames. No es un track: no tiene id, no
    sobrevive a desaparecer, y no pretende saber que objeto es."""

    __slots__ = ("centro", "desde", "lado", "historia", "billete")

    def __init__(self, centro, lado):
        self.centro = centro
        # Ultima posicion en la que estuvo CLARAMENTE de un lado (fuera de la
        # banda). Es lo que permite reconocer un billete que se frena sobre la
        # linea y despues sigue: comparando solo contra el frame anterior, ese
        # cruce nunca se ve.
        self.desde = centro if lado else None
        self.lado = lado
        self.historia = []        # votos de antes del cruce
        self.billete = None       # el billete que se esta juntando, si ya cruzo


class ContadorPorLinea:
    """Un billete por cada cruce de la linea en el sentido elegido.

    `on_close(bill)` se llama cuando el billete termino de leerse, no cuando
    cruza: en el cruce todavia faltan los votos de los frames siguientes."""

    def __init__(self, linea, on_close=None, ventana=VENTANA,
                 ventana_previa=VENTANA_PREVIA, voto_minimo=0.70,
                 salto=SALTO_MAXIMO):
        self.linea = linea
        self.on_close = on_close
        self.ventana = ventana
        self.ventana_previa = ventana_previa
        self.voto_minimo = voto_minimo
        self.salto = salto

        self._pistas = []
        self._frame = 0
        self.estados = []          # estado por indice de deteccion, para dibujar
        self.cruces = 0
        self.dudosos_por_voto = 0

        # Siempre en cero, y tienen que EXISTIR igual. run.py elige el agregador
        # segun el modo y despues le pide los contadores sin volver a preguntar
        # cual eligio -- es lo razonable, son dos maneras de contar lo mismo.
        # Sin estos dos, el primer escritor de status.json reventaba con un
        # AttributeError al segundo de arrancar: el detector se moria en el
        # frame 20 y pico de CADA corrida en modo linea.
        #
        # Valen cero porque no son cero por casualidad: un fragmento es "el
        # mismo billete con dos ids" y un parpadeo es "un track que duro menos
        # que el umbral". Las dos cosas son problemas de identidad sostenida en
        # el tiempo, y la linea no sostiene identidad en el tiempo: mira un
        # cruce. No es que no se midan, es que no existen.
        self.fragmentos_descartados = 0
        self.parpadeos = 0

    # ------------------------------------------------------------------ api
    def update(self, observaciones, frame_no=None, t_sec=None):
        """`observaciones`: (track_id, clase, conf, serial, (cx,cy), (w,h), zona).

        El track_id se acepta y se guarda para poder rastrear un billete hasta
        el video, pero NO se usa para decidir nada.

        Devuelve los billetes que se terminaron de leer en este frame."""
        self._frame += 1
        frame_no = self._frame if frame_no is None else frame_no

        utiles = [(n, o) for n, o in enumerate(observaciones)
                  if len(o) > 4 and o[4] is not None]
        centros = [o[4] for _, o in utiles]
        viene_de = asociar(centros, [p.centro for p in self._pistas], self.salto)

        nuevas = []
        # Un estado por observacion RECIBIDA, y en su lugar: run.py hace
        # `zip(detecciones, estados)` y saltear una sin dejar el hueco corre
        # todos los estados que siguen. Mismo contrato que en zona.py.
        self.estados = ["contando"] * len(observaciones)
        salidos = []
        heredadas = set()

        for i, (donde, obs) in enumerate(utiles):
            centro = obs[4]
            previa = self._pistas[viene_de[i]] if i in viene_de else None
            if previa is not None:
                heredadas.add(viene_de[i])

            lado = self.linea.lado(centro)
            pista = _Pista(centro, lado)
            if previa is not None:
                pista.historia = previa.historia
                pista.billete = previa.billete
                if not lado:                     # dentro de la banda: hereda
                    pista.desde, pista.lado = previa.desde, previa.lado

            if pista.billete is not None:
                voto.sumar(pista.billete, obs, frame_no, t_sec)
                pista.billete["visto_en"] = self._frame
                self.estados[donde] = "contado"
            elif previa is not None and self.linea.cruzo(previa.desde, centro,
                                                         previa.lado):
                pista.billete = self._abrir(obs, frame_no, t_sec,
                                            previa.historia)
                pista.historia = []
                self.estados[donde] = "contado"
            else:
                pista.historia = (pista.historia + [obs])[-self.ventana_previa:]
                self.estados[donde] = "contando"

            nuevas.append(pista)

        # Las pistas que este frame no continuo: si tenian un billete abierto,
        # se cierra. Esperar a algo que ya no esta solo retrasa la fila.
        for j, vieja in enumerate(self._pistas):
            if j not in heredadas and vieja.billete is not None:
                b = self._emitir(vieja.billete)
                if b:
                    salidos.append(b)

        self._pistas = nuevas
        salidos += self._cerrar_por_ventana()
        return salidos

    def flush(self):
        """Cierra lo que quede abierto. Al terminar el video o al apagar."""
        salidos = []
        for pista in self._pistas:
            if pista.billete is not None:
                b = self._emitir(pista.billete)
                if b:
                    salidos.append(b)
                pista.billete = None
        return salidos

    # --------------------------------------------------------------- interno
    def _abrir(self, obs, frame_no, t_sec, previos):
        self.cruces += 1
        billete = voto.abrir(obs[0], frame_no, t_sec)
        billete["nacio"] = self._frame
        for p in previos:
            voto.sumar(billete, p)
        voto.sumar(billete, obs, frame_no, t_sec)
        return billete

    def _cerrar_por_ventana(self):
        salidos = []
        for pista in self._pistas:
            b = pista.billete
            if b is not None and (self._frame - b["nacio"]) >= self.ventana:
                emitido = self._emitir(b)
                if emitido:
                    salidos.append(emitido)
                pista.billete = None
        return salidos

    def _emitir(self, billete):
        fila, flojo = voto.emitir(billete, self.voto_minimo)
        if fila is None:
            return None
        if flojo:
            self.dudosos_por_voto += 1
        if self.on_close:
            self.on_close(fila)
        return fila

    # ------------------------------------------------------------ consultas
    @property
    def open_tracks(self):
        """Billetes cruzando la linea ahora mismo."""
        return sum(1 for p in self._pistas if p.billete is not None)

    @property
    def tracks_abiertos(self):
        return [p.billete["track_ref"] for p in self._pistas if p.billete]
