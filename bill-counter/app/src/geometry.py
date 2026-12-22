"""
geometry.py -- La geometria del cuadro: zonas y linea de conteo.

Una sola definicion de cada cosa, para que una zona se comporte igual la
calcule quien la calcule.

Todo trabaja en coordenadas normalizadas 0..1: la calibracion no depende de la
resolucion, asi que cambiar la camara no obliga a recalibrar.
"""


def punto_en_poligono(x, y, puntos):
    """True si (x, y) cae adentro del poligono. Ray casting.

    Se tira un rayo horizontal hacia la derecha desde el punto y se cuentan los
    lados que cruza: impar = adentro, par = afuera. Es el algoritmo clasico y
    anda con cualquier poligono, concavo incluido -- que importa porque una
    bandeja en diagonal o con una esquina comida no es un rectangulo.

    Los bordes cuentan como ADENTRO. Un billete apoyado justo sobre la linea
    tiene que contarse: no contarlo seria perder plata por medio pixel.
    """
    n = len(puntos)
    if n < 3:
        return False

    # Sobre el borde: se chequea aparte porque el ray casting es ambiguo ahi
    # (segun de que lado caiga el redondeo cuenta un cruce o ninguno).
    for i in range(n):
        ax, ay = puntos[i]
        bx, by = puntos[(i + 1) % n]
        if _en_el_segmento(x, y, ax, ay, bx, by):
            return True

    adentro = False
    j = n - 1
    for i in range(n):
        xi, yi = puntos[i]
        xj, yj = puntos[j]
        if (yi > y) != (yj > y):
            corte = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < corte:
                adentro = not adentro
        j = i
    return adentro


def _en_el_segmento(x, y, ax, ay, bx, by, tol=1e-9):
    """True si (x, y) esta sobre el segmento a-b (con una tolerancia minima)."""
    cruz = (bx - ax) * (y - ay) - (by - ay) * (x - ax)
    if abs(cruz) > tol * max(1.0, abs(bx - ax) + abs(by - ay)):
        return False
    return (min(ax, bx) - tol <= x <= max(ax, bx) + tol
            and min(ay, by) - tol <= y <= max(ay, by) + tol)


def poligono_a_px(puntos, w, h):
    """Puntos normalizados 0..1 -> puntos en pixeles de ESTE frame."""
    return [(int(round(px * w)), int(round(py * h))) for px, py in puntos]


def rectangulo_a_poligono(coords):
    """[x1, y1, x2, y2] -> los cuatro vertices, en orden y enderezado.

    El rectangulo es el caso de cuatro puntos del poligono, asi que adentro del
    sistema existe una sola forma. El rectangulo sigue siendo la manera comoda
    de DIBUJARLO (dos clicks), no una segunda cosa que mantener."""
    if not coords or len(coords) != 4:
        return []
    x1, y1, x2, y2 = [float(v) for v in coords]
    x1, x2 = min(x1, x2), max(x1, x2)
    y1, y2 = min(y1, y2), max(y1, y2)
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


# ------------------------------------------------------------------- linea
#
# Por que vuelve la linea despues de haberla sacado: se saco cuando el modelo
# era "un track estable es un billete", y ahi no aportaba nada. Pero ese modelo
# se cayo con los datos: el detector encuentra los billetes bien -- demasiado
# bien, le reconoce un $500 por una esquinita que asoma detras de otro -- y lo
# que falla es la IDENTIDAD. Una mano que pasa por encima y ByteTrack le cambia
# el id; se reordena el fajo y un billete que estaba tapado aparece y se cuenta
# de nuevo.
#
# La linea cambia la pregunta. En vez de "¿este objeto es el mismo de antes?",
# que hay que responder durante toda la vida del billete, pregunta "¿algo cruzo
# por aca reciEn?", que solo necesita saber donde estaba ese algo UN frame
# antes. La identidad pasa de global a local, y local es lo unico que el tracker
# sabe hacer bien.


def lado_de_la_linea(a, b, p):
    """De que lado de la recta a->b cae p.

    +1 a la izquierda, -1 a la derecha, 0 justo encima. Es el signo del producto
    cruz; el sentido (que es "izquierda") queda fijado por el orden en que se
    dibujo la linea, que es lo que despues permite contar en una sola direccion.
    """
    v = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    if v > 0:
        return 1
    if v < 0:
        return -1
    return 0


def _se_cortan(p1, p2, p3, p4):
    """True si el segmento p1-p2 corta al segmento p3-p4."""
    d1 = lado_de_la_linea(p3, p4, p1)
    d2 = lado_de_la_linea(p3, p4, p2)
    d3 = lado_de_la_linea(p1, p2, p3)
    d4 = lado_de_la_linea(p1, p2, p4)
    if d1 * d2 < 0 and d3 * d4 < 0:
        return True
    # Casos degenerados: un extremo justo sobre el otro segmento.
    for d, (q, r, s) in ((d1, (p3, p4, p1)), (d2, (p3, p4, p2)),
                         (d3, (p1, p2, p3)), (d4, (p1, p2, p4))):
        if d == 0 and _en_el_segmento(s[0], s[1], q[0], q[1], r[0], r[1]):
            return True
    return False


def cruce(a, b, antes, ahora):
    """Sentido en que el movimiento antes->ahora cruza el SEGMENTO a-b.

    Devuelve +1 si cruza de derecha a izquierda de a->b, -1 al reves, y 0 si no
    lo cruza. El 0 incluye el caso de pasar cerca sin tocarlo y el de moverse a
    lo largo de la linea sin atravesarla.

    Se chequea contra el SEGMENTO y no contra la recta infinita: si no, un
    billete moviendose lejos de la linea pero alineado con su prolongacion
    contaria igual.
    """
    if antes is None or ahora is None:
        return 0
    if not _se_cortan(antes, ahora, a, b):
        return 0
    d_antes = lado_de_la_linea(a, b, antes)
    d_ahora = lado_de_la_linea(a, b, ahora)
    if d_antes == d_ahora:
        return 0                      # rozo la linea y volvio al mismo lado
    if d_antes == 0 or d_ahora == 0:
        # Salio de la linea o llego justo encima: todavia no cruzo del todo. Se
        # ignora este frame; si sigue, el proximo lo resuelve. Contar aca haria
        # que un billete apoyado JUSTO sobre la linea sume cada vez que tiembla.
        return 0
    return 1 if d_ahora > 0 else -1
