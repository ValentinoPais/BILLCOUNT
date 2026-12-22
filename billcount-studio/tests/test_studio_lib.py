"""
Tests de la plomeria del Studio: .env, rutas y el parser MJPEG.

    cd billcount-studio && python -m unittest discover tests
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

import studio_lib as sl


class TestEnv(unittest.TestCase):

    def _archivo(self, contenido):
        fd, path = tempfile.mkstemp(suffix=".env")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(contenido)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return path

    def test_actualiza_sin_perder_comentarios(self):
        """Lo que hace usable un .env son los comentarios: no se pueden perder."""
        p = self._archivo("# el puerto de la web\nWEB_PORT=8001\n# la fuente\nVIDEO_SOURCE=/data/a.mp4\n")
        sl.env_write(p, {"VIDEO_SOURCE": "/data/b.mp4"})
        with open(p, encoding="utf-8") as fh:
            texto = fh.read()
        self.assertIn("# el puerto de la web", texto)
        self.assertIn("# la fuente", texto)
        self.assertIn("VIDEO_SOURCE=/data/b.mp4", texto)
        self.assertNotIn("/data/a.mp4", texto)
        self.assertEqual(sl.env_read(p)["WEB_PORT"], "8001")

    def test_agrega_clave_nueva(self):
        p = self._archivo("WEB_PORT=8001\n")
        sl.env_write(p, {"MIN_FRAMES": "15"})
        self.assertEqual(sl.env_read(p)["MIN_FRAMES"], "15")
        self.assertEqual(sl.env_read(p)["WEB_PORT"], "8001")

    def test_none_comenta_la_clave(self):
        """Borrar NO es lo mismo que poner vacio: vacio significa 'apagado'."""
        p = self._archivo("SESSION_LABEL=arqueo_manana\n")
        sl.env_write(p, {"SESSION_LABEL": None})
        self.assertNotIn("SESSION_LABEL", sl.env_read(p))
        with open(p, encoding="utf-8") as fh:
            self.assertIn("# SESSION_LABEL=arqueo_manana", fh.read())

    def test_archivo_inexistente_se_crea(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, ".env")
        sl.env_write(p, {"WEB_PORT": "8001"})
        self.assertEqual(sl.env_read(p), {"WEB_PORT": "8001"})
        os.remove(p); os.rmdir(d)


class TestRutas(unittest.TestCase):

    def test_archivo_dentro_de_data(self):
        self.assertEqual(sl.container_path(os.path.join("C:", "p", "data", "test.mp4"),
                                           os.path.join("C:", "p", "data")),
                         "/data/test.mp4")

    def test_subcarpeta_de_data(self):
        self.assertEqual(sl.container_path(os.path.join("C:", "p", "data", "v", "a.mp4"),
                                           os.path.join("C:", "p", "data")),
                         "/data/v/a.mp4")

    def test_afuera_de_data_no_se_puede(self):
        """El contenedor no ve nada fuera de data/: hay que decirlo, no inventar una ruta."""
        self.assertIsNone(sl.container_path(os.path.join("C:", "otro", "a.mp4"),
                                            os.path.join("C:", "p", "data")))

    def test_mask_source_oculta_password(self):
        self.assertEqual(sl.mask_source("rtsp://admin:secreto123@192.168.1.5:554/x"),
                         "rtsp://admin:***@192.168.1.5:554/x")
        self.assertNotIn("secreto123", sl.mask_source("rtsp://admin:secreto123@1.2.3.4/x"))

    def test_mask_source_sin_credenciales(self):
        self.assertEqual(sl.mask_source("/data/test.mp4"), "/data/test.mp4")


def _parte(payload):
    return (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
            + str(len(payload)).encode() + b"\r\n\r\n" + payload + b"\r\n")


class TestMjpeg(unittest.TestCase):

    def test_dos_frames(self):
        a, b = b"\xff\xd8primero\xff\xd9", b"\xff\xd8segundo\xff\xd9"
        stream = io.BytesIO(_parte(a) + _parte(b))
        self.assertEqual(list(sl.iter_mjpeg(stream)), [a, b])

    def test_frame_partido_entre_chunks(self):
        """El caso real: el frame no llega entero en una lectura del socket."""
        a = b"\xff\xd8" + b"x" * 5000 + b"\xff\xd9"
        stream = io.BytesIO(_parte(a))
        self.assertEqual(list(sl.iter_mjpeg(stream, chunk=64)), [a])

    def test_ffd9_adentro_del_payload_no_corta(self):
        """Por esto se usa Content-Length y no el marcador de fin de JPEG:
        los bytes FFD9 aparecen adentro de los datos comprimidos."""
        a = b"\xff\xd8aaa\xff\xd9bbb\xff\xd9ccc\xff\xd9"
        stream = io.BytesIO(_parte(a))
        self.assertEqual(list(sl.iter_mjpeg(stream)), [a])

    def test_stream_vacio(self):
        self.assertEqual(list(sl.iter_mjpeg(io.BytesIO(b""))), [])

    def test_basura_sin_content_length_no_cuelga(self):
        stream = io.BytesIO(b"no soy mjpeg\r\n\r\nni un poco\r\n\r\n")
        self.assertEqual(list(sl.iter_mjpeg(stream)), [])

    def test_buffer_acotado(self):
        """Si el otro lado manda algo que no es MJPEG, no crece sin fin."""
        stream = io.BytesIO(b"z" * (2 * 1024 * 1024))
        self.assertEqual(list(sl.iter_mjpeg(stream, max_buffer=64 * 1024)), [])


class TestModelos(unittest.TestCase):

    def test_lista_rutas_del_contenedor(self):
        d = tempfile.mkdtemp()
        for n in ("yolo11n.pt", "billetes.pt", "notas.txt"):
            open(os.path.join(d, n), "w").close()
        self.assertEqual(sl.list_models(d), ["models/billetes.pt", "models/yolo11n.pt"])
        for n in ("yolo11n.pt", "billetes.pt", "notas.txt"):
            os.remove(os.path.join(d, n))
        os.rmdir(d)

    def test_carpeta_inexistente(self):
        self.assertEqual(sl.list_models("/no/existe"), [])


if __name__ == "__main__":
    unittest.main()


class TestSlugDeZona(unittest.TestCase):
    """El id de una zona lo genera el Studio y lo consume el detector.

    Las dos implementaciones estan duplicadas a proposito (el Studio no puede
    depender del codigo del contenedor para arrancar), asi que lo unico que
    impide que se separen en silencio es este test."""

    def _del_detector(self):
        ruta = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))), "bill-counter", "app", "src", "zones.py")
        if not os.path.exists(ruta):
            self.skipTest("no esta el codigo del detector al lado")
        with open(ruta, encoding="utf-8") as fh:
            fuente = fh.read()
        # zones.py importa .geometry como paquete; para el slug alcanza con
        # ejecutar el pedacito que define slug().
        ns = {}
        corte = fuente.index("def load(")
        exec(fuente[fuente.index("_LIMPIO ="):corte], ns)
        return ns["slug"]

    def test_las_dos_versiones_dan_lo_mismo(self):
        suyo = self._del_detector()
        for texto in ("bandeja", "Caja N° 1", "  espacios  ", "áéíóú ñ",
                      "!!!", "", "MAYÚSCULAS y símbolos #$%",
                      "un nombre larguísimo que se pasa de los treinta y dos"):
            self.assertEqual(sl.slug(texto), suyo(texto), texto)


class TestLeerLaSalidaDeDocker(unittest.TestCase):
    """Docker escribe UTF-8. El Studio corre en Windows en español, donde la
    codificación por defecto es cp1252.

    Sin `encoding="utf-8"` explícito, la primera barra de progreso de pip — que
    trae un guion largo, U+2501 = E2 94 81 — hacía reventar al hilo que lee con
    UnicodeDecodeError. Y lo que se veía desde afuera era una consola vacía y
    «Reconstruir: falló (rc=1)», o sea que parecía un error de Docker. Docker
    estaba bien; el que se rompía era el que miraba."""

    def _correr(self, script):
        import app_runner
        lineas = []
        rc = app_runner.run_stream([sys.executable, "-c", script], os.getcwd(),
                                   lineas.append)
        return rc, lineas

    def test_una_barra_de_progreso_de_pip_no_rompe_nada(self):
        # Exactamente los bytes que fallaban: U+2501 repetido.
        script = ("import sys;"
                  "sys.stdout.buffer.write('Downloading pip ━━━ 1.8 MB\\n'"
                  ".encode('utf-8'))")
        rc, lineas = self._correr(script)
        self.assertEqual(rc, 0)
        self.assertTrue(any("Downloading pip" in l for l in lineas), lineas)

    def test_acentos_y_signos_llegan_enteros(self):
        script = ("import sys;"
                  "sys.stdout.buffer.write('construcción terminada ✓\\n'.encode('utf-8'))")
        rc, lineas = self._correr(script)
        self.assertEqual(rc, 0)
        self.assertIn("construcción terminada", "\n".join(lineas))

    def test_basura_binaria_no_se_lleva_puesta_la_construccion(self):
        """`errors="replace"`: un byte partido no puede tirar abajo diez minutos
        de construcción."""
        script = ("import sys;"
                  "sys.stdout.buffer.write(b'antes \\xff\\xfe despues\\n')")
        rc, lineas = self._correr(script)
        self.assertEqual(rc, 0)
        self.assertTrue(any("antes" in l and "despues" in l for l in lineas), lineas)

    def test_el_codigo_de_salida_del_comando_se_respeta(self):
        rc, _ = self._correr("import sys; sys.exit(3)")
        self.assertEqual(rc, 3)

    def test_se_pide_utf8_EXPLICITO_y_no_el_del_sistema(self):
        """El que de verdad fija el arreglo, y el unico que sirve en Linux.

        Los tests de arriba pasan igual sin el arreglo en cualquier maquina
        cuya codificacion por defecto YA sea UTF-8 -- o sea, en todas menos
        justo en la que corre el Studio. Asi que aca se mira el pedido: que
        `encoding` vaya puesto a mano y no quede librado al sistema."""
        import subprocess
        import app_runner
        visto = {}
        real = subprocess.Popen

        def espia(*a, **kw):
            visto.update(kw)
            return real(*a, **kw)

        subprocess.Popen = espia
        try:
            app_runner.run_stream([sys.executable, "-c", "pass"], os.getcwd(),
                                  lambda _l: None)
        finally:
            subprocess.Popen = real
        self.assertEqual(visto.get("encoding"), "utf-8")
        self.assertEqual(visto.get("errors"), "replace")


class TestSalidaPlanaAlConstruir(unittest.TestCase):
    """Buildkit dibuja barras de progreso y las reescribe en el lugar. En una
    consola que existe para LEERSE eso es ilegible, y el log que queda después
    de una construcción fallida no sirve para nada."""

    def test_construir_pide_salida_plana(self):
        import app_runner
        cmd = app_runner.build_cmd("up", ["bill-counter"], build=True)
        self.assertIn("--progress=plain", cmd)
        self.assertLess(cmd.index("--progress=plain"), cmd.index("up"))

    def test_sin_construir_no_la_pide(self):
        import app_runner
        self.assertNotIn("--progress=plain",
                         app_runner.build_cmd("up", ["mysql"], build=False))

    def test_correr_de_nuevo_sigue_recreando_el_contenedor(self):
        import app_runner
        cmd = app_runner.build_cmd("recrear", ["bill-counter"])
        self.assertIn("--force-recreate", cmd)
        self.assertIn("--no-deps", cmd)


class TestLaZonaDeConteo(unittest.TestCase):
    """El Studio escribe el MISMO archivo que relee el detector. Dos formatos
    distintos serian dos fuentes de verdad, y la zona dibujada no contaria."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "zones.json")
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def test_se_guarda_como_POLIGONO_de_cuatro_puntos(self):
        """Adentro del sistema todo es poligono; el rectangulo es solo la forma
        comoda de dibujarlo."""
        sl.zona_guardar(self.path, [0.2, 0.3, 0.8, 0.9])
        with open(self.path, encoding="utf-8") as fh:
            data = json.load(fh)
        puntos = data["zonas"][0]["puntos"]
        self.assertEqual(len(puntos), 4)
        self.assertEqual(puntos[0], [0.2, 0.3])
        self.assertEqual(puntos[2], [0.8, 0.9])
        self.assertTrue(data["zonas"][0]["cuenta"])

    def test_lo_guardado_se_vuelve_a_leer_igual(self):
        sl.zona_guardar(self.path, [0.2, 0.3, 0.8, 0.9])
        self.assertEqual(sl.zona_leer(self.path), [0.2, 0.3, 0.8, 0.9])

    def test_guardar_NO_pisa_la_linea_que_ya_estaba(self):
        """La linea es otra cosa y vive en el mismo archivo: reescribirlo
        entero borraria una calibracion que nadie pidio borrar."""
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"version": 2, "zonas": [],
                       "linea": {"a": [0.1, 0.2], "b": [0.3, 0.4]}}, fh)
        sl.zona_guardar(self.path, [0.2, 0.3, 0.8, 0.9])
        with open(self.path, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["linea"]["a"], [0.1, 0.2])

    def test_borrar_deja_la_lista_vacia_y_no_rompe_el_archivo(self):
        sl.zona_guardar(self.path, [0.2, 0.3, 0.8, 0.9])
        sl.zona_guardar(self.path, None)
        self.assertIsNone(sl.zona_leer(self.path))
        with open(self.path, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["zonas"], [])

    def test_un_archivo_que_no_existe_no_es_un_error(self):
        self.assertIsNone(sl.zona_leer(os.path.join(self.tmp, "no-esta.json")))

    def test_un_archivo_roto_tampoco(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("{esto no es json")
        self.assertIsNone(sl.zona_leer(self.path))

    def test_se_escribe_ATOMICO(self):
        """Sin el rename, el detector puede leer a mitad de la escritura."""
        sl.zona_guardar(self.path, [0.1, 0.1, 0.9, 0.9])
        self.assertFalse(os.path.exists(self.path + ".tmp"))
