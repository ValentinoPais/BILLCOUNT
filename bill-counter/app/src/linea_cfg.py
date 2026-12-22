"""
linea_cfg.py -- La linea de conteo: donde esta y para que lado cuenta.

Vive en el MISMO archivo que las zonas (zones.json) porque es la misma
calibracion: donde mira el sistema. Separarlo en dos archivos seria dos cosas
que se pueden desincronizar sin ganar nada.

Coordenadas normalizadas 0..1, igual que todo lo demas: la calibracion no
depende de la resolucion.
"""

from .geometry import lado_de_la_linea, _se_cortan

# Ancho de la banda muerta a cada lado de la linea, normalizado. Un billete
# tiene ~0,12 de lado corto y un temblor de deteccion es ~0,005: 0,02 esta
# comodamente en el medio. Es lo que separa "paso" de "esta apoyado ahi".
MARGEN = 0.02


class Linea:
    """Dos puntos y un sentido.

    `sentido` es +1 o -1 y dice cual de los dos cruces cuenta. Existe porque un
    billete que va y vuelve cruza dos veces: sin sentido, mover el fajo para
    atras sumaria de nuevo -- que es exactamente uno de los problemas que la
    linea viene a resolver."""

    __slots__ = ("a", "b", "sentido", "nombre", "margen")

    def __init__(self, a=None, b=None, sentido=1, nombre="línea de conteo",
                 margen=MARGEN):
        self.a = tuple(a) if a else None
        self.b = tuple(b) if b else None
        self.sentido = 1 if int(sentido or 1) >= 0 else -1
        self.nombre = nombre
        self.margen = float(margen)

    @property
    def activa(self):
        return bool(self.a and self.b and self.a != self.b)

    def lado(self, p):
        """De que lado esta el punto: +1, -1, o 0 si esta DENTRO DE LA BANDA.

        La banda es lo que hace que esto ande en el mundo real. Un billete
        apoyado justo sobre la linea tiembla un pixel para cada lado: sin banda,
        cada temblor es un cambio de signo y cada cambio de signo un billete.
        Con banda, el temblor nunca llega a estar "de un lado", asi que no pasa
        nada -- y un billete que de verdad pasa sale de la banda del otro lado y
        se cuenta una sola vez."""
        if not self.activa or p is None:
            return 0
        if self.margen > 0 and self.distancia(p) < self.margen:
            return 0
        return lado_de_la_linea(self.a, self.b, p)

    def distancia(self, p):
        """Distancia del punto a la RECTA, en unidades normalizadas."""
        ax, ay = self.a
        bx, by = self.b
        dx, dy = bx - ax, by - ay
        largo = (dx * dx + dy * dy) ** 0.5
        if largo == 0:
            return 0.0
        return abs(dx * (p[1] - ay) - dy * (p[0] - ax)) / largo

    def cruzo(self, antes, ahora, lado_antes=None):
        """True si el movimiento antes->ahora cruza la linea EN EL SENTIDO que
        cuenta. El cruce al reves devuelve False a proposito: no resta, porque
        un billete que se retira nunca se conto.

        `antes` tiene que ser la ultima posicion en la que el billete estuvo
        CLARAMENTE de un lado (fuera de la banda), no la del frame anterior. Si
        no, un billete que se frena sobre la linea y despues sigue nunca muestra
        un cambio de lado: cruzo y no se conto."""
        if not self.activa or ahora is None:
            return False
        if lado_antes is None:
            lado_antes = self.lado(antes)
        lado_ahora = self.lado(ahora)
        if not lado_antes or not lado_ahora or lado_ahora == lado_antes:
            return False
        # Ademas de cambiar de lado, el movimiento tiene que cortar el SEGMENTO:
        # si no, un billete que rodea la punta de la linea contaria igual.
        if antes is not None and not _se_cortan(antes, ahora, self.a, self.b):
            return False
        return lado_ahora == self.sentido

    def a_px(self, w, h):
        if not self.activa:
            return None
        return ((int(round(self.a[0] * w)), int(round(self.a[1] * h))),
                (int(round(self.b[0] * w)), int(round(self.b[1] * h))))

    def flecha_px(self, w, h, largo=0.06):
        """Los dos puntos de una flecha perpendicular, para DIBUJAR el sentido.

        Sin esto el sentido es un numero invisible en un archivo, y la mitad de
        las veces esta al reves."""
        if not self.activa:
            return None
        ax, ay = self.a
        bx, by = self.b
        mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
        dx, dy = bx - ax, by - ay
        largo_linea = (dx * dx + dy * dy) ** 0.5 or 1.0
        # Normal a la izquierda de a->b, que es el sentido +1.
        nx, ny = -dy / largo_linea, dx / largo_linea
        nx, ny = nx * self.sentido, ny * self.sentido
        return ((int(round(mx * w)), int(round(my * h))),
                (int(round((mx + nx * largo) * w)),
                 int(round((my + ny * largo) * h))))

    def a_dict(self):
        return {"a": list(self.a) if self.a else None,
                "b": list(self.b) if self.b else None,
                "sentido": self.sentido, "nombre": self.nombre,
                "margen": self.margen}

    @classmethod
    def desde_dict(cls, d):
        if not isinstance(d, dict):
            return cls()
        try:
            a = d.get("a") and [float(v) for v in d["a"]]
            b = d.get("b") and [float(v) for v in d["b"]]
        except (TypeError, ValueError):
            return cls()
        if a and len(a) != 2:
            a = None
        if b and len(b) != 2:
            b = None
        try:
            margen = float(d.get("margen", MARGEN))
        except (TypeError, ValueError):
            margen = MARGEN
        return cls(a=a, b=b, sentido=d.get("sentido", 1),
                   nombre=str(d.get("nombre") or "línea de conteo"),
                   margen=margen)

    def __repr__(self):
        if not self.activa:
            return "Linea(sin dibujar)"
        return "Linea(%s -> %s, sentido=%+d)" % (self.a, self.b, self.sentido)
