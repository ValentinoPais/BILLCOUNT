#!/usr/bin/env python3
"""
run.py -- Detector de BillCount.

Lee una fuente de video (archivo / webcam / RTSP), corre YOLO + ByteTrack y
guarda un billete por vez en la base.

QUE es un billete se decide de tres maneras, y la elige --modo:

  gesto   se cuenta cada vez que la mano que cuenta va a buscar otro billete al
          fajo. No mira el billete para decidir CUANDO, mira las manos: los
          billetes van siempre de la mano que sostiene a la mano que cuenta, y
          cada billete es la misma accion repetida. Ver src/manos.py.

  linea   se cuenta cada CRUCE de la linea de conteo. La identidad solo tiene
          que aguantar un frame: que el tracker le cambie el id a un billete
          deja de importar. Ver src/lineas.py.
  track   un track estable es un billete (lo que habia antes). Depende de que
          ByteTrack mantenga el id, y no lo mantiene: una mano que pasa por
          encima se lo cambia, y reordenar el fajo hace aparecer billetes
          "nuevos" que ya estaban. Ver src/bills.py.

En los tres casos, QUE billete es sale de las mismas piezas: la denominacion mas
votada y la serie por consenso multi-frame.

La zona limita DONDE se cuenta: fuera del poligono no se cuenta nada. Sin eso el
detector cuenta el fajo que espera al costado y lo que quede sobre la mesa.

El frame anotado se publica para que lo miren la web y el Studio. No hay una
segunda inferencia en ningun lado: lo que se ve es lo que el detector hizo. No
abre ninguna ventana: adentro del contenedor no hay pantalla, y el preview del
Studio es como se mira una corrida.

Uso tipico (dentro del contenedor lo arma docker/entrypoint.sh):
    python run.py --source /data/test.mp4 --model models/billetes.pt --modo linea
"""

import argparse
import logging
import os
import signal
import sys
import time

import cv2

from src import overlays
from src.bills import BillAggregator
from src.db_writer import BillWriter, enabled_from_env
from src.estilo import EstiloVivo
from src.frames import Frames, datos_del_frame
from src.gesto import ContadorPorGesto
from src.publisher import FramePublisher
from src.serial_reader import read_serial, is_available as serial_available
from src.lineas import ContadorPorLinea
from src.zona import ContadorPorZona
from src.registro import (arranque, atrapar_lo_que_explota, cierre,
                          configurar as configurar_logs)
from src.snapshots import Snapshots
from src.zones import ZoneConfig

log = logging.getLogger("billcount")

# Bandera de apagado ordenado. Docker manda SIGTERM; el loop tiene que cortar
# limpio y drenar lo pendiente, no morir a mitad de un billete.
_stop = False


def _on_signal(signum, _frame):
    global _stop
    log.warning("recibi %s: cerrando ordenado...", signal.Signals(signum).name)
    _stop = True


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Detector de billetes (YOLO + ByteTrack)")
    p.add_argument("--source", default="0",
                   help="archivo de video, indice de webcam, o URL RTSP")
    p.add_argument("--model", default="yolo11n.pt", help="pesos YOLO (.pt)")
    p.add_argument("--tracker", default="configs/bytetrack.yaml")
    p.add_argument("--conf", type=float, default=0.3)
    p.add_argument("--imgsz", type=int, default=None)
    p.add_argument("--device", default="cpu", help="'cpu' o indice de GPU")
    # --- conteo ---
    p.add_argument("--zones", default="/data/zones.json",
                   help="calibracion (zona-mascara), coords normalizadas")
    p.add_argument("--estilo", default="/data/estilo.json",
                   help="colores y grosores del overlay (lo edita el Studio)")
    p.add_argument("--min-frames", type=int, default=3,
                   help="red de seguridad contra ruido; la defensa real es el "
                        "descarte de fragmentos")
    p.add_argument("--no-descartar-fragmentos", action="store_true",
                   help="contar tambien los tracks que son el mismo billete con "
                        "dos ids a la vez (para medir cuantos son)")
    p.add_argument("--modo", default="track",
                   choices=["track", "linea", "gesto", "zona"],
                   help="track: un track estable es un billete (lo que venia). "
                        "linea: se cuenta cada cruce de la linea de conteo. "
                        "zona: se cuenta cada billete que ENTRA a la zona. "
                        "gesto: se cuenta cada vez que la mano va a buscar otro "
                        "billete. Ver el docstring de src/manos.py")
    p.add_argument("--manos-modelo", default=None,
                   help="modo gesto: el .task de mediapipe (lo baja el Dockerfile)")
    p.add_argument("--sostiene", default="izq", choices=["izq", "der"],
                   help="modo gesto: que mano arranca sosteniendo el fajo. Es "
                        "solo la hipotesis inicial; el sistema la corrige "
                        "mirando cual se mueve menos")
    p.add_argument("--migraciones",
                   default=os.environ.get("MIGRACIONES", "/migraciones"),
                   help="carpeta con los .sql de db/migrations. Se corren al "
                        "arrancar: son idempotentes y asi la base nunca queda "
                        "atras del codigo que la usa.")
    p.add_argument("--tira-frames", default="/data/tira",
                   help="carpeta donde guardar TODOS los frames de cada "
                        "billete; vacio = solo el mejor")
    p.add_argument("--ventana", type=int, default=15,
                   help="modo linea: frames DESPUES del cruce que se siguen "
                        "mirando para votar la denominacion")
    p.add_argument("--ventana-previa", type=int,
                   default=int(os.environ.get("VENTANA_PREVIA", "3") or 3),
                   help="cuantos frames de ANTES se guardan y votan. En modo "
                        "zona son los mejores: el billete todavia se ve entero, "
                        "sin la mano encima.")
    p.add_argument("--ventana-post", type=int,
                   default=int(os.environ.get("VENTANA_POST", "3") or 3),
                   help="modo zona: cuantos frames DESPUES de entrar se sigue "
                        "votando la denominacion. El frame exacto de la entrada "
                        "es el mas movido de todos; con 0 se decide solo con el.")
    p.add_argument("--voto-minimo", type=float, default=0.70,
                   help="fraccion de votos que necesita la denominacion ganadora "
                        "para darse por reconocida; abajo de eso el billete se "
                        "cuenta igual pero queda marcado como dudoso")
    p.add_argument("--close-after", type=int, default=12,
                   help="frames sin ver el track antes de cerrar el billete")
    p.add_argument("--session-label", default="",
                   help="etiqueta del arqueo (queda en count_sessions)")
    # --- salida ---
    p.add_argument("--publish", default="/shared/live.jpg",
                   help="donde publicar el frame anotado (vacio = no publicar)")
    p.add_argument("--publish-every", type=int, default=1,
                   help="publicar 1 de cada N frames (1 = todos)")
    p.add_argument("--publish-width", type=int, default=960,
                   help="ancho del frame publicado; 0 = tamano completo")
    p.add_argument("--snapshots", default="/data/snapshots",
                   help="carpeta donde guardar el recorte de cada billete; "
                        "vacio = sin snapshots")
    p.add_argument("--status-file", default="/shared/status.json")
    p.add_argument("--log-dir", default="/data/log",
                   help="carpeta del archivo de log; vacio = solo consola")
    p.add_argument("--log-every", type=int, default=30, help="loguear cada N frames")
    p.add_argument("--heartbeat-every", type=int, default=30,
                   help="segundos entre latidos a la base (0 = off)")
    p.add_argument("--loop", action="store_true",
                   help="reiniciar el video al terminar (util para calibrar)")
    return p.parse_args(argv)


def _as_source(value):
    """'0' -> 0 (webcam). Cualquier otra cosa se pasa tal cual (archivo o URL)."""
    return int(value) if str(value).isdigit() else value


def _mask(source):
    """Oculta credenciales de una URL RTSP antes de loguearla. Nunca imprimir passwords."""
    text = str(source)
    if "://" not in text or "@" not in text:
        return text
    scheme, rest = text.split("://", 1)
    creds, host = rest.rsplit("@", 1)
    user = creds.split(":", 1)[0]
    return "%s://%s:***@%s" % (scheme, user, host)


# Lo que de verdad es un stream: algo con esquema de red. Una camara USB es un
# entero. Todo lo demas es una ruta a un archivo, EXISTA O NO.
ESQUEMAS = ("rtsp://", "rtmp://", "http://", "https://", "udp://", "tcp://")


def es_stream(source):
    """True si la fuente es un stream de red.

    Se mira el ESQUEMA y no si el archivo existe. Antes era al reves --
    `not os.path.isfile(...)` -- y eso tenia un agujero feo: un archivo que no
    esta (una letra mal, un video renombrado, un bind-mount que no monto) daba
    "es un stream", y el detector se quedaba reconectando a un archivo. Ninguna
    de las dos cosas que uno querria: ni conto, ni dijo que el archivo no estaba.

    Una camara USB (un entero) queda como NO stream, igual que antes: es lo que
    se venia usando y cambiarlo aca seria cambiar de callado como se comporta
    una fuente que no tiene nada que ver con este arreglo."""
    if isinstance(source, int):
        return False
    return str(source).lower().startswith(ESQUEMAS)


def _distancia(d):
    """La distancia entre manos para el HUD, en radios de la que sostiene.

    Un "nan" o un "inf" en pantalla hacen dudar del sistema entero por algo que
    solo quiere decir "todavia no hay dos manos". Se dice con un guion."""
    if d is None or d != d or d == float("inf"):
        return "-"
    return "%.2f" % d


def _abortar(writer):
    """Cortar antes de empezar, cerrando la sesion de conteo.

    La sesion se abre antes de armar el contador --el encabezado lleva su
    numero--, asi que salir sin cerrarla dejaria una corrida abierta para
    siempre en la base, y el proximo que mire la tabla no va a poder distinguir
    "se cayo" de "nunca arranco"."""
    if writer is not None:
        try:
            writer.close()
        except Exception:
            pass
    return 2


def _que_hay_al_lado(ruta, maximo=12):
    """Los videos que SI estan en esa carpeta, para no tener que adivinar.

    "no pude abrir la fuente" obliga a ir a mirar la carpeta a mano. Con la
    lista al lado, una mayuscula de diferencia se ve de una."""
    carpeta = os.path.dirname(str(ruta)) or "."
    try:
        nombres = sorted(os.listdir(carpeta))
    except OSError as exc:
        return ["tampoco pude leer la carpeta %s (%s)" % (carpeta, exc)]
    videos = [n for n in nombres
              if os.path.splitext(n)[1].lower() in
              (".mp4", ".mkv", ".avi", ".mov", ".m4v", ".webm")]
    if not videos:
        return ["en %s no hay ningun video" % carpeta]
    lineas = ["en %s hay:" % carpeta]
    lineas += ["    %s" % n for n in videos[:maximo]]
    if len(videos) > maximo:
        lineas.append("    ... y %d mas" % (len(videos) - maximo))
    return lineas


class VideoSource:
    """Captura con reconexion.

    Una camara IP se cae, se reinicia o larga un socket mudo, y el detector tiene
    que sobrevivir a eso sin intervencion. Un archivo, en cambio, TERMINA: ahi no
    se reconecta nada, se corta el loop (o se reinicia, con --loop)."""

    RECONNECT_MAX = 30          # segundos de backoff maximo

    def __init__(self, source, loop=False):
        self.source = _as_source(source)
        self.is_stream = es_stream(self.source)
        # Un archivo que NO esta. Se separa de is_stream a proposito: antes
        # "no existe" caia en "es un stream", y un nombre mal escrito se volvia
        # una camara que se reconecta para siempre en vez de un error.
        self.falta_el_archivo = (not self.is_stream
                                 and not isinstance(self.source, int)
                                 and not os.path.isfile(str(self.source)))
        self.loop = bool(loop) and not self.is_stream
        self.cap = None
        self._backoff = 1

    def open(self):
        self.cap = cv2.VideoCapture(self.source)
        if not self.cap.isOpened():
            return False
        self._backoff = 1
        return True

    def read(self):
        """(ok, frame). ok=False significa fin de fuente (no error recuperable)."""
        if self.cap is None and not self.open():
            if not self.is_stream:
                return False, None
            self._wait()
            return True, None            # sigue intentando
        ok, frame = self.cap.read()
        if ok:
            return True, frame
        if self.loop:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self.cap.read()
            if ok:
                return True, frame
            return False, None
        if not self.is_stream:
            return False, None           # el archivo se termino: fin normal
        log.warning("se corto el stream; reconectando en %ss", self._backoff)
        self.release()
        self._wait()
        return True, None

    def _wait(self):
        time.sleep(self._backoff)
        self._backoff = min(self._backoff * 2, self.RECONNECT_MAX)

    @property
    def fps(self):
        if self.cap is None:
            return 0.0
        return float(self.cap.get(cv2.CAP_PROP_FPS) or 0.0)

    def release(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None


def build_writer():
    """BillWriter CONECTADO, sin sesion abierta todavia.

    La sesion se abre aparte y despues de las migraciones: ver el comentario
    en main(). Separarlas es lo que evita que una columna nueva se lleve
    puesta la primera corrida."""
    if not enabled_from_env():
        log.info("DB_ENABLED sin setear: se cuenta pero NO se guarda nada")
        return None
    writer = BillWriter()
    writer.connect()
    return writer


def config_de_la_corrida(args, zonas):
    """CON QUE corrio este arqueo, en numeros y no en prosa.

    Va a la fila de la sesion y es lo que despues permite comparar dos
    corridas. La version de prosa que se imprime en el encabezado sirve para
    leerla una vez; esta sirve para ponerla al lado de otra.

    La fuente va enmascarada: una URL RTSP lleva usuario y clave."""
    return {
        "modo": args.modo,
        "fuente": _mask(args.source),
        "modelo": args.model,
        "conf": args.conf,
        "imgsz": args.imgsz,
        "device": args.device,
        "voto_minimo": args.voto_minimo,
        "ventana": args.ventana,
        "ventana_previa": args.ventana_previa,
        "ventana_post": args.ventana_post,
        "min_frames": args.min_frames,
        "close_after": args.close_after,
        "sostiene": args.sostiene,
        "zonas": len(getattr(zonas, "zonas", []) or []),
        "version": os.environ.get("BILLCOUNT_VERSION") or None,
    }


def persist(writer, bill, snapshots=None, frames=None):
    """Guarda un billete, su foto y sus lecturas. Best-effort: nunca frena el loop.

    El orden importa: PRIMERO la fila del conteo, despues la foto. La fila es lo
    que no se puede perder; la foto es una ayuda, y si falla el billete ya esta
    contado."""
    if writer is None:
        if snapshots is not None:
            snapshots.olvidar(bill["track_ref"])
        if frames is not None:
            frames.olvidar(bill["track_ref"])
        return None
    bill_id = writer.insert_bill(
        denom_code=bill["denom_code"],
        denom_conf=bill["denom_conf"],
        serial_text=bill["serial_text"],
        serial_conf=bill["serial_conf"],
        track_ref=bill["track_ref"],
        frames_read=bill["frames_read"],
        video_frame=bill["video_frame"],
        video_time_sec=bill["video_time_sec"],
        status_code=bill["status_code"],
        pos_x=bill.get("pos_x"), pos_y=bill.get("pos_y"),
        zona=bill.get("zona"),
        denom_voto=bill.get("denom_voto"),
    )
    if snapshots is not None:
        if bill_id:
            # El archivo se llama como el id del billete: la foto y su fila se
            # encuentran una a la otra sin ninguna tabla de por medio.
            foto = snapshots.guardar(bill["track_ref"], bill_id)
            if foto:
                writer.insert_bill_image(bill_id, foto[0],
                                         sha256=foto[1], nbytes=foto[2])
        else:
            # Sin fila no hay a que colgar la foto (el billete quedo en el
            # buffer porque la base estaba caida). Se suelta el recorte.
            snapshots.olvidar(bill["track_ref"])
    if frames is not None:
        if bill_id:
            writer.insert_bill_frames(bill_id,
                                      frames.guardar(bill["track_ref"], bill_id))
        else:
            frames.olvidar(bill["track_ref"])
    if bill_id and bill["reads"]:
        writer.insert_bill_reads(
            bill_id,
            [(bill["video_frame"], 1, text, conf) for text, conf in bill["reads"]],
        )
    return bill_id


def main(argv=None):
    args = parse_args(argv)
    # A consola Y a archivo. `docker compose logs` muestra lo ultimo y se pierde
    # al recrear el contenedor; el archivo queda en la carpeta del proyecto y se
    # puede abrir, buscar y comparar entre corridas.
    destino = configurar_logs("detector", carpeta=args.log_dir)
    # Los errores no atrapados TAMBIEN al archivo. Sin esto, un error en el loop
    # deja el log con la sesion abierta, el encabezado, la sesion cerrada por el
    # `finally`, y nada mas: no se distingue de un detector que arranca y se
    # apaga solo.
    atrapar_lo_que_explota(log)
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    # Import tardio: ultralytics tarda segundos en cargar, y si los argumentos
    # estan mal conviene fallar antes de pagar eso.
    from ultralytics import YOLO

    zonas = ZoneConfig(args.zones)
    estilo_vivo = EstiloVivo(args.estilo)
    _config_de_la_corrida = {
        "fuente": _mask(args.source),
        "modelo": args.model,
        "confianza": args.conf,
        "frames minimos": args.min_frames,
        "cerrar tras": args.close_after,
        "voto minimo": "%d%%" % round(args.voto_minimo * 100),
        "zonas": (", ".join(z.nombre for z in zonas.zonas)
                  if zonas.hay_zonas else "SIN ZONAS -- se cuenta todo el cuadro"),
        "modo": {"gesto": "GESTO -- cada vez que la mano busca un billete",
                 "linea": "LINEA -- se cuenta cada cruce",
                 "zona": "ZONA -- se cuenta cada billete que ENTRA",
                 }.get(args.modo, "track -- un track estable es un billete"),
        "votos": ("%d frames antes de entrar + %d despues"
                  % (args.ventana_previa, args.ventana_post)
                  if args.modo == "zona" else "no se usan asi"),
        "linea": (str(zonas.linea) if args.modo == "linea" else "no se usa"),
        "manos": ("sostiene la %s (se corrige solo)"
                  % ("izquierda" if args.sostiene == "izq" else "derecha")
                  if args.modo == "gesto" else "no se usan"),
        "fragmentos": ("no aplica en este modo" if args.modo != "track"
                       else ("se descartan (gana el track mas viejo)"
                             if not args.no_descartar_fragmentos
                             else "SE CUENTAN (modo medicion)")),
        "snapshots": args.snapshots or "APAGADOS",
        "tira": (args.tira_frames or "APAGADA") if args.modo == "gesto"
                else "no se usa",
        "log": destino or "solo consola",
    }
    log.info("  device        = %s", args.device)
    log.info("  lector serie  = %s", "activo" if serial_available() else "STUB (serie ilegible)")

    model = YOLO(args.model)
    names = model.names

    source = VideoSource(args.source, loop=args.loop)
    if source.falta_el_archivo:
        # El caso mas comun de todos y el que peor avisaba: la ruta esta bien
        # escrita en Windows pero adentro del contenedor no existe. Windows no
        # distingue mayusculas y Linux si, asi que "Video.mp4" abre en la PC y
        # no abre en el contenedor. Por eso se lista lo que SI hay al lado.
        log.error("ESA FUENTE NO EXISTE ADENTRO DEL CONTENEDOR: %s",
                  _mask(args.source))
        for linea in _que_hay_al_lado(args.source):
            log.error("  %s", linea)
        return 2
    if not source.open() and not source.is_stream:
        log.error("no pude abrir la fuente: %s", _mask(args.source))
        return 2

    # PRIMERO EL ESQUEMA, DESPUES LOS DATOS, Y EL ORDEN NO ES COSMETICO. La
    # fila de la sesion usa columnas que agrega una migracion; abrirla antes
    # rompe la primera corrida despues de cada migracion nueva, y rompe feo: el
    # INSERT falla, el writer se marca caido, y con el writer caido las
    # migraciones --que son justo lo que lo arreglaria-- ni se corren. La
    # corrida entera queda "sin base" y los billetes se guardan sin sesion.
    writer = build_writer()
    if getattr(writer, "aplicar_migraciones", None):
        resultado = writer.aplicar_migraciones(args.migraciones)
        if resultado:
            hechas, fallados = resultado
            log.info("migraciones: %d aplicadas%s", hechas,
                     ("  --  FALLARON: %s" % ", ".join(fallados)) if fallados else "")
            if fallados:
                log.error("estas migraciones no se pudieron aplicar: %s. La "
                          "corrida sigue, pero lo que dependa de ellas no va a "
                          "andar.", ", ".join(fallados))

    # Y RECIEN AHORA la sesion, con la base ya al dia.
    if writer is not None:
        writer.open_session(args.session_label,
                            config=config_de_la_corrida(args, zonas))
    # El encabezado va DESPUES de abrir la sesion, para que lleve su numero:
    # "la corrida 12" es una frase que se puede verificar en la tabla sin
    # borrarla antes de cada prueba.
    corrida = getattr(writer, "session_id", None)
    arranque(log, "CORRIDA #%s" % (corrida if corrida else "sin base"),
             _config_de_la_corrida)

    # Gesto Y zona: los dos guardan pelicula. Avisar solo en gesto dejaba al
    # modo zona descubriendo la columna que falta de a un billete por vez.
    if args.modo in ("gesto", "zona") and getattr(writer, "tira_disponible", None):
        if writer.tira_disponible() is False:
            # Una linea, arriba de todo, en vez de mil iguales abajo.
            log.error("LA PELICULA NO SE VA A PODER GUARDAR: a la tabla "
                      "bill_images le falta la columna `datos`. Corre la "
                      "migracion db/migrations/2026-09-19_tira_de_frames.sql. "
                      "Los billetes se cuentan igual; lo que no vas a tener es "
                      "el frame por frame.")

    publisher = FramePublisher(args.publish, every=args.publish_every,
                               enabled=bool(args.publish), ancho=args.publish_width)
    totals = {"bills": 0, "ok": 0, "doubtful": 0, "unreadable": 0}

    snapshots = Snapshots(args.snapshots, cv2=cv2)

    # Listas de un elemento y no enteros: on_bill es un closure y en Python 2/3
    # sin `nonlocal` una asignacion adentro crearia una variable local nueva.
    primer_bill_id = [None]
    ultimo_bill_id = [None]

    def on_bill(bill):
        totals["bills"] += 1
        totals[bill["status_code"]] = totals.get(bill["status_code"], 0) + 1
        log.info("billete #%d  clase=%s  serie=%s  estado=%s  frames=%d  voto=%d%%",
                 totals["bills"], bill["denom_code"],
                 bill["serial_text"] or "-", bill["status_code"],
                 bill["frames_read"], round((bill.get("denom_voto") or 0) * 100))
        bill_id = persist(writer, bill, snapshots, tira)
        if bill_id:
            if primer_bill_id[0] is None:
                primer_bill_id[0] = bill_id
            ultimo_bill_id[0] = bill_id

    modo_linea = args.modo == "linea"
    modo_gesto = args.modo == "gesto"
    modo_zona = args.modo == "zona"
    manos_ojo = None
    if modo_gesto:
        from src.deteccion_manos import DetectorDeManos
        manos_ojo = DetectorDeManos(modelo=args.manos_modelo)
        manos_ojo.abrir()
        aggregator = ContadorPorGesto(on_close=on_bill, ventana=args.ventana,
                                      voto_minimo=args.voto_minimo,
                                      sostiene_es=args.sostiene)
        if not manos_ojo.activo:
            # Se corta ACA y no se corre igual. Un modo que estructuralmente no
            # puede contar no tiene que gastar cuarenta segundos de video para
            # terminar en cero: desde afuera, una corrida de 0 billetes parece
            # que el conteo fallo, cuando en realidad nunca arranco.
            log.error("MODO GESTO SIN DETECTOR DE MANOS: no hay nada que "
                      "contar. %s", manos_ojo.motivo or "")
            return _abortar(writer)
    elif modo_zona:
        # Sin `ventana`: en este modo el billete se cuenta EN el frame en que
        # entra y no se lo mira mas. `ventana_previa` si, y es la que importa:
        # son los frames de AFUERA, donde el billete se ve entero.
        aggregator = ContadorPorZona(zonas, on_close=on_bill,
                                     ventana_previa=args.ventana_previa,
                                     ventana_posterior=args.ventana_post,
                                     voto_minimo=args.voto_minimo)
        if not zonas.hay_zonas:
            # Y SE SIGUE IGUAL, a diferencia de los otros modos. La zona se
            # dibuja ARRIBA DEL PREVIEW, y el preview lo publica este mismo
            # proceso: si el detector se corta, no hay preview; sin preview no
            # se puede dibujar la zona; y sin zona el detector se corta. Se
            # entra en ese circulo y no se sale desde la interfaz.
            #
            # zones.json se relee solo cuando le cambia el mtime, asi que en
            # cuanto la zona se dibuja, el conteo arranca sin reiniciar nada.
            log.warning("MODO ZONA SIN NINGUNA ZONA: por ahora no se cuenta "
                        "nada. Dibujala arrastrando sobre el preview (Studio, "
                        "pestana Fuente y prueba); el detector la toma sola.")
    elif modo_linea:
        aggregator = ContadorPorLinea(zonas.linea, on_close=on_bill,
                                      ventana=args.ventana,
                                      ventana_previa=args.ventana_previa,
                                      voto_minimo=args.voto_minimo)
        if not zonas.linea.activa:
            log.error("MODO LINEA SIN LINEA DIBUJADA: no hay nada que contar. "
                      "El modo linea ya no se configura desde el Studio; si lo "
                      "necesitas, la linea vive en zones.json.")
            return _abortar(writer)
    else:
        aggregator = BillAggregator(min_frames=args.min_frames,
                                    close_after=args.close_after,
                                    on_close=on_bill,
                                    descartar_fragmentos=not args.no_descartar_fragmentos,
                                    voto_minimo=args.voto_minimo)
    # La tira entera de cada billete: es lo que despues contesta "¿por que
    # conto ESTE billete?". Solo en modo gesto, que es el unico que sabe a
    # que billete mirar en cada frame.
    # En gesto y en zona. Antes era solo gesto, y el modo que se terminaba
    # usando guardaba un frame por billete --la foto-- y nada mas: la pantalla
    # de revision quedaba con "1 / 1" y sin datos de que vio el detector.
    #
    # En modo zona el tope de frames por billete sale de las dos ventanas: los
    # de antes de entrar mas los de despues, mas un poco de aire.
    tope = max(6, args.ventana_previa + args.ventana_post + 3)
    tira = Frames(args.tira_frames if (modo_gesto or modo_zona) else "",
                  cv2=cv2, maximo=tope, rodante=modo_zona)
    frame_no = 0
    descartados = 0
    t0 = time.time()
    last_beat = 0.0
    last_status = 0.0
    fps_src = source.fps or 25.0

    track_kwargs = dict(persist=True, tracker=args.tracker, conf=args.conf,
                        device=args.device, verbose=False)
    if args.imgsz:
        track_kwargs["imgsz"] = args.imgsz

    try:
        while not _stop:
            ok, frame = source.read()
            if not ok:
                log.info("fin de la fuente")
                break
            if frame is None:
                continue                      # reconectando
            frame_no += 1
            zonas.tick()
            estilo_vivo.tick()
            estilo = estilo_vivo.estilo
            h, w = frame.shape[:2]

            results = model.track(frame, **track_kwargs)[0]
            observations, detecciones = [], []
            fuera_de_zona = 0
            # Las manos, ANTES del update: el gesto es lo que decide si en
            # este frame empieza un billete.
            manos = (manos_ojo.manos(frame, t_ms=int(frame_no * 1000 / fps_src),
                                     cv2=cv2)
                     if manos_ojo is not None else [])

            if results.boxes is not None and results.boxes.id is not None:
                ids = results.boxes.id.int().tolist()
                clases = results.boxes.cls.int().tolist()
                confs = results.boxes.conf.tolist()
                xyxy = results.boxes.xyxy.tolist()
                for track_id, cls, conf, box in zip(ids, clases, confs, xyxy):
                    class_name = names[int(cls)]
                    cx = (box[0] + box[2]) / 2.0
                    cy = (box[1] + box[3]) / 2.0
                    nx, ny = cx / w, cy / h
                    # LA zona: afuera no se cuenta. Se filtra ACA, antes del
                    # agregador, asi un billete que nunca entro a la bandeja no
                    # acumula ni una observacion.
                    #
                    # Se pregunta en coordenadas NORMALIZADAS y no en pixeles
                    # porque la zona esta guardada normalizada: convertirla a
                    # pixeles para preguntar y volver seria redondear dos veces.
                    zona = zonas.zona_de(nx, ny)
                    # En modo ZONA no se filtra: lo de afuera es justamente lo
                    # que hay que ver para reconocer una ENTRADA. Filtrarlo aca
                    # dejaria al contador sin ningun "estaba afuera" contra el
                    # cual comparar, y no contaria nunca.
                    if zonas.hay_zonas and zona is None and not modo_zona:
                        descartados += 1
                        fuera_de_zona += 1
                        continue
                    # El OCR corre por deteccion y por frame: cada lectura es un
                    # voto mas para el consenso del billete. Hoy es un stub.
                    serial_read = read_serial(frame, box, class_name)
                    # Centro NORMALIZADO: asi la posicion guardada no depende de
                    # la resolucion, igual que la calibracion de la zona.
                    observations.append((track_id, class_name, conf, serial_read,
                                         (nx, ny),
                                         (abs(box[2] - box[0]) / w,
                                          abs(box[3] - box[1]) / h),
                                         zona.id if zona else None))
                    # La foto se saca MIENTRAS el billete se ve: cuando el
                    # track se cierra y se escribe la fila, el billete ya no
                    # esta en cuadro y no hay nada que recortar.
                    if not modo_gesto:
                        # En modo gesto la foto NO se ofrece por track: el
                        # billete no se llama como el track, se llama como el
                        # gesto. Se ofrece mas abajo, con la clave del billete
                        # y con la deteccion que la mano tiene delante.
                        snapshots.ofrecer(track_id, frame, box, conf)
                    if modo_linea or modo_gesto or modo_zona:
                        # El estado sale DESPUES del update: si se conto o no se
                        # sabe recien cuando se lo compara con el frame anterior
                        # (linea) o con las manos (gesto).
                        detecciones.append(dict(box=box, clase=class_name,
                                                conf=conf, estado="contando",
                                                frames=0, frames_necesarios=0))
                    else:
                        estado, vistos, necesarios = aggregator.estado_de(track_id)
                        detecciones.append(dict(box=box, clase=class_name, conf=conf,
                                                estado=estado, frames=vistos,
                                                frames_necesarios=necesarios))

            t_sec = round(frame_no / fps_src, 3)
            if modo_gesto:
                aggregator.update(observations, frame_no=frame_no, t_sec=t_sec,
                                  manos=manos)
            else:
                aggregator.update(observations, frame_no=frame_no, t_sec=t_sec)
            if modo_linea or modo_gesto or modo_zona:
                for d, estado in zip(detecciones, aggregator.estados):
                    d["estado"] = estado
            if modo_zona:
                # LA PELICULA EN MODO ZONA. Se le ofrece el cuadro a TODAS las
                # detecciones, no solo a las que ya son billete: cuando una
                # entra a la zona, los frames que valen son los de ANTES --el
                # billete todavia sin la mano encima-- y esos hay que haberlos
                # venido guardando. Las que nunca entran las barre
                # `olvidar_todo_menos` cada 120 frames.
                datos_zona = datos_del_frame(detecciones, w, h,
                                             descartados=fuera_de_zona,
                                             zonas=zonas.zonas)
                for k, obs in enumerate(observations):
                    # VERDE SOLO EN EL INSTANTE EN QUE SE CUENTA. El estado ya
                    # viene repartido arriba y en modo zona dice "contado" en un
                    # unico frame: el de la entrada. Marcar la deteccion como
                    # elegida en TODOS sus frames --que es lo que hacia-- pintaba
                    # de verde los diez frames de una vuelta y borraba justo el
                    # dato que se esta buscando, que es cual fue el frame que
                    # disparo el conteo.
                    entro = (k < len(detecciones)
                             and detecciones[k].get("estado") == "contado")
                    marcado = dict(datos_zona)
                    marcado["detecciones"] = [
                        dict(d, elegido=(i == k and entro))
                        for i, d in enumerate(datos_zona["detecciones"])]
                    tira.ofrecer(obs[0], frame, marcado, frame_no, t_sec)
            if modo_gesto:
                # LA FOTO. El billete del modo gesto se llama como el gesto
                # (1, 2, 3...) y no como el track de YOLO, asi que ofrecerla por
                # track era guardarla con una llave que despues nadie busca: al
                # cerrar, `snapshots.guardar(track_ref)` no encontraba nada y el
                # billete quedaba sin foto. Cuando por casualidad un numero de
                # gesto coincidia con un id de track, era peor: salia la foto de
                # otro billete.
                elegido = aggregator.elegido
                if elegido is not None and elegido < len(detecciones):
                    d = detecciones[elegido]
                    for clave in aggregator.tracks_abiertos:
                        snapshots.ofrecer(clave, frame, d["box"], d["conf"])
                # LA TIRA: el cuadro entero con lo que paso en el frame, para
                # cada billete que todavia esta juntando votos.
                #
                # Va DESPUES de repartir los estados: antes, todas las
                # detecciones dirian "contando" y la pelicula no mostraria cual
                # se eligio, que es justo lo que hay que poder mirar.
                #
                # Se le pasa la LISTA de billetes abiertos, no uno por uno:
                # adentro el JPEG se codifica una sola vez y se comparte. Pasar
                # una clave suelta rompia con "'int' object is not iterable".
                tira.ofrecer(aggregator.tracks_abiertos, frame,
                             datos_del_frame(detecciones, w, h,
                                             elegido=aggregator.elegido,
                                             sostiene=aggregator.sostiene,
                                             cuenta=aggregator.cuenta,
                                             gesto=aggregator.gesto,
                                             descartados=fuera_de_zona,
                                             alcance=aggregator.alcance,
                                             zonas=zonas.zonas),
                             frame_no, t_sec)
            if frame_no % 120 == 0:
                # Red de seguridad: el agregador cierra tracks por su cuenta
                # (fragmentos, parpadeos) y no siempre pasa por on_bill.
                snapshots.olvidar_todo_menos(aggregator.tracks_abiertos)
                tira.olvidar_todo_menos(aggregator.tracks_abiertos)

            # --- frame anotado (para el preview) ---
            if publisher.enabled:
                # Se ACHICA ANTES de dibujar. Al reves, cada grosor y cada
                # texto se divide por el factor de escala y termina invisible:
                # una caja de 2 px sobre 4K publicada a 960 queda en 0,5 px.
                k = publisher.escala(w)
                if k < 1.0:
                    vista = cv2.resize(frame, (int(w * k), int(h * k)),
                                       interpolation=cv2.INTER_AREA)
                else:
                    vista = frame.copy()
                vh, vw = vista.shape[:2]
                vistas = [dict(d, box=[v * k for v in d["box"]]) for d in detecciones] \
                    if k < 1.0 else detecciones
                overlays.dibujar_zonas(cv2, vista, zonas.poligonos_px(vw, vh), estilo)
                if modo_linea:
                    # Solo en modo linea. Dibujarla siempre --apagada y con un
                    # cartel-- tenia sentido cuando la linea se calibraba
                    # mirando el video; hoy el Studio ni siquiera la dibuja, y
                    # lo unico que hacia era tapar el cuadro con una diagonal
                    # que no significa nada.
                    overlays.dibujar_linea(cv2, vista, zonas.linea, estilo,
                                           contados=aggregator.cruces)
                overlays.dibujar_detecciones(cv2, vista, vistas, estilo)
                if modo_gesto:
                    # El esqueleto de las dos manos, con el rol a la vista. Sin
                    # esto el modo gesto es una caja negra que suma billetes:
                    # no se puede ver si una mano se detecto mal, ni si los
                    # roles quedaron al reves, ni por que el umbral no dispara.
                    overlays.dibujar_manos(
                        cv2, vista, aggregator.sostiene, aggregator.cuenta,
                        estilo, distancia=aggregator.gesto.distancia,
                        agarrando=aggregator.gesto.adentro)
                transcurrido = time.time() - t0
                # UN IF Y NO UNA CADENA DE TERNARIOS. La version anterior era
                # `A if modo_linea else B if modo_zona else C if modo_gesto
                # else D` y las condiciones quedaron corridas un lugar: en modo
                # zona se armaban las lineas del modo gesto, que le piden
                # `aggregator.gesto` a un contador que no lo tiene. Un
                # AttributeError por frame, en el unico modo nuevo.
                if modo_linea:
                    hud = [
                        "billetes: %d      cruces: %d" % (
                            totals["bills"], aggregator.cruces),
                        "cruzando: %d      fuera de zona: %d      dudosos: %d" % (
                            aggregator.open_tracks, descartados,
                            aggregator.dudosos_por_voto),
                    ]
                elif modo_zona and not zonas.hay_zonas:
                    # Se dice EN EL VIDEO, que es donde esta mirando el que
                    # tiene que dibujarla.
                    hud = ["SIN ZONA: dibujala arrastrando sobre este preview",
                           "no se esta contando nada"]
                elif modo_zona:
                    hud = [
                        "billetes: %d      entradas: %d" % (
                            totals["bills"], aggregator.entradas),
                        "mirando afuera: %d      dudosos: %d" % (
                            len(aggregator.tracks_abiertos),
                            aggregator.dudosos_por_voto),
                    ]
                elif modo_gesto:
                    hud = [
                        "billetes: %d      gestos: %d" % (
                            totals["bills"], aggregator.gestos),
                        "abiertos: %d      manos: %s (entra %.2f)      dudosos: %d" % (
                            aggregator.open_tracks,
                            _distancia(aggregator.gesto.distancia),
                            aggregator.gesto.entra, aggregator.dudosos_por_voto),
                    ]
                else:
                    hud = [
                        "billetes: %d      fragmentos: %d" % (
                            totals["bills"], aggregator.fragmentos_descartados),
                        "en cuadro: %d      fuera de zona: %d      rapidos: %d" % (
                            aggregator.open_tracks, descartados, aggregator.parpadeos),
                    ]
                # EL MODO, SIEMPRE. Mirando el video no habia forma de saber
                # cual estaba corriendo, y los modos se ven parecido y cuentan
                # distinto.
                hud.append("frame %d      %.1f fps      modo: %s" % (
                    frame_no, frame_no / transcurrido if transcurrido else 0.0,
                    args.modo.upper()))
                overlays.dibujar_hud(cv2, vista, hud, estilo)
                publisher.publish(vista, cv2)

            ahora = time.time()
            transcurrido = ahora - t0
            fps = frame_no / transcurrido if transcurrido else 0.0

            if args.log_every and frame_no % args.log_every == 0:
                log.info("frame %d  |  %.1f fps  |  billetes=%d  abiertos=%d  "
                         "fuera de zona=%d  fragmentos=%d  rapidos=%d",
                         frame_no, fps, totals["bills"], aggregator.open_tracks,
                         descartados, aggregator.fragmentos_descartados,
                         aggregator.parpadeos)

            if args.status_file and ahora - last_status >= 1.0:
                publisher.write_status(args.status_file, dict(
                    frame=frame_no, fps=round(fps, 1),
                    bills=totals["bills"], ok=totals.get("ok", 0),
                    doubtful=totals.get("doubtful", 0),
                    unreadable=totals.get("unreadable", 0),
                    open_tracks=aggregator.open_tracks, out_of_zone=descartados,
                    fragments=aggregator.fragmentos_descartados,
                    too_fast=aggregator.parpadeos,
                    source=_mask(args.source), model=args.model,
                ))
                last_status = ahora

            if (writer and args.heartbeat_every
                    and ahora - last_beat >= args.heartbeat_every):
                writer.heartbeat(fps=round(fps, 2),
                                 note="frame=%d billetes=%d" % (frame_no, totals["bills"]))
                last_beat = ahora

    finally:
        # Los tracks todavia abiertos son billetes reales que ya se vieron. Si no
        # se cierran aca, se pierden justo los ultimos del conteo.
        aggregator.flush()
        source.release()
        if writer is not None:
            writer.close()

    transcurrido = time.time() - t0
    fotos_mal = getattr(writer, "imagenes_falladas", 0)
    tiras_mal = getattr(writer, "tiras_falladas", 0)
    cierre(log, "FIN DE LA CORRIDA #%s" % (corrida if corrida else "sin base"), {
        "billetes": "%d  (ok=%d  dudosos=%d  ilegibles=%d)" % (
            totals["bills"], totals.get("ok", 0),
            totals.get("doubtful", 0), totals.get("unreadable", 0)),
        # El rango es lo que permite hablar de UNA corrida sin borrar la tabla.
        "ids": ("%s..%s" % (primer_bill_id[0], ultimo_bill_id[0])
                if primer_bill_id[0] else "ninguno"),
        "frames": "%d en %.1fs  (%.1f fps)" % (
            frame_no, transcurrido,
            frame_no / transcurrido if transcurrido else 0.0),
        "entradas": (aggregator.entradas if modo_zona else "no se usan"),
        "descartados": ("fuera de zona=%d  (sin fragmentos en este modo)" % descartados
                        if (modo_linea or modo_gesto) else
                        "fuera de zona=%d  fragmentos=%d  demasiado rapidos=%d" % (
                            descartados, aggregator.fragmentos_descartados,
                            aggregator.parpadeos)),
        "voto flojo": aggregator.dudosos_por_voto,
        "gestos": (aggregator.gestos if modo_gesto else "no se usan"),
        "tira": ("%d frames en disco%s" % (
                     tira.guardados,
                     "  <-- %d billetes SIN pelicula en la base" % tiras_mal
                     if tiras_mal else "")
                 if modo_gesto else "no se usa"),
        "snapshots": "%d en disco  |  %d filas en la base%s" % (
            snapshots.guardados, getattr(writer, "imagenes_guardadas", 0),
            "  <-- %d FALLARON" % fotos_mal if fotos_mal else ""),
    })
    if fotos_mal:
        log.error("HAY SNAPSHOTS EN DISCO SIN FILA EN LA BASE: no se van a ver "
                  "en la web. Mirar los errores de db_writer mas arriba.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
