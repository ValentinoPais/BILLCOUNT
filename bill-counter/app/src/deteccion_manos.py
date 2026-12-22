"""
deteccion_manos.py -- Las manos del frame, con mediapipe.

Es una capa fina a proposito. Todo lo que decide algo vive en manos.py y se
prueba sin camara; aca solo se traduce el resultado de mediapipe a objetos Mano.
Asi se puede cambiar de detector de manos sin tocar el conteo, y --mas
importante-- se puede iterar sobre los umbrales del gesto sin instalar nada.

MEDIAPIPE NO PUEDE VOLTEAR EL DETECTOR. Si falta el paquete, falta el modelo o
el frame sale mal, se avisa UNA vez y se devuelve una lista vacia. Un frame sin
manos es un frame donde no se cuenta nada, que es molesto; un detector que
revienta en el frame 20 es una corrida perdida, que ya nos paso.

El modelo (`hand_landmarker.task`, ~7 MB) lo baja el Dockerfile. Fuera de Docker
se baja a mano; la ruta sale de --manos-modelo o de HANDS_MODEL.
"""

import logging
import os

from .manos import Mano

log = logging.getLogger("manos")

MODELO = os.environ.get("HANDS_MODEL", "/opt/mediapipe/hand_landmarker.task")
# Dos manos y nada mas: el que cuenta tiene dos. Pedir mas es pagar inferencia
# por manos que despues hay que descartar.
MAX_MANOS = 2
CONFIANZA = 0.5


def _que_hay_al_lado(ruta):
    """Que hay de verdad en esa carpeta.

    "no encuentro X" obliga a entrar al contenedor a mirar. La primera vez que
    paso, el motivo era que la carpeta estaba TAPADA por un bind-mount: la
    imagen tenia el modelo y en tiempo de ejecucion habia otra cosa. Listar el
    contenido lo habria dicho de una."""
    carpeta = os.path.dirname(ruta) or "."
    try:
        nombres = sorted(os.listdir(carpeta))
    except OSError as exc:
        return "La carpeta %s ni siquiera se puede leer (%s)." % (carpeta, exc)
    if not nombres:
        return "La carpeta %s esta vacia." % carpeta
    return "En %s hay: %s." % (carpeta, ", ".join(nombres[:10]))


class DetectorDeManos:
    """`manos(frame_bgr, t_ms)` -> lista de Mano en coordenadas 0..1."""

    def __init__(self, modelo=None, max_manos=MAX_MANOS, confianza=CONFIANZA):
        self.modelo = modelo or MODELO
        self.max_manos = max_manos
        self.confianza = confianza
        self._landmarker = None
        self._mp = None
        self._roto = None          # el motivo, para no repetirlo cada frame
        self._ultimo_ms = -1

    # ------------------------------------------------------------------ api
    @property
    def activo(self):
        return self._landmarker is not None

    @property
    def motivo(self):
        return self._roto

    def abrir(self):
        """True si quedo listo. Se puede llamar de nuevo; no reintenta si ya
        fallo, porque el motivo no va a cambiar solo."""
        if self._landmarker is not None or self._roto is not None:
            return self._landmarker is not None
        if not os.path.isfile(self.modelo):
            return self._fallar("no encuentro el modelo de manos en %s. %s"
                                % (self.modelo, _que_hay_al_lado(self.modelo)))
        try:
            import mediapipe as mp
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision
        except ImportError as exc:
            return self._fallar("falta mediapipe (%s)" % exc)
        try:
            opciones = vision.HandLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=self.modelo),
                # VIDEO y no IMAGE: mediapipe usa el frame anterior para seguir
                # la mano, asi que en video es mas estable Y mas barato.
                running_mode=vision.RunningMode.VIDEO,
                num_hands=self.max_manos,
                min_hand_detection_confidence=self.confianza,
                min_hand_presence_confidence=self.confianza,
                min_tracking_confidence=self.confianza)
            self._landmarker = vision.HandLandmarker.create_from_options(opciones)
            self._mp = mp
        except Exception as exc:                  # pragma: no cover - entorno
            return self._fallar("no pude abrir el detector de manos (%s)" % exc)
        log.info("detector de manos listo (%s)", self.modelo)
        return True

    def manos(self, frame_bgr, t_ms=None, cv2=None):
        if not self.abrir():
            return []
        try:
            rgb = frame_bgr[:, :, ::-1] if cv2 is None else cv2.cvtColor(
                frame_bgr, cv2.COLOR_BGR2RGB)
            imagen = self._mp.Image(
                image_format=self._mp.ImageFormat.SRGB,
                data=rgb if rgb.flags["C_CONTIGUOUS"] else rgb.copy())
            # El reloj tiene que ser estrictamente creciente o mediapipe
            # rechaza el frame. Un video con timestamps repetidos es normal.
            ms = int(t_ms if t_ms is not None else 0)
            if ms <= self._ultimo_ms:
                ms = self._ultimo_ms + 1
            self._ultimo_ms = ms
            salida = self._landmarker.detect_for_video(imagen, ms)
        except Exception as exc:                  # pragma: no cover - entorno
            self._fallar("fallo la deteccion de manos (%s)" % exc)
            return []
        return self._traducir(salida)

    def cerrar(self):
        if self._landmarker is not None:
            try:
                self._landmarker.close()
            except Exception:
                pass
            self._landmarker = None

    # --------------------------------------------------------------- interno
    def _fallar(self, motivo):
        if self._roto != motivo:
            self._roto = motivo
            log.error("%s -- el modo gesto no va a contar nada", motivo)
        return False

    @staticmethod
    def _traducir(salida):
        """HandLandmarkerResult -> [Mano]. Landmarks ya vienen normalizados.

        OJO con `handedness`: mediapipe la calcula asumiendo una imagen
        reflejada, asi que su "Left" es la mano derecha de la persona. Se
        traduce aca y no mas adelante para que el resto del sistema hable de
        izquierda y derecha de LA PERSONA, que es como habla la gente."""
        manos = []
        lados = list(getattr(salida, "handedness", None) or [])
        for i, puntos in enumerate(getattr(salida, "hand_landmarks", None) or []):
            lado, score = None, 1.0
            if i < len(lados) and lados[i]:
                etiqueta = getattr(lados[i][0], "category_name", "") or ""
                score = float(getattr(lados[i][0], "score", 1.0) or 1.0)
                if etiqueta.lower().startswith("left"):
                    lado = "der"
                elif etiqueta.lower().startswith("right"):
                    lado = "izq"
            manos.append(Mano([(p.x, p.y) for p in puntos], lado=lado, score=score))
        return manos
