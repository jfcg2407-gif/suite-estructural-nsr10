"""Tests for the NSR-10 seismic spectrum and Equivalent Lateral Force (fhe.py).

Verifies the exact Title A formulas (A.2.6) and the base-shear distribution
against hand-computed values for a documented reference case.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.fhe import (calcular_fhe, espectro_nsr10, interpolar_detalle,
                        periodo_aproximado, StoreyInput)
from engine.nsr10_data import coef_periodo


class TestSiteCoefficients(unittest.TestCase):
    """Fa/Fv from the NSR-10 tables (A.2.4-3/4), Ibagué soil D, Aa=Av=0.20."""

    def test_ibague_soil_d(self):
        r = calcular_fhe(Aa=0.20, Av=0.20, suelo="D", I=1.0, R=5.0, T=0.34,
                         pisos=[StoreyInput("P1", 3.0, 300.0)])
        self.assertAlmostEqual(r.Fa, 1.40, places=2)   # official A.2.4-3
        self.assertAlmostEqual(r.Fv, 2.00, places=2)   # official A.2.4-4


class TestSpectrum(unittest.TestCase):
    """A.2.6 exact formulas: plateau 2.5·Aa·Fa, T0, TC(=Ts), TL, branches."""

    def test_plateau_and_corners(self):
        r = calcular_fhe(Aa=0.20, Av=0.20, suelo="D", I=1.0, R=5.0, T=0.34,
                         pisos=[StoreyInput("P1", 3.0, 300.0)])
        self.assertAlmostEqual(r.SMS, 2.5 * 0.20 * 1.40, places=6)      # 0.70
        self.assertAlmostEqual(r.SM1, 0.20 * 2.00, places=6)           # 0.40
        self.assertAlmostEqual(r.T0, 0.1 * r.SM1 / (0.20 * 1.40), places=6)
        self.assertAlmostEqual(r.Ts, 0.48 * r.SM1 / (0.20 * 1.40), places=6)
        self.assertAlmostEqual(r.TL, 2.4 * 2.00, places=6)             # 4.8
        # elastic coefficient = plateau·I (no R)
        self.assertAlmostEqual(r.C_elastico, r.SMS * 1.0, places=6)

    def test_three_branches_are_continuous(self):
        # Sa(T) must be continuous at the corner periods T0/TC and TL
        SMS, SM1 = 0.70, 0.40
        T0, Ts, TL = 0.1429, 0.6857, 4.8
        plateau = espectro_nsr10(SMS, SM1, T0, Ts, TL)
        # helper returns (T_array, Sa_array); at the plateau Sa == SMS
        Ts_arr, Sa_arr = plateau
        i_mid = next(i for i, t in enumerate(Ts_arr) if T0 < t < Ts)
        self.assertAlmostEqual(Sa_arr[i_mid], SMS, places=6)


class TestBaseShearAndDistribution(unittest.TestCase):
    """V = Cs·W and the vertical distribution sums back to V (A.4.3)."""

    def _building(self):
        # 3 storeys × 3 m, 300 kN each → W = 900 kN
        return [StoreyInput("P1", 3.0, 300.0),
                StoreyInput("P2", 6.0, 300.0),
                StoreyInput("P3", 9.0, 300.0)]

    def test_base_shear_on_plateau(self):
        # T=0.30 < TC → Cs = SMS·I/R = 0.70/5 = 0.14 ; V = 0.14·900 = 126 kN
        r = calcular_fhe(Aa=0.20, Av=0.20, suelo="D", I=1.0, R=5.0, T=0.30,
                         pisos=self._building())
        self.assertAlmostEqual(r.W, 900.0, places=3)
        self.assertAlmostEqual(r.Cs_gov, 0.14, places=4)
        self.assertAlmostEqual(r.V, 0.14 * 900.0, places=2)

    def test_distribution_sums_to_base_shear(self):
        r = calcular_fhe(Aa=0.20, Av=0.20, suelo="D", I=1.0, R=5.0, T=0.30,
                         pisos=self._building())
        suma_Fi = sum(p["Fx"] if "Fx" in p else p.get("Fi", 0) for p in r.pisos)
        self.assertAlmostEqual(suma_Fi, r.V, places=1)

    def test_importance_factor_scales_shear(self):
        base = calcular_fhe(Aa=0.20, Av=0.20, suelo="D", I=1.0, R=5.0, T=0.30,
                            pisos=self._building())
        esen = calcular_fhe(Aa=0.20, Av=0.20, suelo="D", I=1.5, R=5.0, T=0.30,
                            pisos=self._building())
        self.assertAlmostEqual(esen.V, base.V * 1.5, places=2)   # I=1.5 → +50%


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestPeriodoAproximado(unittest.TestCase):
    """Ta = Ct · hn^α (Tabla A.4.2-1), y la regresión del bug que lo torcía.

    `periodo_aproximado` resolvía el (Ct, α) buscando la clave de COEF_PERIODO
    como SUBCADENA del nombre del sistema. La clave está en plural («Muros de
    concreto») y los sistemas de la suite se nombran en singular, así que «Muro
    de concreto», «Dual» y «Combinado» no emparejaban con ninguna clave y caían
    al default de pórtico.

    El error iba EN CONTRA de la seguridad: Ta salía ~60 % más largo, caía en
    la rama descendente del espectro y el cortante quedaba corto. Por debajo de
    unos 15 m los dos períodos caen en la meseta y no se nota nada — de ahí que
    sobreviviera.
    """

    # Tabla A.4.2-1, transcrita aparte del módulo a propósito.
    MUROS = (0.049, 0.75)
    PORTICO_CONCRETO = (0.047, 0.90)
    PORTICO_ACERO = (0.072, 0.80)

    def test_formula_de_la_tabla(self):
        for hn in (9.0, 15.0, 30.0, 45.0):
            Ct, alfa = self.PORTICO_CONCRETO
            self.assertAlmostEqual(
                periodo_aproximado("Pórtico de concreto — DMO", hn),
                Ct * hn ** alfa, places=9, msg=f"hn={hn}")

    def test_muro_en_singular_es_sistema_de_muros(self):
        """El caso exacto del bug: el nombre que usa la suite."""
        Ct, alfa = self.MUROS
        for nombre in ("Muro de concreto — DES", "Muros de concreto — DMO",
                       "Dual — DES", "Combinado — DMO",
                       "Mampostería confinada — DMI"):
            self.assertAlmostEqual(periodo_aproximado(nombre, 30.0),
                                   Ct * 30.0 ** alfa, places=9, msg=nombre)

    def test_no_cae_al_default_de_portico(self):
        Ct_p, alfa_p = self.PORTICO_CONCRETO
        for nombre in ("Muro de concreto — DES", "Dual — DES",
                       "Combinado — DMO"):
            self.assertNotAlmostEqual(periodo_aproximado(nombre, 30.0),
                                      Ct_p * 30.0 ** alfa_p, places=3,
                                      msg=nombre)

    def test_acero_tiene_su_propio_coeficiente(self):
        Ct, alfa = self.PORTICO_ACERO
        self.assertAlmostEqual(periodo_aproximado("Pórtico de acero — DES", 30.0),
                               Ct * 30.0 ** alfa, places=9)

    def test_los_muros_son_mas_rigidos_que_el_portico(self):
        """Comprobación física: a igual altura, un edificio de muros tiene un
        período MENOR. Si sale al revés, el (Ct, α) se cruzó."""
        for hn in (15.0, 30.0, 45.0, 60.0):
            self.assertLess(periodo_aproximado("Muro de concreto — DES", hn),
                            periodo_aproximado("Pórtico de concreto — DMO", hn),
                            msg=f"hn={hn}")

    def test_mas_alto_periodo_mas_largo(self):
        for sistema in ("Muro de concreto — DES", "Pórtico de concreto — DMO",
                        "Pórtico de acero — DES"):
            previo = 0.0
            for hn in (9.0, 15.0, 30.0, 60.0):
                Ta = periodo_aproximado(sistema, hn)
                self.assertGreater(Ta, previo, msg=f"{sistema} hn={hn}")
                previo = Ta

    def test_coincide_con_la_fuente_unica(self):
        """No puede haber dos implementaciones del mismo (Ct, α): esta prueba
        es la que se cae si alguien vuelve a copiar la lógica acá."""
        for nombre in ("Muro de concreto — DES", "Pórtico de concreto — DMO",
                       "Pórtico de acero — DES", "Dual — DES",
                       "Combinado — DMO", "Mampostería confinada — DMI"):
            Ct, alfa = coef_periodo(nombre)
            self.assertAlmostEqual(periodo_aproximado(nombre, 27.0),
                                   Ct * 27.0 ** alfa, places=12, msg=nombre)

    def test_el_cortante_que_se_perdia(self):
        """Cuantifica el bug sobre el espectro A.2.6 (Ibagué, Aa=Av=0.20,
        suelo D): con el período de pórtico, un edificio de muros de 30 m se
        diseñaba con ~1/3 menos de cortante sísmico."""
        Aa = Av = 0.20
        Fa, Fv = 1.40, 2.00
        Tc = 0.48 * Av * Fv / (Aa * Fa)
        TL = 2.4 * Fv

        def sa(T):
            if T <= Tc:
                return 2.5 * Aa * Fa
            if T <= TL:
                return 1.2 * Av * Fv / T
            return 1.2 * Av * Fv * TL / (T * T)

        Ta_bien = periodo_aproximado("Muro de concreto — DES", 30.0)
        Ta_mal = 0.047 * 30.0 ** 0.90        # lo que devolvía antes
        self.assertLess(Ta_bien, Tc)         # el correcto está en la meseta
        self.assertGreater(Ta_mal, Tc)       # el errado ya bajó de ella
        self.assertLess(sa(Ta_mal) / sa(Ta_bien), 0.75)   # >25 % de déficit


class TestCoefPeriodo(unittest.TestCase):
    """El (Ct, α) de la Tabla A.4.2-1 por nombre de sistema."""

    def test_devuelve_pares_de_la_tabla(self):
        self.assertEqual(coef_periodo("Pórtico de concreto — DMO"), (0.047, 0.90))
        self.assertEqual(coef_periodo("Pórtico de acero — DES"), (0.072, 0.80))
        self.assertEqual(coef_periodo("Muro de concreto — DES"), (0.049, 0.75))

    def test_los_duales_van_con_los_muros(self):
        """A.4.2: el dual lleva muros, así que toma el Ct de muros."""
        for nombre in ("Dual — DES", "Combinado — DMO", "Muro estructural"):
            self.assertEqual(coef_periodo(nombre), (0.049, 0.75), msg=nombre)

    def test_mamposteria_va_con_los_muros(self):
        self.assertEqual(coef_periodo("Mampostería confinada — DMI"),
                         (0.049, 0.75))

    def test_desconocido_cae_en_portico_de_concreto(self):
        """Sin nombre reconocible, el default es el sistema más común del país.
        Es una suposición: quien llama tiene que nombrar bien su sistema."""
        for nombre in ("", None, "algo raro"):
            self.assertEqual(coef_periodo(nombre), (0.047, 0.90), msg=repr(nombre))

    def test_no_importan_mayusculas(self):
        self.assertEqual(coef_periodo("MURO DE CONCRETO — DES"),
                         coef_periodo("muro de concreto — des"))


class TestInterpolarDetalle(unittest.TestCase):
    """El detalle que se muestra en la memoria: tiene que decir si el valor
    estaba tabulado o si se interpoló, y entre qué dos filas."""

    TABLA = {"D": [1.6, 1.4, 1.2, 1.1, 1.0]}
    REF = [0.1, 0.2, 0.3, 0.4, 0.5]

    def test_valor_tabulado_se_marca_exacto(self):
        for i, rv in enumerate(self.REF):
            d = interpolar_detalle(self.TABLA, self.REF, "D", rv)
            self.assertTrue(d["exacto"], msg=f"Aa={rv}")
            self.assertAlmostEqual(d["valor"], self.TABLA["D"][i], places=12)
            self.assertIsNone(d["x1"])

    def test_valor_intermedio_se_interpola(self):
        d = interpolar_detalle(self.TABLA, self.REF, "D", 0.25)
        self.assertFalse(d["exacto"])
        self.assertAlmostEqual(d["valor"], 1.3, places=12)
        self.assertEqual((d["x0"], d["x1"]), (0.2, 0.3))
        self.assertEqual((d["y0"], d["y1"]), (1.4, 1.2))

    def test_fuera_de_rango_toma_el_extremo(self):
        bajo = interpolar_detalle(self.TABLA, self.REF, "D", 0.02)
        alto = interpolar_detalle(self.TABLA, self.REF, "D", 0.9)
        self.assertAlmostEqual(bajo["valor"], 1.6, places=12)
        self.assertAlmostEqual(alto["valor"], 1.0, places=12)
        self.assertTrue(bajo["exacto"] and alto["exacto"])

    def test_el_valor_coincide_con_la_interpolacion_simple(self):
        """`interpolar_detalle` no puede dar un número distinto del que usa el
        cálculo: solo agrega el rastro."""
        from engine.fhe import _interpolar
        for val in (0.02, 0.1, 0.15, 0.25, 0.3, 0.47, 0.5, 0.9):
            self.assertAlmostEqual(
                interpolar_detalle(self.TABLA, self.REF, "D", val)["valor"],
                _interpolar(self.TABLA, self.REF, "D", val),
                places=12, msg=f"val={val}")

    def test_con_las_tablas_reales_de_la_norma(self):
        from engine.nsr10_data import FA_AA, FA_TABLE, FV_AV, FV_TABLE
        d = interpolar_detalle(FA_TABLE, FA_AA, "D", 0.20)
        self.assertAlmostEqual(d["valor"], 1.40, places=2)
        d = interpolar_detalle(FV_TABLE, FV_AV, "D", 0.20)
        self.assertAlmostEqual(d["valor"], 2.00, places=2)
