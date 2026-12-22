"""
acceso.py -- La puerta de entrada de la web.

Por que existe: esta pagina muestra cuanta plata se conto y fotos de los
billetes. En la red de un local eso no puede quedar abierto a cualquiera que
sepa la IP.

Es a proposito lo mas simple que sirve: UN usuario, guardado en el entorno,
sesion con cookie firmada. No hay tabla de usuarios porque todavia no hace falta
-- lo usa el dueno y nadie mas. Cuando haga falta (D3, antimanipulacion), la
tabla se agrega y esto se reemplaza; hasta entonces, una tabla de usuarios seria
codigo que hay que mantener y probar para un solo usuario.

LA CLAVE NO ESTA EN EL CODIGO. Sale del entorno, y si quedo en el valor de
desarrollo el sistema lo dice fuerte en el log en vez de callarse.
"""

import hmac
import logging
import os
import secrets
from functools import wraps

from flask import redirect, request, session, url_for

log = logging.getLogger("acceso")

USUARIO = os.environ.get("WEB_USER", "admin")
CLAVE = os.environ.get("WEB_PASSWORD", "")
CLAVE_DE_DESARROLLO = "billcount"


def configurar(app):
    """Deja la app lista para tener sesiones."""
    secreto = os.environ.get("SECRET_KEY", "")
    if not secreto:
        # Uno al azar por arranque: sin SECRET_KEY fijo, reiniciar la web
        # cierra las sesiones abiertas. Es molesto y es correcto -- lo que NO
        # se puede hacer es poner un secreto fijo en el codigo, porque entonces
        # cualquiera que lea el repo puede firmar cookies validas.
        secreto = secrets.token_hex(32)
        log.warning("SECRET_KEY no esta definida: se genero una al azar. Las "
                    "sesiones se cierran cada vez que se reinicia la web.")
    app.secret_key = secreto
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    if not CLAVE:
        log.error("WEB_PASSWORD esta vacia: NADIE va a poder entrar. Poner una "
                  "en el .env.")
    elif CLAVE == CLAVE_DE_DESARROLLO:
        log.warning("La web esta con la clave de desarrollo. Antes de ponerla "
                    "en un local, cambiar WEB_PASSWORD en el .env.")


def valida(usuario, clave):
    """Compara en tiempo constante.

    `compare_digest` y no `==`: comparar strings corta en la primera letra
    distinta, y esa diferencia de tiempo alcanza para adivinar la clave letra
    por letra. Es barato hacerlo bien."""
    if not CLAVE:
        return False
    ok_usuario = hmac.compare_digest((usuario or "").strip(), USUARIO)
    ok_clave = hmac.compare_digest(clave or "", CLAVE)
    return ok_usuario and ok_clave


def entrar(usuario):
    session.clear()
    session["usuario"] = usuario
    session.permanent = False


def salir():
    session.clear()


def hay_sesion():
    return bool(session.get("usuario"))


TOKEN = os.environ.get("API_TOKEN", "")
CABECERA_TOKEN = "X-BillCount-Token"


def token_valido():
    """True si el pedido trae el token de la API.

    Existe porque el Studio no es un navegador: no tiene donde escribir un
    usuario y una contrasena ni donde guardar una cookie. Entra con un token
    que sale del mismo .env que la clave de la web."""
    if not TOKEN:
        return False
    return hmac.compare_digest(request.headers.get(CABECERA_TOKEN, ""), TOKEN)


def requiere_sesion_o_token(fn):
    """Para lo que consume el Studio: video en vivo, zonas, estilo, estado.

    Si no hay token configurado, se deja pasar y se avisa fuerte en el log. Es
    a proposito: cerrar el acceso en una actualizacion dejaria el Studio de
    alguien sin poder calibrar, sin ningun mensaje que explique por que."""
    @wraps(fn)
    def envuelta(*a, **kw):
        if hay_sesion() or token_valido():
            return fn(*a, **kw)
        if not TOKEN:
            _avisar_api_abierta()
            return fn(*a, **kw)
        return {"error": "sin sesion ni token"}, 401
    return envuelta


_ya_avise = [False]


def _avisar_api_abierta():
    if _ya_avise[0]:
        return
    _ya_avise[0] = True
    log.warning("API_TOKEN no esta definido: el video en vivo y la calibracion "
                "quedan abiertos para cualquiera que llegue al puerto. Poner "
                "API_TOKEN en el .env (el Studio lo lee del mismo archivo).")


def requiere_sesion(fn):
    """Decorador. Las paginas redirigen al login; las APIs devuelven 401.

    La diferencia importa: si una API redirige, el javascript recibe el HTML del
    login con codigo 200 y lo trata como datos -- y el error aparece despues,
    en otro lado, como un JSON que no parsea."""
    @wraps(fn)
    def envuelta(*a, **kw):
        if hay_sesion():
            return fn(*a, **kw)
        if request.path.startswith("/api/"):
            return {"error": "sin sesion"}, 401
        return redirect(url_for("login", next=request.path))
    return envuelta
