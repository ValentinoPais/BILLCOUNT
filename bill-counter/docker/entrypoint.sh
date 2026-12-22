#!/usr/bin/env bash
# Traduce las variables de entorno del compose a los flags de run.py.
# Si le pasan un comando, lo corre tal cual (util para entrar a debuggear:
#   docker compose run --rm bill-counter bash).
set -euo pipefail

if [[ "$#" -gt 0 ]]; then
  exec "$@"
fi

args=(
  "run.py"
  "--source"     "${VIDEO_SOURCE:-0}"
  "--model"      "${MODEL:-yolo11n.pt}"
  "--tracker"    "${TRACKER:-configs/bytetrack.yaml}"
  "--conf"       "${CONF:-0.3}"
  "--device"     "${DEVICE:-cpu}"
  "--zones"      "${ZONES_PATH:-/data/zones.json}"
  "--estilo"     "${ESTILO_PATH:-/data/estilo.json}"
)

[[ -n "${IMGSZ:-}"          ]] && args+=("--imgsz" "${IMGSZ}")
[[ -n "${MIN_FRAMES:-}"     ]] && args+=("--min-frames" "${MIN_FRAMES}")
[[ -n "${VOTO_MINIMO:-}"    ]] && args+=("--voto-minimo" "${VOTO_MINIMO}")
[[ -n "${MODO_CONTEO:-}"    ]] && args+=("--modo" "${MODO_CONTEO}")
[[ -n "${SOSTIENE:-}"       ]] && args+=("--sostiene" "${SOSTIENE}")
[[ -n "${HANDS_MODEL:-}"    ]] && args+=("--manos-modelo" "${HANDS_MODEL}")
[[ -n "${TIRA_FRAMES+x}"    ]] && args+=("--tira-frames" "${TIRA_FRAMES}")
[[ -n "${VENTANA:-}"        ]] && args+=("--ventana" "${VENTANA}")
[[ -n "${VENTANA_PREVIA:-}" ]] && args+=("--ventana-previa" "${VENTANA_PREVIA}")
[[ -n "${SNAPSHOTS_PATH+x}" ]] && args+=("--snapshots" "${SNAPSHOTS_PATH}")
[[ -n "${LOG_DIR+x}"        ]] && args+=("--log-dir" "${LOG_DIR}")
[[ -n "${CLOSE_AFTER:-}"    ]] && args+=("--close-after" "${CLOSE_AFTER}")
[[ -n "${SESSION_LABEL:-}"  ]] && args+=("--session-label" "${SESSION_LABEL}")
[[ -n "${LOG_EVERY:-}"      ]] && args+=("--log-every" "${LOG_EVERY}")
[[ -n "${HEARTBEAT_EVERY:-}" ]] && args+=("--heartbeat-every" "${HEARTBEAT_EVERY}")
[[ -n "${PUBLISH_EVERY:-}"  ]] && args+=("--publish-every" "${PUBLISH_EVERY}")
[[ -n "${PUBLISH_WIDTH:-}"  ]] && args+=("--publish-width" "${PUBLISH_WIDTH}")
[[ -n "${STATUS_FILE:-}"    ]] && args+=("--status-file" "${STATUS_FILE}")

# PUBLISH_PATH vacio = no publicar el frame (apaga el preview). Se pasa siempre
# para poder apagarlo con una variable vacia, que el default no permite.
args+=("--publish" "${PUBLISH_PATH-/shared/live.jpg}")

case "${DESCARTAR_FRAGMENTOS:-true}" in
  false|0|no) args+=("--no-descartar-fragmentos") ;;
esac
case "${LOOP:-}" in
  true|1|yes) args+=("--loop") ;;
esac

# Enmascara las credenciales de la URL antes de loguearla. Nunca imprimir passwords.
masked_source=$(printf '%s' "${VIDEO_SOURCE:-0}" | sed -E 's#://([^:/@]+):[^@]*@#://\1:***@#')
echo "Starting bill-counter"
echo "  source=${masked_source}"
echo "  model=${MODEL:-yolo11n.pt}"
echo "  zones=${ZONES_PATH:-/data/zones.json}"
echo "  conf=${CONF:-0.3}"
echo "  modo=${MODO_CONTEO:-track}"

exec python "${args[@]}" 2> >(grep -v "Could not initialize NNPACK" >&2)
