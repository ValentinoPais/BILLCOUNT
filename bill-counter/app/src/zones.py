"""
zones.py -- La geometria de conteo: una o varias zonas, poligonales.

Una zona hace una sola cosa: SOLO se cuenta lo que esta adentro. Sin esto, el
detector cuenta el fajo que espera al costado, el billete que quedo en el
escritorio y lo que sea que el modelo confunda con un billete en el fondo. Es un
filtro por DONDE ESTA el billete, no por de donde viene.

(La linea de cruce y la zona de origen existian en el sistema del que sale este
codigo y se descartaron: describen un objeto que VIAJA de un lado a otro, que no
es lo que hace un billete apoyado en una bandeja.)

Dos cosas cambiaron respecto de la primera version:

  POLIGONO EN VEZ DE RECTANGULO. Una bandeja apoyada en diagonal, o una mesa con
  una esquina ocupada por el monitor, no es un rectangulo; forzarla a serlo
  obliga a elegir entre dejar afuera billetes que se cuentan o dejar adentro
  media oficina. El rectangulo sigue existiendo como forma COMODA DE DIBUJAR
  (dos clicks), pero adentro del sistema es un poligono de cuatro puntos: una
  sola forma que mantener, probar y explicar.

  VARIAS ZONAS. Cada billete queda asociado a la zona donde se conto, y eso es
  lo que despues permite separar los totales por puesto. Con una sola caja, dos
  empleados contando en la misma mesa son un solo numero.

Las coordenadas van NORMALIZADAS (0..1): asi la calibracion no depende de la
resolucion, y bajar el stream a 1080p o cambiar de camara no la rompe.

El archivo se relee solo cuando cambia su mtime, asi se puede recalibrar con el
detector andando, sin reiniciar el contenedor.
"""

import json
import logging
import os

from .geometry import (punto_en_poligono, poligono_a_px,
                       rectangulo_a_poligono)
from .linea_cfg import Linea

log = logging.getLogger("zones")

VERSION = 2

# Lo que entra en un id de zona. Corto y sin acentos: viaja a la base de datos,
# a los reportes y a los nombres de archivo.
_LIMPIO = "abcdefghijklmnopqrstuvwxyz0123456789_"
_ACENTOS = {"á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ü": "u", "ñ": "n"}


def slug(texto):
    """Nombre legible -> id corto y estable. 'Caja N° 1' -> 'caja_n_1'."""
    texto = (texto or "").strip().lower()
    for a, b in _ACENTOS.items():
        texto = texto.replace(a, b)
    limpio = "".join(c if c in _LIMPIO else "_" for c in texto)
    while "__" in limpio:
        limpio = limpio.replace("__", "_")
    return limpio.strip("_")[:32] or "zona"


class Zona:
    """Una zona de conteo. `puntos` va normalizado 0..1.

    `id` es la identidad PERMANENTE de la zona y `nombre` es solo la etiqueta.
    Estan separados a proposito: renombrar "bandeja" a "caja 1" no puede partir
    el historial en dos zonas distintas, y sin un id aparte eso es exactamente
    lo que pasa. En un archivo escrito a mano el id se puede omitir: se deriva
    del nombre, que es estable mientras nadie lo cambie."""

    __slots__ = ("id", "nombre", "puntos", "cuenta")

    def __init__(self, nombre="zona de conteo", puntos=None, cuenta=True, id=None):
        self.nombre = nombre
        self.id = id or slug(nombre)
        self.puntos = [[float(p[0]), float(p[1])] for p in (puntos or [])]
        self.cuenta = bool(cuenta)

    def valida(self):
        return len(self.puntos) >= 3

    def contiene(self, x, y):
        return punto_en_poligono(x, y, self.puntos)

    def a_px(self, w, h):
        return poligono_a_px(self.puntos, w, h)

    def rectangulo(self):
        """La caja que la contiene, normalizada. None si no tiene puntos."""
        if not self.puntos:
            return None
        xs = [p[0] for p in self.puntos]
        ys = [p[1] for p in self.puntos]
        return [min(xs), min(ys), max(xs), max(ys)]

    def a_dict(self):
        return {"id": self.id, "nombre": self.nombre,
                "puntos": self.puntos, "cuenta": self.cuenta}

    @classmethod
    def desde_dict(cls, d):
        if not isinstance(d, dict):
            return None
        puntos = d.get("puntos")
        if not isinstance(puntos, (list, tuple)):
            return None
        limpios = []
        for p in puntos:
            if not isinstance(p, (list, tuple)) or len(p) != 2:
                return None
            try:
                limpios.append([float(p[0]), float(p[1])])
            except (TypeError, ValueError):
                return None
        z = cls(nombre=str(d.get("nombre") or "zona"), puntos=limpios,
                cuenta=d.get("cuenta", True), id=d.get("id"))
        return z if z.valida() else None

    def __repr__(self):
        return "Zona(%s, %r, %d puntos, cuenta=%s)" % (
            self.id, self.nombre, len(self.puntos), self.cuenta)


def load_linea(path):
    """Lee la linea de conteo de zones.json. Nunca levanta.

    Vive en el mismo archivo que las zonas porque es la misma calibracion:
    donde mira el sistema. Dos archivos serian dos cosas que se desincronizan
    sin ganar nada."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return Linea()
    if not isinstance(data, dict):
        return Linea()
    return Linea.desde_dict(data.get("linea") or {})


def load(path):
    """Lee zones.json. Devuelve SIEMPRE una lista de Zona, nunca levanta.

    Un archivo ausente o roto no puede voltear el detector: sin zonas se cuenta
    todo el cuadro, que es un default razonable y ademas visible (no hay
    rectangulo dibujado, asi que se nota).

    Lee los dos formatos. El viejo era {"mask_zone": [x1,y1,x2,y2]} -- un solo
    rectangulo -- y se convierte al vuelo en un poligono de cuatro puntos: una
    calibracion que ya estaba hecha y andando no se pierde por cambiar el
    formato."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        log.error("zones.json ilegible (%s); se cuenta todo el cuadro", exc)
        return []
    return desde_dict(data)


def desde_dict(data):
    """dict -> lista de Zona. Entiende el formato nuevo y el viejo."""
    if not isinstance(data, dict):
        log.error("zones.json no es un objeto; se cuenta todo el cuadro")
        return []

    crudas = data.get("zonas")
    if isinstance(crudas, (list, tuple)):
        zonas = []
        for c in crudas:
            z = Zona.desde_dict(c)
            if z is None:
                log.error("una zona de zones.json esta mal escrita y se ignora: %r", c)
                continue
            zonas.append(z)
        return zonas

    # Formato viejo: un unico rectangulo.
    puntos = rectangulo_a_poligono(data.get("mask_zone"))
    if puntos:
        return [Zona(nombre="zona de conteo", puntos=puntos)]
    return []


def save(path, zonas, linea=None):
    """Escribe zones.json de forma ATOMICA.

    Sin el rename, el detector puede leer justo cuando el Studio esta
    escribiendo y agarrar JSON a medio escribir. Escribir al lado y renombrar
    hace que el cambio sea instantaneo para el lector."""
    data = {"version": VERSION,
            "zonas": [z.a_dict() for z in zonas if z.valida()],
            "linea": (linea or Linea()).a_dict()}
    carpeta = os.path.dirname(os.path.abspath(path))
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    return data


class ZoneConfig:
    """Mantiene la calibracion al dia releyendo el archivo cuando cambia.

    Chequear el mtime es barato (un stat), leer y parsear no. Por eso se chequea
    cada `check_every` frames y solo se relee si el archivo cambio de verdad."""

    def __init__(self, path, check_every=30):
        self.path = path
        self.check_every = max(1, int(check_every))
        self.zonas = load(path)
        self.linea = load_linea(path)
        self._mtime = self._stat()
        self._frames = 0

    def _stat(self):
        try:
            return os.path.getmtime(self.path)
        except OSError:
            return None

    def tick(self):
        """Llamar una vez por frame. True si la calibracion cambio recien."""
        self._frames += 1
        if self._frames % self.check_every:
            return False
        mtime = self._stat()
        if mtime == self._mtime:
            return False
        self._mtime = mtime
        self.zonas = load(self.path)
        self.linea = load_linea(self.path)
        log.info("calibracion recargada: %d zona(s) -- %s  |  linea: %s",
                 len(self.zonas),
                 ", ".join(z.nombre for z in self.zonas) or "ninguna",
                 self.linea if self.linea.activa else "sin dibujar")
        return True

    # ------------------------------------------------------------ consultas
    @property
    def hay_zonas(self):
        """True si hay al menos una zona que cuente. Sin ninguna, todo cuenta."""
        return any(z.cuenta for z in self.zonas)

    def zona_de(self, x, y):
        """En que zona cae el punto (normalizado), o None.

        Devuelve la PRIMERA que lo contiene. Con zonas superpuestas gana la que
        este antes en la lista, que es la que se dibujo primero: una regla
        arbitraria pero estable, y estable es lo que importa -- un billete no
        puede cambiar de zona entre un frame y el siguiente."""
        for z in self.zonas:
            if z.cuenta and z.contiene(x, y):
                return z
        return None

    def cuenta(self, x, y):
        """True si el punto normalizado se cuenta."""
        if not self.hay_zonas:
            return True
        return self.zona_de(x, y) is not None

    def poligonos_px(self, w, h):
        """[(zona, [(px, py), ...]), ...] para dibujar sobre ESTE frame."""
        return [(z, z.a_px(w, h)) for z in self.zonas if z.valida()]
