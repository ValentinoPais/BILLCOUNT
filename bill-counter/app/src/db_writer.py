"""
db_writer.py -- Persistencia directa de billetes contados en Percona/MySQL.
--------------------------------------------------------------------------
Inserta una fila en `bills` por cada billete que el detector da por cerrado.
Escritura directa y sincronica (sin MQTT). Es best-effort: cualquier error de
base se loguea y NUNCA interrumpe el loop de video en tiempo real.

Adaptado de vision-lab/app/src/db_writer.py. Se conserva la logica de
resiliencia (que es la parte cara de acertar) y se cambia el modelo de datos:
    events -> bills, object_classes -> denominations.

Diferencia deliberada contra el original: una clase desconocida NO se crea
sola. En el sistema de cafes, inventar una clase nueva era inofensivo; aca una
denominacion inventada entra en un total de plata con valor 0 y hace que el
arqueo cierre mal sin que nadie se entere. Un billete cuya clase no esta en
`denominations` se guarda con denomination_id NULL y estado 'doubtful', y se
loguea fuerte.

Configuracion por entorno:
    DB_ENABLED   habilita la persistencia (1/true/yes)
    DB_HOST      host de la base (default billcount-mysql)
    DB_PORT      puerto (default 3306)
    DB_NAME      base (default billcount)
    DB_USER      usuario (default billcount_app)
    DB_PASSWORD  password
    CAMERA_CODE  identifica la camara/contenedor (default cam1)
"""

import json
import logging
import os
import time
import uuid
from collections import deque
from datetime import datetime

try:
    import mysql.connector
    from mysql.connector import Error as MySQLError
    from mysql.connector import IntegrityError
except Exception:  # mysql-connector no instalado
    mysql = None

    class MySQLError(Exception):
        pass

    class IntegrityError(MySQLError):
        pass


# Codigo de MySQL para violacion de unique key.
ER_DUP_ENTRY = 1062

log = logging.getLogger("db_writer")


def enabled_from_env():
    return os.environ.get("DB_ENABLED", "").strip().lower() in ("1", "true", "yes")


def _ms(t):
    """Trunca a milisegundos -- la precision real de DATETIME(3).

    Python trae microsegundos y MySQL los REDONDEA al insertar, asi que un valor
    guardado para un reintento dejaria de ser igual a la fila que el servidor
    escribio. Normalizar ANTES del primer insert hace que lo que tenemos en
    memoria sea identico a lo que quedo grabado.
    """
    return None if t is None else t.replace(microsecond=t.microsecond // 1000 * 1000)


def _bp(value):
    """Confianza 0..1 (float) -> basis points 0..10000 (int), acotado."""
    if value is None:
        return None
    return max(0, min(10000, int(round(float(value) * 10000))))


class BillWriter:
    # Backoff de reconexion y buffer acotado para billetes que llegan con la base caida.
    RETRY_SECONDS = 5
    # Un conteo de 1000 billetes a ~1/s son ~17 minutos de escritura continua.
    # 5000 entradas cubren de sobra un reinicio de Percona con recovery de InnoDB,
    # que es justo la caida que este buffer existe para sobrevivir.
    PENDING_MAX = 5000

    def __init__(self):
        self.conn = None
        self.cur = None
        self.camera_id = None
        self.session_id = None
        # La etiqueta con la que se abrio, para poder reabrirla igual si la
        # fila desaparece de la base a mitad de una corrida.
        self._session_label = ""
        # Con que parametros corre este arqueo. Viaja a la fila de la sesion.
        self._session_config = None
        self.enabled = False
        self._denom_cache = {}
        self._status_cache = {}
        self._zone_cache = {}
        self.imagenes_guardadas = 0
        self.imagenes_falladas = 0
        # La foto del billete y su pelicula fallan por motivos distintos y se
        # arreglan distinto. Con un contador compartido, 17 tiras que no se
        # pudieron guardar se anunciaban como "17 fotos fallaron" al lado de
        # "17 filas en la base", que se contradicen. Una alarma que miente es
        # una alarma que se deja de mirar.
        self.tiras_falladas = 0
        # Estado de resiliencia: mientras DB_ENABLED este puesto, el writer NUNCA
        # se rinde. Ante una falla se marca "caido", reintenta como mucho cada
        # RETRY_SECONDS (perezosamente, en las llamadas de insert) y bufferea hasta
        # PENDING_MAX filas en memoria, conservando su counted_at original.
        self._retry_after = 0.0
        self._pending = deque(maxlen=self.PENDING_MAX)
        self._was_connected = False
        self.camera_code = os.environ.get("CAMERA_CODE", "cam1")
        self.cfg = dict(
            host=os.environ.get("DB_HOST", "billcount-mysql"),
            port=int(os.environ.get("DB_PORT", "3306")),
            database=os.environ.get("DB_NAME", "billcount"),
            user=os.environ.get("DB_USER", "billcount_app"),
            password=os.environ.get("DB_PASSWORD", ""),
        )

    # ---- conexion --------------------------------------------------------- #

    def connect(self):
        if mysql is None:
            log.warning("mysql-connector-python no instalado; persistencia deshabilitada")
            return False
        try:
            self.conn = mysql.connector.connect(
                connection_timeout=5, autocommit=True, **self.cfg
            )
            self.cur = self.conn.cursor()
            self._denom_cache.clear()
            self._status_cache.clear()
            self._zone_cache.clear()
            self.camera_id = self._resolve_camera(self.camera_code)
            self.enabled = self.camera_id is not None
            if self.enabled and not self._was_connected:
                log.warning("conexion a la base establecida (camara=%s); %d fila(s) en buffer",
                            self.camera_code, len(self._pending))
            self._was_connected = self.enabled
            return self.enabled
        except MySQLError as exc:
            if self._was_connected:
                log.warning("se perdio la conexion a la base (%s); bufferizando, reintento cada %ss",
                            exc, self.RETRY_SECONDS)
                self._was_connected = False
            self.enabled = False
            self._retry_after = time.monotonic() + self.RETRY_SECONDS
            return False

    def _ensure_connection(self, force=False):
        """True si el writer es usable, reconectando perezosamente con backoff.

        Se llama en cada insert; estando caido reintenta como mucho cada
        RETRY_SECONDS (o ya mismo con force=True), asi se auto-cura despues de un
        reinicio de MySQL en vez de quedar mudo hasta que reinicien el contenedor."""
        if self.enabled:
            return True
        if mysql is None:
            return False
        if force or time.monotonic() >= self._retry_after:
            return self.connect()
        return False

    def _mark_down(self, exc):
        if self._was_connected:
            log.warning("fallo la escritura (%s); bufferizando, reintento cada %ss",
                        exc, self.RETRY_SECONDS)
            self._was_connected = False
        self.enabled = False
        self._denom_cache.clear()
        self._status_cache.clear()
        self._zone_cache.clear()
        self._retry_after = time.monotonic() + self.RETRY_SECONDS

    # ---- lookups ---------------------------------------------------------- #

    def _resolve_camera(self, code):
        self.cur.execute("SELECT id FROM cameras WHERE code=%s", (code,))
        row = self.cur.fetchone()
        if row:
            return row[0]
        self.cur.execute("INSERT INTO cameras (code, name) VALUES (%s, %s)", (code, code))
        return self.cur.lastrowid

    def _resolve_denomination(self, code):
        """id de la denominacion, o None si esa clase no esta en la tabla.

        A proposito NO la crea. Ver el docstring del modulo: una denominacion
        inventada vale 0 y arruina el total del arqueo en silencio."""
        if code is None:
            return None
        if code in self._denom_cache:
            return self._denom_cache[code]
        self.cur.execute("SELECT id FROM denominations WHERE code=%s", (code,))
        row = self.cur.fetchone()
        did = row[0] if row else None
        if did is None:
            log.error("clase '%s' desconocida: no esta en `denominations`. El billete se "
                      "guarda SIN importe y marcado como dudoso. Agregala al seed o "
                      "corregi el nombre de clase del modelo.", code)
        self._denom_cache[code] = did
        return did

    def _resolve_zone(self, code, label=None):
        """id de la zona, creandola si no existe.

        Al reves que las denominaciones, que NO se crean solas: una denominacion
        inventada vale 0 y arruina el arqueo en silencio, mientras que una zona
        nueva no cambia ningun total -- solo agrupa. Y crearla sola es lo que
        hace que dibujar una zona en el Studio ya empiece a separar los totales,
        sin tener que tocar la base a mano."""
        if not code:
            return None
        if code in self._zone_cache:
            return self._zone_cache[code]
        self.cur.execute("SELECT id FROM zones WHERE code=%s", (code,))
        row = self.cur.fetchone()
        if row:
            zid = row[0]
        else:
            self.cur.execute("INSERT INTO zones (code, label) VALUES (%s, %s)",
                             (code, label or code))
            zid = self.cur.lastrowid
            log.info("zona nueva registrada: %s", code)
        self._zone_cache[code] = zid
        return zid

    def _resolve_status(self, code):
        if code in self._status_cache:
            return self._status_cache[code]
        self.cur.execute("SELECT id FROM bill_statuses WHERE code=%s", (code,))
        row = self.cur.fetchone()
        sid = row[0] if row else 2          # sin match -> 'doubtful', nunca 'ok'
        self._status_cache[code] = sid
        return sid

    # ---- sesiones de conteo ----------------------------------------------- #

    def open_session(self, label="", config=None):
        """Abre una sesion de conteo (un arqueo) y la deja como sesion activa.

        `config` es CON QUE corrio: el modo, las ventanas, los umbrales, la
        fuente. Se guarda con el arqueo porque sin eso comparar dos corridas es
        imposible -- los numeros quedan en la base y los parametros que los
        produjeron quedan en un .env que ya se piso."""
        self._session_label = label or ""
        if config is not None:
            self._session_config = config
        if not self._ensure_connection():
            log.warning("sin base: los billetes se van a guardar sin sesion asociada")
            return None
        try:
            sid_uuid = uuid.uuid4().bytes
            ahora = _ms(datetime.utcnow())
            try:
                self.cur.execute(
                    "INSERT INTO count_sessions (session_uuid, camera_id, status_id, label, config, started_at) "
                    "VALUES (%s, %s, 1, %s, %s, %s)",
                    (sid_uuid, self.camera_id, label, self._config_json(), ahora),
                )
            except MySQLError:
                # SIN LA COLUMNA `config` SE ABRE IGUAL. Esa columna la agrega
                # una migracion, y una sesion que no se abre no es "se pierde la
                # config": es que TODOS los billetes de la corrida se guardan sin
                # sesion, la corrida no aparece en la web y el detector dice
                # "sin base". Guardar de menos es aceptable; no guardar nada, no.
                log.warning("count_sessions todavia no tiene la columna config: "
                            "la corrida se abre sin guardar sus parametros")
                self.cur.execute(
                    "INSERT INTO count_sessions (session_uuid, camera_id, status_id, label, started_at) "
                    "VALUES (%s, %s, 1, %s, %s)",
                    (sid_uuid, self.camera_id, label, ahora),
                )
            self.session_id = self.cur.lastrowid
            log.info("sesion de conteo #%s abierta (%s)", self.session_id, label or "sin etiqueta")
            return self.session_id
        except MySQLError as exc:
            self._mark_down(exc)
            return None

    def _config_json(self):
        """La config como texto JSON, o None. Nunca levanta: que no se pueda
        serializar un parametro no puede impedir que arranque una corrida."""
        if not self._session_config:
            return None
        try:
            return json.dumps(self._session_config, ensure_ascii=False,
                              default=str, sort_keys=True)
        except (TypeError, ValueError) as exc:      # pragma: no cover
            log.error("no pude guardar la config de la corrida (%s)", exc)
            return None

    def close_session(self):
        """Cierra la sesion activa y congela sus totales.

        Los totales se calculan con un SUM sobre `bills` en vez de irse
        acumulando fila a fila: si un insert se perdio o se reintento, el total
        sigue siendo el de las filas que REALMENTE quedaron guardadas."""
        if self.session_id is None or not self._ensure_connection():
            return
        try:
            self.cur.execute(
                "UPDATE count_sessions cs SET "
                "  cs.ended_at = %s, "
                "  cs.status_id = 2, "
                "  cs.bill_count = (SELECT COUNT(*) FROM bills b WHERE b.session_id = cs.id), "
                "  cs.total_minor = COALESCE((SELECT SUM(d.value_minor) FROM bills b "
                "     JOIN denominations d ON d.id = b.denomination_id "
                "     WHERE b.session_id = cs.id), 0) "
                "WHERE cs.id = %s",
                (_ms(datetime.utcnow()), self.session_id),
            )
            log.info("sesion de conteo #%s cerrada", self.session_id)
        except MySQLError as exc:
            log.error("no se pudo cerrar la sesion #%s (%s)", self.session_id, exc)

    # ---- buffer ----------------------------------------------------------- #

    def _buffer(self, kw):
        """Guarda una fila hasta que vuelva la base, y AVISA cuando se llena.

        deque(maxlen=) tira la mas vieja en silencio, que es exactamente la falla
        que este buffer existe para evitar: perderla sin decir nada es peor que
        perderla a los gritos."""
        if len(self._pending) == self.PENDING_MAX:
            log.error("buffer LLENO (%d filas); se descarta la mas vieja -- la base "
                      "lleva esa cantidad de escrituras inaccesible", self.PENDING_MAX)
        self._pending.append(kw)

    def _drain_pending(self):
        """Inserta lo bufferizado en orden FIFO (propaga MySQLError; lo no drenado queda)."""
        drained = 0
        while self._pending:
            self._insert_bill_row(self._pending[0])
            self._pending.popleft()
            drained += 1
        if drained:
            log.warning("base recuperada: se insertaron %d fila(s) bufferizadas", drained)

    # ---- insert del billete ----------------------------------------------- #

    def _insert_bill_row(self, kw):
        """Ejecuta el INSERT del billete (propaga MySQLError). kw trae los campos
        originales, asi un billete bufferizado conserva su counted_at real."""
        denom_id = self._resolve_denomination(kw["denom_code"])
        status = kw["status_code"]
        if denom_id is None:
            # Un billete SIN IMPORTE es el peor caso posible y tiene que verse
            # como tal. Antes solo se degradaba el estado 'ok', asi que un
            # billete sin denominacion Y con la serie ilegible quedaba guardado
            # como 'unreadable' -- un estado que suena a "falta el OCR" y
            # escondia lo importante: que ese billete no suma a ningun total.
            status = "doubtful"
        status_id = self._resolve_status(status)
        try:
            self.cur.execute(
                "INSERT INTO bills "
                "(bill_uuid, session_id, camera_id, zone_id, denomination_id, "
                " status_id, serial_text, serial_conf, denom_conf, denom_votes, "
                " track_ref, frames_read, pos_x, pos_y, counted_at, video_frame, "
                " video_time_sec) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    # El uuid se genera UNA vez en insert_bill y viaja en kw. No se
                    # regenera aca: los reintentos y el drenaje del buffer reusan el
                    # mismo valor, asi la unique key uq_bill_uuid convierte un intento
                    # repetido en un no-op. Generarlo por intento anularia esa key, y
                    # una conexion que muere despues de que el servidor commiteo
                    # guardaria el mismo billete dos veces.
                    kw["bill_uuid"],
                    kw["session_id"],
                    self.camera_id,
                    self._resolve_zone(kw.get("zona")),
                    denom_id,
                    status_id,
                    kw["serial_text"],
                    kw["serial_conf"],
                    kw["denom_conf"],
                    kw["denom_votes"],
                    kw["track_ref"],
                    kw["frames_read"],
                    kw["pos_x"],
                    kw["pos_y"],
                    kw["counted_at"],
                    kw["video_frame"],
                    kw["video_time_sec"],
                ),
            )
        except IntegrityError as exc:
            if getattr(exc, "errno", None) == ER_DUP_ENTRY:
                # Este billete exacto ya esta guardado: un intento anterior commiteo
                # antes de que supieramos el resultado. Idempotente por diseno.
                log.info("billete ya guardado (uuid duplicado); no se cuenta dos veces")
                return None
            if self._sesion_fantasma(exc) and self._reabrir_sesion():
                # LA SESION DESAPARECIO DE LA BASE. Pasa cuando alguien resetea
                # la base con el detector prendido: `DELETE FROM count_sessions`
                # se lleva la fila, el detector sigue con el id viejo en memoria
                # y desde ese momento TODOS los billetes rebotan contra la
                # foreign key. Una corrida entera perdida por un boton apretado
                # en el momento equivocado, y ninguna pista en el video.
                #
                # Se abre una sesion nueva y se reintenta UNA vez. Peor caso: la
                # corrida queda partida en dos sesiones, que es infinitamente
                # mejor que no guardar nada.
                kw["session_id"] = self.session_id
                try:
                    return self._insert_bill_row(kw)
                except MySQLError as exc2:
                    exc = exc2
            # Cualquier otra cosa (foreign key, valor invalido) va a fallar igual por
            # mas que se reintente, asi que bufferearla para siempre trabaria la cola.
            log.error("billete RECHAZADO por la base y PERDIDO (%s); camara=%s clase=%s serie=%s",
                      exc, self.camera_code, kw.get("denom_code"), kw.get("serial_text"))
            return None
        return self.cur.lastrowid or None

    def insert_bill(self, denom_code, denom_conf=None, serial_text=None, serial_conf=None,
                    counted_at=None, track_ref=None, frames_read=0,
                    video_frame=None, video_time_sec=None, status_code="ok",
                    pos_x=None, pos_y=None, zona=None, denom_voto=None):
        """Inserta un billete y devuelve su id (o None). Best-effort: nunca levanta.

        Resiliente: si MySQL esta caido, el billete se bufferea (acotado) y se
        inserta cuando vuelve la conexion, conservando su counted_at original.
        Devuelve None para los bufferizados (su snapshot se saltea; la fila del
        conteo es lo que no se puede perder)."""
        kw = dict(
            bill_uuid=uuid.uuid4().bytes,
            session_id=self.session_id,
            denom_code=denom_code,
            denom_conf=_bp(denom_conf),
            denom_votes=_bp(denom_voto),
            serial_text=(serial_text or None),
            serial_conf=_bp(serial_conf),
            track_ref=(str(track_ref) if track_ref is not None else None),
            frames_read=int(frames_read or 0),
            counted_at=_ms(counted_at or datetime.utcnow()),
            video_frame=video_frame,
            video_time_sec=video_time_sec,
            status_code=status_code,
            pos_x=(round(float(pos_x), 5) if pos_x is not None else None),
            pos_y=(round(float(pos_y), 5) if pos_y is not None else None),
            zona=(str(zona) if zona else None),
        )
        if not self._ensure_connection():
            self._buffer(kw)
            return None
        try:
            self._drain_pending()
            return self._insert_bill_row(kw)
        except MySQLError as exc:
            self._mark_down(exc)
            # Un reconnect + retry inmediato: una conexion rancia (MySQL reiniciado
            # entre billetes) se arregla con un connect nuevo, asi un blip no pierde nada.
            if self._ensure_connection(force=True):
                try:
                    self._drain_pending()
                    return self._insert_bill_row(kw)
                except MySQLError as exc2:
                    self._mark_down(exc2)
            self._buffer(kw)
            return None

    # ---- la sesion se puede evaporar ------------------------------------- #

    @staticmethod
    def _sesion_fantasma(exc):
        """True si el rechazo es "tu sesion no existe" y no otra cosa.

        Se mira el nombre de la constraint y no solo el codigo: `bills` tiene
        varias foreign keys, y reabrir la sesion no arregla ninguna de las
        otras."""
        return "fk_bill_session" in str(exc)

    def _reabrir_sesion(self):
        viejo = self.session_id
        self.session_id = None
        nuevo = self.open_session(self._session_label)
        if nuevo:
            log.warning("la sesion #%s ya no existe en la base (la borraron "
                        "mientras el detector contaba); sigo en la sesion #%s",
                        viejo, nuevo)
            return True
        log.error("la sesion #%s ya no existe y no pude abrir una nueva", viejo)
        return False

    # ---- accesorios (best-effort, nunca levantan al loop) ----------------- #

    def insert_bill_reads(self, bill_id, reads):
        """Guarda las lecturas por frame que votaron ese serial.

        `reads`: iterable de (frame_no, serial_slot, serial_text, confidence)."""
        if not self.enabled or not bill_id or not reads:
            return
        try:
            self.cur.executemany(
                "INSERT INTO bill_reads (bill_id, frame_no, serial_slot, serial_text, confidence) "
                "VALUES (%s, %s, %s, %s, %s)",
                [(bill_id, f, s, t, _bp(c)) for f, s, t, c in reads],
            )
        except MySQLError as exc:
            log.error("no se pudieron guardar las lecturas del billete %s (%s); "
                      "el billete queda, el detalle se pierde", bill_id, exc)

    def insert_bill_image(self, bill_id, image_key, sha256=None, nbytes=None):
        """Asocia un snapshot al billete. Best-effort.

        Best-effort quiere decir que un error aca no puede voltear el conteo,
        NO que el error se pueda perder. Se lleva la cuenta de los fallos y se
        avisa al cerrar: la primera version se tragaba el error fila por fila y
        una falla sistematica (el sha mandado en hex contra una columna
        BINARY(32)) dejo los 24 billetes de una corrida sin foto sin que
        apareciera en ningun resumen."""
        if not self.enabled or not bill_id:
            return
        if sha256 is not None and len(sha256) != 32:
            # Se avisa ACA en vez de dejar que MySQL lo rechace: el mensaje de
            # la base ("Data too long") no dice de que se trata.
            log.error("el sha256 de la imagen tiene %d bytes y la columna es "
                      "BINARY(32): tiene que ser digest(), no hexdigest()",
                      len(sha256))
            sha256 = None
        try:
            self.cur.execute(
                "INSERT INTO bill_images (bill_id, image_key, sha256, nbytes) VALUES (%s, %s, %s, %s)",
                (bill_id, image_key, sha256, nbytes),
            )
            self.imagenes_guardadas += 1
        except MySQLError as exc:
            self.imagenes_falladas += 1
            log.error("no se pudo guardar la imagen del billete %s (%s)", bill_id, exc)

    def aplicar_migraciones(self, carpeta):
        """Pone la base al dia antes de contar. (ok, fallados) o None sin base.

        Va aca y no en un paso manual porque el paso manual ya se olvido dos
        veces, y olvidarlo no rompe nada visible: cuenta igual y se apaga una
        pantalla."""
        if not self.enabled:
            return None
        from .migraciones import aplicar
        return aplicar(self.cur, carpeta)

    def tira_disponible(self):
        """Si la base puede guardar la pelicula de un billete.

        La columna `datos` la agrega una migracion. Sin ella cada billete
        guarda bien su fila y su foto, y la tira falla en silencio --una linea
        de ERROR por billete, mil lineas iguales-- y la pagina de frame por
        frame queda vacia sin decir por que. Preguntarlo al arrancar cuesta una
        consulta y convierte mil lineas en una, antes de contar nada."""
        if not self.enabled:
            return None                      # sin base no hay nada que decir
        try:
            self.cur.execute("SHOW COLUMNS FROM bill_images LIKE 'datos'")
            return bool(self.cur.fetchall())
        except MySQLError:
            return False

    def insert_bill_frames(self, bill_id, filas):
        """La tira entera de un billete: un frame por fila, en orden.

        Best-effort como la foto: si falla, el billete ya esta contado. Se
        inserta en UN execute con varias filas porque son ~15 por billete y a
        mil billetes por dia una consulta por frame seria quince mil viajes a
        la base por gusto."""
        if not self.enabled or not bill_id or not filas:
            return 0
        datos = [(bill_id, image_key, idx, frame_no, t_sec, json)
                 for image_key, idx, json, frame_no, t_sec in filas]
        try:
            self.cur.executemany(
                "INSERT INTO bill_images (bill_id, image_key, idx, frame_no, "
                "t_sec, datos, mejor) VALUES (%s, %s, %s, %s, %s, %s, 0)", datos)
            return len(datos)
        except MySQLError as exc:
            self.tiras_falladas += 1
            log.error("no se pudo guardar la tira del billete %s (%s)",
                      bill_id, exc)
            return 0

    def heartbeat(self, fps=None, note=""):
        """Late para que la AUSENCIA de datos sea detectable.

        El sistema lo opera la misma persona a la que audita, asi que un detector
        apagado o con el lente tapado tiene que verse como un hueco en esta tabla,
        no como un dia tranquilo."""
        if not self._ensure_connection():
            return
        try:
            self.cur.execute(
                "INSERT INTO detector_heartbeats (camera_id, beat_at, fps, note) VALUES (%s, %s, %s, %s)",
                (self.camera_id, _ms(datetime.utcnow()), fps, note[:255]),
            )
        except MySQLError as exc:
            self._mark_down(exc)

    def close(self):
        # Lo que quede bufferizado se escribe ahora o se pierde para siempre. Un
        # detector frenado durante una caida lo descartaba en silencio.
        if self._pending and self._ensure_connection(force=True):
            try:
                self._drain_pending()
            except MySQLError as exc:
                log.error("apagado: se PERDIERON %d fila(s) bufferizadas (%s)",
                          len(self._pending), exc)
        self.close_session()
        try:
            if self.cur:
                self.cur.close()
            if self.conn:
                self.conn.close()
        except MySQLError:
            pass
