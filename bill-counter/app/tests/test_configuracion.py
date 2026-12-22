"""
Tests del archivo de configuracion.

Lo que se prueba, en orden de importancia:

1. Que lo que escribimos SEA TOML de verdad: se compara contra `tomllib` de la
   biblioteca estandar cuando esta disponible. Sin esto, tendriamos un formato
   parecido a TOML que solo abre nuestro propio lector.
2. Que un config VIEJO no se lea mal en silencio.
3. Que no se puedan escribir secretos adentro, porque el archivo esta hecho
   para mandarse.
4. Que la validacion agarre los errores que de verdad rompen el conteo.
"""
import json
import os
import sys
import tempfile
import unittest

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(APP, "src"))

import toml_min                                            # noqa: E402
from configuracion import (Config, Zona, VERSION,           # noqa: E402
                           desde_lo_viejo)

try:
    import tomllib
except ImportError:                                        # Python < 3.11
    tomllib = None


def _con_zona():
    c = Config()
    c.zonas.append(Zona(nombre="bandeja",
                        puntos=[[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]))
    return c


class TestEsTomlDeVerdad(unittest.TestCase):
    """Si esto falla, tenemos un formato propio disfrazado de TOML."""

    @unittest.skipUnless(tomllib, "tomllib esta en Python 3.11+")
    def test_tomllib_lee_lo_mismo_que_nosotros(self):
        texto = _con_zona().a_toml()
        self.assertEqual(toml_min.leer(texto), tomllib.loads(texto))

    @unittest.skipUnless(tomllib, "tomllib esta en Python 3.11+")
    def test_tomllib_lee_lo_que_escribimos_con_acentos_y_comillas(self):
        c = Config()
        c.sistema.nombre = 'Caja "grande" — piso 2\\subsuelo'
        texto = c.a_toml()
        self.assertEqual(tomllib.loads(texto)["sistema"]["nombre"],
                         c.sistema.nombre)

    def test_ida_y_vuelta_no_pierde_nada(self):
        c = _con_zona()
        self.assertEqual(Config.desde_dict(toml_min.leer(c.a_toml())).a_dict(),
                         c.a_dict())

    def test_las_coordenadas_no_pierden_precision(self):
        """Se guardan y se releen muchas veces: redondear un poco cada vez
        correria la zona de a poco hasta que deje de coincidir con la bandeja."""
        p = [[0.13527851458885942, 0.15566037735849056],
             [0.8474801061007957, 0.910377358490566]]
        c = Config()
        c.zonas.append(Zona(nombre="z", puntos=p + [[0.5, 0.5]]))
        for _ in range(5):
            c = Config.desde_dict(toml_min.leer(c.a_toml()))
        self.assertEqual(c.zonas[0].puntos[:2], p)


class TestLectorMinimo(unittest.TestCase):

    def test_comentarios_y_lineas_vacias(self):
        d = toml_min.leer('# arriba\n\nversion = 1  # al costado\n')
        self.assertEqual(d, {"version": 1})

    def test_numeral_adentro_de_un_texto_no_es_comentario(self):
        d = toml_min.leer('[a]\nnombre = "caja #2"\n')
        self.assertEqual(d["a"]["nombre"], "caja #2")

    def test_lista_partida_en_varias_lineas(self):
        d = toml_min.leer('[a]\np = [[0.1, 0.2],\n     [0.3, 0.4]]\n')
        self.assertEqual(d["a"]["p"], [[0.1, 0.2], [0.3, 0.4]])

    def test_un_error_dice_en_que_linea(self):
        with self.assertRaises(toml_min.TomlError) as cm:
            toml_min.leer('version = 1\n[sistema]\nnombre = "sin cerrar\n')
        self.assertIn("linea 3", str(cm.exception))

    def test_lista_sin_cerrar_no_pasa_de_largo(self):
        with self.assertRaises(toml_min.TomlError):
            toml_min.leer('[a]\np = [1, 2\n')


class TestValidacion(unittest.TestCase):

    def test_un_config_recien_hecho_no_tiene_problemas(self):
        self.assertEqual(_con_zona().problemas(), [])

    def test_cerrar_despues_de_60_es_doble_conteo(self):
        c = _con_zona()
        c.conteo.cerrar_despues_de = 60
        self.assertTrue(any("track_buffer" in p for p in c.problemas()))

    def test_una_version_del_futuro_avisa(self):
        c = _con_zona()
        c.version = VERSION + 1
        self.assertTrue(any("version" in p for p in c.problemas()))

    def test_un_poligono_de_dos_puntos_no_es_poligono(self):
        c = Config()
        c.zonas.append(Zona(nombre="z", puntos=[[0.1, 0.1], [0.9, 0.9]]))
        self.assertTrue(any("polígono" in p for p in c.problemas()))

    def test_puntos_en_pixeles_se_detectan(self):
        """El error mas facil de cometer: copiar coordenadas del preview."""
        c = Config()
        c.zonas.append(Zona(nombre="z", puntos=[[120, 80], [900, 80], [900, 500]]))
        self.assertTrue(any("normalizada" in p for p in c.problemas()))

    def test_dos_zonas_con_el_mismo_id(self):
        c = _con_zona()
        c.zonas.append(Zona(nombre="bandeja",
                            puntos=[[0.1, 0.1], [0.2, 0.1], [0.2, 0.2]]))
        self.assertTrue(any("mismo" in p or "dos zonas" in p for p in c.problemas()))

    def test_dos_nombres_distintos_que_dan_el_mismo_id_se_detectan(self):
        """'Caja N° 1' y 'Caja N 1' son el mismo id: sus billetes se mezclarían."""
        c = Config()
        c.zonas = [Zona(nombre="Caja N° 1", puntos=[[0, 0], [1, 0], [1, 1]]),
                   Zona(nombre="Caja N 1", puntos=[[0, 0], [1, 0], [1, 1]])]
        self.assertTrue(any("mezclar" in p for p in c.problemas()))

    def test_zonas_pero_ninguna_cuenta(self):
        c = _con_zona()
        c.zonas[0].cuenta = False
        self.assertTrue(any("ninguna cuenta" in p for p in c.problemas()))

    def test_un_color_que_no_es_bgr(self):
        c = _con_zona()
        c.apariencia.color_contado = [0, 300]
        self.assertTrue(any("color_contado" in p for p in c.problemas()))

    def test_devuelve_TODOS_los_problemas_no_el_primero(self):
        c = _con_zona()
        c.conteo.frames_minimos = 0
        c.modelo.confianza = 5
        c.fuente.tipo = "magia"
        self.assertGreaterEqual(len(c.problemas()), 3)


class TestIdDeZona(unittest.TestCase):
    """El id es la identidad permanente; el nombre es la etiqueta."""

    def test_se_deriva_del_nombre_cuando_no_esta(self):
        """Un config escrito a mano no tiene que inventar ids."""
        self.assertEqual(Zona(nombre="Caja N° 1").id, "caja_n_1")

    def test_un_id_escrito_a_mano_se_respeta(self):
        z = Zona(nombre="Caja renombrada", id="caja_n_1")
        self.assertEqual(z.id, "caja_n_1")

    def test_renombrar_en_el_archivo_no_cambia_el_id(self):
        """Lo que protege el historial: la zona sigue siendo la misma."""
        import toml_min
        c = Config()
        c.zonas.append(Zona(nombre="bandeja", puntos=[[0, 0], [1, 0], [1, 1]]))
        texto = c.a_toml().replace('nombre = "bandeja"', 'nombre = "caja 1"')
        c2 = Config.desde_dict(toml_min.leer(texto))
        self.assertEqual(c2.zonas[0].nombre, "caja 1")
        self.assertEqual(c2.zonas[0].id, "bandeja")

    def test_el_id_viaja_en_el_archivo(self):
        c = Config()
        c.zonas.append(Zona(nombre="bandeja", puntos=[[0, 0], [1, 0], [1, 1]]))
        self.assertIn('id = "bandeja"', c.a_toml())


class TestSecretos(unittest.TestCase):
    """El archivo esta hecho para mandarse: si lleva una contrasena adentro,
    mandarlo es filtrarla."""

    def test_una_url_de_rtsp_en_el_config_se_marca(self):
        c = _con_zona()
        c.fuente.rtsp_variable = "rtsp://usuario:clave@192.168.0.10/stream"
        self.assertTrue(any("mandarse" in p for p in c.problemas()))

    def test_tipo_archivo_con_una_url_se_marca(self):
        c = _con_zona()
        c.fuente.archivo = "rtsp://camara/stream"
        self.assertTrue(any("rtsp" in p for p in c.problemas()))

    def test_la_url_se_resuelve_contra_el_entorno(self):
        c = Config()
        c.fuente.tipo = "rtsp"
        c.fuente.rtsp_variable = "CAMARA_X"
        url, problema = c.url_de_la_fuente({"CAMARA_X": "rtsp://ejemplo/stream"})
        self.assertEqual(url, "rtsp://ejemplo/stream")
        self.assertIsNone(problema)

    def test_si_falta_la_variable_lo_dice_por_su_nombre(self):
        c = Config()
        c.fuente.tipo = "rtsp"
        c.fuente.rtsp_variable = "CAMARA_X"
        url, problema = c.url_de_la_fuente({})
        self.assertIsNone(url)
        self.assertIn("CAMARA_X", problema)

    def test_el_archivo_escrito_no_contiene_ninguna_url(self):
        texto = _con_zona().a_toml()
        self.assertNotIn("://", texto.split("# ===")[-1])


class TestVenirDeLoViejo(unittest.TestCase):
    """Pasar al formato nuevo no puede ser volver a calibrar todo a mano."""

    def _archivo(self, contenido, sufijo=".txt"):
        fd, path = tempfile.mkstemp(suffix=sufijo)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(contenido)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return path

    def test_toma_los_parametros_del_env(self):
        env = self._archivo("# comentario\nMIN_FRAMES=9\nCONF=0.45\n"
                            "PUBLISH_WIDTH=1280\nLOOP=true\nMODEL=models/x.pt\n")
        c = desde_lo_viejo(env_path=env)
        self.assertEqual(c.conteo.frames_minimos, 9)
        self.assertEqual(c.modelo.confianza, 0.45)
        self.assertEqual(c.publicacion.ancho, 1280)
        self.assertTrue(c.fuente.repetir)
        self.assertEqual(c.modelo.archivo, "models/x.pt")

    def test_el_formato_nuevo_de_zonas_conserva_el_id(self):
        """Regenerar el id desconectaria los billetes ya contados de su zona."""
        z = self._archivo(json.dumps({"version": 2, "zonas": [
            {"id": "bandeja", "nombre": "Caja de adelante",
             "puntos": [[0, 0], [1, 0], [1, 1]], "cuenta": True}]}), ".json")
        c = desde_lo_viejo(zones_path=z)
        self.assertEqual(c.zonas[0].id, "bandeja")
        self.assertEqual(c.zonas[0].nombre, "Caja de adelante")

    def test_el_rectangulo_viejo_se_vuelve_un_poligono_de_cuatro_puntos(self):
        z = self._archivo(json.dumps({"mask_zone": [0.2, 0.3, 0.8, 0.9]}), ".json")
        c = desde_lo_viejo(zones_path=z)
        self.assertEqual(len(c.zonas), 1)
        self.assertEqual(c.zonas[0].puntos,
                         [[0.2, 0.3], [0.8, 0.3], [0.8, 0.9], [0.2, 0.9]])
        self.assertTrue(c.zonas[0].es_rectangulo())
        self.assertEqual(c.zonas[0].rectangulo(), [0.2, 0.3, 0.8, 0.9])

    def test_un_rectangulo_dibujado_al_reves_se_endereza(self):
        z = self._archivo(json.dumps({"mask_zone": [0.8, 0.9, 0.2, 0.3]}), ".json")
        c = desde_lo_viejo(zones_path=z)
        self.assertEqual(c.zonas[0].rectangulo(), [0.2, 0.3, 0.8, 0.9])

    def test_la_url_de_la_camara_NO_se_copia_al_config(self):
        """Lo mas importante de la migracion."""
        env = self._archivo("VIDEO_SOURCE=rtsp://admin:secreta@10.0.0.5/h264\n")
        c = desde_lo_viejo(env_path=env)
        self.assertEqual(c.fuente.tipo, "rtsp")
        self.assertNotIn("secreta", c.a_toml())
        self.assertNotIn("10.0.0.5", c.a_toml())
        self.assertEqual(c.fuente.rtsp_variable, "CAMARA_RTSP")

    def test_la_clave_de_la_base_tampoco(self):
        env = self._archivo("DB_PASSWORD=unaclave\nDB_USER=alguien\n")
        c = desde_lo_viejo(env_path=env)
        self.assertNotIn("unaclave", c.a_toml())
        self.assertEqual(c.base.usuario, "alguien")

    def test_el_estilo_viejo_aporta_lo_que_todavia_existe(self):
        e = self._archivo(json.dumps({
            "label_scale": 1.1, "hud_scale": 0.48,
            "denom_colors": {"500": [1, 2, 3]},      # campo que ya no existe
            "color_dudando": [4, 5, 6],              # estado que ya no existe
        }), ".json")
        c = desde_lo_viejo(estilo_path=e)
        self.assertEqual(c.apariencia.label_scale, 1.1)
        self.assertEqual(c.apariencia.hud_scale, 0.48)
        self.assertNotIn("denom_colors", c.a_toml())
        self.assertNotIn("color_dudando", c.a_toml())

    def test_archivos_que_no_existen_no_rompen_nada(self):
        c = desde_lo_viejo(env_path="/no/existe", zones_path="/no/existe",
                           estilo_path="/no/existe")
        self.assertEqual(c.a_dict(), Config().a_dict())

    def test_un_json_roto_no_rompe_nada(self):
        z = self._archivo("{esto no es json", ".json")
        c = desde_lo_viejo(zones_path=z)
        self.assertEqual(c.zonas, [])


class TestGuardarYLeer(unittest.TestCase):

    def test_guardar_y_leer_da_lo_mismo(self):
        c = _con_zona()
        c.sistema.nombre = "Caja del consultorio"
        carpeta = tempfile.mkdtemp()
        path = os.path.join(carpeta, "billcount.toml")
        c.guardar(path)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        self.assertEqual(Config.leer(path).a_dict(), c.a_dict())

    def test_no_deja_el_temporal(self):
        """Escritura atomica: el detector puede estar leyendo justo ahora."""
        carpeta = tempfile.mkdtemp()
        path = os.path.join(carpeta, "billcount.toml")
        _con_zona().guardar(path)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        self.assertFalse(os.path.exists(path + ".tmp"))

    def test_un_campo_desconocido_se_ignora_en_vez_de_explotar(self):
        """Un config escrito por una version mas nueva tiene que poder leerse."""
        d = Config().a_dict()
        d["seccion_del_futuro"] = {"algo": 1}
        d["conteo"]["parametro_nuevo"] = 5
        c = Config.desde_dict(d)
        self.assertEqual(c.conteo.frames_minimos, 7)


if __name__ == "__main__":
    unittest.main()


class TestLaLineaEnElConfig(unittest.TestCase):
    """El config tiene que poder decir el sistema que hay HOY.

    Antes no podía: tenía `frames_minimos`, `cerrar_despues_de` y
    `descartar_fragmentos` —las tres del modelo viejo— y ni el modo de conteo ni
    la línea. O sea que un config completo describía un sistema que ya no era el
    que estaba corriendo."""

    def _con_linea(self, **kw):
        c = _con_zona()
        c.conteo.modo = "linea"
        c.linea.a = kw.get("a", [0.42, 0.05])
        c.linea.b = kw.get("b", [0.38, 0.95])
        return c

    def test_modo_linea_sin_linea_se_avisa(self):
        """EL error que no se parece a un error: el detector arranca, mira y no
        cuenta nada, igual que si la cámara estuviera mal puesta."""
        c = _con_zona()
        c.conteo.modo = "linea"
        problemas = c.problemas()
        self.assertTrue(any("no hay línea dibujada" in p for p in problemas),
                        problemas)

    def test_modo_track_sin_linea_no_molesta(self):
        c = _con_zona()
        c.conteo.modo = "track"
        self.assertEqual(c.problemas(), [])

    def test_un_modo_inventado_se_avisa(self):
        c = self._con_linea()
        c.conteo.modo = "magia"
        self.assertTrue(any("conteo.modo" in p for p in c.problemas()))

    def test_una_linea_de_largo_cero_se_avisa(self):
        c = self._con_linea(a=[0.5, 0.5], b=[0.5, 0.52])
        self.assertTrue(any("no una línea" in p for p in c.problemas()),
                        c.problemas())

    def test_coordenadas_en_pixeles_se_avisan(self):
        """Todo lo geométrico va normalizado. Un 640 acá es un error de unidades,
        y sin el aviso la línea queda fuera del cuadro y no cruza nadie."""
        c = self._con_linea(a=[640, 20])
        self.assertTrue(any("normalizadas" in p for p in c.problemas()),
                        c.problemas())

    def test_un_sentido_que_no_es_ni_mas_uno_ni_menos_uno(self):
        c = self._con_linea()
        c.linea.sentido = 0
        self.assertTrue(any("linea.sentido" in p for p in c.problemas()))

    def test_la_linea_va_y_vuelve_por_el_archivo(self):
        c = self._con_linea()
        c.linea.sentido = -1
        otra = Config.desde_dict(c.a_dict())
        self.assertEqual(otra.linea.a, [0.42, 0.05])
        self.assertEqual(otra.linea.b, [0.38, 0.95])
        self.assertEqual(otra.linea.sentido, -1)
        self.assertEqual(otra.conteo.modo, "linea")

    def test_el_default_del_modo_es_el_MISMO_que_el_de_run_py(self):
        """Los defaults del config son lo que pasa cuando uno no dice nada. Si
        no coinciden con los del detector, el config miente sobre el sistema."""
        import re
        ruta = os.path.join(APP, "run.py")
        fuente = open(ruta, encoding="utf-8").read()
        m = re.search(r'add_argument\("--modo",\s*default="(\w+)"', fuente)
        self.assertIsNotNone(m, "no encontre el default de --modo en run.py")
        self.assertEqual(Config().conteo.modo, m.group(1))
