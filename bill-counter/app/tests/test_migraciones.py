"""
Tests de las migraciones que se aplican al arrancar.

Por que existen: el paso manual "corre la migracion" se olvido dos veces, y
olvidarlo no rompe nada visible -- los billetes se cuentan igual y lo unico que
se apaga es una pantalla, en silencio. Que las corra el detector solo sirve si
correrlas de verdad funciona, incluida la parte aburrida: partir el .sql bien y
consumir las filas de los SELECT de control.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

from migraciones import aplicar, archivos, sentencias          # noqa: E402


class CursorFalso:
    def __init__(self, explota_en=None):
        self.corridas = []
        self.explota_en = explota_en
        self.sin_leer = False

    def execute(self, sql):
        if self.sin_leer:
            raise AssertionError("no se consumieron las filas de la anterior")
        if self.explota_en and self.explota_en in sql:
            raise RuntimeError("boom")
        self.corridas.append(sql)
        self.sin_leer = sql.strip().upper().startswith("SELECT")

    def fetchall(self):
        self.sin_leer = False
        return []


class TestPartirElSql(unittest.TestCase):

    def test_una_sentencia_por_punto_y_coma(self):
        self.assertEqual(sentencias("SELECT 1; SELECT 2;"),
                         ["SELECT 1", "SELECT 2"])

    def test_los_comentarios_de_linea_entera_se_van(self):
        self.assertEqual(sentencias("-- nota\nSELECT 1;"), ["SELECT 1"])

    def test_un_comentario_al_final_de_la_linea_tambien(self):
        self.assertEqual(sentencias("SELECT 1; -- por que\n"), ["SELECT 1"])

    def test_una_linea_con_comillas_se_deja_intacta(self):
        """Cortar por `--` adentro de un texto seria romper la sentencia. Ante
        la duda, no se toca."""
        sql = """SET @sql := IF(@hay = 0, 'ALTER TABLE x ADD y INT', 'SELECT "ya" AS n');"""
        self.assertEqual(len(sentencias(sql)), 1)
        self.assertIn('SELECT "ya"', sentencias(sql)[0])

    def test_las_lineas_vacias_no_son_sentencias(self):
        self.assertEqual(sentencias("\n\n;;\nSELECT 1;\n\n"), ["SELECT 1"])


class TestLasMigracionesDeVerdad(unittest.TestCase):
    """Contra los .sql que estan en el repo: si alguna se escribe de una forma
    que este partidor no entiende, se ve aca y no en la base."""

    def _carpeta(self):
        return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))))), "db", "migrations")

    def test_hay_migraciones_y_todas_dan_sentencias(self):
        rutas = archivos(self._carpeta())
        self.assertTrue(rutas, "no encontre db/migrations")
        for ruta in rutas:
            with open(ruta, encoding="utf-8") as fh:
                trozos = sentencias(fh.read())
            self.assertTrue(trozos, "%s no dio ninguna sentencia" % ruta)
            for s in trozos:
                self.assertNotIn(";", s)

    def test_se_aplican_en_orden_de_nombre(self):
        """El nombre empieza con la fecha justamente para que el orden
        alfabetico sea el orden cronologico."""
        nombres = [os.path.basename(r) for r in archivos(self._carpeta())]
        self.assertEqual(nombres, sorted(nombres))

    def test_corren_enteras_contra_un_cursor_falso(self):
        cur = CursorFalso()
        ok, fallados = aplicar(cur, self._carpeta())
        self.assertEqual(fallados, [])
        self.assertEqual(ok, len(archivos(self._carpeta())))
        self.assertGreater(len(cur.corridas), 20)


class TestNuncaVoltearLaCorrida(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _escribir(self, nombre, sql):
        with open(os.path.join(self.tmp, nombre), "w", encoding="utf-8") as fh:
            fh.write(sql)

    def test_una_que_falla_no_frena_a_las_demas(self):
        self._escribir("01_bien.sql", "SELECT 1;")
        self._escribir("02_mal.sql", "ALTER TABLE rompeme;")
        self._escribir("03_bien.sql", "SELECT 3;")
        ok, fallados = aplicar(CursorFalso(explota_en="rompeme"), self.tmp)
        self.assertEqual(ok, 2)
        self.assertEqual(fallados, ["02_mal.sql"])

    def test_una_carpeta_que_no_existe_no_es_un_error(self):
        self.assertEqual(aplicar(CursorFalso(), "/no/existe"), (0, []))

    def test_se_consumen_las_filas_de_los_select(self):
        """Sin fetchall(), la consulta siguiente falla con "Unread result
        found" y la migracion se cae por un motivo que no tiene nada que ver."""
        self._escribir("01.sql", "SELECT 'control' AS nota;\nSELECT 2;")
        ok, fallados = aplicar(CursorFalso(), self.tmp)
        self.assertEqual((ok, fallados), (1, []))
