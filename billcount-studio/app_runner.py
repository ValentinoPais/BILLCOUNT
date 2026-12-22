"""
app_runner.py -- Correr el stack Docker de BillCount desde el Studio, sin comandos a mano.

Modelo:
  - BASE (siempre): base de datos + web + nginx. Es lo que tiene que estar arriba
    para que la aplicacion exista, aunque la web todavia este vacia.
  - MODULOS (opcionales): se prenden y apagan a gusto. Hoy hay uno solo,
    bill-counter. Cuando aparezca otro (por ejemplo una camara de mostrador),
    se agrega una linea a MODULES y la UI lo muestra sola.

Adaptado de dataset-studio/app_runner.py. Se saco el selector de web vieja/nueva:
aca hay un solo compose y una sola web, asi que esa complejidad no aplica.

Es una herramienta LOCAL de desarrollo: automatiza lo que harias a mano en una
terminal. No es la web levantando contenedores.
"""
import os
import subprocess

# Un solo compose en la raiz del proyecto (a diferencia de vision-lab, que tenia
# el suyo mas un override y composes aparte por modulo).
BASE_FILES = ["docker-compose.yml"]

# Puerto publicado por nginx en el host. 8001 y no 8000 porque el proyecto de
# cafes ya usa el 8000: el puerto del host es GLOBAL a la maquina, asi que dos
# proyectos no pueden publicarlo al mismo tiempo.
DEFAULT_WEB_PORT = "8001"

# Lo que siempre forma parte de la base.
BASE_SERVICES = ["mysql", "web", "nginx"]

# MODULOS opcionales: (servicio, etiqueta en la UI, compose-file extra o None si
# vive en el compose base).
MODULES = [
    ("bill-counter", "Conteo de billetes", None),
]

# CREATE_NO_WINDOW en Windows: que no parpadee una consola por cada comando docker.
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def project_dir(base_dir):
    """Raiz del proyecto (la carpeta madre de billcount-studio/), donde vive el compose."""
    return os.path.normpath(os.path.join(base_dir, ".."))


def env_val(base_dir, clave, por_defecto=""):
    """Un valor del .env del proyecto, o `por_defecto`.

    Se lee el archivo en cada llamada en vez de cachear: asi cambiar el .env se
    nota sin reiniciar el Studio."""
    env_path = os.path.join(project_dir(base_dir), ".env")
    prefijo = clave + "="
    try:
        with open(env_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith(prefijo) and not line.startswith("#"):
                    valor = line.split("=", 1)[1].strip()
                    if valor:
                        return valor
    except OSError:
        pass
    return os.environ.get(clave) or por_defecto


def web_port(base_dir):
    """Puerto publicado, leido del .env del proyecto si existe.

    Asi el boton "Abrir web" sigue apuntando bien si cambias WEB_PORT."""
    return env_val(base_dir, "WEB_PORT", DEFAULT_WEB_PORT)


def web_url(base_dir):
    """URL de la web (nginx con TLS; cert self-signed: el navegador avisa)."""
    return "https://localhost:%s" % web_port(base_dir)


def module_file(service):
    """El compose-file extra (-f) que define ese modulo, o None si vive en el base."""
    return next((f for s, _label, f in MODULES if s == service), None)


def build_cmd(action, services=None, extra_files=None, build=True, force_recreate=False):
    """Comando `docker compose ...`.

    action: up | stop | restart | down | ps | logs.
    `services`: a que servicios aplica (up/logs).
    `extra_files`: compose files extra de modulos (-f).
    `build`: en 'up', si agrega --build."""
    files = list(BASE_FILES) + [f for f in (extra_files or []) if f and f not in BASE_FILES]
    cmd = ["docker", "compose"]
    for f in files:
        cmd += ["-f", f]
    if action == "up":
        cmd += ["up", "-d"] + (["--build"] if build else [])
        if build:
            # Salida plana: sin esto buildkit dibuja barras de progreso con
            # caracteres de cuadro y las reescribe en el lugar. En una consola
            # que existe para LEERSE eso es ilegible, y ademas el log que queda
            # despues de una construccion fallida no sirve para nada.
            cmd.insert(cmd.index("up"), "--progress=plain")
        # Cambiar el .env NO alcanza para que un contenedor ya creado tome las
        # variables nuevas: docker solo las lee al crearlo. Sin --force-recreate,
        # "guardar y aplicar" parece funcionar y el detector sigue con la fuente
        # vieja, que es el peor resultado posible.
        if force_recreate:
            cmd += ["--force-recreate"]
    elif action == "stop":
        cmd += ["stop"]
    elif action == "restart":
        cmd += ["restart"]
    elif action == "down":
        cmd += ["down"]                 # NUNCA -v: borraria el volumen de la DB
    elif action == "ps":
        cmd += ["ps"]                   # por defecto lista SOLO los que estan corriendo
    elif action == "logs":
        cmd += ["logs", "-f", "--tail", "100"]
    elif action == "recrear":
        # Levanta de nuevo SOLO lo que se le pida, forzando un contenedor nuevo.
        # Es lo que hace falta para volver a correr el detector desde cero: un
        # `restart` reusa el contenedor y, con un video como fuente, ni siquiera
        # vuelve a empezar la corrida.
        cmd += ["up", "-d", "--force-recreate", "--no-deps"]
    else:
        raise ValueError("accion desconocida: %s" % action)
    if action not in ("down", "ps"):
        cmd += list(services or [])
    return cmd


def running_services(text, services):
    """Subconjunto de `services` que aparecen CORRIENDO en la salida de `docker compose ps`
    (que por defecto lista solo los que estan arriba).

    Match EXACTO contra los tokens de cada linea: la columna SERVICE trae el
    nombre pelado, asi 'web' NO matchea por error dentro de 'billcount-web'.
    Robusto entre versiones de docker (no depende de --format)."""
    tokens = set()
    for line in (text or "").splitlines():
        tokens.update(line.split())
    return {s for s in services if s in tokens}


def run_stream(cmd, cwd, on_line, stop_flag=None):
    """Corre `cmd` en `cwd`, llama on_line(str) por cada linea (stdout+stderr fusionados)
    y devuelve el returncode. Si stop_flag() da True, mata el proceso (para 'logs -f').

    UTF-8 EXPLICITO, Y NO ES UN DETALLE. Con `text=True` a secas, Python decodifica
    con la codificacion del sistema -- en Windows en espanol, cp1252 -- y docker
    escribe UTF-8. La primera barra de progreso de pip trae un guion largo
    (U+2501 = E2 94 81), cp1252 no sabe que hacer con el 0x81, el hilo que lee
    revienta con UnicodeDecodeError y la construccion se corta.

    Lo peor es como se ve desde afuera: la consola queda vacia y aparece
    "fallo (rc=1)", que parece un error de Docker. Docker estaba bien; el que se
    rompia era el que miraba.

    `errors="replace"` ademas: un caracter partido al final del buffer no puede
    llevarse puesta una construccion de diez minutos."""
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace",
                            bufsize=1, creationflags=_NO_WINDOW)
    try:
        for line in iter(proc.stdout.readline, ""):
            if line:
                on_line(line.rstrip("\n"))
            if stop_flag is not None and stop_flag():
                proc.terminate()
                break
    except Exception as exc:
        # Que leer la salida falle no puede parecer que fallo el comando. Se
        # dice lo que paso de verdad y se deja que el proceso termine solo.
        on_line("[el Studio no pudo leer la salida: %s]" % exc)
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass
        rc = proc.wait()
    return rc
