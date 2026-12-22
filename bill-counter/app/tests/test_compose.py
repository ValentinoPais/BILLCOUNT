"""
El docker-compose.yml, revisado por una maquina antes que por docker.

POR QUE EXISTE. `yaml.safe_load` de PyYAML acepta una clave repetida sin decir
nada: se queda con la ultima. El parser de Go que usa docker compose la RECHAZA.
Asi que el archivo pasaba la revision de aca y no levantaba alla:

    mapping key "VENTANA_PREVIA" already defined at line 103

Una variable definida dos veces en el mismo servicio no es un detalle de estilo:
es que una de las dos --la que alguien penso que estaba configurando-- no hace
nada. Y el sintoma es que el proyecto entero no arranca.
"""
import os
import unittest

try:
    import yaml
    HAY_YAML = True
except ImportError:                                  # pragma: no cover
    HAY_YAML = False


def raiz():
    return os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))))


class SinRepetidas(getattr(yaml, "SafeLoader", object) if HAY_YAML else object):
    """Como SafeLoader, pero una clave repetida es un error.

    Es lo que hace docker, y es lo unico que sirve para revisar un archivo que
    va a leer docker."""

    def construct_mapping(self, node, deep=False):
        vistas = set()
        for clave, _valor in node.value:
            k = self.construct_object(clave, deep=deep)
            if k in vistas:
                raise yaml.constructor.ConstructorError(
                    None, None,
                    "clave repetida %r en la linea %d"
                    % (k, clave.start_mark.line + 1), clave.start_mark)
            vistas.add(k)
        return super(SinRepetidas, self).construct_mapping(node, deep=deep)


@unittest.skipUnless(HAY_YAML, "sin PyYAML")
class TestElComposeLevanta(unittest.TestCase):

    def _texto(self):
        with open(os.path.join(raiz(), "docker-compose.yml"), encoding="utf-8") as fh:
            return fh.read()

    def test_no_hay_ninguna_clave_repetida(self):
        try:
            yaml.load(self._texto(), Loader=SinRepetidas)
        except yaml.constructor.ConstructorError as exc:
            self.fail("docker no va a poder leer el compose: %s" % exc)

    def test_el_detector_declara_las_dos_ventanas_UNA_vez(self):
        """Las dos deciden QUE es el billete y se tocan juntas; tenerlas
        repartidas por el archivo fue justo lo que llevo a duplicar una."""
        texto = self._texto()
        for var in ("VENTANA_PREVIA", "VENTANA_POST", "VENTANA"):
            veces = len([l for l in texto.splitlines()
                         if l.strip().startswith(var + ":")])
            self.assertEqual(veces, 1,
                             "%s esta declarada %d veces" % (var, veces))

    def test_los_servicios_de_siempre_siguen_ahi(self):
        data = yaml.safe_load(self._texto())
        for s in ("mysql", "web", "nginx", "bill-counter"):
            self.assertIn(s, data.get("services", {}))
