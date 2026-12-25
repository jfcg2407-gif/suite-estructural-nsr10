"""Tests for the NSR-10 seismic spectrum and Equivalent Lateral Force (fhe.py).

Verifies the exact Title A formulas (A.2.6) and the base-shear distribution
against hand-computed values for a documented reference case.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.fhe import (amplificacion_torsion, calcular_fhe, espectro_nsr10, fhe_permitida,
                        interpolar_detalle, periodo_aproximado, StoreyInput)
from engine.nsr10_data import coef_periodo, cu_periodo, fila_periodo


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


class TestTorsionAccidental(unittest.TestCase):
    """A.3.6.7.1: la masa de cada piso, corrida el 5 % de la medida perpendicular al sismo."""

    DATOS = dict(Aa=0.20, Av=0.20, suelo="D", I=1.0, R=5.0, T=0.30)

    def test_a_mano(self):
        """Dos pisos de 300 kN a 3 y 6 m: V = 0.14·600 = 84 kN, 28 abajo y 56 arriba. Planta de
        20 (X) × 12 m (Y), y arriba de 10 × 12: con el sismo en X el brazo es 0.05·12."""
        r = calcular_fhe(**self.DATOS, pisos=[StoreyInput("P1", 3.0, 300.0, 20.0, 12.0),
                                              StoreyInput("P2", 6.0, 300.0, Lx=10.0, Ly=12.0)])
        self.assertEqual([round(p["Fx"], 9) for p in r.pisos], [28.0, 56.0])
        for p, en_x, en_y in zip(r.pisos, (16.8, 33.6), (28.0, 28.0)):
            self.assertAlmostEqual(p["Mt_x"], en_x, places=9)
            self.assertAlmostEqual(p["Mt_y"], en_y, places=9)

    def test_sin_medidas_no_se_inventa(self):
        r = calcular_fhe(**self.DATOS, pisos=[StoreyInput("P1", 3.0, 300.0),
                                              StoreyInput("P2", 6.0, 300.0, Lx=10.0)])
        self.assertEqual([p["Mt_x"] for p in r.pisos], [None, None])
        self.assertIsNone(r.pisos[0]["Mt_y"])
        self.assertAlmostEqual(r.pisos[1]["Mt_y"], 28.0, places=9)

    def test_una_medida_imposible_se_rechaza(self):
        for medida in (0.0, -5.0, float("nan")):
            with self.assertRaisesRegex(ValueError, "planta de P1"):
                calcular_fhe(**self.DATOS, pisos=[StoreyInput("P1", 3.0, 300.0, 20.0, medida)])

    def test_amplificacion(self):
        """A.3.6-2: (δmáx/(1.2·δprom))², hasta 3; la norma habla de aumentar, así que no baja
        de 1."""
        for maximo, promedio, Ax in ((15.0, 10.0, 1.5625), (12.0, 10.0, 1.0), (10.5, 10.0, 1.0),
                                     (20.0, 10.0, 2.7777778), (30.0, 10.0, 3.0)):
            self.assertAlmostEqual(amplificacion_torsion(maximo, promedio), Ax, places=6)
        for maximo, promedio in ((10.0, 0.0), (9.0, 10.0), (-1.0, 1.0)):
            with self.assertRaises(ValueError, msg=(maximo, promedio)):
                amplificacion_torsion(maximo, promedio)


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


def torre(n, peso=1000.0, hp=3.0):
    """`n` pisos iguales de `hp` metros y `peso` kN."""
    return [StoreyInput(f"P{i}", hp * i, peso) for i in range(1, n + 1)]


class TestTopeDelPeriodo(unittest.TestCase):
    """El período calculado no puede pasar de Cu·Ta (A.4.2.1, con el tercer
    párrafo que puso el Decreto 092 de 2011). Un modelo muy flexible da un T
    largo, y sin el tope ese T baja el cortante de base por la rama 1/T."""

    MURO = "Muro de concreto — DES (R₀=5)"

    def corre(self, T, **kw):
        datos = dict(Aa=0.20, Av=0.20, suelo="D", I=1.0, R=5.0, T=T, pisos=torre(10))
        return calcular_fhe(**{**datos, **kw})

    def test_diez_pisos_de_muros(self):
        # Ta = 0.049·30^0.75 = 0.6281 · Cu = 1.75 − 1.2·0.2·2.0 = 1.27 · tope 0.7977 s
        # Sa = 1.2·0.2·2.0/0.7977 = 0.6017 · V = 0.6017/5·10000 = 1203.5 kN
        r = self.corre(1.5, sistema=self.MURO)
        self.assertAlmostEqual(r.Ta, 0.6281, places=4)
        self.assertAlmostEqual(r.Cu, 1.27, places=9)
        self.assertAlmostEqual(r.T_max, 0.7977, places=4)
        self.assertAlmostEqual(r.T, r.T_max, places=12)
        self.assertEqual(r.T_dado, 1.5)
        self.assertAlmostEqual(r.V, 1203.5, delta=0.1)
        # sin el tope daban 640 kN: poco más de la mitad
        self.assertAlmostEqual(self.corre(1.5).V, 640.0, delta=0.1)

    def test_avisa_que_lo_recorto(self):
        avisos = " ".join(self.corre(1.5, sistema=self.MURO).avisos)
        self.assertIn("A.4.2.1", avisos)
        self.assertIn("1.500", avisos)
        self.assertIn("0.798", avisos)

    def test_un_periodo_por_debajo_del_tope_no_cambia(self):
        for T in (0.30, 0.62, 0.75, 0.7977):
            r = self.corre(T, sistema=self.MURO)
            self.assertEqual(r.T, T)
            self.assertEqual(r.V, self.corre(T).V)
            self.assertEqual(r.avisos, [])

    def test_el_exponente_k_sale_del_periodo_recortado(self):
        r = self.corre(1.5, sistema=self.MURO)
        self.assertAlmostEqual(r.k, 0.75 + 0.5 * r.T_max, places=9)

    def test_k_va_de_1_a_2(self):
        # A.4.3.2: 1.0 hasta 0.5 s, 0.75 + 0.5·T hasta 2.5 s y 2.0 de ahí en adelante
        for T, k in ((0.2, 1.0), (0.5, 1.0), (1.0, 1.25), (2.5, 2.0), (4.0, 2.0)):
            self.assertAlmostEqual(self.corre(T).k, k, places=9, msg=f"T={T}")

    def test_cu_no_baja_de_1_2(self):
        self.assertAlmostEqual(cu_periodo(0.20, 2.0), 1.27, places=9)
        self.assertAlmostEqual(cu_periodo(0.05, 0.8), 1.702, places=9)
        self.assertEqual(cu_periodo(0.40, 2.4), 1.2)      # la fórmula daría 0.598
        r = calcular_fhe(0.40, 0.40, "E", 1.0, 5.0, 3.0, torre(10), sistema=self.MURO)
        self.assertAlmostEqual(r.T, 1.2 * 0.6281, places=4)

    def test_la_altura_es_la_del_piso_mas_alto(self):
        alreves = self.corre(1.5, pisos=torre(10)[::-1], sistema=self.MURO)
        self.assertAlmostEqual(alreves.Ta, 0.6281, places=4)

    def test_sin_sistema_dice_que_no_lo_reviso(self):
        avisos = self.corre(1.5).avisos
        self.assertEqual(len(avisos), 1)
        self.assertIn("no se revisó", avisos[0])
        self.assertIn("A.4.2.1", avisos[0])

    def test_sistema_que_no_conoce_tampoco_calla(self):
        for nombre in ("Otro (ingresar manual)", "", "algo raro"):
            r = self.corre(1.5, sistema=nombre)
            self.assertEqual(r.T, 1.5, msg=nombre)
            self.assertIsNone(r.T_max, msg=nombre)
            self.assertIn("no se revisó", r.avisos[0], msg=nombre)

    def test_en_la_meseta_no_hace_falta_avisar(self):
        """Con T ≤ TC el espectro ya está en su valor máximo: recortar T no
        cambiaría el cortante."""
        self.assertEqual(self.corre(0.68).avisos, [])     # TC = 0.6857 s
        self.assertEqual(len(self.corre(0.69).avisos), 1)

    def test_nunca_por_debajo_de_la_norma(self):
        """Barrido contra la regla escrita aparte."""
        filas = {"Pórtico de concreto — DMO (R₀=5)": (0.047, 0.90), self.MURO: (0.049, 0.75),
                 "Pórtico de acero — DES (R₀=7)": (0.072, 0.80)}
        for sistema, (Ct, alfa) in filas.items():
            for A, suelo, Fa, Fv in ((0.1, "C", 1.2, 1.7), (0.2, "D", 1.4, 2.0), (0.3, "E", 1.2, 2.8)):
                for n in (2, 6, 12, 20):
                    for veces in (0.8, 1.3, 2.0, 4.0):
                        Ta = Ct * (3.0 * n) ** alfa
                        T = min(veces * Ta, max(1.75 - 1.2 * A * Fv, 1.2) * Ta)
                        Sa = min(2.5 * A * Fa, 1.2 * A * Fv / T, 1.2 * A * Fv * 2.4 * Fv / T ** 2)
                        r = calcular_fhe(A, A, suelo, 1.0, 5.0, veces * Ta, torre(n), sistema=sistema)
                        self.assertAlmostEqual(r.V, Sa / 5.0 * 1000.0 * n, places=6,
                                               msg=f"{sistema} {suelo} {n} pisos ×{veces}")


class TestOrdenDeLosPisos(unittest.TestCase):
    """El cortante de un piso es la suma de las fuerzas de ese nivel para
    arriba, venga la lista en el orden que venga (A.4.3.2)."""

    def corre(self, pisos):
        return calcular_fhe(0.20, 0.20, "D", 1.0, 5.0, 0.30, pisos)

    def test_de_arriba_a_abajo_da_lo_mismo(self):
        # T = 0.30 → k = 1 · V = 0.14·900 = 126 · F = 126·h/18 → 21, 42 y 63 kN
        for pisos in (torre(3, 300.0), torre(3, 300.0)[::-1]):
            Vi = {p["piso"]: p["Vi"] for p in self.corre(pisos).pisos}
            self.assertAlmostEqual(Vi["P1"], 126.0, places=6)
            self.assertAlmostEqual(Vi["P2"], 105.0, places=6)
            self.assertAlmostEqual(Vi["P3"], 63.0, places=6)

    def test_devuelve_los_pisos_en_el_orden_que_se_dieron(self):
        nombres = [p["piso"] for p in self.corre(torre(3)[::-1]).pisos]
        self.assertEqual(nombres, ["P3", "P2", "P1"])

    def test_dos_cuerpos_en_el_mismo_nivel_comparten_el_cortante(self):
        pisos = [StoreyInput("1", 3.0, 300.0), StoreyInput("2A", 6.0, 200.0),
                 StoreyInput("2B", 6.0, 100.0)]
        r = self.corre(pisos)
        Vi = {p["piso"]: p["Vi"] for p in r.pisos}
        self.assertAlmostEqual(Vi["1"], r.V, places=6)
        self.assertAlmostEqual(Vi["2A"], r.V * 2.0 / 3.0, places=6)
        self.assertAlmostEqual(Vi["2B"], Vi["2A"], places=9)


class TestCoeficienteElastico(unittest.TestCase):
    """C elástico = Sa·I en el período del edificio. Antes era siempre la
    meseta, así que con T > TC el modelo de ETABS (que recibe C y divide por R
    en las combinaciones) no coincidía con el V = Cs·W de la memoria."""

    def test_coincide_con_el_cortante_de_base(self):
        for T in (0.30, 0.6857, 0.90, 2.0, 6.0):
            r = calcular_fhe(0.20, 0.20, "D", 1.25, 5.0, T, torre(10))
            self.assertAlmostEqual(r.C_elastico * r.W / r.R, r.V, places=6, msg=f"T={T}")

    def test_en_la_rama_que_baja(self):
        r = calcular_fhe(0.20, 0.20, "D", 1.0, 5.0, 1.2, torre(10))
        self.assertAlmostEqual(r.C_elastico, 1.2 * 0.40 / 1.2, places=9)     # la meseta es 0.70


class TestDatosQueNoSirven(unittest.TestCase):
    """Un dato imposible daba un error sin explicación, o peor: V = 0."""

    BASE = dict(Aa=0.20, Av=0.20, suelo="D", I=1.0, R=5.0, T=0.5)

    def test_dice_que_falta(self):
        for cambio, palabra in (
                ({"Aa": 0.0}, "Aa"), ({"Av": 0.0}, "Av"), ({"Aa": None}, "Aa"),
                ({"R": 0.0}, "R "), ({"R": -5.0}, "R "), ({"I": 0.0}, "I "), ({"I": 0.9}, "I "),
                ({"T": 0.0}, "T "), ({"T": -1.0}, "T "), ({"T": float("nan")}, "T "),
                ({"suelo": "Z"}, "Z"), ({"Fa_manual": 0.0}, "Fa"), ({"Fv_manual": -1.0}, "Fv"),
                ({"TL": 0.0}, "TL"), ({"TL": 0.5}, "TC = 0.686"),
                ({"pisos": []}, "piso"),
                ({"pisos": [StoreyInput("P1", 3.0, 0.0)]}, "peso"),
                ({"pisos": [StoreyInput("P1", 3.0, 100.0), StoreyInput("P2", 6.0, -5.0)]}, "P2"),
                ({"pisos": [StoreyInput("P1", 3.0, float("nan"))]}, "P1"),
                ({"pisos": [StoreyInput("Sótano", -3.0, 100.0), StoreyInput("P1", 3.0, 100.0)]}, "Sótano"),
                ({"pisos": [StoreyInput("Base", 0.0, 100.0)]}, "altura")):
            with self.assertRaises(ValueError, msg=str(cambio)) as e:
                calcular_fhe(**{**self.BASE, "pisos": torre(3), **cambio})
            self.assertIn(palabra, str(e.exception), msg=str(cambio))

    def test_un_nivel_base_sin_peso_no_estorba(self):
        con = calcular_fhe(**self.BASE, pisos=[StoreyInput("Base", 0.0, 0.0)] + torre(3))
        self.assertAlmostEqual(con.V, calcular_fhe(**self.BASE, pisos=torre(3)).V, places=9)

    def test_fa_y_fv_del_geotecnista_se_respetan(self):
        r = calcular_fhe(**self.BASE, pisos=torre(3), Fa_manual=1.1, Fv_manual=1.5)
        self.assertEqual((r.Fa, r.Fv), (1.1, 1.5))

    def test_suelo_f_solo_con_fa_y_fv(self):
        """A.2.10.1.4 (Decreto 092): en los casos exceptuados del estudio de
        sitio, el geotecnista da Fa y Fv para el perfil F."""
        datos = {**self.BASE, "suelo": "F", "pisos": torre(3)}
        for falta in ({}, {"Fa_manual": 1.6}, {"Fv_manual": 2.9}):
            with self.assertRaises(ValueError) as e:
                calcular_fhe(**datos, **falta)
            self.assertIn("A.2.10", str(e.exception))
        r = calcular_fhe(**datos, Fa_manual=1.6, Fv_manual=2.9)
        self.assertAlmostEqual(r.V, 2.5 * 0.20 * 1.6 / 5.0 * 3000.0, places=6)


class TestEspectroSuelto(unittest.TestCase):
    """`espectro_nsr10` da la curva; tiene que ser la misma de `calcular_fhe`."""

    def test_las_cuatro_ramas(self):
        # Suelo B con Aa = Av = 0.10: T0 = 0.1 s, TC = 0.48 s y TL = 2.4 s
        r = calcular_fhe(0.10, 0.10, "B", 1.0, 5.0, 4.0, torre(4))
        self.assertAlmostEqual(r.C_elastico, 1.2 * 0.10 * 2.4 / 16.0, places=12)   # A.2.6-5
        T, Sa = espectro_nsr10(r.SMS, r.SM1, r.T0, r.Ts, 6.0, n_pts=401)
        curva = {round(float(t), 2): float(a) for t, a in zip(T, Sa)}
        for t, a in ((0.0, 0.10), (0.05, 0.175), (0.10, 0.25), (0.48, 0.25), (1.0, 0.12), (4.0, 0.03)):
            self.assertAlmostEqual(curva[t], a, places=9, msg=f"T={t}")

    def test_lleva_el_coeficiente_de_importancia(self):
        r = calcular_fhe(0.20, 0.20, "D", 1.5, 5.0, 1.0, torre(4))
        T, Sa = espectro_nsr10(r.SMS, r.SM1, r.T0, r.Ts, r.TL, I=r.I)
        _, uno = espectro_nsr10(r.SMS, r.SM1, r.T0, r.Ts, r.TL)
        for t, a, b in zip(T, Sa, uno):
            self.assertAlmostEqual(a, 1.5 * b, places=9)
            if t >= r.T0:
                igual = calcular_fhe(0.20, 0.20, "D", 1.5, 5.0, t, torre(4)).C_elastico
                self.assertAlmostEqual(a, igual, places=9, msg=f"T={t}")

    def test_sin_tl_nunca_queda_por_debajo(self):
        """Sin TL suponía 2.4 s «del lado seguro», y es al revés: en suelo C, D o
        E, donde TL es mayor, la curva terminaba entre 17 y 25 % por debajo."""
        for suelo in "ABCDE":
            r = calcular_fhe(0.20, 0.20, suelo, 1.0, 5.0, 1.0, torre(4))
            T, sin = espectro_nsr10(r.SMS, r.SM1, r.T0, r.Ts)
            self.assertAlmostEqual(T[-1], 4.0, places=9)
            for t, a in zip(T, sin):
                if t > r.Ts:
                    ley = calcular_fhe(0.20, 0.20, suelo, 1.0, 5.0, t, torre(4)).C_elastico
                    self.assertGreaterEqual(a, ley - 1e-9, msg=f"suelo {suelo} T={t:.2f}")


class TestMetodoPermitido(unittest.TestCase):
    """Cuándo se puede usar la fuerza horizontal equivalente (A.3.4.2.1)."""

    def caso(self, **kw):
        datos = dict(Aa=0.25, Av=0.25, I=1.0, suelo="C", T=0.8, TC=0.5, niveles=10,
                     altura=30.0, irregular=False)
        return fhe_permitida(**{**datos, **kw})

    def test_a_amenaza_baja_siempre(self):
        r = self.caso(Aa=0.10, Av=0.05, I=1.5, niveles=30, altura=90.0, irregular=True)
        self.assertEqual((r["permitida"], r["literal"]), (True, "a"))

    def test_b_intermedia_solo_grupo_de_uso_i(self):
        alto = dict(Aa=0.15, Av=0.20, niveles=25, altura=75.0, irregular=True)
        r = self.caso(**alto)
        self.assertEqual((r["permitida"], r["literal"]), (True, "b"))
        self.assertFalse(self.caso(**alto, I=1.1)["permitida"])

    def test_c_regular_hasta_20_niveles_y_60_m(self):
        self.assertEqual(self.caso(niveles=20, altura=60.0)["literal"], "c")
        self.assertFalse(self.caso(niveles=21, altura=60.0)["permitida"])
        self.assertFalse(self.caso(niveles=20, altura=60.1)["permitida"])

    def test_c_no_vale_en_suelo_blando_con_periodo_largo(self):
        for suelo in "DEF":
            self.assertTrue(self.caso(suelo=suelo, T=1.0)["permitida"])
            r = self.caso(suelo=suelo, T=1.01)
            self.assertFalse(r["permitida"])
            self.assertIn("suelo " + suelo, r["motivo"])
        self.assertTrue(self.caso(suelo="C", T=3.0)["permitida"])

    def test_d_irregular_hasta_6_niveles_y_18_m(self):
        irregular = dict(irregular=True, suelo="D", T=1.5)
        self.assertEqual(self.caso(niveles=6, altura=18.0, **irregular)["literal"], "d")
        self.assertFalse(self.caso(niveles=7, altura=18.0, **irregular)["permitida"])
        self.assertFalse(self.caso(niveles=6, altura=18.1, **irregular)["permitida"])

    def test_el_redondeo_de_la_suma_no_lo_tumba(self):
        self.assertTrue(self.caso(irregular=True, niveles=6, altura=18.0 + 1e-9)["permitida"])

    def test_los_niveles_se_cuentan_por_altura(self):
        """Dos cuerpos en el mismo nivel no son dos pisos."""
        dos = [StoreyInput(p.nombre + c, p.altura_acum, p.peso) for p in torre(20) for c in "AB"]
        datos = dict(Aa=0.25, Av=0.25, suelo="C", I=1.0, R=7.0, T=1.0,
                     sistema="Pórtico de concreto — DES (R₀=7)")
        self.assertEqual(calcular_fhe(**datos, pisos=dos).avisos, [])
        base = [StoreyInput("Base", 0.0, 0.0)]
        self.assertEqual(calcular_fhe(**datos, pisos=base + torre(20)).avisos, [])
        self.assertEqual(len(calcular_fhe(**datos, pisos=torre(21, hp=2.8)).avisos), 1)

    def test_calcular_fhe_avisa_cuando_ni_regular_se_puede(self):
        r = calcular_fhe(0.25, 0.25, "C", 1.0, 7.0, 1.5, torre(21),
                         sistema="Pórtico de concreto — DES (R₀=7)")
        self.assertEqual(len(r.avisos), 1)
        self.assertIn("A.3.4.2.1", r.avisos[0])
        # el período que cuenta es el del edificio, no el recortado
        r = calcular_fhe(0.25, 0.25, "D", 1.0, 5.0, 2.0, torre(10),
                         sistema="Muro de concreto — DES (R₀=5)")
        self.assertIn("A.3.4.2.1", " ".join(r.avisos))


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

    def test_fila_periodo_dice_cuando_no_sabe(self):
        for nombre in ("", None, "Otro (ingresar manual)"):
            self.assertIsNone(fila_periodo(nombre), msg=repr(nombre))
        for nombre in ("Muro de concreto — DES", "Pórtico de acero — DMO", "Pórtico losa-columna"):
            self.assertEqual(fila_periodo(nombre), coef_periodo(nombre), msg=nombre)

    def test_no_importan_mayusculas(self):
        self.assertEqual(coef_periodo("MURO DE CONCRETO — DES"),
                         coef_periodo("muro de concreto — des"))
        self.assertEqual(coef_periodo("portico de acero — DES"), (0.072, 0.80))

    def test_muros_con_portico_de_acero_van_con_los_muros(self):
        """Los muros mandan la rigidez. Al leer primero «pórtico de acero», el
        período salía 74 % más largo en un edificio de 30 m."""
        for nombre in ("Dual muros de concreto y pórtico de acero — DES",
                       "Combinado con pórtico de acero — DMO",
                       "Pórtico de acero con muros de concreto"):
            self.assertEqual(coef_periodo(nombre), (0.049, 0.75), msg=nombre)

    def test_porticos_de_acero_con_diagonales(self):
        self.assertEqual(coef_periodo("Pórtico de acero con diagonales excéntricas — DES"),
                         (0.073, 0.75))
        self.assertEqual(coef_periodo("Pórtico arriostrado de acero, diagonales excentricas"),
                         (0.073, 0.75))
        # Las concéntricas no tienen fila propia: la de menor período es la segura.
        for nombre in ("Pórtico de acero con diagonales concéntricas — DES",
                       "Pórtico de acero arriostrado", "Pórtico de concreto con diagonales — DMO",
                       "Pórtico de concreto con diagonales excéntricas"):
            self.assertEqual(coef_periodo(nombre), (0.049, 0.75), msg=nombre)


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
