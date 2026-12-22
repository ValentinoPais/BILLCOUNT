"""
voto.py -- Que billete es: los votos, el consenso de serie y el veredicto.

Vive aparte porque es lo UNICO que comparten las distintas maneras de contar.
Contar por linea y contar por gesto se diferencian en CUANDO empieza un billete;
a partir de ahi los dos hacen lo mismo: juntan observaciones de varios frames,
votan la denominacion, arman la serie por consenso y emiten una fila.

Si esto estuviera copiado en cada contador, subir el umbral del voto en uno y no
en el otro seria un arqueo que cambia segun el modo, sin que nada avise.
"""

import logging
from collections import Counter

from .bills import serial_consensus

log = logging.getLogger("voto")


def abrir(track_ref, frame_no, t_sec):
    """Un billete vacio, listo para juntar observaciones."""
    return dict(
        track_ref=track_ref, clases=Counter(), confs=[], reads=[],
        centros=[], tamanos=[], zonas=Counter(),
        frame_inicio=frame_no, t_inicio=t_sec,
        frames=0, emitido=False,
    )


def sumar(billete, obs, frame_no=None, t_sec=None):
    """Una observacion mas. `obs` es la tupla que arma run.py:
    (track_id, clase, conf, serial, centro, tamano, zona)."""
    clase = obs[1] if len(obs) > 1 else None
    conf = obs[2] if len(obs) > 2 else None
    serial = obs[3] if len(obs) > 3 else None
    centro = obs[4] if len(obs) > 4 else None
    tamano = obs[5] if len(obs) > 5 else None
    zona = obs[6] if len(obs) > 6 else None
    if clase is not None:
        billete["clases"][clase] += 1
    if conf is not None:
        billete["confs"].append(conf)
    if serial and serial[0]:
        billete["reads"].append(serial)
    if centro is not None:
        billete["centros"].append(centro)
    if tamano is not None:
        billete["tamanos"].append(tamano)
    if zona is not None:
        billete["zonas"][zona] += 1
    billete["frames"] += 1
    return billete


def emitir(billete, voto_minimo=0.70):
    """(fila, voto_flojo). Devuelve (None, False) si no hay nada que emitir.

    El billete se cuenta IGUAL con voto flojo: que no se sepa cuanto vale no
    quiere decir que no este. Queda marcado `doubtful` y suma al total con la
    denominacion mas votada, que es lo unico honesto que se puede hacer."""
    if billete.get("emitido") or not billete["clases"]:
        return None, False
    billete["emitido"] = True

    denom, votos = billete["clases"].most_common(1)[0]
    total = sum(billete["clases"].values()) or 1
    voto = votos / total
    denom_conf = (sum(billete["confs"]) / len(billete["confs"])
                  if billete["confs"] else None)
    serial, serial_conf, serial_ok = serial_consensus(billete["reads"])

    flojo = voto < voto_minimo
    if flojo:
        estado = "doubtful"
        segunda = billete["clases"].most_common(2)
        log.warning("denominacion dudosa: %s con %d%% de los votos%s",
                    denom, round(voto * 100),
                    (" contra %s con %d%%" % (
                        segunda[1][0], round(segunda[1][1] * 100 / total)))
                    if len(segunda) > 1 else "")
    elif serial is None:
        estado = "unreadable"
    elif not serial_ok:
        estado = "doubtful"
    else:
        estado = "ok"

    centros = billete["centros"]
    pos_x = sum(c[0] for c in centros) / len(centros) if centros else None
    pos_y = sum(c[1] for c in centros) / len(centros) if centros else None

    fila = dict(
        track_ref=billete["track_ref"],
        denom_code=denom, denom_conf=denom_conf, denom_voto=voto,
        serial_text=serial, serial_conf=serial_conf,
        status_code=estado, frames_read=billete["frames"],
        video_frame=billete["frame_inicio"], video_time_sec=billete["t_inicio"],
        pos_x=pos_x, pos_y=pos_y,
        zona=(billete["zonas"].most_common(1)[0][0]
              if billete["zonas"] else None),
        reads=list(billete["reads"]),
    )
    return fila, flojo
