"""
Tests del conteo por linea.

Los primeros prueban la geometria. Los que importan son los del final: los tres
casos REALES que hicieron caer el modelo anterior. Cada uno esta escrito desde
lo que pasa frente a la camara, no desde el codigo:

  * pasa una mano por encima y el track cambia de id;
  * se reordena el fajo y un billete tapado aparece como si fuera nuevo;
  * un billete se acerca a la linea, duda y se vuelve.

Con el modelo de "un track estable es un billete" los tres contaban mal. Son la
razon de existir de este modulo, asi que estan como test y no como comentario.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.geometry import cruce, lado_de_la_linea          # noqa: E402
from src.linea_cfg import Linea                           # noqa: E402
from src.lineas import ContadorPorLinea                   # noqa: E402

VERTICAL = ((0.5, 0.0), (0.5, 1.0))


class TestGeometria(unittest.TestCase):

    def test_de_que_lado_cae_un_punto(self):
        a, b = VERTICAL
        self.assertEqual(lado_de_la_linea(a, b, (0.4, 0.5)), 1)
        self.assertEqual(lado_de_la_linea(a, b, (0.6, 0.5)), -1)
        self.assertEqual(lado_de_la_linea(a, b, (0.5, 0.5)), 0)

    def test_cruzar_de_ida_y_de_vuelta_da_signos_opuestos(self):
        a, b = VERTICAL
        self.assertEqual(cruce(a, b, (0.4, 0.5), (0.6, 0.5)), -1)
        self.assertEqual(cruce(a, b, (0.6, 0.5), (0.4, 0.5)), 1)

    def test_pasar_cerca_sin_tocar_no_es_cruzar(self):
        a, b = VERTICAL
        self.assertEqual(cruce(a, b, (0.1, 0.5), (0.45, 0.5)), 0)

    def test_moverse_a_lo_largo_de_la_linea_no_es_cruzar(self):
        a, b = VERTICAL
        self.assertEqual(cruce(a, b, (0.4, 0.2), (0.4, 0.8)), 0)

    def test_se_chequea_el_SEGMENTO_y_no_la_recta_infinita(self):
        """Si no, un billete lejos de la linea pero alineado con su
        prolongacion contaria igual."""
        a, b = VERTICAL
        self.assertEqual(cruce(a, b, (0.4, 1.6), (0.6, 1.6)), 0)

    def test_un_billete_temblando_encima_de_la_linea_no_suma(self):
        """Apoyado justo sobre la linea, el centro oscila un pixel. Sin esto,
        sumaria un billete por cada temblor."""
        a, b = VERTICAL
        self.assertEqual(cruce(a, b, (0.5, 0.5), (0.5, 0.6)), 0)
        self.assertEqual(cruce(a, b, (0.5, 0.5), (0.501, 0.5)), 0)


class TestLinea(unittest.TestCase):

    def test_solo_cuenta_el_sentido_elegido(self):
        """Un billete que va y vuelve cruza dos veces: sin sentido, mover el
        fajo para atras sumaria de nuevo."""
        l = Linea(a=VERTICAL[0], b=VERTICAL[1], sentido=1)
        self.assertTrue(l.cruzo((0.6, 0.5), (0.4, 0.5)))
        self.assertFalse(l.cruzo((0.4, 0.5), (0.6, 0.5)))

    def test_el_sentido_se_puede_dar_vuelta(self):
        l = Linea(a=VERTICAL[0], b=VERTICAL[1], sentido=-1)
        self.assertTrue(l.cruzo((0.4, 0.5), (0.6, 0.5)))

    def test_sin_dibujar_no_cuenta_nada(self):
        self.assertFalse(Linea().activa)
        self.assertFalse(Linea().cruzo((0.4, 0.5), (0.6, 0.5)))
        self.assertFalse(Linea(a=(0.5, 0.5), b=(0.5, 0.5)).activa)

    def test_ida_y_vuelta_a_json(self):
        l = Linea(a=(0.2, 0.3), b=(0.8, 0.7), sentido=-1, nombre="salida")
        self.assertEqual(Linea.desde_dict(l.a_dict()).a_dict(), l.a_dict())

    def test_un_json_roto_no_rompe_nada(self):
        for basura in (None, "texto", {"a": "x"}, {"a": [1], "b": [2]}, {}):
            self.assertFalse(Linea.desde_dict(basura).activa)


def _obs(track_id, x, y, clase="500", conf=0.9, serial=None):
    return (track_id, clase, conf, serial, (x, y), (0.28, 0.12), None)


class ContadorDePrueba(ContadorPorLinea):
    """Con ventanas cortas, para que los tests sean legibles."""

    def __init__(self, **kw):
        kw.setdefault("linea", Linea(a=VERTICAL[0], b=VERTICAL[1], sentido=-1))
        kw.setdefault("ventana", 4)
        kw.setdefault("ventana_previa", 3)
        super(ContadorDePrueba, self).__init__(**kw)


def camino(desde, hasta, paso=0.06):
    """Posiciones intermedias a paso realista.

    A 12 fps un billete empujado a mano avanza unos 0,06 del cuadro por frame.
    Los tests se escriben con caminos y no con saltos porque un salto de 0,2
    entre frames no es un billete moviendose: es otro billete."""
    xs, x = [], desde
    signo = 1 if hasta >= desde else -1
    while (x - hasta) * signo < 0:
        xs.append(round(x, 4))
        x += paso * signo
    xs.append(hasta)
    return xs


class TestContar(unittest.TestCase):

    def _pasar(self, cont, track_id, xs, clase="500"):
        salidos = []
        for x in xs:
            salidos += cont.update([_obs(track_id, x, 0.5, clase)])
        return salidos

    def test_un_billete_que_cruza_se_cuenta_una_vez(self):
        c = ContadorDePrueba()
        salidos = self._pasar(c, 1, camino(0.30, 0.90))
        salidos += c.flush()
        self.assertEqual(len(salidos), 1)
        self.assertEqual(c.cruces, 1)
        self.assertEqual(salidos[0]["denom_code"], "500")

    def test_un_billete_que_NO_cruza_no_se_cuenta(self):
        c = ContadorDePrueba()
        salidos = self._pasar(c, 1, camino(0.10, 0.40) + camino(0.40, 0.10))
        salidos += c.flush()
        self.assertEqual(salidos, [])
        self.assertEqual(c.cruces, 0)

    def test_ir_y_volver_cuenta_una_sola_vez(self):
        """Cruza en el sentido bueno una vez y en el malo otra."""
        c = ContadorDePrueba()
        salidos = self._pasar(c, 1, camino(0.30, 0.70))           # cuenta
        salidos += self._pasar(c, 1, camino(0.70, 0.30))          # vuelve: no
        salidos += c.flush()
        self.assertEqual(len(salidos), 1)

    def test_dos_billetes_distintos_cuentan_dos(self):
        c = ContadorDePrueba()
        salidos = self._pasar(c, 1, camino(0.30, 0.90))
        salidos += c.flush()
        salidos += self._pasar(c, 2, camino(0.30, 0.90), "1000")
        salidos += c.flush()
        self.assertEqual(len(salidos), 2)
        self.assertEqual(sorted(b["denom_code"] for b in salidos), ["1000", "500"])

    def test_la_denominacion_se_vota_con_los_frames_de_ALREDEDOR_del_cruce(self):
        """Los frames previos tambien son votos: a menudo son los mejores,
        porque todavia no lo tapa la mano que lo empuja."""
        c = ContadorDePrueba()
        # tres frames antes del cruce diciendo 500, uno despues diciendo 1000
        c.update([_obs(1, 0.32, 0.5, "500")])
        c.update([_obs(1, 0.38, 0.5, "500")])
        c.update([_obs(1, 0.44, 0.5, "500")])
        salidos = c.update([_obs(1, 0.56, 0.5, "1000")])     # cruza
        salidos += c.flush()
        self.assertEqual(salidos[0]["denom_code"], "500")
        self.assertEqual(salidos[0]["frames_read"], 4)

    def test_un_voto_peleado_queda_dudoso(self):
        c = ContadorDePrueba(voto_minimo=0.70)
        c.update([_obs(1, 0.38, 0.5, "500")])
        c.update([_obs(1, 0.44, 0.5, "1000")])
        salidos = c.update([_obs(1, 0.56, 0.5, "500")])
        salidos += c.update([_obs(1, 0.62, 0.5, "1000")])
        salidos += c.flush()
        self.assertEqual(salidos[0]["status_code"], "doubtful")
        self.assertEqual(c.dudosos_por_voto, 1)

    def test_se_cierra_solo_al_pasar_la_ventana(self):
        c = ContadorDePrueba(ventana=3)
        salidos = self._pasar(c, 1, [0.44, 0.56])      # cruza en el 2do
        self.assertEqual(salidos, [])                   # todavia leyendo
        salidos += self._pasar(c, 1, [0.62, 0.68, 0.74])
        self.assertEqual(len(salidos), 1)

    def test_si_el_billete_desaparece_no_se_espera_al_pedo(self):
        c = ContadorDePrueba(ventana=50)
        self._pasar(c, 1, [0.44, 0.56])
        salidos = c.update([])                          # se fue de cuadro
        self.assertEqual(len(salidos), 1)

    def test_el_frame_del_cruce_queda_registrado(self):
        """Es lo que despues permite ordenar los billetes como pasaron."""
        c = ContadorDePrueba()
        self._pasar(c, 1, [0.38, 0.44, 0.56])
        salidos = c.flush()
        self.assertEqual(salidos[0]["video_frame"], 3)


class TestLosTresCasosQueRompieronElModeloAnterior(unittest.TestCase):
    """Los tres, tal cual pasan frente a la camara."""

    def test_si_cambia_el_id_MIENTRAS_espera_igual_cuenta_una_vez(self):
        """Pasa una mano por encima del fajo y ByteTrack le cambia el id al
        billete que esperaba. Con el modelo viejo eso eran dos billetes."""
        c = ContadorDePrueba()
        salidos = []
        for x in camino(0.20, 0.32):                    # esperando, id 1
            salidos += c.update([_obs(1, x, 0.5)])
        for x in camino(0.38, 0.44):                    # la mano: ahora es id 7
            salidos += c.update([_obs(7, x, 0.5)])
        for x in camino(0.50, 0.90):                    # cruza, sigue id 7
            salidos += c.update([_obs(7, x, 0.5)])
        salidos += c.flush()
        self.assertEqual(len(salidos), 1)
        self.assertEqual(c.cruces, 1)

    def test_si_cambia_el_id_JUSTO_AL_CRUZAR_igual_cuenta(self):
        """EL caso que hizo sacar los ids del camino. Con el id, la deteccion
        nueva no tiene posicion anterior contra que comparar y el cruce se
        vuelve invisible: el billete pasa y no se cuenta."""
        c = ContadorDePrueba()
        salidos = []
        for x in camino(0.20, 0.44):
            salidos += c.update([_obs(1, x, 0.5)])
        # el id cambia en el frame exacto del cruce
        for x in camino(0.50, 0.90):
            salidos += c.update([_obs(99, x, 0.5)])
        salidos += c.flush()
        self.assertEqual(len(salidos), 1)

    def test_los_votos_de_antes_del_cruce_sobreviven_al_cambio_de_id(self):
        """La historia viaja por la cadena de cercania, no por id."""
        c = ContadorDePrueba()
        for i, x in enumerate((0.32, 0.38, 0.44)):
            c.update([_obs(i + 1, x, 0.5, "500")])      # un id distinto cada vez
        salidos = c.update([_obs(77, 0.56, 0.5, "1000")])
        salidos += c.flush()
        self.assertEqual(salidos[0]["denom_code"], "500")
        self.assertEqual(salidos[0]["frames_read"], 4)

    def test_reordenar_el_fajo_no_cuenta_de_nuevo(self):
        """Se reacomoda el fajo y un billete que estaba tapado aparece con un
        id nuevo. No cruzo nada: no se cuenta."""
        c = ContadorDePrueba()
        salidos = []
        for x in camino(0.30, 0.90):                    # uno cruza de verdad
            salidos += c.update([_obs(1, x, 0.5)])
        # aparecen tres que estaban tapados, del lado de la salida, quietos
        for _ in range(8):
            salidos += c.update([_obs(11, 0.75, 0.40), _obs(12, 0.78, 0.55),
                                 _obs(13, 0.80, 0.70)])
        salidos += c.flush()
        self.assertEqual(len(salidos), 1)

    def test_un_billete_que_duda_en_la_linea_cuenta_una_vez(self):
        """Se acerca, se frena justo sobre la linea, tiembla y sigue."""
        c = ContadorDePrueba()
        salidos = []
        for x in (0.40, 0.46, 0.50, 0.50, 0.499, 0.50, 0.54, 0.60, 0.66, 0.72):
            salidos += c.update([_obs(1, x, 0.5)])
        salidos += c.flush()
        self.assertEqual(len(salidos), 1)

    def test_un_track_pegado_a_la_mesa_por_donde_pasan_dos_no_cuenta_dos(self):
        """El caso del track de 280 frames: un id que se queda quieto de un
        lado de la linea no cuenta nada, por mas que dure toda la corrida."""
        c = ContadorDePrueba()
        salidos = []
        for _ in range(100):
            salidos += c.update([_obs(9, 0.25, 0.5)])
        salidos += c.flush()
        self.assertEqual(salidos, [])


class TestEstadoParaDibujar(unittest.TestCase):
    """El estado va por INDICE de deteccion, no por id: el overlay dibuja las
    detecciones de este frame, y este modo no tiene ids en los que confiar."""

    def test_antes_de_cruzar_esta_contando(self):
        c = ContadorDePrueba()
        c.update([_obs(1, 0.3, 0.5)])
        self.assertEqual(c.estados, ["contando"])

    def test_despues_de_cruzar_esta_contado(self):
        c = ContadorDePrueba()
        c.update([_obs(1, 0.44, 0.5)])
        c.update([_obs(1, 0.56, 0.5)])
        self.assertEqual(c.estados, ["contado"])

    def test_hay_un_estado_por_deteccion(self):
        c = ContadorDePrueba()
        c.update([_obs(1, 0.3, 0.3), _obs(2, 0.3, 0.6), _obs(3, 0.9, 0.5)])
        self.assertEqual(len(c.estados), 3)


class TestAsociarPorCercania(unittest.TestCase):
    """El emparejamiento de un frame que reemplaza a los ids del tracker."""

    def test_empareja_con_la_mas_cercana(self):
        from src.lineas import asociar
        self.assertEqual(asociar([(0.52, 0.5)], [(0.50, 0.5), (0.90, 0.5)]),
                         {0: 0})

    def test_una_deteccion_lejos_no_se_empareja_con_nada(self):
        """Mas alla del salto maximo ya no es el mismo objeto, es otro que
        aparecio cerca."""
        from src.lineas import asociar
        self.assertEqual(asociar([(0.90, 0.5)], [(0.10, 0.5)]), {})

    def test_uno_a_uno_gana_la_mas_cercana(self):
        """Si dos se pelean el mismo origen, una de las dos es nueva."""
        from src.lineas import asociar
        r = asociar([(0.51, 0.5), (0.56, 0.5)], [(0.50, 0.5)])
        self.assertEqual(r, {0: 0})

    def test_sin_frame_anterior_no_hay_pares(self):
        from src.lineas import asociar
        self.assertEqual(asociar([(0.5, 0.5)], []), {})


if __name__ == "__main__":
    unittest.main()


class TestApoyadoSobreLaLinea(unittest.TestCase):
    """El caso que encontro el test anterior, aislado.

    Un billete que se apoya JUSTO sobre la linea da lado 0. Comparando solo
    contra el frame anterior, cuando sale hacia el otro lado el cambio de signo
    nunca se ve: cruzo y no se conto. Y al reves, uno quieto encima tiembla un
    pixel para cada lado y no tiene que sumar nada."""

    def _linea(self):
        return Linea(a=VERTICAL[0], b=VERTICAL[1], sentido=-1)

    def test_apoyarse_encima_y_seguir_SI_cuenta(self):
        l = self._linea()
        self.assertFalse(l.cruzo((0.45, 0.5), (0.50, 0.5)))       # llega encima
        self.assertTrue(l.cruzo((0.50, 0.5), (0.55, 0.5), lado_antes=1))

    def test_apoyarse_encima_y_VOLVER_no_cuenta(self):
        l = self._linea()
        self.assertFalse(l.cruzo((0.50, 0.5), (0.45, 0.5), lado_antes=1))

    def test_temblar_encima_no_suma_nunca(self):
        c = ContadorDePrueba()
        salidos = []
        for x in (0.45, 0.50, 0.4999, 0.50, 0.5001, 0.50, 0.4999, 0.45):
            salidos += c.update([_obs(1, x, 0.5)])
        salidos += c.flush()
        self.assertEqual(salidos, [])
        self.assertEqual(c.cruces, 0)

    def test_rodear_la_punta_de_la_linea_no_es_cruzar(self):
        """Cambia de lado pero por afuera del segmento."""
        l = Linea(a=(0.5, 0.3), b=(0.5, 0.7), sentido=-1)
        self.assertFalse(l.cruzo((0.4, 0.9), (0.6, 0.9)))


class TestLosDosAgregadoresSonIntercambiables(unittest.TestCase):
    """run.py elige el agregador por el modo y después le pide los contadores
    sin volver a preguntar cuál eligió. Es lo razonable —son dos maneras de
    contar lo mismo— pero significa que los dos tienen que contestar lo mismo.

    Esto no es teoría. `ContadorPorLinea` no tenía `fragmentos_descartados` ni
    `parpadeos`, y el escritor de `status.json` los pide una vez por segundo sin
    mirar el modo: el detector reventaba con un AttributeError al segundo de
    arrancar, en CADA corrida en modo línea. Y como un error no atrapado no pasa
    por el logger, el log mostraba la corrida empezando y la sesión cerrándose
    por el `finally`, sin una sola línea de por qué. Desde afuera parecía que el
    conteo de billetes se apagaba solo."""

    # Lo que run.py le pide al agregador, sin importar el modo.
    QUE_PIDE_RUN = ["update", "flush", "open_tracks", "tracks_abiertos",
                    "dudosos_por_voto", "fragmentos_descartados", "parpadeos"]

    def _los_dos(self):
        from src.bills import BillAggregator
        return [BillAggregator(),
                ContadorPorLinea(Linea(a=(0.5, 0.0), b=(0.5, 1.0), sentido=1))]

    def test_los_dos_contestan_todo_lo_que_run_pide(self):
        for agg in self._los_dos():
            for nombre in self.QUE_PIDE_RUN:
                self.assertTrue(hasattr(agg, nombre),
                                "%s no tiene %s" % (type(agg).__name__, nombre))

    def test_los_contadores_arrancan_en_cero_y_son_numeros(self):
        for agg in self._los_dos():
            for nombre in ("open_tracks", "dudosos_por_voto",
                           "fragmentos_descartados", "parpadeos"):
                valor = getattr(agg, nombre)
                self.assertIsInstance(valor, int,
                                      "%s.%s no es un numero" % (type(agg).__name__, nombre))
                self.assertEqual(valor, 0)

    def test_por_linea_no_inventa_fragmentos_ni_parpadeos(self):
        """Existen en cero, y siguen en cero después de contar de verdad.

        Un fragmento es «el mismo billete con dos ids» y un parpadeo es «un
        track más corto que el umbral»: los dos son problemas de identidad
        sostenida en el tiempo, y la línea no sostiene identidad en el tiempo."""
        c = ContadorDePrueba()
        for x in camino(0.35, 0.65):
            c.update([_obs(1, x, 0.5)])
        c.flush()
        self.assertEqual(c.cruces, 1)
        self.assertEqual(c.fragmentos_descartados, 0)
        self.assertEqual(c.parpadeos, 0)


class TestElEstadoVaEnElLugarDeSuDeteccion(unittest.TestCase):
    """Mismo contrato que en zona: run.py hace `zip(detecciones, estados)` y
    el estado número i pinta la detección número i. Una observación sin centro
    que se saltee sin dejar su lugar corre todos los estados que siguen, y el
    verde termina sobre el billete de al lado."""

    SIN_CENTRO = (9, "500", 0.9, None, None, (0.28, 0.12), None)

    def test_hay_un_estado_por_observacion_RECIBIDA(self):
        c = ContadorDePrueba()
        c.update([self.SIN_CENTRO, _obs(2, 0.35, 0.5), _obs(3, 0.65, 0.5)])
        self.assertEqual(len(c.estados), 3)

    def test_el_contado_cae_en_el_indice_de_SU_deteccion(self):
        c = ContadorDePrueba()
        vistos = []
        for x in camino(0.35, 0.65):
            c.update([self.SIN_CENTRO, _obs(2, x, 0.5)])
            vistos.append(list(c.estados))
        self.assertTrue(any(e[1] == "contado" for e in vistos),
                        "el billete nunca cruzo")
        self.assertTrue(all(e[0] == "contando" for e in vistos),
                        "el verde cayo sobre la detección de al lado")
