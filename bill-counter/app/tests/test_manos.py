"""
Tests del conteo por gesto.

Todo sin mediapipe, sin camara y sin modelo: las manos entran como listas de
puntos. Es lo unico que permite iterar sobre el umbral de un gesto -- si para
probar un cambio de umbral hubiera que correr un video, no se prueba.

Los que importan estan al final: los casos REALES que rompieron los dos modelos
anteriores, escritos desde lo que pasa frente a la camara.
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.manos import (Mano, Roles, GestoDeConteo, billete_para,      # noqa: E402
                       distancia_a_caja, es_el_fajo, PUNTAS, PALMA)
from src.gesto import ContadorPorGesto                                # noqa: E402


def mano(cx, cy, radio=0.08, lado="izq"):
    """Una mano de juguete pero con la forma real: palma alrededor del centro y
    cinco puntas a un radio. Los indices son los de mediapipe."""
    puntos = [(cx, cy)] * 21
    for k, i in enumerate(PALMA):
        ang = 2 * math.pi * k / len(PALMA)
        puntos[i] = (cx + 0.25 * radio * math.cos(ang),
                     cy + 0.25 * radio * math.sin(ang))
    for k, i in enumerate(PUNTAS):
        ang = 2 * math.pi * k / len(PUNTAS)
        puntos[i] = (cx + radio * math.cos(ang), cy + radio * math.sin(ang))
    return Mano(puntos, lado=lado)


def obs(clase="500", cx=0.5, cy=0.5, w=0.14, h=0.06, conf=0.9, track=1):
    return (track, clase, conf, None, (cx, cy), (w, h), None)


class TestGeometriaDeLaMano(unittest.TestCase):

    def test_el_centro_es_la_palma_y_no_se_mueve_al_abrir_la_mano(self):
        """Si el ancla se corriera al estirar los dedos, el umbral del gesto
        cambiaria solo con abrir la mano."""
        cerrada = mano(0.5, 0.5, radio=0.04)
        abierta = mano(0.5, 0.5, radio=0.12)
        for a, b in zip(cerrada.centro, abierta.centro):
            self.assertAlmostEqual(a, b, places=6)

    def test_el_radio_es_el_tamano_de_la_mano(self):
        self.assertAlmostEqual(mano(0.5, 0.5, radio=0.10).radio, 0.10, places=2)

    def test_la_distancia_va_en_radios_y_no_en_fracciones_del_cuadro(self):
        """LA propiedad que hace que la altura de la camara deje de importar.

        La misma escena vista mas de cerca tiene todo mas grande -- la mano Y la
        separacion -- asi que medida en radios de mano da igual."""
        lejos = (mano(0.40, 0.5, radio=0.05, lado="izq"),
                 mano(0.50, 0.5, radio=0.05, lado="der"))
        cerca = (mano(0.30, 0.5, radio=0.10, lado="izq"),
                 mano(0.50, 0.5, radio=0.10, lado="der"))
        self.assertAlmostEqual(lejos[1].distancia_a(lejos[0]),
                               cerca[1].distancia_a(cerca[0]), places=6)

    def test_sin_las_dos_manos_la_distancia_es_infinita(self):
        self.assertEqual(Mano([(0, 0)]).distancia_a(mano(0.5, 0.5)), float("inf"))


class TestDistanciaAlRectangulo(unittest.TestCase):
    """Contra el rectangulo y no contra el centro: el dedo toca el billete en el
    borde, y el billete que se esta sacando del fajo es de los grandes."""

    def test_el_dedo_apoyado_encima_esta_a_cero(self):
        self.assertEqual(distancia_a_caja((0.5, 0.5), (0.5, 0.5), (0.14, 0.06)), 0.0)

    def test_el_dedo_sobre_el_borde_tambien_esta_a_cero(self):
        self.assertEqual(distancia_a_caja((0.57, 0.5), (0.5, 0.5), (0.14, 0.06)), 0.0)

    def test_un_billete_grande_no_queda_lejos_por_ser_grande(self):
        """Contra el centro, el grande perderia contra un recorte chico que
        casualmente tiene el centro mas cerca del dedo. Es exactamente el
        billete tapado ganandole al que se esta contando."""
        dedo = (0.60, 0.5)
        grande = distancia_a_caja(dedo, (0.50, 0.5), (0.18, 0.08))
        chico = distancia_a_caja(dedo, (0.54, 0.5), (0.03, 0.02))
        self.assertLess(grande, chico)


class TestRoles(unittest.TestCase):
    """Quien sostiene no se decide por la etiqueta izquierda/derecha: hay gente
    zurda, y mediapipe da vuelta esa etiqueta sola cuando ve media mano."""

    def test_la_que_menos_se_mueve_es_la_que_sostiene(self):
        r = Roles(sostiene_es="izq")
        for i in range(40):
            quieta = mano(0.35, 0.50, lado="der")           # apenas se mueve
            movil = mano(0.50 + 0.08 * (i % 2), 0.50, lado="izq")
            r.observar([quieta, movil])
        self.assertTrue(r.fijado)
        self.assertEqual(r.sostiene_es, "der")

    def test_una_vez_fijado_no_cambia_mas(self):
        """Un rol que se da vuelta a mitad del conteo parte el arqueo al medio
        sin avisar."""
        r = Roles()
        for i in range(40):
            r.observar([mano(0.35, 0.5, lado="der"),
                        mano(0.5 + 0.08 * (i % 2), 0.5, lado="izq")])
        elegido = r.sostiene_es
        for i in range(40):                                  # ahora al reves
            r.observar([mano(0.35 + 0.08 * (i % 2), 0.5, lado="der"),
                        mano(0.5, 0.5, lado="izq")])
        self.assertEqual(r.sostiene_es, elegido)

    def test_se_puede_dar_vuelta_a_mano(self):
        r = Roles(sostiene_es="izq")
        r.invertir()
        self.assertEqual(r.sostiene_es, "der")
        self.assertTrue(r.fijado)

    def test_con_una_sola_mano_no_se_inventa_la_otra(self):
        """Sin las dos manos no hay gesto, y un gesto inventado es un billete
        inventado."""
        sostiene, cuenta = Roles().repartir([mano(0.5, 0.5, lado="izq")])
        self.assertIsNone(sostiene)
        self.assertIsNone(cuenta)


class TestElGesto(unittest.TestCase):

    def _acercar(self, g, desde, hasta, pasos=6):
        """Mueve la mano que cuenta de `desde` a `hasta` y devuelve en que pasos
        disparo."""
        sostiene = mano(0.30, 0.50, radio=0.08, lado="izq")
        disparos = []
        for i in range(pasos):
            x = desde + (hasta - desde) * i / max(1, pasos - 1)
            if g.update(sostiene, mano(x, 0.50, radio=0.08, lado="der")):
                disparos.append(i)
        return disparos

    def test_acercarse_al_fajo_cuenta_una_vez(self):
        g = GestoDeConteo()
        self.assertEqual(len(self._acercar(g, 0.60, 0.32)), 1)

    def test_ir_y_volver_dos_veces_cuenta_dos(self):
        g = GestoDeConteo(refractario=0)
        self._acercar(g, 0.60, 0.32)
        self._acercar(g, 0.32, 0.60)
        self._acercar(g, 0.60, 0.32)
        self.assertEqual(g.gestos, 2)

    def test_temblar_justo_en_el_umbral_NO_cuenta_cincuenta_billetes(self):
        """EL motivo de los dos umbrales. Con uno solo, una mano que queda
        vibrando en el borde dispara una vez por frame."""
        g = GestoDeConteo(entra=0.35, sale=0.55, refractario=0)
        sostiene = mano(0.30, 0.50, radio=0.08, lado="izq")
        # Vibra alrededor de 0.35 radios, sin llegar nunca a 0.55.
        for i in range(60):
            d = 0.34 + 0.02 * (i % 2)
            g.update(sostiene, mano(0.30 + d * 0.08, 0.50, radio=0.08, lado="der"))
        self.assertEqual(g.gestos, 1)

    def test_el_refractario_no_parte_un_gesto_en_dos(self):
        g = GestoDeConteo(refractario=5)
        sostiene = mano(0.30, 0.50, radio=0.08, lado="izq")
        cerca = mano(0.32, 0.50, radio=0.08, lado="der")
        lejos = mano(0.60, 0.50, radio=0.08, lado="der")
        g.update(sostiene, lejos)
        g.update(sostiene, cerca)          # gesto
        g.update(sostiene, lejos)          # sale
        g.update(sostiene, cerca)          # volveria a entrar, pero es muy pronto
        self.assertEqual(g.gestos, 1)

    def test_perder_una_mano_un_frame_no_cierra_el_gesto(self):
        """Una mano que se pierde un frame no es una mano que se fue."""
        g = GestoDeConteo()
        sostiene = mano(0.30, 0.50, radio=0.08, lado="izq")
        g.update(sostiene, mano(0.32, 0.50, radio=0.08, lado="der"))
        self.assertTrue(g.adentro)
        g.update(None, None)
        self.assertTrue(g.adentro)

    def test_umbrales_al_reves_se_rechazan_al_construir(self):
        with self.assertRaises(ValueError):
            GestoDeConteo(entra=0.8, sale=0.3)


class TestElegirElBillete(unittest.TestCase):

    def test_de_los_que_estan_cerca_gana_el_mas_grande(self):
        """El que se esta separando del fajo es el que mas se ve; los que asoman
        por abajo aparecen como recortes chicos."""
        m = mano(0.50, 0.50, radio=0.08, lado="der")
        detecciones = [obs("500", 0.52, 0.50, w=0.04, h=0.02),    # asoma abajo
                       obs("1000", 0.53, 0.50, w=0.16, h=0.07)]   # el de arriba
        self.assertEqual(billete_para(m, detecciones), 1)

    def test_un_billete_lejos_de_la_mano_no_se_cuenta(self):
        """El fajo que espera al costado de la mesa no es lo que se esta
        contando, por grande que se vea."""
        m = mano(0.20, 0.20, radio=0.06, lado="der")
        self.assertIsNone(billete_para(m, [obs("10000", 0.85, 0.85, w=0.3, h=0.2)]))

    def test_sin_mano_no_se_elige_nada(self):
        self.assertIsNone(billete_para(None, [obs()]))

    def test_sin_detecciones_no_se_elige_nada(self):
        self.assertIsNone(billete_para(mano(0.5, 0.5), []))


class TestLosCasosQueRompieronLosModelosAnteriores(unittest.TestCase):
    """Los tres, escritos desde lo que pasa frente a la camara."""

    def _contar(self, guion, **kw):
        """`guion` es una lista de (x_de_la_mano_que_cuenta, detecciones)."""
        salidos = []
        c = ContadorPorGesto(on_close=salidos.append, ventana=4, **kw)
        sostiene = mano(0.30, 0.50, radio=0.08, lado="izq")
        for i, (x, dets) in enumerate(guion):
            c.update(dets, frame_no=i, t_sec=i / 13.0,
                     manos=[sostiene, mano(x, 0.50, radio=0.08, lado="der")])
        c.flush()
        return salidos

    def _ciclo(self, clase, cerca=0.31, lejos=0.62, pasos=5):
        """Un billete: la mano va al fajo, lo agarra y lo lleva a la mesa."""
        guion = []
        for i in range(pasos):
            x = lejos + (cerca - lejos) * i / (pasos - 1)
            guion.append((x, [obs(clase, x + 0.03, 0.50)]))
        for i in range(pasos):
            x = cerca + (lejos - cerca) * i / (pasos - 1)
            guion.append((x, [obs(clase, x + 0.03, 0.50)]))
        return guion

    def test_el_tracker_puede_cambiar_el_id_TODOS_los_frames(self):
        """EL caso que hizo sacar los ids del camino. Aca el id ni se mira: el
        evento es la mano."""
        guion = []
        for n, clase in enumerate(("500", "1000", "500")):
            for j, (x, dets) in enumerate(self._ciclo(clase)):
                # id distinto en cada frame, a proposito
                dets = [(n * 100 + j,) + d[1:] for d in dets]
                guion.append((x, dets))
        salidos = self._contar(guion, refractario=0)
        self.assertEqual(len(salidos), 3)
        self.assertEqual([b["denom_code"] for b in salidos], ["500", "1000", "500"])

    def test_reordenar_el_fajo_no_cuenta_de_nuevo(self):
        """Se reacomoda el fajo y aparecen billetes que ya estaban. Sin gesto no
        hay billete, por mas detecciones nuevas que aparezcan."""
        sostiene = mano(0.30, 0.50, radio=0.08, lado="izq")
        salidos = []
        c = ContadorPorGesto(on_close=salidos.append, ventana=4)
        for i in range(30):
            # Lluvia de detecciones nuevas alrededor del fajo, mano quieta y lejos
            dets = [obs("500", 0.30 + 0.01 * (i % 5), 0.50),
                    obs("1000", 0.32, 0.52), obs("200", 0.28, 0.48)]
            c.update(dets, frame_no=i, t_sec=i / 13.0,
                     manos=[sostiene, mano(0.75, 0.50, radio=0.08, lado="der")])
        c.flush()
        self.assertEqual(salidos, [])

    def test_un_billete_quieto_sobre_la_mesa_no_se_cuenta_solo(self):
        """El track de 280 frames: algo que se queda quieto y antes sumaba."""
        sostiene = mano(0.30, 0.50, radio=0.08, lado="izq")
        salidos = []
        c = ContadorPorGesto(on_close=salidos.append, ventana=4)
        for i in range(120):
            c.update([obs("10000", 0.70, 0.70)], frame_no=i, t_sec=i / 13.0,
                     manos=[sostiene, mano(0.75, 0.50, radio=0.08, lado="der")])
        c.flush()
        self.assertEqual(salidos, [])

    def test_tres_billetes_seguidos_cuentan_tres(self):
        guion = []
        for clase in ("500", "500", "1000"):
            guion += self._ciclo(clase)
        salidos = self._contar(guion, refractario=0)
        self.assertEqual(len(salidos), 3)

    def test_el_billete_se_lee_DESPUES_del_gesto(self):
        """En el momento de agarrarlo la mano lo tapa. Un par de frames mas
        tarde ya esta separado del fajo y es cuando mejor se ve -- por eso la
        ventana va despues y no antes."""
        sostiene = mano(0.30, 0.50, radio=0.08, lado="izq")
        salidos = []
        c = ContadorPorGesto(on_close=salidos.append, ventana=6)
        # Se acerca sin que se vea nada (la mano tapa el fajo)
        for i, x in enumerate((0.62, 0.50, 0.40, 0.31)):
            c.update([], frame_no=i, t_sec=0.0,
                     manos=[sostiene, mano(x, 0.50, radio=0.08, lado="der")])
        # Se separa y ahi si se ve
        for i, x in enumerate((0.42, 0.52, 0.62), start=4):
            c.update([obs("2000", x + 0.03, 0.50)], frame_no=i, t_sec=0.0,
                     manos=[sostiene, mano(x, 0.50, radio=0.08, lado="der")])
        c.flush()
        self.assertEqual(len(salidos), 1)
        self.assertEqual(salidos[0]["denom_code"], "2000")


class TestSuperficieCompartida(unittest.TestCase):
    """run.py elige el contador por el modo y despues le pide los contadores sin
    volver a preguntar cual eligio. Los tres tienen que contestar lo mismo."""

    QUE_PIDE_RUN = ["update", "flush", "open_tracks", "tracks_abiertos",
                    "dudosos_por_voto", "fragmentos_descartados", "parpadeos",
                    "estados"]

    def test_contesta_todo_lo_que_run_pide(self):
        c = ContadorPorGesto()
        for nombre in self.QUE_PIDE_RUN:
            self.assertTrue(hasattr(c, nombre), "falta %s" % nombre)

    def test_los_contadores_del_modelo_por_track_existen_y_valen_cero(self):
        c = ContadorPorGesto()
        self.assertEqual(c.fragmentos_descartados, 0)
        self.assertEqual(c.parpadeos, 0)

    def test_sin_manos_no_rompe_y_no_cuenta(self):
        """El frame donde mediapipe no ve nada tiene que pasar sin novedad."""
        salidos = []
        c = ContadorPorGesto(on_close=salidos.append)
        for i in range(20):
            c.update([obs()], frame_no=i, t_sec=0.0, manos=None)
        self.assertEqual(c.flush(), [])
        self.assertEqual(salidos, [])

    def test_los_estados_tienen_uno_por_deteccion(self):
        """run.py los pega por indice contra las detecciones: si no coinciden en
        largo, el overlay pinta el billete equivocado."""
        c = ContadorPorGesto()
        dets = [obs("500", 0.5, 0.5), obs("1000", 0.8, 0.8), obs("200", 0.2, 0.2)]
        c.update(dets, frame_no=1, t_sec=0.0, manos=[])
        self.assertEqual(len(c.estados), len(dets))


if __name__ == "__main__":
    unittest.main()


class _Cat:
    def __init__(self, nombre, score=0.98):
        self.category_name, self.score = nombre, score


class _Punto:
    def __init__(self, x, y):
        self.x, self.y = x, y


class _Salida:
    def __init__(self, etiquetas, manos):
        self.handedness = [[_Cat(e)] for e in etiquetas]
        self.hand_landmarks = manos


class TestTraducirMediapipe(unittest.TestCase):
    """mediapipe calcula la lateralidad asumiendo una imagen REFLEJADA, asi que
    su "Left" es la mano derecha de la persona. Si esa vuelta se hace mal, los
    roles quedan cambiados y el gesto dispara al reves -- sin que nada avise."""

    def _salida(self, etiquetas):
        puntos = [[_Punto(0.5, 0.5)] * 21 for _ in etiquetas]
        return _Salida(etiquetas, puntos)

    def test_el_Left_de_mediapipe_es_la_derecha_de_la_persona(self):
        from src.deteccion_manos import DetectorDeManos
        manos = DetectorDeManos._traducir(self._salida(["Left", "Right"]))
        self.assertEqual([m.lado for m in manos], ["der", "izq"])

    def test_una_etiqueta_desconocida_no_inventa_un_lado(self):
        from src.deteccion_manos import DetectorDeManos
        manos = DetectorDeManos._traducir(self._salida(["Unknown"]))
        self.assertIsNone(manos[0].lado)

    def test_sin_manos_devuelve_lista_vacia(self):
        from src.deteccion_manos import DetectorDeManos
        self.assertEqual(DetectorDeManos._traducir(_Salida([], [])), [])

    def test_los_puntos_llegan_normalizados_y_completos(self):
        from src.deteccion_manos import DetectorDeManos
        manos = DetectorDeManos._traducir(self._salida(["Right"]))
        self.assertEqual(len(manos[0].puntos), 21)
        self.assertTrue(manos[0].valida)


class TestElModeloDeManosNoPuedeQuedarTAPADO(unittest.TestCase):
    """El modelo de manos lo trae la IMAGEN. Si vive en una carpeta que el
    compose monta desde el host, el bind-mount la tapa y en tiempo de ejecucion
    el archivo no existe.

    Paso exactamente eso: el Dockerfile lo bajaba a /app/models y el compose
    monta ./bill-counter/app/models ahi. Se construia bien, y al correr el modo
    gesto avisaba que no lo encontraba y contaba cero. Desde afuera se veia como
    "el conteo no anda".

    Los .pt del usuario SI van al mount --para poder dejarlos desde Windows sin
    reconstruir--; este modelo no es del usuario."""

    def _compose(self):
        import os
        raiz = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))))
        with open(os.path.join(raiz, "docker-compose.yml"), encoding="utf-8") as fh:
            return fh.read()

    def _montajes(self, texto):
        """Los destinos DENTRO del contenedor de cada volumen del compose."""
        import re
        destinos = set()
        for linea in texto.splitlines():
            linea = linea.strip()
            m = re.match(r"^-\s+[^:\s]+:(/[^:\s]+)", linea)
            if m:
                destinos.add(m.group(1).rstrip("/"))
        return destinos

    def _default_hands_model(self, texto):
        import re
        m = re.search(r"HANDS_MODEL:\s*\$\{HANDS_MODEL:-([^}]+)\}", texto)
        self.assertIsNotNone(m, "no encontre HANDS_MODEL en el compose")
        return m.group(1).strip()

    def test_el_default_del_compose_no_cae_adentro_de_un_montaje(self):
        texto = self._compose()
        modelo = self._default_hands_model(texto)
        for destino in self._montajes(texto):
            self.assertFalse(
                modelo == destino or modelo.startswith(destino + "/"),
                "HANDS_MODEL (%s) cae adentro del montaje %s: el bind-mount lo "
                "tapa y en tiempo de ejecucion el archivo no existe"
                % (modelo, destino))

    def test_el_Dockerfile_lo_baja_donde_dice_el_compose(self):
        """Si los dos no apuntan al mismo lado, la imagen trae el modelo en un
        lugar y el detector lo busca en otro."""
        import os
        raiz = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))))
        with open(os.path.join(raiz, "bill-counter", "Dockerfile"),
                  encoding="utf-8") as fh:
            dockerfile = fh.read()
        modelo = self._default_hands_model(self._compose())
        self.assertIn(modelo, dockerfile,
                      "el Dockerfile no baja el modelo a %s" % modelo)

    def test_y_el_default_del_modulo_es_el_mismo(self):
        """Fuera de Docker tambien: un default distinto es un tercer lugar
        donde buscar."""
        from src import deteccion_manos
        self.assertEqual(deteccion_manos.MODELO,
                         self._default_hands_model(self._compose()))


class TestLaImagenTraeLoQueMediapipeNecesita(unittest.TestCase):
    """mediapipe no carga su libreria nativa al importarse: la carga cuando se
    arma el primer objeto. Asi que una .so faltante NO rompe la construccion ni
    el import -- rompe el primer frame, donde lo unico que queda es una linea de
    ERROR y una corrida de cero billetes.

    `libmediapipe.so` declara libEGL.so.1 y libGLESv2.so.2 aunque corra entera
    en CPU. `libgl1` (que esta por OpenCV) trae libGL.so.1, que es OTRA cosa."""

    LIBRERIAS = ("libegl1", "libgles2")

    def _raiz(self):
        import os
        return os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))))

    def _leer(self, *partes):
        import os
        with open(os.path.join(self._raiz(), *partes), encoding="utf-8") as fh:
            return fh.read()

    def test_el_Dockerfile_instala_las_librerias_nativas_de_mediapipe(self):
        dockerfile = self._leer("bill-counter", "Dockerfile")
        for lib in self.LIBRERIAS:
            self.assertRegex(
                dockerfile, r"(?m)^\s+%s\s*\\?\s*$" % lib,
                "falta %s en el apt-get del Dockerfile: la imagen se construye "
                "igual y el detector de manos revienta en el primer frame"
                % lib)

    def test_la_prueba_de_humo_corre_despues_de_bajar_el_modelo(self):
        """Antes del ADD no habria modelo que abrir, y la prueba probaria menos
        de lo que dice probar."""
        dockerfile = self._leer("bill-counter", "Dockerfile")
        modelo = dockerfile.find("/opt/mediapipe/hand_landmarker.task")
        humo = dockerfile.find("prueba_mediapipe.py")
        self.assertNotEqual(modelo, -1, "el Dockerfile no baja el modelo")
        self.assertNotEqual(humo, -1, "el Dockerfile no corre la prueba de humo")
        self.assertLess(modelo, humo,
                        "la prueba de humo corre antes de que exista el modelo")

    def test_la_prueba_de_humo_busca_el_modelo_donde_esta(self):
        """Un tercer lugar donde buscar el modelo es un tercer lugar donde
        equivocarse."""
        from src import deteccion_manos
        humo = self._leer("bill-counter", "docker", "prueba_mediapipe.py")
        self.assertIn(deteccion_manos.MODELO, humo)


class TestUnGestoCierraElAnterior(unittest.TestCase):
    """Cuando la mano vuelve al fajo, el billete de antes ya se vio entero.

    Sin esto la ventana es un numero fijo de frames, y cuanto mas lento va el
    detector mas billetes entran adentro de esa ventana: a 8 fps --que es lo
    que da el detector con mediapipe encima-- quince frames son casi dos
    segundos, o sea cinco billetes votando la denominacion del primero.

    Cerrar por gesto hace que la ventana se adapte sola a la velocidad de la
    persona, en vez de depender de los fps."""

    def _guion(self, clases, pasos=5, cerca=0.31, lejos=0.62):
        salidos = []
        # ventana enorme a proposito: si no cerrara por gesto, todos los
        # billetes quedarian abiertos hasta el final.
        c = ContadorPorGesto(on_close=salidos.append, ventana=999, refractario=0)
        sostiene = mano(0.30, 0.50, radio=0.08, lado="izq")
        fr = 0
        for clase in clases:
            ruta = ([lejos + (cerca - lejos) * i / (pasos - 1) for i in range(pasos)] +
                    [cerca + (lejos - cerca) * i / (pasos - 1) for i in range(pasos)])
            for x in ruta:
                fr += 1
                c.update([obs(clase, x + 0.05, 0.50)], frame_no=fr, t_sec=fr / 8.0,
                         manos=[sostiene, mano(x, 0.50, radio=0.08, lado="der")])
        return salidos, c, fr

    def test_cada_billete_sale_con_los_votos_de_SU_tramo(self):
        """Tres billetes distintos, tres denominaciones distintas. Si la ventana
        no se cerrara por gesto, los tres votarian lo mismo."""
        salidos, c, _fr = self._guion(["500", "1000", "10000"])
        # flush() ya llama a on_close: sumarle el valor de retorno contaria el
        # ultimo billete dos veces.
        c.flush()
        self.assertEqual([b["denom_code"] for b in salidos], ["500", "1000", "10000"])

    def test_el_billete_anterior_se_cierra_AL_gesto_siguiente(self):
        """No espera a la ventana: sale apenas la mano vuelve al fajo."""
        salidos, c, _fr = self._guion(["500", "1000"])
        # El primero ya salio, aunque la ventana es de 999 frames.
        self.assertEqual(len(salidos), 1)
        self.assertEqual(salidos[0]["denom_code"], "500")
        self.assertEqual(c.open_tracks, 1)

    def test_el_ultimo_lo_cierra_el_flush(self):
        """Cuando la persona deja de contar ya no viene otro gesto."""
        salidos, c, _fr = self._guion(["2000"])
        self.assertEqual(salidos, [])
        self.assertEqual(len(c.flush()), 1)

    def test_nunca_hay_mas_de_un_billete_abierto(self):
        """La mano agarra de a uno: dos billetes abiertos a la vez significa
        que los dos estan comiendo la misma evidencia."""
        salidos = []
        c = ContadorPorGesto(on_close=salidos.append, ventana=999, refractario=0)
        sostiene = mano(0.30, 0.50, radio=0.08, lado="izq")
        maximo = 0
        fr = 0
        for _ in range(6):
            for x in (0.62, 0.48, 0.31, 0.48, 0.62):
                fr += 1
                c.update([obs("500", x + 0.05, 0.50)], frame_no=fr, t_sec=fr / 8.0,
                         manos=[sostiene, mano(x, 0.50, radio=0.08, lado="der")])
                maximo = max(maximo, c.open_tracks)
        self.assertLessEqual(maximo, 1)

    def test_la_ventana_sigue_valiendo_como_TOPE(self):
        """Si la persona se va y deja la mano quieta, el billete no queda
        abierto para siempre."""
        salidos = []
        c = ContadorPorGesto(on_close=salidos.append, ventana=5, refractario=0)
        sostiene = mano(0.30, 0.50, radio=0.08, lado="izq")
        for i, x in enumerate((0.62, 0.48, 0.31, 0.48, 0.62, 0.62, 0.62, 0.62, 0.62)):
            c.update([obs("500", x + 0.05, 0.50)], frame_no=i, t_sec=i / 8.0,
                     manos=[sostiene, mano(x, 0.50, radio=0.08, lado="der")])
        self.assertEqual(len(salidos), 1)


class TestNoContarElFajo(unittest.TestCase):
    """EL CASO QUE SE VIO EN LA PELICULA, dos veces seguidas.

    El detector no ve "un billete": ve el frente del fajo y le pone una caja
    enorme con la denominacion del de arriba. Esa caja gana por superficie
    siempre, y muchas veces tambien por cercania, porque los dedos de la mano
    que cuenta estan justo ahi arriba. Resultado: se contaba una y otra vez el
    billete que se queda quieto en la mano izquierda -- el unico que con
    seguridad NO se esta contando.

    La prueba de que algo es el fajo no es un umbral inventado: es que la palma
    de la mano que lo sostiene cae adentro de esa caja."""

    def _escena(self):
        """Un fajo en la mano izquierda y un billete suelto en los dedos de la
        derecha. Las dos cajas tocan las puntas que cuentan (distancia 0)."""
        sostiene = mano(0.25, 0.45, radio=0.05, lado="izq")
        cuenta = mano(0.50, 0.56, radio=0.05, lado="der")
        # La caja del fajo TAMBIEN cubre las puntas que cuentan (distancia 0),
        # que es lo que pasa de verdad: la mano que cuenta esta justo arriba
        # del fajo cuando saca el billete.
        fajo = obs("10000", 0.32, 0.50, w=0.44, h=0.34)      # area 0.150
        suelto = obs("500", 0.50, 0.56, w=0.10, h=0.06, track=2)  # area 0.006
        return sostiene, cuenta, [fajo, suelto]

    def test_gana_el_billete_suelto_y_no_el_fajo(self):
        sostiene, cuenta, dets = self._escena()
        self.assertEqual(billete_para(cuenta, dets, sostiene=sostiene), 1)

    def test_sin_la_mano_que_sostiene_gana_el_grande(self):
        """Que es exactamente lo que pasaba antes: sin saber donde esta el
        fajo, la superficie manda."""
        _s, cuenta, dets = self._escena()
        self.assertEqual(billete_para(cuenta, dets), 0)

    def test_el_orden_de_las_detecciones_no_cambia_nada(self):
        sostiene, cuenta, dets = self._escena()
        self.assertEqual(billete_para(cuenta, dets[::-1], sostiene=sostiene), 0)

    def test_si_TODO_es_el_fajo_se_elige_igual(self):
        """Preferimos elegir de mas que quedarnos sin contar: un fajo mal
        elegido se ve en la pelicula, un billete que nunca se conto no."""
        sostiene = mano(0.25, 0.45, radio=0.05, lado="izq")
        cuenta = mano(0.30, 0.50, radio=0.05, lado="der")
        dets = [obs("10000", 0.28, 0.45, w=0.34, h=0.30)]
        self.assertEqual(billete_para(cuenta, dets, sostiene=sostiene), 0)

    def test_el_fajo_se_reconoce_por_la_palma_no_por_el_tamano(self):
        """Una caja chica que igual contiene la palma es el fajo; una caja
        enorme lejos de la mano izquierda, no."""
        sostiene = mano(0.25, 0.45, radio=0.05, lado="izq")
        self.assertTrue(es_el_fajo((0.25, 0.45), (0.05, 0.04), sostiene))
        self.assertFalse(es_el_fajo((0.70, 0.70), (0.40, 0.30), sostiene))

    def test_entre_dos_que_NO_son_el_fajo_sigue_ganando_el_mas_cercano(self):
        sostiene = mano(0.10, 0.10, radio=0.05, lado="izq")
        cuenta = mano(0.50, 0.50, radio=0.05, lado="der")
        lejos = obs("1000", 0.72, 0.70, w=0.16, h=0.10)          # mas grande
        cerca = obs("500", 0.52, 0.50, w=0.06, h=0.03, track=2)  # mas cerca
        self.assertEqual(billete_para(cuenta, [lejos, cerca], sostiene=sostiene), 1)

    def test_empatados_en_distancia_desempata_la_superficie(self):
        """El que se esta separando del fajo es el que mas se ve; los que
        asoman por abajo aparecen como recortes chicos."""
        sostiene = mano(0.10, 0.10, radio=0.05, lado="izq")
        cuenta = mano(0.50, 0.50, radio=0.05, lado="der")
        chico = obs("500", 0.52, 0.50, w=0.04, h=0.02)
        grande = obs("1000", 0.53, 0.50, w=0.16, h=0.07, track=2)
        self.assertEqual(billete_para(cuenta, [chico, grande], sostiene=sostiene), 1)
