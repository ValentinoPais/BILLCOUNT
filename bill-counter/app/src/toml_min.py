"""
toml_min.py -- Lector y escritor del subconjunto de TOML que usa BillCount.

Por que existe habiendo `tomllib` en la biblioteca estandar: `tomllib` entra
recien en Python 3.11 y SOLO LEE. El Studio corre con el Python que tenga la
maquina de quien lo use, y el config tiene que poder ESCRIBIRSE ademas de
leerse -- si no, cada cambio en el Studio habria que hacerlo a mano.

El subconjunto es a proposito chiquito y es exactamente lo que el config
necesita: comentarios, [seccion], [[lista de secciones]], y valores que sean
texto, numero, booleano o listas de esos (incluidas listas de listas, para los
puntos de un poligono). Nada de fechas, ni claves con puntos, ni strings
multilinea.

Que sea un subconjunto no lo hace un dialecto: los tests comparan la salida de
este lector contra `tomllib` cuando esta disponible, asi que lo que escribe es
TOML de verdad y cualquier editor lo abre.
"""

import re

__all__ = ["leer", "escribir", "TomlError"]


class TomlError(ValueError):
    """Un error de formato, con el numero de linea para poder encontrarlo."""


def _valor(txt, linea_no):
    txt = txt.strip()
    if not txt:
        raise TomlError("linea %d: falta el valor" % linea_no)
    if txt[0] == "[":
        return _lista(txt, linea_no)
    if txt[0] in "\"'":
        comilla = txt[0]
        if len(txt) < 2 or txt[-1] != comilla:
            raise TomlError("linea %d: falta cerrar la comilla en %s" % (linea_no, txt))
        crudo = txt[1:-1]
        if comilla == '"':
            crudo = (crudo.replace("\\\\", "\x00").replace('\\"', '"')
                          .replace("\\n", "\n").replace("\\t", "\t")
                          .replace("\x00", "\\"))
        return crudo
    if txt == "true":
        return True
    if txt == "false":
        return False
    if re.fullmatch(r"[+-]?\d+", txt):
        return int(txt)
    if re.fullmatch(r"[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?", txt):
        return float(txt)
    raise TomlError("linea %d: no entiendo el valor %s" % (linea_no, txt))


def _partir_lista(cuerpo, linea_no):
    """Corta por comas de PRIMER nivel: respeta corchetes y comillas anidados."""
    partes, actual, hondo, comilla = [], [], 0, None
    for ch in cuerpo:
        if comilla:
            actual.append(ch)
            if ch == comilla:
                comilla = None
            continue
        if ch in "\"'":
            comilla = ch
            actual.append(ch)
        elif ch == "[":
            hondo += 1
            actual.append(ch)
        elif ch == "]":
            hondo -= 1
            if hondo < 0:
                raise TomlError("linea %d: sobra un ]" % linea_no)
            actual.append(ch)
        elif ch == "," and hondo == 0:
            partes.append("".join(actual))
            actual = []
        else:
            actual.append(ch)
    if comilla:
        raise TomlError("linea %d: falta cerrar la comilla" % linea_no)
    if hondo:
        raise TomlError("linea %d: falta cerrar un ]" % linea_no)
    partes.append("".join(actual))
    return [p for p in (x.strip() for x in partes) if p]


def _lista(txt, linea_no):
    if not txt.endswith("]"):
        raise TomlError("linea %d: falta cerrar el ]" % linea_no)
    return [_valor(p, linea_no) for p in _partir_lista(txt[1:-1], linea_no)]


def _sin_comentario(linea):
    """Saca el # final sin romper un # que este adentro de un texto."""
    comilla = None
    for i, ch in enumerate(linea):
        if comilla:
            if ch == comilla:
                comilla = None
        elif ch in "\"'":
            comilla = ch
        elif ch == "#":
            return linea[:i]
    return linea


def leer(texto):
    """TOML -> dict. Levanta TomlError con el numero de linea si algo no cierra."""
    raiz = {}
    actual = raiz
    buffer_linea = None
    linea_no_ini = 0
    for linea_no, cruda in enumerate(texto.splitlines(), 1):
        linea = _sin_comentario(cruda).strip() if buffer_linea is None else cruda.strip()
        if buffer_linea is not None:
            buffer_linea += " " + _sin_comentario(cruda).strip()
            if buffer_linea.count("[") <= buffer_linea.count("]"):
                clave, _, resto = buffer_linea.partition("=")
                actual[clave.strip()] = _valor(resto, linea_no_ini)
                buffer_linea = None
            continue
        if not linea:
            continue
        if linea.startswith("[["):
            if not linea.endswith("]]"):
                raise TomlError("linea %d: falta cerrar ]]" % linea_no)
            nombre = linea[2:-2].strip()
            if not nombre:
                raise TomlError("linea %d: [[ ]] sin nombre" % linea_no)
            actual = {}
            raiz.setdefault(nombre, [])
            if not isinstance(raiz[nombre], list):
                raise TomlError("linea %d: %s ya existe y no es una lista"
                                % (linea_no, nombre))
            raiz[nombre].append(actual)
            continue
        if linea.startswith("["):
            if not linea.endswith("]"):
                raise TomlError("linea %d: falta cerrar ]" % linea_no)
            nombre = linea[1:-1].strip()
            if not nombre:
                raise TomlError("linea %d: [ ] sin nombre" % linea_no)
            if nombre in raiz and not isinstance(raiz[nombre], dict):
                raise TomlError("linea %d: %s esta repetido" % (linea_no, nombre))
            actual = raiz.setdefault(nombre, {})
            continue
        if "=" not in linea:
            raise TomlError("linea %d: esperaba clave = valor y vino %r"
                            % (linea_no, cruda.strip()))
        clave, _, resto = linea.partition("=")
        clave = clave.strip()
        if not clave:
            raise TomlError("linea %d: falta el nombre de la clave" % linea_no)
        # Una lista puede seguir en las lineas de abajo.
        if resto.count("[") > resto.count("]"):
            buffer_linea = linea
            linea_no_ini = linea_no
            continue
        actual[clave] = _valor(resto, linea_no)
    if buffer_linea is not None:
        raise TomlError("linea %d: la lista nunca se cierra" % linea_no_ini)
    return raiz


def _escribir_valor(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return '"%s"' % (v.replace("\\", "\\\\").replace('"', '\\"')
                          .replace("\n", "\\n").replace("\t", "\\t"))
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        # repr y no %g: %g redondea a 6 cifras y una coordenada normalizada
        # perderia precision cada vez que se guarda.
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_escribir_valor(x) for x in v) + "]"
    raise TomlError("no se como escribir %r" % (v,))


def escribir(clave, valor):
    """Una linea `clave = valor`. El armado del archivo lo hace configuracion.py,
    que es quien sabe el orden de las secciones y que comentario lleva cada una."""
    return "%s = %s" % (clave, _escribir_valor(valor))
