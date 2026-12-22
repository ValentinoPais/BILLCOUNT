"""
Tests del conteo por ZONA: un billete es una ENTRADA.

La diferencia con la linea es que una zona no tiene sentido que errarle. La
diferencia con el modo track es que la identidad solo tiene que durar de un
frame al siguiente.

Lo que se prueba, en orden de importancia:
  1. entrar cuenta, estar adentro no;
  2. lo que aparece YA adentro no cuenta nunca;
  3. un billete quieto en el borde no cuenta veinte veces.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.zona import ContadorPorZona                            # noqa: E402


class ZonaFalsa:
    """Cuenta adentro de un rectangulo. Es lo unico que el contador le pide al
    ZoneConfig de verdad."""

    def __init__(self, x1=0.4, y1=0.4, x2=0.8, y2=0.8):
        self.caja = (x1, y1, x2, y2)
        self.hay_zonas = True

    def cuenta(self, x, y):
        x1, y1, x2, y2 = self.caja
        return x1 <= x <= x2 and y1 <= y <= y2


def obs(cx, cy, clase="500", track=1, conf=0.9):
    return (track, clase, conf, None, (cx, cy), (0.10, 0.05), None)


def camino(*puntos, paso=0.08):
    """Un recorrido CONTINUO entre los puntos dados.

    Los saltos importan: el contador asocia cada deteccion con la mas cercana
    del frame anterior y a mas de 0,25 de cuadro deja de asociarlas -- que es lo
    correcto, porque a esa velocidad ya no se puede saber si es la misma. Un
    test que teletransporta el billete no prueba el contador, prueba el salto."""
    salida = [puntos[0]]
    for destino in puntos[1:]:
        while True:
            x, y = salida[-1]
            dx, dy = destino[0] - x, destino[1] - y
            d = (dx * dx + dy * dy) ** 0.5
            if d <= paso:
                salida.append(destino)
                break
            salida.append((x + dx / d * paso, y + dy / d * paso))
    return salida


class TestUnaEntradaEsUnBillete(unittest.TestCase):

    def setUp(self):
        self.contados = []
        self.c = ContadorPorZona(ZonaFalsa(), on_close=self.contados.append)

    def _correr(self, camino):
        for n, (x, y) in enumerate(camino):
            self.c.update([obs(x, y)], frame_no=n, t_sec=n / 30.0)
        self.c.flush()

    def test_entrar_cuenta_una_sola_vez(self):
        """Once frames adentro son un billete, no once."""
        self._correr(camino((0.1, 0.6), (0.5, 0.6))
                     + [(0.5 + i * 0.01, 0.6) for i in range(11)])
        self.assertEqual(len(self.contados), 1)
        self.assertEqual(self.c.entradas, 1)

    def test_entrar_dos_veces_son_dos_billetes(self):
        self._correr(camino((0.1, 0.6), (0.6, 0.6), (0.1, 0.6), (0.6, 0.6)))
        self.assertEqual(self.c.entradas, 2)

    def test_lo_que_APARECE_adentro_no_cuenta(self):
        """Un billete que ya estaba sobre la mesa, o que se destapa cuando una
        mano se corre, no entro: estaba. Contarlo hace que el total suba solo
        cada vez que alguien pasa la mano por encima."""
        self._correr([(0.5, 0.6)] * 8)
        self.assertEqual(self.c.entradas, 0)
        self.assertEqual(self.contados, [])

    def test_quedarse_quieto_en_el_borde_no_cuenta_veinte_veces(self):
        """Un pixel de temblor sobre el borde no es un billete nuevo."""
        borde = 0.4
        camino = []
        for i in range(20):
            camino.append((borde + (0.001 if i % 2 else -0.001), 0.6))
        self._correr(camino)
        self.assertLessEqual(self.c.entradas, 1)

    def test_salir_y_volver_despues_de_un_frame_no_alcanza(self):
        """Hace falta haber estado afuera de verdad, no un parpadeo."""
        self._correr(camino((0.1, 0.6), (0.45, 0.6))
                     + [(0.39, 0.6), (0.45, 0.6)])
        self.assertEqual(self.c.entradas, 1)


class TestLaDenominacionSaleDeLosVotos(unittest.TestCase):

    def test_votan_tambien_los_frames_ANTERIORES_a_la_entrada(self):
        """Antes de entrar el billete se ve mejor: todavia no lo tapa la mano
        que lo empuja."""
        contados = []
        c = ContadorPorZona(ZonaFalsa(), on_close=contados.append)
        fuera = camino((0.1, 0.6), (0.32, 0.6))
        for n, (x, y) in enumerate(fuera):
            c.update([obs(x, y, clase="1000")], frame_no=n)
        c.update([obs(0.42, 0.6, clase="500")], frame_no=100)
        c.flush()
        self.assertEqual(len(contados), 1)
        self.assertEqual(contados[0]["denom_code"], "1000")

    def test_un_voto_flojo_se_cuenta_igual_y_queda_marcado(self):
        """El voto sale de los frames de AFUERA mas el de la entrada. Si el
        detector dudo alla afuera, el billete se cuenta igual y queda marcado:
        que no se sepa cuanto vale no quiere decir que no este."""
        contados = []
        c = ContadorPorZona(ZonaFalsa(), on_close=contados.append)
        previos = camino((0.1, 0.6), (0.32, 0.6))
        for n, (x, y) in enumerate(previos):
            c.update([obs(x, y, clase="1000" if n % 2 else "500")], frame_no=n)
        c.update([obs(0.42, 0.6, clase="500")], frame_no=100)
        c.flush()
        self.assertEqual(len(contados), 1)
        self.assertEqual(contados[0]["status_code"], "doubtful")
        self.assertEqual(c.dudosos_por_voto, 1)


class TestLaSuperficieQueRunPyLePide(unittest.TestCase):
    """run.py elige el agregador segun el modo y despues le pide los contadores
    sin volver a preguntar cual eligio. Un atributo que falte mata al detector
    en el frame 20 de CADA corrida, y en silencio."""

    def test_tiene_los_mismos_atributos_que_los_otros_modos(self):
        from src.gesto import ContadorPorGesto
        c = ContadorPorZona(ZonaFalsa())
        g = ContadorPorGesto()
        for nombre in ("update", "flush", "open_tracks", "tracks_abiertos",
                       "dudosos_por_voto", "fragmentos_descartados",
                       "parpadeos", "estados"):
            self.assertTrue(hasattr(c, nombre), "falta %s" % nombre)
            self.assertTrue(hasattr(g, nombre), "falta %s en gesto" % nombre)

    def test_un_estado_por_deteccion_para_poder_dibujar(self):
        c = ContadorPorZona(ZonaFalsa())
        c.update([obs(0.1, 0.6), obs(0.5, 0.6, track=2), obs(0.9, 0.9, track=3)])
        self.assertEqual(len(c.estados), 3)


class TestContarYDecidirQueEsSonDosCosas(unittest.TestCase):
    """La entrada decide CUANDO y que se cuenta UNA vez; los frames de alrededor
    deciden QUE es. Mezclar las dos preguntas fue lo que hizo que el modo track
    contara de mas."""

    def _afuera(self, c):
        for n, (x, y) in enumerate(camino((0.1, 0.6), (0.32, 0.6))):
            self.assertEqual(c.update([obs(x, y)], frame_no=n), [])

    def test_el_contador_sube_en_el_frame_de_la_entrada(self):
        """Aunque la fila salga despues: `entradas` es el numero que tiene que
        coincidir con los billetes que la persona paso por la zona."""
        c = ContadorPorZona(ZonaFalsa(), ventana_posterior=3)
        self._afuera(c)
        c.update([obs(0.42, 0.6)], frame_no=50)
        self.assertEqual(c.entradas, 1)

    def test_la_fila_sale_despues_de_la_ventana(self):
        c = ContadorPorZona(ZonaFalsa(), ventana_posterior=3)
        self._afuera(c)
        salidas = [len(c.update([obs(0.42 + n * 0.01, 0.6)], frame_no=50 + n))
                   for n in range(5)]
        self.assertEqual(salidas, [0, 0, 0, 1, 0])

    def test_con_ventana_cero_sale_en_el_acto(self):
        c = ContadorPorZona(ZonaFalsa(), ventana_posterior=0)
        self._afuera(c)
        self.assertEqual(len(c.update([obs(0.42, 0.6)], frame_no=50)), 1)

    def test_los_frames_de_DESPUES_votan(self):
        """Es todo el punto: el frame de la entrada es el mas movido, y el
        modelo se equivoca justo ahi."""
        contados = []
        c = ContadorPorZona(ZonaFalsa(), on_close=contados.append,
                            ventana_previa=1, ventana_posterior=4)
        for n, (x, y) in enumerate(camino((0.1, 0.6), (0.32, 0.6))):
            c.update([obs(x, y, clase="2000")], frame_no=n)
        c.update([obs(0.42, 0.6, clase="10000")], frame_no=50)   # el movido
        for n in range(4):
            c.update([obs(0.44 + n * 0.01, 0.6, clase="2000")], frame_no=51 + n)
        c.flush()
        self.assertEqual(len(contados), 1)
        self.assertEqual(contados[0]["denom_code"], "2000")

    def test_pasada_la_ventana_ya_no_se_mira_nada(self):
        """La excepcion de mirar adentro es acotada a proposito: si el billete
        se confunde diez frames despues, ya no puede cambiar nada."""
        contados = []
        c = ContadorPorZona(ZonaFalsa(), on_close=contados.append,
                            ventana_posterior=2)
        for n, (x, y) in enumerate(camino((0.1, 0.6), (0.32, 0.6))):
            c.update([obs(x, y, clase="500")], frame_no=n)
        c.update([obs(0.42, 0.6, clase="500")], frame_no=50)
        for n in range(12):
            c.update([obs(0.44 + n * 0.01, 0.6, clase="10000")], frame_no=51 + n)
        c.flush()
        self.assertEqual(len(contados), 1)
        self.assertEqual(contados[0]["denom_code"], "500")
        self.assertEqual(c.entradas, 1)

    def test_quedarse_adentro_no_vuelve_a_contar(self):
        c = ContadorPorZona(ZonaFalsa(), ventana_posterior=3)
        self._afuera(c)
        c.update([obs(0.42, 0.6)], frame_no=50)
        for n in range(30):
            c.update([obs(0.44 + n * 0.005, 0.6)], frame_no=51 + n)
        self.assertEqual(c.entradas, 1)

    def test_el_billete_sale_igual_si_desaparece_a_mitad_de_la_ventana(self):
        """Esperar a algo que ya no esta solo retrasa la fila."""
        contados = []
        c = ContadorPorZona(ZonaFalsa(), on_close=contados.append,
                            ventana_posterior=9)
        self._afuera(c)
        c.update([obs(0.42, 0.6)], frame_no=50)
        c.update([], frame_no=51)
        self.assertEqual(len(contados), 1)

    def test_y_al_terminar_el_video_tambien(self):
        contados = []
        c = ContadorPorZona(ZonaFalsa(), on_close=contados.append,
                            ventana_posterior=9)
        self._afuera(c)
        c.update([obs(0.42, 0.6)], frame_no=50)
        self.assertEqual(c.flush(), contados)
        self.assertEqual(len(contados), 1)

    def test_lo_que_pasa_ADENTRO_pasada_la_ventana_no_cambia_nada(self):
        c = ContadorPorZona(ZonaFalsa(), ventana_posterior=1)
        self._afuera(c)
        c.update([obs(0.42, 0.6)], frame_no=50)
        c.update([obs(0.44, 0.6)], frame_no=51)
        self.assertEqual(c.open_tracks, 0)

    def test_dos_billetes_que_entran_juntos_son_dos(self):
        c = ContadorPorZona(ZonaFalsa(), ventana_posterior=0)
        for n, (x, y) in enumerate(camino((0.1, 0.5), (0.32, 0.5))):
            c.update([obs(x, y, track=1), obs(x, y + 0.2, track=2)], frame_no=n)
        salidos = c.update([obs(0.42, 0.5, track=1), obs(0.42, 0.7, track=2)],
                           frame_no=50)
        self.assertEqual(len(salidos), 2)
        self.assertEqual(c.entradas, 2)

    def test_la_foto_no_se_suelta_mientras_el_billete_vota(self):
        """run.py usa `tracks_abiertos` para no soltar fotos en la barrida de
        cada 120 frames. Soltar la del billete que esta votando es perder la
        unica foto que va a tener."""
        c = ContadorPorZona(ZonaFalsa(), ventana_posterior=5)
        self._afuera(c)
        self.assertEqual(c.tracks_abiertos, [1])
        c.update([obs(0.42, 0.6)], frame_no=50)
        self.assertEqual(c.tracks_abiertos, [1])


class TestElVerdeMarcaUnSoloFrame(unittest.TestCase):
    """Verde = "acá se contó". Si se pinta también los frames en que todavía
    vota la denominación, se borra el único dato que se busca cuando uno abre
    la película: cuál fue el frame que disparó el conteo."""

    def test_solo_el_frame_de_la_entrada_dice_contado(self):
        c = ContadorPorZona(ZonaFalsa(), ventana_posterior=4)
        estados = []
        for n, (x, y) in enumerate(camino((0.1, 0.6), (0.32, 0.6))):
            c.update([obs(x, y)], frame_no=n)
            estados.append(c.estados[0])
        for n in range(5):
            c.update([obs(0.42 + n * 0.01, 0.6)], frame_no=50 + n)
            estados.append(c.estados[0])
        self.assertEqual(estados.count("contado"), 1)
        # y es justo el primero de adentro
        self.assertEqual(estados.index("contado"), len(camino((0.1, 0.6), (0.32, 0.6))))

    def test_lo_que_ya_estaba_adentro_nunca_se_pinta(self):
        c = ContadorPorZona(ZonaFalsa())
        for n in range(6):
            c.update([obs(0.5, 0.6)], frame_no=n)
            self.assertEqual(c.estados, ["contando"])


class TestElEstadoVaEnElLugarDeSuDeteccion(unittest.TestCase):
    """run.py hace `zip(detecciones, aggregator.estados)`: el estado número i
    pinta la detección número i. El contador filtra las observaciones sin
    centro antes de mirarlas — y si las saltea sin dejar su lugar, todos los
    estados que siguen se corren uno, y el verde termina sobre el billete de
    al lado.

    Hoy run.py siempre manda el centro, así que esto no se ve. Se prueba
    igual: es el mismo corrimiento que ya pasó una vez en la película, y la
    forma de que no vuelva es que el contrato esté escrito."""

    SIN_CENTRO = (9, "500", 0.9, None, None, (0.10, 0.05), None)

    def test_hay_un_estado_por_observacion_RECIBIDA(self):
        c = ContadorPorZona(ZonaFalsa())
        c.update([self.SIN_CENTRO, obs(0.1, 0.6, track=2),
                  obs(0.5, 0.6, track=3)])
        self.assertEqual(len(c.estados), 3)

    def test_el_contado_cae_en_el_indice_de_SU_deteccion(self):
        c = ContadorPorZona(ZonaFalsa())
        for n, (x, y) in enumerate(camino((0.1, 0.6), (0.32, 0.6))):
            c.update([self.SIN_CENTRO, obs(x, y, track=2)], frame_no=n)
        c.update([self.SIN_CENTRO, obs(0.45, 0.6, track=2)], frame_no=99)
        self.assertEqual(c.estados, ["contando", "contado"])
