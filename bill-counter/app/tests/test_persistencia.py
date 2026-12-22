"""
Prueba de integracion del camino completo: billete -> fila -> foto.

Por que existe habiendo tests de `bills`, de `snapshots` y de `db_writer` por
separado: los tres pueden andar perfecto y el camino completo estar mal armado.
Los errores que busca este test son los caros y los que ningun test de unidad ve:

  - que se escriba una foto sin fila a la que colgarla,
  - que un billete NO se cuente porque su foto fallo,
  - que la zona o el voto se pierdan entre el agregador y la base.

`run.py` no se puede importar entero (necesita ultralytics), asi que se saca de
ahi la funcion `persist` tal cual esta escrita y se la corre contra dobles. Si
alguien la cambia, este test corre la version nueva.
"""
import os
import shutil
import sys
import tempfile
import unittest

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(APP, "src"))

from snapshots import Snapshots                              # noqa: E402
def carpeta_imposible():
    """Una carpeta que no se puede crear con ningun usuario: va colgada adentro
    de un archivo comun, asi que falla con NotADirectoryError. Ver la version
    con la explicacion larga en test_snapshots.py."""
    fd, archivo = tempfile.mkstemp()
    os.close(fd)
    return os.path.join(archivo, "no-puede-existir")


def _persist():
    """La funcion persist() de run.py, sin importar run.py entero."""
    with open(os.path.join(APP, "run.py"), encoding="utf-8") as fh:
        fuente = fh.read()
    ini = fuente.index("def persist(")
    fin = fuente.index("\ndef ", ini + 10)
    ns = {}
    exec(fuente[ini:fin], ns)                                # noqa: S102
    return ns["persist"]


persist = _persist()


class FakeFrame:
    def __init__(self):
        self.shape = (540, 960, 3)

    def __getitem__(self, _k):
        return self


class FakeCv2:
    IMWRITE_JPEG_QUALITY = 1

    def imencode(self, _ext, _sub, _params):
        return True, bytearray(b"JPEG" + b"x" * 60)


class FakeWriter:
    def __init__(self, devuelve_id=True):
        self.devuelve_id = devuelve_id
        self.bills, self.images, self.reads = [], [], []

    def insert_bill(self, **kw):
        self.bills.append(kw)
        return len(self.bills) if self.devuelve_id else None

    def insert_bill_image(self, bill_id, key, sha256=None, nbytes=None):
        self.images.append((bill_id, key, sha256, nbytes))

    def insert_bill_reads(self, bill_id, reads):
        self.reads.append((bill_id, reads))


def billete(**kw):
    b = dict(track_ref=1, denom_code="1000", denom_conf=0.9, denom_voto=1.0,
             serial_text=None, serial_conf=None, status_code="unreadable",
             frames_read=20, video_frame=1, video_time_sec=0.1,
             pos_x=0.5, pos_y=0.5, zona="bandeja", reads=[])
    b.update(kw)
    return b


class TestCaminoCompleto(unittest.TestCase):

    def _snap(self, carpeta=None):
        carpeta = carpeta if carpeta is not None else tempfile.mkdtemp()
        if carpeta and os.path.isdir(carpeta):
            self.addCleanup(lambda: shutil.rmtree(carpeta, ignore_errors=True))
        s = Snapshots(carpeta, cv2=FakeCv2())
        s.ofrecer(1, FakeFrame(), [10, 10, 200, 100], 0.9)
        return s

    def test_camino_feliz(self):
        snap = self._snap()
        w = FakeWriter()
        persist(w, billete(), snap)
        self.assertEqual(len(w.bills), 1)
        self.assertEqual(len(w.images), 1)
        self.assertTrue(os.path.exists(os.path.join(snap.carpeta, w.images[0][1])))
        self.assertEqual(snap.en_memoria, 0)

    def test_la_foto_se_llama_como_el_id_del_billete(self):
        """Asi la foto y su fila se encuentran sin ninguna tabla de por medio."""
        snap = self._snap()
        w = FakeWriter()
        persist(w, billete(), snap)
        self.assertTrue(w.images[0][1].endswith("/1.jpg"), w.images[0][1])
        self.assertEqual(w.images[0][0], 1)

    def test_la_zona_y_el_voto_llegan_a_la_base(self):
        """Lo que se pierde entre capas se pierde en silencio."""
        snap = self._snap()
        w = FakeWriter()
        persist(w, billete(zona="caja_1", denom_voto=0.55), snap)
        self.assertEqual(w.bills[0]["zona"], "caja_1")
        self.assertEqual(w.bills[0]["denom_voto"], 0.55)

    def test_si_la_base_esta_caida_no_queda_una_foto_huerfana(self):
        snap = self._snap()
        w = FakeWriter(devuelve_id=False)      # el billete se bufferea
        persist(w, billete(), snap)
        self.assertEqual(w.images, [])
        self.assertEqual(snap.en_memoria, 0)

    def test_si_la_foto_falla_el_billete_SE_CUENTA_IGUAL(self):
        """LA regla: la fila del conteo es lo que no se puede perder."""
        snap = Snapshots(carpeta_imposible(), cv2=FakeCv2())
        snap.ofrecer(1, FakeFrame(), [10, 10, 200, 100], 0.9)
        w = FakeWriter()
        persist(w, billete(), snap)
        self.assertEqual(len(w.bills), 1)
        self.assertEqual(w.images, [])

    def test_con_los_snapshots_apagados_se_cuenta_igual(self):
        snap = Snapshots("", cv2=FakeCv2())
        w = FakeWriter()
        persist(w, billete(), snap)
        self.assertEqual(len(w.bills), 1)
        self.assertEqual(w.images, [])

    def test_sin_base_no_rompe_y_suelta_la_memoria(self):
        """DB_ENABLED=0: el detector tiene que seguir andando igual."""
        snap = self._snap()
        persist(None, billete(), snap)
        self.assertEqual(snap.en_memoria, 0)

    def test_las_lecturas_de_serial_se_guardan(self):
        snap = self._snap()
        w = FakeWriter()
        persist(w, billete(reads=[("ABC123", 0.9)]), snap)
        self.assertEqual(len(w.reads), 1)
        self.assertEqual(w.reads[0][0], 1)


if __name__ == "__main__":
    unittest.main()


class TestPersistDevuelveElId(unittest.TestCase):
    """El id es lo que arma el RANGO de la corrida en el log.

    Sin el rango, una tabla con billetes de cinco corridas mezcladas obliga a
    borrarla antes de cada prueba para saber que es que."""

    def test_devuelve_el_id_del_billete(self):
        w = FakeWriter()
        self.assertEqual(persist(w, billete(), None), 1)
        self.assertEqual(persist(w, billete(), None), 2)

    def test_sin_base_devuelve_None(self):
        self.assertIsNone(persist(None, billete(), None))

    def test_si_el_billete_se_bufferea_devuelve_None(self):
        self.assertIsNone(persist(FakeWriter(devuelve_id=False), billete(), None))
