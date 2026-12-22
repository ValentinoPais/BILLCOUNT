"""
app.py -- Web de BillCount: preview en vivo y calibracion.

Dos cosas, y las dos importan:

  /stream        El frame anotado que escribe el detector, servido como MJPEG.
                 NO hay una segunda inferencia aca: esta web no abre el video ni
                 carga un modelo. Lee el JPEG que el detector ya dibujo. Por eso
                 lo que ves es, literalmente, lo que el detector esta haciendo --
                 un preview con inferencia propia puede discrepar del detector, y
                 cuando discrepa no te enteras.

  /              La pagina de calibracion: dibujas la zona de conteo encima del
                 preview y se guarda en zones.json. El detector
                 relee ese archivo solo, asi que la calibracion se aplica sin
                 reiniciar nada.

El formato de zones.json NO se reimplementa aca: se importa el mismo modulo que
usa el detector (montado read-only como billsrc). Dos copias del parser
divergen, siempre.
"""

import json
import logging
import os
import sys
import time

from flask import (Flask, Response, jsonify, redirect, render_template,
                   request, send_from_directory, url_for)

import acceso
import lectura

# Los modulos compartidos con el detector se montan afuera de /app (ver el
# compose): montar adentro de otro bind mount es fragil en Windows.
BILLSRC_ROOT = os.environ.get("BILLSRC_ROOT", "/opt/billcount")
if BILLSRC_ROOT not in sys.path:
    sys.path.insert(0, BILLSRC_ROOT)

# El motivo del fallo se GUARDA. Antes se descartaba, y el sintoma era un
# "no pude leer el estilo" sin ninguna pista de por que -- que es exactamente
# el tipo de error que hace perder una tarde.
BILLSRC_ERROR = None
try:
    from billsrc.zones import (load as load_zones, save as save_zones,
                               desde_dict as zonas_desde_dict,
                               load_linea)
    from billsrc.linea_cfg import Linea
    from billsrc.estilo import Estilo
except Exception as _exc:
    load_zones = save_zones = zonas_desde_dict = load_linea = Linea = Estilo = None
    BILLSRC_ERROR = "%s: %s" % (type(_exc).__name__, _exc)

# A consola Y a archivo, igual que el detector: `docker compose logs` muestra lo
# ultimo y se pierde al recrear el contenedor.
try:
    from billsrc.registro import configurar as configurar_logs
    configurar_logs("web", carpeta=os.environ.get("LOG_DIR", "/data/log"))
except Exception:                                   # pragma: no cover
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("web")

app = Flask(__name__)
acceso.configurar(app)

# Donde el detector deja los recortes de cada billete. La web los SIRVE, no los
# escribe: es la misma carpeta, montada en el contenedor.
SNAPSHOTS_PATH = os.environ.get("SNAPSHOTS_PATH", "/data/snapshots")
# La tira de frames de cada billete: lo que contesta "¿por que conto ESTE
# billete?". Carpeta aparte de los snapshots porque son muchos mas archivos
# y se borran con otro criterio.
TIRA_PATH = os.environ.get("TIRA_FRAMES", "/data/tira")

LIVE_PATH = os.environ.get("LIVE_PATH", "/shared/live.jpg")
STATUS_FILE = os.environ.get("STATUS_FILE", "/shared/status.json")
ZONES_PATH = os.environ.get("ZONES_PATH", "/data/zones.json")
ESTILO_PATH = os.environ.get("ESTILO_PATH", "/data/estilo.json")
STREAM_FPS = max(1, int(os.environ.get("STREAM_FPS", "12")))


# --------------------------------------------------------------------- stream

def _frames():
    """Generador MJPEG: manda el frame solo cuando cambio.

    Se compara el mtime en vez de releer y comparar bytes: un stat por tick es
    barato, releer un JPEG 12 veces por segundo para descubrir que es el mismo
    no lo es. Si el detector se frena, el navegador simplemente deja de recibir
    frames nuevos y se queda con el ultimo -- que es el comportamiento correcto
    para un preview."""
    intervalo = 1.0 / STREAM_FPS
    ultimo = None
    vacio = 0
    while True:
        try:
            mtime = os.path.getmtime(LIVE_PATH)
            if mtime != ultimo:
                with open(LIVE_PATH, "rb") as fh:
                    data = fh.read()
                ultimo = mtime
                vacio = 0
                if data:
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\n"
                           b"Content-Length: " + str(len(data)).encode() + b"\r\n\r\n"
                           + data + b"\r\n")
        except OSError:
            vacio += 1
            # El detector se apago o todavia no arranco. Se corta a los ~20s
            # para no dejar la conexion colgada para siempre; el navegador
            # reintenta solo con el onerror del <img>.
            if vacio > STREAM_FPS * 20:
                return
        time.sleep(intervalo)


@app.get("/stream")
@acceso.requiere_sesion_o_token
def stream():
    if not os.path.exists(LIVE_PATH):
        return Response("sin frames todavia: el detector no esta publicando",
                        status=503, mimetype="text/plain")
    return Response(_frames(), mimetype="multipart/x-mixed-replace; boundary=frame")


# ----------------------------------------------------------------------- api

@app.get("/snapshot")
@acceso.requiere_sesion_o_token
def snapshot():
    """UN frame, no el stream.

    Sirve para mirar el frame TAL CUAL lo dibujo el detector. Una captura de
    pantalla del preview no alcanza: pasa por el escalado de Tk y por el de
    Windows, asi que cualquier cosa rara que se vea puede venir de ahi y no del
    detector. Lo usa scripts/snapshot.bat."""
    try:
        with open(LIVE_PATH, "rb") as fh:
            data = fh.read()
    except OSError:
        return Response("sin frames todavia", status=503, mimetype="text/plain")
    if not data:
        return Response("frame vacio", status=503, mimetype="text/plain")
    return Response(data, mimetype="image/jpeg",
                    headers={"Cache-Control": "no-store"})


@app.get("/api/status")
@acceso.requiere_sesion_o_token
def api_status():
    """Contadores en vivo que escribe el detector, mas si el preview esta al dia."""
    data = {}
    try:
        with open(STATUS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        pass
    try:
        edad = time.time() - os.path.getmtime(LIVE_PATH)
    except OSError:
        edad = None
    # "vivo" = hay un frame de hace menos de 5 segundos. Sin esto, un detector
    # muerto se ve igual que uno con la camara quieta.
    data["live"] = edad is not None and edad < 5
    data["frame_age"] = None if edad is None else round(edad, 1)
    return jsonify(data)


@app.get("/api/zones")
@acceso.requiere_sesion_o_token
def api_zones_get():
    """Siempre en el formato NUEVO, aunque el archivo este en el viejo.

    La conversion la hace billsrc.zones al leer, asi que el Studio ve una sola
    forma y no tiene que saber que existio un formato anterior."""
    if load_zones is None:
        return jsonify(error="no pude importar billsrc.zones desde %s — %s"
                             % (BILLSRC_ROOT, BILLSRC_ERROR)), 500
    zonas = load_zones(ZONES_PATH)
    return jsonify({"version": 2, "zonas": [z.a_dict() for z in zonas],
                    "linea": load_linea(ZONES_PATH).a_dict()})


@app.post("/api/zones")
@acceso.requiere_sesion_o_token
def api_zones_post():
    """Guarda la calibracion. El detector la relee solo: no hay que reiniciarlo."""
    if save_zones is None:
        return jsonify(error="no pude importar billsrc.zones desde %s — %s"
                             % (BILLSRC_ROOT, BILLSRC_ERROR)), 500
    body = request.get_json(silent=True) or {}
    # Se pasa por desde_dict aunque venga del Studio: es la MISMA validacion que
    # usa el detector al leer el archivo, asi que lo que se guarda es
    # exactamente lo que el detector va a poder usar. Una zona mal armada se
    # rechaza aca y no a los diez minutos, cuando no cuente nada.
    try:
        zonas = zonas_desde_dict(body)
    except Exception as exc:
        return jsonify(error="no entiendo las zonas: %s" % exc), 400
    pedidas = len(body.get("zonas") or []) if isinstance(body, dict) else 0
    if pedidas and not zonas:
        return jsonify(error="ninguna de las %d zonas es valida: un poligono "
                             "necesita 3 puntos o mas" % pedidas), 400
    linea = Linea.desde_dict(body.get("linea") or {})
    try:
        guardado = save_zones(ZONES_PATH, zonas, linea)
    except OSError as exc:
        return jsonify(error="no pude escribir %s: %s" % (ZONES_PATH, exc)), 500
    return jsonify(ok=True, zones=guardado)


@app.get("/api/estilo")
@acceso.requiere_sesion_o_token
def api_estilo_get():
    """Colores y grosores del overlay. Los edita el Studio."""
    if Estilo is None:
        return jsonify(error="no pude importar billsrc.estilo desde %s — %s"
                             % (BILLSRC_ROOT, BILLSRC_ERROR)), 500
    return jsonify(Estilo.load(ESTILO_PATH).to_dict())


@app.post("/api/estilo")
@acceso.requiere_sesion_o_token
def api_estilo_post():
    """Guarda el estilo. El detector lo relee solo: no hay que reiniciarlo."""
    if Estilo is None:
        return jsonify(error="no pude importar billsrc.estilo desde %s — %s"
                             % (BILLSRC_ROOT, BILLSRC_ERROR)), 500
    body = request.get_json(silent=True) or {}
    from dataclasses import fields
    validos = {f.name for f in fields(Estilo)}
    desconocidos = sorted(set(body) - validos)
    if desconocidos:
        # Se rechaza en vez de ignorar: un campo mal escrito que se descarta en
        # silencio es un cambio que "no hace nada" sin explicacion.
        return jsonify(error="campos desconocidos: %s" % ", ".join(desconocidos)), 400
    try:
        estilo = Estilo(**{k: v for k, v in body.items() if k in validos})
        estilo.save(ESTILO_PATH)
    except (TypeError, OSError) as exc:
        return jsonify(error="no pude guardar el estilo: %s" % exc), 500
    return jsonify(ok=True, estilo=estilo.to_dict())


@app.get("/health")
def health():
    return jsonify(status="ok", app="billcount-web")


# --------------------------------------------------------------------- pagina

# La pagina de calibracion con el video en vivo se borro: el Studio ya muestra
# el mismo stream, mas grande y con el dibujo de zonas encima. Dos lugares para
# hacer lo mismo es uno de mas para mantener. Las rutas /stream y /snapshot
# quedan: son las que consume el Studio.


@app.get("/")
@acceso.requiere_sesion
def index():
    """El muro de billetes. Lo que se ve al entrar.

    NO es el video: son los billetes que el detector YA conto, con la foto que
    sacó de cada uno. La diferencia importa -- el video muestra lo que esta
    pasando, el muro muestra lo que quedo REGISTRADO, que es lo que despues hay
    que poder defender cuando la caja no cierra."""
    return render_template("index.html")


# ------------------------------------------------------------------ acceso
@app.route("/login", methods=["GET", "POST"])
def login():
    siguiente = request.values.get("next") or "/"
    if not siguiente.startswith("/") or siguiente.startswith("//"):
        # Un "next" que apunte afuera convierte el login en un trampolin para
        # mandar a alguien a otro sitio con el mismo link.
        siguiente = "/"

    if request.method == "GET":
        if acceso.hay_sesion():
            return redirect(siguiente)
        return render_template("login.html", siguiente=siguiente, error=None)

    usuario = request.form.get("usuario", "")
    if acceso.valida(usuario, request.form.get("clave", "")):
        acceso.entrar(usuario)
        log.info("entro %s", usuario)
        return jsonify(ok=True, destino=siguiente)
    log.warning("intento de acceso fallido")
    return jsonify(ok=False, error="Usuario o contraseña incorrectos"), 401


@app.get("/logout")
def logout():
    acceso.salir()
    return redirect(url_for("login"))


# ------------------------------------------------------------------ billetes
@app.get("/api/billetes")
@acceso.requiere_sesion
def api_billetes():
    try:
        desde = int(request.args.get("desde", "0"))
        hasta = int(request.args.get("hasta", "0"))
        limite = int(request.args.get("limite", "60"))
        sesion = int(request.args.get("sesion", "0"))
    except ValueError:
        return jsonify(error="parametros invalidos"), 400
    try:
        return jsonify(billetes=lectura.billetes(desde_id=desde, hasta_id=hasta,
                                                 limite=limite, sesion=sesion))
    except lectura.SinBase as exc:
        return jsonify(error="no puedo leer la base: %s" % exc), 503


@app.get("/api/corridas")
@acceso.requiere_sesion
def api_corridas():
    """Las corridas con su configuracion, para poder comparar.

    Borrar la base entre pruebas era la unica forma de saber que billetes eran
    de que corrida. Con esto conviven: cada arqueo queda separado y se sabe con
    que parametros corrio."""
    try:
        return jsonify(corridas=lectura.corridas(
            limite=int(request.args.get("limite") or 40)))
    except lectura.SinBase as exc:
        return jsonify(error="no puedo leer la base: %s" % exc), 503
    except Exception as exc:
        app.logger.exception("fallo /api/corridas")
        return jsonify(error="la consulta fallo: %s" % exc), 500


@app.get("/api/resumen")
@acceso.requiere_sesion
def api_resumen():
    try:
        return jsonify(lectura.resumen_del_dia())
    except lectura.SinBase as exc:
        return jsonify(error="no puedo leer la base: %s" % exc), 503


@app.get("/billete/<int:bill_id>")
@acceso.requiere_sesion
def ver_billete(bill_id):
    """Redirige al muro con ese billete abierto.

    La revision frame por frame vivia en una pagina aparte y ahora es el MISMO
    modal del muro: es mas detalle del mismo billete, no otro lugar al que hay
    que ir y del que hay que volver. La ruta queda para que los enlaces viejos
    --y los que uno se manda por mensaje-- sigan llevando a algun lado.

    Dos pantallas que dibujan lo mismo terminan dibujandolo distinto; con una
    sola eso no puede pasar."""
    return redirect("/?billete=%d" % bill_id)


@app.get("/api/billete/<int:bill_id>")
@acceso.requiere_sesion
def api_un_billete(bill_id):
    try:
        billete = lectura.un_billete(bill_id)
    except lectura.SinBase as exc:
        return jsonify(error="no puedo leer la base: %s" % exc), 503
    except Exception as exc:
        # Un error de consulta tiene que DECIR que paso. La primera version
        # dejaba salir un 500 en HTML y la pagina mostraba "no pude cargar el
        # billete", que no dice nada -- y atras habia tres nombres de columna
        # mal escritos.
        app.logger.exception("fallo /api/billete/%s", bill_id)
        return jsonify(error="la consulta fallo: %s" % exc), 500
    if billete is None:
        return jsonify(error="no existe el billete %d" % bill_id), 404
    return jsonify(billete)


@app.get("/tira/<path:clave>")
@acceso.requiere_sesion
def frame_de_billete(clave):
    """Un frame de la tira. Mismo cuidado que con los snapshots: la clave viene
    de la base, y una ruta de archivo armada con datos se valida igual."""
    return send_from_directory(TIRA_PATH, clave, mimetype="image/jpeg",
                               max_age=86400)


@app.get("/snapshots/<path:clave>")
@acceso.requiere_sesion
def snapshot_de_billete(clave):
    """Sirve el recorte de un billete.

    `send_from_directory` y no abrir el archivo a mano: es el que se encarga de
    que una clave con '..' no salga de la carpeta. La clave viene de la base,
    pero igual se valida -- una ruta de archivo armada con datos es una ruta de
    archivo armada con datos, venga de donde venga."""
    return send_from_directory(SNAPSHOTS_PATH, clave, mimetype="image/jpeg",
                               max_age=86400)


if __name__ == "__main__":
    # debug=False siempre: el debugger de Werkzeug es ejecucion remota de codigo
    # para cualquiera que llegue al puerto.
    # threaded=True es NECESARIO: el generador MJPEG ocupa un hilo mientras el
    # navegador mira, y sin hilos la pagina y la API quedarian bloqueadas.
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")),
            debug=False, threaded=True)
