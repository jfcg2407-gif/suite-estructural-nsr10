"""
Pruebas de la propia batería de pruebas.

Existe por un error que cometí escribiendo `tests/test_zapatas.py`: agregué al
final una clase `TestPresionBiaxial` cuando el archivo YA tenía una con ese
nombre. Python no avisa — la segunda definición pisa a la primera y las pruebas
viejas simplemente dejan de existir. Nueve se perdieron y el total pasó de 399 a
411 en vez de a 420, que fue la única señal.

Es la misma clase de fallo silencioso que el resto de la suite persigue en el
motor: algo que se calla y sigue en verde. Que la batería se lo aplique a sí
misma no es lujo — es la única forma de que un `OK` signifique lo que dice.
"""
import ast
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
TESTS = RAIZ / "tests"
ENGINE = RAIZ / "engine"

_RUTAS = re.compile(r"\b(?:tests|engine)/[\w/]+\.py")
_REFS = re.compile(r"([\w/]+\.py)::(\w+)")


def _archivos(carpeta):
    return sorted(p for p in carpeta.glob("*.py") if p.name != "__init__.py")


def _leer(path):
    return path.read_text(encoding="utf-8")


def _arbol(path):
    return ast.parse(_leer(path), filename=str(path))


class TestSinNombresPisados(unittest.TestCase):
    """Dos definiciones con el mismo nombre en un archivo: la segunda gana y la
    primera se pierde sin ruido."""

    def test_no_hay_clases_de_prueba_repetidas(self):
        for path in _archivos(TESTS):
            vistos, repetidos = set(), []
            for nodo in _arbol(path).body:
                if isinstance(nodo, ast.ClassDef):
                    if nodo.name in vistos:
                        repetidos.append(f"{nodo.name} (línea {nodo.lineno})")
                    vistos.add(nodo.name)
            self.assertEqual(repetidos, [],
                             msg=f"{path.name}: clases pisadas → sus pruebas "
                                 f"no se ejecutan")

    def test_no_hay_metodos_de_prueba_repetidos(self):
        """El mismo problema un nivel más abajo, y aún más fácil de no ver."""
        for path in _archivos(TESTS):
            for nodo in _arbol(path).body:
                if not isinstance(nodo, ast.ClassDef):
                    continue
                vistos, repetidos = set(), []
                for m in nodo.body:
                    if isinstance(m, ast.FunctionDef) and m.name.startswith("test"):
                        if m.name in vistos:
                            repetidos.append(f"{m.name} (línea {m.lineno})")
                        vistos.add(m.name)
                self.assertEqual(repetidos, [],
                                 msg=f"{path.name}::{nodo.name}: métodos pisados")

    def test_no_hay_funciones_repetidas_en_el_motor(self):
        """Y en el motor, donde el efecto es que se ejecuta una fórmula que no
        es la que se está leyendo."""
        for path in _archivos(ENGINE):
            vistos, repetidos = set(), []
            for nodo in _arbol(path).body:
                if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef,
                                     ast.ClassDef)):
                    if nodo.name in vistos:
                        repetidos.append(f"{nodo.name} (línea {nodo.lineno})")
                    vistos.add(nodo.name)
            self.assertEqual(repetidos, [], msg=f"engine/{path.name}")


class TestCoberturaDeFunciones(unittest.TestCase):
    """Toda función pública del motor tiene que aparecer en alguna prueba.

    No mide cobertura de líneas: mide que nadie agregue una función al motor sin
    ejercitarla. `despiece.py` llegó a tener ocho funciones públicas y cero
    pruebas siendo el módulo que decide el acero que se compra.
    """

    def test_toda_funcion_publica_se_menciona_en_las_pruebas(self):
        texto = "".join(_leer(p) for p in _archivos(TESTS))
        faltan = []
        for path in _archivos(ENGINE):
            for nodo in _arbol(path).body:
                if (isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and not nodo.name.startswith("_")
                        and nodo.name not in texto):
                    faltan.append(f"engine/{path.name}::{nodo.name}")
        self.assertEqual(faltan, [], msg="funciones públicas sin prueba")


class TestPromesasDeLaDocumentacion(unittest.TestCase):
    """Los docstrings citan archivos y clases de prueba. Si la cita no existe,
    la documentación promete una garantía que nadie está dando."""

    def test_las_rutas_citadas_existen(self):
        rotas = []
        for carpeta in (ENGINE, TESTS):
            for path in _archivos(carpeta):
                texto = _leer(path)
                for ruta in sorted(set(_RUTAS.findall(texto))):
                    if not (RAIZ / ruta).exists():
                        rotas.append(f"{path.name} → {ruta}")
        self.assertEqual(rotas, [], msg="rutas citadas que no existen")

    def test_las_clases_de_prueba_citadas_existen(self):
        rotas = []
        for carpeta in (ENGINE, TESTS):
            for path in _archivos(carpeta):
                texto = _leer(path)
                for ruta, clase in sorted(set(_REFS.findall(texto))):
                    destino = RAIZ / ruta
                    if destino.exists() and clase not in _leer(destino):
                        rotas.append(f"{path.name} → {ruta}::{clase}")
        self.assertEqual(rotas, [], msg="clases citadas que no existen")


if __name__ == "__main__":
    unittest.main(verbosity=2)
