#!/usr/bin/env python3
"""
BillCount Studio -- correr la app y calibrar, sin escribir comandos.

  1 - Correr app       levantar / parar / reconstruir los contenedores.
  2 - Fuente y prueba  el video en vivo y TODO lo que lo afecta: que mirar, con
                       que modelo, los parametros del conteo, la zona y los
                       colores. Todo en la misma pantalla donde se ve el efecto.

Las pestanas de dataset (extraer frames, etiquetar, entrenar) no estan: cuando
haga falta entrenar el modelo de billetes se usa Inteliax Studio, que ya las
tiene. Aca no se entrena, se opera.

Correr:
    python billcount_studio.py
o doble clic en "BillCount Studio.bat".

Requisitos: Docker y Python con tkinter (viene con Python en Windows).
Opcional: Pillow, SOLO para ver el preview dentro del Studio
(`pip install pillow`). Sin Pillow todo lo demas sigue andando y el preview se
mira en el navegador.

Lo que sigue sin necesitar: opencv, torch y ultralytics. Esta app no procesa
video ni corre modelos -- lee el frame que el detector ya publico.
"""

import os
import threading
import webbrowser

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

import app_runner
import source_tab

PAD = dict(padx=8, pady=6)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class Studio(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("BillCount Studio")
        self.geometry("1120x720")
        self.minsize(900, 600)
        self.base_dir = BASE_DIR

        # --- estado de la pestana "Correr app" ---
        self._run_busy = False          # hay un comando docker corriendo
        self._run_refreshing = False    # hay un refresco de estado en curso (evita apilar)
        self._run_last_running = False  # ultimo estado: hay algo corriendo (para los botones)
        self._logs_stop = True          # el streaming de logs esta frenado
        self._anim_tipo = None          # None | "subiendo" | "bajando"
        self._anim_paso = 0
        self._transicion = set()        # que servicios estan cambiando AHORA
        self._ultimo_estado = set()     # que estaba corriendo en el ultimo refresco
        self._ultimo_texto = ""

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=12, pady=12)
        # Tab 1 PRIMERO: crea la consola que tab 2 usa para loguear.
        self.tab_correr = self._build_runapp(nb)
        self.tab_fuente = source_tab.SourceTab(nb, self)
        nb.add(self.tab_correr, text="  1 - Correr app  ")
        nb.add(self.tab_fuente, text="  2 - Fuente y prueba  ")

        # Solo la pestana visible transmite: dos preview decodificando video a la
        # vez duplican el trabajo para pintar algo que nadie esta mirando.
        self._nb = nb
        self._tabs = [self.tab_correr, self.tab_fuente]
        nb.bind("<<NotebookTabChanged>>", self._cambio_de_pestana)

        self.status = tk.StringVar(value="Listo.")
        ttk.Label(self, textvariable=self.status, relief="sunken",
                  anchor="w").pack(fill="x", side="bottom")

        self.protocol("WM_DELETE_WINDOW", self._cerrar)

    def _cerrar(self):
        """Cierra el Studio apagando lo que quedo prendido.

        Sin esto los hilos de red de los preview siguen pidiendo frames despues
        de cerrar la ventana: la ventana desaparece pero el proceso queda vivo.
        Los contenedores NO se tocan -- el detector sigue contando aunque el
        Studio este cerrado, que es justamente para lo que existe."""
        self._logs_stop = True
        self._anim_tipo = None
        for tab in self._tabs:
            vista = getattr(tab, "preview_widget", None)
            if vista is not None:
                try:
                    vista.detener()
                except Exception:
                    pass
            guardar = getattr(tab, "guardar_pendientes", None)
            if callable(guardar):
                try:
                    guardar()
                except Exception:
                    pass
        self.destroy()

    def _estado_contenedores(self, tipo, texto, servicios=()):
        """Deja constancia en la consola de lo que se esta haciendo.

        Antes esto movia un circulito que latia arriba de la consola. Se fue:
        la consola ya dice todo lo que pasa linea por linea, y el resultado
        queda en la barra de estado de abajo -- el titilante era una tercera
        copia de la misma informacion, moviendose."""
        self._estado_tipo = tipo
        self._estado_servicios = tuple(servicios)
        if texto:
            self._run_log(texto)

    def _cambio_de_pestana(self, _evt=None):
        """Pausa el video de las pestanas que no se ven."""
        try:
            actual = self._nb.nametowidget(self._nb.select())
        except Exception:
            return
        for tab in self._tabs:
            vista = getattr(tab, "preview_widget", None)
            if vista is None:
                continue
            (vista.reanudar if tab is actual else vista.pausar)()

    def log(self, msg):
        """Escribe en la consola de la pestana 1. Lo usan las otras pestanas."""
        self._run_log(msg)

    def run_compose(self, cmd, label, al_terminar=None, tipo="subiendo", servicios=()):
        """Corre UN comando docker compose con el mismo candado que los botones.

        Existe para que otras pestanas puedan recrear un contenedor sin duplicar
        el manejo de 'busy', la consola y el refresco de estado -- y sobre todo
        sin poder pisar un comando que ya esta corriendo."""
        if self._run_busy:
            self.log("… hay un comando corriendo, esperá a que termine (mirá la consola).")
            return
        self._run_busy = True
        self._run_apply_buttons(self._run_last_running)
        self._estado_contenedores(tipo, "%s…" % label, servicios)

        def work():
            try:
                rc = app_runner.run_stream(cmd, self._run_dir(),
                                           lambda ln: self.after(0, self._run_log, ln))
            except Exception as exc:
                self.after(0, self._run_log, "error: %s" % exc)
                rc = 1
            self.after(0, self._run_action_done, label, rc)
            if al_terminar is not None:
                self.after(0, al_terminar, rc)

        self.after(0, self._run_log, "$ " + " ".join(cmd))
        threading.Thread(target=work, daemon=True).start()

    def _set_status(self, msg):
        self.status.set(msg)
        self.update_idletasks()

    # ---- pestana: correr app --------------------------------------------- #
    def _build_runapp(self, parent):
        f = ttk.Frame(parent)
        ttk.Label(f, text="Correr la app (Docker) sin comandos a mano.",
                  font=("", 10, "bold")).pack(anchor="w", **PAD)

        mid = ttk.Frame(f)
        mid.pack(fill="both", expand=True, **PAD)

        # Izquierda: estado de los contenedores EN VIVO (se auto-refresca).
        stf = ttk.LabelFrame(mid, text="Contenedores (en vivo)")
        stf.pack(side="left", fill="both", padx=(0, 8))
        self.run_status = tk.Text(stf, width=44, height=18, wrap="none",
                                  background="#111", foreground="#ddd")
        self.run_status.pack(fill="both", expand=True, padx=4, pady=4)

        # Derecha: elegir QUE levantar + acciones + consola.
        right = ttk.Frame(mid)
        right.pack(side="right", fill="both", expand=True)

        btns = ttk.Frame(right)
        btns.pack(fill="x", pady=6)
        self.run_start_btn = ttk.Button(btns, text="Iniciar", command=self._run_start)
        self.run_start_btn.pack(side="left")
        self.run_restart_btn = ttk.Button(btns, text="Reiniciar", command=self._run_restart)
        self.run_restart_btn.pack(side="left", padx=6)
        self.run_stop_btn = ttk.Button(btns, text="Detener", command=self._run_stop)
        self.run_stop_btn.pack(side="left")
        self.run_rebuild_btn = ttk.Button(btns, text="Reconstruir", command=self._run_rebuild)
        self.run_rebuild_btn.pack(side="left", padx=6)
        ttk.Button(btns, text="Abrir web", command=self._run_open_web).pack(side="left", padx=6)
        self.run_reset_btn = ttk.Button(btns, text="Resetear la base…",
                                        command=self._resetear_base)
        self.run_reset_btn.pack(side="right")

        cof = ttk.LabelFrame(right, text="Consola")
        cof.pack(fill="both", expand=True)
        self.run_console = scrolledtext.ScrolledText(cof, height=10, wrap="word",
                                                     background="#111", foreground="#ddd")
        self.run_console.pack(fill="both", expand=True, padx=4, pady=4)

        self._run_apply_buttons(False)          # arranca detenido -> solo Iniciar activo
        self.after(700, self._run_autorefresh)  # estado en vivo cada 3s -> ajusta los botones
        return f

    # ---- helpers ---------------------------------------------------------- #
    def _run_dir(self):
        return app_runner.project_dir(BASE_DIR)

    def _run_log(self, line):
        self.run_console.insert("end", str(line) + "\n")
        self.run_console.see("end")

    def _run_open_web(self):
        webbrowser.open(app_runner.web_url(BASE_DIR))

    def _run_selected(self):
        """Los modulos que se levantan. Son TODOS: el conteo de billetes es el
        unico que hay y siempre tiene que estar arriba, asi que elegirlo era una
        casilla que nadie destildaba nunca."""
        return [n for n, _label, _f in app_runner.MODULES]

    def _all_module_files(self):
        """Compose-files de modulos que EXISTEN (para ps/stop/restart de todo)."""
        root = self._run_dir()
        return [f for _s, _l, f in app_runner.MODULES
                if f and os.path.exists(os.path.join(root, f))]

    def _run_module_files(self, services):
        """Compose-files de los modulos elegidos que existen (para el `up`)."""
        root, out = self._run_dir(), []
        for s in services:
            f = app_runner.module_file(s)
            if f and f not in out and os.path.exists(os.path.join(root, f)):
                out.append(f)
        return out

    # ---- estado en vivo --------------------------------------------------- #
    def _run_autorefresh(self):
        self._run_refresh()
        self.after(3000, self._run_autorefresh)

    def _run_ps_raw(self, cmd, cwd):
        """Salida cruda de `docker compose ps` (o un marcador si falta docker)."""
        lines = []
        try:
            app_runner.run_stream(cmd, cwd, lines.append)
        except FileNotFoundError:
            return "__NODOCKER__"
        except Exception:
            return ""
        return "\n".join(lines)

    GIRO = "|/-\\"

    def _run_status_text(self, running):
        """Estado POR CONTENEDOR: ● corriendo · ○ detenido · girito en transición.

        Que cada uno diga lo suyo importa porque no todos cambian a la vez:
        «Aplicar al detector» recrea uno solo, y ver a los otros quietos es la
        confirmación de que no se tocaron."""
        giro = self.GIRO[(self._anim_paso // 3) % len(self.GIRO)]
        verbo = "levantando…" if self._anim_tipo == "subiendo" else "apagando…"

        def row(servicio, label):
            if servicio in self._transicion:
                return "  %s %-22s %s" % (giro, label, verbo)
            up = servicio in running
            return "  %s %-22s %s" % ("●" if up else "○", label,
                                      "corriendo" if up else "detenido")

        out = ["Base:",
               row("mysql", "Base de datos"),
               row("web", "Web"),
               row("nginx", "Nginx"),
               "", "Módulos:"]
        for name, label, _f in app_runner.MODULES:
            out.append(row(name, label))
        return "\n".join(out)

    def _repintar_estado(self):
        """Redibuja con lo ÚLTIMO que se supo, sin volver a preguntarle a Docker:
        preguntar cuesta unos 200 ms y esto corre varias veces por segundo."""
        texto = self._run_status_text(self._ultimo_estado)
        if texto == self._ultimo_texto:
            return
        self._ultimo_texto = texto
        self.run_status.delete("1.0", "end")
        self.run_status.insert("end", texto)

    def _run_refresh(self):
        """Estado en vivo + botones por estado. NO depende de las acciones."""
        if self._run_refreshing:
            return
        self._run_refreshing = True

        def work():
            cmd = app_runner.build_cmd("ps", extra_files=self._all_module_files())
            raw = self._run_ps_raw(cmd, self._run_dir())
            if raw == "__NODOCKER__":
                text, running = "No encuentro 'docker' (¿está en el PATH?)", False
            elif any(m in raw.lower() for m in ("cannot connect", "daemon", "pipe")):
                text, running = "Docker no está corriendo. Abrí Docker Desktop.", False
            else:
                names = app_runner.BASE_SERVICES + [s for s, _l, _f in app_runner.MODULES]
                up = app_runner.running_services(raw, names)
                self._ultimo_estado = up
                text, running = self._run_status_text(up), bool(up)
            self.after(0, self._run_show_status, text, running)

        threading.Thread(target=work, daemon=True).start()

    def _run_show_status(self, text, running):
        self._run_refreshing = False
        self._run_last_running = running
        self._ultimo_texto = text
        self.run_status.delete("1.0", "end")
        self.run_status.insert("end", text)
        self._run_apply_buttons(running)

    def _run_apply_buttons(self, running):
        """Botones por estado: DETENIDO -> solo Iniciar; CORRIENDO -> Reiniciar + Detener.
        Reconstruir esta siempre disponible (build+up: arregla una imagen rota o
        aplica cambios). Mientras un comando corre (busy), todos quedan en pausa."""
        todos = (self.run_start_btn, self.run_restart_btn, self.run_stop_btn,
                 self.run_rebuild_btn, self.run_reset_btn)
        if self._run_busy:
            for b in todos:
                b.config(state="disabled")
            return
        self.run_start_btn.config(state="disabled" if running else "normal")
        self.run_restart_btn.config(state="normal" if running else "disabled")
        self.run_stop_btn.config(state="normal" if running else "disabled")
        self.run_rebuild_btn.config(state="normal")
        # Reiniciar recrea el contenedor, asi que sirve este arriba o no.
        self.run_restart_btn.config(state="normal")
        # Resetear necesita la base ARRIBA: el borrado se hace con un exec
        # adentro del contenedor de mysql.
        self.run_reset_btn.config(state="normal" if running else "disabled")

    # ---- acciones --------------------------------------------------------- #
    def _run_stop_cmds(self):
        """Apagar TODO: el compose base mas los -f de los modulos que existan, asi
        no queda nada colgado."""
        return [(app_runner.build_cmd("stop", extra_files=self._all_module_files()),
                 self._run_dir())]

    def _run_up_cmds(self, build=False):
        """Levantar la BASE + los MODULOS tildados. build=True fuerza --build."""
        modules = self._run_selected()
        services = list(app_runner.BASE_SERVICES) + modules
        return [(app_runner.build_cmd("up", services=services,
                                      extra_files=self._run_module_files(modules),
                                      build=build), self._run_dir())]

    def _run_cmds_for(self, action):
        """Lista de (cmd, cwd) para cada boton:
          Iniciar     -> up (sin build).
          Reiniciar   -> up --force-recreate: contenedores NUEVOS. Es lo unico
                         que hace que se relea el .env y que una corrida sobre
                         un video empiece de cero.
          Reconstruir -> up con --build (arregla imagen rota / aplica cambios).
          Detener     -> stop de TODO."""
        if action == "stop":
            return self._run_stop_cmds()
        if action == "recrear":
            servicios = list(app_runner.BASE_SERVICES) + self._run_selected()
            return [(app_runner.build_cmd("up", services=servicios,
                                          extra_files=self._all_module_files(),
                                          build=False, force_recreate=True),
                     self._run_dir())]
        if action == "rebuild":
            return self._run_up_cmds(build=True)
        return self._run_up_cmds(build=False)

    def _run_action(self, action, label):
        if self._run_busy:
            self._run_log("… hay un comando corriendo, esperá a que termine (mirá la consola).")
            return
        cmds = self._run_cmds_for(action)
        if not cmds:
            messagebox.showinfo("Correr app", "Elegí algo para levantar.")
            return
        self._run_busy = True
        self._run_apply_buttons(self._run_last_running)
        tipo = "bajando" if action == "stop" else "subiendo"
        detalle = " (el primer build puede tardar)" if action == "rebuild" else ""
        todos = app_runner.BASE_SERVICES + [s for s, _l, _f in app_runner.MODULES]
        afectados = todos if action in ("stop", "restart") else \
            list(app_runner.BASE_SERVICES) + self._run_selected()
        self._estado_contenedores(
            tipo, ("Apagando contenedores…" if tipo == "bajando"
                   else "Levantando contenedores…") + detalle, afectados)
        self._set_status("%s…" % label)

        def work():
            rc = 0
            for cmd, cwd in cmds:
                self.after(0, self._run_log,
                           "$ " + " ".join(cmd) + "   (%s)" % os.path.basename(cwd))
                try:
                    r = app_runner.run_stream(cmd, cwd,
                                              lambda ln: self.after(0, self._run_log, ln))
                    rc = rc or r
                except Exception as exc:
                    self.after(0, self._run_log, "error: %s" % exc)
                    rc = 1
            self.after(0, self._run_action_done, label, rc)

        threading.Thread(target=work, daemon=True).start()

    def _run_action_done(self, label, rc):
        self._run_busy = False
        msg = "%s: %s" % (label, "listo" if rc == 0 else "falló (rc=%s)" % rc)
        self._estado_contenedores(None, msg)
        self._set_status(msg)
        self._run_apply_buttons(self._run_last_running)
        self._run_refresh()

    def _run_start(self):
        self._run_action("up", "Iniciar")

    def _run_stop(self):
        self._run_action("stop", "Detener")

    def _run_restart(self):
        """Reiniciar RECREA los contenedores, no los reinicia.

        Un `restart` reusa el contenedor: no relee el .env --docker solo lo mira
        al crearlo-- y con un video como fuente la corrida sigue donde estaba.
        O sea que hacia justo lo que uno NO quiere de un boton que dice
        reiniciar. Antes esto estaba en un segundo boton, "Correr de nuevo", y
        tener dos botones que se llaman parecido y hacen cosas distintas es peor
        que tener uno solo que hace la que sirve."""
        self._run_action("recrear", "Reiniciar")

    def _run_rebuild(self):
        self._run_action("rebuild", "Reconstruir")

    def _resetear_base(self):
        """Borra los billetes contados. Con confirmacion ESCRITA.

        Un dialogo de si/no se contesta sin leer. Tener que escribir la palabra
        obliga a mirar que dice, que es justo lo que uno quiere cuando lo que
        esta del otro lado es el libro contable del arqueo."""
        if self._run_busy:
            self._set_status("esperá a que termine lo que está corriendo.")
            return
        Confirmacion(self, self._hacer_reset)

    def _hacer_reset(self, borrar_fotos):
        cmd = ["docker", "compose", "exec", "-T", "mysql", "mysql",
               "-u" + app_runner.env_val(self.base_dir, "DB_USER", "billcount_app"),
               "-p" + app_runner.env_val(self.base_dir, "DB_PASSWORD", "devapp"),
               app_runner.env_val(self.base_dir, "DB_NAME", "billcount"),
               "-e", "DELETE FROM bill_images; DELETE FROM bill_reads; "
                     "DELETE FROM bills; DELETE FROM count_sessions; "
                     "DELETE FROM detector_heartbeats; "
                     "SELECT COUNT(*) AS billetes_restantes FROM bills;"]

        def despues(rc):
            if rc == 0 and borrar_fotos:
                self._borrar_snapshots()
            if rc == 0:
                # `DELETE FROM count_sessions` se lleva la sesion que el
                # detector tiene abierta en memoria. Antes eso hacia rebotar
                # TODOS los billetes contra la foreign key hasta reiniciarlo, y
                # en el video no se veia nada. Ahora el detector abre una
                # sesion nueva solo; se dice igual para que el numero de sesion
                # nuevo no aparezca de la nada.
                self._run_log("… si el detector estaba contando, abre una "
                              "sesion nueva sola y sigue.")
            self._run_refresh()

        self.run_compose(cmd, "Resetear la base", al_terminar=despues,
                         tipo="bajando", servicios=[])

    def _borrar_snapshots(self):
        """Las fotos de billetes que ya no existen en la tabla no le sirven a
        nadie, y la carpeta se llena de archivos que no son de ninguna corrida."""
        import shutil
        carpeta = os.path.join(self._run_dir(), "data", "snapshots")
        try:
            n = sum(len(f) for _r, _d, f in os.walk(carpeta))
            shutil.rmtree(carpeta, ignore_errors=True)
            os.makedirs(carpeta, exist_ok=True)
            self._run_log("… borradas %d fotos de data/snapshots." % n)
        except OSError as exc:
            self._run_log("no pude borrar las fotos: %s" % exc)

    # ---- logs en vivo ----------------------------------------------------- #
class Confirmacion(tk.Toplevel):
    """Pide escribir BORRAR para resetear la base.

    Un dialogo de si/no se contesta sin leer -- el dedo va al boton de la
    derecha antes que los ojos al texto. Tener que ESCRIBIR la palabra obliga a
    mirar que dice, que es exactamente lo que uno quiere cuando del otro lado
    esta el libro contable del arqueo."""

    PALABRA = "BORRAR"

    def __init__(self, padre, al_confirmar):
        super().__init__(padre)
        self.al_confirmar = al_confirmar
        self.title("Resetear la base")
        self.resizable(False, False)
        self.transient(padre)

        marco = ttk.Frame(self, padding=16)
        marco.pack(fill="both", expand=True)
        ttk.Label(marco, text="Esto BORRA todos los billetes contados.",
                  font=("", 10, "bold")).pack(anchor="w")
        ttk.Label(marco, foreground="#8b93a3", wraplength=380, justify="left",
                  text="También las lecturas, las fotos asociadas y las corridas. "
                       "Sirve para arrancar una medición desde cero.\n\n"
                       "No toca las denominaciones, las zonas ni las cámaras.").pack(
                           anchor="w", pady=(4, 12))

        self.var_fotos = tk.BooleanVar(value=True)
        ttk.Checkbutton(marco, variable=self.var_fotos,
                        text="Borrar también las fotos de data/snapshots").pack(anchor="w")
        ttk.Label(marco, foreground="#8b93a3", wraplength=380, justify="left",
                  text="Si quedan, son fotos de billetes que ya no existen en la "
                       "tabla.").pack(anchor="w", padx=(22, 0), pady=(0, 12))

        ttk.Label(marco, text="Escribí %s para confirmar:" % self.PALABRA).pack(anchor="w")
        self.var_txt = tk.StringVar()
        self.entrada = ttk.Entry(marco, textvariable=self.var_txt, width=24)
        self.entrada.pack(anchor="w", pady=(4, 12))
        self.var_txt.trace_add("write", lambda *_a: self._revisar())

        fila = ttk.Frame(marco)
        fila.pack(fill="x")
        ttk.Button(fila, text="Cancelar", command=self.destroy).pack(side="right")
        self.btn = ttk.Button(fila, text="Borrar todo", command=self._confirmar)
        self.btn.pack(side="right", padx=(0, 8))
        self.btn.config(state="disabled")

        self.bind("<Escape>", lambda _e: self.destroy())
        self.entrada.bind("<Return>", lambda _e: self._confirmar())
        self.entrada.focus_set()
        self.grab_set()

    def _revisar(self):
        ok = self.var_txt.get().strip().upper() == self.PALABRA
        self.btn.config(state="normal" if ok else "disabled")

    def _confirmar(self):
        if self.var_txt.get().strip().upper() != self.PALABRA:
            return
        borrar_fotos = self.var_fotos.get()
        self.destroy()
        self.al_confirmar(borrar_fotos)


def main():
    Studio().mainloop()


if __name__ == "__main__":
    main()
