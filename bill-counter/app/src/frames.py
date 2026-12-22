"""
frames.py -- La pelicula de cada billete: el cuadro entero y TODO lo anotado.

`snapshots.py` guarda UNA foto por billete, recortada. Alcanza para mirar la
tabla y no alcanza para contestar "¿por que conto ESTE billete?", que es la
pregunta que aparece cuando algo sale mal.

Aca se guarda, por cada frame en que el billete estuvo abierto:

  * el CUADRO COMPLETO (achicado), no el recorte. Un recorte muestra el billete
    y esconde lo unico que explica la decision: donde estaban las manos, que
    mas habia en la mesa, cual de todas las detecciones se eligio.
  * los DATOS de ese frame en JSON: cada deteccion con su caja, clase,
    confianza y estado; las dos manos con sus 21 puntos y su rol; la distancia
    entre manos y si el gesto estaba disparado.

Los datos van aparte y no dibujados encima de la imagen. Dibujarlos seria
decidir de una vez y para siempre que se ve; guardarlos deja que la pantalla
prenda y apague capas, y que el dia que haga falta otra cosa alcance con
cambiar la pagina en vez de volver a correr el video.

Todo normalizado 0..1 contra el cuadro, asi la pagina dibuja sin saber la
resolucion de la camara.

Como todo lo que es ayuda y no conteo: si falla, se cuenta igual. Un disco lleno
no puede perder un billete.
"""

import json
import logging
import os
import time

from .manos import distancia_a_caja, es_el_fajo

log = logging.getLogger("frames")

# Ancho al que se guarda el cuadro. 960 es lo mismo que el preview: alcanza para
# ver que paso y pesa la decima parte que el cuadro original.
ANCHO = 960
CALIDAD = 70
# Tope por billete. Con ventana=15 nunca se llega; es la red por si alguien sube
# la ventana a 200 sin pensar en el disco.
MAX_POR_BILLETE = 40


class Frames:
    """Junta los frames de los billetes abiertos y los escribe al cerrarse."""

    def __init__(self, carpeta, cv2=None, ancho=ANCHO, calidad=CALIDAD,
                 maximo=MAX_POR_BILLETE, rodante=False):
        self.carpeta = carpeta or ""
        self.cv2 = cv2
        self.ancho = ancho
        self.calidad = calidad
        self.maximo = maximo
        # QUE FRAMES SE TIRAN CUANDO SOBRAN, que no es un detalle: es de que
        # parte de la vuelta habla la pelicula.
        #
        # Apagado (modo gesto): se queda con los PRIMEROS. Ahi el billete nace
        # con el gesto, y el frame que lo explica es el primero de todos.
        #
        # Prendido (modo zona): se queda con los ULTIMOS. Ahi la tira empieza
        # en cuanto la deteccion aparece --veinte, treinta frames antes de que
        # entre a la zona-- y el frame que explica el conteo es el ultimo.
        # Quedarse con los primeros guardaba justo los que no eran: la
        # pelicula de cada billete mostraba el conteo del billete ANTERIOR.
        self.rodante = bool(rodante)
        self.enabled = bool(carpeta) and cv2 is not None
        self.guardados = 0
        self.fallados = 0
        self._abiertos = {}        # clave -> [(jpeg, datos, frame_no, t_sec)]
        # El mismo cuadro sirve para todos los billetes abiertos en ese frame:
        # se codifica UNA vez. Con dos billetes abiertos, codificar por billete
        # seria pagar el doble por guardar dos veces lo mismo.
        self._ultimo = (None, None)

    # ------------------------------------------------------------------ api
    def ofrecer(self, claves, frame, datos, frame_no=None, t_sec=None):
        """Un frame mas para cada billete de `claves`.

        Acepta una clave suelta ademas de una lista, y no por comodidad: las
        dos formas de equivocarse aca son feas y silenciosas. Con un int se
        corta la corrida entera ("'int' object is not iterable") despues de
        haber contado bien; con un str es peor todavia, porque `for c in "abc"`
        no falla: guarda tres tiras, una por letra, y nadie se entera.

        Guardar la pelicula es una AYUDA. No puede voltear un conteo."""
        if isinstance(claves, (str, bytes)) or not hasattr(claves, "__iter__"):
            claves = [claves]
        if not self.enabled or frame is None or not claves:
            return
        jpeg = self._codificar(frame, frame_no)
        if jpeg is None:
            return
        crudo = json.dumps(datos, separators=(",", ":"))
        for clave in claves:
            tira = self._abiertos.setdefault(clave, [])
            if len(tira) < self.maximo:
                tira.append((jpeg, crudo, frame_no, t_sec))
            elif self.rodante:
                # Entra el nuevo y sale el mas VIEJO. El tope sigue siendo el
                # tope --el disco no se mueve-- pero la ventana acompana al
                # billete en vez de quedarse clavada en donde aparecio.
                del tira[0]
                tira.append((jpeg, crudo, frame_no, t_sec))

    def olvidar(self, clave):
        self._abiertos.pop(clave, None)

    def olvidar_todo_menos(self, claves):
        vivos = set(claves)
        for k in [k for k in self._abiertos if k not in vivos]:
            del self._abiertos[k]

    def guardar(self, clave, bill_uuid, cuando=None):
        """Escribe la tira. Devuelve [(image_key, idx, datos, frame, t), ...]."""
        tira = self._abiertos.pop(clave, None)
        if not self.enabled or not tira:
            return []
        dia = time.strftime("%Y-%m-%d",
                            time.gmtime(cuando) if cuando else time.gmtime())
        destino = os.path.join(self.carpeta, dia, str(bill_uuid))
        try:
            os.makedirs(destino, exist_ok=True)
        except OSError as exc:
            self.fallados += 1
            log.error("no pude crear %s (%s); el billete se cuenta igual",
                      destino, exc)
            return []
        filas = []
        for idx, (jpeg, datos, frame_no, t_sec) in enumerate(tira):
            nombre = "%03d.jpg" % idx
            ruta = os.path.join(destino, nombre)
            try:
                tmp = ruta + ".tmp"
                with open(tmp, "wb") as fh:
                    fh.write(jpeg)
                os.replace(tmp, ruta)
            except OSError as exc:
                self.fallados += 1
                log.error("no pude guardar %s (%s)", ruta, exc)
                continue
            self.guardados += 1
            filas.append(("%s/%s/%s" % (dia, bill_uuid, nombre), idx, datos,
                          frame_no, t_sec))
        self._escribir_datos(destino, filas)
        return filas

    def _escribir_datos(self, destino, filas):
        """Lo que se vio en cada frame, TAMBIEN al lado de las fotos.

        Los JPEG ya estaban en disco y lo que explica la decision --las manos,
        el gesto, cual deteccion se eligio-- viajaba solo a la base. La primera
        vez que la base rechazo la columna quedaron 726 imagenes en disco sin
        una sola anotacion, y no habia forma de recuperarlas sin volver a correr
        el video. Un archivo de texto al lado cuesta unos kilobytes y hace que
        la carpeta se explique sola."""
        if not filas:
            return
        crudos = [{"idx": idx, "frame": frame_no, "t": t_sec,
                   "datos": json.loads(datos) if isinstance(datos, str) else datos}
                  for _clave, idx, datos, frame_no, t_sec in filas]
        ruta = os.path.join(destino, "datos.json")
        try:
            tmp = ruta + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(crudos, fh, separators=(",", ":"))
            os.replace(tmp, ruta)
        except (OSError, ValueError, TypeError) as exc:
            # No se cuenta como fallo de imagen: las fotos estan. Esto es la
            # copia de respaldo de las anotaciones.
            log.error("no pude guardar %s (%s)", ruta, exc)

    # --------------------------------------------------------------- interno
    def _codificar(self, frame, frame_no):
        """El cuadro entero, achicado, en JPEG. Uno por frame, no por billete."""
        if frame_no is not None and self._ultimo[0] == frame_no:
            return self._ultimo[1]
        try:
            alto, ancho = frame.shape[:2]
            if self.ancho and ancho > self.ancho:
                k = self.ancho / float(ancho)
                chico = self.cv2.resize(frame, (int(ancho * k), int(alto * k)),
                                        interpolation=self.cv2.INTER_AREA)
            else:
                chico = frame
            ok, buf = self.cv2.imencode(
                ".jpg", chico, [int(self.cv2.IMWRITE_JPEG_QUALITY), self.calidad])
            if not ok:
                return None
            jpeg = bytes(bytearray(buf))
        except Exception as exc:                 # pragma: no cover - defensivo
            self.fallados += 1
            log.error("no pude codificar el frame (%s)", exc)
            return None
        self._ultimo = (frame_no, jpeg)
        return jpeg

    @property
    def en_memoria(self):
        return sum(len(v) for v in self._abiertos.values())


def datos_del_frame(detecciones, ancho, alto, elegido=None, sostiene=None,
                    cuenta=None, gesto=None, descartados=0, alcance=None,
                    zonas=None):
    """Lo que paso en este frame, en JSON y normalizado 0..1.

    `detecciones` son las mismas que se dibujan en el overlay, en pixeles. Se
    normaliza aca y no en la pagina porque la pagina no sabe --ni tiene por que
    saber-- a que resolucion corrio el detector.

    Ademas de QUE vio, va POR QUE eligio: de cada deteccion se guarda a que
    distancia de las puntas de los dedos quedo --en radios de la mano que
    cuenta, la misma unidad con la que se decide-- y cuanta superficie ocupa.
    Son los dos numeros que usa `billete_para`, y sin ellos la pantalla puede
    mostrar la decision pero no discutirla: "eligio este" no explica nada si no
    se ve que el otro estaba a 0,3 y este a 0,9."""
    w = float(ancho) or 1.0
    h = float(alto) or 1.0

    def caja(box):
        x1, y1, x2, y2 = [float(v) for v in box[:4]]
        return [round(min(x1, x2) / w, 5), round(min(y1, y2) / h, 5),
                round(max(x1, x2) / w, 5), round(max(y1, y2) / h, 5)]

    def mano(m, rol):
        if m is None or not getattr(m, "valida", False):
            return None
        return {"rol": rol, "lado": m.lado,
                "puntos": [[round(p[0], 4), round(p[1], 4)] for p in m.puntos]}

    radio = getattr(cuenta, "radio", 0.0) or 0.0
    puntas = list(getattr(cuenta, "puntas", None) or [])
    limite = (alcance * radio) if (alcance and radio > 0) else None

    def medir(c):
        """Distancia de las puntas de los dedos al RECTANGULO, en radios.

        Contra el rectangulo y no contra el centro: el dedo toca el billete en
        el borde. Y en radios de la mano, no en fracciones del cuadro, para que
        subir o bajar la camara no cambie el numero."""
        if not puntas or radio <= 0:
            return None
        centro = ((c[0] + c[2]) / 2.0, (c[1] + c[3]) / 2.0)
        tamano = (abs(c[2] - c[0]), abs(c[3] - c[1]))
        d = min(distancia_a_caja(p, centro, tamano) for p in puntas)
        return round(d / radio, 3)

    def una(i, d):
        c = caja(d["box"])
        centro = ((c[0] + c[2]) / 2.0, (c[1] + c[3]) / 2.0)
        tamano = (abs(c[2] - c[0]), abs(c[3] - c[1]))
        return {"caja": c, "clase": d.get("clase"),
                "conf": round(float(d["conf"]), 3) if d.get("conf") is not None else None,
                "estado": d.get("estado"), "elegido": (i == elegido),
                "dist": medir(c),
                "area": round(tamano[0] * tamano[1], 5),
                # Si esta caja es el fajo (contiene la palma de la mano que
                # sostiene). Se guarda para que la pantalla pueda decir POR QUE
                # se descarto, en vez de que una deteccion desaparezca sin
                # explicacion.
                "fajo": es_el_fajo(centro, tamano, sostiene)}

    salida = {
        "detecciones": [una(i, d) for i, d in enumerate(detecciones)],
        # El alcance de la mano, en radios y en la misma unidad que `dist`: es
        # el circulo adentro del cual una deteccion puede ser elegida.
        "alcance": alcance,
        "manos": [m for m in (mano(sostiene, "sostiene"), mano(cuenta, "cuenta"))
                  if m is not None],
        "fuera_de_zona": descartados,
        # LA ZONA DE CONTEO, con la pelicula. Va como dato y no dibujada sobre
        # la foto por lo mismo que las cajas: quemarla en los pixeles seria
        # decidir de una vez y para siempre que se ve. Ademas la zona se puede
        # redibujar mientras el detector corre, y asi cada frame queda con la
        # que estaba vigente cuando se conto ese billete.
        "zonas": [[[round(float(x), 5), round(float(y), 5)] for x, y in
                   (getattr(z, "puntos", None) or [])]
                  for z in (zonas or [])
                  if getattr(z, "puntos", None)],
        # El mismo alcance pero en fraccion del cuadro, para poder dibujarlo.
        "alcance_px": round(limite, 4) if limite else None,
        "radio_mano": round(radio, 4) if radio else None,
    }
    if gesto is not None:
        d = getattr(gesto, "distancia", None)
        salida["gesto"] = {
            "distancia": (round(d, 3) if isinstance(d, float) and d != float("inf")
                          else None),
            "adentro": bool(getattr(gesto, "adentro", False)),
            "entra": getattr(gesto, "entra", None),
            "sale": getattr(gesto, "sale", None),
        }
    return salida
