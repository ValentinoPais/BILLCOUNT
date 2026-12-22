"""
Tests del escritor de la base que NO necesitan una base.

Lo unico que se prueba aca es lo que se puede probar sin MySQL de verdad: que
el detector sepa, ANTES de contar, si la pelicula de cada billete se va a poder
guardar. Sin eso la tira falla en silencio --una linea de ERROR por billete-- y
la pagina de frame por frame queda vacia sin decir por que.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

from db_writer import BillWriter, IntegrityError, MySQLError  # noqa: E402


class CursorFalso:
    def __init__(self, filas=(), explota=False):
        self.filas = list(filas)
        self.explota = explota
        self.consultas = []

    def execute(self, sql, datos=None):
        self.consultas.append(sql)
        if self.explota:
            raise MySQLError("no existe la tabla")

    def fetchall(self):
        return self.filas


def writer(enabled=True, filas=(), explota=False):
    """Un BillWriter sin constructor: `tira_disponible` solo mira `enabled` y
    `cur`, y armar uno de verdad pediria una base."""
    w = object.__new__(BillWriter)
    w.enabled = enabled
    w.cur = CursorFalso(filas, explota)
    return w


class TestSaberSiLaPeliculaSePuedeGuardar(unittest.TestCase):

    def test_con_la_columna_datos_se_puede(self):
        self.assertIs(writer(filas=[("datos",)]).tira_disponible(), True)

    def test_sin_la_columna_datos_NO_se_puede(self):
        """Es el caso real: la migracion todavia no corrio."""
        self.assertIs(writer(filas=[]).tira_disponible(), False)

    def test_si_la_consulta_explota_tampoco(self):
        self.assertIs(writer(explota=True).tira_disponible(), False)

    def test_sin_base_no_dice_ni_que_si_ni_que_no(self):
        """Sin base no hay nada que avisar: el aviso seria un falso positivo
        arriba del aviso de que no hay base."""
        self.assertIsNone(writer(enabled=False).tira_disponible())

    def test_pregunta_por_la_columna_y_no_por_la_tabla(self):
        w = writer(filas=[("datos",)])
        w.tira_disponible()
        self.assertIn("datos", w.cur.consultas[0])


class TestRunPyLoAvisaAlArrancar(unittest.TestCase):
    """Una linea arriba de todo en vez de mil iguales abajo."""

    def _run_py(self):
        ruta = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "run.py")
        with open(ruta, encoding="utf-8") as fh:
            return fh.read()

    def test_run_py_pregunta_antes_de_contar(self):
        texto = self._run_py()
        self.assertIn("tira_disponible", texto)
        aviso = texto.find("tira_disponible")
        primera_vuelta = texto.find("while not _stop:")
        self.assertNotEqual(primera_vuelta, -1)
        self.assertLess(aviso, primera_vuelta,
                        "el aviso llega despues de empezar a contar")

    def test_el_aviso_nombra_la_migracion(self):
        """Un error que no dice que hacer obliga a venir a preguntar."""
        self.assertIn("2026-09-19_tira_de_frames.sql", self._run_py())


class CursorQueRechazaLaSesion:
    """Rechaza el primer insert de billete con la foreign key de la sesion, y
    acepta el segundo. Es lo que hace MySQL cuando la fila de count_sessions se
    borro con el detector prendido."""

    def __init__(self):
        self.inserts = []
        self.sesiones = 0
        self.lastrowid = 0

    def execute(self, sql, datos=None):
        if "INSERT INTO count_sessions" in sql:
            self.sesiones += 1
            self.lastrowid = 900 + self.sesiones
            return
        if "INSERT INTO bills" in sql:
            self.inserts.append(datos)
            if len(self.inserts) == 1:
                raise IntegrityError(
                    "1452 (23000): Cannot add or update a child row: a foreign "
                    "key constraint fails (`billcount`.`bills`, CONSTRAINT "
                    "`fk_bill_session` FOREIGN KEY (`session_id`) REFERENCES "
                    "`count_sessions` (`id`))")
            self.lastrowid = 77
            return
        self.lastrowid = 1

    def fetchall(self):
        return []

    def fetchone(self):
        return None


class TestSiLaSesionDesaparece(unittest.TestCase):
    """`Resetear la base` con el detector prendido borra count_sessions. El
    detector seguia con el id viejo en memoria y desde ese momento TODOS los
    billetes rebotaban contra la foreign key: una corrida entera perdida por un
    boton apretado en el momento equivocado, sin ninguna pista en el video."""

    def _writer(self):
        w = object.__new__(BillWriter)
        w.enabled = True
        w.cur = CursorQueRechazaLaSesion()
        w.session_id = 81
        w._session_label = ""
        w._session_config = None
        w.camera_code = "cam1"
        w.camera_id = 1
        return w

    def test_reconoce_el_rechazo_por_la_sesion(self):
        w = self._writer()
        self.assertTrue(w._sesion_fantasma(
            "1452 ... CONSTRAINT `fk_bill_session` FOREIGN KEY ..."))

    def test_y_no_confunde_otras_foreign_keys(self):
        """`bills` tiene varias. Reabrir la sesion no arregla ninguna otra."""
        w = self._writer()
        self.assertFalse(w._sesion_fantasma(
            "1452 ... CONSTRAINT `fk_bills_zone` FOREIGN KEY ..."))

    def test_abre_una_sesion_nueva_y_sigue_contando(self):
        w = self._writer()
        self.assertTrue(w._reabrir_sesion())
        self.assertEqual(w.session_id, 901)
        self.assertEqual(w.cur.sesiones, 1)


    def test_el_billete_rechazado_se_guarda_en_la_sesion_nueva(self):
        """La prueba que importa: el camino entero de insert_bill, con el
        rechazo real y el reintento. Peor caso, la corrida queda partida en dos
        sesiones -- infinitamente mejor que no guardar nada."""
        w = self._writer()
        w._ensure_connection = lambda force=False: True
        w._drain_pending = lambda: None
        w._denom_cache = {"500": 5}
        w._status_cache = {"unreadable": 3}
        w._zone_cache = {}
        w.imagenes_guardadas = w.imagenes_falladas = w.tiras_falladas = 0
        bill_id = w.insert_bill("500", status_code="unreadable")
        self.assertEqual(bill_id, 77)
        self.assertEqual(len(w.cur.inserts), 2, "no reintento el insert")
        self.assertEqual(w.cur.sesiones, 1, "no abrio una sesion nueva")
        self.assertEqual(w.session_id, 901)


class TestLaConfigDeLaCorrida(unittest.TestCase):
    """Se guarda CON QUE corrio cada arqueo. Sin eso, comparar dos corridas es
    imposible: los numeros quedan en la base y los parametros en un .env que ya
    se piso. Y borrar la base entre pruebas --que era la alternativa-- borra
    justo lo que se queria comparar."""

    def _writer(self, config):
        w = object.__new__(BillWriter)
        w.enabled = True
        w._session_label = ""
        w._session_config = config
        return w

    def test_viaja_como_json(self):
        crudo = self._writer({"modo": "zona", "ventana_post": 3})._config_json()
        self.assertEqual(json.loads(crudo), {"modo": "zona", "ventana_post": 3})

    def test_sin_config_no_se_guarda_nada(self):
        self.assertIsNone(self._writer(None)._config_json())
        self.assertIsNone(self._writer({})._config_json())

    def test_un_parametro_raro_no_voltea_la_corrida(self):
        """Que no se pueda serializar algo no puede impedir que arranque."""
        crudo = self._writer({"modo": "zona", "raro": object()})._config_json()
        self.assertIn('"modo": "zona"', crudo)

    def test_la_fuente_va_ENMASCARADA(self):
        """Una URL RTSP lleva usuario y clave. La config se muestra en la web."""
        import sys as _sys
        _sys.path.insert(0, os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        from run import config_de_la_corrida

        class Args:
            modo = "zona"; source = "rtsp://usuario:secreto@camara/stream"
            model = "models/billetes.pt"; conf = 0.5; imgsz = None; device = "cpu"
            voto_minimo = 0.7; ventana = 15; ventana_previa = 3; ventana_post = 3
            min_frames = 5; close_after = 12; sostiene = "izq"

        class Zonas:
            zonas = [1]

        cfg = config_de_la_corrida(Args(), Zonas())
        self.assertNotIn("secreto", json.dumps(cfg))
        self.assertEqual(cfg["modo"], "zona")
        self.assertEqual(cfg["ventana_post"], 3)
        self.assertEqual(cfg["zonas"], 1)


class CursorSinColumnaConfig:
    """La base de antes de la migracion: rechaza el INSERT que trae `config` y
    acepta el que no."""

    def __init__(self):
        self.intentos = []
        self.lastrowid = 0

    def execute(self, sql, datos=None):
        self.intentos.append(sql)
        if "INSERT INTO count_sessions" in sql and "config" in sql:
            raise MySQLError("1054 (42S22): Unknown column 'config' in 'field list'")
        self.lastrowid = 500

    def fetchall(self):
        return []


class TestLaSesionSeAbreAunqueFalteLaColumna(unittest.TestCase):
    """Una sesion que no se abre no es "se pierde la config": es que TODOS los
    billetes de la corrida se guardan sin sesion, la corrida no aparece en la
    web y el detector dice "sin base". Guardar de menos es aceptable; no
    guardar nada, no."""

    def _writer(self):
        w = object.__new__(BillWriter)
        w.enabled = True
        w.cur = CursorSinColumnaConfig()
        w.camera_id = 1
        w.camera_code = "cam1"
        w.session_id = None
        w._session_label = ""
        w._session_config = {"modo": "zona"}
        w._ensure_connection = lambda force=False: True
        return w

    def test_reintenta_sin_config_y_la_sesion_queda_abierta(self):
        w = self._writer()
        self.assertEqual(w.open_session("prueba"), 500)
        self.assertEqual(len(w.cur.intentos), 2, "no reintento sin la columna")
        self.assertIn("config", w.cur.intentos[0])
        self.assertNotIn("config", w.cur.intentos[1])


class TestLasMigracionesVanANTESDeLaSesion(unittest.TestCase):
    """EL ORDEN, que no es cosmetico y ya costo una corrida entera.

    La fila de la sesion usa columnas que agrega una migracion. Abriendola
    antes, el INSERT falla, el writer se marca caido, y con el writer caido las
    migraciones --que son justo lo que lo arreglaria-- ni se corren. Resultado:
    "CORRIDA #sin base" y 44 billetes guardados sin sesion."""

    def _run_py(self):
        ruta = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "run.py")
        with open(ruta, encoding="utf-8") as fh:
            return fh.read()

    def test_primero_el_esquema_despues_los_datos(self):
        texto = self._run_py()
        migrar = texto.find("writer.aplicar_migraciones(")
        abrir = texto.find("writer.open_session(")
        self.assertNotEqual(migrar, -1, "run.py no aplica las migraciones")
        self.assertNotEqual(abrir, -1, "run.py no abre la sesion")
        self.assertLess(migrar, abrir,
                        "la sesion se abre antes de migrar: la primera corrida "
                        "despues de cada migracion nueva se pierde")

    def test_build_writer_no_abre_la_sesion_solo(self):
        """Si la abriera adentro, el orden volveria a depender de donde se
        llame a build_writer, que es justo lo que se acaba de arreglar."""
        texto = self._run_py()
        i = texto.find("def build_writer(")
        j = texto.find("\ndef ", i + 10)
        self.assertNotIn("open_session", texto[i:j])
