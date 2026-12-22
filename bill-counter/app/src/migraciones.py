"""
migraciones.py -- Aplicar los .sql de db/migrations al arrancar el detector.

POR QUE EXISTE. `db/schema.sql` se corre UNA sola vez: el entrypoint de MySQL
mira la carpeta initdb solo cuando el volumen esta vacio. O sea que en una base
que ya existe, una columna nueva solo aparece si alguien se acuerda de correr
la migracion a mano. Y cuando no se acuerda, no falla nada: los billetes se
cuentan, la fila se guarda, y lo unico que se rompe es la parte que usa la
columna nueva -- en silencio, con un error por billete enterrado en el log.

Eso ya nos costo dos corridas enteras. El arreglo no es acordarse mejor: es que
no haya que acordarse.

QUE HACE. Corre TODOS los archivos, en orden de nombre, en cada arranque. Las
migraciones de este proyecto estan escritas para ser idempotentes (preguntan
por information_schema antes de tocar nada), asi que correrlas de nuevo no
cuesta mas que unas consultas a un catalogo que esta en memoria. No hay tabla
de control, y eso es a proposito: una tabla de control es una segunda fuente de
verdad que se puede desincronizar de la base que dice describir.

NUNCA VOLTEA EL CONTEO. Si una migracion falla, se avisa con nombre y motivo y
se sigue. Un detector que no arranca porque una columna opcional no se pudo
agregar es peor que un detector que cuenta y avisa.
"""

import logging
import os

log = logging.getLogger("migraciones")


def sentencias(sql):
    """Las sentencias de un .sql, sin comentarios ni lineas vacias.

    Se parte por `;` a lo bruto, y alcanza porque estas migraciones son DDL:
    no hay procedimientos, ni delimitadores raros, ni `;` adentro de un texto.
    Para no arriesgar, una linea que tenga comillas conserva su comentario al
    final en vez de que se lo corten mal."""
    lineas = []
    for linea in sql.splitlines():
        pelada = linea.strip()
        if not pelada or pelada.startswith("--"):
            continue
        if "--" in linea and '"' not in linea and "'" not in linea:
            linea = linea.split("--", 1)[0]
        lineas.append(linea)
    return [s.strip() for s in "\n".join(lineas).split(";") if s.strip()]


def archivos(carpeta):
    """Los .sql de la carpeta, en orden de nombre (que es orden de fecha:
    los nombres empiezan con la fecha justamente para eso)."""
    try:
        nombres = sorted(n for n in os.listdir(carpeta) if n.endswith(".sql"))
    except OSError:
        return []
    return [os.path.join(carpeta, n) for n in nombres]


def aplicar(cur, carpeta):
    """Corre las migraciones con el cursor dado. Devuelve (ok, fallados).

    `fallados` son los nombres que no se pudieron aplicar, para poder decirlos
    todos juntos en una linea en vez de uno por billete."""
    rutas = archivos(carpeta)
    if not rutas:
        return 0, []
    ok, fallados = 0, []
    for ruta in rutas:
        nombre = os.path.basename(ruta)
        try:
            with open(ruta, encoding="utf-8") as fh:
                texto = fh.read()
        except OSError as exc:
            log.error("no pude leer %s (%s)", nombre, exc)
            fallados.append(nombre)
            continue
        try:
            for sentencia in sentencias(texto):
                cur.execute(sentencia)
                # Los SELECT de control devuelven filas. Sin consumirlas, la
                # consulta siguiente falla con "Unread result found" y la
                # migracion se cae por un mensaje que no tiene nada que ver.
                try:
                    cur.fetchall()
                except Exception:
                    pass
            ok += 1
        except Exception as exc:
            log.error("la migracion %s fallo (%s)", nombre, exc)
            fallados.append(nombre)
    return ok, fallados
