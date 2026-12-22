"""
overlays.py -- Lo que se dibuja sobre el frame publicado.

El overlay no es decoracion: es la unica forma de ver, mientras pasa, si el
sistema esta contando bien. Una zona dibujada 20 px mas arriba de lo que creias
explica sola por que no cuenta la mitad de los billetes, y un contador que nunca
llega a verde explica por que falta un billete en la tabla.

Se dibuja sobre el frame YA ACHICADO al tamano de publicacion (ver run.py). Por
eso los grosores y las escalas de texto de aca son los que se ven de verdad: si
se dibujara sobre el frame original y se achicara despues, un grosor de 2 px
sobre 4K terminaria en medio pixel.
"""

try:
    import numpy as np
except ImportError:          # pragma: no cover - solo pasa en los tests
    # Donde corre el detector, numpy siempre esta (viene con opencv). Falta solo
    # en los tests, que le pasan a este modulo un cv2 de mentira para contar las
    # llamadas sin instalar opencv. Ahi los puntos van tal cual.
    np = None

GRIS = (170, 170, 170)


def _texto(cv2, frame, texto, org, color, escala=0.6, grosor=1, fondo=0.0):
    """Texto de UN SOLO trazo, con un recuadro oscuro opcional atras.

    Antes el mismo texto se dibujaba DOS VECES: una en negro mas grueso, de
    borde, y otra encima con el color. Dibujar dos veces es una forma cara de
    conseguir un fantasma -- el avance de cada glifo cambia con el grosor, asi
    que las dos pasadas se separan un poco mas en cada letra y al final del
    renglon se ve una sombra corrida hacia la derecha.

    El recuadro oscuro hace el mismo trabajo -- que el texto se lea sobre
    cualquier fondo -- con un solo trazo, asi que no puede fantasmear. `fondo`
    es su opacidad: 0 lo apaga."""
    if fondo > 0:
        (tw, th), base = cv2.getTextSize(texto, cv2.FONT_HERSHEY_SIMPLEX,
                                         escala, grosor)
        x, y = int(org[0]), int(org[1])
        alto, ancho = frame.shape[:2]
        x1, y1 = max(0, x - 3), max(0, y - th - 3)
        x2, y2 = min(ancho, x + tw + 3), min(alto, y + base + 2)
        if x2 > x1 and y2 > y1:
            sub = frame[y1:y2, x1:x2]
            oscuro = sub.copy()
            oscuro[:] = (0, 0, 0)
            cv2.addWeighted(oscuro, fondo, sub, 1.0 - fondo, 0, sub)
    cv2.putText(frame, texto, org, cv2.FONT_HERSHEY_SIMPLEX, escala, color,
                grosor, cv2.LINE_AA)


def dibujar_zonas(cv2, frame, zonas, estilo=None):
    """Las zonas de conteo, con todo lo de afuera oscurecido.

    `zonas`: [(zona, [(px, py), ...]), ...] -- lo que devuelve
    ZoneConfig.poligonos_px.

    Oscurecer el exterior en vez de solo marcar el borde comunica lo que la zona
    REALMENTE hace -- afuera no se cuenta -- de un vistazo, sin tener que
    acordarse de que significa el rectangulo.

    El oscurecido se hace con UNA mascara para todas las zonas juntas, no una
    pasada por zona: con dos zonas, oscurecer dos veces dejaria la interseccion
    el doble de oscura y los huecos entre zonas mas claros que los de afuera --
    un dibujo que miente sobre donde se cuenta."""
    if not zonas:
        return frame

    dim = estilo.zone_dim_outside if estilo else 0.35
    color = tuple(estilo.zone_color) if estilo else (120, 220, 120)
    grosor = estilo.zone_thickness if estilo else 2
    escala = estilo.label_scale if estilo else 0.6
    fondo = estilo.label_fondo if estilo else 0.0

    poligonos = [pts for zona, pts in zonas if len(pts) >= 3 and zona.cuenta]
    if dim > 0 and poligonos:
        # mascara de UN canal, sacada del propio frame para no importar numpy
        # aca: overlays recibe cv2 y nada mas, y asi sigue.
        mascara = frame[:, :, 0].copy()
        mascara[:] = 255
        for pts in poligonos:
            cv2.fillPoly(mascara, [_puntos(pts)], 0)
        oscuro = frame.copy()
        oscuro[:] = (0, 0, 0)
        cv2.addWeighted(oscuro, dim, frame, 1.0 - dim, 0, oscuro)
        cv2.copyTo(oscuro, mascara, frame)     # lo oscuro solo AFUERA

    for zona, pts in zonas:
        if len(pts) < 3:
            continue
        cv2.polylines(frame, [_puntos(pts)], True, color, grosor)
        if zona.nombre:
            x = min(p[0] for p in pts)
            y = min(p[1] for p in pts)
            _texto(cv2, frame, zona.nombre, (x + 4, max(14, y - 6)), color,
                   escala * 0.8, 1, fondo)
    return frame


def _puntos(pts):
    """Lista de (x, y) -> el array Nx1x2 de int32 que piden fillPoly y polylines."""
    if np is None:
        return pts
    return np.array(pts, dtype=np.int32).reshape((-1, 1, 2))


def dibujar_linea(cv2, frame, linea, estilo=None, contados=None, activa=True):
    """La linea de conteo, con una flecha que muestra PARA QUE LADO cuenta.

    La flecha no es decoracion: el sentido es un numero en un archivo y, sin
    verlo dibujado, la mitad de las veces esta al reves -- y una linea al reves
    cuenta cero y no avisa.

    SOLO se llama en modo linea. Antes se dibujaba siempre --apagada y con un
    cartel-- porque la linea se calibraba mirando el video. Hoy el Studio ni
    siquiera la dibuja, asi que en los otros modos lo unico que hacia era
    cruzar el cuadro con una diagonal verde que no significa nada.
    """
    if linea is None or not linea.activa:
        return frame
    alto, ancho = frame.shape[:2]
    color = tuple(estilo.zone_color) if estilo else (120, 220, 120)
    if not activa:
        color = tuple(int(c * 0.45) for c in color)
    grosor = estilo.zone_thickness if estilo else 2
    escala = estilo.label_scale if estilo else 0.6
    fondo = estilo.label_fondo if estilo else 0.0

    (x1, y1), (x2, y2) = linea.a_px(ancho, alto)
    cv2.line(frame, (x1, y1), (x2, y2), color, grosor + 1)

    flecha = linea.flecha_px(ancho, alto)
    if flecha:
        cv2.arrowedLine(frame, flecha[0], flecha[1], color, grosor,
                        line_type=cv2.LINE_AA, tipLength=0.35)

    etiqueta = linea.nombre
    if not activa:
        etiqueta = "%s (dibujada, pero el detector cuenta por track)" % etiqueta
    elif contados is not None:
        etiqueta = "%s: %d" % (etiqueta, contados)
    if etiqueta:
        _texto(cv2, frame, etiqueta, (min(x1, x2) + 6, max(14, min(y1, y2) - 8)),
               color, escala * 0.8, 1, fondo)
    return frame


def dibujar_detecciones(cv2, frame, detecciones, estilo=None):
    """Una caja por billete, del color de su ESTADO, con el valor arriba.

    `detecciones`: dicts con box, clase, conf, estado, frames, frames_necesarios.
    Se pasa un dict y no una tupla larga a proposito: esta lista va a seguir
    creciendo (numero de serie, zona) y una tupla posicional de ocho elementos es
    imposible de leer y facil de romper."""
    for d in detecciones:
        bx1, by1, bx2, by2 = [int(v) for v in d["box"]]
        estado = d.get("estado", "contando")
        color = estilo.color_de(estado) if estilo else GRIS
        grosor = estilo.box_thickness if estilo else 2
        cv2.rectangle(frame, (bx1, by1), (bx2, by2), color, grosor)

        if estilo is not None and not estilo.show_label:
            continue
        partes = []
        clase = d.get("clase")
        if clase is not None:
            # El VALOR, no el nombre de clase: '$10.000' se lee de un vistazo,
            # '10000' hay que traducirlo mentalmente cada vez.
            try:
                partes.append("$" + format(int(clase), ",d").replace(",", "."))
            except (TypeError, ValueError):
                partes.append(str(clase))
        if (estilo is None or estilo.show_conf) and d.get("conf") is not None:
            partes.append("%.2f" % d["conf"])
        # El contador es la pieza diagnostica: se ve cual track avanza hacia el
        # verde y cual se queda a mitad de camino.
        if (estilo is None or estilo.show_progress) and estado == "contando":
            partes.append("%d/%d" % (d.get("frames", 0), d.get("frames_necesarios", 0)))
        if not partes:
            continue
        escala = estilo.label_scale if estilo else 0.6
        grosor_txt = estilo.label_thickness if estilo else 1
        fondo = estilo.label_fondo if estilo else 0.0
        _texto(cv2, frame, " ".join(partes), (bx1, max(14, by1 - 6)), color,
               escala, grosor_txt, fondo)
    return frame


def dibujar_hud(cv2, frame, lineas, estilo=None):
    """Panel arriba a la izquierda con los contadores en vivo."""
    if not lineas or (estilo is not None and not estilo.hud_show):
        return frame
    escala = estilo.hud_scale if estilo else 0.5
    alto_linea = max(12, int(escala * 34))
    alto = alto_linea * len(lineas) + 10
    # El ancho se mide de verdad en vez de estimarlo con 8 px por caracter: con
    # la estimacion, el texto se salia del panel y quedaba la mitad sobre la
    # imagen y la mitad sobre el fondo oscuro.
    ancho = 20 + max(
        cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, escala, 1)[0][0] for t in lineas)
    alto = min(alto, frame.shape[0])
    ancho = min(ancho, frame.shape[1])

    sub = frame[0:alto, 0:ancho]
    if sub.size:
        oscuro = sub.copy()
        oscuro[:] = (0, 0, 0)
        cv2.addWeighted(oscuro, 0.55, sub, 0.45, 0, sub)
    for i, texto in enumerate(lineas):
        # Sin recuadro por texto: el panel entero ya es el fondo oscuro.
        _texto(cv2, frame, texto, (10, alto_linea * (i + 1)), (235, 235, 235),
               escala, 1, 0.0)
    return frame


# Los huesos de la mano, en indices de mediapipe. Se dibujan para poder MIRAR
# por que se conto: una mano mal detectada se ve de una, y un rol al reves
# tambien. Sin esto, el modo gesto seria una caja negra que suma billetes.
HUESOS = ((0, 1), (1, 2), (2, 3), (3, 4),
          (0, 5), (5, 6), (6, 7), (7, 8),
          (5, 9), (9, 10), (10, 11), (11, 12),
          (9, 13), (13, 14), (14, 15), (15, 16),
          (13, 17), (17, 18), (18, 19), (19, 20), (0, 17))
PUNTAS_MANO = (4, 8, 12, 16, 20)


def dibujar_manos(cv2, frame, sostiene, cuenta, estilo=None, distancia=None,
                  agarrando=False):
    """Las dos manos, con los roles a la vista.

    La que SOSTIENE va tenue; la que CUENTA va fuerte y con las puntas de los
    dedos marcadas, porque la punta es lo que decide: es el contacto con el
    billete y desde donde se mide todo. Cuando el gesto esta disparado, la mano
    que cuenta se pinta del color de «contado».

    El numero que se dibuja es la distancia entre manos EN RADIOS de la que
    sostiene -- el valor exacto que compara el umbral. Poder leerlo en el video
    es lo que permite elegir el umbral mirando en vez de adivinando."""
    h, w = frame.shape[:2]
    activo = tuple(estilo.color_de("contado" if agarrando else "contando")
                   if estilo else GRIS)
    base = tuple(estilo.color_de("contando") if estilo else GRIS)
    tenue = tuple(int(c * 0.55) for c in base)
    escala = estilo.label_scale if estilo else 0.6
    grosor_txt = estilo.label_thickness if estilo else 1
    fondo = estilo.label_fondo if estilo else 0.0

    for mano, color, grosor in ((sostiene, tenue, 1), (cuenta, activo, 2)):
        if mano is None or not getattr(mano, "valida", False):
            continue
        pts = [(int(p[0] * w), int(p[1] * h)) for p in mano.puntos]
        for a, b in HUESOS:
            if a < len(pts) and b < len(pts):
                cv2.line(frame, pts[a], pts[b], color, grosor, cv2.LINE_AA)
        if mano is cuenta:
            for i in PUNTAS_MANO:
                if i < len(pts):
                    cv2.circle(frame, pts[i], 4, color, -1, cv2.LINE_AA)

    if sostiene is not None and cuenta is not None and distancia is not None:
        a = sostiene.centro
        b = cuenta.centro
        if a and b:
            pa = (int(a[0] * w), int(a[1] * h))
            pb = (int(b[0] * w), int(b[1] * h))
            cv2.line(frame, pa, pb, activo, 1, cv2.LINE_AA)
            medio = ((pa[0] + pb[0]) // 2, (pa[1] + pb[1]) // 2)
            texto = "%.2f" % distancia if distancia != float("inf") else "-"
            _texto(cv2, frame, texto, (medio[0] + 6, medio[1] - 6), activo,
                   escala * 0.8, grosor_txt, fondo)
    return frame
