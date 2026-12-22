#!/bin/sh
# Genera un cert self-signed en el primer arranque y despues larga nginx.
# El cert y la key son SECRETOS: viven en el almacenamiento efimero del
# contenedor, nunca en el repo. Self-signed alcanza para MVP/LAN: el navegador
# avisa una vez y aceptas.
set -e

CERT_DIR=/etc/nginx/certs
CERT=$CERT_DIR/web-cert.pem
KEY=$CERT_DIR/web-key.pem

if [ ! -s "$CERT" ] || [ ! -s "$KEY" ]; then
    echo "[nginx] generando certificado self-signed"
    mkdir -p "$CERT_DIR"
    openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
        -keyout "$KEY" -out "$CERT" \
        -subj "/CN=billcount" \
        -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" 2>/dev/null
    chmod 600 "$KEY"
fi

exec nginx -g 'daemon off;'
