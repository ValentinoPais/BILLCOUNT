"""
registro.py -- Los logs, a un archivo que se pueda leer despues.

Por que existe: `docker compose logs` muestra lo ultimo y se pierde al recrear
el contenedor. Cuando algo sale mal en una corrida -- un billete que no se
conto, una foto que no se guardo -- la pregunta llega DESPUES, y para entonces
el log ya no esta. Un archivo en la carpeta del proyecto se puede abrir, buscar,
mandar y comparar entre corridas.

LA MARCA DE CORRIDA. Cada arranque escribe un encabezado con su numero y, al
terminar, el rango de billetes que escribio. Sin eso, una tabla con billetes de
cinco corridas mezcladas obliga a borrarla antes de cada prueba para saber que
es que; con eso, "la corrida 12 conto del 1184 al 1209" es una frase que se
puede verificar sin borrar nada.

Los archivos rotan por tamano: un detector andando todo el dia escribe bastante,
y un log que llena el disco es peor que no tener log.
"""

import logging
import logging.handlers
import os
import sys
import time

FORMATO = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
FECHA = "%Y-%m-%d %H:%M:%S"
MAX_BYTES = 8 * 1024 * 1024
COPIAS = 5


def configurar(nombre, carpeta=None, nivel=logging.INFO):
    """Deja el logging escribiendo a consola Y a archivo.

    A los dos: la consola es lo que se ve en `docker compose logs` mientras algo
    pasa, y el archivo es lo que queda para despues. Que falle el archivo (disco
    lleno, permisos) no puede dejar al proceso sin logs, asi que la consola se
    configura primero y el archivo se agrega si se puede."""
    raiz = logging.getLogger()
    raiz.setLevel(nivel)
    for h in list(raiz.handlers):
        raiz.removeHandler(h)

    formato = logging.Formatter(FORMATO, FECHA)
    consola = logging.StreamHandler()
    consola.setFormatter(formato)
    raiz.addHandler(consola)

    carpeta = carpeta if carpeta is not None else os.environ.get("LOG_DIR", "/data/log")
    if not carpeta:
        return None

    try:
        os.makedirs(carpeta, exist_ok=True)
        destino = os.path.join(carpeta, "%s.log" % nombre)
        archivo = logging.handlers.RotatingFileHandler(
            destino, maxBytes=MAX_BYTES, backupCount=COPIAS, encoding="utf-8")
        archivo.setFormatter(formato)
        raiz.addHandler(archivo)
        return destino
    except OSError as exc:
        logging.getLogger("registro").error(
            "no pude escribir el log en %s (%s); queda solo la consola",
            carpeta, exc)
        return None


def atrapar_lo_que_explota(log=None):
    """Manda los errores no atrapados AL ARCHIVO, no solo a stderr.

    Por que existe: un error no atrapado lo imprime Python por su cuenta, sin
    pasar por logging. Entonces `detector.log` mostraba la sesion abriendose, el
    encabezado de la corrida, la sesion cerrandose por el `finally`... y nada
    mas. Ni el error ni el pie de corrida. Desde el log, un detector que
    revienta en el primer frame es indistinguible de uno que arranca y se apaga
    solo -- que es exactamente la pregunta que costo una vuelta entera.

    El traceback completo va al archivo; la consola lo sigue mostrando igual."""
    log = log or logging.getLogger("billcount")
    anterior = sys.excepthook

    def gancho(tipo, valor, traza):
        if issubclass(tipo, KeyboardInterrupt):
            anterior(tipo, valor, traza)
            return
        log.critical("LA CORRIDA SE CORTO POR UN ERROR NO ATRAPADO",
                     exc_info=(tipo, valor, traza))
        anterior(tipo, valor, traza)

    sys.excepthook = gancho


def _linea(char="="):
    return char * 72


def arranque(log, titulo, datos=None):
    """El encabezado de una corrida. Se ve de lejos al abrir el archivo."""
    log.info("")
    log.info(_linea())
    log.info(" %s", titulo)
    log.info(" %s", time.strftime("%Y-%m-%d %H:%M:%S"))
    log.info(_linea())
    for k, v in (datos or {}).items():
        log.info("  %-14s = %s", k, v)


def cierre(log, titulo, datos=None):
    """El pie de una corrida: lo que hay que poder citar despues."""
    log.info(_linea("-"))
    log.info(" %s", titulo)
    for k, v in (datos or {}).items():
        log.info("  %-14s = %s", k, v)
    log.info(_linea("-"))
