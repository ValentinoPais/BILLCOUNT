"""
Tests de la pelicula de cada billete.

Se guarda el CUADRO ENTERO con todo lo que paso en el, no el recorte del
billete: el recorte muestra el billete y esconde lo unico que explica la
decision -- donde estaban las manos y cual de todas las detecciones se eligio.

Y la regla de siempre, la unica que importa de verdad: el guardado es una
AYUDA. Si el disco falla, el billete se cuenta igual.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.frames import Frames, datos_del_frame                  # noqa: E402
from src.manos import Mano                                      # noqa: E402


def carpeta_imposible():
    """Una carpeta que no se puede crear con ningun usuario: va colgada adentro
    de un archivo comun, asi que falla con NotADirectoryError."""
    fd, archivo = tempfile.mkstemp()
    os.close(fd)
    return os.path.join(archivo, "no-puede-existir")


class FakeFrame:
    def __init__(self, ancho=1920, alto=1080):
        self.shape = (alto, ancho, 3)


class FakeCv2:
    IMWRITE_JPEG_QUALITY = 1
    INTER_AREA = 3

    def __init__(self, falla=False):
        self.falla = falla
        self.encodes = 0
        self.resizes = 0

    def resize(self, frame, tam, interpolation=None):
        self.resizes += 1
        return FakeFrame(tam[0], tam[1])

    def imencode(self, _ext, _sub, _params):
        self.encodes += 1
        if self.falla:
            return False, None
        return True, bytearray(b"JPEG" + b"\x00" * 20)


def mano(cx=0.3, cy=0.5, lado="izq"):
    return Mano([(cx, cy)] * 21, lado=lado)


def deteccion(box, clase="500", conf=0.9, estado="contando"):
    return dict(box=box, clase=clase, conf=conf, estado=estado)


class TestDatosDelFrame(unittest.TestCase):
    """Lo que se guarda al lado de la imagen. Normalizado aca y no en la pagina
    porque la pagina no sabe --ni tiene por que saber-- a que resolucion corrio
    el detector."""

    def test_las_cajas_salen_normalizadas(self):
        d = datos_del_frame([deteccion([192, 108, 384, 216])], 1920, 1080)
        self.assertEqual(d["detecciones"][0]["caja"], [0.1, 0.1, 0.2, 0.2])

    def test_las_cajas_al_reves_se_enderezan(self):
        d = datos_del_frame([deteccion([384, 216, 192, 108])], 1920, 1080)
        x1, y1, x2, y2 = d["detecciones"][0]["caja"]
        self.assertLess(x1, x2)
        self.assertLess(y1, y2)

    def test_se_marca_CUAL_se_eligio(self):
        """Es la mitad de la respuesta a «¿por que conto este billete?»."""
        d = datos_del_frame([deteccion([0, 0, 10, 10]), deteccion([20, 20, 40, 40])],
                            100, 100, elegido=1)
        self.assertFalse(d["detecciones"][0]["elegido"])
        self.assertTrue(d["detecciones"][1]["elegido"])

    def test_las_manos_van_con_su_ROL_y_no_con_su_lado(self):
        """Lo que importa para entender el gesto es cual sostiene y cual cuenta,
        no cual es la izquierda."""
        d = datos_del_frame([], 100, 100, sostiene=mano(lado="izq"),
                            cuenta=mano(0.6, 0.5, lado="der"))
        self.assertEqual([m["rol"] for m in d["manos"]], ["sostiene", "cuenta"])
        self.assertEqual(len(d["manos"][0]["puntos"]), 21)

    def test_sin_manos_la_lista_va_vacia_y_no_None(self):
        d = datos_del_frame([], 100, 100)
        self.assertEqual(d["manos"], [])

    def test_una_mano_incompleta_no_entra(self):
        d = datos_del_frame([], 100, 100, sostiene=Mano([(0.5, 0.5)]))
        self.assertEqual(d["manos"], [])

    def test_el_gesto_lleva_la_distancia_y_los_umbrales(self):
        """Con los umbrales al lado del valor se puede decidir mirando si el
        gesto tendria que haber disparado."""
        class G:
            distancia, adentro, entra, sale = 0.42, True, 0.35, 0.55
        d = datos_del_frame([], 100, 100, gesto=G())
        self.assertEqual(d["gesto"]["distancia"], 0.42)
        self.assertTrue(d["gesto"]["adentro"])
        self.assertEqual((d["gesto"]["entra"], d["gesto"]["sale"]), (0.35, 0.55))

    def test_una_distancia_infinita_va_como_None_y_no_rompe_el_json(self):
        """float('inf') no es JSON valido: MySQL lo rechaza entero."""
        class G:
            distancia, adentro, entra, sale = float("inf"), False, 0.35, 0.55
        d = datos_del_frame([], 100, 100, gesto=G())
        self.assertIsNone(d["gesto"]["distancia"])
        json.dumps(d)          # no tiene que levantar

    def test_todo_es_serializable(self):
        d = datos_del_frame([deteccion([1, 2, 3, 4])], 100, 100, elegido=0,
                            sostiene=mano(), cuenta=mano(0.6, 0.5, "der"))
        self.assertIsInstance(json.dumps(d), str)


class TestLaTira(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cv2 = FakeCv2()
        self.f = Frames(self.tmp, cv2=self.cv2)
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _ofrecer(self, claves, n, desde=0):
        for i in range(desde, desde + n):
            self.f.ofrecer(claves, FakeFrame(), {"detecciones": [], "n": i},
                           frame_no=i, t_sec=i / 13.0)

    def test_se_guardan_TODOS_los_frames_en_orden(self):
        self._ofrecer(["b1"], 7)
        filas = self.f.guardar("b1", "uuid-1")
        self.assertEqual(len(filas), 7)
        self.assertEqual([f[1] for f in filas], list(range(7)))
        self.assertEqual([f[3] for f in filas], list(range(7)))

    def test_los_datos_viajan_con_cada_frame(self):
        self._ofrecer(["b1"], 3)
        filas = self.f.guardar("b1", "uuid-1")
        self.assertEqual([json.loads(f[2])["n"] for f in filas], [0, 1, 2])

    def test_el_cuadro_se_codifica_UNA_vez_para_todos_los_abiertos(self):
        """Con dos billetes abiertos, codificar por billete seria pagar el
        doble por guardar dos veces lo mismo."""
        self.f.ofrecer(["b1", "b2", "b3"], FakeFrame(), {}, frame_no=1)
        self.assertEqual(self.cv2.encodes, 1)
        self.assertEqual(self.f.en_memoria, 3)

    def test_el_cuadro_se_achica(self):
        self.f.ofrecer(["b1"], FakeFrame(1920, 1080), {}, frame_no=1)
        self.assertEqual(self.cv2.resizes, 1)

    def test_un_cuadro_ya_chico_no_se_achica(self):
        self.f.ofrecer(["b1"], FakeFrame(640, 360), {}, frame_no=1)
        self.assertEqual(self.cv2.resizes, 0)

    def test_hay_un_tope_por_billete(self):
        self.f.maximo = 5
        self._ofrecer(["b1"], 50)
        self.assertEqual(len(self.f.guardar("b1", "uuid-1")), 5)

    def test_cada_billete_va_a_su_carpeta(self):
        self._ofrecer(["b1"], 3)
        self._ofrecer(["b2"], 2, desde=100)
        a = self.f.guardar("b1", "uuid-a")
        b = self.f.guardar("b2", "uuid-b")
        self.assertIn("uuid-a", a[0][0])
        self.assertIn("uuid-b", b[0][0])
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, a[0][0])))

    def test_guardar_dos_veces_no_duplica(self):
        self._ofrecer(["b1"], 3)
        self.assertEqual(len(self.f.guardar("b1", "uuid-1")), 3)
        self.assertEqual(self.f.guardar("b1", "uuid-1"), [])

    def test_olvidar_todo_menos_no_deja_memoria_colgada(self):
        """Los billetes que el agregador cerro por su cuenta no pasan por
        guardar(); sin esto la memoria crece toda la corrida."""
        self._ofrecer(["b1", "b2"], 3)
        self.f.olvidar_todo_menos(["b2"])
        self.assertEqual(self.f.en_memoria, 3)


class TestNuncaVoltearElConteo(unittest.TestCase):

    def test_apagado_no_hace_nada_y_no_rompe(self):
        f = Frames("", cv2=FakeCv2())
        f.ofrecer(["b1"], FakeFrame(), {})
        self.assertEqual(f.guardar("b1", "uuid-1"), [])
        self.assertFalse(f.enabled)

    def test_sin_cv2_queda_apagado(self):
        self.assertFalse(Frames("/tmp/loquesea", cv2=None).enabled)

    def test_si_no_se_puede_escribir_se_cuenta_igual(self):
        f = Frames(carpeta_imposible(), cv2=FakeCv2())
        f.ofrecer(["b1"], FakeFrame(), {}, frame_no=1)
        self.assertEqual(f.guardar("b1", "uuid-1"), [])
        self.assertEqual(f.fallados, 1)

    def test_si_falla_el_encode_se_cuenta_igual(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        f = Frames(tmp, cv2=FakeCv2(falla=True))
        f.ofrecer(["b1"], FakeFrame(), {}, frame_no=1)
        self.assertEqual(f.guardar("b1", "uuid-1"), [])

    def test_un_frame_en_None_no_rompe(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        f = Frames(tmp, cv2=FakeCv2())
        f.ofrecer(["b1"], None, {})
        self.assertEqual(f.en_memoria, 0)

    def test_sin_billetes_abiertos_no_codifica_nada(self):
        cv2 = FakeCv2()
        f = Frames(tempfile.mkdtemp(), cv2=cv2)
        f.ofrecer([], FakeFrame(), {}, frame_no=1)
        self.assertEqual(cv2.encodes, 0)


if __name__ == "__main__":
    unittest.main()


class TestUnaClaveSueltaNoPuedeCortarLaCorrida(unittest.TestCase):
    """Paso en la corrida #72. run.py llamaba a ofrecer() una vez por billete
    abierto, pasandole la clave suelta. El primer billete se conto bien y el
    frame siguiente corto la corrida entera con "'int' object is not iterable".

    Con una clave de texto no hubiera fallado, que es peor: `for c in "abc"` no
    se queja, guarda tres tiras --una por letra-- y nadie se entera."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cv2 = FakeCv2()
        self.f = Frames(self.tmp, cv2=self.cv2)
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def test_una_clave_entera_no_explota(self):
        self.f.ofrecer(7, FakeFrame(), {}, frame_no=1)
        self.assertEqual(self.f.en_memoria, 1)
        self.assertEqual(len(self.f.guardar(7, "uuid-1")), 1)

    def test_una_clave_de_texto_es_UNA_tira_y_no_una_por_letra(self):
        self.f.ofrecer("abc", FakeFrame(), {}, frame_no=1)
        self.assertEqual(self.f.en_memoria, 1)
        self.assertEqual(len(self.f.guardar("abc", "uuid-1")), 1)

    def test_y_una_lista_sigue_dando_una_tira_por_clave(self):
        self.f.ofrecer(["b1", "b2"], FakeFrame(), {}, frame_no=1)
        self.assertEqual(self.f.en_memoria, 2)
        self.assertEqual(self.cv2.encodes, 1)


def leer_run_py():
    ruta = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "run.py")
    with open(ruta, encoding="utf-8") as fh:
        return fh.read()


class TestComoLoLlamaRunPy(unittest.TestCase):
    """La pelicula solo sirve si run.py le pasa lo que dice pasarle. Las dos
    veces que se rompio, se rompio en el llamado y no adentro.

    Se lee el ARBOL y no el texto: buscar "tracks_abiertos" cerca del llamado
    daba verde con el codigo roto, porque la palabra aparecia tres lineas mas
    abajo en otra cosa. Un test que pasa con el bug adentro es peor que no
    tenerlo."""

    def _llamado(self):
        import ast
        arbol = ast.parse(leer_run_py())
        for nodo in ast.walk(arbol):
            if (isinstance(nodo, ast.Call)
                    and isinstance(nodo.func, ast.Attribute)
                    and nodo.func.attr == "ofrecer"
                    and isinstance(nodo.func.value, ast.Name)
                    and nodo.func.value.id == "tira"):
                return nodo
        self.fail("run.py no le ofrece frames a la tira")

    def test_le_pasa_la_LISTA_de_billetes_abiertos(self):
        """Una clave suelta corta la corrida entera en el frame siguiente."""
        import ast
        primero = self._llamado().args[0]
        self.assertIsInstance(primero, ast.Attribute,
                              "el primer argumento no es aggregator.tracks_abiertos")
        self.assertEqual(primero.attr, "tracks_abiertos")

    def test_le_pasa_lo_que_paso_en_el_frame_y_no_una_caja(self):
        """`cajas[elegido]` es un rectangulo en pixeles: la pelicula quedaba
        sin manos, sin gesto y sin saber cual deteccion se eligio."""
        import ast
        datos = self._llamado().args[2]
        self.assertIsInstance(datos, ast.Call, "los datos del frame no se arman")
        self.assertEqual(getattr(datos.func, "id", None), "datos_del_frame")
        self.assertIn("from src.frames import Frames, datos_del_frame",
                      leer_run_py())

    def test_la_tira_se_arma_DESPUES_de_repartir_los_estados(self):
        """Antes de repartirlos, todas las detecciones dicen "contando" y la
        pelicula no muestra cual se conto -- que es lo unico que se le pide."""
        texto = leer_run_py()
        estados = texto.find('d["estado"] = estado')
        self.assertNotEqual(estados, -1, "no encontre el reparto de estados")
        self.assertLess(texto[:estados].count("\n") + 1,
                        self._llamado().lineno,
                        "la tira se arma antes de saber que estado tiene cada "
                        "deteccion")


class TestPorQueEligioEsaDeteccion(unittest.TestCase):
    """La pantalla tiene que poder DISCUTIR la decision, no solo mostrarla.

    "Eligio este" no explica nada. Los dos numeros con los que se decide son la
    distancia a las puntas de los dedos --en radios de la mano que cuenta-- y
    la superficie; si no viajan con el frame, mirar la pelicula no contesta por
    que se conto un billete que estaba tapado por otro."""

    def _mano(self, cx, cy, r=0.04):
        return Mano([(cx + (i % 5) * r / 4.0, cy + (i // 5) * r / 4.0)
                     for i in range(21)])

    def _datos(self, cajas, **kw):
        dets = [deteccion(c) for c in cajas]
        return datos_del_frame(dets, 1000, 1000, cuenta=self._mano(0.10, 0.10),
                               alcance=1.6, **kw)

    def test_cada_deteccion_lleva_su_distancia_y_su_superficie(self):
        d = self._datos([[100, 100, 300, 200]])
        det = d["detecciones"][0]
        self.assertIsNotNone(det["dist"])
        self.assertAlmostEqual(det["area"], 0.2 * 0.1, places=4)

    def test_la_distancia_es_CERO_si_el_dedo_esta_adentro_de_la_caja(self):
        """Se mide contra el rectangulo, no contra el centro: el dedo toca el
        billete en el borde."""
        d = self._datos([[0, 0, 900, 900]])
        self.assertEqual(d["detecciones"][0]["dist"], 0.0)

    def test_lo_lejano_da_una_distancia_mayor_que_el_alcance(self):
        d = self._datos([[900, 900, 990, 990]])
        self.assertGreater(d["detecciones"][0]["dist"], d["alcance"])

    def test_el_alcance_viaja_en_las_dos_unidades(self):
        """En radios para comparar con `dist`, y en fraccion del cuadro para
        poder dibujarlo encima de la foto."""
        d = self._datos([[100, 100, 300, 200]])
        self.assertEqual(d["alcance"], 1.6)
        self.assertAlmostEqual(d["alcance_px"], 1.6 * d["radio_mano"], places=3)

    def test_sin_mano_que_cuente_no_se_inventa_una_distancia(self):
        dets = [deteccion([100, 100, 300, 200])]
        d = datos_del_frame(dets, 1000, 1000, alcance=1.6)
        self.assertIsNone(d["detecciones"][0]["dist"])
        self.assertIsNone(d["alcance_px"])

    def test_el_json_sigue_siendo_serializable(self):
        json.dumps(self._datos([[100, 100, 300, 200], [10, 10, 40, 40]]))


class TestLasAnotacionesTambienVanAlDisco(unittest.TestCase):
    """Los JPEG ya estaban en disco y lo que explica la decision viajaba solo a
    la base. La primera vez que la base rechazo la columna quedaron 726
    imagenes sin una sola anotacion, irrecuperables sin volver a correr el
    video."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.f = Frames(self.tmp, cv2=FakeCv2())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _guardar(self):
        for n in range(3):
            self.f.ofrecer(["b1"], FakeFrame(), {"detecciones": [], "n": n},
                           frame_no=n, t_sec=n / 30.0)
        return self.f.guardar("b1", "uuid-1")

    def test_queda_un_datos_json_al_lado_de_las_fotos(self):
        filas = self._guardar()
        carpeta = os.path.dirname(os.path.join(self.tmp, filas[0][0]))
        ruta = os.path.join(carpeta, "datos.json")
        self.assertTrue(os.path.isfile(ruta))
        with open(ruta, encoding="utf-8") as fh:
            crudo = json.load(fh)
        self.assertEqual([x["idx"] for x in crudo], [0, 1, 2])
        self.assertEqual([x["datos"]["n"] for x in crudo], [0, 1, 2])

    def test_si_no_hay_frames_no_se_escribe_nada(self):
        self.f.guardar("no-existe", "uuid-9")
        self.assertEqual(os.listdir(self.tmp), [])


class TestLaPeliculaTieneQueTraerElFrameDelConteo(unittest.TestCase):
    """LA PELICULA VENIA CORRIDA UN BILLETE.

    En modo zona la tira se le ofrece a TODAS las detecciones desde el primer
    frame en que aparecen, mucho antes de que entren a la zona. Con el tope
    lleno --y se llena en nueve frames-- el `append` dejaba de entrar: la tira
    guardada eran los PRIMEROS nueve frames del track, o sea los de cuando el
    billete recien aparecia arriba de la mesa. El frame del conteo, que es el
    unico que contesta "por que se conto ESTE", caia siempre afuera.

    Lo que se veia en pantalla era peor que una tira vacia: en esos nueve
    frames lo que entra a la zona es el billete ANTERIOR, asi que la pelicula
    de cada billete mostraba el conteo del de antes. En la corrida de las
    21:42: el billete de $10.000 con la tira del $200, el de $1.000 con la del
    $10.000, el de $2.000 con la del $1.000.

    La tira tiene que terminar donde termina el billete, no donde empieza."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _tira(self, rodante):
        return Frames(self.tmp, cv2=FakeCv2(), maximo=5, rodante=rodante)

    def _ofrecer(self, f, n):
        for i in range(n):
            f.ofrecer(["b1"], FakeFrame(), {"n": i}, frame_no=i, t_sec=i / 30.0)

    def test_la_ventana_rodante_se_queda_con_los_ULTIMOS(self):
        f = self._tira(rodante=True)
        self._ofrecer(f, 20)
        filas = f.guardar("b1", "uuid-1")
        self.assertEqual([x[3] for x in filas], [15, 16, 17, 18, 19])
        self.assertEqual([json.loads(x[2])["n"] for x in filas],
                         [15, 16, 17, 18, 19])

    def test_sin_rodante_se_queda_con_los_PRIMEROS(self):
        """El modo gesto no cambia: ahi el billete nace con el gesto, el frame
        que lo explica es el PRIMERO, y tirarlo para hacerle lugar a los
        ultimos seria el mismo bug al reves."""
        f = self._tira(rodante=False)
        self._ofrecer(f, 20)
        filas = f.guardar("b1", "uuid-1")
        self.assertEqual([x[3] for x in filas], [0, 1, 2, 3, 4])

    def test_el_tope_se_respeta_igual(self):
        f = self._tira(rodante=True)
        self._ofrecer(f, 500)
        self.assertEqual(f.en_memoria, 5)

    def test_el_frame_DEL_CONTEO_llega_a_la_pelicula(self):
        """El caso real, con los numeros reales: la deteccion aparece en el
        frame 34, entra a la zona en el 54 y el billete se emite tres frames
        despues. Con la tira vieja se guardaban los frames 34..42 --el conteo
        del billete anterior-- y no el 54."""
        f = self._tira(rodante=True)
        for i in range(34, 57):
            datos = {"detecciones": [{"caja": [0, 0, 1, 1], "clase": "200",
                                      "estado": "contado" if i == 54 else "contando",
                                      "elegido": i == 54}]}
            f.ofrecer(["b1"], FakeFrame(), datos, frame_no=i, t_sec=i / 30.0)
        filas = f.guardar("b1", "uuid-1")
        frames = [x[3] for x in filas]
        self.assertIn(54, frames, "la pelicula no trae el frame del conteo")
        elegidos = [x[3] for x in filas
                    if json.loads(x[2])["detecciones"][0]["elegido"]]
        self.assertEqual(elegidos, [54])


class TestRunPyArmaLaTiraRodanteEnZona(unittest.TestCase):
    """Que `Frames` sepa rodar no sirve de nada si run.py no se lo pide. El
    bug no estaba adentro de la clase: estaba en como se la construia."""

    def _construccion(self):
        import ast
        arbol = ast.parse(leer_run_py())
        for nodo in ast.walk(arbol):
            if (isinstance(nodo, ast.Call)
                    and isinstance(nodo.func, ast.Name)
                    and nodo.func.id == "Frames"):
                return nodo
        self.fail("run.py no construye la tira")

    def test_la_tira_rueda_cuando_el_modo_es_zona(self):
        import ast
        llamado = self._construccion()
        kw = {k.arg: k.value for k in llamado.keywords}
        self.assertIn("rodante", kw, "la tira se construye sin `rodante`")
        self.assertIsInstance(kw["rodante"], ast.Name)
        self.assertEqual(kw["rodante"].id, "modo_zona")


class TestDePuntaAPuntaConElContadorDeVerdad(unittest.TestCase):
    """El bug completo, con el contador de zona de verdad y conectado como lo
    conecta run.py: update, despues los estados, despues la tira.

    Un billete aparece arriba de la mesa y recien veinte frames mas tarde
    entra a la zona. La pelicula que se guarda tiene que ser la del conteo, no
    la de la espera."""

    class Zona:
        hay_zonas = True

        def cuenta(self, x, y):
            return 0.4 <= x <= 0.8 and 0.4 <= y <= 0.8

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _correr(self, rodante):
        from src.zona import ContadorPorZona
        tira = Frames(self.tmp, cv2=FakeCv2(), maximo=9, rodante=rodante)
        guardadas = {}

        def al_cerrar(fila):
            guardadas[fila["denom_code"]] = tira.guardar(fila["track_ref"],
                                                         "uuid-1")

        c = ContadorPorZona(self.Zona(), on_close=al_cerrar, ventana_previa=3,
                            ventana_posterior=3)
        x, n = 0.05, 0
        while x < 0.62:
            n += 1
            obs = (7, "10000", 0.9, None, (x, 0.6), (0.10, 0.05), None)
            c.update([obs], frame_no=n, t_sec=n / 30.0)
            # el MISMO orden que run.py: la tira se arma con los estados ya
            # repartidos, y el frame de la entrada tambien se ofrece.
            datos = {"detecciones": [{"caja": [0, 0, 1, 1], "clase": "10000",
                                      "estado": c.estados[0],
                                      "elegido": c.estados[0] == "contado"}]}
            tira.ofrecer(obs[0], FakeFrame(), datos, frame_no=n, t_sec=n / 30.0)
            x += 0.03
        c.flush()
        return guardadas.get("10000") or []

    def test_la_pelicula_trae_el_frame_del_conteo(self):
        filas = self._correr(rodante=True)
        self.assertTrue(filas, "el billete no se conto")
        entradas = [f[3] for f in filas
                    if json.loads(f[2])["detecciones"][0]["elegido"]]
        self.assertEqual(len(entradas), 1,
                         "la pelicula guardada no incluye la entrada a la zona")

    def test_con_la_tira_vieja_la_entrada_no_estaba(self):
        """El bug, tal cual era. Queda escrito: si alguien vuelve a poner el
        tope sin ventana rodante, esto lo dice."""
        filas = self._correr(rodante=False)
        self.assertTrue(filas, "el billete no se conto")
        entradas = [f[3] for f in filas
                    if json.loads(f[2])["detecciones"][0]["elegido"]]
        self.assertEqual(entradas, [])
