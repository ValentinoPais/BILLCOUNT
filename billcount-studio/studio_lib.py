"""
studio_lib.py -- Plomeria del Studio: .env, modelos y el cliente del stream.

Esta aparte de la GUI a proposito: son las partes con logica de verdad (parsear
MJPEG, reescribir un .env sin romper lo que ya estaba) y asi se pueden testear
sin abrir una ventana.
"""

import json
import os
import re
import ssl
import urllib.error
import urllib.request

# Extensiones de video que ofrece el selector de archivo.
VIDEO_EXT = (".mp4", ".mov", ".avi", ".mkv", ".m4v")
MODEL_EXT = (".pt", ".onnx")


# ------------------------------------------------------------------- .env

def env_read(path):
    """Lee un .env a dict. Un archivo que no existe es un dict vacio."""
    datos = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for linea in fh:
                linea = linea.strip()
                if not linea or linea.startswith("#") or "=" not in linea:
                    continue
                k, v = linea.split("=", 1)
                datos[k.strip()] = v.strip()
    except OSError:
        pass
    return datos


def env_write(path, updates):
    """Actualiza claves en un .env CONSERVANDO comentarios, orden y lo demas.

    Reescribir el archivo entero desde un dict perderia los comentarios que
    explican cada variable, que es justo lo que hace usable un .env. Las claves
    que ya estan se editan en su lugar; las nuevas se agregan al final.

    Un valor None BORRA la clave (la comenta), que no es lo mismo que ponerla
    vacia: vacia significa "apagado" para varias variables del compose."""
    try:
        with open(path, encoding="utf-8") as fh:
            lineas = fh.read().splitlines()
    except OSError:
        lineas = []

    pendientes = dict(updates)
    salida = []
    for linea in lineas:
        limpia = linea.strip()
        if limpia and not limpia.startswith("#") and "=" in limpia:
            clave = limpia.split("=", 1)[0].strip()
            if clave in pendientes:
                valor = pendientes.pop(clave)
                if valor is None:
                    salida.append("# " + linea)
                else:
                    salida.append("%s=%s" % (clave, valor))
                continue
        salida.append(linea)

    nuevas = [(k, v) for k, v in pendientes.items() if v is not None]
    if nuevas:
        if salida and salida[-1].strip():
            salida.append("")
        salida.append("# --- escrito por BillCount Studio ---")
        salida.extend("%s=%s" % (k, v) for k, v in nuevas)

    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write("\n".join(salida).rstrip("\n") + "\n")
    os.replace(tmp, path)
    return env_read(path)


# ------------------------------------------------------------------ modelos

def list_models(models_dir):
    """Modelos disponibles, como rutas RELATIVAS a /app dentro del contenedor.

    El detector corre con WORKDIR /app y models/ montado ahi, asi que
    'models/mi_modelo.pt' es la forma que el contenedor entiende."""
    try:
        nombres = sorted(n for n in os.listdir(models_dir)
                         if n.lower().endswith(MODEL_EXT))
    except OSError:
        nombres = []
    return ["models/" + n for n in nombres]


def is_rtsp(source):
    return str(source).lower().startswith(("rtsp://", "http://", "https://"))


def mask_source(source):
    """Oculta la password de una URL antes de mostrarla. Nunca en pantalla ni en logs."""
    texto = str(source)
    if "://" not in texto or "@" not in texto:
        return texto
    esquema, resto = texto.split("://", 1)
    creds, host = resto.rsplit("@", 1)
    return "%s://%s:***@%s" % (esquema, creds.split(":", 1)[0], host)


def container_path(local_path, data_dir):
    """Traduce una ruta de Windows dentro de data/ a la que ve el contenedor.

    El Studio corre en Windows y el detector adentro de Linux: 'C:\\...\\data\\x.mp4'
    alla es '/data/x.mp4'. Si el archivo NO esta bajo data/, no hay traduccion
    posible -- el contenedor no lo puede ver -- y se devuelve None para que la UI
    lo diga en vez de pasar una ruta que va a fallar adentro."""
    try:
        rel = os.path.relpath(os.path.abspath(local_path), os.path.abspath(data_dir))
    except ValueError:
        return None                      # otra unidad de disco
    if rel.startswith(".."):
        return None
    return "/data/" + rel.replace(os.sep, "/")


# ------------------------------------------------------------------ http

def _contexto_ssl(url):
    """Contexto TLS. Solo se saltea la verificacion para localhost.

    El cert de nginx es self-signed, asi que verificarlo contra las CAs del
    sistema siempre falla. Saltearlo es aceptable UNICAMENTE porque el trafico
    no sale de la maquina; contra cualquier otro host se verifica normalmente,
    que es lo que evita que esto se convierta en un agujero cuando alguien
    apunte el Studio a un servidor remoto."""
    host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
    if host in ("localhost", "127.0.0.1", "::1"):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    return None


# Cabecera con la que el Studio se identifica ante la web. La web sirve el
# video en vivo y deja cambiar la calibracion: en la red de un local eso no
# puede quedar abierto para cualquiera que sepa la IP. El navegador entra con
# usuario y contrasena; el Studio, que no tiene donde escribirlos, entra con un
# token que sale del MISMO .env que usa la web.
CABECERA_TOKEN = "X-BillCount-Token"


def token(base_dir=None):
    """El token de la API, leido del .env del proyecto. '' si no hay."""
    if base_dir is None:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    raiz = os.path.normpath(os.path.join(base_dir, ".."))
    try:
        with open(os.path.join(raiz, ".env"), encoding="utf-8") as fh:
            for linea in fh:
                linea = linea.strip()
                if linea.startswith("API_TOKEN="):
                    return linea.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def open_url(url, data=None, timeout=10, method=None):
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    tok = token()
    if tok:
        req.add_header(CABECERA_TOKEN, tok)
    return urllib.request.urlopen(req, timeout=timeout, context=_contexto_ssl(url))


def get_json(url, timeout=5):
    with open_url(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def post_json(url, payload, timeout=10):
    data = json.dumps(payload).encode("utf-8")
    with open_url(url, data=data, timeout=timeout, method="POST") as resp:
        return json.loads(resp.read().decode("utf-8"))


# ------------------------------------------------------------------ mjpeg

_LARGO = re.compile(rb"Content-Length:\s*(\d+)", re.I)


def iter_mjpeg(stream, chunk=16384, max_buffer=8 * 1024 * 1024):
    """Va sacando los JPEG de un multipart/x-mixed-replace.

    Se usa el Content-Length de cada parte en vez de buscar el marcador de fin
    de JPEG: los bytes FFD9 aparecen adentro de los datos comprimidos, asi que
    buscarlos corta frames por la mitad de forma intermitente -- el peor tipo de
    bug, porque anda el 95% de las veces.

    `max_buffer` es un limite de cordura: si el otro lado manda algo que no es
    MJPEG, el buffer no crece sin fin hasta comerse la memoria."""
    buf = b""
    while True:
        try:
            pedazo = stream.read(chunk)
        except Exception:
            return
        if not pedazo:
            return
        buf += pedazo
        if len(buf) > max_buffer:
            return
        while True:
            fin_cabecera = buf.find(b"\r\n\r\n")
            if fin_cabecera < 0:
                break
            m = _LARGO.search(buf[:fin_cabecera])
            if not m:
                buf = buf[fin_cabecera + 4:]
                continue
            largo = int(m.group(1))
            inicio = fin_cabecera + 4
            if len(buf) < inicio + largo:
                break
            yield buf[inicio:inicio + largo]
            buf = buf[inicio + largo:]


_LIMPIO = "abcdefghijklmnopqrstuvwxyz0123456789_"
_ACENTOS = {"á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ü": "u", "ñ": "n"}


def slug(texto):
    """Nombre legible -> id estable. La MISMA regla que src/zones.py.

    Esta duplicada a proposito y no importada: el Studio corre afuera de los
    contenedores, con el Python del sistema, y no puede depender del codigo del
    detector para arrancar. Son diez lineas; que el Studio abra siempre vale
    mas. El test test_studio_lib comprueba que las dos versiones coincidan."""
    texto = (texto or "").strip().lower()
    for a, b in _ACENTOS.items():
        texto = texto.replace(a, b)
    limpio = "".join(c if c in _LIMPIO else "_" for c in texto)
    while "__" in limpio:
        limpio = limpio.replace("__", "_")
    return limpio.strip("_")[:32] or "zona"




# --------------------------------------------------------------- zona de conteo
#
# El Studio escribe data/zones.json DIRECTO, que es el mismo archivo que relee
# el detector cuando le cambia el mtime. Asi se puede dibujar la zona con el
# detector andando, y no hace falta que la web este arriba para calibrar.
#
# El formato lo define bill-counter/app/src/zones.py. Se escribe un poligono de
# cuatro puntos y no un rectangulo porque adentro del sistema TODO es poligono:
# el rectangulo es solo la forma comoda de dibujarlo.
ZONA_VERSION = 2
ZONA_ID = "conteo"


def zona_leer(path):
    """El rectangulo que envuelve a la primera zona, o None. Nunca levanta."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    zonas = data.get("zonas") if isinstance(data, dict) else None
    if not isinstance(zonas, list):
        return None
    for z in zonas:
        puntos = (z or {}).get("puntos") if isinstance(z, dict) else None
        if not isinstance(puntos, list) or len(puntos) < 3:
            continue
        try:
            xs = [float(p[0]) for p in puntos]
            ys = [float(p[1]) for p in puntos]
        except (TypeError, ValueError, IndexError):
            continue
        return [min(xs), min(ys), max(xs), max(ys)]
    return None


def zona_guardar(path, caja):
    """Escribe la zona SIN tocar la linea que ya estuviera en el archivo.

    Atomico: sin el rename, el detector puede leer justo mientras se escribe y
    agarrar JSON a medio escribir."""
    data = {}
    try:
        with open(path, encoding="utf-8") as fh:
            viejo = json.load(fh)
        if isinstance(viejo, dict):
            data = viejo
    except (OSError, ValueError):
        pass
    if caja:
        x1, y1, x2, y2 = [float(v) for v in caja]
        data["zonas"] = [{"id": ZONA_ID, "nombre": "zona de conteo",
                          "puntos": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
                          "cuenta": True}]
    else:
        data["zonas"] = []
    data.setdefault("version", ZONA_VERSION)
    carpeta = os.path.dirname(os.path.abspath(path))
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    return data
