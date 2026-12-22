"""
Test de humo de la ventana: la abre de verdad y la cierra.

Por que existe: ningun test de logica agarra un AttributeError dentro de un
_build_*, ni un widget que quedo colgado de un padre equivocado, ni una pestana
que se borro a medias. Eso solo aparece al construir la ventana. Este test la
construye.

Se saltea solo si no hay Tk o no hay display (headless): en Windows, que es
donde corre el Studio, siempre hay.

    cd billcount-studio && python -m unittest discover tests
"""
import unittest

try:
    import tkinter as tk
    _raiz = tk.Tk()
    _raiz.destroy()
    HAY_TK = True
except Exception as _exc:          # pragma: no cover - depende del entorno
    HAY_TK = False
    MOTIVO = str(_exc)


def etiqueta(valor):
    """La etiqueta visible de un modo, buscada por su VALOR.

    Nunca por posicion en MODOS: ese orden es una decision de interfaz, y atar
    los tests a el hace que agregar un modo rompa tests que no tienen nada que
    ver con el cambio."""
    import source_tab as st
    for texto, v in st.MODOS:
        if v == valor:
            return texto
    raise AssertionError("no existe el modo %r" % valor)



# Sin Tk a proposito: es un contrato entre dos archivos, no una ventana. Si esto
# solo corriera con display, no correria nunca en una maquina sin escritorio --
# que es donde mas facil se cuela un modo que el detector no acepta.
class TestLosModosQueOfreceElStudio(unittest.TestCase):
    """Sin importar source_tab: se lee el ARBOL del archivo.

    Importarlo trae tkinter, y tkinter no esta en cualquier maquina. Un test que
    solo corre con escritorio no corre en la maquina donde mas facil se cuela un
    modo que el detector no acepta."""

    def _raiz(self):
        import os
        return os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))

    def _modos(self):
        import ast
        import os
        ruta = os.path.join(self._raiz(), "billcount-studio", "source_tab.py")
        with open(ruta, encoding="utf-8") as fh:
            arbol = ast.parse(fh.read())
        for nodo in arbol.body:
            if (isinstance(nodo, ast.Assign) and nodo.targets
                    and getattr(nodo.targets[0], "id", None) == "MODOS"):
                return [tuple(ast.literal_eval(e)) for e in nodo.value.elts]
        self.fail("no encontre MODOS en source_tab.py")

    def test_los_modos_del_selector_existen_en_el_detector(self):
        """El Studio no puede ofrecer un modo que run.py no acepte: se guarda
        en el .env, el detector lo rechaza al arrancar y la corrida no sale."""
        import os
        import re
        with open(os.path.join(self._raiz(), "bill-counter", "app", "run.py"),
                  encoding="utf-8") as fh:
            run = fh.read()
        m = re.search(r'choices=\[([^\]]*)\]', run)
        self.assertIsNotNone(m, "no encontre los modos de run.py")
        acepta = set(re.findall(r'"([a-z]+)"', m.group(1)))
        for _texto, valor in self._modos():
            self.assertIn(valor, acepta,
                          "el Studio ofrece el modo %r y run.py no lo acepta" % valor)

    def test_la_zona_esta_entre_los_modos(self):
        self.assertIn("zona", [v for _t, v in self._modos()])


@unittest.skipUnless(HAY_TK, "sin Tk o sin display")
class TestVentana(unittest.TestCase):

    def setUp(self):
        import socket
        # que los pedidos al detector fallen rapido en vez de colgar el test
        socket.setdefaulttimeout(0.4)
        import billcount_studio
        self.app = billcount_studio.Studio()
        self.app.update_idletasks()
        self.addCleanup(self._cerrar)

    def _cerrar(self):
        try:
            self.app._cerrar()
        except Exception:
            pass

    def test_dos_pestanas_en_orden(self):
        nb = self.app._nb
        textos = [nb.tab(i, "text").strip() for i in range(nb.index("end"))]
        self.assertEqual(textos, ["1 - Correr app", "2 - Fuente y prueba"])
        self.assertEqual(len(self.app._tabs), 2)

    def test_solo_transmite_la_pestana_visible(self):
        vista = self.app.tab_fuente.preview_widget
        self.app._nb.select(1); self.app.update_idletasks()
        self.app._cambio_de_pestana()
        self.assertFalse(vista._pausado)
        self.app._nb.select(0); self.app.update_idletasks()
        self.app._cambio_de_pestana()
        self.assertTrue(vista._pausado)

if __name__ == "__main__":
    unittest.main()
@unittest.skipUnless(HAY_TK, "sin Tk o sin display")
class TestBotonesDeCorrida(unittest.TestCase):
    """La botonera, despues de la limpieza: Iniciar, Reiniciar, Detener,
    Reconstruir, Abrir web y Resetear la base. Nada mas."""

    def setUp(self):
        import socket
        socket.setdefaulttimeout(0.4)
        import billcount_studio
        self.app = billcount_studio.Studio()
        self.app.update_idletasks()
        self.corridos = []
        self.app.run_compose = lambda cmd, label, al_terminar=None, **kw: \
            self.corridos.append((label, list(cmd)))
        self.addCleanup(lambda: self.app._cerrar())

    def test_reiniciar_RECREA_los_contenedores(self):
        """`restart` reusa el contenedor: no relee el .env --docker solo lo mira
        al crearlo-- y con un video como fuente la corrida sigue donde estaba.
        O sea que hacia justo lo contrario de lo que se espera del boton.

        Antes esto vivia en un segundo boton, "Correr de nuevo". Dos botones que
        se llaman parecido y hacen cosas distintas son peor que uno solo que
        hace la que sirve."""
        cmd, _cwd = self.app._run_cmds_for("recrear")[0]
        self.assertIn("--force-recreate", cmd)
        self.assertIn("bill-counter", cmd)

    def test_el_boton_reiniciar_es_el_que_recrea(self):
        """Que el boton llame a la accion correcta, no a `restart` a secas."""
        visto = []
        self.app._run_action = lambda accion, label: visto.append((accion, label))
        self.app._run_restart()
        self.assertEqual(visto, [("recrear", "Reiniciar")])

    def test_reiniciar_levanta_TODO_no_solo_el_detector(self):
        """Es el boton general: si la base quedo abajo, tiene que volver."""
        cmd, _cwd = self.app._run_cmds_for("recrear")[0]
        for servicio in ("mysql", "web", "nginx", "bill-counter"):
            self.assertIn(servicio, cmd)

    def test_ya_no_hay_un_boton_de_correr_de_nuevo(self):
        self.assertFalse(hasattr(self.app, "run_rerun_btn"))
        self.assertFalse(hasattr(self.app, "_run_rerun"))

    def test_el_conteo_de_billetes_se_levanta_SIEMPRE(self):
        """Era una casilla que nadie destildaba nunca."""
        self.assertIn("bill-counter", self.app._run_selected())
        self.assertFalse(hasattr(self.app, "_run_svc_vars"))

    def test_no_quedan_botones_de_logs(self):
        for muerto in ("run_logs_btn", "_logs_toggle", "_abrir_logs"):
            self.assertFalse(hasattr(self.app, muerto), muerto)

    def test_no_queda_el_titilante(self):
        """La consola ya dice todo linea por linea y el resultado queda en la
        barra de estado: el circulito era una tercera copia, moviendose."""
        for muerto in ("anim", "lbl_run", "_animar"):
            self.assertFalse(hasattr(self.app, muerto), muerto)

    def test_el_reset_pide_escribir_la_palabra(self):
        """Un sí/no se contesta sin leer."""
        import billcount_studio
        hechos = []
        dlg = billcount_studio.Confirmacion(self.app, lambda fotos: hechos.append(fotos))
        self.addCleanup(lambda: dlg.winfo_exists() and dlg.destroy())
        self.assertEqual(str(dlg.btn.cget("state")), "disabled")

        dlg.var_txt.set("borrar todo")
        self.assertEqual(str(dlg.btn.cget("state")), "disabled")
        dlg._confirmar()
        self.assertEqual(hechos, [])

        dlg.var_txt.set("BORRAR")
        self.assertEqual(str(dlg.btn.cget("state")), "normal")
        dlg._confirmar()
        self.assertEqual(hechos, [True])

    def test_la_palabra_no_distingue_mayusculas(self):
        import billcount_studio
        hechos = []
        dlg = billcount_studio.Confirmacion(self.app, lambda fotos: hechos.append(fotos))
        self.addCleanup(lambda: dlg.winfo_exists() and dlg.destroy())
        dlg.var_txt.set("  borrar  ")
        self.assertEqual(str(dlg.btn.cget("state")), "normal")

    def test_el_reset_borra_las_tablas_del_conteo_y_no_las_de_configuracion(self):
        self.app._hacer_reset(borrar_fotos=False)
        _label, cmd = self.corridos[0]
        sql = cmd[-1]
        for tabla in ("bill_images", "bill_reads", "bills", "count_sessions",
                      "detector_heartbeats"):
            self.assertIn("DELETE FROM %s" % tabla, sql)
        for intocable in ("denominations", "zones", "cameras", "sites",
                          "bill_statuses"):
            self.assertNotIn("DELETE FROM %s" % intocable, sql)

    def test_el_reset_nunca_usa_down_menos_v(self):
        """`docker compose down -v` borraria el volumen entero de la base."""
        self.app._hacer_reset(borrar_fotos=False)
        _label, cmd = self.corridos[0]
        self.assertNotIn("-v", cmd)
        self.assertNotIn("down", cmd)
@unittest.skipUnless(HAY_TK, "sin Tk o sin display")
class TestModoDeConteo(unittest.TestCase):
    """Dibujar la línea no sirve de nada si el detector sigue contando por
    track. Por eso el modo está arriba, al lado de la línea, y no en el .env."""

    def setUp(self):
        import socket
        socket.setdefaulttimeout(0.4)
        import billcount_studio
        self.app = billcount_studio.Studio()
        self.app.update_idletasks()
        self.tab = self.app.tab_fuente
        self.addCleanup(lambda: self.app._cerrar())

    def test_los_dos_modos_van_y_vuelven(self):
        import source_tab as st
        for etiqueta, valor in st.MODOS:
            self.assertEqual(st._valor_modo(etiqueta), valor)
            self.assertEqual(st._etiqueta_modo(valor), etiqueta)

    def test_un_valor_raro_cae_en_track(self):
        import source_tab as st
        self.assertEqual(st._valor_modo("magia"), "track")

        self.assertEqual(st._etiqueta_modo(""), etiqueta(st.MODO_POR_DEFECTO))

    def test_el_valor_que_se_guarda_es_el_corto(self):
        self.tab.var_conteo.set(etiqueta("gesto"))
        self.assertEqual(self.tab._params()["MODO_CONTEO"], "gesto")
        self.tab.var_conteo.set(etiqueta("track"))
        self.assertEqual(self.tab._params()["MODO_CONTEO"], "track")

    def test_cambiarlo_marca_que_hay_algo_sin_aplicar(self):
        """Docker lee las variables al CREAR el contenedor.

        El punto de partida se fija a mano. Si el test arrancara del valor que
        ya tiene el .env, el día que ese valor fuera "linea" pasar a "linea" no
        cambiaría nada y el test fallaría por el entorno y no por el código —
        que es exactamente lo que pasó la primera vez que el .env quedó en
        modo línea."""
        self.tab.var_conteo.set(etiqueta("track"))
        self.tab._aplicado = dict(self.tab._params())
        self.tab.var_conteo.set(etiqueta("gesto"))
        self.assertIn("MODO_CONTEO", self.tab._revisar_pendientes())

    def test_la_explicacion_cambia(self):
        self.tab.var_conteo.set(etiqueta("track"))
        uno = self.tab.lbl_conteo.cget("text")
        self.tab.var_conteo.set(etiqueta("gesto"))
        self.assertNotEqual(self.tab.lbl_conteo.cget("text"), uno)
@unittest.skipUnless(HAY_TK, "sin Tk o sin display")
class TestLoQueElModoNoUsa(unittest.TestCase):
    """En modo gesto, «Frames mínimos» y «Cerrar tras» no hacen nada.

    Los dos cuentan frames del MISMO id, que es justo lo que la línea dejó de
    necesitar. Dejarlos prendidos es peor que esconderlos: se toca un número, no
    cambia nada, y no hay forma de saber si el sistema lo ignoró o si ese
    control nunca sirvió para esto."""

    def setUp(self):
        import socket
        socket.setdefaulttimeout(0.4)
        import billcount_studio
        self.app = billcount_studio.Studio()
        self.app.update_idletasks()
        self.tab = self.app.tab_fuente
        self.addCleanup(lambda: self.app._cerrar())

    def _estados(self):
        return [str(spin.cget("state")) for _lbl, spin in self.tab._solo_track]

    def test_en_modo_gesto_quedan_apagados(self):
        self.tab.var_conteo.set(etiqueta("gesto"))
        self.assertTrue(self._estados())
        for estado in self._estados():
            self.assertEqual(estado, "disabled")

    def test_en_modo_track_vuelven(self):
        self.tab.var_conteo.set(etiqueta("gesto"))
        self.tab.var_conteo.set(etiqueta("track"))
        for estado in self._estados():
            self.assertEqual(estado, "normal")

    def test_la_explicacion_lo_dice_con_todas_las_letras(self):
        self.tab.var_conteo.set(etiqueta("gesto"))
        self.assertIn("no se usan", self.tab.lbl_conteo.cget("text"))

    def test_apagados_SIGUEN_guardandose(self):
        """Apagar el control no borra el valor: si se vuelve a track, el número
        que había tiene que seguir ahí."""
        self.tab.var_minf.set(9)
        self.tab.var_conteo.set(etiqueta("gesto"))
        self.assertEqual(self.tab._params()["MIN_FRAMES"], "9")


@unittest.skipUnless(HAY_TK, "sin Tk o sin display")
class TestModoGesto(unittest.TestCase):
    """El modo que cuenta manos en vez de billetes."""

    def setUp(self):
        import socket
        socket.setdefaulttimeout(0.4)
        import billcount_studio
        self.app = billcount_studio.Studio()
        self.app.update_idletasks()
        self.tab = self.app.tab_fuente
        self.addCleanup(lambda: self.app._cerrar())

    def test_el_valor_que_se_guarda_es_el_corto(self):
        self.tab.var_conteo.set(etiqueta("gesto"))
        self.assertEqual(self.tab._params()["MODO_CONTEO"], "gesto")

    def test_la_mano_que_sostiene_solo_aparece_en_modo_gesto(self):
        """Un control que no hace nada en el modo elegido es peor que ausente:
        se toca, no cambia nada, y no hay forma de saber por que."""
        self.tab.var_conteo.set(etiqueta("gesto"))
        self.assertEqual(self.tab.fila_sostiene.winfo_manager(), "pack")
        self.tab.var_conteo.set(etiqueta("track"))
        self.app.update_idletasks()
        self.assertEqual(self.tab.fila_sostiene.winfo_manager(), "")

    def test_la_mano_va_al_env_con_el_valor_corto(self):
        self.tab.var_conteo.set(etiqueta("gesto"))
        self.tab.var_sostiene.set("Derecha")
        self.assertEqual(self.tab._params()["SOSTIENE"], "der")
        self.tab.var_sostiene.set("Izquierda")
        self.assertEqual(self.tab._params()["SOSTIENE"], "izq")

    def test_en_gesto_los_controles_del_modelo_viejo_se_apagan(self):
        self.tab.var_conteo.set(etiqueta("gesto"))
        for _lbl, spin in self.tab._solo_track:
            self.assertEqual(str(spin.cget("state")), "disabled")

    def test_la_explicacion_dice_que_mira_las_manos(self):
        self.tab.var_conteo.set(etiqueta("gesto"))
        self.assertIn("manos", self.tab.lbl_conteo.cget("text"))

    def test_el_default_es_el_MISMO_que_el_de_run_py(self):
        """Los defaults del Studio son lo que pasa cuando uno no dice nada. Si
        no coinciden con los del detector, el Studio muestra un modo y corre
        otro -- y el .env no lo desmiente, porque justamente esta vacio."""
        import os
        import re
        import source_tab as st
        raiz = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        with open(os.path.join(raiz, "bill-counter", "app", "run.py"),
                  encoding="utf-8") as fh:
            fuente = fh.read()
        m = re.search(r'add_argument\("--modo",\s*default="(\w+)"', fuente)
        self.assertIsNotNone(m, "no encontre el default de --modo en run.py")
        self.assertEqual(st.MODO_POR_DEFECTO, m.group(1))

    def test_los_tres_modos_van_y_vuelven(self):
        import source_tab as st
        for texto, valor in st.MODOS:
            self.assertEqual(st._valor_modo(texto), valor)
            self.assertEqual(st._etiqueta_modo(valor), texto)


@unittest.skipUnless(HAY_TK, "sin Tk o sin display")
class TestLoQueSeFue(unittest.TestCase):
    """La limpieza, fijada.

    El Studio tenía el dibujo de zonas, el de la línea de conteo y una sección
    entera de colores del overlay. Las tres se fueron: el modo gesto no usa ni
    zonas ni línea —cuenta manos— y los colores eran veinte controles para
    elegir de qué verde es un rectángulo. Estos tests existen para que no
    vuelvan de a poco."""

    def setUp(self):
        import socket
        socket.setdefaulttimeout(0.4)
        import billcount_studio
        self.app = billcount_studio.Studio()
        self.app.update_idletasks()
        self.tab = self.app.tab_fuente
        self.addCleanup(lambda: self.app._cerrar())

    def test_no_queda_nada_del_dibujo_de_zonas_ni_de_la_linea(self):
        for muerto in ("zonas", "linea", "_poligono", "_arrastre", "var_modo",
                       "cont_zonas", "lbl_ayuda", "_pintar", "_mouse_down",
                       "_listar_zonas", "_guardar_zonas", "_agregar_zona",
                       "_guardar_linea", "_invertir_linea"):
            self.assertFalse(hasattr(self.tab, muerto), muerto)

    def test_no_queda_nada_de_la_seccion_de_colores(self):
        for muerto in ("estilo", "_vars_estilo", "_colores", "_cargar_estilo",
                       "_guardar_estilo", "_construir_estilo", "cont_estilo",
                       "af", "_elegir_color"):
            self.assertFalse(hasattr(self.tab, muerto), muerto)

    def test_el_preview_ya_no_dibuja_nada_encima(self):
        """Sin `al_pintar` el canvas es sólo el frame del detector. Lo que se
        ve es exactamente lo que el detector hizo, sin una segunda capa que
        pueda decir otra cosa."""
        self.assertIsNone(self.tab.canvas.al_pintar)

    def test_el_modo_linea_ya_no_se_ofrece(self):
        """Se dibujaba en esta pestaña y el dibujo ya no está: ofrecerlo sería
        ofrecer un modo que no se puede calibrar."""
        import source_tab as st
        self.assertNotIn("linea", [v for _t, v in st.MODOS])

    def test_lo_que_SI_queda(self):
        for vivo in ("var_source", "var_model", "var_conf", "var_conteo",
                     "var_sostiene", "var_pub", "var_ancho", "var_loop",
                     "canvas", "lbl_conteo"):
            self.assertTrue(hasattr(self.tab, vivo), vivo)
