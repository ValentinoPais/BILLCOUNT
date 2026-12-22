"""
Tests del overlay SIN opencv: `overlays` recibe el modulo cv2 como parametro,
asi que se le puede pasar un doble que anota las llamadas.

Lo que se prueba es una sola cosa, y es la que importa: CADA texto se dibuja UNA
vez. Dibujarlo dos veces (el contorno viejo) hacia que las dos pasadas se
separaran una fraccion de pixel por letra, y al final del renglon se veia una
sombra corrida. Un test sobre pixeles no lo habria agarrado; contar los trazos
si.
"""
import sys
import os
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

import overlays                                            # noqa: E402
from estilo import Estilo                                  # noqa: E402


class FakeFrame:
    """Lo minimo que overlays le pide a un frame de numpy."""

    def __init__(self, alto=540, ancho=960):
        self.shape = (alto, ancho, 3)

    def copy(self):
        return FakeFrame(self.shape[0], self.shape[1])

    def __setitem__(self, *_a):
        pass

    def __getitem__(self, _k):
        return FakeFrame(10, 10)

    @property
    def size(self):
        return self.shape[0] * self.shape[1]


class FakeCv2:
    FONT_HERSHEY_SIMPLEX = 0
    LINE_AA = 16

    def __init__(self):
        self.textos = []        # (texto, org, color, grosor)
        self.rects = []
        self.poligonos = []     # los contornos de zona
        self.rellenos = []      # los poligonos que se recortan del oscurecido
        self.lineas = []        # los huesos de las manos, y la linea de conteo
        self.circulos = []      # las puntas de los dedos

    def putText(self, frame, texto, org, font, escala, color, grosor, linea):
        self.textos.append((texto, org, tuple(color), grosor))

    def getTextSize(self, texto, font, escala, grosor):
        return ((int(len(texto) * 11 * escala), int(22 * escala)), 5)

    def rectangle(self, frame, p1, p2, color, grosor):
        self.rects.append((p1, p2, tuple(color), grosor))

    def addWeighted(self, *_a, **_k):
        pass

    def copyTo(self, *_a, **_k):
        pass

    def polylines(self, frame, pts, cerrado, color, grosor):
        self.poligonos.append((list(pts[0]), tuple(color), grosor))

    def fillPoly(self, frame, pts, color):
        self.rellenos.append(list(pts[0]))

    def line(self, frame, p1, p2, color, grosor, linea=None):
        self.lineas.append((p1, p2, tuple(color), grosor))

    def circle(self, frame, centro, radio, color, relleno, linea=None):
        self.circulos.append((centro, radio, tuple(color)))

    def arrowedLine(self, frame, p1, p2, color, grosor, linea=None, tipLength=0.0):
        self.lineas.append((p1, p2, tuple(color), grosor))


class _ZonaFalsa:
    def __init__(self, nombre="bandeja", cuenta=True):
        self.nombre = nombre
        self.cuenta = cuenta


def _zona(nombre="bandeja", pts=None, cuenta=True):
    pts = pts or [(10, 10), (500, 10), (500, 400), (10, 400)]
    return (_ZonaFalsa(nombre, cuenta), pts)


def _deteccion(**kw):
    d = dict(box=[100, 100, 300, 250], clase="2000", conf=0.94,
             estado="contando", frames=5, frames_necesarios=7)
    d.update(kw)
    return d


class TestUnSoloTrazo(unittest.TestCase):
    """LA garantia: un texto = un putText. Si esto sube a 2, vuelve el fantasma."""

    def test_la_etiqueta_se_dibuja_una_sola_vez(self):
        cv2 = FakeCv2()
        overlays.dibujar_detecciones(cv2, FakeFrame(), [_deteccion()], Estilo())
        self.assertEqual(len(cv2.textos), 1, cv2.textos)

    def test_con_fondo_tampoco_se_duplica(self):
        cv2 = FakeCv2()
        overlays.dibujar_detecciones(cv2, FakeFrame(), [_deteccion()],
                                     Estilo(label_fondo=0.6))
        self.assertEqual(len(cv2.textos), 1, cv2.textos)

    def test_el_hud_dibuja_una_linea_por_linea(self):
        cv2 = FakeCv2()
        overlays.dibujar_hud(cv2, FakeFrame(), ["a", "b", "c"], Estilo())
        self.assertEqual(len(cv2.textos), 3, cv2.textos)

    def test_la_etiqueta_de_la_zona_se_dibuja_una_vez(self):
        cv2 = FakeCv2()
        overlays.dibujar_zonas(cv2, FakeFrame(), [_zona()], Estilo())
        self.assertEqual(len(cv2.textos), 1, cv2.textos)

    def test_ningun_texto_se_dibuja_en_negro(self):
        """El contorno viejo se delataba asi: un trazo (0,0,0) igual al de color."""
        cv2 = FakeCv2()
        est = Estilo(label_fondo=0.6)
        overlays.dibujar_zonas(cv2, FakeFrame(), [_zona()], est)
        overlays.dibujar_detecciones(cv2, FakeFrame(), [_deteccion()], est)
        overlays.dibujar_hud(cv2, FakeFrame(), ["x"], est)
        negros = [t for t in cv2.textos if t[2] == (0, 0, 0)]
        self.assertEqual(negros, [])


class TestQueDice(unittest.TestCase):

    def test_el_valor_va_con_signo_y_puntos(self):
        cv2 = FakeCv2()
        overlays.dibujar_detecciones(cv2, FakeFrame(), [_deteccion()], Estilo())
        self.assertIn("$2.000", cv2.textos[0][0])

    def test_contando_muestra_el_contador(self):
        cv2 = FakeCv2()
        overlays.dibujar_detecciones(cv2, FakeFrame(), [_deteccion()], Estilo())
        self.assertIn("5/7", cv2.textos[0][0])

    def test_contado_no_muestra_el_contador(self):
        """Ya llego: el numero deja de aportar y solo agrega ruido."""
        cv2 = FakeCv2()
        overlays.dibujar_detecciones(cv2, FakeFrame(),
                                     [_deteccion(estado="contado")], Estilo())
        self.assertNotIn("/", cv2.textos[0][0])

    def test_cada_estado_usa_su_color(self):
        est = Estilo()
        for estado, esperado in (("contando", est.color_contando),
                                 ("contado", est.color_contado),
                                 ("fallido", est.color_fallido)):
            cv2 = FakeCv2()
            overlays.dibujar_detecciones(cv2, FakeFrame(),
                                         [_deteccion(estado=estado)], est)
            self.assertEqual(cv2.rects[0][2], tuple(esperado), estado)

    def test_show_label_en_false_no_escribe_nada(self):
        cv2 = FakeCv2()
        overlays.dibujar_detecciones(cv2, FakeFrame(), [_deteccion()],
                                     Estilo(show_label=False))
        self.assertEqual(cv2.textos, [])
        self.assertEqual(len(cv2.rects), 1)      # la caja si se dibuja


if __name__ == "__main__":
    unittest.main()


class TestZonas(unittest.TestCase):

    def test_sin_zonas_no_dibuja_nada(self):
        cv2 = FakeCv2()
        overlays.dibujar_zonas(cv2, FakeFrame(), [], Estilo())
        self.assertEqual(cv2.poligonos, [])
        self.assertEqual(cv2.textos, [])

    def test_cada_zona_dibuja_su_contorno_y_su_nombre(self):
        cv2 = FakeCv2()
        overlays.dibujar_zonas(cv2, FakeFrame(),
                               [_zona("izquierda"), _zona("derecha")], Estilo())
        self.assertEqual(len(cv2.poligonos), 2)
        self.assertEqual([t[0] for t in cv2.textos], ["izquierda", "derecha"])

    def test_el_oscurecido_recorta_TODAS_las_zonas_de_una_vez(self):
        """Con dos zonas, oscurecer dos veces dejaria la interseccion el doble
        de oscura y mentiria sobre donde se cuenta."""
        cv2 = FakeCv2()
        overlays.dibujar_zonas(cv2, FakeFrame(),
                               [_zona("a"), _zona("b")], Estilo())
        self.assertEqual(len(cv2.rellenos), 2)     # dos recortes, UNA mascara

    def test_una_zona_apagada_se_dibuja_pero_no_se_recorta(self):
        """Se tiene que ver que esta ahi, y tiene que verse que no cuenta."""
        cv2 = FakeCv2()
        overlays.dibujar_zonas(cv2, FakeFrame(),
                               [_zona("apagada", cuenta=False)], Estilo())
        self.assertEqual(len(cv2.poligonos), 1)
        self.assertEqual(cv2.rellenos, [])

    def test_un_poligono_de_dos_puntos_se_ignora(self):
        cv2 = FakeCv2()
        overlays.dibujar_zonas(cv2, FakeFrame(),
                               [_zona("rota", [(1, 1), (2, 2)])], Estilo())
        self.assertEqual(cv2.poligonos, [])

    def test_sin_oscurecido_igual_se_dibuja_el_contorno(self):
        cv2 = FakeCv2()
        overlays.dibujar_zonas(cv2, FakeFrame(), [_zona()],
                               Estilo(zone_dim_outside=0.0))
        self.assertEqual(cv2.rellenos, [])
        self.assertEqual(len(cv2.poligonos), 1)


class TestLaLineaNoTapaElCuadro(unittest.TestCase):
    """En gesto y en track no hay linea que mirar: cruzar el video con una
    diagonal verde es taparlo con algo que no significa nada. Se dibujaba
    siempre porque la linea se calibraba mirando el video, y eso ya no pasa."""

    def _run_py(self):
        import os
        ruta = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "run.py")
        with open(ruta, encoding="utf-8") as fh:
            return fh.read()

    def test_solo_se_dibuja_en_modo_linea(self):
        texto = self._run_py()
        i = texto.find("overlays.dibujar_linea(")
        self.assertNotEqual(i, -1, "no encontre el dibujo de la linea")
        self.assertIn("if modo_linea:", texto[max(0, i - 500):i],
                      "dibujar_linea no esta adentro de un `if modo_linea:`")


def _mano(cx=0.3, cy=0.5, r=0.05):
    """Veintiun puntos alrededor de (cx, cy): lo que devuelve mediapipe."""
    from manos import Mano
    return Mano([(cx + (i % 5) * r / 4.0, cy + (i // 5) * r / 4.0)
                 for i in range(21)])


class TestLasManosSeVen(unittest.TestCase):
    """El esqueleto no es decoracion. Es la unica forma de mirar un conteo por
    gesto y entender por que conto: una mano mal detectada se ve de una, y un
    rol al reves tambien. Sin esto el modo gesto suma billetes y no se deja
    revisar."""

    def setUp(self):
        self.cv2 = FakeCv2()
        self.frame = FakeFrame()

    def test_se_dibujan_los_huesos_de_las_DOS_manos(self):
        overlays.dibujar_manos(self.cv2, self.frame, _mano(0.3), _mano(0.6))
        self.assertGreaterEqual(len(self.cv2.lineas), 2 * len(overlays.HUESOS))

    def test_solo_la_mano_que_CUENTA_lleva_las_puntas_marcadas(self):
        """La punta del dedo es lo que toca el billete y desde donde se mide
        todo; marcarlas en las dos seria decir que las dos deciden."""
        overlays.dibujar_manos(self.cv2, self.frame, _mano(0.3), _mano(0.6))
        self.assertEqual(len(self.cv2.circulos), len(overlays.PUNTAS_MANO))

    def test_la_mano_que_cuenta_se_dibuja_mas_gruesa_que_la_que_sostiene(self):
        overlays.dibujar_manos(self.cv2, self.frame, _mano(0.3), _mano(0.6))
        grosores = {g for _p1, _p2, _c, g in self.cv2.lineas}
        self.assertEqual(grosores, {1, 2})

    def test_la_distancia_se_escribe_en_radios(self):
        """Es el numero exacto contra el que se compara el umbral. Poder leerlo
        en el video es lo que deja elegir el umbral mirando en vez de
        adivinando."""
        overlays.dibujar_manos(self.cv2, self.frame, _mano(0.3), _mano(0.6),
                               distancia=0.42)
        self.assertIn("0.42", [x[0] for x in self.cv2.textos])

    def test_sin_dos_manos_no_se_escribe_una_distancia(self):
        overlays.dibujar_manos(self.cv2, self.frame, _mano(0.3), None,
                               distancia=0.42)
        self.assertEqual(self.cv2.textos, [])

    def test_agarrando_cambia_el_color_de_la_mano_que_cuenta(self):
        """Que el gesto este disparado tiene que verse sin leer el HUD."""
        estilo = Estilo()
        suelta, agarra = FakeCv2(), FakeCv2()
        overlays.dibujar_manos(suelta, self.frame, _mano(0.3), _mano(0.6),
                               estilo, agarrando=False)
        overlays.dibujar_manos(agarra, self.frame, _mano(0.3), _mano(0.6),
                               estilo, agarrando=True)
        self.assertNotEqual({c for _a, _b, c, g in suelta.lineas if g == 2},
                            {c for _a, _b, c, g in agarra.lineas if g == 2})

    def test_una_mano_invalida_no_se_dibuja(self):
        from manos import Mano
        overlays.dibujar_manos(self.cv2, self.frame, Mano([]), _mano(0.6))
        self.assertLessEqual(len(self.cv2.lineas), len(overlays.HUESOS))


class TestRunPyDibujaLasManos(unittest.TestCase):
    """`dibujar_manos` estaba escrita, probada y nadie la llamaba. El video
    mostraba las cajas y ninguna mano, que es justo lo que hay que mirar."""

    def _run_py(self):
        ruta = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "run.py")
        with open(ruta, encoding="utf-8") as fh:
            return fh.read()

    def test_run_py_la_llama(self):
        import ast
        for nodo in ast.walk(ast.parse(self._run_py())):
            if (isinstance(nodo, ast.Call)
                    and isinstance(nodo.func, ast.Attribute)
                    and nodo.func.attr == "dibujar_manos"):
                nombres = {getattr(a, "attr", None) for a in nodo.args}
                self.assertIn("sostiene", nombres)
                self.assertIn("cuenta", nombres)
                return
        self.fail("run.py no dibuja las manos: el video queda sin esqueleto")
