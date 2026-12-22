"""
gesto.py -- El contador que cuenta gestos.

Un billete por cada vez que la mano que cuenta va a buscar uno al fajo. El
evento sale de manos.py; aca esta lo que pasa DESPUES del evento: abrir el
billete, juntarle votos durante una ventana y emitirlo.

El orden importa y es al reves del modelo viejo. Antes se abria un billete
cuando aparecia una deteccion y se esperaba a ver si duraba. Aca el billete
arranca cuando pasa ALGO QUE SE SABE QUE PASO --una mano fue a buscarlo-- y
recien entonces se mira que billete es. Por eso la ventana va despues del gesto
y no antes: en el momento de agarrarlo, la mano lo esta tapando; un par de
frames mas tarde ya esta separado del fajo y es cuando mejor se ve.
"""

import logging

from . import manos as m
from . import voto

log = logging.getLogger("gesto")

VENTANA = 15          # frames despues del gesto que se miran para votar


class ContadorPorGesto:
    """Misma superficie publica que los otros contadores.

    run.py elige el contador por el modo y despues le pide los contadores sin
    volver a preguntar cual eligio, asi que los tres tienen que contestar lo
    mismo. Ver el test que los ata."""

    def __init__(self, on_close=None, ventana=VENTANA, voto_minimo=0.70,
                 sostiene_es="izq", entra=m.ENTRA, sale=m.SALE,
                 refractario=m.REFRACTARIO, alcance=m.ALCANCE):
        self.on_close = on_close
        self.ventana = ventana
        self.voto_minimo = voto_minimo
        self.alcance = alcance
        self.roles = m.Roles(sostiene_es=sostiene_es)
        self.gesto = m.GestoDeConteo(entra=entra, sale=sale,
                                     refractario=refractario)

        self._abiertos = []        # billetes juntando votos ahora
        self._frame = 0
        self.estados = []          # estado por indice de deteccion, para dibujar
        self.dudosos_por_voto = 0
        # Lo que la mano tiene delante en este frame, para que el overlay pueda
        # dibujar POR QUE se conto lo que se conto.
        self.sostiene = None
        self.cuenta = None
        self.elegido = None        # indice de la deteccion elegida, o None

        # Siempre en cero y tienen que existir igual: son del modelo por track.
        # Un fragmento es "el mismo billete con dos ids" y un parpadeo es "un
        # track mas corto que el umbral"; los dos son problemas de identidad
        # sostenida en el tiempo, y aca la identidad dura un gesto.
        self.fragmentos_descartados = 0
        self.parpadeos = 0

    # ------------------------------------------------------------------ api
    @property
    def gestos(self):
        return self.gesto.gestos

    def update(self, observaciones, frame_no=None, t_sec=None, manos=None):
        """Un frame. Devuelve los billetes que se cerraron en este frame."""
        self._frame += 1
        manos = list(manos or [])
        self.roles.observar(manos)
        self.sostiene, self.cuenta = self.roles.repartir(manos)

        agarro = self.gesto.update(self.sostiene, self.cuenta)
        salidos = []
        if agarro:
            # UN GESTO CIERRA EL BILLETE ANTERIOR. Cuando la mano vuelve al
            # fajo, el billete de antes ya se vio entero: no hay nada mas que
            # mirarle, y todo lo que se mire de ahi en adelante es el SIGUIENTE.
            #
            # Sin esto la ventana es un numero fijo de frames, y cuanto mas
            # lento va el detector mas billetes entran adentro de esa ventana:
            # a 8 fps, quince frames son casi dos segundos, o sea cinco billetes
            # votando la denominacion del primero. Cerrar por gesto hace que la
            # ventana se adapte sola a la velocidad de la persona.
            salidos += self._cerrar_todos()
            billete = voto.abrir(self.gesto.gestos, frame_no, t_sec)
            # La ventana se cuenta con el reloj PROPIO del contador y no con el
            # numero de frame del video. Los dos coinciden hoy, y esa
            # coincidencia es justo la clase de cosa que se rompe el dia que
            # alguien saltee frames.
            billete["nacio"] = self._frame
            self._abiertos.append(billete)

        # El billete que la mano tiene delante AHORA. Uno solo por frame: la
        # mano agarra de a uno, y darle el mismo frame a dos billetes abiertos
        # seria contar dos veces la misma evidencia.
        # La mano que sostiene entra en la eleccion para poder DESCARTAR el
        # fajo: lo que ella tiene agarrado no es el billete que se esta
        # contando, es el que todavia no se conto.
        self.elegido = m.billete_para(self.cuenta, observaciones, self.alcance,
                                      sostiene=self.sostiene)
        if self.elegido is not None:
            for billete in self._abiertos:
                voto.sumar(billete, observaciones[self.elegido], frame_no, t_sec)

        self.estados = self._pintar(observaciones)
        # La ventana pasa a ser un TOPE, no el criterio: cierra el ultimo
        # billete cuando la persona deja de contar y ya no viene otro gesto.
        return salidos + self._cerrar_vencidos()

    def flush(self):
        """Los billetes todavia abiertos son billetes reales que ya se vieron."""
        return self._cerrar_todos()

    # --------------------------------------------------------------- interno
    def _pintar(self, observaciones):
        """Verde el billete que se esta contando, gris todo lo demas."""
        return ["contado" if i == self.elegido else "contando"
                for i in range(len(observaciones))]

    def _cerrar_todos(self):
        salidos = []
        for billete in self._abiertos:
            fila = self._emitir(billete)
            if fila:
                salidos.append(fila)
        self._abiertos = []
        return salidos

    def _cerrar_vencidos(self):
        salidos, siguen = [], []
        for billete in self._abiertos:
            if self._frame - billete["nacio"] >= self.ventana:
                fila = self._emitir(billete)
                if fila:
                    salidos.append(fila)
            else:
                siguen.append(billete)
        self._abiertos = siguen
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
        return len(self._abiertos)

    @property
    def tracks_abiertos(self):
        return [b["track_ref"] for b in self._abiertos]
