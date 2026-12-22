"""
La cadena entera de la zona: el Studio la dibuja, el detector la cuenta.

Es el unico test que cruza los dos lados del proyecto, y existe porque el
formato de zones.json es un CONTRATO entre dos programas que no se importan
entre si. Cada uno probado por separado puede estar perfecto y la zona no
contar nada: alcanza con que uno escriba [x1,y1,x2,y2] y el otro espere cuatro
puntos.
"""
import os
import shutil
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(RAIZ, "billcount-studio"))

import studio_lib as sl                                          # noqa: E402
from src import zones                                            # noqa: E402
from src.zona import ContadorPorZona                             # noqa: E402


def obs(cx, cy, clase="500", track=1):
    return (track, clase, 0.9, None, (cx, cy), (0.10, 0.05), None)


class TestLoQueDibujaElStudioEsLoQueLeeElDetector(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "zones.json")
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _config(self, caja):
        sl.zona_guardar(self.path, caja)
        cfg = zones.ZoneConfig(self.path, check_every=1)
        cfg.tick()
        return cfg

    def test_el_detector_ve_la_zona_que_guardo_el_Studio(self):
        cfg = self._config([0.30, 0.20, 0.80, 0.70])
        self.assertTrue(cfg.hay_zonas)
        self.assertTrue(cfg.cuenta(0.50, 0.50))
        self.assertFalse(cfg.cuenta(0.10, 0.50))
        self.assertFalse(cfg.cuenta(0.50, 0.90))

    def test_los_bordes_caen_adentro(self):
        """Una zona que excluye su propio borde es una zona mas chica de la que
        se dibujo, y la diferencia no se ve."""
        cfg = self._config([0.30, 0.20, 0.80, 0.70])
        self.assertTrue(cfg.cuenta(0.31, 0.21))
        self.assertTrue(cfg.cuenta(0.79, 0.69))

    def test_sin_zona_el_detector_no_cree_que_hay_una(self):
        cfg = self._config(None)
        self.assertFalse(cfg.hay_zonas)

    def test_la_zona_se_relee_sola_cuando_cambia_el_archivo(self):
        """Es lo que permite dibujarla con el detector andando: sin esto habria
        que reiniciar, y reiniciar con un video como fuente vuelve a empezar la
        corrida."""
        cfg = self._config([0.05, 0.05, 0.15, 0.15])
        self.assertFalse(cfg.cuenta(0.50, 0.50))
        sl.zona_guardar(self.path, [0.30, 0.20, 0.80, 0.70])
        os.utime(self.path, (0, 0))          # mtime distinto, sin esperar un segundo
        cfg.tick()
        self.assertTrue(cfg.cuenta(0.50, 0.50))

    def test_un_billete_que_ENTRA_a_la_zona_dibujada_se_cuenta(self):
        """La cadena entera, de punta a punta."""
        cfg = self._config([0.30, 0.20, 0.80, 0.70])
        contados = []
        c = ContadorPorZona(cfg, on_close=contados.append)
        for n, x in enumerate([0.05, 0.12, 0.19, 0.26, 0.33, 0.40, 0.47]):
            c.update([obs(x, 0.45)], frame_no=n, t_sec=n / 30.0)
        c.flush()
        self.assertEqual(c.entradas, 1)
        self.assertEqual(len(contados), 1)
        self.assertEqual(contados[0]["denom_code"], "500")

    def test_y_uno_que_pasa_de_largo_por_afuera_no(self):
        cfg = self._config([0.30, 0.20, 0.80, 0.70])
        c = ContadorPorZona(cfg)
        for n, x in enumerate([0.05, 0.12, 0.19, 0.26, 0.33, 0.40]):
            c.update([obs(x, 0.90)], frame_no=n)
        c.flush()
        self.assertEqual(c.entradas, 0)
