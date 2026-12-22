# Detector de BillCount: YOLO + ByteTrack sobre CPU.
#
# Mucho mas liviano que el detector de vision-lab a proposito: sin insightface
# (no hay reconocimiento facial aca) y sin el runtime de OpenCL de Intel, que
# solo servia para el camino OpenVINO. Cuando haga falta cualquiera de los dos,
# se agrega; arrancar con ellos seria pagar GB de imagen por codigo que no corre.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    YOLO_CONFIG_DIR=/tmp

# libegl1 y libgles2 son de MEDIAPIPE, no de OpenCV. Su libreria nativa declara
# libEGL.so.1 y libGLESv2.so.2 aunque corra 100% en CPU, y libgl1 --que esta por
# OpenCV-- no las trae. Sin ellas la imagen se construye perfecto y el detector
# de manos revienta en el primer frame.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        ffmpeg \
        libglib2.0-0 \
        libgl1 \
        libsm6 \
        libxext6 \
        libxrender1 \
        libegl1 \
        libgles2 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Torch CPU desde el indice de PyTorch: la rueda con CUDA pesa varios GB y en
# esta imagen no se usa nunca.
COPY app/requirements.txt /tmp/requirements.txt
RUN pip install --upgrade pip \
    && pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install -r /tmp/requirements.txt

# El modelo de manos de mediapipe (~7 MB). Se baja al construir la imagen y no
# en tiempo de ejecucion: un detector que necesita internet para arrancar es un
# detector que un dia no arranca.
#
# VA A /opt Y NO A /app/models, Y ESO NO ES UN DETALLE. `/app/models` es un
# bind-mount de la carpeta del host --esta para poder dejar ahi los .pt desde
# Windows sin reconstruir--, y un bind-mount TAPA lo que la imagen haya puesto
# en ese lugar. El modelo se bajaba bien al construir y en tiempo de ejecucion
# no existia: el modo gesto arrancaba, avisaba que no lo encontraba y contaba
# cero. Los .pt son del usuario y van al mount; este modelo es de la imagen y
# va en la imagen.
ADD https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task \
    /opt/mediapipe/hand_landmarker.task
RUN chmod 0644 /opt/mediapipe/hand_landmarker.task

# Que el detector de manos ARRANQUE se prueba aca y no en la primera corrida.
# Ver docker/prueba_mediapipe.py.
COPY docker/prueba_mediapipe.py /tmp/prueba_mediapipe.py
RUN python /tmp/prueba_mediapipe.py

COPY app/ /app/
COPY docker/entrypoint.sh /entrypoint.sh
# Limpia cualquier CRLF perdido para que el shebang funcione aunque el archivo
# se haya guardado en Windows.
RUN sed -i 's/\r$//' /entrypoint.sh && chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
