"""
Pruebas de engine/secciones.py — la gramática ÚNICA del nombre de sección.

El módulo existe por un bug concreto que documenta su propio docstring: el
constructor de ETABS solo aceptaba enteros y sobre `'C27.5x30'` enganchaba
`«5x30»`, metiendo una columna de 5×30 cm en el modelo. Silencioso. Mientras
tanto el linter y el exportador .e2k sí aceptaban decimales, así que los tres
módulos no coincidían.

`TestRegresionC27` fija exactamente ese caso: si alguien vuelve a escribir una
regex que se coma el `27.`, se cae acá y no en un modelo entregado.

`TestConsistenciaEntreModulos` compara los wrappers presentes en ESTE
repositorio. La batería completa —los ~13 módulos que menciona el docstring de
`secciones.py`— vive en la aplicación privada; acá solo está `despiece.py`.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import secciones
from engine.despiece import _dims_cm

NOMBRES = ["C30x30", "V25x35", "40x60", " c27.5 X 30 ", "C27.5x30",
           "V30X50", "c40x60", "Muro20", "", "PLACA"]


class TestRegresionC27(unittest.TestCase):
    """El bug que originó el módulo: 'C27.5x30' NO es 5×30."""

    def test_decimal_no_se_parte(self):
        self.assertEqual(secciones.parse("C27.5x30"), ("C", 27.5, 30.0))

    def test_no_devuelve_el_5_del_decimal(self):
        _, b, h = secciones.parse("C27.5x30")
        self.assertNotEqual(b, 5.0)
        self.assertAlmostEqual(b, 27.5, places=9)

    def test_dims_cm_del_caso_del_bug(self):
        self.assertEqual(secciones.dims_cm("C27.5x30"), (27.5, 30.0))


class TestComoSeEscribeAca(unittest.TestCase):
    """Coma decimal, metros y el signo ×. Con la coma volvía el error del 27.5 y en metros
    una columna de 30×50 quedaba de 0.3×0.5 cm."""

    def test_coma_decimal(self):
        self.assertEqual(secciones.dims_cm("C27,5x30"), (27.5, 30.0))
        self.assertEqual(secciones.dims_cm("V30x62,5"), (30.0, 62.5))

    def test_en_metros(self):
        for nombre, esperado in (("0.30x0.50", (30.0, 50.0)), ("C1,20x0,90", (120.0, 90.0)),
                                 ("C 1x1", (100.0, 100.0)), ("V0.3 X 0.65", (30.0, 65.0))):
            b, h = secciones.dims_cm(nombre)
            self.assertAlmostEqual(b, esperado[0], places=9, msg=nombre)
            self.assertAlmostEqual(h, esperado[1], places=9, msg=nombre)
            self.assertAlmostEqual(secciones.dims_m(nombre)[1], esperado[1] / 100, places=9)
        self.assertEqual(secciones.dims_cm("V12x40"), (12.0, 40.0))              # cm

    def test_otros_signos_de_por(self):
        self.assertEqual(secciones.parse("C30×50"), ("C", 30.0, 50.0))
        self.assertEqual(secciones.parse("C30*50"), ("C", 30.0, 50.0))

    def test_un_lado_en_cada_unidad_se_rechaza(self):
        for nombre in ("C0.3x50", "V30x0.5", "C0x30"):
            with self.assertRaises(ValueError, msg=nombre) as e:
                secciones.parse(nombre)
            self.assertIn(nombre, str(e.exception))


class TestGramatica(unittest.TestCase):

    def test_con_prefijo(self):
        self.assertEqual(secciones.parse("C30x30"), ("C", 30.0, 30.0))
        self.assertEqual(secciones.parse("V25x35"), ("V", 25.0, 35.0))

    def test_sin_prefijo(self):
        self.assertEqual(secciones.parse("40x60"), ("", 40.0, 60.0))

    def test_tolera_espacios_y_mayusculas(self):
        self.assertEqual(secciones.parse(" c27.5 X 30 "), ("c", 27.5, 30.0))
        self.assertEqual(secciones.parse("V30X50"), ("V", 30.0, 50.0))

    def test_sin_patron_devuelve_none(self):
        """'Muro20' no trae NxN: el default es dato del dominio de quien
        llama, no de la gramática."""
        for nombre in ("Muro20", "", "PLACA", None, "sin numeros"):
            self.assertIsNone(secciones.parse(nombre), msg=repr(nombre))

    def test_default_cuando_no_parsea(self):
        self.assertEqual(secciones.dims_cm("Muro20"), (30.0, 30.0))
        self.assertEqual(secciones.dims_cm("Muro20", default=(20.0, 100.0)),
                         (20.0, 100.0))

    def test_metros_es_centimetros_sobre_cien(self):
        for nombre in NOMBRES:
            cm = secciones.dims_cm(nombre, default=(30.0, 30.0))
            m = secciones.dims_m(nombre, default=(0.30, 0.30))
            self.assertAlmostEqual(m[0], cm[0] / 100.0, places=12,
                                   msg=nombre)
            self.assertAlmostEqual(m[1], cm[1] / 100.0, places=12,
                                   msg=nombre)


class TestConsistenciaEntreModulos(unittest.TestCase):
    """Los wrappers presentes en este repositorio tienen que coincidir con la
    gramática. Una divergencia acá es el bug de 2026-07-11 volviendo."""

    def test_despiece_usa_la_gramatica_unica(self):
        for nombre in filter(secciones.parse, NOMBRES):
            self.assertEqual(_dims_cm(nombre), secciones.dims_cm(nombre),
                             msg=f"sección {nombre!r}")

    def test_despiece_tambien_en_el_caso_del_bug(self):
        self.assertEqual(_dims_cm("C27.5x30"), (27.5, 30.0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
