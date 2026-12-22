"""
configuracion.py -- TODO el sistema en un solo archivo portable.

La idea: se configura el sistema en una maquina, se manda UN archivo, y del
otro lado el sistema se reinterpreta entero con eso. Hoy la configuracion esta
partida en tres lugares (.env, zones.json, estilo.json) y ninguno de los tres
viaja bien: el .env tiene rutas y contrasenas de esta maquina, y los otros dos
son JSON sin comentarios que no dicen que significa cada numero.

Tres decisiones que valen la pena explicar:

1. NO HAY SECRETOS ADENTRO. Ni la URL de la camara, ni la clave de la base.
   El archivo esta hecho para mandarse por mail o por chat, y una URL de RTSP
   lleva usuario y contrasena adentro. En vez del secreto va el NOMBRE de la
   variable de entorno donde vive, que se completa en cada maquina. Asi el
   config se puede mandar sin revisar nada.

2. TODO LO GEOMETRICO VA NORMALIZADO 0..1. Un config armado mirando un preview
   de 960 tiene que funcionar igual en una camara de 4K. Con pixeles, mudar la
   configuracion de una maquina a otra seria mudar un error.

3. `version` ARRIBA DE TODO. Un archivo que se manda por ahi vuelve meses
   despues; sin version, un config viejo se lee "bien" con los campos que
   cambiaron de significado, que es peor que no leerlo.

Este modulo define el formato, lo lee, lo escribe con comentarios, lo valida y
sabe armarlo a partir de la configuracion vieja. Todavia NO esta enganchado al
detector: eso es un paso aparte y a proposito, para poder probar el formato sin
tocar lo que hoy cuenta bien.
"""

import os
from dataclasses import dataclass, field, fields, asdict

try:
    import toml_min
except ImportError:                                   # importado como paquete
    from . import toml_min

VERSION = 1

# Lo que entra en un id de zona. La MISMA regla que src/zones.py: viaja a la
# base de datos, a los reportes y a los nombres de archivo.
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

# Los nombres de las variables de entorno que el config NOMBRA en vez de
# contener. Estan aca para que se vea de un vistazo que es lo que nunca se
# escribe en el archivo.
SECRETOS = ("rtsp_variable", "clave_variable")


# --------------------------------------------------------------- secciones
@dataclass
class Sistema:
    nombre: str = "BillCount"
    camara_codigo: str = "cam1"
    zona_horaria: str = "-03:00"


@dataclass
class Fuente:
    tipo: str = "archivo"                 # "archivo" | "rtsp"
    archivo: str = "/data/ejemplo.mp4"
    rtsp_variable: str = "CAMARA_RTSP"
    repetir: bool = False


@dataclass
class Modelo:
    archivo: str = "models/billetes.pt"
    confianza: float = 0.30
    tamano_entrada: int = 0               # 0 = el que traiga el modelo
    dispositivo: str = "cpu"
    tracker: str = "configs/bytetrack.yaml"


@dataclass
class Conteo:
    # COMO se decide que algo es un billete. "linea" cuenta cada cruce de la
    # linea de conteo; "track" es el modelo viejo, un track estable es un
    # billete. Los tres campos de abajo son SOLO de "track".
    #
    # El default es el MISMO que el de run.py (--modo). Tiene que serlo: los
    # defaults del config son lo que pasa cuando uno no dice nada, asi que si
    # no coinciden con los del detector, el config miente.
    modo: str = "track"
    frames_minimos: int = 7
    cerrar_despues_de: int = 12
    descartar_fragmentos: bool = True
    # Modo linea: cuantos frames se miran despues y antes del cruce para votar
    # la denominacion. El cruce decide CUANDO; la ventana decide QUE.
    ventana: int = 15
    ventana_previa: int = 10
    # Que tan claro tiene que ser el voto de la denominacion. Abajo de esto el
    # billete se cuenta igual pero queda marcado dudoso.
    voto_minimo: float = 0.70


@dataclass
class LineaDeConteo:
    """Donde esta la linea y para que lado cuenta.

    `a` y `b` en null = sin linea dibujada. En modo linea eso no cuenta nada, y
    el detector lo avisa al arrancar en vez de contar cero en silencio."""
    a: list = field(default_factory=list)       # [x, y] normalizado, o vacio
    b: list = field(default_factory=list)
    sentido: int = 1                            # +1 / -1: cual de los dos cruces cuenta
    nombre: str = "línea de conteo"
    margen: float = 0.02                        # banda muerta a cada lado


@dataclass
class Publicacion:
    ancho: int = 960
    cada_n_frames: int = 1
    fps_stream: int = 25


@dataclass
class Base:
    host: str = "mysql"
    puerto: int = 3306
    nombre: str = "billcount"
    usuario: str = "billcount_app"
    clave_variable: str = "DB_PASSWORD"


@dataclass
class Apariencia:
    color_contando: list = field(default_factory=lambda: [170, 170, 170])
    color_contado: list = field(default_factory=lambda: [90, 220, 90])
    color_fallido: list = field(default_factory=lambda: [80, 80, 240])
    box_thickness: int = 2
    show_label: bool = True
    show_conf: bool = False
    show_progress: bool = True
    label_scale: float = 0.6
    label_thickness: int = 1
    label_fondo: float = 0.0
    zone_color: list = field(default_factory=lambda: [120, 220, 120])
    zone_thickness: int = 2
    zone_dim_outside: float = 0.35
    hud_show: bool = True
    hud_scale: float = 0.5


@dataclass
class Zona:
    """Una zona de conteo. El poligono es la forma general; el rectangulo es el
    caso de cuatro puntos, asi que no hacen falta dos cosas distintas.

    `id` es la identidad PERMANENTE y `nombre` es solo la etiqueta. Separados a
    proposito: renombrar "bandeja" a "caja 1" no puede partir el historial en
    dos zonas distintas, y los billetes ya contados apuntan al id. En un archivo
    escrito a mano se puede omitir: se deriva del nombre."""
    nombre: str = "zona de conteo"
    id: str = ""
    puntos: list = field(default_factory=list)    # [[x, y], ...] normalizados
    cuenta: bool = True

    def __post_init__(self):
        if not self.id:
            self.id = slug(self.nombre)

    def rectangulo(self):
        """La caja que la contiene, normalizada. None si no tiene puntos."""
        if not self.puntos:
            return None
        xs = [p[0] for p in self.puntos]
        ys = [p[1] for p in self.puntos]
        return [min(xs), min(ys), max(xs), max(ys)]

    def es_rectangulo(self):
        """True si el poligono ES su propia caja: cuatro puntos, lados rectos."""
        if len(self.puntos) != 4:
            return False
        xs = sorted(set(round(p[0], 6) for p in self.puntos))
        ys = sorted(set(round(p[1], 6) for p in self.puntos))
        return len(xs) == 2 and len(ys) == 2


@dataclass
class Config:
    version: int = VERSION
    sistema: Sistema = field(default_factory=Sistema)
    fuente: Fuente = field(default_factory=Fuente)
    modelo: Modelo = field(default_factory=Modelo)
    conteo: Conteo = field(default_factory=Conteo)
    linea: LineaDeConteo = field(default_factory=LineaDeConteo)
    publicacion: Publicacion = field(default_factory=Publicacion)
    base: Base = field(default_factory=Base)
    apariencia: Apariencia = field(default_factory=Apariencia)
    zonas: list = field(default_factory=list)          # [Zona, ...]

    # ------------------------------------------------------------ io
    @classmethod
    def desde_dict(cls, data):
        """dict -> Config, ignorando lo que no conoce.

        Ignorar y no explotar es a proposito: un config escrito por una version
        mas nueva tiene que poder leerse igual, con lo que se entienda. Lo que
        NO se puede ignorar en silencio son los errores de valor -- de eso se
        encarga `problemas()`."""
        if not isinstance(data, dict):
            raise ValueError("el config tiene que ser una tabla, no %s"
                             % type(data).__name__)
        cfg = cls(version=int(data.get("version", VERSION)))
        for f in fields(cls):
            if f.name in ("version", "zonas"):
                continue
            trozo = data.get(f.name)
            if not isinstance(trozo, dict):
                continue
            seccion = getattr(cfg, f.name)
            validos = {sf.name for sf in fields(seccion)}
            for k, v in trozo.items():
                if k in validos:
                    setattr(seccion, k, v)
        for z in data.get("zonas") or []:
            if not isinstance(z, dict):
                continue
            zona = Zona()
            for k, v in z.items():
                if k in {zf.name for zf in fields(Zona)}:
                    setattr(zona, k, v)
            cfg.zonas.append(zona)
        return cfg

    def a_dict(self):
        d = {"version": self.version}
        for f in fields(self):
            if f.name in ("version", "zonas"):
                continue
            d[f.name] = asdict(getattr(self, f.name))
        d["zonas"] = [asdict(z) for z in self.zonas]
        return d

    def a_toml(self):
        """El archivo completo, con sus comentarios. Ver `_config_a_toml`."""
        return _config_a_toml(self)

    @classmethod
    def leer(cls, path):
        with open(path, encoding="utf-8") as fh:
            return cls.desde_dict(toml_min.leer(fh.read()))

    def guardar(self, path):
        """Escritura atomica: el detector puede estar leyendo justo ahora."""
        carpeta = os.path.dirname(os.path.abspath(path))
        if carpeta:
            os.makedirs(carpeta, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(self.a_toml())
        os.replace(tmp, path)

    # -------------------------------------------------------- validacion
    def problemas(self):
        """Lista de problemas, en castellano, diciendo POR QUE importa cada uno.

        Devuelve una lista y no levanta en el primero: quien esta arreglando un
        config quiere ver todo lo que esta mal de una, no de a uno por vuelta."""
        p = []
        if self.version > VERSION:
            p.append("el config dice version %d y este sistema entiende hasta la "
                     "%d: actualizá el sistema antes de usarlo, o vas a estar "
                     "corriendo con campos que cambiaron de significado"
                     % (self.version, VERSION))
        if self.fuente.tipo not in ("archivo", "rtsp"):
            p.append("fuente.tipo tiene que ser \"archivo\" o \"rtsp\", no %r"
                     % (self.fuente.tipo,))
        if self.fuente.tipo == "archivo" and not self.fuente.archivo:
            p.append("fuente.tipo es \"archivo\" pero fuente.archivo está vacío")
        if self.fuente.tipo == "rtsp" and not self.fuente.rtsp_variable:
            p.append("fuente.tipo es \"rtsp\" pero no dice en qué variable de "
                     "entorno está la URL (fuente.rtsp_variable)")
        if not 0.0 < self.modelo.confianza <= 1.0:
            p.append("modelo.confianza tiene que estar entre 0 y 1, no %s"
                     % (self.modelo.confianza,))
        if self.conteo.frames_minimos < 1:
            p.append("conteo.frames_minimos tiene que ser 1 o más")
        if self.conteo.cerrar_despues_de >= 60:
            p.append("conteo.cerrar_despues_de (%s) tiene que ser MENOR que el "
                     "track_buffer de ByteTrack (60): si se cierra antes que el "
                     "tracker, un billete que el tracker todavía podía reasociar "
                     "se cuenta dos veces" % (self.conteo.cerrar_despues_de,))
        if self.conteo.modo not in ("linea", "track"):
            p.append("conteo.modo tiene que ser \"linea\" o \"track\", no %r"
                     % (self.conteo.modo,))
        if not 0.0 < self.conteo.voto_minimo <= 1.0:
            p.append("conteo.voto_minimo es una fracción de 0 a 1, no %s"
                     % (self.conteo.voto_minimo,))
        p += self._problemas_de_linea()
        if self.publicacion.cada_n_frames < 1:
            p.append("publicacion.cada_n_frames tiene que ser 1 o más "
                     "(1 = publicar todos)")
        if self.publicacion.ancho and self.publicacion.ancho < 320:
            p.append("publicacion.ancho de %s es tan chico que no se va a poder "
                     "calibrar mirándolo" % (self.publicacion.ancho,))
        p += self._problemas_de_zonas()
        p += self._problemas_de_apariencia()
        p += self._problemas_de_secretos()
        return p

    def _problemas_de_linea(self):
        """La linea, y sobre todo: modo linea SIN linea.

        Es el error que mas caro sale, porque no se parece a un error. El
        detector arranca, mira, no cuenta nada, y no hay forma de distinguirlo
        de una camara mal puesta o de un modelo que no reconoce."""
        p = []
        a, b = list(self.linea.a or []), list(self.linea.b or [])
        if self.conteo.modo == "linea" and not (a and b):
            p.append("conteo.modo es \"linea\" pero no hay línea dibujada "
                     "(linea.a y linea.b): así no se cuenta ni un billete")
        for nombre, punto in (("a", a), ("b", b)):
            if punto and len(punto) != 2:
                p.append("linea.%s tiene que ser [x, y], no %s" % (nombre, punto))
            elif punto and not all(0.0 <= float(v) <= 1.0 for v in punto):
                p.append("linea.%s va en coordenadas normalizadas 0..1, no %s"
                         % (nombre, punto))
        if a and b and len(a) == 2 and len(b) == 2:
            largo = ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
            if largo < 0.05:
                p.append("la línea mide %.3f de largo: es un punto, no una línea"
                         % largo)
        if int(self.linea.sentido or 0) not in (1, -1):
            p.append("linea.sentido es +1 o -1 (cuál de los dos cruces cuenta), "
                     "no %s" % (self.linea.sentido,))
        if not 0.0 <= self.linea.margen < 0.5:
            p.append("linea.margen es la banda muerta a cada lado, de 0 a 0.5, "
                     "no %s" % (self.linea.margen,))
        return p

    def _problemas_de_zonas(self):
        p = []
        vistos = set()
        for i, z in enumerate(self.zonas, 1):
            donde = "zona %d (%s)" % (i, z.nombre or "sin nombre")
            if not z.nombre:
                p.append("%s no tiene nombre, y el nombre es lo que después "
                         "aparece en los reportes" % donde)
            elif z.id in vistos:
                p.append("hay dos zonas con el id %r (%r): sus billetes se van a "
                         "mezclar en los totales. Cambiale el nombre a una, o "
                         "ponele un id distinto a mano" % (z.id, z.nombre))
            vistos.add(z.id)
            if len(z.puntos) < 3:
                p.append("%s tiene %d punto(s): un polígono necesita 3 o más"
                         % (donde, len(z.puntos)))
                continue
            for pt in z.puntos:
                if (not isinstance(pt, (list, tuple)) or len(pt) != 2
                        or not all(isinstance(c, (int, float)) for c in pt)):
                    p.append("%s tiene un punto que no es [x, y]: %r" % (donde, pt))
                    break
                if not (0.0 <= pt[0] <= 1.0 and 0.0 <= pt[1] <= 1.0):
                    p.append("%s tiene el punto %r fuera del cuadro: las "
                             "coordenadas van normalizadas de 0 a 1 para que la "
                             "calibración no dependa de la resolución"
                             % (donde, pt))
                    break
        if self.zonas and not any(z.cuenta for z in self.zonas):
            p.append("hay zonas definidas pero ninguna cuenta: el sistema no va "
                     "a contar nada")
        return p

    def _problemas_de_apariencia(self):
        p = []
        for f in fields(self.apariencia):
            v = getattr(self.apariencia, f.name)
            if f.name.endswith("color") or f.name.startswith("color_"):
                if (not isinstance(v, (list, tuple)) or len(v) != 3
                        or not all(isinstance(c, int) and 0 <= c <= 255 for c in v)):
                    p.append("apariencia.%s tiene que ser [B, G, R] con valores "
                             "de 0 a 255, y vino %r" % (f.name, v))
        if not 0.0 <= self.apariencia.label_fondo <= 1.0:
            p.append("apariencia.label_fondo es una opacidad de 0 a 1, no %s"
                     % (self.apariencia.label_fondo,))
        if not 0.0 <= self.apariencia.zone_dim_outside <= 1.0:
            p.append("apariencia.zone_dim_outside es una opacidad de 0 a 1, no %s"
                     % (self.apariencia.zone_dim_outside,))
        return p

    def _problemas_de_secretos(self):
        """Lo que NO puede estar escrito en un archivo hecho para mandarse."""
        p = []
        if "://" in (self.fuente.rtsp_variable or ""):
            p.append("fuente.rtsp_variable tiene una URL adentro y ahí va el "
                     "NOMBRE de la variable de entorno, no la URL: una URL de "
                     "RTSP lleva usuario y contraseña, y este archivo está "
                     "hecho para mandarse")
        if self.fuente.tipo == "archivo" and "://" in (self.fuente.archivo or ""):
            p.append("fuente.archivo tiene una URL: si es una cámara, poné "
                     "fuente.tipo = \"rtsp\"")
        return p

    # ------------------------------------------------------------ secretos
    def url_de_la_fuente(self, entorno=None):
        """La fuente de verdad, resolviendo el secreto contra el entorno.

        Se resuelve ACA y en un solo lugar para que el secreto no se copie a
        ningun otro lado. Devuelve (url, problema): si falta la variable, el
        problema explica cual falta en vez de dejar al detector abriendo ''."""
        entorno = os.environ if entorno is None else entorno
        if self.fuente.tipo == "archivo":
            return self.fuente.archivo, None
        nombre = self.fuente.rtsp_variable
        url = entorno.get(nombre)
        if not url:
            return None, ("falta la variable de entorno %s, que es donde tiene "
                          "que estar la URL de la cámara (el config no la lleva "
                          "adentro a propósito)" % nombre)
        return url, None


# ------------------------------------------------------------------ escritura
#
# El archivo se escribe CON COMENTARIOS, y los comentarios viven aca y no en el
# ejemplo: si vivieran en un ejemplo suelto, la primera vez que el Studio
# reescriba el config se los lleva puestos y queda un archivo de numeros sin
# explicacion. Asi cada vez que se guarda, se vuelve a explicar solo.
CABECERA = """\
# =====================================================================
#  BillCount -- configuracion del sistema
# =====================================================================
#
#  Este archivo es TODO lo que el sistema necesita saber. Se edita en una
#  maquina, se manda, y del otro lado el sistema se reinterpreta entero.
#
#  ACA NO VAN SECRETOS. Ni la URL de la camara ni la clave de la base: el
#  archivo esta hecho para mandarse, y una URL de RTSP lleva usuario y
#  contrasena adentro. En su lugar va el NOMBRE de la variable de entorno
#  donde vive el secreto, que se completa en cada maquina.
#
#  Todo lo geometrico va normalizado de 0 a 1, nunca en pixeles: asi la
#  misma calibracion sirve lo mismo en 960 que en 4K.
# =====================================================================

# Version del FORMATO, no del sistema. Sirve para que un config viejo se
# reconozca como viejo en vez de leerse mal en silencio."""

COMENTARIOS = {
    "sistema": "Quien es este sistema. `nombre` es lo que despues aparece en los\n"
               "# reportes; `camara_codigo` tiene que existir en la tabla cameras.\n"
               "# `zona_horaria` decide donde corta el dia (la base guarda en UTC).",
    "fuente": "De donde sale el video.\n"
              "#   tipo = \"archivo\"  -> usa `archivo`\n"
              "#   tipo = \"rtsp\"     -> la URL esta en la variable de entorno que\n"
              "#                         nombra `rtsp_variable`. NO se escribe aca.",
    "modelo": "El modelo y como se lo corre. `tamano_entrada` en 0 usa el que\n"
              "# traiga el modelo. `dispositivo` es \"cpu\" o el numero de la GPU.",
    "conteo": "COMO se decide que algo es un billete.\n"
              "#   modo = \"linea\"  cuenta cada cruce de la linea de conteo. La\n"
              "#                   identidad del billete solo tiene que aguantar UN\n"
              "#                   frame, asi que da igual si el tracker le cambia\n"
              "#                   el id. Usa ventana / ventana_previa.\n"
              "#   modo = \"track\"  un track estable es un billete (el modelo viejo).\n"
              "#                   Usa frames_minimos / cerrar_despues_de /\n"
              "#                   descartar_fragmentos, que en modo linea no hacen\n"
              "#                   nada.\n"
              "#   ventana         frames DESPUES del cruce que se miran para votar\n"
              "#                   la denominacion; ventana_previa, los de antes.\n"
              "#   voto_minimo     que tan claro tiene que ser el voto. Abajo de\n"
              "#                   esto el billete se cuenta igual, marcado dudoso.\n"
              "#   cerrar_despues_de  TIENE que ser menor que el track_buffer de\n"
              "#                   ByteTrack (60) o se cuenta dos veces.",
    "linea": "La linea de conteo: un billete se cuenta cuando la CRUZA.\n"
             "#   a, b      las dos puntas, en coordenadas normalizadas 0..1.\n"
             "#             Vacias = sin linea. En modo linea eso no cuenta nada.\n"
             "#   sentido   +1 o -1: cual de los dos cruces cuenta. Existe porque\n"
             "#             un billete que va y vuelve cruza dos veces, y mover el\n"
             "#             fajo para atras no tiene que sumar.\n"
             "#   margen    banda muerta a cada lado. Es lo que hace que un billete\n"
             "#             apoyado justo encima tiemble sin contar una vez por\n"
             "#             temblor. Se dibuja en el Studio, no se escribe a mano.",
    "publicacion": "El video que se ve en el Studio y en la web. No afecta al conteo:\n"
                   "# el detector siempre analiza el frame completo.\n"
                   "#   ancho          0 = tamano original. 960 alcanza para calibrar.\n"
                   "#   cada_n_frames  1 = todos. Subirlo hace que el preview salte.",
    "base": "Donde se guardan los billetes. La clave NO va aca: va en la\n"
            "# variable de entorno que nombra `clave_variable`.",
    "apariencia": "Como se dibuja el overlay. Los colores van [B, G, R] de 0 a 255,\n"
                  "# que es el orden de OpenCV.\n"
                  "#   color_contando  gris: lo estoy viendo, todavia no lo conte\n"
                  "#   color_contado   verde: entra al total\n"
                  "#   color_fallido   rojo: descartado\n"
                  "#   label_fondo     recuadro oscuro detras del texto, 0 = ninguno",
}

COMENTARIO_ZONAS = """\
# Las zonas de conteo. Solo se cuenta lo que este ADENTRO de una zona que
# cuente; sin ninguna zona, se cuenta el cuadro entero.
#
# `puntos` es un poligono de 3 o mas vertices en coordenadas normalizadas.
# Un rectangulo es el caso de cuatro puntos, asi que no hay dos cosas
# distintas que mantener.
#
# Se pueden poner varias zonas: cada billete queda asociado a la zona donde
# se conto, y eso es lo que despues permite separar los totales por puesto."""


def _seccion_a_toml(nombre, obj, comentario=None):
    lineas = []
    if comentario:
        lineas.append("# " + comentario)
    lineas.append("[%s]" % nombre)
    for f in fields(obj):
        lineas.append(toml_min.escribir(f.name, getattr(obj, f.name)))
    return "\n".join(lineas)


def _config_a_toml(cfg):
    partes = [CABECERA, toml_min.escribir("version", cfg.version), ""]
    for f in fields(cfg):
        if f.name in ("version", "zonas"):
            continue
        partes.append(_seccion_a_toml(f.name, getattr(cfg, f.name),
                                      COMENTARIOS.get(f.name)))
        partes.append("")
    partes.append(COMENTARIO_ZONAS)
    if not cfg.zonas:
        partes.append("# (sin zonas: se cuenta el cuadro entero)")
    for z in cfg.zonas:
        partes.append("")
        partes.append("[[zonas]]")
        for f in fields(z):
            partes.append(toml_min.escribir(f.name, getattr(z, f.name)))
    partes.append("")
    return "\n".join(partes)


# ------------------------------------------------------- venir de lo viejo
def _leer_env(path):
    """El .env de Docker: CLAVE=valor, sin comillas, sin export."""
    datos = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for linea in fh:
                linea = linea.strip()
                if not linea or linea.startswith("#") or "=" not in linea:
                    continue
                k, _, v = linea.partition("=")
                datos[k.strip()] = v.strip()
    except OSError:
        pass
    return datos


def _num(datos, clave, por_defecto, tipo=int):
    try:
        v = datos.get(clave)
        return tipo(v) if v not in (None, "") else por_defecto
    except (TypeError, ValueError):
        return por_defecto


def desde_lo_viejo(env_path=None, zones_path=None, estilo_path=None,
                   json_mod=None):
    """Arma un Config a partir de .env + zones.json + estilo.json.

    Existe para que pasar al config nuevo no sea volver a configurar todo a
    mano: lo que ya estaba calibrado y andando se lee y se escribe en el
    formato nuevo. Lo unico que NO se copia son los secretos -- si el .env
    tenia una URL de RTSP, se guarda el NOMBRE de la variable y la URL se
    queda donde estaba."""
    import json as _json
    json = json_mod or _json
    cfg = Config()

    datos = _leer_env(env_path) if env_path else {}
    if datos:
        fuente = datos.get("VIDEO_SOURCE", "")
        if "://" in fuente:
            cfg.fuente.tipo = "rtsp"
            cfg.fuente.rtsp_variable = "CAMARA_RTSP"
        elif fuente:
            cfg.fuente.tipo = "archivo"
            cfg.fuente.archivo = fuente
        cfg.fuente.repetir = datos.get("LOOP", "").lower() in ("1", "true", "si", "yes")

        cfg.modelo.archivo = datos.get("MODEL") or cfg.modelo.archivo
        cfg.modelo.confianza = _num(datos, "CONF", cfg.modelo.confianza, float)
        cfg.modelo.tamano_entrada = _num(datos, "IMGSZ", cfg.modelo.tamano_entrada)
        cfg.modelo.dispositivo = datos.get("DEVICE") or cfg.modelo.dispositivo
        cfg.modelo.tracker = datos.get("TRACKER") or cfg.modelo.tracker

        cfg.conteo.frames_minimos = _num(datos, "MIN_FRAMES", cfg.conteo.frames_minimos)
        cfg.conteo.cerrar_despues_de = _num(datos, "CLOSE_AFTER",
                                            cfg.conteo.cerrar_despues_de)
        cfg.conteo.descartar_fragmentos = datos.get(
            "DESCARTAR_FRAGMENTOS", "true").lower() not in ("0", "false", "no")

        cfg.publicacion.ancho = _num(datos, "PUBLISH_WIDTH", cfg.publicacion.ancho)
        cfg.publicacion.cada_n_frames = max(
            1, _num(datos, "PUBLISH_EVERY", cfg.publicacion.cada_n_frames))
        cfg.publicacion.fps_stream = _num(datos, "STREAM_FPS", cfg.publicacion.fps_stream)

        cfg.base.host = datos.get("DB_HOST") or cfg.base.host
        cfg.base.puerto = _num(datos, "DB_PORT", cfg.base.puerto)
        cfg.base.nombre = datos.get("DB_NAME") or cfg.base.nombre
        cfg.base.usuario = datos.get("DB_USER") or cfg.base.usuario
        cfg.sistema.camara_codigo = datos.get("CAMERA_CODE") or cfg.sistema.camara_codigo

    if zones_path:
        try:
            with open(zones_path, encoding="utf-8") as fh:
                zjson = json.load(fh)
        except (OSError, ValueError):
            zjson = None
        if isinstance(zjson, dict):
            # Formato nuevo: ya trae el id, y se RESPETA. Regenerarlo
            # desconectaria de su zona a los billetes ya contados.
            for z in zjson.get("zonas") or []:
                if isinstance(z, dict) and z.get("puntos"):
                    try:
                        cfg.zonas.append(Zona(nombre=z.get("nombre") or "zona",
                                              id=z.get("id") or "",
                                              puntos=z["puntos"],
                                              cuenta=z.get("cuenta", True)))
                    except (TypeError, ValueError):
                        pass
            # Formato viejo: un unico rectangulo, que es el poligono de cuatro
            # puntos. Solo si no habia zonas nuevas.
            caja = zjson.get("mask_zone")
            if not cfg.zonas and caja and len(caja) == 4:
                try:
                    x1, y1, x2, y2 = [float(v) for v in caja]
                except (TypeError, ValueError):
                    x1 = None
                if x1 is not None:
                    x1, x2 = min(x1, x2), max(x1, x2)
                    y1, y2 = min(y1, y2), max(y1, y2)
                    cfg.zonas.append(Zona(
                        nombre="zona de conteo",
                        puntos=[[x1, y1], [x2, y1], [x2, y2], [x1, y2]]))

    if estilo_path:
        try:
            with open(estilo_path, encoding="utf-8") as fh:
                e = json.load(fh)
            if isinstance(e, dict):
                validos = {f.name for f in fields(Apariencia)}
                for k, v in e.items():
                    if k in validos:
                        setattr(cfg.apariencia, k, v)
        except (OSError, ValueError, TypeError):
            pass

    return cfg
