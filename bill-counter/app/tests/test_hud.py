"""
El HUD de cada modo solo puede pedirle al agregador lo que ese agregador tiene.

Por que existe este test. El HUD era una cadena de ternarios --
`A if modo_linea else B if modo_zona else C if modo_gesto else D` -- y al
agregar un modo las condiciones quedaron corridas un lugar: en modo zona se
armaban las lineas del modo gesto, que le piden `aggregator.gesto` a un contador
que no lo tiene. Eso es un AttributeError por frame en el unico modo nuevo, y
como el detector venia cortandose antes por otro motivo, no se vio.

Se lee el ARBOL de run.py y no se corre el loop: para correrlo harian falta
YOLO, un video y una base. Lo que se quiere asegurar no es que dibuje bonito,
es que cada rama le pida a su agregador cosas que existen.
"""
import ast
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.bills import BillAggregator                            # noqa: E402
from src.gesto import ContadorPorGesto                          # noqa: E402
from src.lineas import ContadorPorLinea                         # noqa: E402
from src.linea_cfg import Linea                                 # noqa: E402
from src.zona import ContadorPorZona                            # noqa: E402


class ZonaFalsa:
    hay_zonas = True

    def cuenta(self, x, y):
        return True


def agregadores():
    return {"modo_linea": ContadorPorLinea(Linea()),
            "modo_zona": ContadorPorZona(ZonaFalsa()),
            "modo_gesto": ContadorPorGesto(),
            None: BillAggregator()}


def _run_py():
    ruta = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "run.py")
    with open(ruta, encoding="utf-8") as fh:
        return fh.read()


def _banderas(prueba):
    """Los `modo_*` que aparecen en la condicion de una rama."""
    return {n.id for n in ast.walk(prueba)
            if isinstance(n, ast.Name) and n.id.startswith("modo_")}


def _ramas_del_hud(arbol):
    """(banderas, [atributos de aggregator]) de cada rama que arma `hud`."""
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, ast.If):
            continue
        if not _asigna_hud(nodo):
            continue
        yield from _recorrer(nodo)
        return
    raise AssertionError("no encontre el if que arma el HUD en run.py")


def _asigna_hud(nodo):
    return any(isinstance(s, ast.Assign) and getattr(s.targets[0], "id", "") == "hud"
               for s in nodo.body)


def _recorrer(nodo):
    yield _banderas(nodo.test), _atributos(nodo.body)
    for otro in nodo.orelse:
        if isinstance(otro, ast.If):
            yield from _recorrer(otro)
        else:
            yield set(), _atributos(nodo.orelse)
            return


def _atributos(cuerpo):
    salida = []
    for s in cuerpo:
        for n in ast.walk(s):
            if (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                    and n.value.id == "aggregator"):
                salida.append(n.attr)
    return salida


class TestCadaRamaLePideALoSuyo(unittest.TestCase):

    def test_todas_las_ramas_existen_en_su_agregador(self):
        ramas = list(_ramas_del_hud(ast.parse(_run_py())))
        self.assertGreaterEqual(len(ramas), 4, "faltan ramas del HUD")
        conocidos = agregadores()
        for banderas, atributos in ramas:
            propias = banderas & set(conocidos)
            clave = propias.pop() if propias else None
            agg = conocidos[clave]
            for attr in atributos:
                self.assertTrue(
                    hasattr(agg, attr),
                    "la rama %s le pide `aggregator.%s` a %s, que no lo tiene"
                    % (clave or "track", attr, type(agg).__name__))

    def test_hay_una_rama_por_modo(self):
        vistas = set()
        for banderas, _a in _ramas_del_hud(ast.parse(_run_py())):
            vistas |= banderas
        self.assertEqual(vistas, {"modo_linea", "modo_zona", "modo_gesto"})


class TestSinZonaElDetectorNoSeCorta(unittest.TestCase):
    """La zona se dibuja ARRIBA DEL PREVIEW, y el preview lo publica el mismo
    proceso. Cortar la corrida por falta de zona cierra la puerta desde adentro:
    sin preview no se puede dibujar, y sin zona no hay preview."""

    def test_el_modo_zona_avisa_pero_no_aborta(self):
        texto = _run_py()
        i = texto.find("MODO ZONA SIN NINGUNA ZONA")
        self.assertNotEqual(i, -1, "no encontre el aviso del modo zona")
        bloque = texto[i:i + 700]
        self.assertNotIn("_abortar", bloque,
                         "el modo zona aborta: sin preview no se puede dibujar "
                         "la zona, y sin zona no hay preview")

    def test_los_otros_modos_SI_abortan(self):
        """Ahi no hay nada que se pueda arreglar desde la interfaz mientras
        corre: el modelo de manos no se dibuja."""
        texto = _run_py()
        for aviso in ("MODO GESTO SIN DETECTOR DE MANOS",
                      "MODO LINEA SIN LINEA DIBUJADA"):
            i = texto.find(aviso)
            self.assertNotEqual(i, -1, "no encontre %r" % aviso)
            self.assertIn("_abortar", texto[i:i + 700], aviso)
