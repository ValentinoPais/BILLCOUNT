"""Prueba de humo del detector de manos, AL CONSTRUIR LA IMAGEN.

mediapipe 1.x no carga su libreria nativa al importarse: la carga recien cuando
se arma el primer objeto. O sea que si al sistema le falta una .so, la imagen se
construye perfecto y el detector se entera en el primer frame, donde lo unico
que queda es una linea de ERROR y una corrida de cero billetes.

Ya nos paso dos veces seguidas por motivos distintos (el modelo tapado por un
bind-mount, y despues libEGL). Las dos veces el sintoma fue el mismo: "no
cuenta". Asi que aca se arma un HandLandmarker de VERDAD, con el modelo de
verdad, y se le pasa un frame. Si falta algo, falla la construccion -- que es
el unico momento en el que alguien esta mirando la salida.
"""
import sys

import numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

MODELO = "/opt/mediapipe/hand_landmarker.task"

try:
    ojo = vision.HandLandmarker.create_from_options(
        vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=MODELO),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2))
    frame = mp.Image(image_format=mp.ImageFormat.SRGB,
                     data=np.zeros((64, 64, 3), dtype=np.uint8))
    ojo.detect_for_video(frame, 0)
    ojo.close()
except Exception as exc:
    print("EL DETECTOR DE MANOS NO ARRANCA: %s: %s" % (type(exc).__name__, exc))
    print("Si dice 'libEGL.so.1' o 'libGLESv2.so.2', falta un paquete del "
          "sistema en el Dockerfile (libegl1 / libgles2).")
    sys.exit(1)

print("mediapipe %s: el detector de manos arranca y procesa un frame" % mp.__version__)
