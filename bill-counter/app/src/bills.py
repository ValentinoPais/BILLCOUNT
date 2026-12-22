"""
bills.py -- De tracks de ByteTrack a billetes.

El detector ve la MISMA cosa en muchos frames seguidos. Un billete no es una
deteccion: es un track completo. Este modulo junta todas las observaciones de un
track y, cuando el track se va, emite UN billete con:

  - la denominacion mas votada entre todos los frames,
  - el numero de serie por consenso caracter a caracter.

Por que el consenso importa (la cuenta honesta): con 99,5% de acierto POR
CARACTER y 9 caracteres, solo el 95,6% de los billetes sale con la serie
perfecta. Un 4% de error es inaceptable en un sistema cuyo proposito es senalar
a una persona. Votar entre ~30 lecturas del mismo billete sube eso muchisimo, y
-- mas importante -- lo que no alcanza el umbral sale marcado como DUDOSO en vez
de salir con un numero inventado y cara de seguro.
"""

import logging
from collections import Counter, deque

log = logging.getLogger("bills")


def serial_consensus(reads, min_agreement=0.6):
    """Vota caracter a caracter entre varias lecturas del mismo billete.

    `reads`: iterable de (texto, confianza). Devuelve (texto, confianza, ok).

    - Solo se votan las lecturas cuyo largo es el mas frecuente: mezclar una
      lectura de 8 caracteres con una de 9 desalinea las columnas y contamina
      todas las posiciones, no solo la que fallo.
    - `ok` es False si alguna posicion no llego a `min_agreement`. Ese billete
      tiene que quedar marcado para revision, no descartado: perder un billete
      en silencio es peor que contarlo mal a los gritos.
    """
    texts = [(t, c) for t, c in reads if t]
    if not texts:
        return None, None, False

    # Largo dominante: el resto son lecturas parciales o basura.
    common_len = Counter(len(t) for t, _c in texts).most_common(1)[0][0]
    voters = [(t, c) for t, c in texts if len(t) == common_len]
    if not voters:
        return None, None, False

    out, worst = [], 1.0
    for i in range(common_len):
        column = Counter(t[i] for t, _c in voters)
        char, votes = column.most_common(1)[0]
        agreement = votes / len(voters)
        worst = min(worst, agreement)
        out.append(char)

    confidences = [c for _t, c in voters if c is not None]
    mean_conf = sum(confidences) / len(confidences) if confidences else None
    return "".join(out), mean_conf, worst >= min_agreement


# Que tan cerca tienen que estar dos centros para ser el MISMO objeto, medido
# como fraccion del lado corto del propio billete.
#
# Es relativo al billete y no un numero normalizado fijo por una razon medida:
# con un umbral fijo de 0.12, dos billetes de $500 apoyados uno al lado del otro
# quedaban a 0.117 -- adentro del umbral -- y el sistema descartaba billetes
# REALES como si fueran fragmentos. Dos billetes distintos, por pegados que
# esten, tienen los centros a por lo menos un lado corto de distancia; un
# fragmento del mismo billete comparte practicamente el centro.
DIST_MISMO_OBJETO = 0.35
# Piso, por si el tamano no se pudo medir (en fraccion del ancho del cuadro).
DIST_MINIMA = 0.03


class BillAggregator:
    """Acumula observaciones por track y cierra el billete cuando el track se va.

    Dos defensas contra contar dos veces el mismo billete, y hacen cosas
    distintas:

      min_frames   Red de seguridad contra el ruido: una deteccion espuria que
                   dura uno o dos frames no es nada. Deliberadamente BAJO -- un
                   umbral alto empieza a comerse billetes reales, y la cantidad
                   de frames depende de los fps, de la velocidad de las manos y
                   de si la persona se freno a mirar algo. No es una constante.

      fragmentos   La defensa de verdad, y se decide POR BILLETE: un track que
                   esta en el mismo lugar, al mismo tiempo y con la misma
                   denominacion que otro mas largo no es un segundo billete --
                   es el mismo con dos ids de ByteTrack. Eso se sabe mirando ese
                   billete y sus vecinos, sin ningun umbral global que calibrar.

    `close_after` tiene que ser MENOR que el track_buffer de ByteTrack: si no,
    se cierra un billete que el tracker todavia podria re-asociar al mismo id.
    """

    def __init__(self, min_frames=5, close_after=12, on_close=None,
                 descartar_fragmentos=True, voto_minimo=0.70):
        self.min_frames = min_frames
        self.close_after = close_after
        self.on_close = on_close
        self.descartar_fragmentos = descartar_fragmentos
        # Fraccion de votos que necesita la denominacion ganadora para que el
        # billete se de por reconocido. Ver `_emit`.
        self.voto_minimo = voto_minimo
        self.dudosos_por_voto = 0
        self.fragmentos_descartados = 0
        self.parpadeos = 0       # tracks que se fueron antes de min_frames
        self._open = {}          # track_id -> dict con las observaciones
        # Los ultimos billetes emitidos, para que el criterio "edad" pueda
        # reconocer un fragmento cuyo original YA se cerro. Acotada: con mil
        # billetes por dia, guardarlos todos seria una fuga de memoria lenta.
        self._emitidos = deque(maxlen=64)
        self._closed = set()     # track_ids ya emitidos (no se re-emiten nunca)
        self._frame = 0

    def update(self, observations, frame_no=None, t_sec=None):
        """`observations`: iterable de tuplas, de la mas corta a la mas larga:

            (track_id, class_name, conf, serial_read)
            (..., (cx, cy))            centro NORMALIZADO del billete
            (..., (ancho, alto))       tamano NORMALIZADO
            (..., zona)                nombre de la zona donde cayo, o None

        Los campos de mas son opcionales para que el agregador se pueda usar en
        un test con tres lineas, que es donde se prueban las reglas de conteo.

        `serial_read` es (texto, confianza) o None si en ese frame no se leyo."""
        self._frame += 1
        frame_no = self._frame if frame_no is None else frame_no

        for obs in observations:
            track_id, class_name, conf, serial_read = obs[:4]
            centro = obs[4] if len(obs) > 4 else None
            tamano = obs[5] if len(obs) > 5 else None
            zona = obs[6] if len(obs) > 6 else None
            if track_id in self._closed:
                continue
            slot = self._open.get(track_id)
            if slot is None:
                slot = self._open[track_id] = dict(
                    classes=Counter(), confs=[], reads=[], centros=[], tamanos=[],
                    zonas=Counter(),
                    first_frame=frame_no, first_sec=t_sec,
                    frames=0, last_seen=self._frame,
                )
            slot["classes"][class_name] += 1
            if conf is not None:
                slot["confs"].append(conf)
            if serial_read and serial_read[0]:
                slot["reads"].append(serial_read)
            if centro is not None:
                slot["centros"].append(centro)
            if tamano is not None:
                slot["tamanos"].append(tamano)
            if zona is not None:
                slot["zonas"][zona] += 1
            slot["frames"] += 1
            slot["last_seen"] = self._frame

        return self._close_stale()

    def _close_stale(self):
        """Cierra los tracks que ya no se ven hace `close_after` frames."""
        emitted = []
        for track_id in [t for t, s in self._open.items()
                         if self._frame - s["last_seen"] >= self.close_after]:
            bill = self._emit(track_id)
            if bill:
                emitted.append(bill)
        return emitted

    def flush(self):
        """Cierra TODO lo que quede abierto. Se llama al terminar el video o al
        apagar el detector: un billete a medio cerrar es un billete perdido."""
        emitted = []
        for track_id in list(self._open):
            bill = self._emit(track_id)
            if bill:
                emitted.append(bill)
        return emitted

    def _centro(self, slot):
        centros = slot["centros"]
        if not centros:
            return None
        return (sum(c[0] for c in centros) / len(centros),
                sum(c[1] for c in centros) / len(centros))

    def _lado_corto(self, slot):
        """Lado corto promedio del billete, normalizado. None si no se midio."""
        tamanos = slot.get("tamanos") or []
        if not tamanos:
            return None
        return sum(min(t) for t in tamanos) / len(tamanos)

    def _es_fragmento(self, track_id, slot):
        """True si este track es un id nuevo para un billete que ya se seguia.

        GANA EL QUE APARECIO PRIMERO. Un fragmento es, por definicion, un
        segundo id para un objeto que ya se venia siguiendo, asi que el mas
        viejo es el de verdad.

        Antes ganaba el que tuviera mas frames, y tenia un agujero: el descarte
        se decide cuando el track CIERRA, comparando los frames que cada uno
        lleva EN ESE MOMENTO. El que nacio primero es tambien el que cierra
        primero; si todavia no era el mas largo no descartaba a nadie, y cuando
        cerraba el otro el primero ya no estaba entre los abiertos. Dos filas
        para un billete. La edad, en cambio, es definitiva desde el primer
        frame -- y por eso ademas se puede decidir sin esperar a que el track
        termine, que es lo que habilita escribir el billete apenas se estabiliza.

        Los dos tienen que haber CONVIVIDO en el tiempo. Sin eso, el criterio
        descartaria todos los billetes que se apoyen en el mismo punto de la
        bandeja a lo largo del dia: dos billetes en el mismo lugar en momentos
        distintos son dos billetes.

        Se miran los tracks abiertos Y los ya emitidos: el mas viejo es el que
        cierra primero, asi que cuando le toca al fragmento el original ya no
        esta entre los abiertos."""
        centro = self._centro(slot)
        if centro is None or not slot["classes"]:
            return False
        denom = slot["classes"].most_common(1)[0][0]

        for otro in self._candidatos(track_id, denom, slot):
            otro_centro = self._centro(otro)
            if otro_centro is None:
                continue
            # El umbral sale del tamano del billete mas chico de los dos: dos
            # billetes distintos, por pegados que esten, tienen los centros a
            # por lo menos un lado corto de distancia.
            lados = [l for l in (self._lado_corto(slot), self._lado_corto(otro))
                     if l is not None]
            limite = (min(lados) * DIST_MISMO_OBJETO) if lados else DIST_MINIMA
            limite = max(limite, DIST_MINIMA)
            dx = centro[0] - otro_centro[0]
            dy = centro[1] - otro_centro[1]
            if (dx * dx + dy * dy) ** 0.5 <= limite:
                return True
        return False

    def _candidatos(self, track_id, denom, slot):
        """Los tracks que podrian ser "el billete de verdad" de este fragmento:
        los que nacieron antes y convivieron con este, abiertos o ya emitidos."""
        for otro_id, otro in self._open.items():
            if otro_id == track_id:
                continue
            if not otro["classes"] or otro["classes"].most_common(1)[0][0] != denom:
                continue
            if not self._nacio_antes(otro, slot):
                continue
            if not self._convivieron(otro, slot, self._frame):
                continue
            yield otro

        for otro in self._emitidos:
            if otro["denom"] != denom:
                continue
            if not self._nacio_antes(otro, slot):
                continue
            if not self._convivieron(otro, slot, otro["last_seen"]):
                continue
            yield otro

    @staticmethod
    def _nacio_antes(otro, slot):
        """Empate de nacimiento: desempata el largo, para que la respuesta no
        dependa del orden del diccionario."""
        if otro["first_frame"] != slot["first_frame"]:
            return otro["first_frame"] < slot["first_frame"]
        return otro["frames"] > slot["frames"]

    @staticmethod
    def _convivieron(otro, slot, fin_otro):
        """True si los dos tracks estuvieron vivos a la vez.

        Es lo que hace concluyente la prueba: dos billetes distintos apoyados en
        el mismo lugar en momentos distintos son dos billetes. Solo si estuvieron
        ahi AL MISMO TIEMPO uno de los dos sobra."""
        return otro["first_frame"] <= slot["last_seen"] and slot["first_frame"] <= fin_otro

    def _emit(self, track_id):
        slot = self._open.get(track_id)
        if slot is not None and self.descartar_fragmentos \
                and self._es_fragmento(track_id, slot):
            # Se marca como cerrado igual: el track existio, simplemente no era
            # un billete aparte. Sin marcarlo, volveria a intentar emitirse.
            self._open.pop(track_id, None)
            self._closed.add(track_id)
            self.fragmentos_descartados += 1
            return None
        slot = self._open.pop(track_id, None)
        self._closed.add(track_id)
        if slot is None or slot["frames"] < self.min_frames:
            # Un billete que se fue antes de llegar al umbral. Casi siempre es
            # ruido del modelo, pero tambien puede ser un billete de verdad que
            # paso demasiado rapido -- y ESE no se cuenta y no avisa. Por eso se
            # lleva la cuenta y se muestra: si el numero sube, la mano va mas
            # rapido de lo que el sistema aguanta y hay que bajar min_frames o
            # pedir que apoyen el billete un instante mas.
            self.parpadeos += 1
            return None

        # El promedio y no la ultima posicion: un billete quieto en la bandeja
        # tiene un centro estable, y promediar cancela el temblor de la caja.
        centro = self._centro(slot)
        pos_x, pos_y = centro if centro else (None, None)

        # La denominacion se VOTA entre todos los frames del track, y el voto
        # tiene que ser CLARO. Si el modelo dijo $1.000 en 12 frames y $2.000 en
        # 11, quedarse con $1.000 porque gano por uno es inventar precision que
        # no existe: la diferencia entre esas dos respuestas son mil pesos.
        #
        # Un voto flojo no descarta el billete -- el billete existe y hay que
        # contarlo -- pero lo marca DUDOSO, que es lo que despues permite
        # buscarlo en el reporte y mirar su snapshot en vez de descubrir el
        # error cuando la caja no cierra.
        denom, votos = slot["classes"].most_common(1)[0]
        total_votos = sum(slot["classes"].values()) or 1
        voto = votos / total_votos
        voto_flojo = voto < self.voto_minimo
        # La zona tambien se VOTA, por la misma razon que la denominacion: un
        # billete que se apoya sobre el borde entra y sale de la zona mientras
        # la mano lo acomoda. Quedarse con el ultimo frame lo mandaria a la zona
        # donde justo estaba cuando la mano se fue.
        zona = slot["zonas"].most_common(1)[0][0] if slot["zonas"] else None
        denom_conf = sum(slot["confs"]) / len(slot["confs"]) if slot["confs"] else None
        serial, serial_conf, serial_ok = serial_consensus(slot["reads"])

        if voto_flojo:
            status = "doubtful"
            self.dudosos_por_voto += 1
            segunda = slot["classes"].most_common(2)
            log.warning("denominacion dudosa: %s con %d%% de los votos"
                        "%s -- el billete se cuenta pero queda marcado",
                        denom, round(voto * 100),
                        (" contra %s con %d%%" % (
                            segunda[1][0], round(segunda[1][1] * 100 / total_votos)))
                        if len(segunda) > 1 else "")
        elif serial is None:
            status = "unreadable"
        elif not serial_ok:
            status = "doubtful"
        else:
            status = "ok"

        bill = dict(
            track_ref=track_id,
            denom_code=denom,
            denom_conf=denom_conf,
            denom_voto=voto,
            serial_text=serial,
            serial_conf=serial_conf,
            status_code=status,
            frames_read=slot["frames"],
            video_frame=slot["first_frame"],
            video_time_sec=slot["first_sec"],
            pos_x=pos_x, pos_y=pos_y,
            zona=zona,
            reads=list(slot["reads"]),
        )
        self._emitidos.append({
            "denom": denom,
            "centros": list(slot["centros"]),
            "tamanos": list(slot["tamanos"]),
            "first_frame": slot["first_frame"],
            "last_seen": slot["last_seen"],
            "frames": slot["frames"],
        })
        if self.on_close:
            self.on_close(bill)
        return bill

    @property
    def open_tracks(self):
        return len(self._open)

    @property
    def tracks_abiertos(self):
        """Los ids que siguen vivos. Lo usa el barrido de snapshots."""
        return list(self._open)

    def estado_de(self, track_id):
        """(estado, frames_vistos, frames_necesarios) para dibujar el track.

        Tres estados, que son el ciclo de vida completo visto en pantalla:

          contando  Todavia no llego al umbral. Gris, con el contador 3/7.
          contado   Llego y no hay otro track encima: es un billete. Verde.
          fallido   Llego pero hay otro track en el mismo lugar: es el mismo
                    billete con dos ids y no se va a contar. Rojo.

        El chequeo de fragmento se hace EN VIVO, no al cerrar el track. Si se
        esperara al cierre, el rojo aparecería cuando el billete ya no esta en
        pantalla -- o sea nunca se veria."""
        if track_id in self._closed:
            return "contado", 0, self.min_frames
        slot = self._open.get(track_id)
        if slot is None:
            return "contando", 0, self.min_frames
        vistos = slot["frames"]
        if vistos < self.min_frames:
            return "contando", vistos, self.min_frames
        if self.descartar_fragmentos and self._es_fragmento(track_id, slot):
            return "fallido", vistos, self.min_frames
        return "contado", vistos, self.min_frames
