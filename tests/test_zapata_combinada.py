"""
Pruebas de engine/zapata_combinada.py. Las cifras salen de cuentas aparte, escritas acá: a mano, o
sumando la presión del suelo a pedacitos. Ninguna usa las fórmulas del motor para comprobarlo.

Caso a mano: dos columnas de 0.30 con 50 Tn de muerta cada una, a 4 m. Pu = 1.4·50 = 70 Tn por
columna y el suelo empuja parejo, w = 140/S. En el centro, M = w·(S/2)²/2 − 70·2 = 17.5·S − 140,
negativo: tracción arriba.
"""
import itertools
import math
import random
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import flexion, zapatas
from engine import zapata_combinada as zc
from engine.zapata_combinada import zapata_combinada

SUELO = dict(sigma_t=2.5, hf=1.5, gamma_m=1.8)                       # σn = 21.9 Tn/m²
SIMPLE = dict(PD1=50.0, PL1=0.0, PD2=50.0, PL2=0.0, L=4.0, t1=0.30, t2=0.30, **SUELO)
JORGE = dict(PD1=70, PL1=26, PD2=120, PL2=45, L=6.2, t1=0.5, t2=0.5, sigma_t=3.5, hf=1.5, gamma_m=2.0)


def _al_azar(rnd, **fijos):
    return {**dict(PD1=rnd.uniform(25, 150), PL1=rnd.uniform(0, 60), PD2=rnd.uniform(25, 150),
                   PL2=rnd.uniform(0, 60), L=rnd.uniform(1.8, 6.5), t1=rnd.uniform(0.3, 0.6),
                   t2=rnd.uniform(0.3, 0.6), sigma_t=rnd.uniform(1.5, 4), hf=1.5, gamma_m=1.8,
                   lindero=rnd.random() < 0.4, M1=rnd.choice((0, rnd.uniform(-8, 8))),
                   M2=rnd.choice((0, rnd.uniform(-8, 8)))), **fijos}


def _cargas(k):
    """(servicio, mayoradas) como (P1, P2, m1, m2), con la viva en cada posición."""
    signos = [(s * k.get("M1", 0), z * k.get("M2", 0)) for s in (1, -1) for z in (1, -1)]
    servicio, ultimas = [], [(1.4 * k["PD1"], 1.4 * k["PD2"], 1.6 * a, 1.6 * b) for a, b in signos]
    for v1, v2 in itertools.product((0, 1), repeat=2):
        for a, b in signos:
            servicio.append((k["PD1"] + v1 * k["PL1"], k["PD2"] + v2 * k["PL2"], a, b))
            ultimas.append((1.2 * k["PD1"] + 1.6 * v1 * k["PL1"], 1.2 * k["PD2"] + 1.6 * v2 * k["PL2"],
                            1.6 * a, 1.6 * b))
    return servicio, ultimas


def _a_pedacitos(caso, x1, x2, S, n=1200):
    """[(x, V, M)] sumando la presión en `n` franjas. La recta de presión sale de P/S y de
    e = ΣM/P: q = P/S·(1 + 12·e·(x − S/2)/S²)."""
    P1, P2, m1, m2 = caso
    P, dx = P1 + P2, S / n
    e = (P1 * x1 + P2 * x2 + m1 + m2) / P - S / 2
    puntos, V, M = [], 0.0, 0.0
    for i in range(n):
        q = P / S * (1 + 12 * e * ((i + 0.5) * dx - S / 2) / S ** 2)
        M += V * dx + q * dx * dx / 2
        V += q * dx
        x = (i + 1) * dx
        for Pi, mi, xi in ((P1, m1, x1), (P2, m2, x2)):
            if x - dx < xi <= x:                        # la columna cae en esta franja
                V, M = V - Pi, M + mi - Pi * (x - xi)
        puntos.append((x, V, M))
    return puntos


class TestAMano(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.r = zapata_combinada(**SIMPLE)

    def test_geometria(self):
        r = self.r
        self.assertTrue(r["cumple_todo"])
        self.assertAlmostEqual(r["x1"], r["S"] / 2 - 2, places=9)
        self.assertGreaterEqual(r["S"], 4 + 0.30 + 2 * 0.225 - 1e-9)       # lo que pide el gancho
        self.assertLessEqual(100 / (r["S"] * r["B"]), 21.9)

    def test_momentos(self):
        S, w = self.r["S"], 140 / self.r["S"]
        self.assertAlmostEqual(self.r["Mu_sup"], 140 - 17.5 * S, delta=0.01)
        x = S / 2 - 2                                                       # al eje de la columna
        self.assertAlmostEqual(self.r["Mu_inf"], max(w * (x - 0.15) ** 2 / 2,
                                                     w * (x + 0.15) ** 2 / 2 - 70 * 0.15), delta=0.01)

    def test_cortante(self):
        """A d de la cara de adentro. d = h − 7.5 − db/2, con la más gruesa de las dos capas."""
        r, num = self.r, []
        for k in ("barras_inf", "barras_sup"):
            num.append(int(re.search(r"#(\d)", r[k]).group(1)))
        d = r["h"] - 0.075 - {4: 0.0127, 5: 0.0159, 6: 0.0191, 7: 0.0222, 8: 0.0254}[max(num)] / 2
        self.assertAlmostEqual(r["Vu"], abs(140 / r["S"] * (r["S"] / 2 - 2 + 0.15 + d) - 70), delta=0.01)
        Vc = 0.17 * math.sqrt(210 / 10.19716) * r["B"] * 1000 * d * 1000 / 9806.65
        self.assertAlmostEqual(r["phiVc"], 0.75 * Vc, delta=0.01)

    def test_la_viga_transversal_lleva_toda_la_carga(self):
        """70 Tn repartidas en B, y no la presión del suelo bajo la franja: 140/(S·B) por su ancho
        daba la quinta parte."""
        B = self.r["B"]
        for c in (self.r["col1"], self.r["col2"]):
            self.assertAlmostEqual(c["Mu"], 70 / B * ((B - 0.30) / 2) ** 2 / 2, delta=0.01)

    def test_con_viva_manda_la_columna_llena(self):
        r = zapata_combinada(**JORGE)
        for c, Pu in ((r["col1"], 1.2 * 70 + 1.6 * 26), (r["col2"], 1.2 * 120 + 1.6 * 45)):
            self.assertAlmostEqual(c["Mu"], Pu / r["B"] * ((r["B"] - 0.5) / 2) ** 2 / 2, delta=0.01)


class TestViga(unittest.TestCase):
    """La solución cerrada contra la presión sumada a pedacitos."""

    def test_cierra_en_cero(self):
        rnd = random.Random(1)
        for _ in range(200):
            S = rnd.uniform(3, 10)
            x1 = rnd.uniform(0.1, S / 3)
            x2 = rnd.uniform(S / 2, S - 0.1)
            caso = rnd.uniform(20, 200), rnd.uniform(20, 200), rnd.uniform(-20, 20), rnd.uniform(-20, 20)
            V, M = zc._corte_y_momento(caso, zc._presion(caso, x1, x2, S), x1, x2, S)
            self.assertAlmostEqual(V, 0, places=8)
            self.assertAlmostEqual(M, 0, places=8)

    def test_cortante_en_las_cuatro_caras(self):
        """10 Tn/m en 10 m, columnas de 0.40 y d = 0.50. En cada renglón manda otra cara."""
        for x1, x2, P1, esperado in ((5, 7, 50, 43), (3, 5, 50, 43), (1, 9, 60, 43), (1, 9, 40, 43)):
            v = {"vigas": [((P1, 100 - P1, 0.0, 0.0), (10.0, 0.0))]}
            caras = x1 - 0.2, x1 + 0.2, x2 - 0.2, x2 + 0.2
            self.assertAlmostEqual(zc._corte_a_d(v, x1, x2, 10.0, caras, 0.5), esperado, places=9)
        self.assertEqual(zc._corte_a_d(v, x1, x2, 10.0, caras, 9.0), 0.0)       # más alta que larga

    def test_contra_la_suma(self):
        rnd = random.Random(2)
        for _ in range(12):
            k = _al_azar(rnd)
            r = zapata_combinada(**k)
            if not r["cumple_presion"]:
                continue
            x1, S = r["x1"], r["S"]
            x2, a1, a2 = x1 + k["L"], k["t1"], k["t2"]
            caras = x1 - a1 / 2, x1 + a1 / 2, x2 - a2 / 2, x2 + a2 / 2
            abajo = arriba = 0.0
            for caso in _cargas(k)[1]:
                for x, _, M in _a_pedacitos(caso, x1, x2, S):
                    if not (caras[0] + 1e-9 < x < caras[1] - 1e-9 or caras[2] + 1e-9 < x < caras[3] - 1e-9):
                        abajo, arriba = max(abajo, M), max(arriba, -M)
            holgura = 0.02 * max(abajo, arriba) + 0.05           # la franja no cae justo en la cara
            self.assertAlmostEqual(r["Mu_inf"], abajo, delta=holgura, msg=k)
            self.assertAlmostEqual(r["Mu_sup"], arriba, delta=holgura, msg=k)


class TestPresion(unittest.TestCase):

    def test_con_la_viva_en_cualquier_lado(self):
        """P/A·(1 ± 6e/S) en cada posición de la viva y con los momentos en los dos sentidos."""
        rnd, cumplen = random.Random(3), 0
        for _ in range(40):
            k = _al_azar(rnd)
            r = zapata_combinada(**k)
            if not r["cumple_todo"]:
                continue
            cumplen += 1
            for i, casos in enumerate(_cargas(k)):
                for P1, P2, m1, m2 in casos:
                    P = P1 + P2
                    e = abs((P1 * r["x1"] + P2 * (r["x1"] + k["L"]) + m1 + m2) / P - r["S"] / 2)
                    self.assertLessEqual(6 * e, r["S"] * (1 + 1e-6), msg=k)            # no despega
                    if i == 0:
                        self.assertLessEqual(P / (r["S"] * r["B"]) * (1 + 6 * e / r["S"]),
                                             r["sigma_n"] * 1.001, msg=k)
        self.assertGreater(cumplen, 25)


class TestLoQueCumple(unittest.TestCase):

    def test_en_suelo_blando(self):
        """Salen anchas, y ahí manda el cortante de la viga transversal."""
        rnd, cumplen, justas = random.Random(6), 0, 0
        for _ in range(16):
            k = _al_azar(rnd, sigma_t=rnd.uniform(0.8, 1.4), L=rnd.uniform(1.2, 3.5), hf=1.0)
            r = zapata_combinada(**k)
            if not r["cumple_todo"]:
                continue
            cumplen += 1
            for c in (r["col1"], r["col2"]):
                self.assertLessEqual(c["Vu"], c["phiVc"] + 0.01, msg=k)
                self.assertLessEqual(c["Vup"], c["phiVcp"] + 0.01, msg=k)
                justas += c["Vu"] > 0.9 * c["phiVc"]
            self.assertLessEqual(r["Vu"], r["phiVc"] + 0.01, msg=k)
        self.assertGreater(cumplen, 8)
        self.assertGreater(justas, 4)

    def test_si_punzona_no_cumple(self):
        with patch.object(zc, "_punzona", return_value=(120.0, 100.0)):
            r = zapata_combinada(**SIMPLE)
        self.assertFalse(r["cumple_cortante"] or r["cumple_todo"])
        self.assertIn("punz. Vu 120.0 ⚠ > φVc 100.0", " ".join(r["memoria"]))


class TestQueGasteMenos(unittest.TestCase):

    def test_no_la_de_menor_area(self):
        """Con 9.90×0.95 se gasta la menor área, pero no pasa a cortante ni con 1.20 de alto."""
        r = zapata_combinada(**JORGE)
        self.assertTrue(r["cumple_todo"])
        self.assertGreater(r["S"] * r["B"], 9.90 * 0.95)
        self.assertLess(r["volumen"], 13.6)

    def test_buscar_mas_lejos_no_da_menos(self):
        rnd = random.Random(4)
        for _ in range(8):
            k = _al_azar(rnd)
            r = zapata_combinada(**k)
            antes, zc.PACIENCIA = zc.PACIENCIA, 10 ** 6
            try:
                todo = zapata_combinada(**k)
            finally:
                zc.PACIENCIA = antes
            self.assertEqual(r["cumple_todo"], todo["cumple_todo"])
            self.assertLessEqual(r["volumen"], todo["volumen"] * 1.01, msg=k)

    def test_ancho_maximo(self):
        libre = zapata_combinada(**SIMPLE)
        r = zapata_combinada(**SIMPLE, B_max=round(libre["B"] - 0.10, 2))
        self.assertLessEqual(r["B"], libre["B"] - 0.10 + 1e-9)
        self.assertGreater(r["S"], libre["S"])
        self.assertFalse(zapata_combinada(**SIMPLE, B_max=0.35)["cumple_presion"])

    def test_espejo(self):
        a = zapata_combinada(60, 10, 40, 25, 4.0, 0.35, 0.25, **SUELO, M1=3.0)
        b = zapata_combinada(40, 25, 60, 10, 4.0, 0.25, 0.35, **SUELO, M2=3.0)
        for k in ("S", "B", "h", "barras_inf", "barras_sup"):
            self.assertEqual(a[k], b[k])
        self.assertAlmostEqual(a["x1"], b["S"] - b["x1"] - 4.0, places=3)
        self.assertEqual(a["col1"]["barras"], b["col2"]["barras"])


class TestLindero(unittest.TestCase):

    def test_arranca_en_la_cara_de_la_columna(self):
        r = zapata_combinada(**JORGE, lindero=True)
        self.assertTrue(r["cumple_todo"])
        self.assertAlmostEqual(r["x1"], 0.25, places=9)
        self.assertIn("que es el lindero", " ".join(r["memoria"]))

    def test_si_la_pesada_es_la_del_lindero(self):
        """80 y 40 Tn a 3.50: la resultante cae a 1.37 del lindero y la zapata llega a 4.15, con el
        centro en 2.08. Se despega con cualquier ancho."""
        r = zapata_combinada(60, 20, 30, 10, 3.5, 0.4, 0.4, 2.0, 1.2, 1.8, lindero=True)
        self.assertFalse(r["cumple_presion"] or r["cumple_todo"])
        self.assertIn("la resultante cae a 1.37 m del lindero", " ".join(r["memoria"]))
        self.assertIn("el centro a 2.08 m", " ".join(r["memoria"]))


    def test_dice_si_es_por_el_ancho_pedido(self):
        """La misma zapata cumple con 1.35 de ancho; con 0.60 de tope no es culpa de la resultante."""
        r = zapata_combinada(**JORGE, lindero=True, B_max=0.60)
        self.assertFalse(r["cumple_presion"] or r["cumple_todo"])
        memoria = " ".join(r["memoria"])
        self.assertIn("ninguna de hasta 12 m de largo y 0.6 de ancho alcanza", memoria)
        self.assertNotIn("la resultante cae", memoria)


class TestPunzonamiento(unittest.TestCase):
    """Columna de 0.40×0.40 con 100 Tn y d = 50 cm, en una zapata de 3.00 de ancho sobre la que el
    suelo empuja 60 Tn/m, 20 Tn/m²."""

    def _punz(self, x, S=8.0, B=3.0, m=0.0):
        v = {"vigas": [((100.0, 0.0, m, 0.0), (60.0, 0.0))]}
        return zc._punzona(v, 0, x, (0.4, 0.4), S, B, 50.0, 210.0)

    def _phiVc(self, bo_mm):
        return 0.75 * 0.33 * math.sqrt(210 / 10.19716) * bo_mm * 500 / 9806.65

    def test_lejos_de_los_bordes(self):
        Vu, phiVc = self._punz(4.0)
        self.assertAlmostEqual(Vu, 100 - 20 * 0.9 * 0.9, places=6)
        self.assertAlmostEqual(phiVc, self._phiVc(4 * 900), delta=0.05)
        self.assertGreater(self._punz(4.0, m=10.0)[0], Vu + 5)              # y con el momento

    def test_cerca_del_borde(self):
        """A 0.30 del borde el de cuatro caras mide 3.60 y el de tres, 2·(0.30 + 0.40 + 0.25) + 0.90 =
        2.80. A 0.75, el de tres ya mide 3.70. Y va por 0.75 (C.13.5.3.3(a))."""
        for x in (0.5, 7.5):
            Vu, phiVc = self._punz(x)
            self.assertAlmostEqual(Vu, 100 - 20 * 0.95 * 0.9, places=6)
            self.assertAlmostEqual(phiVc, 0.75 * self._phiVc(2800), delta=0.05)
        self.assertAlmostEqual(self._punz(0.95)[1], self._phiVc(3600), delta=0.05)

    def test_en_el_lindero(self):
        """bo = 2·(0.40 + 0.25) + 0.90 = 2.20."""
        Vu, phiVc = self._punz(0.2)
        self.assertAlmostEqual(Vu, 100 - 20 * 0.65 * 0.9, places=6)
        self.assertAlmostEqual(phiVc, 0.75 * self._phiVc(2200), delta=0.05)

    def test_columna_grande_en_zapata_baja(self):
        """1.00×1.00 en el lindero con d = 20: bo = 2·1.10 + 1.20 = 3.40, y manda la de αs = 30:
        0.083·(30·200/3400 + 2) = 0.312 < 0.33."""
        v = {"vigas": [((100.0, 0.0, 0.0, 0.0), (60.0, 0.0))]}
        _, phiVc = zc._punzona(v, 0, 0.5, (1.0, 1.0), 8.0, 3.0, 20.0, 210.0)
        esperado = 0.75 * 0.75 * 0.083 * (30 * 200 / 3400 + 2) * math.sqrt(210 / 10.19716) * 3400 * 200 / 9806.65
        self.assertAlmostEqual(phiVc, esperado, delta=0.02)

    def test_angosta_no_hay_cono(self):
        self.assertEqual(self._punz(4.0, B=0.85), (0.0, 1.0))
        self.assertGreater(self._punz(4.0, B=0.95)[0], 0)

    def test_la_presion_es_la_de_ese_sitio(self):
        v = {"vigas": [((100.0, 0.0, 0.0, 0.0), (30.0, 6.0))]}                 # 30 + 6x por metro
        Vu, _ = zc._punzona(v, 0, 4.0, (0.4, 0.4), 8.0, 3.0, 50.0, 210.0)
        self.assertAlmostEqual(Vu, 100 - (30 + 24) / 3 * 0.81, places=6)
        Vu, _ = zc._punzona(v, 0, 7.8, (0.4, 0.4), 8.0, 3.0, 50.0, 210.0)       # el centro, a 7.675
        self.assertAlmostEqual(Vu, 100 - (30 + 6 * 7.675) / 3 * 0.65 * 0.9, places=6)


class TestAnclaje(unittest.TestCase):

    def test_las_de_arriba_piden_mas(self):
        """#5 con f'c 210: 42 cm abajo y 1.3 veces eso arriba (C.12.2.4(a)). Hay 1.25 − 0.075 = 52.5."""
        c = zapatas._capa(20.0, 2.0, 0.60, 210.0, 4200.0)
        a = zapatas._anclaje(c, 5.0, 2.0, 0.60, 0.60, 210.0, 4200.0)
        b = zc._anclaje_arriba(c, 5.0, 2.0, 0.60, 0.60, 210.0, 4200.0)
        self.assertAlmostEqual(b["recta"], 1.3 * a["recta"], places=9)
        self.assertEqual((a["forma"], b["forma"]), ("rectas", "con gancho"))
        self.assertEqual(zc._anclaje_arriba(c, 0.0, 2.0, 0.60, 0.60, 210.0, 4200.0)["forma"], "rectas")
        self.assertEqual(zc._anclaje_arriba(c, 5.0, 2.0, 0.20, 0.60, 210.0, 4200.0)["forma"], "no alcanza")

    def test_vuela_lo_que_pide_el_gancho(self):
        for lindero in (False, True):
            r = zapata_combinada(**{**JORGE, "lindero": lindero})
            for a in (r["anclaje_inf"], r["anclaje_sup"], r["col1"]["anclaje"], r["col2"]["anclaje"]):
                self.assertIn(a["forma"], ("rectas", "con gancho"))


class TestLoDemas(unittest.TestCase):

    def test_arranques(self):
        """Las #8 piden 55 cm de desarrollo (C.12.3.2): con el recubrimiento y las dos capas, 65 de
        alto o más, y la zapata sola sale de 45."""
        chica = dict(PD1=40, PL1=15, PD2=45, PL2=20, L=3.0, t1=0.4, t2=0.4, sigma_t=2.0, hf=1.2, gamma_m=1.8)
        r = zapata_combinada(**chica)
        self.assertIsNone(r["cumple_arranques"])
        self.assertEqual((r["h"], r["cumple_todo"]), (0.45, True))
        r = zapata_combinada(**chica, arranques1=(6, 8), arranques2=(6, 8))
        self.assertTrue(r["cumple_todo"] and r["cumple_arranques"])
        self.assertGreaterEqual(r["h"], 0.65)
        self.assertAlmostEqual(r["col1"]["arranques"]["Pu"], 1.2 * 40 + 1.6 * 15, places=6)
        self.assertAlmostEqual(r["col2"]["arranques"]["Pu"], 1.2 * 45 + 1.6 * 20, places=6)
        r = zapata_combinada(**chica, arranques1=(1, 4), arranques2=(6, 8))
        self.assertIs(r["cumple_arranques"], False)
        self.assertFalse(r["cumple_todo"])

    def test_otra_combinacion(self):
        """Con cargas ya mayoradas (1.0, 1.0) no se agrega 1.4D."""
        r = zapata_combinada(**SIMPLE, combo=(1.0, 1.0))
        self.assertAlmostEqual(r["Mu_sup"], 100 - 12.5 * r["S"], delta=0.01)
        self.assertNotIn("o 1.4D", r["memoria"][0])

    def test_columnas_rectangulares(self):
        """El lado en Y es el del voladizo a lo ancho."""
        r = zapata_combinada(**{**SIMPLE, "t1": (0.3, 0.6)})
        B = r["B"]
        self.assertAlmostEqual(r["col1"]["Mu"], 70 / B * ((B - 0.6) / 2) ** 2 / 2, delta=0.01)
        self.assertAlmostEqual(r["col2"]["Mu"], 70 / B * ((B - 0.3) / 2) ** 2 / 2, delta=0.01)

    def test_minimo_a_lo_ancho(self):
        """0.0018·100·50 = 9 cm²/m: #4 cada 14 cm. Con 1.20, 21.6: #4 cada 5 no, #6 cada 13."""
        self.assertEqual(zc._malla_minima(0.50, 4200.0), 'Ø1/2" (#4) cada 14 cm')
        self.assertEqual(zc._malla_minima(1.20, 4200.0), 'Ø3/4" (#6) cada 13 cm')
        self.assertEqual(flexion.cuantia_retraccion(4200.0), 0.0018)

    def test_ancho_de_la_viga_transversal(self):
        """La columna y d/2 a cada lado, de 5 en 5 cm hacia abajo; y a 0.60 entre ejes, cada una hasta
        la mitad: 0.30 + 0.20 + d/2."""
        def d(r):
            num = int(re.search(r"#(\d)", r["barras_inf"]).group(1))
            return r["h"] - 0.075 - {4: 0.0127, 5: 0.0159, 6: 0.0191, 7: 0.0222, 8: 0.0254}[num] / 2
        r = zapata_combinada(**SIMPLE)
        for c in (r["col1"], r["col2"]):
            self.assertAlmostEqual(c["banda"], math.floor((0.3 + d(r)) / 0.05) * 0.05, places=6)
        r = zapata_combinada(50, 20, 50, 20, 0.6, 0.4, 0.4, 1.5, 1.2, 1.8)
        for c in (r["col1"], r["col2"]):
            self.assertAlmostEqual(c["banda"], math.floor((0.5 + d(r) / 2) / 0.05) * 0.05, places=6)

    def test_si_ninguna_alcanza_lo_dice(self):
        r = zapata_combinada(400, 200, 500, 200, 7.0, 0.7, 0.7, 1.5, 1.5, 1.8)
        self.assertFalse(r["cumple_todo"])
        self.assertIn("NO CUMPLE", " ".join(r["memoria"]))

    def test_datos_imposibles(self):
        for malo in ({"L": 0.3}, {"PL1": -5}, {"PD1": -60}, {"sigma_t": 0.1}, {"L": float("nan")},
                     {"PD1": 0, "PD2": 0}, {"t1": 0}, {"B_max": 0}, {"B_max": -2}, {"B_max": float("nan")}):
            with self.assertRaises(ValueError, msg=malo):
                zapata_combinada(**{**SIMPLE, **malo})


if __name__ == "__main__":
    unittest.main()
