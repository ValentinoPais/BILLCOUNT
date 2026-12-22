"""
lectura.py -- Lo que la web lee de la base. SOLO LECTURA.

La web NUNCA escribe en `bills`. Esa tabla es el libro contable del arqueo y el
unico que la escribe es el detector: si la web pudiera tocarla, la respuesta a
"¿este numero es lo que conto el sistema?" dejaria de ser si o no.

La conexion se abre por consulta y no se guarda en una global: Flask atiende con
varios hilos, y una conexion de mysql-connector compartida entre hilos entrega
resultados cruzados entre pedidos. Abrir de nuevo cuesta milisegundos y esto se
consulta cada pocos segundos, no cada frame.
"""

import logging
import json
import os

log = logging.getLogger("lectura")

try:
    import mysql.connector as mysql
    from mysql.connector import Error as MySQLError
except ImportError:                                # pragma: no cover
    mysql = None
    MySQLError = Exception

# Offset para los cortes por dia. La base guarda en UTC a proposito (no se
# corre con el horario de verano ni al mudar de servidor) y el dia se arma al
# consultar.
TZ = os.environ.get("TZ_OFFSET", "-03:00")


def _config():
    return dict(
        host=os.environ.get("DB_HOST", "mysql"),
        port=int(os.environ.get("DB_PORT", "3306")),
        database=os.environ.get("DB_NAME", "billcount"),
        user=os.environ.get("DB_USER", "billcount_app"),
        password=os.environ.get("DB_PASSWORD", ""),
        connection_timeout=5,
    )


class SinBase(Exception):
    """La base no contesta. Se distingue de un error de consulta a proposito:
    uno se arregla esperando y el otro no."""


def _consultar(sql, params=()):
    if mysql is None:
        raise SinBase("falta mysql-connector-python en la imagen de la web")
    try:
        cnx = mysql.connect(**_config())
    except MySQLError as exc:
        raise SinBase(str(exc))
    try:
        cur = cnx.cursor(dictionary=True)
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        try:
            cnx.close()
        except Exception:
            pass


# ------------------------------------------------------------------ billetes
_BILLETES = """
SELECT
  b.id,
  b.counted_at,
  CONVERT_TZ(b.counted_at, '+00:00', %s)            AS local_at,
  COALESCE(d.label, '?')                            AS denominacion,
  d.value_minor                                     AS valor_menor,
  b.denom_conf                                      AS conf,
  b.denom_votes                                     AS voto,
  b.frames_read                                     AS frames,
  b.serial_text                                     AS serie,
  s.code                                            AS estado,
  s.label                                           AS estado_label,
  COALESCE(z.label, '')                             AS zona,
  b.session_id                                      AS corrida,
  -- UNA foto por billete, y no una fila por imagen. `bill_images` paso a
  -- tener un renglon por FRAME cuando se guardo la pelicula, asi que el LEFT
  -- JOIN de antes multiplicaba cada billete por sus dieciseis frames: el muro
  -- mostraba dieciseis cuadraditos iguales por billete, quince de ellos sin
  -- miniatura. La subconsulta trae la elegida (mejor = 1) y devuelve siempre
  -- una sola fila, tenga el billete pelicula o no.
  (SELECT bi.image_key FROM bill_images bi
    WHERE bi.bill_id = b.id ORDER BY bi.mejor DESC, bi.id LIMIT 1) AS foto,
  (SELECT bi.nbytes FROM bill_images bi
    WHERE bi.bill_id = b.id ORDER BY bi.mejor DESC, bi.id LIMIT 1) AS foto_bytes
FROM bills b
LEFT JOIN denominations d ON d.id = b.denomination_id
LEFT JOIN zones z         ON z.id = b.zone_id
JOIN bill_statuses s      ON s.id = b.status_id
WHERE b.id > %s AND (%s = 0 OR b.id < %s) AND (%s = 0 OR b.session_id = %s)
ORDER BY b.id DESC
LIMIT %s
"""


def billetes(desde_id=0, hasta_id=0, limite=60, sesion=0):
    """Los billetes contados, del mas nuevo al mas viejo.

    Dos ventanas, y las dos existen para no traerse la lista entera:

      `desde_id`  solo lo MAS NUEVO que ese id. Es lo que pide la pagina en
                  cada refresco: con mil billetes por dia, traer todo cada dos
                  segundos es la diferencia entre unos kilobytes y varios
                  megabytes por minuto.
      `hasta_id`  solo lo MAS VIEJO que ese id. Es lo que pide la pagina al
                  llegar al final scrolleando, para seguir hacia atras.

    Las dos en cero: los ultimos `limite`, que es lo que hace falta al abrir."""
    limite = max(1, min(int(limite), 500))
    hasta = int(hasta_id or 0)
    # `sesion` en cero quiere decir TODAS: con un solo parametro se cubren las
    # dos vistas --el muro entero y una corrida sola-- sin duplicar la consulta.
    ses = int(sesion or 0)
    filas = _consultar(_BILLETES, (TZ, int(desde_id), hasta, hasta, ses, ses, limite))
    return [_a_json(f) for f in filas]


def _a_json(f):
    valor = f.get("valor_menor")
    return {
        "id": f["id"],
        "hora": f["local_at"].strftime("%H:%M:%S") if f.get("local_at") else "",
        "fecha": f["local_at"].strftime("%Y-%m-%d") if f.get("local_at") else "",
        "denominacion": f["denominacion"],
        "importe": (valor / 100.0) if valor is not None else None,
        "conf": round(f["conf"] / 100.0, 1) if f.get("conf") is not None else None,
        "voto": round(f["voto"] / 100.0, 1) if f.get("voto") is not None else None,
        "frames": f.get("frames"),
        "serie": f.get("serie") or "",
        "estado": f.get("estado") or "",
        "estado_label": f.get("estado_label") or "",
        "zona": f.get("zona") or "",
        # De que corrida es. El muro las separa con un encabezado: sin esto,
        # tres pruebas seguidas son una sola tira de cuadraditos y la unica
        # forma de distinguirlas era borrar la base entre una y otra.
        "corrida": f.get("corrida"),
        "foto": f.get("foto") or "",
    }


# --------------------------------------------------------------- un billete
#
# El SELECT sale del mismo molde que _BILLETES a proposito. La primera version
# se escribio de memoria y uso tres columnas que no existen (`value_cents` por
# `value_minor`, `denom_vote` por `denom_votes`, `d.code` por `d.label`): la
# consulta fallaba, Flask devolvia un 500 en HTML y la pagina mostraba "no pude
# cargar el billete", que no dice nada de lo que paso.
_UN_BILLETE = """
SELECT
  b.id,
  b.counted_at,
  CONVERT_TZ(b.counted_at, '+00:00', %s)            AS local_at,
  COALESCE(d.label, '?')                            AS denominacion,
  d.value_minor                                     AS valor_menor,
  b.denom_conf                                      AS conf,
  b.denom_votes                                     AS voto,
  b.frames_read                                     AS frames,
  b.serial_text                                     AS serie,
  s.code                                            AS estado,
  s.label                                           AS estado_label,
  COALESCE(z.label, '')                             AS zona,
  b.track_ref                                       AS track_ref,
  b.video_frame                                     AS video_frame,
  b.video_time_sec                                  AS video_time_sec
FROM bills b
LEFT JOIN denominations d ON d.id = b.denomination_id
LEFT JOIN zones z         ON z.id = b.zone_id
JOIN bill_statuses s      ON s.id = b.status_id
WHERE b.id = %s
"""

# La foto vieja (una sola por billete) y la tira nueva viven en la misma tabla.
# Se piden por separado de la fila del billete para que un billete sin tira siga
# abriendo: la mayoria de los billetes contados hasta ahora no tienen ninguna.
_TIRA = """
SELECT image_key, idx, frame_no, t_sec, datos, mejor
FROM bill_images
WHERE bill_id = %s
ORDER BY (idx IS NULL), idx, id
"""
_TIRA_VIEJA = """
SELECT image_key, NULL AS idx, NULL AS frame_no, NULL AS t_sec,
       NULL AS datos, 1 AS mejor
FROM bill_images
WHERE bill_id = %s
ORDER BY id
"""


def un_billete(bill_id):
    """Un billete con SU TIRA DE FRAMES, para la pantalla de revision.

    Es la consulta que contesta "¿por que conto ESTE billete?": la fila mas
    todos los frames en que estuvo abierto, cada uno con la caja de la
    deteccion relativa a su propio recorte."""
    filas = _consultar(_UN_BILLETE, (TZ, int(bill_id)))
    if not filas:
        return None
    f = filas[0]
    billete = _a_json(f)
    billete["track_ref"] = f.get("track_ref")
    billete["video_frame"] = f.get("video_frame")
    billete["video_time_sec"] = (float(f["video_time_sec"])
                                 if f.get("video_time_sec") is not None else None)
    billete["tira"] = _tira(bill_id)
    billete["anterior"], billete["siguiente"] = _vecinos(bill_id)
    return billete


_VECINOS = """
SELECT (SELECT MAX(id) FROM bills WHERE id < %s) AS anterior,
       (SELECT MIN(id) FROM bills WHERE id > %s) AS siguiente
"""


def _vecinos(bill_id):
    """El billete de antes y el de despues, por id.

    Revisar un conteo es mirar billetes en fila: volver al muro y buscar el
    siguiente entre trescientos cuadraditos convierte una revision de dos
    minutos en una de veinte."""
    try:
        f = _consultar(_VECINOS, (int(bill_id), int(bill_id)))[0]
    except SinBase:
        raise
    except Exception:
        return None, None
    return f.get("anterior"), f.get("siguiente")


def _json(valor):
    """El driver a veces devuelve una columna JSON como texto y a veces ya
    parseada. Las dos son validas; lo que no puede pasar es que la pantalla
    tenga que adivinar cual le toco."""
    if valor is None or isinstance(valor, (dict, list)):
        return valor
    try:
        return json.loads(valor if isinstance(valor, str) else valor.decode("utf-8"))
    except (ValueError, AttributeError, UnicodeDecodeError):
        return None


def _tira(bill_id):
    """La tira, o la foto sola si la migracion todavia no corrio.

    Sin este respaldo, un billete viejo en una base sin migrar tiraba la
    pantalla entera abajo -- y el motivo real (falta una columna) quedaba
    escondido detras de un 500."""
    try:
        filas = _consultar(_TIRA, (int(bill_id),))
        migrada = True
    except SinBase:
        raise
    except Exception:
        filas = _consultar(_TIRA_VIEJA, (int(bill_id),))
        migrada = False
    salida = []
    for t in filas:
        # DE DONDE SE SIRVE CADA IMAGEN. Las filas con `idx` son frames de la
        # pelicula y viven en /data/tira; la que no lo tiene es la foto del
        # billete, que vive en /data/snapshots. Decidirlo aca y no en la
        # pagina: la pagina no tiene por que saber que hay dos carpetas.
        salida.append({
            "foto": t["image_key"],
            "url": ("/tira/" if t.get("idx") is not None else "/snapshots/")
                   + t["image_key"],
            "idx": t.get("idx"),
            "frame": t.get("frame_no"),
            "t": float(t["t_sec"]) if t.get("t_sec") is not None else None,
            # Todo lo que el detector vio y decidio en ese frame, normalizado
            # 0..1: la pagina lo pinta encima sin saber la resolucion de la
            # camara. Puede venir como texto o ya parseado segun el driver.
            "datos": _json(t.get("datos")),
            "mejor": bool(t.get("mejor")),
            "migrada": migrada,
        })
    return salida


# ------------------------------------------------------------------ resumen
_RESUMEN = """
SELECT
  COUNT(*)                                                  AS billetes,
  COALESCE(SUM(d.value_minor), 0) / 100                     AS total,
  SUM(CASE WHEN b.denomination_id IS NULL THEN 1 ELSE 0 END) AS sin_denominacion,
  SUM(CASE WHEN s.code = 'doubtful' THEN 1 ELSE 0 END)      AS dudosos
FROM bills b
LEFT JOIN denominations d ON d.id = b.denomination_id
JOIN bill_statuses s      ON s.id = b.status_id
WHERE DATE(CONVERT_TZ(b.counted_at, '+00:00', %s)) = DATE(CONVERT_TZ(UTC_TIMESTAMP(), '+00:00', %s))
"""

_POR_DENOM = """
SELECT
  COALESCE(d.label, '?')                AS denominacion,
  d.value_minor                         AS valor_menor,
  COUNT(*)                              AS cantidad
FROM bills b
LEFT JOIN denominations d ON d.id = b.denomination_id
WHERE DATE(CONVERT_TZ(b.counted_at, '+00:00', %s)) = DATE(CONVERT_TZ(UTC_TIMESTAMP(), '+00:00', %s))
GROUP BY d.id, d.label, d.value_minor
ORDER BY d.value_minor
"""


def resumen_del_dia():
    """Los totales de HOY, con el dia cortado en la hora local."""
    fila = (_consultar(_RESUMEN, (TZ, TZ)) or [{}])[0]
    denoms = _consultar(_POR_DENOM, (TZ, TZ))
    return {
        "billetes": int(fila.get("billetes") or 0),
        "total": float(fila.get("total") or 0),
        "sin_denominacion": int(fila.get("sin_denominacion") or 0),
        "dudosos": int(fila.get("dudosos") or 0),
        "por_denominacion": [
            {"denominacion": d["denominacion"],
             "cantidad": int(d["cantidad"]),
             "importe": (d["valor_menor"] / 100.0 * int(d["cantidad"]))
                        if d.get("valor_menor") is not None else None}
            for d in denoms
        ],
    }


# ------------------------------------------------------------------ corridas
_CORRIDAS = """
SELECT
  cs.id,
  CONVERT_TZ(cs.started_at, '+00:00', %s)           AS empezo,
  CONVERT_TZ(cs.ended_at,   '+00:00', %s)           AS termino,
  cs.label                                          AS etiqueta,
  cs.config                                         AS config,
  COUNT(b.id)                                       AS billetes,
  COALESCE(SUM(d.value_minor), 0)                   AS total_menor
FROM count_sessions cs
LEFT JOIN bills b         ON b.session_id = cs.id
LEFT JOIN denominations d ON d.id = b.denomination_id
GROUP BY cs.id, cs.started_at, cs.ended_at, cs.label, cs.config
ORDER BY cs.id DESC
LIMIT %s
"""


_CORRIDAS_SIN_CONFIG = _CORRIDAS.replace("cs.config                                         AS config,",
                                         "NULL                                              AS config,") \
                                 .replace("cs.label, cs.config", "cs.label")


def corridas(limite=40):
    """Las corridas, de la mas nueva a la mas vieja, con CON QUE corrio cada una.

    Los totales se recalculan con un COUNT y un SUM en vez de leer las columnas
    congeladas de la sesion: esas se escriben al cerrar, y una corrida que sigue
    andando --o que se corto-- las tiene viejas o en cero. Mostrar un total que
    no coincide con los billetes que estan ahi abajo es peor que tardar dos
    milisegundos mas.

    `config` se devuelve parseada: la pagina no tiene por que saber si el driver
    le dio texto o un dict."""
    # Igual que la tira: si la migracion todavia no corrio, la pagina no puede
    # quedarse en blanco por una columna que es un EXTRA. Sin `config` se
    # muestran las corridas igual y se dice que no hay config guardada.
    try:
        filas = _consultar(_CORRIDAS, (TZ, TZ, int(limite)))
    except SinBase:
        raise
    except Exception:
        filas = _consultar(_CORRIDAS_SIN_CONFIG, (TZ, TZ, int(limite)))
    salida = []
    for f in filas:
        empezo, termino = f.get("empezo"), f.get("termino")
        salida.append({
            "id": f["id"],
            "fecha": empezo.strftime("%Y-%m-%d") if empezo else "",
            "hora": empezo.strftime("%H:%M:%S") if empezo else "",
            "termino": termino.strftime("%H:%M:%S") if termino else None,
            "etiqueta": f.get("etiqueta") or "",
            "billetes": int(f.get("billetes") or 0),
            "importe": int(f.get("total_menor") or 0),
            "config": _json(f.get("config")),
        })
    return salida
