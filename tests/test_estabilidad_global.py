"""
Pruebas de engine/estabilidad_global.py.

Acá no hay hoja de referencia contra la cual calibrar, y no hace falta: el
método de dovelas tiene invariantes que se pueden comprobar solos y que no
dependen de nadie.

  · Bishop da SIEMPRE un FS mayor que Fellenius sobre el mismo círculo.
    Fellenius ignora las fuerzas entre dovelas y por eso subestima.
  · Con φ = 0 y sin agua, FS = Σ(c·Δl)/Σ(W·senα) es LINEAL en c: duplicar la
    cohesión duplica el FS, exacto.
  · Un talud más parado, agua, o una sobrecarga encima bajan el FS.

Si alguien toca el motor y rompe cualquiera de esas, la batería lo caza sin
tener que confiar en un número copiado.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.estabilidad_global import (FS_GLOBAL_MIN, buscar_circulo_critico,
                                        factor_seguridad)

# Talud 1:2 de 6 m de altura
PERFIL = [(0.0, 0.0), (10.0, 0.0), (22.0, 6.0), (40.0, 6.0)]
SUELO = [{"espesor": 20.0, "gamma": 1.9, "c": 2.0, "phi": 20.0}]
CIRCULO = dict(xc=16.0, yc=14.0, R=15.0)


class TestInvariantes(unittest.TestCase):

    def test_bishop_mayor_que_fellenius(self):
        """Fellenius ignora las fuerzas entre dovelas y subestima. La
        desigualdad se cumple para cualquier círculo válido."""
        fel = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                               metodo="fellenius")
        bis = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                               metodo="bishop")
        self.assertGreater(bis["FS"], fel["FS"])

    def test_desigualdad_en_varios_circulos(self):
        for xc, yc, R in ((14.0, 12.0, 13.0), (16.0, 14.0, 15.0),
                          (18.0, 16.0, 18.0)):
            fel = factor_seguridad(xc, yc, R, PERFIL, SUELO, "fellenius")
            bis = factor_seguridad(xc, yc, R, PERFIL, SUELO, "bishop")
            if fel["valido"] and bis["valido"]:
                self.assertGreater(bis["FS"], fel["FS"],
                                   msg=f"círculo {xc},{yc},{R}")

    def test_phi_cero_es_lineal_en_cohesion(self):
        """Sin fricción, FS = Σ(c·Δl)/Σ(W·senα): duplicar c duplica FS."""
        base = None
        for factor in (1.0, 2.0, 4.0):
            suelo = [{"espesor": 20.0, "gamma": 1.9, "c": 2.0 * factor,
                      "phi": 0.0}]
            r = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=suelo,
                                 metodo="fellenius")
            if base is None:
                base = r["FS"]
            else:
                self.assertAlmostEqual(r["FS"] / base, factor, places=9)

    def test_mas_friccion_mas_seguridad(self):
        flojo = factor_seguridad(**CIRCULO, perfil=PERFIL,
                                 estratos=[{"espesor": 20.0, "gamma": 1.9,
                                            "c": 2.0, "phi": 10.0}])
        firme = factor_seguridad(**CIRCULO, perfil=PERFIL,
                                 estratos=[{"espesor": 20.0, "gamma": 1.9,
                                            "c": 2.0, "phi": 32.0}])
        self.assertGreater(firme["FS"], flojo["FS"])

    def test_convergencia_por_numero_de_dovelas(self):
        """30 dovelas ya converge: pasar a 80 no cambia el FS más de 1 %."""
        pocas = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                                 n_dovelas=30)
        muchas = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                                  n_dovelas=80)
        self.assertLess(abs(muchas["FS"] - pocas["FS"]) / pocas["FS"], 0.01)


class TestEfectosDesfavorables(unittest.TestCase):

    def test_agua_baja_el_fs(self):
        seco = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO)
        mojado = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                                  nivel_freatico=4.0)
        self.assertLess(mojado["FS"], seco["FS"])

    def test_sobrecarga_encima_baja_el_fs(self):
        """El muro entra por acá: como carga sobre el terreno."""
        sin = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO)
        con = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                               sobrecargas=[{"x_ini": 22.0, "x_fin": 30.0,
                                             "q": 10.0}])
        self.assertLess(con["FS"], sin["FS"])

    def test_talud_mas_parado_baja_el_fs(self):
        """Hay que comparar el círculo CRÍTICO de cada talud, no un círculo
        fijo: uno bien colocado para el talud suave queda mal colocado para el
        parado y da un FS mayor que no significa nada."""
        suave = [(0.0, 0.0), (10.0, 0.0), (26.0, 6.0), (40.0, 6.0)]
        parado = [(0.0, 0.0), (10.0, 0.0), (16.0, 6.0), (40.0, 6.0)]
        malla = dict(x_centros=(11.0, 22.0, 6), y_centros=(9.0, 20.0, 6),
                     radios=(10.0, 22.0, 6))
        a = buscar_circulo_critico(suave, SUELO, **malla)
        b = buscar_circulo_critico(parado, SUELO, **malla)
        self.assertTrue(a["valido"] and b["valido"])
        self.assertLess(b["FS"], a["FS"])


class TestValidaciones(unittest.TestCase):

    def test_metodo_desconocido(self):
        with self.assertRaises(ValueError):
            factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                             metodo="janbu")

    def test_sin_estratos(self):
        with self.assertRaises(ValueError):
            factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=[])

    def test_radio_invalido(self):
        with self.assertRaises(ValueError):
            factor_seguridad(16.0, 14.0, -1.0, PERFIL, SUELO)

    def test_circulo_que_no_corta_el_terreno(self):
        r = factor_seguridad(16.0, 200.0, 2.0, PERFIL, SUELO)
        self.assertFalse(r["valido"])
        self.assertIn("motivo", r)

    def test_veredicto_contra_el_minimo(self):
        r = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO)
        self.assertEqual(r["minimo"], FS_GLOBAL_MIN)
        self.assertEqual(r["cumple"], r["FS"] >= FS_GLOBAL_MIN)


class TestBusquedaCritica(unittest.TestCase):

    MALLA = dict(x_centros=(13.0, 19.0, 4), y_centros=(11.0, 17.0, 4),
                 radios=(12.0, 19.0, 4))

    def test_encuentra_un_critico(self):
        r = buscar_circulo_critico(PERFIL, SUELO, **self.MALLA)
        self.assertTrue(r["valido"])
        self.assertGreater(r["evaluados"], 0)
        self.assertIn("xc", r["circulo"])

    def test_el_critico_es_el_minimo_de_la_malla(self):
        """Fuerza bruta a propósito: ningún círculo evaluado puede tener un FS
        menor que el reportado como crítico."""
        r = buscar_circulo_critico(PERFIL, SUELO, **self.MALLA)
        for xc in (13.0, 15.0, 17.0, 19.0):
            for yc in (11.0, 13.0, 15.0, 17.0):
                for R in (12.0, 14.0, 16.0, 19.0):
                    one = factor_seguridad(xc, yc, R, PERFIL, SUELO)
                    if one["valido"]:
                        self.assertLessEqual(r["FS"] - 1e-9, one["FS"])

    def test_malla_sin_circulos_validos(self):
        r = buscar_circulo_critico(PERFIL, SUELO,
                                   x_centros=(500.0, 500.0, 1),
                                   y_centros=(500.0, 500.0, 1),
                                   radios=(1.0, 1.0, 1))
        self.assertFalse(r["valido"])

    def test_pasos_invalidos(self):
        with self.assertRaises(ValueError):
            buscar_circulo_critico(PERFIL, SUELO, x_centros=(1.0, 2.0, 0),
                                   y_centros=(1.0, 2.0, 2),
                                   radios=(1.0, 2.0, 2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
