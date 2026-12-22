"""
snapshots.py -- Un recorte guardado de cada billete contado.

Para que sirve, y por que es la pieza que hace auditable todo lo demas: la
tabla dice "un $10.000 a las 14:32". El snapshot es lo que permite MIRARLO. Sin
eso, cuando la caja no cierra, la unica respuesta posible es "el sistema dice
que si" -- que no le sirve a nadie, y menos al dueno que esta tratando de
entender que paso con su plata.

Es tambien lo que evita meter reconocimiento de personas en el sistema: el
frame va al dueno y el dueno reconoce. En la base no queda ni un dato personal.

EL PROBLEMA DE CUANDO SACARLA. El billete se escribe recien cuando su track se
cierra, o sea cuando el billete YA NO ESTA en cuadro: en ese momento no hay nada
que recortar. Por eso se guarda el mejor recorte MIENTRAS se lo ve, en memoria,
y se escribe al disco cuando el billete se confirma. "Mejor" es el frame de
mayor confianza: es el que mas se parece a un billete bien visible y sin mano
encima.

La memoria esta acotada por diseno: un recorte es de unos 200x100 px y solo hay
uno por track abierto -- con 8 tracks simultaneos, menos de un megabyte.
"""

import hashlib
import logging
import os
import time

log = logging.getLogger("snapshots")

# Calidad del JPEG. 80 alcanza para leer una denominacion y una cara; subirlo
# multiplica el espacio (mil billetes por dia, todos los dias) sin que se vea
# mejor a este tamano.
CALIDAD = 80
# Cuanto se agranda la caja al recortar, en fraccion del lado. Un poco de
# contexto alrededor ayuda a entender la foto: se ve la mesa, el fajo, la mano.
MARGEN = 0.15


class Snapshots:
    """Guarda el mejor recorte de cada track y lo escribe cuando se confirma.

    `carpeta` es donde van los archivos; vacio = apagado. Todo es best-effort:
    un snapshot que falla NO puede impedir que el billete se cuente. La fila del
    conteo es lo que no se puede perder; la foto es una ayuda."""

    def __init__(self, carpeta, cv2=None, calidad=CALIDAD, margen=MARGEN):
        self.carpeta = carpeta or ""
        self.cv2 = cv2
        self.calidad = calidad
        self.margen = margen
        self._mejor = {}          # track_id -> (conf, jpeg_bytes)
        self.guardados = 0
        self.fallados = 0

    @property
    def enabled(self):
        return bool(self.carpeta) and self.cv2 is not None

    # ------------------------------------------------------------ captura
    def ofrecer(self, track_id, frame, box, conf):
        """Ofrece el frame actual como candidato a foto de este billete.

        Se queda con el de mayor confianza. Se codifica a JPEG ACA y no al
        final: guardar el recorte crudo obligaria a quedarse con un pedazo de
        numpy por track, y a que el frame siguiente no lo pise."""
        if not self.enabled or conf is None:
            return
        anterior = self._mejor.get(track_id)
        if anterior is not None and conf <= anterior[0]:
            return
        jpeg = self._recortar(frame, box)
        if jpeg is not None:
            self._mejor[track_id] = (conf, jpeg)

    def _recortar(self, frame, box):
        alto, ancho = frame.shape[:2]
        x1, y1, x2, y2 = [float(v) for v in box]
        x1, x2 = min(x1, x2), max(x1, x2)
        y1, y2 = min(y1, y2), max(y1, y2)
        mx = (x2 - x1) * self.margen
        my = (y2 - y1) * self.margen
        x1 = max(0, int(x1 - mx))
        y1 = max(0, int(y1 - my))
        x2 = min(ancho, int(x2 + mx))
        y2 = min(alto, int(y2 + my))
        if x2 - x1 < 8 or y2 - y1 < 8:
            return None
        try:
            ok, buf = self.cv2.imencode(
                ".jpg", frame[y1:y2, x1:x2],
                [int(self.cv2.IMWRITE_JPEG_QUALITY), self.calidad])
        except Exception as exc:
            log.debug("no pude recortar el billete: %s", exc)
            return None
        return bytes(buf) if ok else None

    # ------------------------------------------------------------ escritura
    def guardar(self, track_id, bill_uuid, cuando=None):
        """Escribe la foto del billete. Devuelve (clave, sha256, bytes) o None.

        La clave lleva la FECHA adelante para que la carpeta no termine con un
        millon de archivos sueltos: con mil billetes por dia, un solo directorio
        plano se vuelve imposible de abrir en unos meses."""
        datos = self._mejor.pop(track_id, None)
        if not self.enabled or datos is None:
            return None
        jpeg = datos[1]
        dia = time.strftime("%Y-%m-%d", time.gmtime(cuando) if cuando else time.gmtime())
        nombre = "%s.jpg" % bill_uuid
        clave = "%s/%s" % (dia, nombre)
        destino = os.path.join(self.carpeta, dia, nombre)
        try:
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            # Escritura atomica: nadie puede leer un JPEG a medio escribir.
            tmp = destino + ".tmp"
            with open(tmp, "wb") as fh:
                fh.write(jpeg)
            os.replace(tmp, destino)
        except OSError as exc:
            self.fallados += 1
            log.error("no pude guardar el snapshot de %s (%s); el billete se "
                      "cuenta igual", clave, exc)
            return None
        self.guardados += 1
        # digest() y NO hexdigest(): la columna es BINARY(32), o sea los 32 bytes
        # crudos. El hex son 64 caracteres y MySQL lo rechaza entero con "Data
        # too long" -- y como la imagen es best-effort, el error se traga y el
        # billete queda sin foto sin que nadie se entere. Para mirarlo a ojo
        # desde SQL: HEX(sha256).
        return clave, hashlib.sha256(jpeg).digest(), len(jpeg)

    def olvidar(self, track_id):
        """Tira el recorte de un track que no va a ser un billete.

        Sin esto, cada fragmento descartado y cada parpadeo se quedarian con su
        recorte en memoria para siempre."""
        self._mejor.pop(track_id, None)

    def olvidar_todo_menos(self, track_ids):
        """Red de seguridad: suelta lo que ya no corresponde a ningun track.

        El agregador cierra tracks por su cuenta (fragmentos, parpadeos) y no
        siempre avisa. Barrer contra la lista de tracks abiertos es mas robusto
        que confiar en que cada camino se acuerde de limpiar."""
        vivos = set(track_ids)
        for tid in [t for t in self._mejor if t not in vivos]:
            del self._mejor[tid]

    @property
    def en_memoria(self):
        return len(self._mejor)
