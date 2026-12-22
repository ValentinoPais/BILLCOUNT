"""
publisher.py -- Publica el frame anotado para que lo vean la web y el Studio.

La decision que importa: el preview NO corre una segunda inferencia. El detector
escribe el frame que el mismo dibujo, y todos los que miran leen ESE archivo.
Asi lo que ves en pantalla es literalmente lo que el detector esta haciendo --
si el preview muestra una caja, el detector vio esa caja. Un preview con su
propia inferencia puede estar de acuerdo o no con el detector, y cuando no lo
esta no te enteras.

Va a un volumen NOMBRADO de Docker (/shared), no al bind-mount /data. En Windows
los bind-mounts son lentos y escribir un JPEG por frame ahi hace que el overlay
se atrase y se congele.

Y se publica ACHICADO, pero el que achica es run.py, ANTES de dibujar. El orden
importa mucho: dibujar sobre 4K y achicar despues divide por cuatro todos los
grosores, asi que una caja de 2 px terminaba en medio pixel -- invisible. Es la
razon por la que los recuadros se veian finitos en el video.

Achicando primero, un grosor de 2 son 2 pixeles de los que se ven. Y de paso
dibujar sobre 960 px en vez de 4K es varias veces mas barato.
"""

import logging
import os
import time

log = logging.getLogger("publisher")


class FramePublisher:
    """Escribe el ultimo frame anotado como JPEG, de a lo sumo N por segundo.

    La escritura es ATOMICA (archivo temporal + rename): sin eso, el lector
    agarra un JPEG a medio escribir y muestra una imagen cortada o falla al
    decodificar. El rename es instantaneo para quien lee."""

    def __init__(self, path, every=1, quality=72, enabled=True, ancho=960):
        self.path = path
        self.every = max(1, int(every))
        self.quality = int(quality)
        self.ancho = int(ancho or 0)      # 0 = publicar a tamano completo
        self.enabled = bool(enabled) and bool(path)
        self._frames = 0
        self._escritos = 0
        self._fallo_logueado = False
        if self.enabled:
            try:
                os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            except OSError as exc:
                log.warning("no puedo crear el directorio de publicacion (%s); preview apagado", exc)
                self.enabled = False

    def escala(self, ancho_frame):
        """Factor para llevar el frame al tamano de publicacion. 1.0 = no achicar."""
        if not self.ancho or ancho_frame <= self.ancho:
            return 1.0
        return self.ancho / float(ancho_frame)

    def publish(self, frame, cv2):
        """Publica si toca. El frame ya viene al tamano final y anotado.
        Best-effort: un fallo NUNCA frena el loop de video."""
        if not self.enabled:
            return False
        self._frames += 1
        if self._frames % self.every:
            return False
        try:
            ok, buf = cv2.imencode(".jpg", frame,
                                   [int(cv2.IMWRITE_JPEG_QUALITY), self.quality])
            if not ok:
                return False
            tmp = self.path + ".tmp"
            with open(tmp, "wb") as fh:
                fh.write(buf.tobytes())
            os.replace(tmp, self.path)
            self._escritos += 1
            self._fallo_logueado = False
            return True
        except Exception as exc:
            # Se loguea UNA vez por racha de fallos: si el volumen se lleno o
            # desaparecio, no tiene sentido escribir la misma linea 30 veces por
            # segundo y tapar todo lo demas.
            if not self._fallo_logueado:
                log.warning("no puedo publicar el frame (%s); sigo contando igual", exc)
                self._fallo_logueado = True
            return False

    def write_status(self, path, data):
        """Escribe un JSON chico de estado (contadores, fps) de forma atomica."""
        if not self.enabled:
            return
        try:
            import json
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(dict(data, updated_at=time.time()), fh)
            os.replace(tmp, path)
        except Exception:
            pass
