"""
zona.py -- Contar billetes que ENTRAN a una zona. Y nada mas.

UN BILLETE ES UNA ENTRADA. La entrada decide CUANDO se cuenta --y que se cuenta
UNA sola vez--; los frames de alrededor deciden QUE es. Esas dos preguntas son
distintas y se contestan por separado, que es lo unico que hizo funcionar
tambien al modo linea.

CUANDO: el frame en que una deteccion que venia de afuera aparece adentro. Ahi
se incrementa el contador y se termina la discusion: el mismo billete no puede
volver a contarse mientras siga adentro.

QUE: se vota entre los frames de AFUERA --donde el billete se ve entero, sin la
mano encima-- y unos pocos de DESPUES de entrar. El frame exacto de la entrada
es justo el peor candidato para leer la denominacion: es el frame en que la mano
esta en movimiento y el billete sale movido. Por eso se mira un rato mas.

ADENTRO DE LA ZONA CASI NO SE MIRA, y esa excepcion es a proposito acotada: solo
los `ventana_posterior` frames siguientes, solo de la deteccion que ACABA de
entrar, y solo para votar la denominacion. Nunca para contar. Todo lo demas que
esta adentro sigue siendo invisible: es cosa contada o cosa que nunca entro, y
en los dos casos mirarla solo agrega maneras de confundirse.

Lo que eso compra:
  * no hay identidad que sostener mas alla de un frame;
  * no hay ventana que calibrar, ni que dependa de los fps;
  * un billete tapado, movido o reordenado DENTRO de la zona no puede cambiar
    un conteo que ya se hizo.

NO SE USA EL ID DEL TRACKER, por lo mismo que en lineas.py: si el id cambia
justo cuando el billete entra, el id nuevo no tiene pasado y la entrada se
vuelve invisible. Se asocia por cercania contra el frame anterior.

LO QUE APARECE YA ADENTRO NO SE CUENTA: no entro, estaba. Si se contara, cada
vez que una mano se corre y destapa lo que habia debajo el total subiria solo.
"""

import logging

from . import voto
from .lineas import SALTO_MAXIMO, VENTANA_PREVIA, asociar

log = logging.getLogger("zona")

# Cuantos frames seguidos tiene que haber estado AFUERA para que volver a entrar
# cuente. Con 1, un billete apoyado justo en el borde que tiembla un pixel entra
# y sale varias veces por segundo, y cada entrada es un billete.
SALIDA_MINIMA = 2
# Cuantos frames DESPUES de entrar se sigue votando la denominacion. Con 0 se
# decide con el frame de la entrada, que es el mas movido de todos. Tres es
# barato --el billete todavia esta en cuadro-- y cambia un voto de un frame por
# un voto de cuatro.
VENTANA_POSTERIOR = 3


class _Pista:
    """El rastro de UNA deteccion entre frames. No es un track: no tiene id, no
    sobrevive a desaparecer, y no pretende saber que objeto es."""

    __slots__ = ("centro", "adentro", "fuera", "historia", "conto", "ref",
                 "billete", "nacio")

    def __init__(self, centro, adentro, ref=None):
        self.centro = centro
        self.adentro = adentro
        self.fuera = 0 if adentro else 1
        self.historia = []        # votos de AFUERA, que son los que valen
        # El billete YA CONTADO que todavia esta juntando votos. Que exista no
        # quiere decir que se pueda contar de nuevo: `conto` ya esta en True.
        self.billete = None
        self.nacio = 0
        # Ya conto en esta estadia adentro. Se limpia al volver a salir, asi un
        # billete que entra, sale y vuelve a entrar son dos entradas, pero uno
        # que tiembla sobre el borde no son veinte.
        self.conto = adentro
        self.ref = ref


class ContadorPorZona:
    """Un billete por cada ENTRADA a la zona de conteo.

    `esta_adentro(x, y)` decide; se le pasa el ZoneConfig, que se relee solo
    cuando cambia el archivo -- asi se puede recalibrar la zona con el detector
    andando."""

    # SIN `ventana`. La habia y se fue: era cuantos frames se seguia mirando el
    # billete DESPUES de contarlo, y ahora no se lo mira mas. Un parametro que
    # ya no hace nada es peor que no tenerlo -- alguien lo toca, no cambia nada,
    # y no hay forma de saber si el sistema lo ignora o si nunca sirvio.
    def __init__(self, zonas, on_close=None, ventana_previa=VENTANA_PREVIA,
                 ventana_posterior=VENTANA_POSTERIOR, voto_minimo=0.70,
                 salto=SALTO_MAXIMO, salida_minima=SALIDA_MINIMA):
        self.zonas = zonas
        self.on_close = on_close
        self.ventana_previa = ventana_previa
        self.ventana_posterior = ventana_posterior
        self.voto_minimo = voto_minimo
        self.salto = salto
        self.salida_minima = salida_minima

        self._pistas = []
        self._frame = 0
        self.estados = []
        self.entradas = 0
        self.dudosos_por_voto = 0
        # Existen y valen cero por lo mismo que en lineas.py: son problemas de
        # identidad sostenida en el tiempo, y esto mira una entrada. run.py le
        # pide los contadores al agregador sin volver a preguntar cual eligio, y
        # sin estos dos el escritor de status.json revienta al segundo de
        # arrancar -- con el detector muriendose en silencio.
        self.fragmentos_descartados = 0
        self.parpadeos = 0

    # ------------------------------------------------------------------ api
    def _adentro(self, centro):
        try:
            return bool(self.zonas.cuenta(centro[0], centro[1]))
        except Exception:                        # pragma: no cover - defensivo
            return False

    def update(self, observaciones, frame_no=None, t_sec=None):
        """`observaciones`: (track_id, clase, conf, serial, (cx,cy), (w,h), zona).

        Devuelve los billetes que TERMINARON de votar en este frame. El
        contador de entradas, en cambio, sube en el frame de la entrada: contar
        y decidir que es no pasan al mismo tiempo, y mezclarlos fue lo que hizo
        que el modo track contara de mas."""
        self._frame += 1
        frame_no = self._frame if frame_no is None else frame_no

        utiles = [(n, o) for n, o in enumerate(observaciones)
                  if len(o) > 4 and o[4] is not None]
        centros = [o[4] for _, o in utiles]
        viene_de = asociar(centros, [p.centro for p in self._pistas], self.salto)

        nuevas, salidos = [], []
        # UN ESTADO POR OBSERVACION RECIBIDA, Y EN SU LUGAR. run.py hace
        # `zip(detecciones, estados)`: el estado numero i pinta la deteccion
        # numero i. Las observaciones sin centro se filtran aca arriba --no se
        # las puede asociar-- y si se saltean sin dejar su lugar, todos los
        # estados que siguen se corren uno: el verde termina sobre el billete
        # de al lado. Hoy run.py siempre manda el centro; el dia que no, esto
        # se cae en silencio, que es la unica forma de falla que importa.
        self.estados = ["contando"] * len(observaciones)

        for i, (donde, obs) in enumerate(utiles):
            centro = obs[4]
            previa = self._pistas[viene_de[i]] if i in viene_de else None
            adentro = self._adentro(centro)
            pista = _Pista(centro, adentro, ref=obs[0])
            if previa is not None:
                pista.historia = previa.historia
                pista.conto = previa.conto
                pista.fuera = 0 if adentro else previa.fuera + 1

            if previa is not None and previa.billete is not None:
                # YA CONTADO, TODAVIA VOTANDO. Sigue sumando votos unos frames
                # mas, porque el frame de la entrada es el mas movido de todos.
                # No puede volver a contar: `conto` ya esta en True.
                pista.billete = previa.billete
                pista.nacio = previa.nacio
                pista.conto = True
                voto.sumar(pista.billete, obs, frame_no, t_sec)
                # "contando", no "contado": este billete YA se conto, en el
                # frame de la entrada. Estos son los frames en que todavia
                # vota la denominacion, y pintarlos de verde tambien borra el
                # unico dato que se busca cuando se mira la pelicula -- cual
                # fue el frame que disparo el conteo.
                self.estados[donde] = "contando"
            elif not adentro:
                # AFUERA es donde mejor se ve: el billete entero y sin mano
                # encima. Estos son los votos buenos.
                pista.conto = False
                pista.historia = ((pista.historia + [obs])[-self.ventana_previa:]
                                  if self.ventana_previa else [])
                self.estados[donde] = "contando"
            elif (previa is not None and not previa.conto
                  and previa.fuera >= self.salida_minima):
                # ENTRO. El contador sube ACA, pase lo que pase despues.
                pista.billete, pista.nacio = self._abrir(obs, frame_no, t_sec,
                                                        previa.historia)
                pista.conto = True
                pista.historia = []
                self.estados[donde] = "contado"
            else:
                # Adentro y ya contado, o adentro desde siempre. No se mira.
                pista.conto = True
                pista.historia = []
                self.estados[donde] = "contando"

            nuevas.append(pista)

        # Los billetes de las pistas que este frame no continuo: esperar a algo
        # que ya no esta solo retrasa la fila.
        vivos = {id(p.billete) for p in nuevas if p.billete is not None}
        for vieja in self._pistas:
            if vieja.billete is not None and id(vieja.billete) not in vivos:
                fila = self._emitir(vieja.billete)
                if fila:
                    salidos.append(fila)

        self._pistas = nuevas
        return salidos + self._cerrar_los_que_ya_vieron_suficiente()

    def _cerrar_los_que_ya_vieron_suficiente(self):
        salidos = []
        for pista in self._pistas:
            b = pista.billete
            if b is not None and (self._frame - pista.nacio) >= self.ventana_posterior:
                fila = self._emitir(b)
                if fila:
                    salidos.append(fila)
                pista.billete = None
        return salidos

    def flush(self):
        """Cierra lo que todavia estuviera votando. Al terminar el video o al
        apagar: un billete ya contado tiene que salir con los votos que junto,
        aunque le falten frames de la ventana."""
        salidos = []
        for pista in self._pistas:
            if pista.billete is not None:
                fila = self._emitir(pista.billete)
                if fila:
                    salidos.append(fila)
                pista.billete = None
        return salidos

    # --------------------------------------------------------------- interno
    def _abrir(self, obs, frame_no, t_sec, previos):
        """Cuenta la entrada y arma el billete con lo que se vio AFUERA mas el
        frame de la entrada. Devuelve (billete, frame en que nacio).

        `entradas` sube ACA y no al emitir: es el numero que tiene que coincidir
        con los billetes que la persona paso por la zona, pase lo que pase
        despues con los votos."""
        self.entradas += 1
        billete = voto.abrir(obs[0], frame_no, t_sec)
        for p in previos:
            voto.sumar(billete, p)
        voto.sumar(billete, obs, frame_no, t_sec)
        return billete, self._frame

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
        """Billetes ya contados que todavia estan votando."""
        return sum(1 for p in self._pistas if p.billete is not None)

    @property
    def tracks_abiertos(self):
        """Las detecciones que se estan MIRANDO, o sea las de afuera que
        todavia no entraron.

        No son billetes abiertos --no hay-- pero es la lista que run.py usa
        para no soltar sus fotos en la barrida de cada 120 frames. Soltarlas
        seria perder la foto justo del billete que esta por entrar."""
        return [p.ref for p in self._pistas
                if p.ref is not None and (p.billete is not None or not p.conto)]
