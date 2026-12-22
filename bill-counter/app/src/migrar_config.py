"""
migrar_config.py -- Arma el config nuevo a partir de la configuracion vieja.

Se corre UNA vez, desde la raiz del proyecto (o con scripts\\migrar_config.bat).
Lee .env + data/zones.json + data/estilo.json y escribe data/billcount.toml.

No modifica ninguno de los tres: el sistema sigue andando igual. Esto existe
para que pasar al formato nuevo no sea volver a calibrar todo a mano.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from configuracion import desde_lo_viejo                    # noqa: E402

DESTINO = os.path.join("data", "billcount.toml")


def main():
    if not os.path.isdir("data"):
        print("No encuentro la carpeta data/. Corré esto desde la raíz del "
              "proyecto, o usá scripts\\migrar_config.bat.")
        return 1

    cfg = desde_lo_viejo(env_path=".env",
                         zones_path=os.path.join("data", "zones.json"),
                         estilo_path=os.path.join("data", "estilo.json"))

    problemas = cfg.problemas()
    if problemas:
        print("La configuración actual tiene cosas para revisar:")
        for p in problemas:
            print("  - %s" % p)
        print()

    if os.path.exists(DESTINO):
        # No se pisa en silencio: puede tener ediciones a mano.
        respaldo = DESTINO + ".anterior"
        os.replace(DESTINO, respaldo)
        print("Ya había un %s; lo guardé como %s" % (DESTINO, respaldo))

    cfg.guardar(DESTINO)
    print("Escrito %s" % DESTINO)
    print()
    print("  fuente      : %s" % (cfg.fuente.archivo if cfg.fuente.tipo == "archivo"
                                  else "cámara (URL en $%s)" % cfg.fuente.rtsp_variable))
    print("  modelo      : %s  (confianza %.2f)" % (cfg.modelo.archivo,
                                                    cfg.modelo.confianza))
    print("  conteo      : %d frames mínimos, cierra a los %d"
          % (cfg.conteo.frames_minimos, cfg.conteo.cerrar_despues_de))
    print("  zonas       : %s" % (", ".join(z.nombre for z in cfg.zonas) or "ninguna"))
    print()
    print("El sistema sigue leyendo la configuración vieja: este archivo todavía")
    print("no está enganchado. Es para revisarlo y ver si dice lo que tiene que decir.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
