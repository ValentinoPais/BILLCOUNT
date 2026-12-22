# Web de BillCount (hoy un placeholder vacio). Sin dependencias de vision: este
# contenedor sirve paginas, no procesa video.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# En dev el codigo se monta como volumen (ver docker-compose.yml). Igual se copia
# todo para que la imagen funcione sola aunque no montes nada.
COPY . /app

EXPOSE 8080
CMD ["python", "app.py"]
