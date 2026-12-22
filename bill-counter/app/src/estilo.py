"""
estilo.py -- Como se ve cada billete en el video.

Tres estados y nada mas, porque el ciclo de vida de un billete es una sola cosa
que pasa tres veces:

    CONTANDO   gris, con un contador 3/7. Lo estoy viendo pero todavia no se si
               es un billete de verdad.
    CONTADO    verde. Llego al umbral y no es un fragmento: es un billete.
    FALLIDO    rojo. Llego al umbral pero hay otro track encima: es el mismo
               billete con dos ids, y no se cuenta.

El VALOR va como texto arriba de la caja, no como color. Antes habia un color por
denominacion ademas de los estados, y el resultado era que el color no
significaba nada estable: la misma caja cambiaba de sentido segun el momento.
El color dice QUE ESTA PASANDO -- que es lo que cambia en vivo y hay que mirar --
y el texto dice CUANTO VALE.

Pura data, sin OpenCV ni GUI: se serializa a JSON para que el Studio y el
detector lean EXACTAMENTE la misma configuracion. Los colores se guardan en BGR,
el orden de OpenCV, para que el detector no convierta nada en el loop de video.
"""

import json
import os
from dataclasses import asdict, dataclass, field, fields


@dataclass
class Estilo:
    # ---- los tres estados ----
    color_contando: list = field(default_factory=lambda: [170, 170, 170])   # gris
    color_contado: list = field(default_factory=lambda: [90, 220, 90])      # verde
    color_fallido: list = field(default_factory=lambda: [80, 80, 240])      # rojo

    # ---- cajas y texto ----
    box_thickness: int = 2
    show_label: bool = True          # el valor del billete
    show_conf: bool = False          # la confianza del modelo
    show_progress: bool = True       # el contador 3/7 mientras cuenta
    label_scale: float = 0.6
    label_thickness: int = 1
    # Recuadro oscuro detras del texto, 0..1 de opacidad. 0 = sin recuadro.
    # Reemplaza al contorno viejo, que dibujaba el texto DOS veces (una en
    # negro mas grueso) y por eso dejaba una sombra corrida a la derecha.
    label_fondo: float = 0.0

    # ---- zona ----
    zone_color: list = field(default_factory=lambda: [120, 220, 120])
    zone_thickness: int = 2
    zone_dim_outside: float = 0.35   # cuanto se oscurece lo de afuera; 0 = nada
    zone_label: str = "zona de conteo"

    # ---- HUD ----
    hud_show: bool = True
    hud_scale: float = 0.5

    # ------------------------------------------------------------------ io
    @classmethod
    def load(cls, path):
        """Lee el JSON. Un archivo ausente, roto o de una version vieja devuelve
        los defaults para lo que falte: el estilo NUNCA puede voltear el detector."""
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        validos = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in validos})

    def to_dict(self):
        """El estilo como dict plano. Lo usa la web para /api/estilo y el Studio
        para dibujar los controles cuando el detector todavia no contesta."""
        return asdict(self)

    def save(self, path):
        """Escritura atomica: el detector puede estar leyendo justo ahora."""
        carpeta = os.path.dirname(os.path.abspath(path))
        if carpeta:
            os.makedirs(carpeta, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(asdict(self), fh, indent=2, ensure_ascii=False)
        os.replace(tmp, path)

    # --------------------------------------------------------------- colores
    def color_de(self, estado):
        """El color que le toca a una caja segun su estado. Nada mas."""
        return tuple(getattr(self, "color_" + estado, self.color_contando))


class EstiloVivo:
    """Mantiene el estilo al dia releyendo el archivo cuando cambia.

    Igual que la calibracion de zonas: se puede tocar un color en el Studio y
    verlo en el video sin reiniciar el detector. Chequear el mtime es un stat;
    parsear el JSON no, asi que solo se relee si cambio de verdad."""

    def __init__(self, path, check_every=15):
        self.path = path
        self.check_every = max(1, int(check_every))
        self.estilo = Estilo.load(path)
        self._mtime = self._stat()
        self._frames = 0

    def _stat(self):
        try:
            return os.path.getmtime(self.path)
        except OSError:
            return None

    def tick(self):
        self._frames += 1
        if self._frames % self.check_every:
            return False
        mtime = self._stat()
        if mtime == self._mtime:
            return False
        self._mtime = mtime
        self.estilo = Estilo.load(self.path)
        return True
