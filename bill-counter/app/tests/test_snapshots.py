"""
Tests del snapshot por billete.

Lo que se prueba, y por que: el snapshot es una AYUDA, no el conteo. Todo lo de
aca esta escrito para verificar una sola idea -- que una foto que falla nunca
puede llevarse puesto un billete -- mas la parte que si tiene que andar bien:
quedarse con el mejor frame y no dejar memoria colgada.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

from snapshots import Snapshots                              # noqa: E402
def carpeta_imposible():
    """Una carpeta que NO se puede crear, sea quien sea el usuario.

    Antes esto era la ruta "/no/se/puede/escribir/aca", que como root se crea
    sin drama: el test pasaba o fallaba segun con que usuario se corriera, que
    es lo peor que puede hacer un test. Colgar la carpeta ADENTRO de un archivo
    comun falla siempre, con NotADirectoryError (que es un OSError), y no
    depende de los permisos de nadie."""
    fd, archivo = tempfile.mkstemp()
    os.close(fd)
    return os.path.join(archivo, "no-puede-existir")


class FakeFrame:
    def __init__(self, alto=540, ancho=960, marca=0):
        self.shape = (alto, ancho, 3)
        self.marca = marca

    def __getitem__(self, _k):
        return self


class FakeCv2:
    IMWRITE_JPEG_QUALITY = 1

    def __init__(self, falla=False):
        self.falla = falla
        self.encodes = 0

    def imencode(self, _ext, sub, _params):
        self.encodes += 1
        if self.falla:
            raise RuntimeError("opencv de mal humor")
        # bytes distintos por frame, para poder distinguir cual quedo
        return True, bytearray(b"JPEG" + bytes([sub.marca % 256]) * 40)


class TestElegirElMejor(unittest.TestCase):

    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.carpeta, ignore_errors=True))
        self.cv2 = FakeCv2()
        self.snap = Snapshots(self.carpeta, cv2=self.cv2)

    def test_se_queda_con_el_frame_de_mayor_confianza(self):
        """El de mayor confianza es el que mas se parece a un billete bien
        visible y sin una mano encima."""
        self.snap.ofrecer(1, FakeFrame(marca=1), [10, 10, 200, 100], 0.50)
        self.snap.ofrecer(1, FakeFrame(marca=2), [10, 10, 200, 100], 0.90)
        self.snap.ofrecer(1, FakeFrame(marca=3), [10, 10, 200, 100], 0.60)
        clave, _sha, _n = self.snap.guardar(1, "abc")
        with open(os.path.join(self.carpeta, clave), "rb") as fh:
            self.assertEqual(fh.read()[4], 2)

    def test_no_recodifica_si_el_frame_no_mejora(self):
        """Codificar un JPEG por frame y por billete es caro al pedo."""
        self.snap.ofrecer(1, FakeFrame(marca=1), [10, 10, 200, 100], 0.90)
        for c in (0.10, 0.50, 0.89):
            self.snap.ofrecer(1, FakeFrame(marca=9), [10, 10, 200, 100], c)
        self.assertEqual(self.cv2.encodes, 1)

    def test_sin_confianza_no_se_guarda_nada(self):
        self.snap.ofrecer(1, FakeFrame(), [10, 10, 200, 100], None)
        self.assertIsNone(self.snap.guardar(1, "abc"))

    def test_una_caja_de_dos_pixeles_no_es_una_foto(self):
        self.snap.ofrecer(1, FakeFrame(), [10, 10, 12, 12], 0.9)
        self.assertIsNone(self.snap.guardar(1, "abc"))


class TestEscritura(unittest.TestCase):

    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.carpeta, ignore_errors=True))
        self.snap = Snapshots(self.carpeta, cv2=FakeCv2())

    def test_la_clave_lleva_la_fecha_adelante(self):
        """Mil billetes por dia en un solo directorio plano se vuelve imposible
        de abrir en unos meses."""
        self.snap.ofrecer(1, FakeFrame(), [10, 10, 200, 100], 0.9)
        clave, _sha, _n = self.snap.guardar(1, "abc-123")
        dia, nombre = clave.split("/")
        self.assertRegex(dia, r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(nombre, "abc-123.jpg")

    def test_devuelve_sha256_y_tamano(self):
        import hashlib
        self.snap.ofrecer(1, FakeFrame(), [10, 10, 200, 100], 0.9)
        clave, sha, n = self.snap.guardar(1, "abc")
        with open(os.path.join(self.carpeta, clave), "rb") as fh:
            datos = fh.read()
        self.assertEqual(sha, hashlib.sha256(datos).digest())
        self.assertEqual(n, len(datos))

    def test_el_sha_son_32_bytes_crudos_y_no_hex(self):
        """La columna es BINARY(32). Con el hex (64 caracteres) MySQL rechaza la
        fila entera con 'Data too long', y como la foto es best-effort el error
        se traga: el billete queda sin foto y nadie se entera."""
        self.snap.ofrecer(1, FakeFrame(), [10, 10, 200, 100], 0.9)
        _clave, sha, _n = self.snap.guardar(1, "abc")
        self.assertIsInstance(sha, bytes)
        self.assertEqual(len(sha), 32)

    def test_no_deja_el_temporal(self):
        """Escritura atomica: nadie lee un JPEG a medio escribir."""
        self.snap.ofrecer(1, FakeFrame(), [10, 10, 200, 100], 0.9)
        clave, _s, _n = self.snap.guardar(1, "abc")
        self.assertFalse(os.path.exists(os.path.join(self.carpeta, clave + ".tmp")))

    def test_guardar_dos_veces_el_mismo_track_no_duplica(self):
        self.snap.ofrecer(1, FakeFrame(), [10, 10, 200, 100], 0.9)
        self.assertIsNotNone(self.snap.guardar(1, "abc"))
        self.assertIsNone(self.snap.guardar(1, "abc"))


class TestNuncaVoltearElConteo(unittest.TestCase):
    """LA regla del modulo: la fila del conteo es lo que no se puede perder."""

    def test_sin_carpeta_esta_apagado_y_no_rompe(self):
        snap = Snapshots("", cv2=FakeCv2())
        self.assertFalse(snap.enabled)
        snap.ofrecer(1, FakeFrame(), [10, 10, 200, 100], 0.9)
        self.assertIsNone(snap.guardar(1, "abc"))

    def test_sin_cv2_esta_apagado_y_no_rompe(self):
        snap = Snapshots("/tmp/loquesea", cv2=None)
        self.assertFalse(snap.enabled)
        snap.ofrecer(1, FakeFrame(), [10, 10, 200, 100], 0.9)
        self.assertIsNone(snap.guardar(1, "abc"))

    def test_si_opencv_falla_al_codificar_no_levanta(self):
        snap = Snapshots(tempfile.mkdtemp(), cv2=FakeCv2(falla=True))
        snap.ofrecer(1, FakeFrame(), [10, 10, 200, 100], 0.9)
        self.assertIsNone(snap.guardar(1, "abc"))

    def test_si_el_disco_falla_al_escribir_no_levanta(self):
        snap = Snapshots(carpeta_imposible(), cv2=FakeCv2())
        snap.ofrecer(1, FakeFrame(), [10, 10, 200, 100], 0.9)
        self.assertIsNone(snap.guardar(1, "abc"))
        self.assertEqual(snap.fallados, 1)


class TestMemoria(unittest.TestCase):
    """Un recorte por track abierto, y ni uno mas."""

    def setUp(self):
        self.snap = Snapshots(tempfile.mkdtemp(), cv2=FakeCv2())
        self.addCleanup(lambda: shutil.rmtree(self.snap.carpeta, ignore_errors=True))

    def _ofrecer(self, *ids):
        for i in ids:
            self.snap.ofrecer(i, FakeFrame(), [10, 10, 200, 100], 0.9)

    def test_guardar_suelta_el_recorte(self):
        self._ofrecer(1)
        self.snap.guardar(1, "abc")
        self.assertEqual(self.snap.en_memoria, 0)

    def test_olvidar_suelta_el_recorte(self):
        """Cada fragmento descartado dejaria su recorte colgado para siempre."""
        self._ofrecer(1)
        self.snap.olvidar(1)
        self.assertEqual(self.snap.en_memoria, 0)

    def test_el_barrido_suelta_los_que_ya_no_estan(self):
        """Red de seguridad: el agregador cierra tracks por su cuenta y no
        siempre avisa."""
        self._ofrecer(1, 2, 3, 4)
        self.snap.olvidar_todo_menos([2, 4])
        self.assertEqual(self.snap.en_memoria, 2)
        self.snap.olvidar_todo_menos([])
        self.assertEqual(self.snap.en_memoria, 0)

    def test_olvidar_algo_que_no_esta_no_rompe(self):
        self.snap.olvidar(999)


if __name__ == "__main__":
    unittest.main()


def leer_run_py():
    ruta = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "run.py")
    with open(ruta, encoding="utf-8") as fh:
        return fh.read()


class TestLaFotoSeGuardaConLaCLAVEDelBillete(unittest.TestCase):
    """En modo gesto el billete NO se llama como el track de YOLO: se llama
    como el gesto (1, 2, 3...). run.py ofrecia la foto por track y al cerrar la
    buscaba por gesto, asi que casi ningun billete tenia foto -- y cuando un
    numero de gesto coincidia por casualidad con un id de track, salia la foto
    de OTRO billete, que es peor que no tener ninguna.

    Ademas la red de seguridad (`olvidar_todo_menos(tracks_abiertos)`) barria
    cada 120 frames todo lo guardado por track, porque ninguna de esas claves
    estaba en la lista de billetes abiertos.

    Se lee el arbol y no el texto: las dos claves son variables y la diferencia
    entre las dos es justamente cual se usa."""

    def _arbol(self):
        import ast
        return ast.parse(leer_run_py())

    def test_en_modo_gesto_se_ofrece_con_la_clave_de_los_billetes_abiertos(self):
        import ast
        for nodo in ast.walk(self._arbol()):
            if not (isinstance(nodo, ast.For)
                    and isinstance(nodo.target, ast.Name)
                    and isinstance(nodo.iter, ast.Attribute)
                    and nodo.iter.attr == "tracks_abiertos"):
                continue
            for hijo in ast.walk(nodo):
                if (isinstance(hijo, ast.Call)
                        and isinstance(hijo.func, ast.Attribute)
                        and hijo.func.attr == "ofrecer"
                        and getattr(hijo.func.value, "id", None) == "snapshots"
                        and hijo.args
                        and getattr(hijo.args[0], "id", None) == nodo.target.id):
                    return
        self.fail("la foto del modo gesto no se ofrece con la clave del "
                  "billete: al cerrar no la va a encontrar")

    def test_la_foto_por_track_NO_corre_en_modo_gesto(self):
        import ast
        for nodo in ast.walk(self._arbol()):
            if not isinstance(nodo, ast.If):
                continue
            prueba = nodo.test
            if not (isinstance(prueba, ast.UnaryOp)
                    and isinstance(prueba.op, ast.Not)
                    and getattr(prueba.operand, "id", None) == "modo_gesto"):
                continue
            for hijo in ast.walk(nodo):
                if (isinstance(hijo, ast.Call)
                        and isinstance(hijo.func, ast.Attribute)
                        and hijo.func.attr == "ofrecer"
                        and getattr(hijo.func.value, "id", None) == "snapshots"
                        and hijo.args
                        and getattr(hijo.args[0], "id", None) == "track_id"):
                    return
        self.fail("la foto por track se ofrece tambien en modo gesto: llena la "
                  "memoria con recortes que nadie va a pedir")


class TestLaDistanciaDelHUD(unittest.TestCase):
    """Un "nan" o un "inf" en pantalla hacen dudar del sistema entero por algo
    que solo quiere decir "todavia no hay dos manos"."""

    def _distancia(self):
        sys.path.insert(0, os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        from run import _distancia
        return _distancia

    def test_sin_manos_va_un_guion(self):
        d = self._distancia()
        self.assertEqual(d(None), "-")
        self.assertEqual(d(float("inf")), "-")
        self.assertEqual(d(float("nan")), "-")

    def test_con_manos_van_dos_decimales(self):
        self.assertEqual(self._distancia()(0.4237), "0.42")
