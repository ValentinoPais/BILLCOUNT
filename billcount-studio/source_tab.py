"""
source_tab.py -- "Fuente y prueba": el video en vivo y lo que lo afecta.

Lo minimo y nada mas. Tenia ademas el dibujo de zonas y de la linea de conteo,
y una seccion entera de colores del overlay. Las dos se fueron: el modo gesto
no usa ni zonas ni linea --cuenta manos-- y los colores eran veinte controles
para elegir de que verde es un rectangulo.

Lo que queda cambia el .env, y Docker lee las variables al CREAR el contenedor.
Por eso hay un solo boton, que aparece cuando hay algo sin aplicar y dice que es.

El preview NO corre inferencia: muestra el frame que el detector ya dibujo. Si
se ve una caja, el detector vio esa caja.
"""

import os
import shutil
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import app_runner
import preview
import studio_lib as sl

PAD = dict(padx=8, pady=6)
GRIS = "#8b93a3"


PARAMS = ["VIDEO_SOURCE", "MODEL", "CONF", "MIN_FRAMES", "CLOSE_AFTER",
          "MODO_CONTEO", "SOSTIENE", "LOOP", "PUBLISH_EVERY", "PUBLISH_WIDTH"]

# Como se decide que algo es un billete. Lo que se ve dice QUE HACE; el valor
# corto es el que lee el detector.
# Sin "linea": se dibujaba en esta pestana y el dibujo ya no esta, asi que
# ofrecerlo seria ofrecer un modo que no se puede calibrar. El detector lo
# sigue aceptando por MODO_CONTEO en el .env, que es la salida de emergencia.
MODOS = [("Cada vez que la mano busca uno", "gesto"),
         ("Cada billete que entra a la zona", "zona"),
         ("Cada track estable (lo que venía)", "track")]
LEGIBLE = {"VIDEO_SOURCE": "la fuente", "MODEL": "el modelo", "CONF": "la confianza",
           "MIN_FRAMES": "los frames mínimos", "CLOSE_AFTER": "el cierre",
           "MODO_CONTEO": "el modo de conteo",
           "SOSTIENE": "qué mano sostiene el fajo",
           "ZONA": "la zona de conteo",
           "LOOP": "el loop", "PUBLISH_EVERY": "la publicación",
           "PUBLISH_WIDTH": "el ancho del preview"}


# Lo que hace el detector cuando no le dicen nada. Tiene que coincidir con el
# default de --modo en run.py: si no, el Studio muestra un modo y corre otro.
MODO_POR_DEFECTO = "track"


def _etiqueta_modo(valor):
    for texto, v in MODOS:
        if v == (valor or "").strip().lower():
            return texto
    return _etiqueta_modo(MODO_POR_DEFECTO) if valor else _por_defecto()


def _por_defecto():
    for texto, v in MODOS:
        if v == MODO_POR_DEFECTO:
            return texto
    return MODOS[0][0]


def _valor_modo(etiqueta):
    for texto, v in MODOS:
        if texto == etiqueta:
            return v
    return MODO_POR_DEFECTO


class ScrollFrame(ttk.Frame):
    """Marco con scroll vertical: la columna de parametros no entra sin esto."""

    def __init__(self, parent, **kw):
        super().__init__(parent, **kw)
        self._canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        barra = ttk.Scrollbar(self, orient="vertical", command=self._canvas.yview)
        self.interior = ttk.Frame(self._canvas)
        self._win = self._canvas.create_window((0, 0), window=self.interior, anchor="nw")
        self._canvas.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)
        self.interior.bind("<Configure>", lambda e: self._canvas.configure(
            scrollregion=self._canvas.bbox("all")))
        self._canvas.bind("<Configure>", lambda e: self._canvas.itemconfigure(
            self._win, width=e.width))
        # La rueda se ata al entrar y se suelta al salir: atarla global hace que
        # scrollear en cualquier otro widget mueva esta lista.
        self.interior.bind("<Enter>", lambda e: self._canvas.bind_all("<MouseWheel>", self._rueda))
        self.interior.bind("<Leave>", lambda e: self._canvas.unbind_all("<MouseWheel>"))

    def _rueda(self, evento):
        self._canvas.yview_scroll(int(-evento.delta / 120), "units")


class SourceTab(ttk.Frame):

    GUARDADO_MS = 700

    def __init__(self, parent, studio):
        super().__init__(parent)
        self.studio = studio
        self.base_dir = studio.base_dir
        self.root_dir = app_runner.project_dir(self.base_dir)
        self.data_dir = os.path.join(self.root_dir, "data")
        self.models_dir = os.path.join(self.root_dir, "bill-counter", "app", "models")
        self.env_path = os.path.join(self.root_dir, ".env")

        env = sl.env_read(self.env_path)
        self.var_tipo = tk.StringVar(
            value="rtsp" if sl.is_rtsp(env.get("VIDEO_SOURCE", "")) else "archivo")
        self.var_source = tk.StringVar(value=env.get("VIDEO_SOURCE", "/data/test.mp4"))
        self.var_model = tk.StringVar(value=env.get("MODEL", "models/billetes.pt"))
        self.var_conf = tk.DoubleVar(value=float(env.get("CONF", "0.3") or 0.3))
        self.var_minf = tk.IntVar(value=int(env.get("MIN_FRAMES", "3") or 3))
        self.var_close = tk.IntVar(value=int(env.get("CLOSE_AFTER", "12") or 12))
        self.var_conteo = tk.StringVar(value=_etiqueta_modo(
            env.get("MODO_CONTEO", MODO_POR_DEFECTO)))
        self.var_sostiene = tk.StringVar(
            value="Izquierda" if (env.get("SOSTIENE", "izq") or "izq") == "izq"
            else "Derecha")
        self.var_loop = tk.BooleanVar(
            value=str(env.get("LOOP", "")).lower() in ("1", "true", "yes"))
        self.var_pub = tk.IntVar(value=int(env.get("PUBLISH_EVERY", "1") or 1))
        self.var_ancho = tk.IntVar(value=int(env.get("PUBLISH_WIDTH", "960") or 960))

        # La zona de conteo, normalizada 0..1, o None. Vive en data/zones.json,
        # que es el MISMO archivo que relee el detector: se dibuja con el
        # detector andando y el cambio se ve en la corrida siguiente sin
        # reiniciar nada.
        self.zonas_path = os.path.join(self.data_dir, "zones.json")
        self._zona = sl.zona_leer(self.zonas_path)
        self._arrastre = None

        self._after_env = None
        self._cargando = True
        self._aplicado = {}

        self._build()
        self._aplicado = dict(self._params())
        self.after(900, self._tick_status)

    # ------------------------------------------------------------------ UI
    def _build(self):
        cont = ttk.Frame(self)
        cont.pack(fill="both", expand=True, **PAD)

        # El panel derecho PRIMERO y con ancho fijo: con pack, el que se
        # empaqueta antes reserva su espacio. Al reves, el izquierdo con
        # expand=True se lo come y este queda cortado afuera de la ventana.
        der = ttk.Frame(cont, width=340)
        der.pack(side="right", fill="y")
        der.pack_propagate(False)
        izq = ttk.Frame(cont)
        izq.pack(side="left", fill="both", expand=True, padx=(0, 10))

        pf = ttk.LabelFrame(izq, text="Preview en vivo (lo que ve el detector)")
        pf.pack(fill="both", expand=True)
        self.canvas = preview.PreviewVivo(
            pf, lambda: app_runner.web_url(self.base_dir), width=640, height=380)
        self.preview_widget = self.canvas     # el Studio lo pausa al cambiar de pestaña
        self.canvas.pack(fill="both", expand=True, padx=4, pady=4)
        # Se repinta despues de CADA frame: el rectangulo es un item del canvas
        # y el frame nuevo lo taparia.
        self.canvas.al_pintar = self._pintar_zona
        self.canvas.bind("<ButtonPress-1>", self._zona_empieza)
        self.canvas.bind("<B1-Motion>", self._zona_arrastra)
        self.canvas.bind("<ButtonRelease-1>", self._zona_termina)
        self.canvas.iniciar()

        # La barra de la zona: solo aparece en modo zona. Un control que no
        # hace nada en el modo elegido es peor que uno que no esta.
        self.barra_zona = ttk.Frame(izq)
        self.lbl_zona = ttk.Label(self.barra_zona, foreground=GRIS, wraplength=520,
                                  justify="left")
        self.lbl_zona.pack(side="left", padx=(2, 8))
        ttk.Button(self.barra_zona, text="Borrar zona",
                   command=self._zona_borrar).pack(side="right")

        scroll = ScrollFrame(der)
        scroll.pack(fill="both", expand=True)
        col = scroll.interior

        ff = ttk.LabelFrame(col, text="Fuente")
        ff.pack(fill="x")
        fila = ttk.Frame(ff)
        fila.pack(anchor="w", padx=8, pady=(6, 2))
        for val, lbl in (("archivo", "Video"), ("rtsp", "Cámara (RTSP)")):
            ttk.Radiobutton(fila, text=lbl, variable=self.var_tipo, value=val,
                            command=self._cambio_tipo).pack(side="left", padx=(0, 10))
        ttk.Entry(ff, textvariable=self.var_source).pack(fill="x", padx=8, pady=2)
        self.btn_elegir = ttk.Button(ff, text="Elegir video…", command=self._elegir_video)
        self.btn_elegir.pack(anchor="w", padx=8, pady=(2, 8))

        mf = ttk.LabelFrame(col, text="Modelo")
        mf.pack(fill="x", pady=(8, 0))
        self.cb_model = ttk.Combobox(mf, textvariable=self.var_model)
        self.cb_model.pack(fill="x", padx=8, pady=(6, 2))
        fm = ttk.Frame(mf)
        fm.pack(anchor="w", padx=8, pady=(2, 8))
        ttk.Button(fm, text="Cargar modelo…", command=self._cargar_modelo).pack(side="left")
        ttk.Button(fm, text="Actualizar", command=self._refrescar_modelos).pack(
            side="left", padx=6)

        cf = ttk.LabelFrame(col, text="Conteo")
        cf.pack(fill="x", pady=(8, 0))
        # QUE cuenta el detector va PRIMERO: es la decisión más grande del
        # sistema, y decide cuáles de los controles de abajo hacen algo.
        ttk.Label(cf, text="Un billete es:", foreground=GRIS).pack(
            anchor="w", padx=8, pady=(6, 0))
        ttk.Combobox(cf, textvariable=self.var_conteo, state="readonly",
                     values=[t for t, _v in MODOS], width=32).pack(
                         anchor="w", padx=8, pady=(2, 0))
        self.lbl_conteo = ttk.Label(cf, foreground=GRIS, wraplength=300,
                                    justify="left")
        self.lbl_conteo.pack(anchor="w", padx=8, pady=(2, 6))

        # Solo del modo gesto. Es la hipotesis de arranque: el detector la
        # corrige solo mirando cual de las dos manos se mueve menos.
        self.fila_sostiene = ttk.Frame(cf)
        ttk.Label(self.fila_sostiene, text="Sostiene el fajo:",
                  foreground=GRIS).pack(side="left")
        self.combo_sostiene = ttk.Combobox(
            self.fila_sostiene, textvariable=self.var_sostiene, state="readonly",
            values=["Izquierda", "Derecha"], width=12)
        self.combo_sostiene.pack(side="left", padx=(8, 0))

        g = ttk.Frame(cf)
        g.pack(anchor="w", padx=8, pady=(0, 2))
        # `solo_track`: el control no hace NADA en modo linea. Se apaga en vez
        # de esconderse -- esconderlo dejaría el hueco sin explicación, y
        # dejarlo prendido es peor: se toca un número, no cambia nada, y no hay
        # forma de saber si el sistema lo ignoró o si no servía para esto.
        self._solo_track = []
        for r, (txt, var, a, b, inc, solo_track) in enumerate((
                ("Confianza mínima", self.var_conf, 0.05, 0.95, 0.05, False),
                ("Frames mínimos", self.var_minf, 1, 60, 1, True),
                ("Cerrar tras", self.var_close, 1, 59, 1, True),
                ("Publicar 1 de cada", self.var_pub, 1, 30, 1, False),
                ("Ancho del preview", self.var_ancho, 0, 3840, 160, False))):
            lbl = ttk.Label(g, text=txt + ":", width=18, anchor="w")
            lbl.grid(row=r, column=0, sticky="w", pady=1)
            spin = ttk.Spinbox(g, textvariable=var, from_=a, to=b,
                               increment=inc, width=8)
            spin.grid(row=r, column=1, sticky="w", pady=1)
            if solo_track:
                self._solo_track.append((lbl, spin))

        self.var_conteo.trace_add("write", lambda *_a: self._explicar_conteo())
        self._explicar_conteo()

        ttk.Checkbutton(cf, text="Repetir el video en loop",
                        variable=self.var_loop).pack(anchor="w", padx=8, pady=(2, 8))

        self.barra = ttk.Frame(col)
        self.lbl_pendiente = ttk.Label(self.barra, text="", foreground="#b26a00",
                                       wraplength=300)
        self.lbl_pendiente.pack(fill="x")
        ttk.Button(self.barra, text="Aplicar al detector",
                   command=self._aplicar).pack(fill="x", pady=(4, 0))
        self.lbl_env = ttk.Label(col, text="Los cambios se guardan solos.",
                                 foreground=GRIS, wraplength=300)
        self.lbl_env.pack(anchor="w", pady=(8, 0))
        # Lo usan los mensajes cortos de la columna. Queda aunque ya no haya
        # zonas que anunciar: _elegir_video y _cargar_modelo escriben aca.
        self.lbl_zona = self.lbl_env

        vf = ttk.LabelFrame(col, text="En vivo")
        vf.pack(fill="x", pady=(10, 0))
        self.txt_vivo = tk.Text(vf, height=6, wrap="none", background="#111",
                                foreground="#ddd", relief="flat", padx=8, pady=6)
        self.txt_vivo.pack(fill="x", padx=4, pady=4)

        self._cambio_tipo()
        self._refrescar_modelos()
        for var in (self.var_source, self.var_model, self.var_conf, self.var_minf,
                    self.var_close, self.var_conteo, self.var_loop,
                    self.var_pub, self.var_ancho):
            var.trace_add("write", lambda *_a: self._programar_env())
        self._cargando = False

    # ---------------------------------------------------------- fuente
    def _cambio_tipo(self):
        archivo = self.var_tipo.get() == "archivo"
        self.btn_elegir.config(state="normal" if archivo else "disabled")
        if not archivo and not sl.is_rtsp(self.var_source.get()):
            self.var_source.set("rtsp://usuario:password@192.168.1.50:554/Streaming/Channels/101")

    def _elegir_video(self):
        ruta = filedialog.askopenfilename(
            title="Elegí un video", initialdir=self.data_dir,
            filetypes=[("Video", " ".join("*" + e for e in sl.VIDEO_EXT)), ("Todos", "*.*")])
        if not ruta:
            return
        destino = sl.container_path(ruta, self.data_dir)
        if destino is None:
            nombre = os.path.basename(ruta)
            if not messagebox.askyesno("Fuera de data/",
                                       "El contenedor solo lee archivos de data/.\n\n"
                                       "¿Copio «%s» ahí?" % nombre):
                return
            try:
                os.makedirs(self.data_dir, exist_ok=True)
                shutil.copy2(ruta, os.path.join(self.data_dir, nombre))
            except OSError as exc:
                messagebox.showerror("No pude copiar", str(exc))
                return
            destino = "/data/" + nombre
            self.studio.log("copiado a data/%s" % nombre)
        self.var_source.set(destino)

    def _cargar_modelo(self):
        ruta = filedialog.askopenfilename(
            title="Elegí el modelo entrenado",
            filetypes=[("Modelo YOLO", "*.pt *.onnx"), ("Todos", "*.*")])
        if not ruta:
            return
        nombre = os.path.basename(ruta)
        destino = os.path.join(self.models_dir, nombre)
        if os.path.abspath(ruta) != os.path.abspath(destino):
            if os.path.exists(destino) and not messagebox.askyesno(
                    "Ya existe", "Ya hay un «%s» en models/. ¿Lo reemplazo?" % nombre):
                return
            try:
                os.makedirs(self.models_dir, exist_ok=True)
                shutil.copy2(ruta, destino)
            except OSError as exc:
                messagebox.showerror("No pude copiar el modelo", str(exc))
                return
            self.studio.log("modelo copiado a models/%s" % nombre)
        self._refrescar_modelos()
        self.var_model.set("models/" + nombre)

    def _refrescar_modelos(self):
        self.cb_model.config(values=sl.list_models(self.models_dir) + ["yolo11n.pt"])

    # ------------------------------------------------------------ .env
    def _params(self):
        try:
            return {"VIDEO_SOURCE": self.var_source.get().strip(),
                    "MODEL": self.var_model.get().strip() or "yolo11n.pt",
                    "CONF": "%.2f" % float(self.var_conf.get()),
                    "MIN_FRAMES": str(int(self.var_minf.get())),
                    "CLOSE_AFTER": str(int(self.var_close.get())),
                    "MODO_CONTEO": _valor_modo(self.var_conteo.get()),
                    "SOSTIENE": ("izq" if self.var_sostiene.get() == "Izquierda"
                                 else "der"),
                    "LOOP": "true" if self.var_loop.get() else "",
                    "PUBLISH_EVERY": str(int(self.var_pub.get())),
                    "PUBLISH_WIDTH": str(int(self.var_ancho.get()))}
        except (tk.TclError, ValueError):
            return {}

    def guardar_pendientes(self):
        """Escribe YA lo que estaba esperando el debounce.

        El autoguardado espera GUARDADO_MS despues del ultimo tecleo. Si el
        Studio se cierra dentro de esa ventana el cambio se pierde en silencio,
        que es la peor forma de perderlo: el usuario lo vio escrito en pantalla.
        Lo llama el cierre de la ventana."""
        if self._after_env:
            self.after_cancel(self._after_env)
            self._after_env = None
            self._guardar_env()

    def _explicar_conteo(self):
        """Dice que hace cada modo, y apaga lo que ese modo no usa.

        «Frames minimos» y «Cerrar tras» son del modelo por track: los dos
        cuentan frames del MISMO id. En modo gesto no hay id que sostener, asi
        que el detector ni los mira. Se apagan en vez de esconderse: el hueco
        no se explicaria solo, y dejarlos prendidos es peor -- se toca un
        numero, no cambia nada, y no hay forma de saber si el sistema lo ignoro
        o si ese control nunca sirvio para esto."""
        modo = _valor_modo(self.var_conteo.get())
        por_gesto = modo == "gesto"
        por_zona = modo == "zona"
        if por_zona:
            txt = ("Se cuenta cada billete que ENTRA a la zona. Lo que ya "
                   "estaba adentro cuando apareció no cuenta: entrar es el "
                   "evento, estar no.\n"
                   "Dibujá la zona arrastrando sobre el preview.\n"
                   "«Frames mínimos» y «Cerrar tras» no se usan en este modo.")
        elif por_gesto:
            txt = ("Se cuenta cada vez que la mano que cuenta va a buscar otro "
                   "billete al fajo. No mira el billete para decidir cuándo: "
                   "mira las manos, así que da igual si el tracker le cambia "
                   "el id.\n"
                   "«Frames mínimos» y «Cerrar tras» no se usan en este modo.")
        else:
            txt = ("Cada track que se ve suficientes frames es un billete. "
                   "Depende de que el tracker no pierda el id, y lo pierde "
                   "cuando pasa una mano o se reordena el fajo.")
        self.lbl_conteo.config(text=txt)
        for lbl, spin in getattr(self, "_solo_track", ()):
            apagado = por_gesto or por_zona
            spin.configure(state="disabled" if apagado else "normal")
            lbl.configure(foreground=GRIS if apagado else "")
        barra = getattr(self, "barra_zona", None)
        if barra is not None:
            if por_zona:
                barra.pack(fill="x", pady=(6, 0))
            else:
                barra.pack_forget()
        self._decir_zona()
        fila = getattr(self, "fila_sostiene", None)
        if fila is not None:
            if por_gesto:
                fila.pack(anchor="w", padx=8, pady=(0, 6))
            else:
                fila.pack_forget()

    # --------------------------------------------------------- zona de conteo
    def _en_modo_zona(self):
        return _valor_modo(self.var_conteo.get()) == "zona"

    def _pintar_zona(self):
        """Dibuja la zona guardada y la que se esta arrastrando.

        Se llama despues de cada frame del preview: el rectangulo es un item
        del canvas y la imagen nueva lo taparia. Repintar cuesta dos llamadas
        por frame y ahorra la pregunta "¿quedo guardada o no?"."""
        c = self.canvas
        c.delete("zona")
        if not self._en_modo_zona():
            return
        for coords, color, guion in ((self._zona, "#3ddc84", ()),
                                     (self._arrastre, "#9aa3b2", (4, 3))):
            if not coords:
                continue
            x1, y1, x2, y2 = c.a_px(coords)
            c.create_rectangle(x1, y1, x2, y2, outline=color, width=2,
                               dash=guion or None, tags="zona")
        if self._zona:
            x1, y1, _x2, _y2 = c.a_px(self._zona)
            c.create_text(x1 + 6, y1 + 10, text="zona de conteo", anchor="w",
                          fill="#3ddc84", tags="zona")

    def _zona_empieza(self, ev):
        if not self._en_modo_zona():
            return
        if not getattr(self.canvas, "hay_frame", False):
            # Sin un frame no hay contra que medir: el rectangulo saldria de un
            # tamano inventado y la zona quedaria en cualquier lado. Se dice, en
            # vez de guardar una zona equivocada sin avisar.
            self.lbl_zona.config(
                text="Todavia no llego ningun frame del detector: sin preview "
                     "no se puede ubicar la zona. Prendelo y volve a probar.")
            return
        self._arrastre = list(self.canvas.norm(ev.x, ev.y)) * 2

    def _zona_arrastra(self, ev):
        if self._arrastre is None:
            return
        x, y = self.canvas.norm(ev.x, ev.y)
        self._arrastre[2], self._arrastre[3] = x, y
        self._pintar_zona()

    def _zona_termina(self, _ev):
        """Al soltar se guarda sola. Sin boton: un dibujo que hay que confirmar
        aparte es un dibujo que la mitad de las veces no se guarda."""
        if self._arrastre is None:
            return
        x1, y1, x2, y2 = self._arrastre
        self._arrastre = None
        caja = [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)]
        if (caja[2] - caja[0]) < 0.02 or (caja[3] - caja[1]) < 0.02:
            # Un click suelto no es una zona. Se ignora en vez de dejar una
            # zona de un pixel adentro de la cual no entra nada.
            self._pintar_zona()
            return
        self._zona = caja
        self._guardar_zona()

    def _zona_borrar(self):
        self._zona = None
        self._guardar_zona()

    def _guardar_zona(self):
        try:
            sl.zona_guardar(self.zonas_path, self._zona)
            self.studio.log("zona de conteo guardada" if self._zona
                            else "zona de conteo borrada")
        except OSError as exc:
            messagebox.showerror("BillCount Studio",
                                 "No pude guardar la zona: %s" % exc)
        self._pintar_zona()
        self._decir_zona()

    def _decir_zona(self):
        lbl = getattr(self, "lbl_zona", None)
        if lbl is None:
            return
        if self._zona:
            x1, y1, x2, y2 = self._zona
            lbl.config(text="Zona: %d%% × %d%% del cuadro. Arrastrá para "
                            "redibujarla." % (round((x2 - x1) * 100),
                                              round((y2 - y1) * 100)))
        else:
            lbl.config(text="Sin zona: el detector no va a contar nada. "
                            "Arrastrá sobre el preview para dibujarla.")

    def _programar_env(self):
        if self._cargando:
            return
        if self._after_env:
            self.after_cancel(self._after_env)
        self._after_env = self.after(self.GUARDADO_MS, self._guardar_env)

    def _guardar_env(self):
        self._after_env = None
        actuales = self._params()
        if not actuales:
            return
        if int(self.var_close.get()) >= 60:
            self.lbl_env.config(text="«Cerrar tras» tiene que ser menor que 60, el "
                                     "track_buffer de ByteTrack.")
            return
        try:
            sl.env_write(self.env_path, actuales)
        except OSError as exc:
            self.lbl_env.config(text="No pude escribir el .env: %s" % exc)
            return
        self.lbl_env.config(text="Guardado.")
        self._revisar_pendientes()

    def _revisar_pendientes(self):
        """Que parametros cambiaron y todavia no llegaron al detector.

        Devuelve la lista ademas de mostrarla: asi un test puede preguntar por
        el estado en vez de leer una etiqueta."""
        actuales = self._params()
        cambios = [k for k in PARAMS if actuales.get(k) != self._aplicado.get(k)]
        if not cambios:
            self.barra.pack_forget()
            return []
        self.lbl_pendiente.config(text="Sin aplicar: %s."
                                       % ", ".join(LEGIBLE.get(k, k) for k in cambios))
        self.barra.pack(fill="x", pady=(10, 0))
        return cambios

    def _aplicar(self):
        if self._after_env:
            self.after_cancel(self._after_env)
            self._guardar_env()
        objetivo = self._params()
        self.lbl_env.config(text="Recreando el detector…")

        def listo(rc):
            if rc == 0:
                self._aplicado = objetivo
                self.lbl_env.config(text="Aplicado.")
                self._revisar_pendientes()
            else:
                self.lbl_env.config(text="Falló (rc=%s), mirá la consola." % rc)

        self.studio.run_compose(
            app_runner.build_cmd("up", services=["bill-counter"], build=False,
                                 force_recreate=True),
            "Aplicar", al_terminar=listo, servicios=["bill-counter"])

    # ------------------------------------------------------------- zona
    def _url(self, path):
        return app_runner.web_url(self.base_dir) + path

    # ---- dibujar -------------------------------------------------------
    #
    # Dos formas de marcar una zona, y las dos existen por una razon distinta:
    #
    #   RECTANGULO  dos movimientos y listo. Es el 90% de los casos (una bandeja
    #               apoyada derecha) y es lo que estaba antes, asi que sigue
    #               siendo lo que pasa si arrastras sin pensar.
    #   POLIGONO    click por vertice. Para una bandeja en diagonal o una mesa
    #               con una esquina ocupada, donde el rectangulo obliga a elegir
    #               entre dejar billetes afuera o media oficina adentro.
    #
    # Adentro del sistema los dos son un poligono: el rectangulo es el caso de
    # cuatro puntos. Una sola forma que mantener, probar y explicar.


    def _tick_status(self):
        def work():
            try:
                s = sl.get_json(self._url("/api/status"), timeout=3)
            except Exception:
                s = None
            self.after(0, self._mostrar_status, s)

        threading.Thread(target=work, daemon=True).start()
        self.after(2000, self._tick_status)

    def _mostrar_status(self, s):
        if not s:
            texto = "  sin conexión con la web"
        elif not s.get("live"):
            texto = "  el detector no está publicando"
        else:
            texto = "\n".join([
                "  billetes        %s" % s.get("bills", "-"),
                "  fragmentos      %s" % s.get("fragments", "-"),
                "  en cuadro       %s" % s.get("open_tracks", "-"),
                "  fuera de zona   %s" % s.get("out_of_zone", "-"),
                "  fps             %s" % s.get("fps", "-"),
                "  frame           %s" % s.get("frame", "-"),
            ])
        self.txt_vivo.config(state="normal")
        self.txt_vivo.delete("1.0", "end")
        self.txt_vivo.insert("end", texto)
        self.txt_vivo.config(state="disabled")
