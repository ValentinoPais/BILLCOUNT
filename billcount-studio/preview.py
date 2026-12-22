"""
preview.py -- El video en vivo del detector, como componente reusable.

Existe porque el preview hace falta en MAS DE UNA pestana: en «Fuente y prueba»
para dibujar la zona encima, y en «Configuracion» para ver los colores mientras
se eligen. Elegir un color en una pantalla y tener que ir a otra a ver el
resultado no sirve de nada.

No corre inferencia: lee el JPEG que el detector ya dibujo y publica. Por eso el
Studio no necesita torch ni ultralytics, y por eso lo que se ve es exactamente
lo que el detector hizo.

DONDE se hace cada cosa importa mucho. Decodificar y escalar un JPEG de 4K es
caro, y hacerlo en el hilo de Tk congela la ventana entera: los botones dejan de
responder, los spinbox se traban. Asi que el hilo de red decodifica Y ESCALA, y
el hilo de Tk solo convierte la imagen chica a PhotoImage y la pega en el canvas
-- que es lo unico que Tk exige que pase en su propio hilo.

Pillow es la unica dependencia, y solo para pasar el JPEG a algo que Tk pueda
pintar. Sin Pillow el componente muestra un cartel y no rompe nada.
"""

import io
import threading
import time
import tkinter as tk

import studio_lib as sl

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None

GRIS = "#8b93a3"


class PreviewVivo(tk.Canvas):
    """Canvas que muestra el stream MJPEG del detector.

    `url_base()` se llama en cada reconexion en vez de guardarse una vez: el
    puerto se puede cambiar en el .env con el Studio abierto."""

    REINTENTO_MAX = 8.0
    REFRESCO_MS = 66

    def __init__(self, parent, url_base, **kw):
        kw.setdefault("background", "#0b0d12")
        kw.setdefault("highlightthickness", 0)
        super().__init__(parent, **kw)
        self.url_base = url_base
        self.al_pintar = None            # callback para dibujar overlays encima

        self._stop = True
        self._espera = 1.0
        self._retry_at = 0.0
        self._motivo = None
        self._lista = None               # imagen YA escalada, lista para pintar
        self._photo = None
        self.rect_img = (0, 0, 1, 1)     # x, y, ancho, alto del frame ya escalado
        # Hasta que no llego un frame, rect_img es (0,0,1,1) y `norm()` manda
        # CUALQUIER click a (1,1): todo lo que se dibuje encima sale de un
        # tamano imposible. Quien dibuja tiene que poder preguntar antes.
        self.hay_frame = False
        self._corriendo = False
        self._pausado = False
        # El hilo de red necesita saber a que tamano escalar. Se actualiza desde
        # el hilo de Tk, que es el unico que puede preguntarle el tamano al widget.
        self._destino = (480, 270)
        # add="+" y no un bind comun: en Tk, bind() REEMPLAZA el handler anterior.
        # Sin el "+", cualquier pestana que ate su propio <Configure> a este
        # canvas dejaba al preview sin medirse -- y el video quedaba clavado en
        # 480x270 arriba a la izquierda por mas grande que fuera la ventana.
        self.bind("<Configure>", self._medir, add="+")

        if ImageTk is None:
            self.create_text(
                200, 90, fill=GRIS, width=340, justify="center", tags="aviso",
                text="Falta Pillow para ver el video acá.\n\npip install pillow")

    # ---------------------------------------------------------------- ciclo
    def _medir(self, _evt=None):
        self._destino = (max(64, self.winfo_width()), max(64, self.winfo_height()))

    def iniciar(self):
        if not self._corriendo:
            self._corriendo = True
            self.after(200, self._tick)

    def detener(self):
        self._corriendo = False
        self._stop = True

    def pausar(self):
        """Corta el stream sin apagar el componente.

        Lo usa el Studio para que solo transmita la pestana VISIBLE: dos
        preview decodificando a la vez duplican el trabajo para mostrar lo mismo
        en una pantalla que no se esta mirando."""
        self._pausado = True
        self._stop = True

    def reanudar(self):
        self._pausado = False
        self._retry_at = 0.0

    def _tick(self):
        if not self._corriendo:
            return
        if self._lista is not None:
            img, self._lista = self._lista, None
            self._pegar(img)
        if not self._pausado and self._stop and time.monotonic() >= self._retry_at:
            self._abrir()
        self.after(self.REFRESCO_MS, self._tick)

    def _pegar(self, img):
        """Lo UNICO que corre en el hilo de Tk: la imagen ya viene escalada."""
        try:
            # Se mide en cada frame, no solo en <Configure>: winfo_width() es una
            # consulta barata y asi el tamano nunca queda viejo, pase lo que pase
            # con los bindings.
            self._medir()
            cw, ch = self._destino
            self._photo = ImageTk.PhotoImage(img)
            ox, oy = (cw - img.width) // 2, (ch - img.height) // 2
            self.rect_img = (ox, oy, img.width, img.height)
            self.hay_frame = True
            self.delete("frame")
            self.delete("aviso")
            self.create_image(ox, oy, anchor="nw", image=self._photo, tags="frame")
            self.tag_lower("frame")
            if self.al_pintar:
                self.al_pintar()
        except Exception:
            pass                          # un frame roto no puede voltear la UI

    # ---------------------------------------------------------------- red
    def _abrir(self):
        self._stop = False
        self._retry_at = time.monotonic() + self.REINTENTO_MAX

        def work():
            try:
                resp = sl.open_url(self.url_base() + "/stream", timeout=10)
            except Exception as exc:
                codigo = getattr(exc, "code", None)
                self._caer("el detector no está publicando frames todavía"
                           if codigo == 503 else "no pude conectarme a la web (%s)" % exc)
                return
            self._espera = 1.0
            try:
                for jpg in sl.iter_mjpeg(resp):
                    if self._stop or not self._corriendo or self._pausado:
                        break
                    if ImageTk is None:
                        continue
                    try:
                        img = Image.open(io.BytesIO(jpg))
                        cw, ch = self._destino
                        escala = min(cw / img.width, ch / img.height)
                        nw = max(1, int(img.width * escala))
                        nh = max(1, int(img.height * escala))
                        # BILINEAR y no LANCZOS: es un preview en movimiento, y
                        # LANCZOS sobre 4K cuesta varias veces mas por frame sin
                        # que se note la diferencia a este tamano.
                        self._lista = img.resize((nw, nh), Image.BILINEAR)
                    except Exception:
                        continue
            finally:
                try:
                    resp.close()
                except Exception:
                    pass
                self._caer(None)

        threading.Thread(target=work, daemon=True).start()

    def _caer(self, motivo):
        """Marca el stream caido con backoff.

        El backoff no es un detalle: el tick corre cada 66 ms, asi que sin el
        una web caida dispara ~15 hilos por segundo."""
        self._stop = True
        self._espera = min(self._espera * 2, self.REINTENTO_MAX)
        self._retry_at = time.monotonic() + self._espera
        if motivo and motivo != self._motivo:
            self._motivo = motivo

    @property
    def motivo(self):
        return self._motivo

    # -------------------------------------------------------- coordenadas
    def norm(self, ex, ey):
        """Pixel del canvas -> coordenada normalizada 0..1 DENTRO del frame."""
        x, y, w, h = self.rect_img
        if w <= 0 or h <= 0:
            return 0.0, 0.0
        return (min(1.0, max(0.0, (ex - x) / w)),
                min(1.0, max(0.0, (ey - y) / h)))

    def a_px(self, coords):
        """Coordenada normalizada -> pixel del canvas."""
        x, y, w, h = self.rect_img
        return (x + coords[0] * w, y + coords[1] * h,
                x + coords[2] * w, y + coords[3] * h)
