"""
Tests de la logica que convierte tracks en billetes.

No necesitan cv2, torch ni base de datos: corren en cualquier Python.
    cd bill-counter/app && python -m unittest discover tests
"""
import unittest

from src.bills import BillAggregator, serial_consensus


class TestSerialConsensus(unittest.TestCase):

    def test_mayoria_simple_gana(self):
        """Dos lecturas iguales contra una distinta: gana la mayoria."""
        text, conf, ok = serial_consensus(
            [("AB12345", 0.9), ("AB12345", 0.9), ("AB12349", 0.8)])
        self.assertEqual(text, "AB12345")
        self.assertTrue(ok)
        self.assertAlmostEqual(conf, (0.9 + 0.9 + 0.8) / 3)

    def test_empate_no_alcanza_el_umbral(self):
        """50/50 no es consenso: sale marcado para revision, no se inventa."""
        text, _conf, ok = serial_consensus([("AB12345", 0.9), ("AB99945", 0.9)])
        self.assertFalse(ok)
        self.assertIsNotNone(text)   # igual devuelve algo, pero NO como bueno

    def test_largo_distinto_no_contamina(self):
        """Una lectura parcial no desalinea las columnas de las buenas."""
        text, _conf, ok = serial_consensus(
            [("AB12345", 0.9), ("AB12345", 0.9), ("AB12", 0.4)])
        self.assertEqual(text, "AB12345")
        self.assertTrue(ok)

    def test_sin_lecturas(self):
        self.assertEqual(serial_consensus([]), (None, None, False))

    def test_solo_lecturas_vacias(self):
        self.assertEqual(serial_consensus([(None, 0.5), ("", 0.5)]), (None, None, False))


class TestBillAggregator(unittest.TestCase):

    def _run(self, agg, frames):
        """Corre una lista de listas de observaciones y devuelve los billetes emitidos."""
        out = []
        for obs in frames:
            out.extend(agg.update(obs))
        return out

    def test_un_track_es_un_billete(self):
        """El mismo track visto 6 frames sale UNA vez, no 6."""
        emitted = []
        agg = BillAggregator(min_frames=2, close_after=3, on_close=emitted.append)
        visto = [[(1, "ars_1000", 0.9, ("AB12345", 0.9))]] * 6
        ausente = [[]] * 4
        self._run(agg, visto + ausente)
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0]["denom_code"], "ars_1000")
        self.assertEqual(emitted[0]["serial_text"], "AB12345")
        self.assertEqual(emitted[0]["status_code"], "ok")
        self.assertEqual(emitted[0]["frames_read"], 6)

    def test_parpadeo_no_cuenta(self):
        """Una deteccion espuria de 1 frame no es un billete."""
        emitted = []
        agg = BillAggregator(min_frames=5, close_after=2, on_close=emitted.append)
        self._run(agg, [[(9, "ars_100", 0.5, None)]] + [[]] * 4)
        self.assertEqual(emitted, [])

    def test_track_cerrado_no_se_re_emite(self):
        """Si el mismo id reaparece despues de cerrado, NO se cuenta de nuevo."""
        emitted = []
        agg = BillAggregator(min_frames=2, close_after=2, on_close=emitted.append)
        self._run(agg, [[(1, "ars_500", 0.9, None)]] * 3 + [[]] * 3
                       + [[(1, "ars_500", 0.9, None)]] * 3 + [[]] * 3)
        self.assertEqual(len(emitted), 1)

    def test_denominacion_por_mayoria(self):
        """Un frame mal clasificado no cambia la denominacion del billete."""
        emitted = []
        agg = BillAggregator(min_frames=2, close_after=2, on_close=emitted.append)
        frames = ([[(1, "ars_10000", 0.9, None)]] * 5
                  + [[(1, "ars_1000", 0.4, None)]]
                  + [[]] * 3)
        self._run(agg, frames)
        self.assertEqual(emitted[0]["denom_code"], "ars_10000")

    def test_sin_serie_queda_ilegible(self):
        """Con el lector stub el billete se cuenta igual, marcado como ilegible."""
        emitted = []
        agg = BillAggregator(min_frames=2, close_after=2, on_close=emitted.append)
        self._run(agg, [[(1, "ars_2000", 0.9, (None, None))]] * 4 + [[]] * 3)
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0]["status_code"], "unreadable")
        self.assertIsNone(emitted[0]["serial_text"])

    def test_serie_dudosa_no_pasa_por_buena(self):
        """Lecturas que no llegan al consenso salen 'doubtful', no 'ok'."""
        emitted = []
        agg = BillAggregator(min_frames=2, close_after=2, on_close=emitted.append)
        frames = [[(1, "ars_1000", 0.9, ("AB12345", 0.9))],
                  [(1, "ars_1000", 0.9, ("XY98765", 0.9))]] + [[]] * 3
        self._run(agg, frames)
        self.assertEqual(emitted[0]["status_code"], "doubtful")

    def test_flush_cierra_lo_abierto(self):
        """Al terminar el video, los tracks abiertos son billetes reales: no se pierden."""
        emitted = []
        agg = BillAggregator(min_frames=2, close_after=99, on_close=emitted.append)
        self._run(agg, [[(1, "ars_1000", 0.9, None)]] * 5)
        self.assertEqual(emitted, [])        # todavia abierto
        agg.flush()
        self.assertEqual(len(emitted), 1)

    def test_varios_billetes_a_la_vez(self):
        """Dos billetes simultaneos en cuadro son dos filas, cada una con su clase."""
        emitted = []
        agg = BillAggregator(min_frames=2, close_after=2, on_close=emitted.append)
        frames = [[(1, "ars_1000", 0.9, None), (2, "ars_10000", 0.9, None)]] * 4 + [[]] * 3
        self._run(agg, frames)
        self.assertEqual(len(emitted), 2)
        self.assertEqual({b["denom_code"] for b in emitted}, {"ars_1000", "ars_10000"})


if __name__ == "__main__":
    unittest.main()


class TestDescarteDeFragmentos(unittest.TestCase):
    """La defensa que reemplaza al umbral global: se decide por billete."""

    def _armar(self, **kw):
        emitidos = []
        kw.setdefault("min_frames", 2)
        kw.setdefault("close_after", 2)
        agg = BillAggregator(on_close=emitidos.append, **kw)
        return emitidos, agg

    def test_track_corto_encima_de_uno_largo_se_descarta(self):
        """El caso real: el mismo billete con dos ids de ByteTrack a la vez."""
        emitidos, agg = self._armar()
        for i in range(20):
            obs = [(1, "500", 0.9, None, (0.30, 0.50))]
            if 10 <= i < 14:                      # el fragmento aparece en el medio
                obs.append((2, "500", 0.7, None, (0.31, 0.51)))
            agg.update(obs)
        agg.update([])
        agg.update([])
        agg.update([])
        self.assertEqual(len(emitidos), 1)
        self.assertEqual(emitidos[0]["track_ref"], 1)
        self.assertEqual(agg.fragmentos_descartados, 1)

    def test_dos_billetes_iguales_separados_se_cuentan_los_dos(self):
        """Cinco $500 en la mesa no son cuatro fragmentos."""
        emitidos, agg = self._armar()
        for _ in range(10):
            agg.update([(i, "500", 0.9, None, (0.1 + i * 0.2, 0.5)) for i in range(5)])
        for _ in range(3):
            agg.update([])
        self.assertEqual(len(emitidos), 5)
        self.assertEqual(agg.fragmentos_descartados, 0)

    def test_distinta_denominacion_en_el_mismo_lugar_no_es_fragmento(self):
        """Dos billetes apilados: distinto valor, misma posición."""
        emitidos, agg = self._armar()
        for _ in range(10):
            agg.update([(1, "500", 0.9, None, (0.3, 0.5)),
                        (2, "1000", 0.9, None, (0.3, 0.5))])
        for _ in range(3):
            agg.update([])
        self.assertEqual(len(emitidos), 2)

    def test_billete_nuevo_en_el_lugar_de_uno_que_ya_se_fue(self):
        """El flujo de bandeja: se apoya, se cuenta, se saca, se apoya otro."""
        emitidos, agg = self._armar()
        for _ in range(10):
            agg.update([(1, "500", 0.9, None, (0.3, 0.5))])
        for _ in range(3):
            agg.update([])                        # el primero se cierra
        for _ in range(10):
            agg.update([(2, "500", 0.9, None, (0.3, 0.5))])   # otro en el mismo lugar
        for _ in range(3):
            agg.update([])
        self.assertEqual(len(emitidos), 2)
        self.assertEqual(agg.fragmentos_descartados, 0)

    def test_se_puede_apagar(self):
        emitidos, agg = self._armar(descartar_fragmentos=False)
        for i in range(20):
            obs = [(1, "500", 0.9, None, (0.30, 0.50))]
            if 10 <= i < 14:
                obs.append((2, "500", 0.7, None, (0.31, 0.51)))
            agg.update(obs)
        for _ in range(3):
            agg.update([])
        self.assertEqual(len(emitidos), 2)


class TestDistanciaRelativa(unittest.TestCase):
    """El umbral sale del tamaño del billete, no de un número fijo.

    Con un umbral fijo de 0.12 normalizado, dos $500 apoyados uno al lado del
    otro (centros a ~0.117) se descartaban como fragmentos: el sistema comía
    billetes reales. Medido en una corrida real: faltaban 4 de 10 billetes
    de $500."""

    def _correr(self, obs_por_frame, frames=12):
        emitidos = []
        agg = BillAggregator(min_frames=2, close_after=2, on_close=emitidos.append)
        for _ in range(frames):
            agg.update(obs_por_frame)
        for _ in range(3):
            agg.update([])
        return emitidos, agg

    def test_billetes_pegados_lado_a_lado_se_cuentan_los_dos(self):
        """Dos billetes que se tocan: centros a un lado corto de distancia."""
        tam = (0.28, 0.12)                       # acostado: largo 0.28, corto 0.12
        emitidos, agg = self._correr([
            (1, "500", 0.9, None, (0.40, 0.50), tam),
            (2, "500", 0.9, None, (0.40, 0.62), tam),   # justo un lado corto abajo
        ])
        self.assertEqual(len(emitidos), 2)
        self.assertEqual(agg.fragmentos_descartados, 0)

    def test_fragmento_practicamente_encima_si_se_descarta(self):
        tam = (0.28, 0.12)
        emitidos = []
        agg = BillAggregator(min_frames=2, close_after=2, on_close=emitidos.append)
        for i in range(20):
            obs = [(1, "500", 0.9, None, (0.40, 0.50), tam)]
            if 8 <= i < 12:
                obs.append((2, "500", 0.7, None, (0.41, 0.51), tam))
            agg.update(obs)
        for _ in range(3):
            agg.update([])
        self.assertEqual(len(emitidos), 1)
        self.assertEqual(agg.fragmentos_descartados, 1)

    def test_sin_tamano_usa_el_piso_conservador(self):
        """Datos viejos sin tamaño: se marca de menos antes que de más."""
        emitidos, agg = self._correr([
            (1, "500", 0.9, None, (0.40, 0.50)),
            (2, "500", 0.9, None, (0.45, 0.50)),
        ])
        self.assertEqual(len(emitidos), 2)


class TestEstadosEnVivo(unittest.TestCase):
    """Gris contando → verde listo, o rojo si es un fragmento.

    El estado se calcula EN VIVO, mientras el billete está en cuadro. Si se
    esperara al cierre del track, el rojo aparecería cuando el billete ya no
    está en pantalla — o sea, nunca se vería."""

    def test_gris_hasta_el_umbral_y_despues_verde(self):
        agg = BillAggregator(min_frames=5, close_after=99)
        vistos = []
        for _ in range(8):
            agg.update([(1, "500", 0.9, None, (0.3, 0.5), (0.28, 0.12))])
            vistos.append(agg.estado_de(1)[0])
        self.assertEqual(vistos, ["contando"] * 4 + ["contado"] * 4)

    def test_el_contador_avanza(self):
        agg = BillAggregator(min_frames=7, close_after=99)
        for i in (1, 2, 3):
            agg.update([(1, "500", 0.9, None, (0.3, 0.5), (0.28, 0.12))])
            estado, v, n = agg.estado_de(1)
            self.assertEqual((estado, v, n), ("contando", i, 7))

    def test_rojo_cuando_hay_otro_track_encima(self):
        agg = BillAggregator(min_frames=3, close_after=99)
        for _ in range(10):
            agg.update([(1, "500", 0.9, None, (0.30, 0.50), (0.28, 0.12))])
        for _ in range(5):
            agg.update([(1, "500", 0.9, None, (0.30, 0.50), (0.28, 0.12)),
                        (2, "500", 0.7, None, (0.31, 0.51), (0.28, 0.12))])
        self.assertEqual(agg.estado_de(1)[0], "contado")     # el largo, bien
        self.assertEqual(agg.estado_de(2)[0], "fallido")     # el fragmento, rojo

    def test_dos_billetes_separados_los_dos_verdes(self):
        agg = BillAggregator(min_frames=3, close_after=99)
        for _ in range(10):
            agg.update([(1, "500", 0.9, None, (0.30, 0.50), (0.28, 0.12)),
                        (2, "500", 0.9, None, (0.30, 0.66), (0.28, 0.12))])
        self.assertEqual(agg.estado_de(1)[0], "contado")
        self.assertEqual(agg.estado_de(2)[0], "contado")


class TestDemasiadoRapido(unittest.TestCase):
    """El agujero que dejaban los tres estados.

    Un billete que se va ANTES de llegar a min_frames no se cuenta, y como se
    fue en gris tampoco se ve en rojo: desaparece y no avisa. Casi siempre es
    ruido del modelo, pero en un mostrador tambien puede ser un billete real que
    paso demasiado rapido -- y ese es exactamente el que no se puede perder en
    silencio. Por eso se lleva la cuenta y se muestra en el panel."""

    def test_el_que_se_va_antes_del_umbral_se_cuenta_aparte(self):
        agg = BillAggregator(min_frames=5, close_after=2)
        for _ in range(3):                      # 3 frames, no llega a 5
            agg.update([(1, "500", 0.9, None, (0.3, 0.5), (0.28, 0.12))])
        for _ in range(4):                      # se fue
            agg.update([])
        self.assertEqual(agg.parpadeos, 1)
        self.assertEqual(agg.fragmentos_descartados, 0)

    def test_el_que_llega_al_umbral_no_suma_parpadeo(self):
        agg = BillAggregator(min_frames=3, close_after=2)
        for _ in range(6):
            agg.update([(1, "500", 0.9, None, (0.3, 0.5), (0.28, 0.12))])
        emitidos = []
        for _ in range(4):
            emitidos += agg.update([])
        self.assertEqual(agg.parpadeos, 0)
        self.assertEqual(len(emitidos), 1)

    def test_un_fragmento_no_se_cuenta_dos_veces(self):
        """Un fragmento ya tiene su propio contador: no debe sumar tambien como
        parpadeo, o el mismo track aparece en dos numeros distintos."""
        agg = BillAggregator(min_frames=3, close_after=2)
        for _ in range(10):
            agg.update([(1, "500", 0.9, None, (0.30, 0.50), (0.28, 0.12))])
        for _ in range(4):
            agg.update([(1, "500", 0.9, None, (0.30, 0.50), (0.28, 0.12)),
                        (2, "500", 0.7, None, (0.31, 0.51), (0.28, 0.12))])
        for _ in range(4):
            agg.update([(1, "500", 0.9, None, (0.30, 0.50), (0.28, 0.12))])
        self.assertEqual(agg.fragmentos_descartados, 1)
        self.assertEqual(agg.parpadeos, 0)


class TestNadaSePierde(unittest.TestCase):
    """LA garantia del conteo: ningun track desaparece en silencio.

    Todo track que ByteTrack abre termina en exactamente UNO de tres lugares:
    contado, descartado por fragmento, o descartado por demasiado rapido. Si la
    suma no da, hay billetes evaporandose sin que nadie se entere -- que es
    precisamente lo que este sistema existe para que no pase."""

    def test_todo_track_termina_en_un_contador(self):
        agg = BillAggregator(min_frames=7, close_after=12, descartar_fragmentos=True)
        emitidos = []
        tid = 0
        for i in range(20):
            tid += 1
            x = 0.2 + (i % 5) * 0.15
            y = 0.3 + (i // 5) * 0.15
            frames = 3 if i % 7 == 3 else 25      # uno de cada siete, muy rapido
            frag = None
            for f in range(frames):
                obs = [(tid, "1000", 0.9, None, (x, y), (0.28, 0.12))]
                if i % 6 == 5 and f == 15:        # nace un segundo id encima
                    tid += 1
                    frag = tid
                if frag is not None and f >= 15:
                    obs.append((frag, "1000", 0.7, None,
                                (x + 0.005, y + 0.005), (0.28, 0.12)))
                emitidos += agg.update(obs)
            for _ in range(14):                   # se van del cuadro
                emitidos += agg.update([])
        emitidos += agg.flush()

        self.assertEqual(agg.open_tracks, 0)
        self.assertEqual(
            len(emitidos) + agg.fragmentos_descartados + agg.parpadeos, tid,
            "hay tracks que no aparecen en ningun contador")


class TestZonaDelBillete(unittest.TestCase):
    """Cada billete queda asociado a la zona donde se conto. Sin esto, dos
    empleados contando en la misma mesa son un solo numero.

    Lo que viaja es el ID de la zona, no su nombre: renombrar una zona no puede
    partir el historial en dos."""

    def _contar(self, zonas_por_frame, min_frames=3):
        agg = BillAggregator(min_frames=min_frames, close_after=2)
        for z in zonas_por_frame:
            agg.update([(1, "500", 0.9, None, (0.3, 0.5), (0.28, 0.12), z)])
        emitidos = []
        for _ in range(4):
            emitidos += agg.update([])
        return emitidos

    def test_el_billete_se_lleva_su_zona(self):
        emitidos = self._contar(["bandeja"] * 6)
        self.assertEqual(emitidos[0]["zona"], "bandeja")

    def test_la_zona_se_vota(self):
        """Un billete apoyado sobre el borde entra y sale mientras la mano lo
        acomoda: gana donde estuvo la mayor parte del tiempo, no el ultimo frame."""
        emitidos = self._contar(["bandeja"] * 8 + ["mostrador"] * 2)
        self.assertEqual(emitidos[0]["zona"], "bandeja")

    def test_sin_zonas_el_billete_no_tiene_zona(self):
        emitidos = self._contar([None] * 6)
        self.assertIsNone(emitidos[0]["zona"])

    def test_el_agregador_sigue_andando_con_tuplas_cortas(self):
        """Las reglas de conteo se prueban con tuplas de cuatro campos."""
        agg = BillAggregator(min_frames=2, close_after=2)
        for _ in range(4):
            agg.update([(1, "500", 0.9, None)])
        emitidos = []
        for _ in range(4):
            emitidos += agg.update([])
        self.assertEqual(len(emitidos), 1)
        self.assertIsNone(emitidos[0]["zona"])


class TestVotoDeDenominacion(unittest.TestCase):
    """El error de mil pesos.

    Un billete puede salir $1.000 en la mitad de los frames y $2.000 en la otra
    mitad, con el modelo muy seguro las dos veces. Quedarse con el que gano por
    uno es inventar precision que no existe. El billete se cuenta igual -- el
    billete EXISTE -- pero queda marcado para poder mirarlo despues."""

    def _billete(self, clases, min_frames=3, voto_minimo=0.70):
        agg = BillAggregator(min_frames=min_frames, close_after=2,
                             voto_minimo=voto_minimo)
        for c in clases:
            agg.update([(1, c, 0.9, None)])
        emitidos = []
        for _ in range(4):
            emitidos += agg.update([])
        return emitidos[0], agg

    def test_voto_unanime_no_es_dudoso(self):
        bill, agg = self._billete(["1000"] * 10)
        self.assertEqual(bill["denom_voto"], 1.0)
        self.assertEqual(agg.dudosos_por_voto, 0)
        self.assertNotEqual(bill["status_code"], "doubtful")

    def test_voto_peleado_queda_dudoso(self):
        bill, agg = self._billete(["1000"] * 6 + ["2000"] * 5)
        self.assertEqual(bill["status_code"], "doubtful")
        self.assertEqual(agg.dudosos_por_voto, 1)
        self.assertAlmostEqual(bill["denom_voto"], 6 / 11.0, places=4)

    def test_el_billete_se_cuenta_igual(self):
        """LA regla: dudoso no es descartado. El billete existe."""
        bill, _ = self._billete(["1000"] * 6 + ["2000"] * 5)
        self.assertEqual(bill["denom_code"], "1000")
        self.assertIsNotNone(bill["denom_code"])

    def test_justo_en_el_umbral_pasa(self):
        bill, _ = self._billete(["1000"] * 7 + ["2000"] * 3)   # 70% exacto
        self.assertNotEqual(bill["status_code"], "doubtful")
        self.assertAlmostEqual(bill["denom_voto"], 0.7, places=6)

    def test_un_voto_abajo_del_umbral_no_pasa(self):
        bill, _ = self._billete(["1000"] * 69 + ["2000"] * 31)
        self.assertEqual(bill["status_code"], "doubtful")

    def test_el_umbral_se_puede_apagar(self):
        """Para MEDIR cuantos habria: se cuentan igual y no se marcan."""
        bill, agg = self._billete(["1000"] * 6 + ["2000"] * 5, voto_minimo=0.0)
        self.assertNotEqual(bill["status_code"], "doubtful")
        self.assertEqual(agg.dudosos_por_voto, 0)

    def test_el_voto_flojo_gana_sobre_el_serial_ilegible(self):
        """Los dos marcan 'doubtful', pero el motivo importa: sin denominacion
        clara el billete no suma bien a NINGUN total, y eso es mas grave que no
        poder leerle la serie."""
        bill, _ = self._billete(["1000"] * 6 + ["2000"] * 5)
        self.assertEqual(bill["status_code"], "doubtful")
        self.assertIsNone(bill["serial_text"])


class TestQuienGanaEntreDosTracks(unittest.TestCase):
    """Gana el que aparecio PRIMERO.

    Antes ganaba el que tuviera mas frames, y tenia un agujero: el descarte se
    decide cuando el track CIERRA, comparando los frames que cada uno lleva EN
    ESE MOMENTO. El que nacio primero cierra primero; si todavia no era el mas
    largo no descartaba a nadie, y cuando cerraba el otro el primero ya no
    estaba entre los abiertos. Dos filas para un billete.

    Se midio contra una corrida real (#53 vs #54): los dos criterios dieron
    exactamente lo mismo, billete por billete. O sea que cambiar no costo nada
    -- y de paso destrabo poder decidir sin esperar a que el track termine."""

    def _correr(self, frames_viejo, frames_nuevo, retraso, close_after=2):
        """Un track nace en el frame 1 y otro `retraso` frames despues, en el
        mismo lugar y con la misma denominacion."""
        agg = BillAggregator(min_frames=3, close_after=close_after)
        pos, tam = (0.30, 0.50), (0.28, 0.12)
        emitidos = []
        total = max(retraso + frames_nuevo, frames_viejo)
        for f in range(1, total + 1):
            obs = []
            if f <= frames_viejo:
                obs.append((1, "500", 0.9, None, pos, tam))
            if retraso < f <= retraso + frames_nuevo:
                obs.append((2, "500", 0.7, None, (pos[0] + 0.004, pos[1]), tam))
            emitidos += agg.update(obs)
        for _ in range(close_after + 2):
            emitidos += agg.update([])
        return [b["track_ref"] for b in emitidos], agg

    def test_el_caso_tipico(self):
        """El fragmento nace despues y muere antes."""
        ids, agg = self._correr(frames_viejo=30, frames_nuevo=5, retraso=10)
        self.assertEqual(ids, [1])
        self.assertEqual(agg.fragmentos_descartados, 1)

    def test_dos_tracks_de_largo_parecido_se_cuentan_UNA_vez(self):
        """El agujero del criterio viejo: aca contaba dos."""
        ids, agg = self._correr(frames_viejo=20, frames_nuevo=20, retraso=3)
        self.assertEqual(ids, [1])
        self.assertEqual(agg.fragmentos_descartados, 1)

    def test_gana_el_primero_aunque_sea_mas_corto(self):
        """Un fragmento es, por definicion, un id NUEVO para un billete que ya
        se venia siguiendo."""
        ids, _ = self._correr(frames_viejo=6, frames_nuevo=25, retraso=2,
                              close_after=12)
        self.assertEqual(ids, [1])

    def test_dos_billetes_separados_no_se_descartan(self):
        """La prueba que importa: dos $500 apoyados uno al lado del otro."""
        agg = BillAggregator(min_frames=3, close_after=2)
        emitidos = []
        for _ in range(10):
            agg.update([(1, "500", 0.9, None, (0.30, 0.50), (0.28, 0.12)),
                        (2, "500", 0.9, None, (0.30, 0.66), (0.28, 0.12))])
        for _ in range(4):
            emitidos += agg.update([])
        self.assertEqual(len(emitidos), 2)

    def test_no_descarta_un_billete_apoyado_DESPUES_en_el_mismo_lugar(self):
        """Sin la prueba de convivencia, se descartarian todos los billetes que
        se apoyen en el mismo punto de la bandeja a lo largo del dia."""
        agg = BillAggregator(min_frames=3, close_after=2)
        pos, tam = (0.30, 0.50), (0.28, 0.12)
        emitidos = []
        for tid in (1, 2, 3):                 # uno tras otro, sin solaparse
            for _ in range(8):
                emitidos += agg.update([(tid, "500", 0.9, None, pos, tam)])
            for _ in range(4):
                emitidos += agg.update([])
        self.assertEqual(len(emitidos), 3)
        self.assertEqual(agg.fragmentos_descartados, 0)

    def test_la_memoria_de_emitidos_esta_acotada(self):
        """Con mil billetes por dia, guardarlos todos seria una fuga lenta."""
        agg = BillAggregator(min_frames=1, close_after=1)
        for tid in range(200):
            agg.update([(tid, "500", 0.9, None, (0.1 + tid * 0.001, 0.5), (0.05, 0.02))])
            agg.update([])
            agg.update([])
        self.assertLessEqual(len(agg._emitidos), 64)
