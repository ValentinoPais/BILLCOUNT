"""
serial_reader.py -- Lectura del numero de serie. STUB.

Aca es donde va el OCR, y esta vacio a proposito: es la pieza que hay que
construir, no una que se pueda copiar del sistema de cafes.

El pipeline que va aca adentro NO es "tirarle OCR al frame". Es:

  1. YOLO detecta el billete con 4 keypoints (las esquinas), no solo un bbox.
  2. Homografia -> se rectifica a un canvas canonico de 155x65 mm a DPI fijo.
     El billete queda siempre plano, derecho y del mismo tamano.
  3. Crop de la region de la serie: en espacio canonico su posicion es FIJA por
     denominacion y serie. Es una constante, no una busqueda.
  4. Reconocedor de texto chico (PaddleOCR / PARSeq) sobre ESE crop, con el
     charset restringido al formato real de la serie.

Hacerlo asi es mucho mas robusto y mas rapido que un OCR generico sobre la
imagen entera.

Presupuesto de resolucion (la restriccion que define todo el montaje fisico):
los caracteres de la serie miden ~2,5-3 mm. Para OCR confiable hacen falta
20-25 px de alto por caracter, comodo 30+. Eso es ~10 px/mm, o sea ~250-300 DPI
equivalentes. Con un FOV de 200 mm y una camara 4K sobran (19 px/mm); con el
mismo sensor mirando un escritorio entero (600 mm) no alcanza (6,4 px/mm).

Ojo con el stream: H.264/H.265 a bitrate tipico destruye justo las frecuencias
altas donde viven estos caracteres. Se puede tener resolucion geometrica
perfecta y recibir un manchon igual.
"""


def read_serial(frame, box, denomination=None):
    """Lee el numero de serie de UN billete.

    `frame`: imagen BGR completa. `box`: (x1, y1, x2, y2) del billete.
    Devuelve (texto, confianza 0..1) o (None, None) si no se pudo leer.

    STUB: devuelve (None, None). El detector lo soporta sin romperse -- los
    billetes salen contados y clasificados, con la serie marcada como ilegible.
    """
    return None, None


def is_available():
    """True cuando haya un lector de verdad detras. Hoy, False."""
    return False
