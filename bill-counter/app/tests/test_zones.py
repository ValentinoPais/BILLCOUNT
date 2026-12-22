"""
Tests de la geometria de conteo.

Lo que se prueba es lo que decide si un billete entra al total o no: que el
poligono filtre bien, que el formato viejo se siga leyendo, que un archivo roto
no voltee el detector, y que un billete no pueda cambiar de zona entre frames.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.zones import (Zona, ZoneConfig, load, save, desde_dict,  # noqa: E402
                       VERSION)
from src.geometry import (punto_en_poligono, rectangulo_a_poligono,  # noqa: E402
                          poligono_a_px)

CUADRADO = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
# Una L: el caso que un rectangulo no puede describir.
ELE = [[0.0, 0.0], [1.0, 0.0], [1.0, 0.4], [0.4, 0.4], [0.4, 1.0], [0.0, 1.0]]


class TestPuntoEnPoligono(unittest.TestCase):

    def test_adentro_y_afuera(self):
        self.assertTrue(punto_en_poligono(0.5, 0.5, CUADRADO))
        self.assertFalse(punto_en_poligono(1.5, 0.5, CUADRADO))
        self.assertFalse(punto_en_poligono(0.5, -0.1, CUADRADO))

    def test_el_borde_cuenta_como_adentro(self):
        """Un billete apoyado justo sobre la linea se cuenta: no contarlo sería
        perder plata por medio píxel."""
        self.assertTrue(punto_en_poligono(0.0, 0.5, CUADRADO))
        self.assertTrue(punto_en_poligono(0.5, 1.0, CUADRADO))
        self.assertTrue(punto_en_poligono(1.0, 1.0, CUADRADO))   # vértice

    def test_concavo(self):
        """LA razón de usar polígono: una bandeja con una esquina ocupada."""
        self.assertTrue(punto_en_poligono(0.2, 0.8, ELE))    # en el brazo
        self.assertFalse(punto_en_poligono(0.8, 0.8, ELE))   # en el hueco
        self.assertTrue(punto_en_poligono(0.8, 0.2, ELE))    # en la base

    def test_menos_de_tres_puntos_no_es_poligono(self):
        self.assertFalse(punto_en_poligono(0.5, 0.5, [[0, 0], [1, 1]]))
        self.assertFalse(punto_en_poligono(0.5, 0.5, []))

    def test_no_importa_el_sentido_del_dibujo(self):
        """Se puede dibujar en sentido horario o antihorario."""
        al_reves = list(reversed(CUADRADO))
        self.assertTrue(punto_en_poligono(0.5, 0.5, al_reves))
        self.assertFalse(punto_en_poligono(1.5, 0.5, al_reves))


class TestRectanguloEsUnPoligono(unittest.TestCase):

    def test_cuatro_vertices_en_orden(self):
        self.assertEqual(rectangulo_a_poligono([0.2, 0.3, 0.8, 0.9]),
                         [[0.2, 0.3], [0.8, 0.3], [0.8, 0.9], [0.2, 0.9]])

    def test_dibujado_al_reves_se_endereza(self):
        """Arrastrar de abajo a la derecha hacia arriba a la izquierda."""
        self.assertEqual(rectangulo_a_poligono([0.8, 0.9, 0.2, 0.3]),
                         rectangulo_a_poligono([0.2, 0.3, 0.8, 0.9]))

    def test_basura_no_rompe(self):
        self.assertEqual(rectangulo_a_poligono(None), [])
        self.assertEqual(rectangulo_a_poligono([1, 2, 3]), [])


class TestIndependienteDeLaResolucion(unittest.TestCase):
    """Por esto se guarda normalizado: cambiar de cámara no rompe nada."""

    def test_la_misma_zona_en_dos_resoluciones(self):
        z = Zona(puntos=[[0.25, 0.5], [0.75, 0.5], [0.75, 1.0], [0.25, 1.0]])
        self.assertEqual(z.a_px(960, 540), [(240, 270), (720, 270),
                                            (720, 540), (240, 540)])
        self.assertEqual(z.a_px(3840, 2160), [(960, 1080), (2880, 1080),
                                              (2880, 2160), (960, 2160)])

    def test_el_filtro_no_depende_de_los_pixeles(self):
        z = Zona(puntos=CUADRADO)
        self.assertTrue(z.contiene(0.5, 0.5))
        self.assertEqual(poligono_a_px([[0.5, 0.5]], 100, 100), [(50, 50)])


class TestLeerYEscribir(unittest.TestCase):

    def _archivo(self, contenido):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(contenido)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return path

    def test_el_formato_viejo_se_sigue_leyendo(self):
        """Una calibración que ya estaba hecha no se pierde por cambiar el formato."""
        zonas = load(self._archivo(json.dumps({"mask_zone": [0.2, 0.3, 0.8, 0.9]})))
        self.assertEqual(len(zonas), 1)
        self.assertEqual(zonas[0].rectangulo(), [0.2, 0.3, 0.8, 0.9])
        self.assertTrue(zonas[0].contiene(0.5, 0.5))

    def test_el_formato_nuevo_con_varias_zonas(self):
        zonas = load(self._archivo(json.dumps({"version": 2, "zonas": [
            {"nombre": "izquierda", "puntos": [[0, 0], [0.4, 0], [0.4, 1], [0, 1]]},
            {"nombre": "derecha", "puntos": [[0.6, 0], [1, 0], [1, 1], [0.6, 1]]},
        ]})))
        self.assertEqual([z.nombre for z in zonas], ["izquierda", "derecha"])

    def test_archivo_que_no_existe_cuenta_todo(self):
        self.assertEqual(load("/no/existe/zones.json"), [])

    def test_json_roto_no_voltea_el_detector(self):
        self.assertEqual(load(self._archivo("{ roto")), [])

    def test_json_que_no_es_objeto(self):
        self.assertEqual(load(self._archivo("[1, 2, 3]")), [])

    def test_una_zona_mal_escrita_se_ignora_y_las_otras_siguen(self):
        """Media calibración es mejor que ninguna, y el log dice cuál se cayó."""
        zonas = desde_dict({"zonas": [
            {"nombre": "buena", "puntos": [[0, 0], [1, 0], [1, 1]]},
            {"nombre": "mala", "puntos": [[0, 0]]},
            {"nombre": "peor", "puntos": "esto no es una lista"},
        ]})
        self.assertEqual([z.nombre for z in zonas], ["buena"])

    def test_guardar_y_leer_da_lo_mismo(self):
        carpeta = tempfile.mkdtemp()
        path = os.path.join(carpeta, "zones.json")
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        zonas = [Zona("a", CUADRADO), Zona("b", ELE, cuenta=False)]
        save(path, zonas)
        leidas = load(path)
        self.assertEqual([z.a_dict() for z in leidas], [z.a_dict() for z in zonas])

    def test_guardar_no_deja_temporal(self):
        """La escritura es atómica: el detector nunca ve JSON a medio escribir."""
        carpeta = tempfile.mkdtemp()
        path = os.path.join(carpeta, "zones.json")
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        save(path, [Zona("a", CUADRADO)])
        self.assertFalse(os.path.exists(path + ".tmp"))

    def test_guardar_descarta_las_invalidas(self):
        carpeta = tempfile.mkdtemp()
        path = os.path.join(carpeta, "zones.json")
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        data = save(path, [Zona("a", CUADRADO), Zona("rota", [[0, 0]])])
        self.assertEqual(len(data["zonas"]), 1)
        self.assertEqual(data["version"], VERSION)


class TestZoneConfig(unittest.TestCase):

    def _config(self, data, check_every=1):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return ZoneConfig(path, check_every=check_every), path

    def test_sin_zonas_cuenta_todo(self):
        cfg, _ = self._config({})
        self.assertFalse(cfg.hay_zonas)
        self.assertTrue(cfg.cuenta(0.01, 0.99))

    def test_filtra_lo_de_afuera(self):
        """LA razón de existir de la zona: el fajo de al lado no se cuenta."""
        cfg, _ = self._config({"zonas": [
            {"nombre": "bandeja", "puntos": [[0.2, 0.2], [0.8, 0.2],
                                             [0.8, 0.8], [0.2, 0.8]]}]})
        self.assertTrue(cfg.cuenta(0.5, 0.5))
        self.assertFalse(cfg.cuenta(0.05, 0.5))

    def test_dice_en_que_zona_cayo(self):
        cfg, _ = self._config({"zonas": [
            {"nombre": "izq", "puntos": [[0, 0], [0.4, 0], [0.4, 1], [0, 1]]},
            {"nombre": "der", "puntos": [[0.6, 0], [1, 0], [1, 1], [0.6, 1]]}]})
        self.assertEqual(cfg.zona_de(0.2, 0.5).nombre, "izq")
        self.assertEqual(cfg.zona_de(0.8, 0.5).nombre, "der")
        self.assertIsNone(cfg.zona_de(0.5, 0.5))

    def test_con_zonas_superpuestas_gana_siempre_la_misma(self):
        """Estable importa más que correcta: un billete no puede cambiar de
        zona entre un frame y el siguiente."""
        cfg, _ = self._config({"zonas": [
            {"nombre": "primera", "puntos": [[0, 0], [1, 0], [1, 1], [0, 1]]},
            {"nombre": "segunda", "puntos": [[0, 0], [1, 0], [1, 1], [0, 1]]}]})
        for _ in range(20):
            self.assertEqual(cfg.zona_de(0.5, 0.5).nombre, "primera")

    def test_una_zona_apagada_no_cuenta_ni_filtra(self):
        cfg, _ = self._config({"zonas": [
            {"nombre": "apagada", "cuenta": False,
             "puntos": [[0, 0], [1, 0], [1, 1], [0, 1]]}]})
        self.assertFalse(cfg.hay_zonas)
        self.assertTrue(cfg.cuenta(0.5, 0.5))      # sin zonas activas, todo cuenta
        self.assertIsNone(cfg.zona_de(0.5, 0.5))

    def test_recarga_cuando_cambia_el_archivo(self):
        """Recalibrar con el detector andando: sin esto habría que reiniciarlo."""
        cfg, path = self._config({"zonas": [
            {"nombre": "chica", "puntos": [[0.4, 0.4], [0.6, 0.4],
                                           [0.6, 0.6], [0.4, 0.6]]}]})
        self.assertFalse(cfg.cuenta(0.1, 0.1))
        save(path, [Zona("grande", CUADRADO)])
        os.utime(path, (0, 0))                      # forzar un mtime distinto
        self.assertTrue(cfg.tick())
        self.assertTrue(cfg.cuenta(0.1, 0.1))
        self.assertEqual(cfg.zonas[0].nombre, "grande")

    def test_no_relee_si_no_cambio(self):
        """Chequear el mtime es barato; parsear no. No se relee de gusto."""
        cfg, _ = self._config({"zonas": [{"nombre": "a", "puntos": CUADRADO}]})
        self.assertFalse(cfg.tick())
        self.assertFalse(cfg.tick())

    def test_poligonos_para_dibujar(self):
        cfg, _ = self._config({"zonas": [{"nombre": "a", "puntos": CUADRADO}]})
        zona, puntos = cfg.poligonos_px(100, 50)[0]
        self.assertEqual(zona.nombre, "a")
        self.assertEqual(puntos, [(0, 0), (100, 0), (100, 50), (0, 50)])


if __name__ == "__main__":
    unittest.main()


class TestLaLineaViveConLasZonas(unittest.TestCase):
    """La linea va en el MISMO archivo que las zonas: es la misma calibracion
    -- donde mira el sistema. Dos archivos serian dos cosas que se
    desincronizan sin ganar nada."""

    def _path(self):
        carpeta = tempfile.mkdtemp()
        path = os.path.join(carpeta, "zones.json")
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return path

    def test_se_guarda_y_se_lee_junto_con_las_zonas(self):
        from src.linea_cfg import Linea
        from src.zones import load_linea
        path = self._path()
        linea = Linea(a=(0.5, 0.1), b=(0.5, 0.9), sentido=-1)
        save(path, [Zona("a", CUADRADO)], linea)
        self.assertEqual(load_linea(path).a_dict(), linea.a_dict())
        self.assertEqual(len(load(path)), 1)

    def test_un_archivo_sin_linea_da_una_linea_sin_dibujar(self):
        from src.zones import load_linea
        path = self._path()
        save(path, [Zona("a", CUADRADO)])
        self.assertFalse(load_linea(path).activa)

    def test_un_archivo_roto_no_rompe_nada(self):
        from src.zones import load_linea
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("{ roto")
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        self.assertFalse(load_linea(path).activa)

    def test_el_detector_la_relee_cuando_cambia(self):
        """Recalibrar sin reiniciar, igual que las zonas."""
        from src.linea_cfg import Linea
        path = self._path()
        save(path, [], Linea())
        cfg = ZoneConfig(path, check_every=1)
        self.assertFalse(cfg.linea.activa)
        save(path, [], Linea(a=(0.5, 0.1), b=(0.5, 0.9)))
        os.utime(path, (0, 0))
        self.assertTrue(cfg.tick())
        self.assertTrue(cfg.linea.activa)
