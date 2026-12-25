"""
Pruebas de engine/zapatas.py — VALIDADO contra la hoja de referencia de Jorge
'ZAPATA CONECTADA.xlsx' (método clásico, combos E.060 1.4D+1.7L). Los 12
valores del método se fijan como regresión; producción usa NSR-10 (1.2D+1.6L).
"""
import itertools
import math
import random
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import flexion
from engine import zapatas
from engine.zapatas import (COMBO_E060, COMBO_NSR10, presion_biaxial,
                            presion_biaxial_efectiva,
                            presion_neta, zapata_aislada, zapata_conectada,
                            zapata_esquinera)

# Entradas EXACTAS de la hoja de Jorge
HOJA = dict(PD1=70, PL1=26, PD2=120, PL2=45, L=6.2, t1=0.5, t2=0.5,
            sigma_t=3.5, hf=1.5, gamma_m=2.0, fc=210, fy=4200,
            s_piso=0.4, S1=1.35, b_viga=0.5, h_viga=0.9)


class TestValidacionHoja(unittest.TestCase):
    """Regresión 1:1 contra ZAPATA CONECTADA.xlsx (combo E.060)."""

    @classmethod
    def setUpClass(cls):
        cls.r = zapata_conectada(combo=COMBO_E060, **HOJA)

    def _cerca(self, mio, hoja, tol_pct=1.0):
        self.assertLess(abs(mio - hoja) / abs(hoja) * 100, tol_pct,
                        f"{mio} vs hoja {hoja}")

    def test_sigma_neta(self):
        self.assertAlmostEqual(self.r["sigma_n"], 31.6, places=2)

    def test_equilibrio_RN(self):
        self._cerca(self.r["exterior"]["RN"], 106.955)
        self._cerca(self.r["exterior"]["RNU"], 158.111)

    def test_zapata_exterior(self):
        self._cerca(self.r["exterior"]["Az_req"], 3.385)
        self.assertEqual(self.r["exterior"]["T1"], 2.55)
        self._cerca(self.r["exterior"]["Mu"], 32.572)

    def test_viga_momento_y_corte(self):
        self._cerca(self.r["viga"]["Xo"], 1.230)
        self._cerca(self.r["viga"]["Mu"], -51.905)
        self._cerca(self.r["viga"]["Vu"], 13.870)
        self.assertLess(self.r["viga"]["Mu"], 0)     # tracción ARRIBA

    def test_zapata_interior(self):
        """La hoja deja la viva en las dos columnas. La suite se la quita a la exterior (B.2.3.1), y
        la viga levanta menos: 26·(6.2/5.775 − 1) = 1.913 Tn, por 1.7 en la última."""
        menos = 26 * (6.2 / (6.2 - 1.35 / 2 + 0.25) - 1)
        self.assertAlmostEqual(menos, 1.913, places=3)
        self._cerca(self.r["interior"]["P2ef"] - menos, 161.011)
        self._cerca(self.r["interior"]["P2uef"] - 1.7 * menos, 238.341)
        self._cerca(self.r["interior"]["Az_req"] - menos / 31.6, 5.095)


class TestSoloMuerta(unittest.TestCase):
    """C.9-1: U = 1.4D. Manda cuando la viva es menos de la octava parte de la muerta, y no se
    miraba: 100 Tn de muerta sin viva se diseñaban con 120."""

    S = dict(sigma_t=2.0, hf=1.2, gamma_m=1.8)

    def test_aislada(self):
        for PL, Pu in ((0.0, 140.0), (5.0, 140.0), (12.5, 140.0), (20.0, 152.0)):
            r = zapata_aislada(100.0, PL, 2.0, 1.2, 1.8, 0.4, 0.4, arranques=(8, 6))
            self.assertAlmostEqual(r["Mu"], Pu / r["B"] * ((r["B"] - 0.4) / 2) ** 2 / 2, delta=0.01, msg=PL)
            self.assertAlmostEqual(r["arranques"]["Pu"], Pu, places=6)
        self.assertIn("Pu = 1.2·100+1.6·20 = 152.0 Tn", r["memoria"][0])
        self.assertIn("Pu = 1.4·100 = 140.0 Tn (C.9-1)", zapata_aislada(100.0, 5.0, 2.0, 1.2, 1.8, 0.4, 0.4)["memoria"][0])

    def test_la_combinacion_que_se_pide(self):
        """Con otra combinación va esa y nada más: puede ser la del sismo, o cargas ya mayoradas."""
        for combo, Pu in (((1.2, 1.0), 120.0), ((1.0, 1.0), 100.0), (COMBO_E060, 140.0), ([1.2, 1.6], 140.0)):
            r = zapata_aislada(100.0, 0.0, 2.0, 1.2, 1.8, 0.4, 0.4, combo=combo, arranques=(8, 6))
            self.assertAlmostEqual(r["arranques"]["Pu"], Pu, places=6, msg=combo)

    def test_conectada(self):
        """Cada zapata con la que le toca: el lindero sin viva va con 1.4, y su vecina, que tiene
        60 de muerta y 40 de viva, con 1.2 y 1.6."""
        r = zapata_conectada(50, 0, 60, 40, L=5.0, t1=0.4, t2=0.4, **self.S, arranques1=(8, 6), arranques2=(8, 6))
        z, v, i = r["exterior"], r["viga"], r["interior"]
        w, brazo = v["b"] * v["h"] * 2.4, 5 - z["S1"] / 2 + 0.2
        RN = (50 * 5 + w * 5.2 ** 2 / 2) / brazo
        self.assertAlmostEqual(z["RNU"], 1.4 * RN, delta=0.01)
        self.assertIn("combo 1.2D+1.6L o 1.4D", r["memoria"][0])
        q = z["RNU"] / z["S1"] - 1.4 * w                               # la viga, con su peso por 1.4
        self.assertAlmostEqual(v["Mu"], q * (70 / q) ** 2 / 2 - 70 * (70 / q - 0.2), delta=0.02)
        H = RN - 50 - w * 5.2
        self.assertAlmostEqual(i["P2uef"], 1.2 * (60 - H) + 1.6 * 40, delta=0.01)
        self.assertEqual((z["arranques"]["Pu"], i["arranques"]["Pu"]), (70.0, 136.0))
        # y al revés: la vecina, con 5 de viva
        i = zapata_conectada(50, 20, 90, 5, L=5.0, t1=0.4, t2=0.4, **self.S, S1=z["S1"], b_viga=v["b"],
                             h_viga=v["h"], arranques2=(8, 6))["interior"]
        self.assertAlmostEqual(i["P2uef"], 1.4 * (90 - H), delta=0.01)
        self.assertAlmostEqual(i["arranques"]["Pu"], 126.0, places=6)

    def test_esquinera(self):
        K = dict(PD=40, PL=0, PDx=70, PLx=0, Lx=5.0, t_x=0.4, PDy=70, PLy=30, Ly=5.0, t_y=0.4, t_esq=0.4)
        r = zapata_esquinera(**K, **self.S, arranques_esq=(8, 6), arranques_x=(8, 6), arranques_y=(8, 6), Aa=0.25)
        z = r["esquinera"]
        # el amarre, con la columna más cargada de cada viga: 0.25·0.25·1.4·70 y ·(1.2·70 + 1.6·30)
        self.assertEqual((r["viga_x"]["T"], r["viga_y"]["T"]), (6.125, 8.25))
        self.assertIn("combo 1.2D+1.6L o 1.4D", " ".join(r["memoria"]))
        otra = zapata_esquinera(**K, **self.S, combo=COMBO_E060)
        self.assertIn("combo 1.4D+1.7L", " ".join(otra["memoria"]))
        self.assertNotIn("L o 1.4D", " ".join(otra["memoria"]))
        self.assertAlmostEqual(z["RNU"], 1.4 * z["RN"], delta=0.02)
        for eje, fD, L in (("x", 1.4, 0.0), ("y", 1.2, 30.0)):
            i = r["interior_" + eje]
            self.assertAlmostEqual(i["P2uef"], fD * (i["P2ef"] - L) + 1.6 * L, delta=0.02, msg=eje)
            self.assertAlmostEqual(i["arranques"]["Pu"], fD * 70 + 1.6 * L, places=6)
        self.assertAlmostEqual(z["arranques"]["Pu"], 56.0, places=6)


class TestMallaDeArribaDeLaEsquinera(unittest.TestCase):

    def test_la_diagonal(self):
        """La losa se apoya en dos vigas que no aguantan torsión: la esquina libre sube y se dobla por
        la diagonal, con tracción arriba. Líneas de rotura: q·vx·vy/3 = m_y·vx/vy + m_x·vy/vx. La
        malla mínima usa a lo sumo 0.80 en 1.210 casos al azar; acá, una muestra."""
        def m(texto, ancho, h):                                    # φMn, Tn·m por metro
            n, num = map(int, re.match(r"(\d+)Ø.*#(\d)", texto).groups())
            As = n * {4: 1.29, 5: 1.99, 6: 2.84, 7: 3.87, 8: 5.10}[num] / ancho
            return 0.9 * As * 4200 * (h * 100 - 7.5 - 2.54 - As * 4200 / (2 * 0.85 * 210 * 100)) / 1e5
        rnd, cumplen = random.Random(9), 0
        for _ in range(25):
            PD, P2 = rnd.uniform(15, 60), rnd.uniform(60, 130)
            r = zapata_esquinera(PD, PD * 0.4, P2, P2 * 0.3, rnd.uniform(4, 7), 0.4, P2, P2 * 0.3, rnd.uniform(4, 7),
                                 0.4, 0.4, rnd.uniform(1.2, 3.5), 1.5, 1.8)
            if not r["cumple_todo"]:
                continue
            cumplen += 1
            z = r["esquinera"]
            A, B, vx, vy = z["Lx"], z["Ly"], z["Lx"] - 0.4, z["Ly"] - 0.4
            resiste = m(z["barras_sup_y"], A, z["h"]) * vx / vy + m(z["barras_sup_x"], B, z["h"]) * vy / vx
            self.assertLess(z["RNU"] / (A * B) * vx * vy / 3, resiste)
        self.assertGreater(cumplen, 12)


class TestAnclajeDeLaViga(unittest.TestCase):
    """C.12.1.1: las barras de arriba se desarrollan a los dos lados de donde el momento es mayor, y
    del lado del lindero no hay más que hasta el borde. No lo decía, y la mitad necesita gancho."""

    def test_a_mano(self):
        """Pu 60 y RNU 75 en 2.00 m, viga de 40×80 con 0.8 Tn/m: Xo = 60/(37.5 − 0.8) = 1.635, quedan 156
        cm. La recta, con lo menor entre el costado y la mitad de lo que hay entre barras, y el 1.3 de
        las de arriba (C.12.2.4(a)); el gancho, 0.24·fy/√f'c·db, sin el 0.7: al costado hay 5 cm y
        C.12.5.3(a) pide 6.5. En la segunda son siete #8 y manda lo que hay entre ellas."""
        for RNU, S1, manda in ((75.0, 2.0, "costado"), (66.0, 3.0, "entre barras")):
            v, memo = zapatas._viga_conexion(60.0, RNU, S1, 0.8, 0.4, 0.4, 0.8, 210.0, 4200.0)
            n, num = map(int, re.match(r"(\d+)Ø.*#(\d)", v["barras_sup"]).groups())
            db = {4: 1.27, 5: 1.59, 6: 1.91, 7: 2.22, 8: 2.54}[num]
            a, costado, entre = v["anclaje"], 4.95 + db / 2, (40 - 9.9 - db) / (n - 1) / 2
            self.assertEqual(min((costado, "costado"), (entre, "entre barras"))[1], manda)
            self.assertAlmostEqual(a["hay"], 60 / (RNU / S1 - 0.8) * 100 - 7.5, delta=0.01)
            fy, raiz = 411.88, math.sqrt(20.594)
            recta = 1.3 * fy * (1.0 if num > 6 else 0.8) / (1.1 * raiz * min(min(costado, entre) / db, 2.5)) * db
            self.assertAlmostEqual(a["recta"], recta, delta=0.2)
            self.assertAlmostEqual(a["gancho"], 0.24 * fy / raiz * db, delta=0.05)
            self.assertEqual(a["forma"], "rectas" if a["recta"] <= a["hay"] else "con gancho")
            self.assertIn(f"Barras de arriba hasta el lindero (C.12.1.1): {a['forma']}", " ".join(memo))

    def test_las_tres_formas(self):
        """La misma viga con la zapata cada vez más corta: el máximo se acerca al lindero."""
        formas = {}
        for RNU, S1 in ((75.0, 1.6), (110.0, 0.9), (180.0, 0.9)):               # Xo 1.30, 0.49 y 0.30
            v, memo = zapatas._viga_conexion(60.0, RNU, S1, 0.8, 0.3, 0.4, 0.8, 210.0, 4200.0)
            formas[v["anclaje"]["forma"]] = v["cumple_flexion"], memo[-2] + memo[-1]
        self.assertEqual(list(formas), ["rectas", "con gancho", "no alcanza"])
        self.assertTrue(formas["no alcanza"][0])                 # más viga no lo arregla: no la hace crecer
        self.assertIn("⚠ agrandar la zapata o usar barras más delgadas", formas["no alcanza"][1])
        self.assertNotIn("⚠", formas["con gancho"][1])

    def test_la_que_no_se_puede_anclar_no_cumple(self):
        """20.6 Tn en una zapata de 0.55 contra el lindero: el máximo queda a 0.51 y dos #7 piden 48
        cm con gancho; hay 44."""
        r = zapata_conectada(20.642, 0, 90, 30, L=5.293, t1=0.4975, t2=0.4, sigma_t=4.974, hf=1.5, gamma_m=1.8)
        self.assertEqual(r["viga"]["anclaje"]["forma"], "no alcanza")
        self.assertTrue(r["cumple_presion"] and r["cumple_cortante"] and r["cumple_flexion"])
        self.assertFalse(r["cumple_todo"])

    def test_lo_dicen_la_conectada_y_la_esquinera(self):
        c = zapata_conectada(**HOJA)
        e = zapata_esquinera(**TestEsquinera.KW)
        for v in (c["viga"], e["viga_x"], e["viga_y"]):
            self.assertIn(v["anclaje"]["forma"], ("rectas", "con gancho"))
        self.assertEqual(" ".join(c["memoria"]).count("hasta el lindero (C.12.1.1)"), 1)
        self.assertEqual(" ".join(e["memoria"]).count("hasta el lindero (C.12.1.1)"), 2)
        for r in (c, e):                                          # y dicen lo que no se mira
            self.assertIn("dentro de la columna del lindero (C.15.13.2)", " ".join(r["memoria"]))


class TestMinimosDeLaViga(unittest.TestCase):

    def test_estribo_minimo(self):
        """C.11.4.6.3 en N y mm, dos ramas de 71 mm²: con f'c 20.6 manda 0.35·b y con 45, 0.062·√f'c·b.
        Iba 3.5 kg/cm² por 0.35 MPa, que son 3.57: con b = 85 salía cada 20 y van 19.7."""
        for fc, cada in ((210.0, 142 * 411.88 / (0.35 * 850)), (459.0, 142 * 411.88 / (0.062 * math.sqrt(45.01) * 850))):
            Vc = zapatas._vc_uni(85.0, 90.0, fc)
            s = zapatas._estribos_cortante(0.6 * 0.75 * Vc, 85.0, 90.0, fc, 4200.0, 1.91, 5)["s_resto"]
            self.assertLessEqual(s * 10, cada)
            self.assertGreater(s * 10 + 25, cada)

    def test_acero_minimo_con_barras_delgadas(self):
        """C.10.5.1 con el d de las barras que se ponen: el de unas #4 es 6 mm mayor que el de unas
        #8. A 40×75 le tocaban 7 #4, 9.03 cm², y pide 9.09."""
        for b, h in ((0.4, 0.75), (0.55, 0.5), (0.3, 1.2), (0.45, 1.2), (0.55, 1.15)):
            v, _ = zapatas._viga_conexion(30.0, 36.0, 2.0, 0.6, 0.4, b, h, 210.0, 4200.0)
            for barras in (v["barras_sup"], v["barras_inf"]):
                n, num = map(int, re.match(r"(\d+)Ø.*#(\d)", barras).groups())
                d = v["h"] * 1000 - 75 - {4: 12.7, 5: 15.9, 6: 19.1, 7: 22.2, 8: 25.4}[num] / 2
                pide = max(0.25 * math.sqrt(20.594), 1.4) / 411.88 * v["b"] * 1000 * d
                self.assertGreaterEqual(n * {4: 129, 5: 199, 6: 284, 7: 387, 8: 510}[num], pide, msg=(b, h))


class TestMateriales(unittest.TestCase):

    def test_fy_imposible(self):
        """Con fy = 0 las dos que llevan viga dividían por cero antes de revisarlo."""
        for fy in (0.0, 420.0):                                          # vacío, y en MPa
            for f, kw in ((zapata_conectada, {**HOJA, "fy": fy}), (zapata_esquinera, {**TestEsquinera.KW, "fy": fy})):
                with self.assertRaisesRegex(ValueError, "fy = "):
                    f(**kw)


class TestCualCombinacionManda(unittest.TestCase):
    """1.4D o 1.2D + 1.6L se elige por la reacción y no por la columna: el peso de las vigas también es
    carga muerta. Con la viva apenas por encima de un octavo quedaba hasta 2 % corta."""

    def test_conectada(self):
        for PL1 in (6.0, 6.3, 6.8, 9.0):
            r = zapata_conectada(50, PL1, 90, 30, L=5.0, t1=0.4, t2=0.4, sigma_t=2.0, hf=1.2, gamma_m=1.8,
                                 b_viga=0.5, h_viga=0.8, arranques1=(8, 6))
            z, w = r["exterior"], 0.5 * 0.8 * 2.4
            brazo = 5 - z["S1"] / 2 + 0.2
            D, L = (50 * 5 + w * 5.2 ** 2 / 2) / brazo, PL1 * 5 / brazo
            self.assertAlmostEqual(z["RNU"], max(1.4 * D, 1.2 * D + 1.6 * L), delta=0.01, msg=PL1)
            fD, Pu = (1.4, 70.0) if 1.4 * D > 1.2 * D + 1.6 * L else (1.2, 60 + 1.6 * PL1)
            q = z["RNU"] / z["S1"] - fD * w
            self.assertAlmostEqual(r["viga"]["Mu"], q * (Pu / q) ** 2 / 2 - Pu * (Pu / q - 0.2), delta=0.02, msg=PL1)
            # a la columna sí le toca la suya
            self.assertAlmostEqual(z["arranques"]["Pu"], max(70.0, 60 + 1.6 * PL1), places=6)

    def test_esquinera(self):
        for PL in (4.0, 5.1, 5.5, 8.0):
            kw = {**TestEsquinera.KW, "PL": PL}                       # 40 de muerta
            r = zapata_esquinera(**kw, arranques_esq=(8, 6))
            self.assertAlmostEqual(r["esquinera"]["arranques"]["Pu"], max(56.0, 48 + 1.6 * PL), places=6)
            _, D, _, _, _ = TestEsquinera.equilibrio(r, {**kw, "PL": 0}, False)
            _, DL, _, _, _ = TestEsquinera.equilibrio(r, kw, False)
            self.assertAlmostEqual(r["esquinera"]["RNU"], max(1.4 * D, 1.2 * D + 1.6 * (DL - D)), delta=0.02, msg=PL)


class TestLaVivaPuedeFaltar(unittest.TestCase):
    """B.2.3.1 y C.9.2.1: lo peor puede venir con una carga que no está. Sin la viva de la columna
    del lindero la viga levanta menos a la interior, y sin la de la interior queda menos para
    sujetar. Se diseñaba con las dos puestas: 7 de cada 10 conectadas pasaban de σn."""

    @staticmethod
    def _interior(r, a, L, P1, P2, f=1.0):
        """Lo que le llega a la zapata interior: momentos respecto al centro de la exterior."""
        S1, w = r["exterior"]["S1"], f * r["viga"]["b"] * r["viga"]["h"] * 2.4
        x1, largo = (S1 - a) / 2, L + a / 2                 # del centro a la columna, y de la viga
        return (P2 * (L - x1) + w * largo * (largo - S1) / 2 - P1 * x1) / (L - x1)

    def test_conectada(self):
        rnd = random.Random(8)
        cumplen = 0
        for _ in range(60):
            D1, D2, a, L = rnd.uniform(15, 90), rnd.uniform(20, 120), rnd.uniform(0.3, 0.5), rnd.uniform(3.5, 7)
            L1, L2 = D1 * rnd.uniform(0.2, 1), D2 * rnd.uniform(0.2, 1)
            r = zapata_conectada(D1, L1, D2, L2, L=L, t1=a, t2=0.4, sigma_t=rnd.uniform(1.2, 3.5), hf=1.5,
                                 gamma_m=1.8)
            if not r["cumple_todo"]:
                continue
            cumplen += 1
            llega = [self._interior(r, a, L, P1, P2) for P1 in (D1, D1 + L1) for P2 in (D2, D2 + L2)]
            self.assertLessEqual(max(llega), r["sigma_n"] * r["interior"]["B"] ** 2 * 1.001)
            self.assertAlmostEqual(r["interior"]["P2ef"], max(llega), delta=0.01)
            self.assertGreater(min(llega), 0)
            ultima = [self._interior(r, a, L, P1, P2, 1.2) for P1 in (1.2 * D1, 1.2 * D1 + 1.6 * L1)
                      for P2 in (1.2 * D2, 1.2 * D2 + 1.6 * L2)]
            self.assertAlmostEqual(r["interior"]["P2uef"], max(ultima), delta=0.01)
            self.assertGreater(min(ultima), 0)
        self.assertGreater(cumplen, 40)

    def test_la_que_no_sujeta_sin_su_viva(self):
        """80 Tn en el lindero y una vecina de 10 de muerta y 30 de viva: con las dos puestas
        quedaban 25 Tn, pero cuando la viva de la vecina no está la viga la levanta."""
        r = zapata_conectada(60, 20, 10, 30, L=4.0, t1=0.4, t2=0.4, sigma_t=2.0, hf=1.2, gamma_m=1.8)
        self.assertGreater(self._interior(r, 0.4, 4.0, 80, 40), 20)
        self.assertLess(self._interior(r, 0.4, 4.0, 80, 10), 0)
        self.assertFalse(r["cumple_presion"] or r["cumple_todo"])
        self.assertIn("sin su viva", " ".join(r["memoria"]))
        # con 1.2D + 1.0L puede sujetar mayorada y no en servicio: también se mira
        r = zapata_conectada(60, 20, 14, 30, L=4.0, t1=0.4, t2=0.4, sigma_t=2.0, hf=1.2, gamma_m=1.8,
                             combo=(1.2, 1.0))
        self.assertLess(self._interior(r, 0.4, 4.0, 80, 14), 0)
        self.assertGreater(self._interior(r, 0.4, 4.0, 92, 16.8, 1.2), 0)
        self.assertFalse(r["cumple_presion"])


class TestGanchosVigaConexion(unittest.TestCase):
    """La viga de conexión la flecta la columna, así que cumple C.21.5 (C.21.12.3.3).
    Ya cerraba los estribos en 2h (C.21.5.3.2); ahí también va el apoyo lateral de
    las barras (C.21.5.3.3 → C.7.10.5.3)."""

    V30 = dict(PD1=24.5, PL1=10.5, PD2=35, PL2=15, L=3.5, t1=0.3, t2=0.4,
               sigma_t=10, hf=1.5, gamma_m=1.8, b_viga=0.30)

    def test_la_barra_alterna_lleva_gancho(self):
        """V30x50 con 4 #4 en cada cara: 2 ramas alcanzan para 3."""
        v = zapata_conectada(**self.V30)["viga"]
        self.assertEqual((v["barras_sup"], v["barras_inf"]),
                         ('4Ø1/2" (#4)', '4Ø1/2" (#4)'))
        self.assertEqual(v["barras_transv"],
                         'Ø3/8" (#3): @7.5 en 2h, resto @15 cm'
                         ' + 1 gancho(s) suplem. en 2h (3 ramas)')

    def test_en_toda_la_viga_la_mitad_del_lado_menor(self):
        """C.15.13.4 (C.21.12.3.2 dice lo mismo): la separación no pasa de la mitad del
        lado menor ni de 30 cm. Fuera de 2h solo se miraba el cortante: a una V30x60 le
        salían cada 25 cm y van cada 15."""
        def estribos(**kw):
            v = zapata_conectada(**{**self.V30, **kw})["viga"]
            en_2h, resto = re.search(r"@([\d.]+) en 2h, resto @([\d.]+)",
                                     v["barras_transv"]).groups()
            return 100 * v["b"], 100 * v["h"], float(en_2h), float(resto)
        self.assertEqual(estribos(h_viga=0.60)[3], 15)
        self.assertEqual(estribos(h_viga=0.60, b_viga=0.25)[3], 12.5)
        for P1, L, b, h in itertools.product((10, 35, 70), (3.5, 6.5), (0.25, 0.35, 0.50, 0.70),
                                             (0.40, 0.60, 0.90)):
            b, h, en_2h, resto = estribos(PD1=0.7 * P1, PL1=0.3 * P1, L=L, b_viga=b, h_viga=h)
            self.assertLessEqual(resto, min(b / 2, h / 2, 30), msg=(P1, L, b, h))
            self.assertLessEqual(en_2h, resto, msg=(P1, L, b, h))

    def test_las_barras_entran_en_una_capa(self):
        """C.7.6.1. Con el doble de carga y 40 cm de ancho salían 9 #4: piden 31.4 cm
        y entre estribos hay 30.1. Con el triple y 30 cm no entra ninguna barra."""
        def con(k, b):
            cargas = {c: k * self.V30[c] for c in ("PD1", "PL1", "PD2", "PL2")}
            return zapata_conectada(**{**self.V30, **cargas, "b_viga": b, "h_viga": 0.50})
        r = con(2, 0.40)
        self.assertEqual((r["viga"]["barras_sup"], r["viga"]["cabe"]),
                         ('3Ø7/8" (#7)', True))
        self.assertNotIn("no cabe", " ".join(r["memoria"]))
        r = con(3, 0.30)
        self.assertFalse(r["viga"]["cabe"])
        self.assertIn("⚠ no cabe en una capa", " ".join(r["memoria"]))

    def test_abajo_va_la_mitad_de_lo_de_arriba(self):
        """C.21.5.2.2. La hoja pone un tercio: con 4 #6 arriba salían 3 #4, el 34 %."""
        r = zapata_conectada(**{**self.V30, "PD1": 49, "PL1": 21, "sigma_t": 15, "h_viga": 0.40})
        self.assertEqual((r["viga"]["barras_sup"], r["viga"]["barras_inf"]),
                         ('4Ø3/4" (#6)', '3Ø5/8" (#5)'))

    def test_ninguna_rama_sin_barra_ni_barra_alterna_suelta(self):
        for P1, L, b in itertools.product((20, 35, 50, 70), (3.5, 5.0, 6.5),
                                          (0.30, 0.40, 0.50)):
            v = zapata_conectada(PD1=0.7 * P1, PL1=0.3 * P1, PD2=63, PL2=27, L=L,
                                 t1=0.3, t2=0.4, sigma_t=15, hf=1.5, gamma_m=1.8,
                                 b_viga=b)["viga"]
            n = [int(re.match(r"\d+", v[k]).group()) for k in ("barras_sup", "barras_inf")]
            m = re.search(r"\((\d+) ramas\)", v["barras_transv"])
            ramas = int(m.group(1)) if m else 2
            caben = int((100 * b - 9.9 + 2.5) / 4.4)          # barras en una capa
            caso = (P1, L, b, v["barras_sup"], v["barras_inf"], v["barras_transv"])
            self.assertLessEqual(ramas, min(n), msg=caso)
            self.assertLessEqual(min(caben, max(n)), 2 * ramas - 1, msg=caso)
            if v["cabe"]:                             # en una capa cuentan todas
                self.assertLessEqual(max(n), 2 * ramas - 1, msg=caso)


class TestModoNSR10(unittest.TestCase):
    def test_combos_nsr10_menores_que_e060(self):
        r10 = zapata_conectada(combo=COMBO_NSR10, **HOJA)
        re6 = zapata_conectada(combo=COMBO_E060, **HOJA)
        # 1.2D+1.6L < 1.4D+1.7L → demanda última menor, servicio idéntico
        self.assertLess(r10["exterior"]["RNU"], re6["exterior"]["RNU"])
        self.assertAlmostEqual(r10["exterior"]["RN"], re6["exterior"]["RN"], 2)
        self.assertLess(abs(r10["viga"]["Mu"]), abs(re6["viga"]["Mu"]))

    def test_presion_neta(self):
        self.assertAlmostEqual(presion_neta(3.5, 1.5, 2.0, 0.4), 31.6, places=2)

    def test_momento_S1_crece_S1_y_no_despega(self):
        # Bug end-to-end (2026-06-16): el lazo de la zapata exterior solo crecía T1,
        # así que un momento en la dirección de S1 (M1y, con la viga en X) la despegaba
        # para siempre (topaba en T1=6 m). Ahora crece la dimensión que gobierna.
        r = zapata_conectada(PD1=8, PL1=2, PD2=15, PL2=5, L=4.0, t1=0.4, t2=0.4,
                             sigma_t=2.0, hf=1.2, gamma_m=1.8, M1x=0.0, M1y=3.0)
        self.assertTrue(r["sin_despegue"])              # ya NO se despega
        self.assertGreater(r["exterior"]["S1"], 0.65)   # creció S1 (no solo T1)
        self.assertLess(r["exterior"]["T1"], 6.0)       # no quedó topada en 6 m


class TestAislada(unittest.TestCase):
    def test_basica(self):
        r = zapata_aislada(PD=30, PL=10, sigma_t=2.0, hf=1.2, gamma_m=1.8,
                           t1=0.40, t2=0.40)
        self.assertGreater(r["B"], 1.0)              # dimensión razonable
        self.assertGreaterEqual(r["h"], 0.30)
        self.assertLessEqual(r["Wnu"], r["sigma_n"] * 1.6 / 1.0 * 1.4)
        self.assertIn("Ø", r["barras"])

    def test_mas_carga_mas_zapata(self):
        r1 = zapata_aislada(30, 10, 2.0, 1.2, 1.8)
        r2 = zapata_aislada(80, 30, 2.0, 1.2, 1.8)
        self.assertGreater(r2["B"], r1["B"])


class TestPresionBiaxial(unittest.TestCase):
    """σ = P/A·(1 ± 6ex/Bx ± 6ey/By); núcleo (kern) = sin despegue."""

    def test_sin_momento_uniforme(self):
        pb = presion_biaxial(100, 0, 0, 2.0, 2.0)        # P/A = 25
        self.assertAlmostEqual(pb["smax"], 25.0, places=1)
        self.assertAlmostEqual(pb["smin"], 25.0, places=1)
        self.assertTrue(pb["sin_despegue"])

    def test_en_kern(self):
        pb = presion_biaxial(100, 0, 20, 2.0, 2.0)       # My=20 → ex=0.2
        self.assertAlmostEqual(pb["smax"], 40.0, places=1)
        self.assertAlmostEqual(pb["smin"], 10.0, places=1)
        self.assertTrue(pb["sin_despegue"])

    def test_despegue_fuera_del_kern(self):
        pb = presion_biaxial(100, 0, 40, 2.0, 2.0)       # My=40 → ex=0.4
        self.assertLess(pb["smin"], 0)                   # esquina en tracción
        self.assertFalse(pb["sin_despegue"])

    def test_biaxial_suma_dos_ejes(self):
        pb = presion_biaxial(100, 20, 20, 2.0, 2.0)      # ex=ey=0.2
        self.assertAlmostEqual(pb["smax"], 55.0, places=1)
        self.assertFalse(pb["sin_despegue"])             # 0.1+0.1 > 1/6


class TestPresionBiaxialEfectiva(unittest.TestCase):
    """σmax con DESPEGUE PARCIAL (el suelo no tracciona), resuelto numéricamente."""

    def test_concentrico_igual_a_PA(self):
        r = presion_biaxial_efectiva(100, 0, 0, 2.0, 2.0)
        self.assertAlmostEqual(r["smax"], 25.0, places=1)
        self.assertEqual(r["contacto"], 1.0)

    def test_en_kern_igual_al_lineal(self):
        r = presion_biaxial_efectiva(100, 0, 20, 2.0, 2.0)   # ex=0.2 (en núcleo)
        self.assertAlmostEqual(r["smax"], presion_biaxial(100, 0, 20, 2.0, 2.0)["smax"],
                               places=1)
        self.assertEqual(r["contacto"], 1.0)

    def test_uniaxial_despegue_vs_formula_cerrada(self):
        # ex=0.5 > B/6: cerrado σmax = 2P/(3·By·(Bx/2−ex)); contacto = 3(Bx/2−ex)/Bx
        r = presion_biaxial_efectiva(100, 0, 50, 2.0, 2.0)
        smax_cerr = 2 * 100 / (3 * 2.0 * (1.0 - 0.5))        # 66.67
        self.assertAlmostEqual(r["smax"], smax_cerr, delta=0.01 * smax_cerr)   # <1%
        self.assertAlmostEqual(r["contacto"], 0.75, places=2)

    def test_biaxial_pico_supera_al_lineal(self):
        # con despegue el pico REAL supera al lineal (que daría σmin<0, imposible)
        r = presion_biaxial_efectiva(100, 40, 40, 2.0, 2.0)
        self.assertGreater(r["smax"], presion_biaxial(100, 40, 40, 2.0, 2.0)["smax"])
        self.assertLess(r["contacto"], 1.0)

    def test_dice_cada_excentricidad(self):
        """My saca la carga en X, y Mx en Y."""
        for lado in (2.0, 1.5):                              # apoyada entera y despegada
            r = presion_biaxial_efectiva(100, 5, 20, lado, lado)
            self.assertEqual((r["ex"], r["ey"]), (0.2, 0.05))

    def test_resultante_fuera_es_invalida(self):
        # ex > Bx/2: la resultante cae FUERA → volcaría → inválida (contacto 0, σmax∞)
        r = presion_biaxial_efectiva(100, 0, 110, 2.0, 2.0)     # ex=1.1 > Bx/2=1.0
        self.assertEqual(r["contacto"], 0.0)
        self.assertGreater(r["smax"], 1e6)


class TestSismoDespegue(unittest.TestCase):
    """Opción sísmica de zapata_aislada: σadm×factor + despegue parcial admitido."""
    KW = dict(PD=11, PL=3, sigma_t=2.0, hf=1.2, gamma_m=1.8, t1=0.3, t2=0.3,
              Mx=2.4, My=2.9)

    def test_default_no_cambia(self):                        # regresión: opción opt-in
        a = zapata_aislada(**self.KW)
        b = zapata_aislada(**self.KW, factor_sismo=1.0, permite_despegue=False)
        self.assertEqual((a["Bx"], a["By"], a["h"]), (b["Bx"], b["By"], b["h"]))
        self.assertTrue(a["sin_despegue"])                   # gravedad: sin despegue

    def test_sismo_achica_la_zapata(self):
        a = zapata_aislada(**self.KW)                        # conservador
        b = zapata_aislada(**self.KW, factor_sismo=1.33,
                           permite_despegue=True, contacto_min=0.5)
        self.assertLess(b["Bx"] * b["By"], a["Bx"] * a["By"])    # más chica
        self.assertGreaterEqual(b["contacto"] + 1e-9, 0.5)       # cumple contacto mínimo

    def test_contacto_minimo_mas_exigente_da_zapata_mayor(self):
        b50 = zapata_aislada(**self.KW, factor_sismo=1.33, permite_despegue=True,
                             contacto_min=0.5)
        b80 = zapata_aislada(**self.KW, factor_sismo=1.33, permite_despegue=True,
                             contacto_min=0.8)
        self.assertGreaterEqual(b80["contacto"] + 1e-9, 0.8)
        self.assertGreaterEqual(b80["Bx"] * b80["By"], b50["Bx"] * b50["By"])

    def test_excentricidad_alta_no_colapsa_a_la_minima(self):
        # carga liviana con momento alto (e > B/2 en la zapata mínima): NO debe
        # aceptar la zapata mínima (volcaría) → crece hasta contacto ≥ mínimo
        b = zapata_aislada(PD=8, PL=1, sigma_t=2.0, hf=1.2, gamma_m=1.8,
                           t1=0.3, t2=0.3, Mx=3.1, My=3.9,
                           factor_sismo=1.33, permite_despegue=True, contacto_min=0.5)
        self.assertGreaterEqual(b["contacto"] + 1e-9, 0.5)
        self.assertGreater(b["Bx"] * b["By"], 0.80 * 0.80 + 1e-6)   # no es la mínima


class TestSismoConectadaEsquinera(unittest.TestCase):
    """La opción sísmica también llega a conectada y esquinera (mismo patrón)."""
    KWC = dict(PD1=70, PL1=26, PD2=120, PL2=45, L=6.2, t1=0.5, t2=0.5,
               sigma_t=3.5, hf=1.5, gamma_m=2.0, M1x=4.0, M1y=5.0, M2x=3.0, M2y=4.0)

    def test_conectada_default_intacta(self):                # regresión (opt-in)
        a = zapata_conectada(**self.KWC)
        b = zapata_conectada(**self.KWC, factor_sismo=1.0, permite_despegue=False)
        self.assertEqual(a["exterior"]["T1"], b["exterior"]["T1"])
        self.assertEqual(a["exterior"]["S1"], b["exterior"]["S1"])
        self.assertEqual(a["interior"]["B"], b["interior"]["B"])

    def test_conectada_sismo_no_es_mayor(self):
        a = zapata_conectada(**self.KWC)
        b = zapata_conectada(**self.KWC, factor_sismo=1.33, permite_despegue=True)
        self.assertLessEqual(b["exterior"]["T1"] * b["exterior"]["S1"],
                             a["exterior"]["T1"] * a["exterior"]["S1"] + 1e-6)


class TestEjeVigaConexion(unittest.TestCase):
    """La dirección de la viga (eje_t1) mapea Mx/My a las dims correctas de la
    zapata exterior. Bug real 2026-07-05: con viga en Y los ejes quedaban
    cruzados → chequeo de despegue NO conservador. Auditoría multi-agente."""
    BASE = dict(PD1=30, PL1=10, PD2=50, PL2=18, L=5.0, t1=0.4, t2=0.4,
                sigma_t=2.0, hf=1.5, gamma_m=1.8)

    def test_sin_momento_eje_no_afecta(self):
        # M=0: el eje no cambia nada (caso validado 1:1 del profesor intacto)
        rx = zapata_conectada(**self.BASE, M1x=0, M1y=0, eje_t1="x")
        ry = zapata_conectada(**self.BASE, M1x=0, M1y=0, eje_t1="y")
        self.assertEqual(rx["exterior"]["T1"], ry["exterior"]["T1"])
        self.assertEqual(rx["exterior"]["S1"], ry["exterior"]["S1"])

    def test_default_es_eje_x(self):
        r_def = zapata_conectada(**self.BASE, M1x=0, M1y=6.0)
        r_x = zapata_conectada(**self.BASE, M1x=0, M1y=6.0, eje_t1="x")
        self.assertEqual(r_def["exterior"]["T1"], r_x["exterior"]["T1"])
        self.assertEqual(r_def["exterior"]["S1"], r_x["exterior"]["S1"])

    def test_My_crece_la_dimension_en_X(self):
        """My da excentricidad en X. S1 va a lo largo de la viga: el brazo de RN es
        L − (S1/2 − t1/2). Con la viga en X el lado en X es S1; con la viga en Y, T1."""
        base = zapata_conectada(**self.BASE)["exterior"]
        rx = zapata_conectada(**self.BASE, M1y=8.0, eje_t1="x")["exterior"]
        ry = zapata_conectada(**self.BASE, M1y=8.0, eje_t1="y")["exterior"]
        self.assertGreater(rx["S1"], base["S1"])
        self.assertEqual(rx["T1"], base["T1"])
        self.assertGreater(ry["T1"], base["T1"])
        self.assertEqual(ry["S1"], base["S1"])

    def test_la_presion_real_no_pasa_de_la_admisible(self):
        """P1 = 40 Tn, M1y = 8 Tn·m, viga en X, calculada con los lados que devuelve."""
        for eje, Mx, My in itertools.product("xy", (0.0, 4.0, 8.0), (0.0, 4.0, 8.0)):
            r = zapata_conectada(**self.BASE, M1x=Mx, M1y=My, eje_t1=eje)
            e = r["exterior"]
            Bx, By = (e["S1"], e["T1"]) if eje == "x" else (e["T1"], e["S1"])
            f = 6 * My / e["RN"] / Bx + 6 * Mx / e["RN"] / By
            self.assertLessEqual(e["RN"] / (Bx * By) * (1 + f), r["sigma_n"] * 1.001)
            self.assertLessEqual(f, 1.0)
            e = zapata_conectada(**self.BASE, M1x=3 * Mx, M1y=3 * My, eje_t1=eje,
                                 factor_sismo=1.33, permite_despegue=True)["exterior"]
            Bx, By = (e["S1"], e["T1"]) if eje == "x" else (e["T1"], e["S1"])
            p = presion_biaxial_efectiva(e["RN"], 3 * Mx, 3 * My, Bx, By)
            self.assertLessEqual(p["smax"], r["sigma_n"] * 1.33 * 1.001)
            self.assertGreaterEqual(p["contacto"], 0.5)

    def test_avisa_si_no_alcanza_la_presion(self):
        """P1 = 80 Tn con 40 y 11 Tn·m: para en 6.00 m de lado con 13.3 Tn/m² donde el
        suelo da 12.4, y no lo decía. La interior y la aislada paran igual."""
        kw = dict(sigma_t=1.5, hf=1.2, gamma_m=1.8, t1=0.3, t2=0.3)
        r = zapata_conectada(56, 24, 168, 72, L=3.0, M1x=40.0, M1y=11.0, eje_t1="y", **kw)
        self.assertIs(r["exterior"]["cumple_presion"], False)
        self.assertIs(r["interior"]["cumple_presion"], True)
        self.assertIs(r["cumple_presion"], False)
        self.assertIn("Z.ext NO CUMPLE presión", " ".join(r["memoria"]))
        r = zapata_conectada(20, 5, 200, 100, L=5.0, M2x=150.0, **kw)
        self.assertIs(r["exterior"]["cumple_presion"], True)
        self.assertIs(r["interior"]["cumple_presion"], False)
        self.assertIs(r["cumple_presion"], False)
        self.assertIn("Z.int NO CUMPLE presión", " ".join(r["memoria"]))
        for vecinas, M in (((200, 100, 5.0, 0.3, 40, 10, 5.0, 0.3), dict(Mxx=170.0)),
                           ((40, 10, 5.0, 0.3, 200, 100, 5.0, 0.3), dict(Myx=170.0))):
            z = zapatas.zapata_esquinera(20, 5, *vecinas, 0.3, 1.5, 1.2, 1.8, **M)
            self.assertIs(z["cumple_presion"], False)
        a = zapata_aislada(200, 100, Mx=150.0, **kw)
        self.assertIs(a["cumple_presion"], False)
        self.assertIn("NO CUMPLE presión", " ".join(a["memoria"]))

    def test_cumple_presion_con_y_sin_despegue(self):
        kw = dict(sigma_t=2.0, hf=1.5, gamma_m=1.8, t1=0.4, t2=0.4)
        for sismo in ({}, dict(factor_sismo=1.33, permite_despegue=True)):
            for M in (0.0, 8.0):
                r = zapata_conectada(30, 10, 50, 18, L=5.0, M1y=M, M2x=M, **kw, **sismo)
                a = zapata_aislada(30, 10, Mx=M, **kw, **sismo)
                self.assertIs(r["cumple_presion"], True)
                self.assertIs(a["cumple_presion"], True)
                self.assertNotIn("NO CUMPLE", " ".join(r["memoria"] + a["memoria"]))

    def test_esquinera_pata_Y_usa_eje_y(self):
        # la pata Y de la esquinera no debe reventar y responde al momento
        from engine.zapatas import zapata_esquinera
        r = zapata_esquinera(PD=30, PL=10, PDx=40, PLx=14, Lx=5.0, t_x=0.4,
                             PDy=40, PLy=14, Ly=5.0, t_y=0.4, t_esq=0.4,
                             sigma_t=2.0, hf=1.5, gamma_m=1.8, Mex=0.0, Mey=8.0)
        self.assertIn("esquinera", r)
        self.assertGreater(r["esquinera"]["Lx"], 0)

    def test_esquinera_acepta_sismo(self):                   # pass-through a conectada
        kw = dict(PD=50, PL=18, PDx=60, PLx=20, Lx=5.0, t_x=0.4,
                  PDy=55, PLy=19, Ly=5.0, t_y=0.4, t_esq=0.4,
                  sigma_t=2.0, hf=1.2, gamma_m=1.8,
                  Mex=4.0, Mey=5.0, Mxx=3.0, Mxy=3.0, Myx=3.0, Myy=3.0)
        a = zapata_esquinera(**kw)
        b = zapata_esquinera(**kw, factor_sismo=1.33, permite_despegue=True)
        self.assertLessEqual(b["esquinera"]["Lx"] * b["esquinera"]["Ly"],
                             a["esquinera"]["Lx"] * a["esquinera"]["Ly"] + 1e-6)


class TestAisladaMomento(unittest.TestCase):
    KW = dict(PD=60, PL=20, sigma_t=2.0, hf=1.2, gamma_m=1.8, t1=0.4, t2=0.4)

    def test_sin_momento_identico_y_cuadrada(self):      # regresión
        a = zapata_aislada(**self.KW)
        b = zapata_aislada(**self.KW, Mx=0, My=0)
        self.assertEqual(a["B"], b["B"])
        self.assertEqual(a["h"], b["h"])
        self.assertEqual(a["barras"], b["barras"])
        self.assertEqual(a["Bx"], a["By"])               # sin momento → cuadrada

    def test_momento_agranda_sin_despegue(self):
        base = zapata_aislada(**self.KW)
        con = zapata_aislada(**self.KW, Mx=15, My=15)
        self.assertGreaterEqual(con["B"], base["B"])     # crece por el momento
        self.assertTrue(con["sin_despegue"])             # sin esquina despegada
        self.assertLessEqual(con["smax"], con["sigma_n"] + 0.5)   # σmax ≤ σn

    def test_momento_asimetrico_da_rectangulo(self):
        # My >> Mx → más excentricidad en X → Bx > By (rectángulo), acero por dir
        r = zapata_aislada(**self.KW, Mx=2, My=12)
        self.assertGreater(r["Bx"], r["By"])
        self.assertTrue(r["sin_despegue"])
        self.assertIn("barras_x", r)
        self.assertIn("barras_y", r)


class TestEsquinera(unittest.TestCase):
    """Columna en la esquina con dos vigas de conexión. El equilibrio se rehace acá con una
    matriz de 3×3 y las vigas se cortan punto a punto, sobre la zapata que devuelve el motor."""

    KW = dict(PD=40, PL=12, PDx=50, PLx=18, Lx=5.0, t_x=0.40,
              PDy=55, PLy=20, Ly=4.5, t_y=0.40, t_esq=0.40,
              sigma_t=2.0, hf=1.2, gamma_m=1.8, fc=210, fy=4200)
    VARIAS = [KW, {**KW, "Lx": 3.0, "Ly": 6.5}, {**KW, "Lx": 6.5, "Ly": 4.0, "sigma_t": 3.0},
              {**KW, "PD": 25, "PL": 8, "Lx": 4.0, "sigma_t": 1.5},
              {**KW, "PD": 70, "PL": 30, "PDx": 90, "PDy": 90, "sigma_t": 4.0, "t_esq": 0.5}]

    @staticmethod
    def area(texto):
        n, num = re.match(r"(\d+)Ø.*#(\d)", texto).groups()
        return int(n) * {"4": 1.29, "5": 1.99, "6": 2.84, "7": 3.87, "8": 5.10}[num]

    def setUp(self):
        self.r = zapata_esquinera(**self.KW)

    @staticmethod
    def equilibrio(r, kw, mayorado):
        """Reacción en el centro de la zapata, lo que sujeta cada vecina, y el peso de las vigas."""
        z, t = r["esquinera"], kw["t_esq"]
        f, P = (1.2, 1.2 * kw["PD"] + 1.6 * kw["PL"]) if mayorado else (1, kw["PD"] + kw["PL"])
        w = [f * r[v]["b"] * r[v]["h"] * 2.4 for v in ("viga_x", "viga_y")]
        Lx, Ly = kw["Lx"], kw["Ly"]
        ex, ey = (z["Lx"] - t) / 2, (z["Ly"] - t) / 2
        Wx, Wy = w[0] * (Lx + t / 2), w[1] * (Ly + t / 2)
        R, Hx, Hy = np.linalg.solve([[1, -1, -1], [ex, -Lx, 0], [ey, 0, -Ly]],
                                    [P + Wx + Wy, Wx * (Lx / 2 - t / 4), Wy * (Ly / 2 - t / 4)])
        return P, R, (Hx, Hy), w, (Wx, Wy)

    def test_estructura(self):
        for k in ("esquinera", "viga_x", "viga_y", "interior_x", "interior_y"):
            self.assertIn(k, self.r)
        self.assertEqual(self.r["tipo"], "esquinera")

    def test_la_reaccion_va_en_el_centro_de_la_zapata(self):
        """Con 52 Tn el suelo recibe más de 90: las dos vigas empujan la zapata hacia abajo.
        El motor sumaba una sola (59)."""
        for kw in self.VARIAS:
            r = zapata_esquinera(**kw)
            z = r["esquinera"]
            _, R, H, _, _ = self.equilibrio(r, kw, False)
            self.assertAlmostEqual(z["RN"], R, places=1)
            self.assertLessEqual(R / (z["Lx"] * z["Ly"]), r["sigma_n"] * 1.001)
            _, _, H, _, _ = self.equilibrio(r, {**kw, "PL": 0}, False)      # sin la viva de la esquina
            for i, eje in enumerate("xy"):
                self.assertAlmostEqual(r["interior_" + eje]["P2ef"],
                                       kw["PD" + eje] + kw["PL" + eje] - H[i], places=1)
            _, Ru, Hu, _, _ = self.equilibrio(r, kw, True)
            self.assertAlmostEqual(z["RNU"], Ru, places=1)
            _, _, Hu, _, _ = self.equilibrio(r, {**kw, "PL": 0}, True)
            for i, eje in enumerate("xy"):
                self.assertAlmostEqual(
                    r["interior_" + eje]["P2uef"],
                    1.2 * kw["PD" + eje] + 1.6 * kw["PL" + eje] - Hu[i], places=1)

    def test_cada_viga_toma_la_excentricidad_de_la_zapata(self):
        """Las vigas de este ejemplo salían con 26.9 y 26.6 Tn·m en una zapata de 2.55×2.55
        que les pide 79.7 y 74.5: la palanca se medía con S1, no con el lado real."""
        for kw in self.VARIAS:
            r = zapata_esquinera(**kw)
            Pu, Ru, Hu, w, Wu = self.equilibrio(r, kw, True)
            for i, (eje, lado) in enumerate((("x", "Lx"), ("y", "Ly"))):
                x = np.linspace(0, r["esquinera"][lado], 20001)
                baja = Pu + Hu[1 - i] + Wu[1 - i]       # la columna y lo que trae la otra viga
                q = Ru / x[-1] - w[i]
                M = baja * np.clip(x - kw["t_esq"] / 2, 0, None) - q * x ** 2 / 2
                self.assertAlmostEqual(-r["viga_" + eje]["Mu"], M.max(), delta=0.002 * M.max())
                self.assertAlmostEqual(r["viga_" + eje]["Vu"], q * x[-1] - baja, places=1)

    def test_ningun_lado_puede_ser_5_cm_menor(self):
        for kw in self.VARIAS:
            r = zapata_esquinera(**kw)
            for lado in ("Lx", "Ly"):
                menor = {**r, "esquinera": {**r["esquinera"], lado: r["esquinera"][lado] - 0.05}}
                z = menor["esquinera"]
                R = self.equilibrio(menor, kw, False)[1]
                self.assertGreater(R / (z["Lx"] * z["Ly"]), r["sigma_n"])

    def test_la_losa_vuela_desde_la_columna_hasta_el_otro_borde(self):
        """La columna está en la esquina: el voladizo es el lado menos la columna, no la mitad.
        Corte a d (C.11.11.1.1), punzonamiento de dos caras con αs = 20 (C.11.11.2.1) y
        εt ≥ 0.004 (C.10.3.5): en los tres últimos casos mandan la columna, el peso de las
        vigas en el punzonamiento y la flexión."""
        def pasa(r, kw, h):
            z, t = r["esquinera"], kw["t_esq"]
            capas = sorted((-z[s], z[b]) for s, b in (("Lx", "barras_x"), ("Ly", "barras_y")))
            d_abajo, d_arriba, d = peraltes(h, *(barras for _, barras in capas))
            por_lado = [(-lado, d_i) for (lado, _), d_i in zip(capas, (d_abajo, d_arriba),
                                                               strict=True)]
            Pu, Ru, _, w, _ = self.equilibrio(r, kw, True)
            q, vc = Ru / (z["Lx"] * z["Ly"]), 0.75 * math.sqrt(kw["fc"] / 10.19716) * 101.9716
            corte = all(q * (lado - t - d_i) <= 0.17 * vc * d_i for lado, d_i in por_lado)
            a = t + d / 2
            punz = (Pu + sum(w) * a - q * a * a
                    <= min(0.33, 0.083 * (20 * d / (2 * a) + 2)) * vc * 2 * a * d)
            cabe = all(flexion.as_flexion(q * (lado - t) ** 2 / 2, 100, d_i * 100, kw["fc"],
                                          kw["fy"], detalle=True)["permitida"]
                       for lado, d_i in por_lado)
            return corte and punz and cabe
        medio = {**self.KW, "PD": 21, "PL": 9, "Lx": 6, "Ly": 6.5, "t_esq": 0.3, "hf": 1.0,
                 "sigma_t": 1.0}
        alturas = set()
        for kw in self.VARIAS + [
                {**self.KW, "sigma_t": 6.0},
                {**self.KW, "PD": 63, "PL": 27, "Lx": 6.5, "Ly": 6.5, "t_esq": 0.25, "sigma_t": 8.0},
                {**self.KW, "PD": 15.4, "PL": 6.6, "Lx": 11, "Ly": 11, "t_esq": 0.25, "hf": 1.0,
                 "sigma_t": 0.45},
                {**self.KW, "PD": 15.4, "PL": 6.6, "Lx": 10, "Ly": 10, "t_esq": 0.3, "hf": 1.0,
                 "sigma_t": 0.45},
                medio, {**self.KW, "PD": 15.4, "PL": 6.6, "Lx": 8, "Ly": 4, "t_esq": 0.45,
                        "hf": 1.0, "sigma_t": 1.0}]:
            r = zapata_esquinera(**kw)
            h = r["esquinera"]["h"]
            alturas.add(h)
            self.assertTrue(r["cumple_cortante"])
            self.assertTrue(pasa(r, kw, h), msg=(kw, h))
            if h > 0.40:
                self.assertFalse(pasa(r, kw, h - 0.05), msg=(kw, h))
        self.assertGreater(len(alturas), 2)
        # el punzonamiento va con el d medio: con el de la capa de arriba harían falta 50 cm
        self.assertEqual(zapata_esquinera(**medio)["esquinera"]["h"], 0.45)
        # con el tope puesto, falla solo la losa y se dice
        with patch.object(zapatas, "H_MAX_CONECTADA", 0.40):
            r = zapata_esquinera(**self.KW)
        self.assertTrue(all(r[p]["cumple_cortante"] for p in
                            ("viga_x", "viga_y", "interior_x", "interior_y")))
        self.assertFalse(r["esquinera"]["cumple_cortante"] or r["cumple_cortante"])
        self.assertIn("Losa NO CUMPLE cortante", " ".join(r["memoria"]))

    def test_el_acero_de_la_losa_va_en_su_direccion(self):
        """Las barras en X toman el voladizo en X y se reparten en todo el lado Y."""
        for kw in self.VARIAS:
            r = zapata_esquinera(**kw)
            z, t = r["esquinera"], kw["t_esq"]
            q = self.equilibrio(r, kw, True)[1] / (z["Lx"] * z["Ly"])
            d = z["h"] * 100 - 7.5 - 0.955
            for barras, lado, otro in (("barras_x", "Lx", "Ly"), ("barras_y", "Ly", "Lx")):
                Mu = q * z[otro] * (z[lado] - t) ** 2 / 2
                As = max(flexion.as_flexion(Mu, z[otro] * 100, d, 210, 4200),
                         0.0018 * z[otro] * z["h"] * 1e4)
                self.assertGreaterEqual(self.area(z[barras]) + 0.1, As, msg=(kw, barras))
                self.assertLess(self.area(z[barras]), 1.25 * As, msg=(kw, barras))

    def test_sin_solucion_con_dos_vigas_lo_dice(self):
        """100 Tn, 7.4 Tn/m² y luces de 3 m: agrandar la zapata también aleja su centro, y la
        presión no baja de la admisible. Salía 5.20×5.20 m, sin aviso."""
        r = zapata_esquinera(**{**self.KW, "PD": 70, "PL": 30, "Lx": 3.0, "Ly": 3.0, "sigma_t": 1.0})
        self.assertIs(r["cumple_presion"], False)
        self.assertIn("NO CUMPLE presión", " ".join(r["memoria"]))
        self.assertLess(r["esquinera"]["Lx"], 3.2)
        self.assertIs(self.r["cumple_presion"], True)

    def test_columnas_demasiado_juntas(self):
        with self.assertRaisesRegex(ValueError, "zapata combinada"):
            zapata_esquinera(**{**self.KW, "Lx": 0.40, "Ly": 0.40})

    def test_el_momento_de_la_columna_sube_la_presion(self):
        """Mey flexiona en X y Mex en Y; la presión sube, y el voladizo se arma con ella."""
        t, d = self.KW["t_esq"], lambda h: h * 100 - 7.5 - 0.955
        for Mex, Mey in ((6.0, 0.0), (0.0, 6.0), (4.0, 4.0)):
            r = zapata_esquinera(**self.KW, Mex=Mex, Mey=Mey)
            z = r["esquinera"]
            A, B = z["Lx"], z["Ly"]
            R = self.equilibrio(r, self.KW, False)[1]
            sube = 1 + 6 * Mey / R / A + 6 * Mex / R / B
            self.assertLessEqual(R / (A * B) * sube, r["sigma_n"] * 1.001)
            self.assertGreater(R / (A * B) * sube, r["sigma_n"] * 0.97)
            u = (1.2 * self.KW["PD"] + 1.6 * self.KW["PL"]) / (self.KW["PD"] + self.KW["PL"])
            celdas = suelo_bajo(self.equilibrio(r, self.KW, True)[1], Mex * u, Mey * u, A, B)
            for eje, barras, lado, otro in ((0, "barras_x", A, B), (1, "barras_y", B, A)):
                Mu, media = vuela(celdas, eje, t - lado / 2)[0], celdas[2].sum() / lado * (lado - t) ** 2 / 2
                self.assertGreaterEqual(Mu, 0.999 * media)
                As = flexion.as_flexion(Mu, otro * 100, d(z["h"]), 210, 4200)
                self.assertGreaterEqual(self.area(z[barras]) + 0.1, As)

    def test_la_losa_tambien_si_las_vigas_toman_el_momento(self):
        """El momento lo puede aguantar la zapata o las vigas. Con uno solo en Y, en X la presión de la
        zapata queda pareja, y manda la reacción de cuando lo toman las vigas, que es mayor."""
        k = {**self.KW, "Mex": 9.0, "sigma_t": 1.2}
        r = zapata_esquinera(**k)
        z, t, u = r["esquinera"], k["t_esq"], (1.2 * k["PD"] + 1.6 * k["PL"]) / (k["PD"] + k["PL"])
        w = [1.2 * 2.4 * r[v]["b"] * r[v]["h"] for v in ("viga_x", "viga_y")]
        Ru, Ru_M = (zapatas._equilibrio_esquina(u * (k["PD"] + k["PL"]), z["Lx"], z["Ly"], k["Lx"], k["Ly"], (t, t), *w, M)[0]
                    for M in ((0.0, 0.0), (0.0, 9.0 * u)))
        self.assertAlmostEqual(z["RNU"], Ru, delta=0.02)
        self.assertGreater(Ru_M, 1.02 * Ru)
        dice = float(re.search(r"corte X: Vu (\d+\.\d)", " ".join(r["memoria"])).group(1))
        d = peraltes(z["h"], z["barras_x"], z["barras_y"])
        justo = [Ru_M / z["Lx"] * (z["Lx"] - t - x) for x in d[:2]]             # abajo o arriba, según el voladizo
        self.assertLess(min(abs(dice - v) for v in justo), 0.1)

    def test_malla_minima_tambien_arriba(self):
        """La losa vuela hacia un solo lado de cada viga: sin acero arriba, las tuerce."""
        for kw in self.VARIAS:
            r = zapata_esquinera(**kw)
            z = r["esquinera"]
            for barras, ancho in (("barras_sup_x", z["Ly"]), ("barras_sup_y", z["Lx"])):
                self.assertGreaterEqual(self.area(z[barras]) + 0.1, 0.0018 * ancho * z["h"] * 1e4)
                self.assertIn(z[barras], " ".join(r["memoria"]))

    def test_la_viga_crece_hasta_que_alcanza(self):
        """La sección de arranque, L/7 × P/(31·L), es para una sola viga. Arranca del ancho de
        la columna, porque va sobre el lindero, y el alto llega a ln/4 (C.21.5.1.2)."""
        for kw in self.VARIAS:
            r = zapata_esquinera(**kw)
            for eje in "xy":
                v = r["viga_" + eje]
                self.assertTrue(v["cabe"] and v["cumple_flexion"] and v["cumple_cortante"], msg=kw)
                self.assertLessEqual(v["h"], (kw["L" + eje] - kw["t_esq"]) / 4)
                if v["b"] > kw["t_esq"] + 0.001:            # se ensancha cuando el alto no da más
                    self.assertTrue(v["h"] >= 2 * v["b"] - 0.101
                                    or v["h"] + 0.05 > (kw["L" + eje] - kw["t_esq"]) / 4)
        self.assertEqual(zapatas._seccion_viga(52, 5.0, 4.6), (0.35, 0.75))
        self.assertEqual((self.r["viga_x"]["b"], self.r["viga_x"]["h"]), (0.40, 0.80))

    def test_dice_en_que_direccion_no_alcanza_la_viga(self):
        """C.7.6.1 y C.10.3.5. Las vigas dejan de crecer en ln/4 de alto y cuadradas."""
        mucha = {**self.KW, "PD": 98, "PL": 42, "t_esq": 0.5, "sigma_t": 4, "PDx": 150, "PDy": 150}
        for Lx, Ly, fallan in ((6.0, 3.5, "Y"), (3.5, 6.0, "X")):
            r = zapata_esquinera(**{**mucha, "Lx": Lx, "Ly": Ly})
            avisos = [p[len("Dirección ")] for p in r["memoria"]
                      if p.startswith("Dirección") and "⚠" in p]
            self.assertEqual("".join(avisos), fallan)

    def test_mas_carga_mas_zapata(self):
        grande = zapata_esquinera(**{**self.KW, "PD": 70, "PL": 20})
        self.assertGreater(grande["esquinera"]["Lx"] * grande["esquinera"]["Ly"],
                           self.r["esquinera"]["Lx"] * self.r["esquinera"]["Ly"])


class TestLaVecinaTieneQueSujetarLaViga(unittest.TestCase):
    """La viga de conexión levanta a la columna interior. Si esa columna no pesa lo que hace
    falta, la zapata del lindero se vuelca, y salía una interior de 1.00×1.00 «que cumple»."""

    def test_conectada(self):
        kw = dict(L=4.0, t1=0.4, t2=0.4, sigma_t=2.0, hf=1.2, gamma_m=1.8)
        r = zapata_conectada(100, 40, 8, 2, **kw)
        self.assertLess(r["interior"]["P2ef"], 0)
        for d in (r, r["interior"]):
            self.assertIs(d["sin_despegue"], False)
            self.assertIs(d["cumple_presion"], False)
        self.assertIn("levanta", " ".join(r["memoria"]))
        r = zapata_conectada(100, 40, 80, 20, **kw)
        self.assertTrue(r["sin_despegue"] and r["cumple_presion"])
        self.assertNotIn("levanta", " ".join(r["memoria"]))

    def test_esquinera(self):
        for liviana in ("x", "y"):
            r = zapata_esquinera(**{**TestEsquinera.KW, "PD" + liviana: 6, "PL" + liviana: 2})
            self.assertLess(r["interior_" + liviana]["P2ef"], 0)
            self.assertIs(r["sin_despegue"], False)
            self.assertIs(r["cumple_presion"], False)


class TestConectadaMomento(unittest.TestCase):
    """Momento de columna en medianera: agranda las zapatas; viga intacta."""

    KW = dict(PD1=70, PL1=26, PD2=120, PL2=45, L=6.2, t1=0.5, t2=0.5,
              sigma_t=3.5, hf=1.5, gamma_m=2.0, fc=210, fy=4200, s_piso=0.4)

    def test_sin_momento_identico(self):                 # regresión
        a = zapata_conectada(**self.KW)
        b = zapata_conectada(**self.KW, M1x=0, M1y=0, M2x=0, M2y=0)
        self.assertEqual(a["exterior"]["T1"], b["exterior"]["T1"])
        self.assertEqual(a["interior"]["B"], b["interior"]["B"])
        self.assertEqual(a["viga"]["Mu"], b["viga"]["Mu"])   # viga NO cambia
        self.assertTrue(b["sin_despegue"])

    def test_momento_interior_agranda(self):
        base = zapata_conectada(**self.KW)
        con = zapata_conectada(**self.KW, M2x=40, M2y=20)
        self.assertGreaterEqual(con["interior"]["B"], base["interior"]["B"])
        self.assertTrue(con["interior"]["sin_despegue"])
        self.assertEqual(con["viga"]["Mu"], base["viga"]["Mu"])   # viga intacta

    def test_momento_exterior_agranda(self):
        base = zapata_conectada(**self.KW)
        con = zapata_conectada(**self.KW, M1x=40, M1y=20)
        self.assertGreaterEqual(con["exterior"]["T1"], base["exterior"]["T1"])


class TestElSueloDeUnLado(unittest.TestCase):
    """C.15.4.1: el momento es el de todo el suelo que queda de un lado de la cara de la columna, y no el
    de la presión de la punta puesta en toda la zapata, que con momento pedía acero de más."""

    def test_a_mano(self):
        """Zapata de 2×3 con 60 Tn y 15 Tn·m en Y: la presión va de 5 a 15 Tn/m². Desde y = 0.3, a 1.2 de
        la punta, con 11 en la cara: 2·(11·1.2²/2 + 4·1.2²/3). A 0.4 más allá quedan 0.8, de 12.33 a 15."""
        plano = zapatas._plano_presion(60.0, 15.0, 0.0, 2.0, 3.0)
        Mu, Vu = zapatas._voladizo(60.0, plano, (2.0, 3.0), 1, 0.3, 40.0)
        self.assertAlmostEqual(Mu, 2 * (11 * 0.72 + 4 * 0.48), places=9)
        self.assertAlmostEqual(Vu, 2 * 0.8 * (37 / 3 + 15) / 2, places=9)
        # en la otra dirección la carga es la misma en todo el ancho
        self.assertAlmostEqual(zapatas._voladizo(60.0, plano, (2.0, 3.0), 0, 0.2)[0], 30 * 0.8 ** 2 / 2, places=9)
        # si vuelca va toda en la punta
        self.assertEqual(zapatas._voladizo(60.0, None, (2.0, 3.0), 1, 0.3), (72.0, 60.0))

    def test_la_interior(self):
        """La parrilla es igual en los dos sentidos: va para el que más carga, cada uno desde su cara."""
        k = dict(PD1=30.0, PL1=10.0, PD2=80.0, PL2=30.0, L=5.0, t1=0.4, sigma_t=2.0, hf=1.2, gamma_m=1.8)
        for t2, Mx, My in ((0.4, 20.0, 0.0), (0.4, 0.0, 20.0), (0.4, 8.0, 14.0), ((0.8, 0.3), 12.0, 0.0),
                           ((0.8, 0.3), 0.0, 30.0)):
            r = zapata_conectada(**k, t2=t2, M2x=Mx, M2y=My)
            i, u, t = r["interior"], r["interior"]["P2uef"] / r["interior"]["P2ef"], zapatas._lados(t2)
            celdas = suelo_bajo(i["P2uef"], Mx * u, My * u, i["B"], i["B"])
            Mu = [vuela(celdas, eje, t[eje] / 2)[0] for eje in (0, 1)]
            self.assertAlmostEqual(i["Mu"], max(Mu), delta=0.002 * max(Mu) + 0.01, msg=(t2, Mx, My))
            self.assertGreater(max(Mu), 1.05 * min(Mu))
            d = 100 * peraltes(i["h"], i["barras"], i["barras"])[1]
            self.assertAlmostEqual(i["As"], max(flexion.as_flexion(i["Mu"], i["B"] * 100, d, 210, 4200),
                                                0.0018 * i["B"] * i["h"] * 1e4), delta=0.03)

    def test_la_exterior_con_lo_que_trae_la_viga(self):
        """Si la viga toma el momento que va a lo largo de ella, la reacción sube M/brazo, pareja."""
        r = zapata_conectada(45.0, 15.0, 90.0, 30.0, L=5.0, t1=0.4, t2=0.4, sigma_t=2.0, hf=1.2, gamma_m=1.8, M1y=12.0)
        e, u = r["exterior"], (1.2 * 45 + 1.6 * 15) / 60
        lv, brazo = (e["T1"] - 0.4) / 2, 5.0 - (e["S1"] - 0.4) / 2
        self.assertAlmostEqual(e["Mu"], (e["RNU"] + 12 * u / brazo) / e["T1"] * lv ** 2 / 2, delta=0.02)
        self.assertGreater(12 * u / brazo, 0.03 * e["RNU"])


class TestLaLosaDeLaExterior(unittest.TestCase):
    """La zapata del lindero, contra una cuenta aparte en kN, m y MPa. x va desde el lindero a
    lo largo de la viga (S1); y, a lo largo del lindero (T1), desde el eje de la viga."""

    G = 9.80665
    SUELO = dict(hf=1.0, gamma_m=1.8, t2=0.4)

    def _cuenta(self, k, r, h):
        """(demanda, resistencia) de cada corte de la losa con peralte h: a través de T1, a lo
        largo de la viga y punzonamiento de borde. Las demandas en T1, con la presión lineal
        que da el momento que carga un lado de T1."""
        e, v, t1 = r["exterior"], r["viga"], k["t1"]
        ts, t = t1 if isinstance(t1, tuple) else (t1, t1)        # a lo largo de la viga y del lindero
        S, T = e["S1"], e["T1"]
        d_T, d_S, d = peraltes(h, e["barras"], e["barras_transv"])
        raiz = math.sqrt(k["fc"] / 10.197162)
        P, Pu = k["PD1"] + k["PL1"], (1.2 * k["PD1"] + 1.6 * k["PL1"]) * self.G
        w = 1.2 * 2.4 * v["b"] * v["h"] * self.G
        q0 = e["RNU"] * self.G / (S * T)
        g = 12 * k.get("M1x", 0) * Pu / P / (S * T ** 3)         # q = q0 + g·y
        y = min(t / 2 + d_T, T / 2)
        corte = {"a través": (S * (q0 * (T / 2 - y) + g * (T ** 2 / 4 - y ** 2) / 2),
                              0.75 * 0.17 * raiz * S * d_T * 1000),
                 "a lo largo": (abs(Pu - (q0 * T - w) * (ts + d_S)) if ts + d_S < S else 0.0,
                                0.75 * 0.17 * raiz * T * d_S * 1000)}
        a, b = min(ts + d / 2, S), min(t + d, T)
        bo = 2 * a * (b < T) + b * (a < S)            # las caras que caen dentro de la zapata
        vc = min(0.17 * (1 + 2 * min(ts, t) / max(ts, t)), 0.083 * (30 * d / bo + 2), 0.33) * raiz   # C.11.11.2.1
        # M1x gira la sección alrededor del eje de la viga (C.11.11.7)
        J = 2 * a * d * (b / 2) ** 2 + d * b ** 3 / 12 + b * d ** 3 / 12
        gamma_v = 1 - 1 / (1 + 2 / 3 * math.sqrt(b / a))
        giro = gamma_v * k.get("M1x", 0) * Pu / P * (b / 2) / J * bo * d
        corte["punzonamiento"] = (Pu + w * (ts + d / 2) - q0 * a * b + giro, 0.75 * vc * bo * d * 1000)
        return corte

    def _pasa(self, **k):
        """La zapata pasa los tres cortes y la memoria trae las mismas cifras."""
        k = dict(self.SUELO, **k)
        r = zapata_conectada(**k)
        h = r["exterior"]["h"]
        self.assertTrue(r["exterior"]["cumple_cortante"] and r["cumple_cortante"])
        dice = re.findall(r"Vu (\d+\.\d) ≤ φVc (\d+\.\d)",
                          [m for m in r["memoria"] if m.startswith("Z.ext: volado")][0])
        for (corte, (Vu, phiVc)), (vu, vc) in zip(self._cuenta(k, r, h).items(), dice,
                                                  strict=True):
            self.assertLessEqual(Vu, phiVc * 1.002, msg=(corte, h))
            self.assertAlmostEqual(float(vc), phiVc / self.G, delta=0.06 + phiVc * 2e-4)
            if corte != "a través" or not k.get("M1x"):
                self.assertAlmostEqual(float(vu), Vu / self.G, delta=0.06)
        return k, r, h

    def _alcanza_justo(self, manda, **k):
        """Además, con 5 cm menos no pasa el que `manda`."""
        k, r, h = self._pasa(**k)
        Vu, phiVc = self._cuenta(k, r, h - 0.05)[manda]
        self.assertGreater(Vu, phiVc, msg=(manda, h))
        return r

    BLANDO = dict(PD1=54.0, PL1=36.0, PD2=64.8, PL2=43.2, L=6.0, t1=0.3, sigma_t=1.0, fc=280.0)

    def test_punzonamiento_de_la_columna_del_lindero(self):
        """C.11.11.1.2: con h = 0.45 bajaban 1173 kN y resistían 773."""
        self._alcanza_justo("punzonamiento", **self.BLANDO)

    def test_el_momento_de_la_columna_carga_mas_un_lado(self):
        """Con M1x la presión no es uniforme en T1: la losa se diseñaba con la media. A 0.40
        llegaban 237 kN al corte y resistían 210."""
        k = dict(PD1=45.0, PL1=15.0, PD2=90.0, PL2=30.0, L=4.5, t1=0.6, sigma_t=3.0, fc=210.0)
        r = self._alcanza_justo("a través", **k, M1x=4.8)
        e = r["exterior"]
        S, T, lv = e["S1"], e["T1"], (e["T1"] - 0.6) / 2
        q0, g = e["RNU"] / (S * T), 12 * 4.8 * 78 / 60 / (S * T ** 3)
        Mu = S * (q0 * lv ** 2 / 2 + g * (0.3 * lv ** 2 / 2 + lv ** 3 / 3))
        self.assertAlmostEqual(e["Mu"], Mu, delta=0.01)
        d = 100 * peraltes(e["h"], e["barras"], e["barras_transv"])[0]
        self.assertAlmostEqual(e["As"], max(flexion.as_flexion(e["Mu"], S * 100, d, 210, 4200),
                                            0.0018 * S * e["h"] * 1e4), delta=0.02)

    def test_con_la_columna_rectangular(self):
        """Los tres cortes con los lados de verdad, y los de las dos posiciones."""
        for t1 in ((0.30, 0.90), (0.90, 0.30), (0.40, 1.20)):
            self._pasa(PD1=60.0, PL1=20.0, PD2=90.0, PL2=30.0, L=5.0, t1=t1, sigma_t=2.0, fc=210.0, M1x=6.0)
        self._pasa(PD1=75.0, PL1=25.0, PD2=90.0, PL2=30.0, L=6.0, t1=(0.4, 0.9), sigma_t=3.0, fc=210.0, S1=3.0)

    def test_corte_a_lo_largo_de_la_viga_si_s1_viene_dado(self):
        """S1 = 3.00 y T1 angosto: a d de la columna bajan casi 1000 kN. Con la S1 que elige
        el motor este corte nunca manda."""
        self._alcanza_justo("a lo largo", PD1=75.0, PL1=25.0, PD2=90.0, PL2=30.0, L=6.0,
                            t1=0.4, sigma_t=3.0, fc=210.0, S1=3.0)

    def test_columnas_grandes_para_su_zapata(self):
        """Con 0.60 en una S1 de 0.70, la cara del frente cae fuera de la zapata y quedan dos.
        Con 1.50 el perímetro es largo y manda el αs = 30 de borde."""
        k, r, h = self._pasa(PD1=16.0, PL1=7.0, PD2=30.0, PL2=10.0, L=6.0, t1=0.6, sigma_t=3.0,
                             fc=210.0)
        e = r["exterior"]
        self.assertLess(e["S1"], 0.6 + peraltes(h, e["barras"], e["barras_transv"])[2] / 2)
        k, r, h = self._pasa(PD1=60.0, PL1=20.0, PD2=80.0, PL2=30.0, L=8.0, t1=1.5, sigma_t=1.0,
                             fc=210.0)
        d = h - 0.09
        self.assertLess(30 * d / (4.5 + 2 * d), 1.95)

    def test_si_el_tope_no_alcanza_se_dice(self):
        with patch.object(zapatas, "H_MAX_CONECTADA", 0.45):
            r = zapata_conectada(**self.SUELO, **self.BLANDO)
        self.assertFalse(r["exterior"]["cumple_cortante"] or r["cumple_cortante"])
        self.assertTrue(r["interior"]["cumple_cortante"] and r["viga"]["cumple_cortante"])
        texto = " ".join(r["memoria"])
        self.assertIn("⚠ Z.ext NO CUMPLE cortante", texto)
        for Vu, signo, phiVc in re.findall(r"Vu (\d+\.\d) ([≤>]) φVc (\d+\.\d)", texto):
            self.assertEqual(signo, "≤" if float(Vu) <= float(phiVc) else ">")


class TestLasZapatasCabenEntreLasColumnas(unittest.TestCase):
    SUELO = dict(hf=1.0, gamma_m=1.8)

    def test_si_se_montan_se_dice(self):
        """Columnas a 2.50 m con 60 y 72 Tn en suelo de 1 kg/cm²: cada zapata pasa por su
        lado, pero la exterior llega a 1.95 de su columna y la interior arranca a 1.35."""
        r = zapata_conectada(42.0, 18.0, 50.4, 21.6, L=2.5, t1=0.4, t2=0.4, sigma_t=1.0,
                             **self.SUELO)
        e, i = r["exterior"], r["interior"]
        monta = e["S1"] - 0.2 + i["B"] / 2 - 2.5
        self.assertGreater(monta, 0.5)
        self.assertAlmostEqual(r["solape"], monta, places=2)
        self.assertTrue(r["cumple_presion"] and r["cumple_cortante"] and r["cumple_flexion"]
                        and r["viga"]["cabe"])
        self.assertFalse(r["cumple_todo"])
        self.assertIn(f"⚠ Las zapatas se montan {monta:.2f} m", " ".join(r["memoria"]))

    def test_si_caben_no_se_dice(self):
        r = zapata_conectada(**HOJA)
        self.assertEqual(r["solape"], 0.0)
        self.assertTrue(r["cumple_todo"])
        self.assertNotIn("se montan", " ".join(r["memoria"]))

    def test_la_esquinera_con_cada_vecina(self):
        """La vecina cerca y cargada: a 3 m una zapata de más de 3."""
        base = dict(TestEsquinera.KW, PDx=60, PLx=25, PDy=60, PLy=25)
        self.assertEqual(zapata_esquinera(**base)["solape"], 0.0)
        for cerca, k, lado in (("Lx", "interior_x", "Lx"), ("Ly", "interior_y", "Ly")):
            with self.subTest(cerca=cerca):
                kw = dict(base, sigma_t=1.5, **{cerca: 3.2}, **{"PD" + cerca[1]: 130.0})
                r = zapata_esquinera(**kw)
                monta = r["esquinera"][lado] - 0.2 + r[k]["B"] / 2 - 3.2
                self.assertGreater(monta, 0.2)
                self.assertAlmostEqual(r["solape"], monta, places=2)
                self.assertFalse(r["cumple_todo"])
                self.assertIn(f"⚠ La zapata de la esquina y la vecina {cerca[1].upper()} se montan "
                              f"{monta:.2f} m", " ".join(r["memoria"]))
        r = zapata_esquinera(28, 12, 126, 54, 3.0, 0.3, 84, 36, 3.0, 0.3, 0.3, 2.0, 1.0, 1.8)
        en_x, en_y = (r["esquinera"][lado] - 0.15 + r[k]["B"] / 2 - 3.0
                      for lado, k in (("Lx", "interior_x"), ("Ly", "interior_y")))
        self.assertGreater(en_x, en_y)
        self.assertGreater(en_y, 0.05)
        self.assertAlmostEqual(r["solape"], en_x, places=2)     # la peor de las dos

    def test_la_exterior_no_llega_a_la_otra_columna(self):
        """Con 200 Tn a 1.50 m el centro de la exterior caía bajo la otra columna: sin palanca,
        la reacción salía de miles de toneladas o dividía por cero."""
        for P, L, t1, t2, m in ((200.0, 1.5, 0.3, 0.3, 0.0), (140.0, 1.5, 0.5, 0.6, 0.0),
                                (90.0, 2.0, 0.3, 0.6, 7.0)):
            r = zapata_conectada(0.7 * P, 0.3 * P, P, 0.4 * P, L=L, t1=t1, t2=t2, sigma_t=1.0,
                                 M1x=m, M1y=m, **self.SUELO)
            e = r["exterior"]
            self.assertLessEqual(e["S1"], L + (t1 - t2) / 2 + 1e-9)
            self.assertLess(e["RN"], 2 * P + 10)
            self.assertFalse(r["cumple_todo"])

    def test_datos_imposibles(self):
        k = dict(L=5.0, t1=0.4, t2=0.4, sigma_t=2.0, **self.SUELO)
        for cambio, dice in ((dict(L=0.4), "usar zapata combinada"), (dict(S1=5.1), "S1"),
                             (dict(S1=0.35), "S1"), (dict(sigma_t=0.2), "ni el relleno"),
                             (dict(hf=11.0), "ni el relleno")):
            with self.subTest(cambio=cambio), self.assertRaisesRegex(ValueError, dice):
                zapata_conectada(20.0, 10.0, 30.0, 15.0, **dict(k, **cambio))
        zapata_conectada(20.0, 10.0, 30.0, 15.0, **dict(k, S1=0.4))
        for sigma_t in (0.2, 0.22):                             # σn = −0.2 y 0
            with self.assertRaisesRegex(ValueError, "ni el relleno"):
                zapata_aislada(30.0, 10.0, sigma_t=sigma_t, **self.SUELO)
            with self.assertRaisesRegex(ValueError, "ni el relleno"):
                zapata_esquinera(**dict(TestEsquinera.KW, sigma_t=sigma_t, hf=1.0, gamma_m=1.8))

    def test_la_columna_que_tira_hacia_arriba(self):
        with self.assertRaisesRegex(ValueError, "hacia arriba"):
            zapata_aislada(-5.0, 2.0, sigma_t=2.0, **self.SUELO)
        with self.assertRaisesRegex(ValueError, "hacia arriba"):
            zapata_conectada(-5.0, 2.0, 30.0, 15.0, L=5.0, t1=0.4, t2=0.4, sigma_t=2.0,
                             **self.SUELO)
        with self.assertRaisesRegex(ValueError, "hacia arriba"):
            zapata_esquinera(**dict(TestEsquinera.KW, PD=-15.0, PL=1.0))
        self.assertEqual(zapata_aislada(0.0, 0.0, sigma_t=2.0, **self.SUELO)["B"], 0.80)

    def test_ninguna_zapata_es_menor_que_su_columna(self):
        """Y a los dos lados le quedan los 22.5 cm del gancho. Hacia adentro del lote, a lo largo de
        la viga, la que trabaja es la viga."""
        c = zapata_conectada(1.4, 0.6, 1.7, 0.7, L=6.0, t1=0.62, t2=1.22, sigma_t=3.0,
                             **self.SUELO)
        self.assertEqual((c["exterior"]["S1"], c["exterior"]["T1"], c["interior"]["B"]),
                         (0.65, 1.10, 1.70))
        for t1, t2 in ((1.0, 0.4), (0.4, 1.0)):
            a = zapata_aislada(5.0, 2.0, sigma_t=3.0, t1=t1, t2=t2, **self.SUELO)
            self.assertEqual((a["Bx"], a["By"]), (1.45, 1.45))


class TestElTanteoLlegaHastaElFinal(unittest.TestCase):
    """Decir «no cumple presión» es decir que ninguna zapata de hasta 6 m pasa. Las tres se
    rendían antes: la aislada y la exterior, cuando un lado llegaba a 6 m aunque el otro
    pudiera crecer; la de esquina, en el primer paso que no mejoraba."""

    def presion(self, P, Mx, My, Bx, By):
        """σmax con toda la zapata comprimida; infinita si se despega."""
        f = 6 * (abs(My) / P / Bx + abs(Mx) / P / By)
        return P / (Bx * By) * (1 + f) if f <= 1.0001 else math.inf

    def test_aislada(self):
        for P, Mx, My, s in ((40.0, 12.0, 24.0, 3.0), (10.0, 1.0, 6.0, 12.0), (20.0, 15.0, 3.0, 6.0)):
            r = zapata_aislada(0.8 * P, 0.2 * P, s, 1.2, 1.8, 0.3, 0.3, Mx=Mx, My=My)
            self.assertTrue(r["cumple_presion"], (P, Mx, My, r["Bx"], r["By"]))
            self.assertLessEqual(max(r["Bx"], r["By"]), 6.0)
            self.assertLessEqual(self.presion(P, Mx, My, r["Bx"], r["By"]), r["sigma_n"] + 0.01)

    def test_exterior_de_la_conectada(self):
        """El lado a lo largo de la viga no pasa de la cara de la otra columna (4 m)."""
        for P, M1x, M1y, s in ((10.0, 9.0, 1.0, 6.0), (20.0, 12.0, 2.0, 6.0), (20.0, 14.0, 9.0, 6.0)):
            c = zapata_conectada(0.8 * P, 0.2 * P, 5 * P, P, 4.0, 0.3, 0.3, s, 1.2, 1.8,
                                 M1x=M1x, M1y=M1y)
            e = c["exterior"]
            self.assertTrue(e["cumple_presion"], (P, M1x, M1y, e["S1"], e["T1"]))
            self.assertLessEqual(e["S1"], 4.0)
            self.assertLessEqual(e["T1"], 6.0)
            self.assertLessEqual(self.presion(e["RN"], M1x, M1y, e["S1"], e["T1"]), c["sigma_n"] + 0.01)

    def test_esquinera_con_despegue_parcial(self):
        """Arrancaba en 0.80×0.80, ahí volcaba, y no probaba más. En los dos últimos el primer
        paso no mejora y hay que seguir."""
        for P, L, M, s in ((20.0, (7.0, 4.0), (12.0, 12.0), 3.0), (10.0, (7.0, 7.0), (9.0, 0.0), 3.0),
                           (20.0, (5.0, 4.0), (18.0, 0.0), 3.0), (20.0, (5.0, 5.0), (14.0, 14.0), 12.0),
                           (20.0, (5.0, 7.0), (24.0, 24.0), 6.0), (20.0, (7.0, 5.0), (18.0, 18.0), 6.0)):
            r = zapata_esquinera(0.8 * P, 0.2 * P, 6 * P, 2 * P, L[0], 0.4, 6 * P, 2 * P, L[1], 0.4,
                                 0.4, s, 1.2, 1.8, Mex=M[0], Mey=M[1], factor_sismo=1.33,
                                 permite_despegue=True)
            e = r["esquinera"]
            self.assertTrue(e["cumple_presion"], (P, L, M, e["Lx"], e["Ly"]))
            self.assertGreaterEqual(e["contacto"], 0.5)

    def test_mejor_suelo_nunca_pide_mas_zapata(self):
        def aislada(s, M, k):
            r = zapata_aislada(16, 4, s, 1.2, 1.8, 0.3, 0.3, Mx=M, My=0.6 * M, **k)
            return r["cumple_presion"], r["Bx"] * r["By"]

        def conectada(s, M, k):
            r = zapata_conectada(16, 4, 100, 20, 5.0, 0.3, 0.3, s, 1.2, 1.8, M1x=M, M1y=0.6 * M, **k)
            return r["exterior"]["cumple_presion"], r["exterior"]["S1"] * r["exterior"]["T1"]

        def esquinera(s, M, k):
            r = zapata_esquinera(16, 4, 100, 20, 5.0, 0.3, 100, 20, 5.0, 0.3, 0.3, s, 1.2, 1.8,
                                 Mex=M, Mey=0.6 * M, **k)
            return r["esquinera"]["cumple_presion"], r["esquinera"]["Lx"] * r["esquinera"]["Ly"]
        for funcion in (aislada, conectada, esquinera):
            for M in (3.0, 8.0, 12.0):
                for k in ({}, dict(factor_sismo=1.33, permite_despegue=True)):
                    paso, area = False, math.inf
                    for s in (1.0, 1.5, 2.5, 4.0, 8.0, 15.0):
                        cumple, a = funcion(s, M, k)
                        caso = (funcion.__name__, M, s, bool(k))
                        self.assertTrue(cumple or not paso, caso)
                        if cumple:
                            self.assertLessEqual(a, 1.03 * area, caso)
                            paso, area = True, a
                    self.assertTrue(paso, caso)

    def test_si_ninguna_pasa_llega_al_tope_en_los_dos_lados(self):
        r = zapata_aislada(8, 2, 3.0, 1.2, 1.8, 0.3, 0.3, Mx=60, My=60)
        self.assertEqual((r["Bx"], r["By"], r["cumple_presion"]), (6.0, 6.0, False))
        e = zapata_conectada(8, 2, 100, 20, 4.0, 0.3, 0.3, 3.0, 1.2, 1.8, M1x=60, M1y=60)["exterior"]
        self.assertEqual((e["S1"], e["T1"], e["cumple_presion"]), (4.0, 6.0, False))
        e = zapata_esquinera(3, 1, 90, 30, 20.0, 0.4, 95, 32, 20.0, 0.4, 0.4, 2.0, 1.2, 1.8,
                             Mex=40)["esquinera"]
        self.assertEqual((e["Lx"], e["Ly"], e["cumple_presion"]), (6.0, 6.0, False))

    def test_la_esquinera_que_no_pasa_entrega_la_que_menos_usa(self):
        k = dict(PD=120, PL=30, PDx=600, PLx=60, Lx=5.0, t_x=0.4, PDy=600, PLy=60, Ly=5.0, t_y=0.4,
                 t_esq=0.4, sigma_t=1.0, hf=1.2, gamma_m=1.8)
        r = zapata_esquinera(**k)
        e, w = r["esquinera"], [r[v]["b"] * r[v]["h"] * 2.4 for v in ("viga_x", "viga_y")]
        self.assertFalse(e["cumple_presion"])

        def usa(A, B):
            return zapatas._equilibrio_esquina(150, A, B, 5.0, 5.0, (0.4, 0.4), *w)[0] / A / B
        for dA, dB in ((0.05, 0), (0, 0.05), (-0.05, 0), (0, -0.05), (0.3, 0.3), (-0.3, -0.3)):
            self.assertGreater(usa(e["Lx"] + dA, e["Ly"] + dB), usa(e["Lx"], e["Ly"]))


class TestCumpleTodo(unittest.TestCase):
    """Un solo dato para saber si la zapata sirve."""

    def test_es_la_suma_de_los_chequeos(self):
        casos = [(zapata_aislada, dict(PD=30.0, PL=20.0, sigma_t=2.0, hf=1.0, gamma_m=1.8), None),
                 (zapata_conectada, HOJA, None), (zapata_esquinera, TestEsquinera.KW, None),
                 (zapata_aislada, TestPeralteQueNoAlcanza.NO_DA, "cumple_cortante"),
                 (zapata_aislada, dict(PD=5.0, PL=0.0, sigma_t=1.0, hf=1.0, gamma_m=1.8, Mx=60.0),
                  "cumple_presion"),
                 (zapata_conectada, dict(TestLaFlexionTambienDecide.ALTA, t1=0.3, t2=0.3,
                                         sigma_t=10), "cumple_flexion")]
        for funcion, k, falla in casos:
            with self.subTest(funcion=funcion.__name__, falla=falla):
                r = funcion(**k)
                self.assertEqual(r["cumple_todo"], falla is None)
                if falla:
                    self.assertFalse(r[falla])

    def test_uno_solo_que_falle_alcanza(self):
        pasa = dict(cumple_presion=True, cumple_cortante=True, cumple_flexion=True,
                    cumple_arranques=True, solape=0.0)
        ancla, corta = dict(forma="con gancho"), dict(forma="no alcanza")
        si, no = dict(cabe=True, anclaje=ancla), dict(cabe=False, anclaje=ancla)
        self.assertTrue(zapatas._cumple_todo(pasa, si, si))
        self.assertTrue(zapatas._cumple_todo({**pasa, "cumple_arranques": None}, si, si))
        for falla in (dict(cumple_presion=False), dict(cumple_cortante=False),
                      dict(cumple_flexion=False), dict(cumple_arranques=False), dict(solape=0.01)):
            self.assertFalse(zapatas._cumple_todo(dict(pasa, **falla), si, si), msg=falla)
        self.assertFalse(zapatas._cumple_todo(pasa, si, no))
        self.assertFalse(zapatas._cumple_todo(pasa, no, si))
        self.assertFalse(zapatas._cumple_todo(pasa, si, dict(cabe=True, anclaje=corta)))

    def test_la_aislada_que_solo_falla_por_flexion(self):
        capa = zapatas._capa
        with patch.object(zapatas, "_capa", lambda *a: {**capa(*a), "permitida": False}):
            a = zapata_aislada(30.0, 20.0, sigma_t=2.0, hf=1.0, gamma_m=1.8)
        self.assertTrue(a["cumple_presion"] and a["cumple_cortante"])
        self.assertFalse(a["cumple_todo"])

    def test_la_esquinera_mira_sus_dos_vigas(self):
        """60 Tn con las vecinas a 3 y 6 m: en la viga corta no entran las barras. Las vecinas también
        pesan 60, y con sus 50 de muerta sujetan la viga aunque les falte la viva."""
        P, V = (42.0, 18.0), (50.0, 10.0)
        for Lx, Ly, corta in ((3.0, 6.0, "viga_x"), (6.0, 3.0, "viga_y")):
            with self.subTest(corta=corta):
                r = zapata_esquinera(*P, *V, Lx, 0.5, *V, Ly, 0.5, 0.5, 2.0, 1.0, 1.8)
                self.assertTrue(r["cumple_presion"] and r["cumple_cortante"]
                                and r["cumple_flexion"] and r["solape"] == 0)
                self.assertEqual([k for k in ("viga_x", "viga_y") if not r[k]["cabe"]], [corta])
                self.assertFalse(r["cumple_todo"])

    def test_cuenta_que_las_barras_de_la_viga_entren(self):
        """V45x65 con poco acero: pasa todo, pero las barras no entran en una capa."""
        k = dict(PD1=42.0, PL1=18.0, PD2=50.4, PL2=21.6, L=4.5, t1=0.3, t2=0.3, sigma_t=1.0,
                 hf=1.0, gamma_m=1.8, M1x=4.8, M1y=4.8, b_viga=0.45, h_viga=0.65)
        r = zapata_conectada(**k)
        self.assertFalse(r["viga"]["cabe"])
        self.assertTrue(r["cumple_presion"] and r["cumple_cortante"] and r["cumple_flexion"])
        self.assertEqual(r["solape"], 0.0)
        self.assertFalse(r["cumple_todo"])


DB = {3: 0.0095, 4: 0.0127, 5: 0.0159, 6: 0.0191, 7: 0.0222, 8: 0.0254}


def suelo_bajo(P, Mx, My, Bx, By, n=300):
    """(x, y, fuerza) de n×n celdas bajo la zapata, desde su centro. El suelo no tira: las celdas que
    darían tracción se sueltan y se vuelve a repartir. Mx empuja hacia +y, y My hacia +x."""
    x, y = (v.ravel() for v in np.meshgrid(((np.arange(n) + 0.5) / n - 0.5) * Bx, ((np.arange(n) + 0.5) / n - 0.5) * By))
    base, apoya = np.stack([np.ones(n * n), x, y]), np.ones(n * n, bool)
    for _ in range(80):
        q = np.linalg.solve(base[:, apoya] @ base[:, apoya].T, [P, abs(My), abs(Mx)]) @ base
        if (apoya == (q > 0)).all():
            break
        apoya = q > 0
    return x, y, np.where(apoya, q, 0.0)


def vuela(celdas, eje, cara, d=0.0):
    """(Mu en la cara, Vu a d de ella) con el suelo que queda más allá (C.15.4.1). `eje`: 0 = X, 1 = Y."""
    s, f = celdas[eje], celdas[2]
    return (f * np.maximum(s - cara, 0)).sum(), f[s > cara + d].sum()


def peraltes(h, abajo, arriba):
    """(d de la capa de abajo, de la de arriba y el medio) [m] de una parrilla con esas barras,
    a 7.5 cm del suelo."""
    uno, dos = (DB[int(re.search(r"#(\d+)", barras).group(1))] for barras in (abajo, arriba))
    d_abajo, d_arriba = h - 0.075 - uno / 2, h - 0.075 - uno - dos / 2
    return d_abajo, d_arriba, (d_abajo + d_arriba) / 2


class TestCadaCapaConSuPeralte(unittest.TestCase):
    """La capa de arriba se apoya en la de abajo: su d baja un diámetro. Las dos se calculaban
    con el d de abajo y a la de arriba le faltaba hasta el 9 %."""

    SUELO = dict(hf=1.0, gamma_m=1.8)

    def _momento(self, barras, b, d, fc):
        n, num = map(int, re.match(r"(\d+)Ø.*#(\d+)", barras).groups())
        As = n * TestSeparacionDeLaParrilla.AREA[num]
        return 0.9 * As * 42 * (d - As * 42 / (0.85 * fc * 10 * b) / 2)           # Tn·m

    def _alcanza(self, q, Bx, By, tx, ty, h, barras_x, barras_y, fc=210.0):
        """Flexión y cortante de cada dirección con el d de sus propias barras."""
        lx, ly = (Bx - tx) / 2, (By - ty) / 2
        dx, dy, dm = peraltes(h, barras_x, barras_y)
        if ly > lx:
            dy, dx, dm = peraltes(h, barras_y, barras_x)
        for b, lv, d, barras in ((By, lx, dx, barras_x), (Bx, ly, dy, barras_y)):
            self.assertGreaterEqual(self._momento(barras, b, d, fc) * 1.001, q * b * lv ** 2 / 2)
            self.assertLessEqual(q * b * max(lv - d, 0),
                                 0.75 * flexion.vc_unidireccional(b * 100, d * 100, fc) * 1.001)
        bo = 2 * (tx + ty + 2 * dm)
        self.assertLessEqual(q * (Bx * By - (tx + dm) * (ty + dm)),
                             0.75 * flexion.vc_punzonamiento(bo * 100, dm * 100, fc, tx * 100,
                                                             ty * 100) * 1.001)

    def test_la_aislada(self):
        """60 Tn, columna de 0.70 y suelo de 1 kg/cm²: la de arriba tomaba el 92 %."""
        for P, st, t1, t2, fc in itertools.product((15.0, 60.0, 80.0, 130.0, 240.0),
                                                   (1.0, 2.0, 4.0), (0.3, 0.7), (0.3, 0.7),
                                                   (210.0, 280.0)):
            with self.subTest(P=P, sigma_t=st, t1=t1, t2=t2, fc=fc):
                a = zapata_aislada(0.7 * P, 0.3 * P, sigma_t=st, t1=t1, t2=t2, fc=fc, **self.SUELO)
                self.assertTrue(a["cumple_todo"])
                self._alcanza(1.32 * P / (a["Bx"] * a["By"]), a["Bx"], a["By"], t1, t2, a["h"],
                              a["barras_x"], a["barras_y"], fc)
                if t1 == t2:
                    self.assertEqual(a["barras_x"], a["barras_y"])

    def test_el_corte_en_una_direccion_con_su_capa(self):
        """Columnas anchas, donde manda ese corte: con 30 cm alcanza justo. En la segunda, las
        barras en X van abajo y con el d de las de arriba no daba."""
        for P, st, t1, t2, fc in ((40.0, 2.5, 0.5, 0.5, 210.0), (80.0, 2.0, 0.5, 0.8, 280.0),
                                  (80.0, 2.0, 0.8, 0.5, 280.0)):
            a = zapata_aislada(0.7 * P, 0.3 * P, sigma_t=st, t1=t1, t2=t2, fc=fc, **self.SUELO)
            self.assertEqual(a["h"], 0.30)
            self._alcanza(1.32 * P / (a["Bx"] * a["By"]), a["Bx"], a["By"], t1, t2, 0.30,
                          a["barras_x"], a["barras_y"], fc)

    def test_la_interior(self):
        """En la última, con una columna de 1.20, manda el corte en una dirección."""
        for P2, st, t2, fc in [*itertools.product((40.0, 90.0, 200.0), (1.0, 2.0, 4.0), (0.6,),
                                                  (210.0,)), (250.0, 3.5, 1.2, 280.0)]:
            i = zapata_conectada(7.0, 3.0, 0.7 * P2, 0.3 * P2, L=8.0, t1=0.3, t2=t2, sigma_t=st,
                                 fc=fc, **self.SUELO)["interior"]
            self.assertTrue(i["cumple_flexion"] and i["cumple_cortante"])
            self._alcanza(i["P2uef"] / i["B"] ** 2, i["B"], i["B"], t2, t2, i["h"], i["barras"],
                          i["barras"], fc)

    def test_abajo_va_la_del_voladizo_mayor(self):
        """Con Mx la zapata se alarga en Y: las barras en Y vuelan más y van contra el suelo."""
        for M, largo in ((dict(Mx=25.0), "y"), (dict(My=25.0), "x")):
            a = zapata_aislada(35.0, 15.0, sigma_t=1.0, t1=0.4, t2=0.4, **M, **self.SUELO)
            corto = "yx"["xy".index(largo)]
            self.assertGreater(a["B" + largo], a["B" + corto] + 0.5)
            d_largo, d_corto, _ = peraltes(a["h"], a["barras_" + largo], a["barras_" + corto])
            for eje, d in ((largo, d_largo), (corto, d_corto)):
                ancho, voladizo = a["B" + "yx"["xy".index(eje)]], (a["B" + eje] - 0.4) / 2
                u = 66.0 / 50
                Mu = vuela(suelo_bajo(66.0, M.get("Mx", 0) * u, M.get("My", 0) * u, a["Bx"], a["By"]), "xy".index(eje), 0.2)[0]
                self.assertGreaterEqual(Mu, 66.0 / a["B" + eje] * voladizo ** 2 / 2 * 0.999)
                pide = max(flexion.as_flexion(Mu, ancho * 100, d * 100, 210.0, 4200.0),
                           0.0018 * ancho * a["h"] * 1e4)
                if eje == corto:                                   # C.15.4.4.2
                    pide *= 2 * a["B" + largo] / (a["Bx"] + a["By"])
                self.assertAlmostEqual(a["As_" + eje], pide, delta=0.02 + pide * 3e-4)

    def test_la_memoria_dice_cual_va_contra_el_suelo(self):
        """40 Tn y columna de 0.30×0.40: la zapata es cuadrada y cada dirección lleva barras
        distintas. Decía las de X «en ambos sentidos»."""
        for t1, t2, abajo in ((0.3, 0.4, "X"), (0.4, 0.3, "Y")):
            a = zapata_aislada(28.0, 12.0, sigma_t=1.0, t1=t1, t2=t2, **self.SUELO)
            self.assertEqual(a["Bx"], a["By"])
            self.assertNotEqual(a["barras_x"], a["barras_y"])
            for dice in (f"{a['barras_x']} · dir Y", f"{a['barras_y']} · contra el suelo las de "
                         f"{abajo}"):
                self.assertIn(dice, " ".join(a["memoria"]))
        a = zapata_aislada(28.0, 12.0, sigma_t=1.0, **self.SUELO)
        self.assertIn(f"{a['barras']} (ambos sentidos)", " ".join(a["memoria"]))
        r = zapata_conectada(28.0, 12.0, 40.0, 15.0, L=5.0, t1=0.3, t2=0.3, sigma_t=1.0,
                             **self.SUELO)
        self.assertIn(f"{r['exterior']['barras']} a lo largo de T1, contra el suelo, y "
                      f"{r['exterior']['barras_transv']} encima", " ".join(r["memoria"]))
        for Lx, Ly, abajo in ((8.0, 4.0, "X"), (4.0, 8.0, "Y")):
            r = zapata_esquinera(**{**TestEsquinera.KW, "Lx": Lx, "Ly": Ly, "sigma_t": 2.0})
            z = r["esquinera"]
            self.assertEqual("X" if z["Lx"] > z["Ly"] else "Y", abajo)
            self.assertIn(f"X {z['barras_x']} · Y {z['barras_y']}, contra el suelo las de {abajo}",
                          " ".join(r["memoria"]))

    def test_queda_el_diametro_que_menos_acero_gasta(self):
        """Cada uno con su d: 40 Tn·m en 2.80 m, h = 30 cm. Encima de una capa hace falta más, y
        encima de una igual, un diámetro más."""
        antes = 0.0
        for debajo in (0.0, 1.59, 2.54):
            c = zapatas._capa(40.0, 2.80, 0.30, 210.0, 4200.0, debajo)
            gastan = []
            for num, area in list(TestSeparacionDeLaParrilla.AREA.items())[1:]:
                d = 30 - 7.5 - debajo - 50 * DB[num]
                n = math.ceil(max(round(flexion.as_flexion(40.0, 280, d, 210.0, 4200.0), 2),
                                  0.0018 * 280 * 30) / area)
                if n <= 27:                                        # cada 10 cm
                    gastan.append((n * area, n, num, d))
            _, n, num, d = min(gastan)
            self.assertRegex(c["texto"], rf"^{n}Ø.*#{num}\)$")
            self.assertAlmostEqual(c["d"], d, places=6)
            self.assertGreater(c["As"], antes)
            antes = c["As"]
        igual = zapatas._capa(40.0, 2.80, 0.30, 210.0, 4200.0, None)
        num = int(re.search(r"#(\d+)", igual["texto"]).group(1))
        self.assertAlmostEqual(igual["d"], 30 - 7.5 - 150 * DB[num], places=6)

    def test_la_seccion_que_no_alcanza(self):
        """400 Tn·m en 1.00×0.30: ningún acero los toma."""
        c = zapatas._capa(400.0, 1.00, 0.30, 210.0, 4200.0)
        self.assertEqual((c["texto"], c["permitida"]), ("sección insuficiente", False))


class TestFranjaCentral(unittest.TestCase):
    """C.15.4.4.2: de las barras que van en la dirección corta, 2/(β + 1) del acero va en una
    franja del ancho del lado corto, centrada en la columna. Repartidas parejo no llegaban."""

    SUELO = dict(hf=1.0, gamma_m=1.8)

    def _pide(self, a, corto, t1, t2, Mx=0.0, My=0.0):
        """(As que pide la dirección corta, el que queda en la franja) [cm²], con el d de sus
        barras."""
        lado, otro = a["B" + corto], a["B" + "yx"["xy".index(corto)]]
        lv = {"x": (a["Bx"] - t1) / 2, "y": (a["By"] - t2) / 2}
        largo = "yx"["xy".index(corto)]
        abajo, arriba = (corto, largo) if lv[corto] >= lv[largo] else (largo, corto)
        d = peraltes(a["h"], a["barras_" + abajo], a["barras_" + arriba])[abajo != corto]
        Mu = vuela(suelo_bajo(66.0, 1.32 * Mx, 1.32 * My, a["Bx"], a["By"]), "xy".index(corto), (t1, t2)["xy".index(corto)] / 2)[0]
        As = max(flexion.as_flexion(Mu, otro * 100, d * 100, 210.0, 4200.0), 0.0018 * otro * a["h"] * 1e4)
        n, num = map(int, re.match(r"(\d+)Ø.*#(\d+)", a["barras_" + corto]).groups())
        return As, n * TestSeparacionDeLaParrilla.AREA[num] * lado / otro

    def test_la_direccion_corta_lleva_mas(self):
        """En la última, con una columna de 0.25×1.00, la corta es la que más vuela: va abajo."""
        for k, corto, t1, t2 in ((dict(Mx=25.0), "x", 0.4, 0.4), (dict(My=25.0), "y", 0.4, 0.4),
                                 (dict(Mx=9.0, My=3.0), "x", 0.4, 0.4),
                                 (dict(Mx=2.0, My=12.0), "y", 0.4, 0.4),
                                 (dict(Mx=6.0), "x", 0.25, 1.0)):
            with self.subTest(t1=t1, **k):
                a = zapata_aislada(35.0, 15.0, sigma_t=1.0, t1=t1, t2=t2, **k, **self.SUELO)
                largo = "yx"["xy".index(corto)]
                beta = a["B" + largo] / a["B" + corto]
                self.assertGreater(beta, 1.1)
                self.assertTrue(a["cumple_todo"])
                self.assertIn(f"contra el suelo las de {'X' if t1 < t2 else largo.upper()}",
                              " ".join(a["memoria"]))
                As, franja = self._pide(a, corto, t1, t2, **k)
                self.assertGreaterEqual(franja, 2 / (beta + 1) * As)
                self.assertAlmostEqual(a["As_" + corto], 2 * beta / (beta + 1) * As, delta=0.03)

    def test_la_larga_y_las_cuadradas_no_cambian(self):
        a = zapata_aislada(35.0, 15.0, sigma_t=1.0, t1=0.4, t2=0.4, Mx=25.0, **self.SUELO)
        d = peraltes(a["h"], a["barras_y"], a["barras_x"])[0] * 100
        Mu = vuela(suelo_bajo(66.0, 25 * 1.32, 0.0, a["Bx"], a["By"]), 1, 0.2)[0]
        self.assertAlmostEqual(a["As_y"], flexion.as_flexion(Mu, a["Bx"] * 100, d, 210.0, 4200.0),
                               delta=0.02)
        self.assertIn("C.15.4.4.2", " ".join(a["memoria"]))
        a = zapata_aislada(35.0, 15.0, sigma_t=1.0, t1=0.3, t2=0.5, **self.SUELO)
        self.assertEqual(a["Bx"], a["By"])
        for corto in "xy":
            self.assertAlmostEqual(a["As_" + corto], self._pide(a, corto, 0.3, 0.5)[0],
                                   delta=0.02)
        self.assertNotIn("C.15.4.4.2", " ".join(a["memoria"]))

    def test_la_memoria_da_las_dos_formas(self):
        """Repartido parejo, o concentrado en la franja y el resto a los lados."""
        a = zapata_aislada(35.0, 15.0, sigma_t=1.0, t1=0.4, t2=0.4, Mx=25.0, **self.SUELO)
        beta, As = a["By"] / a["Bx"], self._pide(a, "x", 0.4, 0.4, Mx=25.0)[0]
        texto = [m for m in a["memoria"] if "C.15.4.4.2" in m][0]
        self.assertIn("en la dirección X", texto)
        self.assertIn(f"{2 / (beta + 1) * As:.1f} de {As:.1f} cm² en los {a['Bx']:.2f} m", texto)
        self.assertIn(f"parejo son {a['As_x']:.1f} cm²", texto)


class TestPunzonamientoDeBordeConMomento(unittest.TestCase):
    """C.11.11.7 en las columnas de borde y de esquina. La exterior y la esquinera no
    sumaban el momento: se suponía que lo repartía la viga, y su torsión no se revisa."""

    def _p(self, V, M_S=0.0, M_T=0.0, S=3.0, T=3.0, **kw):
        return zapatas._punz_lindero(V, (0.0, 0.0, 0.0), 0.4, 50.0, S, T, 210.0, M_S=M_S, M_T=M_T, **kw)

    def _plano(self, R, M_S, M_T, S, T):
        """La presión con toda la zapata apoyada, a + b·s + c·t desde el centro, a mano."""
        self.assertLess(M_S / R / S + M_T / R / T, 1 / 6)
        return R / S / T, 12 * M_S / (T * S ** 3), 12 * M_T / (S * T ** 3)

    def test_columna_de_borde_a_mano(self):
        """0.40 en el borde, d = 0.50: caras de 0.65, 0.65 y 0.90.
        A lo largo del lindero: γv 0.4396, J 0.1714, c 0.45 → 1.270 Tn por Tn·m.
        Hacia adentro:          γv 0.3617, J 0.0645, c 0.458 → 2.824."""
        self.assertAlmostEqual(self._p(100.0)[0], 100.0, places=9)
        self.assertAlmostEqual(self._p(100.0)[1], 125.98, places=1)
        self.assertAlmostEqual(self._p(100.0, M_T=20.0)[0], 125.40, places=1)
        self.assertAlmostEqual(self._p(100.0, M_S=20.0)[0], 156.48, places=1)
        self.assertAlmostEqual(self._p(100.0, M_S=-20.0, M_T=-20.0)[0], 181.88, places=1)

    def test_columna_de_esquina_a_mano(self):
        """Dos caras de 0.65: γv 0.4, J 0.03538, centroide a 0.4875 del lindero."""
        self.assertAlmostEqual(self._p(50.0, esquina=True)[1], 74.44, places=1)
        self.assertAlmostEqual(self._p(50.0, M_S=10.0, esquina=True)[0], 85.83, places=1)
        self.assertAlmostEqual(self._p(50.0, M_T=10.0, esquina=True)[0], 85.83, places=1)
        self.assertAlmostEqual(self._p(50.0, M_S=10.0, M_T=6.0, esquina=True)[0], 92.99, places=1)
        self.assertAlmostEqual(self._p(50.0, M_S=6.0, M_T=10.0, esquina=True)[0], 92.99, places=1)

    def test_con_poco_cortante_el_momento_va_por_flexion(self):
        """C.13.5.3.3(a): hacia adentro del lindero, si Vu ≤ 0.75·φVc en el borde o
        0.5·φVc en la esquina. A lo largo del lindero, no."""
        self.assertAlmostEqual(self._p(94.0, M_S=20.0)[0], 94.0, places=9)               # 0.746
        self.assertGreater(self._p(95.0, M_S=20.0)[0], 150.0)                           # 0.754
        self.assertAlmostEqual(self._p(90.0, M_S=20.0, M_T=20.0)[0], 115.40, places=1)
        self.assertAlmostEqual(self._p(37.0, M_S=10.0, M_T=6.0, esquina=True)[0], 37.0, places=9)
        self.assertGreater(self._p(37.5, M_S=10.0, M_T=6.0, esquina=True)[0], 75.0)

    def test_si_una_cara_se_sale_de_la_zapata(self):
        # sin la de adentro (S = 0.60): dos caras de 0.60; J_T = 0.1215 y J_S = 0.0305
        V, fiVc = self._p(100.0, M_S=20.0, M_T=20.0, S=0.60)
        self.assertAlmostEqual(fiVc, 68.72, places=1)
        self.assertAlmostEqual(V, 161.6, places=0)
        # solo queda la de adentro, cortada en 0.85: hacia ella no hay brazo, y va por flexión
        V, fiVc = self._p(100.0, M_S=20.0, T=0.85)
        self.assertAlmostEqual(V, 100.0, places=9)
        self.assertAlmostEqual(fiVc, 48.68, places=1)

    def test_descuenta_el_suelo_que_tiene_debajo(self):
        """La sección de borde va de 0 a 0.65 m desde el lindero y mide 0.90; en la esquina, 0.65×0.65.
        Con 90 Tn y 27 Tn·m hacia adentro en una de 3×3, la presión baja de 16 a 4 Tn/m² hacia el
        lindero: bajo la columna hay 5.30 y no 10, la media."""
        plano = self._plano(90.0, 27.0, 0.0, 3.0, 3.0)
        self.assertAlmostEqual(plano[1], 4.0)                                           # Tn/m² por m
        q = lambda s, t=0.0: plano[0] + plano[1] * s + plano[2] * t                      # noqa: E731
        self.assertAlmostEqual(q(0.325 - 1.5), 5.30)
        V = zapatas._punz_lindero(90.0, plano, 0.4, 50.0, 3.0, 3.0, 210.0)[0]
        self.assertAlmostEqual(V, 90.0 - 5.30 * 0.65 * 0.90, places=6)
        # en la esquina descarga con los dos momentos
        plano = self._plano(90.0, 13.5, 9.0, 3.0, 3.0)
        q_c = 10.0 + 2.0 * (0.325 - 1.5) + plano[2] * (0.325 - 1.5)
        V = zapatas._punz_lindero(90.0, plano, 0.4, 50.0, 3.0, 3.0, 210.0, esquina=True)[0]
        self.assertAlmostEqual(V, 90.0 - q_c * 0.65 ** 2, places=6)
        # si ahí ya no apoya, o si vuelca, no descuenta nada
        for sin_suelo in ((1.0, 9.0, 0.0), None):
            self.assertEqual(zapatas._punz_lindero(90.0, sin_suelo, 0.4, 50.0, 3.0, 3.0, 210.0)[0], 90.0)

    def test_la_esquina_descuenta_con_cada_momento_en_su_lado(self):
        """Columna de 0.3×0.9 con momento en una sola dirección: Mex flexiona en Y, y Mey en X."""
        k = dict(PD=63.0, PL=27.0, PDx=120.0, PLx=40.0, Lx=6.0, t_x=0.4, PDy=120.0, PLy=40.0, Ly=6.0, t_y=0.4,
                 t_esq=(0.3, 0.9), sigma_t=2.5, hf=1.0, gamma_m=1.8)
        Pu = 1.2 * 63 + 1.6 * 27
        for Mex, Mey in ((14.0, 0.0), (0.0, 14.0)):
            r = zapatas.zapata_esquinera(**k, Mex=Mex, Mey=Mey)
            e = r["esquinera"]
            d = peraltes(e["h"], e["barras_x"], e["barras_y"])[2]
            encima = sum(1.2 * 2.4 * r[v]["b"] * r[v]["h"] * (t + d / 2) for v, t in (("viga_x", 0.3), ("viga_y", 0.9)))
            M_S, M_T, A, B = Mey * Pu / 90, Mex * Pu / 90, e["Lx"], e["Ly"]
            V, cambiada = (zapatas._punz_lindero(Pu + encima, self._plano(e["RNU"], *M, A, B), (0.3, 0.9), d * 100, A, B,
                                                 210.0, esquina=True, M_S=M_S, M_T=M_T)[0] for M in ((M_S, M_T), (M_T, M_S)))
            self.assertAlmostEqual(self._impreso(r, "esquina"), V, delta=0.15)
            self.assertGreater(abs(V - cambiada), 0.4)

    def test_lo_que_empuja_el_suelo_en_un_rectangulo(self):
        """Presión 2 + 3x − y, a mano: en [0, 1]×[0, 2] sube de 0 a 5. Y con 4x, que en la mitad
        izquierda no apoya: solo empuja la derecha, un triángulo."""
        F, X, Y = zapatas._empuja((2.0, 3.0, -1.0), 0.0, 1.0, 0.0, 2.0)
        self.assertAlmostEqual(F, 2 * (2 + 1.5 - 1), places=9)
        self.assertAlmostEqual(X, 2 * (1 + 1 - 0.5), places=9)
        self.assertAlmostEqual(Y, 4 + 3 - 8 / 3, places=9)
        # bajo una columna de 2×1 centrada, y de 1×2: apoya la mitad derecha
        for b1, b2, F in ((2.0, 1.0, 2.0), (1.0, 2.0, 1.0)):
            self.assertAlmostEqual(zapatas._bajo_columna((0.0, 4.0, 0.0), b1, b2), F, delta=0.01)
        F, X, Y = zapatas._empuja((0.0, 4.0, 0.0), -1.0, 1.0, 1.0, 3.0)
        self.assertAlmostEqual(F, 4.0, delta=0.01)
        self.assertAlmostEqual(X, 8 / 3, delta=0.01)
        self.assertAlmostEqual(Y, 8.0, delta=0.02)

    def test_la_exterior_engrosa_si_el_momento_descarga_su_columna(self):
        """Con la presión media esta quedaba en 40 cm: 57.9 Tn, menos de 0.75·φVc, y el momento
        se iba por flexión. Con la que hay debajo de la columna pasa de ahí y hacen falta más."""
        k = dict(PD1=30.0, PL1=12.0, PD2=60.0, PL2=20.0, L=5.0, t1=0.4, t2=0.4, sigma_t=1.6, hf=1.2, gamma_m=1.8)
        engrosan = 0
        for M in np.arange(5.0, 11.0, 0.5):
            r = zapatas.zapata_conectada(**k, M1y=M)
            e, v, Pu = r["exterior"], r["viga"], 1.2 * 30 + 1.6 * 12
            a = 0.4 + peraltes(e["h"], e["barras"], e["barras_transv"])[2] / 2
            d, S, T = 2 * (a - 0.4), e["S1"], e["T1"]
            if a >= S or 0.4 + d >= T or M * Pu / 42 / e["RNU"] > S / 6:
                continue
            q_c = e["RNU"] / (S * T) * (1 - 6 * M * Pu / 42 / e["RNU"] * (S - a) / S ** 2)
            V = Pu + 1.2 * 2.4 * v["b"] * v["h"] * a - q_c * a * (0.4 + d)
            fiVc = zapatas._punz_lindero(V, (0.0, 0.0, 0.0), 0.4, d * 100, S, T, 210.0)[1]
            if V > 0.75 * fiVc:                          # el momento entra: γv·M·c/J, con la sección a mano
                b, x = 0.4 + d, a * (0.4 + d + a) / (2 * a + 0.4 + d)
                J = d * a ** 3 / 6 + a * d ** 3 / 6 + 2 * a * d * (x - a / 2) ** 2 + b * d * (a - x) ** 2
                V += (1 - 1 / (1 + 2 / 3 * math.sqrt(a / b))) * M * Pu / 42 * x / J * (2 * a + b) * d
            self.assertAlmostEqual(self._impreso(r, "borde"), V, delta=0.15, msg=M)
            self.assertLessEqual(V, fiVc * 1.001, M)
            engrosan += e["h"] > 0.40
        self.assertGreater(engrosan, 2)

    def _impreso(self, r, cual):
        renglon = [m for m in r["memoria"] if f"punz. de {cual} con su momento" in m][0]
        return float(re.search(r"con su momento: Vu (\d+\.\d)", renglon).group(1))

    def test_cada_momento_llega_a_su_direccion(self):
        """Lo que imprime la memoria es la cuenta de arriba con las cargas últimas y cada
        momento en su lado: M1y va a lo largo de la viga si ella va en X."""
        k = dict(PD1=63.0, PL1=27.0, PD2=63.0, PL2=27.0, L=5.0, t1=0.3, t2=0.3, sigma_t=2.5, hf=1.0, gamma_m=1.8)
        Pu = 1.2 * 63 + 1.6 * 27
        for eje, (a_S, a_T) in (("x", ("M1y", "M1x")), ("y", ("M1x", "M1y"))):
            r = zapatas.zapata_conectada(**k, eje_t1=eje, **{a_S: 14.0, a_T: 5.0})
            e, v = r["exterior"], r["viga"]
            d = peraltes(e["h"], e["barras"], e["barras_transv"])[2]
            M_S, M_T = 14.0 * Pu / 90, 5.0 * Pu / 90
            V, fiVc = zapatas._punz_lindero(
                Pu + 1.2 * 2.4 * v["b"] * v["h"] * (0.3 + d / 2), self._plano(e["RNU"], M_S, M_T, e["S1"], e["T1"]),
                0.3, d * 100, e["S1"], e["T1"], 210.0, M_S=M_S, M_T=M_T)
            self.assertAlmostEqual(self._impreso(r, "borde"), V, delta=0.15, msg=eje)
            self.assertLessEqual(V, fiVc * 1.001)
        k = dict(PD=63.0, PL=27.0, PDx=90.0, PLx=40.0, Lx=6.0, t_x=0.4, PDy=90.0, PLy=40.0, Ly=6.0, t_y=0.4,
                 t_esq=0.4, sigma_t=2.5, hf=1.0, gamma_m=1.8)
        r = zapatas.zapata_esquinera(**k, Mex=2.0, Mey=9.0)
        e = r["esquinera"]
        d = peraltes(e["h"], e["barras_x"], e["barras_y"])[2]
        w = sum(1.2 * 2.4 * r[v]["b"] * r[v]["h"] for v in ("viga_x", "viga_y"))
        M_S, M_T = 9.0 * Pu / 90, 2.0 * Pu / 90
        plano = self._plano(e["RNU"], M_S, M_T, e["Lx"], e["Ly"])
        V, fiVc = zapatas._punz_lindero(Pu + w * (0.4 + d / 2), plano, 0.4, d * 100, e["Lx"], e["Ly"], 210.0,
                                        esquina=True, M_S=M_S, M_T=M_T)
        self.assertAlmostEqual(self._impreso(r, "esquina"), V, delta=0.15)
        self.assertGreater(V, 1.02 * zapatas._punz_lindero(Pu + w * (0.4 + d / 2), plano, 0.4, d * 100, e["Lx"],
                                                           e["Ly"], 210.0, esquina=True)[0])

    def test_la_exterior_y_la_esquinera_engrosan(self):
        ext = dict(PD1=42.0, PL1=18.0, PD2=42.0, PL2=18.0, L=5.0, t1=0.3, t2=0.3, sigma_t=1.5, hf=1.5, gamma_m=1.8)
        for kw in ({"M1x": 15.0}, {"M1x": -15.0}, {"M1y": 15.0, "eje_t1": "y"}):
            r = zapatas.zapata_conectada(**ext, **kw)
            self.assertTrue(r["exterior"]["cumple_cortante"], msg=kw)
            self.assertIn("punz. de borde con su momento", " ".join(r["memoria"]))
            sin = [f"{n}" for n in r["memoria"] if "punz. de borde" in n]
            self.assertEqual(len(sin), 1)
        self.assertNotIn("con su momento", " ".join(zapatas.zapata_conectada(**ext)["memoria"]))
        esq = dict(PD=21.0, PL=9.0, PDx=25.2, PLx=10.8, Lx=6.0, t_x=0.3, PDy=25.2, PLy=10.8, Ly=6.0, t_y=0.3,
                   t_esq=0.3, sigma_t=1.5, hf=1.5, gamma_m=1.8)
        self.assertIn("punz. de esquina con su momento", " ".join(zapatas.zapata_esquinera(**esq, Mex=6.0, Mey=6.0)["memoria"]))
        self.assertNotIn("con su momento", " ".join(zapatas.zapata_esquinera(**esq)["memoria"]))


class TestPunzonamientoConMomento(unittest.TestCase):
    """C.11.11.7: una parte del momento de la columna (γv) baja a la zapata como cortante, que
    carga más una cara de la sección crítica. Se suma en las dos direcciones."""

    SUELO = dict(sigma_t=1.0, hf=1.0, gamma_m=1.8, fc=280.0)

    @staticmethod
    def _equivalente(V, Mx, My, t1, t2, d):
        """El mayor esfuerzo por bo·d, con J sumado pedacito a pedacito de cada cara."""
        lados, n = (t1 + d, t2 + d), 200
        fuerza = V
        for M, b1, b2 in ((My, *lados), (Mx, *lados[::-1])):
            gamma_f = 1 / (1 + 2 / 3 * (b1 / b2) ** 0.5)                      # C.13-1
            x = [(i + 0.5) / n * b1 - b1 / 2 for i in range(n)]
            z = [(i + 0.5) / n * d - d / 2 for i in range(n)]
            J = 2 * b1 * d * (sum(v * v for v in x) + sum(v * v for v in z)) / n
            J += 2 * b2 * d * (b1 / 2) ** 2
            fuerza += (1 - gamma_f) * abs(M) * (b1 / 2) / J * 2 * sum(lados) * d
        return fuerza

    def _dice(self, memoria, empieza):
        renglon = [m for m in memoria if empieza in m][0]
        vu, vc = re.search(r"punz\.: Vu (\d+\.\d)[^≤>]*[≤>] φVc (\d+\.\d)", renglon).groups()
        return float(vu), float(vc)

    def test_cuenta_a_mano(self):
        """Columna de 0.30×0.60 con d = 50 cm, 60 Tn, Mx = 8 y My = 5 Tn·m. La sección crítica
        mide 0.80×1.10: γv = 0.3625 para My y 0.4388 para Mx, y salen 5.85 y 9.76 Tn más."""
        v = zapatas._vp_con_momento(60.0, 8.0, 5.0, 0.30, 0.60, 50.0)
        self.assertAlmostEqual(v, 75.612, places=2)
        self.assertAlmostEqual(self._equivalente(60.0, 8.0, 5.0, 0.30, 0.60, 0.50), v, places=2)
        self.assertEqual(zapatas._vp_con_momento(60.0, -8.0, -5.0, 0.30, 0.60, 50.0), v)
        self.assertEqual(zapatas._vp_con_momento(60.0, 0.0, 0.0, 0.30, 0.60, 50.0), 60.0)

    def test_la_aislada(self):
        """50 Tn con 25 y 15 Tn·m en suelo de 1 kg/cm²: con h de 0.35 llegaba al 216 %."""
        for t1, t2 in ((0.3, 0.3), (0.3, 0.6), (0.6, 0.3)):
            with self.subTest(t1=t1, t2=t2):
                a = zapata_aislada(35.0, 15.0, Mx=25.0, My=15.0, t1=t1, t2=t2, **self.SUELO)
                self.assertTrue(a["cumple_todo"])
                capas = [a["barras_y"], a["barras_x"]]              # Y vuela más
                d, f = peraltes(a["h"], *capas)[2], 66 / 50         # Pu / P
                bajo = (t1 + d) * (t2 + d) / (a["Bx"] * a["By"])    # con la presión media
                Vu = self._equivalente(66 * (1 - bajo), 25 * f, 15 * f, t1, t2, d)
                dice = self._dice(a["memoria"], "h = ")
                self.assertAlmostEqual(dice[0], Vu, delta=0.06)
                self.assertLessEqual(*dice)
                self.assertIn("con el momento", " ".join(a["memoria"]))
        sin = zapata_aislada(35.0, 15.0, t1=0.3, t2=0.3, **self.SUELO)
        self.assertNotIn("con el momento", " ".join(sin["memoria"]))

    def test_si_se_despega_descuenta_lo_que_todavia_apoya(self):
        """Debajo de la columna queda menos presión que la media. Con el momento en una dirección es un
        triángulo de 3·(By/2 − e) de largo contra la punta."""
        a = zapata_aislada(35.0, 15.0, Mx=30.0, My=0.0, t1=0.4, t2=0.4, factor_sismo=1.33,
                           permite_despegue=True, **dict(self.SUELO, sigma_t=3.0))
        self.assertLess(a["contacto"], 1)
        self.assertTrue(a["cumple_todo"])
        d = peraltes(a["h"], a["barras_y"], a["barras_x"])[2]
        largo = 3 * (a["By"] / 2 - 30 / 50)
        self.assertLess(largo, a["By"])
        y = (np.arange(4000) + 0.5) / 4000 * (0.4 + d) - (0.4 + d) / 2
        q = np.maximum(y + largo - a["By"] / 2, 0) * 2 * 66 / largo ** 2                  # Tn por m de By
        bajo = q.mean() * (0.4 + d) * (0.4 + d) / a["Bx"]
        self.assertLess(bajo, 0.95 * 66 * (0.4 + d) ** 2 / a["Bx"] / a["By"])
        Vu = self._equivalente(66.0 - bajo, 30 * 66 / 50, 0.0, 0.4, 0.4, d)
        self.assertAlmostEqual(self._dice(a["memoria"], "h = ")[0], Vu, delta=0.01 * Vu)

    def test_la_interior(self):
        firme = dict(self.SUELO, sigma_t=3.0, factor_sismo=1.33, permite_despegue=True)
        for My, suelo, despega in ((0.0, self.SUELO, False), (20.0, self.SUELO, False),
                                   (20.0, firme, True)):
            with self.subTest(My=My, despega=despega):
                r = zapata_conectada(7.0, 3.0, 71.0, 30.0, L=7.0, t1=0.3, t2=0.4, M2x=50.0,
                                     M2y=My, **suelo)
                i = r["interior"]
                d = peraltes(i["h"], i["barras"], i["barras"])[2]
                self.assertEqual(i["contacto"] < 1, despega)
                f = i["P2uef"] / i["P2ef"]
                x, y, F = suelo_bajo(i["P2uef"], 50 * f, My * f, i["B"], i["B"], 600)
                bajo = F[(abs(x) < 0.2 + d / 2) & (abs(y) < 0.2 + d / 2)].sum()
                Vu = self._equivalente(i["P2uef"] - bajo, 50 * f, My * f, 0.4, 0.4, d)
                dice = self._dice(r["memoria"], "Z.int")
                self.assertAlmostEqual(dice[0], Vu, delta=0.08 if not despega else 0.01 * Vu)
                self.assertLessEqual(*dice)
                self.assertTrue(i["cumple_cortante"])

    def test_sin_carga_y_con_momento_no_hay_equilibrio(self):
        """0 Tn y 5 Tn·m daba una zapata de 0.80×0.80 que «cumplía»."""
        for sismo in ({}, dict(factor_sismo=1.33, permite_despegue=True)):
            for M in (dict(Mx=5.0), dict(My=5.0)):
                self.assertFalse(zapata_aislada(0.0, 0.0, **M, **sismo,
                                                **self.SUELO)["cumple_presion"])
            self.assertTrue(zapata_aislada(0.0, 0.0, **sismo, **self.SUELO)["cumple_todo"])


class TestSeccionDeLaVigaDeConexion(unittest.TestCase):
    """Arranca con la de la hoja y crece hasta que alcanza, sin bajar de lo que pide la DES."""

    LIVIANA = dict(PD1=10.5, PL1=4.5, PD2=12.6, PL2=5.4, t1=0.3, t2=0.3, sigma_t=2.0, hf=1.0,
                   gamma_m=1.8)
    CORTA = dict(PD1=24.5, PL1=10.5, PD2=29.4, PL2=12.6, L=3.5, t1=0.3, t2=0.3, sigma_t=1.0,
                 hf=1.0, gamma_m=1.8)
    DES = "Si la estructura es DES"

    def _alcanza(self, r):
        v = r["viga"]
        return v["cabe"] and v["cumple_flexion"] and v["cumple_cortante"]

    def test_ancho_de_la_luz_libre_entre_veinte(self):
        """C.21.12.3.2: sin pasar de 45 cm. A 7.50 m salía de 30 y van 36."""
        for L, b in ((6.3, 0.30), (6.4, 0.35), (7.5, 0.40), (9.0, 0.45), (12.0, 0.45)):
            with self.subTest(L=L):
                r = zapata_conectada(L=L, **self.LIVIANA)
                self.assertEqual(r["viga"]["b"], b)
                self.assertNotIn(self.DES, " ".join(r["memoria"]))
        r = zapata_conectada(L=6.4, **dict(self.LIVIANA, t1=0.4, t2=0.5))   # 5.95 m libres
        self.assertEqual(r["viga"]["b"], 0.30)
        r = zapata_esquinera(**dict(TestEsquinera.KW, Lx=8.0, Ly=5.0, t_esq=0.3))
        self.assertGreaterEqual(r["viga_x"]["b"], 0.40)
        self.assertNotIn(self.DES, " ".join(r["memoria"]))

    def test_si_la_dan_mas_chica_se_avisa(self):
        """La función no sabe si la estructura es DES: avisa y no la rechaza."""
        r = zapata_conectada(L=7.5, b_viga=0.30, **self.LIVIANA)
        self.assertEqual(r["viga"]["b"], 0.30)
        self.assertTrue(r["cumple_todo"])
        self.assertIn(f"{self.DES}, el lado menor de la viga va de 36 cm",
                      " ".join(r["memoria"]))
        r = zapata_conectada(L=2.7, b_viga=0.40, h_viga=0.80, **self.LIVIANA)
        self.assertIn(f"{self.DES}, el alto útil de la viga no pasa de 60 cm",
                      " ".join(r["memoria"]))

    def test_crece_hasta_que_alcanza(self):
        """35 Tn a 3.50 m en suelo de 1 kg/cm²: en la de 35x50 no entraban las barras."""
        r = zapata_conectada(M1x=2.8, M1y=2.8, **self.CORTA)
        v = r["viga"]
        self.assertGreater(v["b"] * v["h"], 0.35 * 0.50)
        self.assertTrue(r["cumple_todo"])
        chica = zapata_conectada(M1x=2.8, M1y=2.8, b_viga=v["b"], h_viga=round(v["h"] - 0.05, 2),
                                 **self.CORTA)
        self.assertFalse(self._alcanza(chica))
        self.assertIn(f"Viga de conexión: {v['b']:.2f} × {v['h']:.2f} m", " ".join(r["memoria"]))
        peso = v["b"] * v["h"] * 2.4
        self.assertIn(f"peso wv = {peso:.3f} Tn/m", " ".join(r["memoria"]))
        self.assertAlmostEqual(
            r["exterior"]["RN"], (35 * 3.5 + peso * 3.65 ** 2 / 2)
            / (3.65 - r["exterior"]["S1"] / 2), places=2)

    def test_crece_por_cualquiera_de_los_tres_chequeos(self):
        v = dict(b=0.30, h=0.50, cumple_flexion=True, cumple_cortante=True, cabe=True)
        self.assertIsNone(zapatas._viga_que_sigue(v, 5.0))
        for falla in ("cumple_flexion", "cumple_cortante", "cabe"):
            mala = {**v, falla: False}
            self.assertEqual(zapatas._viga_que_sigue(mala, 5.0), (0.30, 0.55), msg=falla)
            self.assertEqual(zapatas._viga_que_sigue(mala, 2.1), (0.35, 0.50))   # ln/4 = 52
            self.assertIsNone(zapatas._viga_que_sigue({**mala, "b": 0.50}, 2.1))  # cuadrada

    def test_solo_crece_el_lado_que_no_viene_dado(self):
        k = dict(self.CORTA, PD1=42.0, PL1=18.0)
        r = zapata_conectada(b_viga=0.35, h_viga=0.50, **k)
        self.assertEqual((r["viga"]["b"], r["viga"]["h"]), (0.35, 0.50))
        self.assertFalse(self._alcanza(r))
        r = zapata_conectada(b_viga=0.30, **k)
        self.assertEqual(r["viga"]["b"], 0.30)
        self.assertGreater(r["viga"]["h"], 0.60)                # más de 2b
        self.assertLessEqual(r["viga"]["h"], 3.2 / 4)
        # con el alto dado crece el ancho, desde los 0.50 de L/7
        k = dict(self.CORTA, PD1=77.0, PL1=33.0, PD2=140.0, PL2=60.0)
        r = zapata_conectada(h_viga=0.70, **k)
        self.assertEqual(r["viga"]["h"], 0.70)
        self.assertGreater(r["viga"]["b"], 0.50)
        self.assertLessEqual(r["viga"]["b"], 0.70)
        self.assertTrue(self._alcanza(r))
        self.assertFalse(self._alcanza(zapata_conectada(b_viga=r["viga"]["b"] - 0.05, h_viga=0.70, **k)))

    def test_acero_minimo_con_concreto_de_350(self):
        """C.10.5.1: 0.25·√f'c = 1.47 MPa pasa de 1.4. Con 14/fy faltaba el 7 %."""
        r = zapata_conectada(L=11.0, **dict(self.LIVIANA, PD1=28.0, PL1=12.0), fc=350.0)
        v = r["viga"]
        n, num = map(int, re.match(r"(\d+)Ø.*#(\d+)", v["barras_inf"]).groups())
        d = 100 * v["h"] - 7 - 0.95 - 1.27
        minimo = 0.25 * (350 / 10.197) ** 0.5 / 420 * 100 * v["b"] * d
        self.assertGreater(minimo, 1.04 * 1.4 / 420 * 100 * v["b"] * d)
        self.assertGreaterEqual(v["As_inf"], minimo * 0.999)
        self.assertGreaterEqual(n * TestSeparacionDeLaParrilla.AREA[num], minimo * 0.995)


class TestSeparacionDeLaParrilla(unittest.TestCase):
    """Las barras de una dirección se reparten en el lado de la otra. Entre ellas, a lo sumo
    45 cm (C.7.6.5 y C.10.5.4) y, para poder vaciar, al menos 10 cm."""

    AREA = {3: 0.71, 4: 1.29, 5: 1.99, 6: 2.84, 7: 3.87, 8: 5.10}

    def _parrilla(self, texto, reparto, As):
        n, num = map(int, re.match(r"(\d+)Ø.*#(\d+)", texto).groups())
        s = (reparto - 0.15) / (n - 1)
        self.assertLessEqual(s, 0.4501, msg=(texto, reparto))
        self.assertGreaterEqual(s, 0.0999, msg=(texto, reparto))
        self.assertGreaterEqual(n * self.AREA[num], As * 0.995, msg=(texto, As))

    def test_la_exterior_reparte_cada_barra_en_su_lado(self):
        """El reparto estaba cambiado: 4 #8 en 2.80 m (una cada 88 cm) y 52 #4 en 2.10 m."""
        for P1, L, t1, st, fc in ((60.0, 3.0, 0.6, 2.0, 280.0), (200.0, 3.0, 0.4, 3.0, 280.0),
                                  (15.0, 6.0, 0.3, 1.0, 210.0), (90.0, 7.5, 0.5, 1.5, 210.0)):
            with self.subTest(P1=P1, sigma_t=st):
                e = zapata_conectada(0.6 * P1, 0.4 * P1, 0.9 * P1, 0.4 * P1, L=L, t1=t1, t2=0.4,
                                     sigma_t=st, hf=1.0, gamma_m=1.8, fc=fc)["exterior"]
                self._parrilla(e["barras"], e["S1"], e["As"])
                self._parrilla(e["barras_transv"], e["T1"], 18 * e["T1"] * e["h"])

    def test_las_demas_zapatas(self):
        a = zapata_aislada(75.0, 50.0, sigma_t=1.0, hf=1.0, gamma_m=1.8, t1=0.4, t2=0.4, Mx=12.0)
        self.assertGreater(a["By"], a["Bx"])
        self._parrilla(a["barras_x"], a["By"], a["As_x"])
        self._parrilla(a["barras_y"], a["Bx"], a["As_y"])
        i = zapata_conectada(30.0, 10.0, 200.0, 90.0, L=6.0, t1=0.4, t2=0.5, sigma_t=2.5, hf=1.0,
                             gamma_m=1.8)["interior"]
        self._parrilla(i["barras"], i["B"], i["As"])
        e = zapata_esquinera(**dict(TestEsquinera.KW, Lx=7.0))["esquinera"]
        self.assertNotEqual(e["Lx"], e["Ly"])
        for k, reparto in (("x", e["Ly"]), ("y", e["Lx"])):
            self._parrilla(e["barras_" + k], reparto, e["As_" + k])
            self._parrilla(e["barras_sup_" + k], reparto, 18 * reparto * e["h"])

    def test_cada_acero_se_reparte_en_el_lado_de_la_otra_direccion(self):
        """Lo que cada zapata le pide a `_capa`: (acero que sale, lado del reparto), con la h
        que queda."""
        def pide(funcion, **k):
            salen = []

            def anota(*args, _capa=zapatas._capa):
                c = _capa(*args)
                salen.append((round(c["As"], 1), args[1]))
                return c

            with patch.object(zapatas, "_capa", anota):
                r = funcion(**k)
            return r, salen

        def igual(pedido, *esperado):
            for As, lado in esperado:
                self.assertIn((round(As, 1), lado), pedido)

        a, pedido = pide(zapata_aislada, PD=40.0, PL=20.0, sigma_t=0.8, hf=1.0, gamma_m=1.8,
                         Mx=12.0, My=20.0)
        igual(pedido, (a["As_x"], a["By"]), (a["As_y"], a["Bx"]))
        c, pedido = pide(zapata_conectada, **HOJA)
        e, i = c["exterior"], c["interior"]
        igual(pedido, (e["As"], e["S1"]), (18 * e["T1"] * e["h"], e["T1"]), (i["As"], i["B"]))
        r, pedido = pide(zapata_esquinera, **dict(TestEsquinera.KW, Lx=7.0))
        z, A, B = r["esquinera"], r["esquinera"]["Lx"], r["esquinera"]["Ly"]
        self.assertNotEqual(A, B)
        igual(pedido, (z["As_x"], B), (z["As_y"], A), (18 * B * z["h"], B), (18 * A * z["h"], A),
              *((r[k]["As"], r[k]["B"]) for k in ("interior_x", "interior_y")))

    def test_poco_acero_en_un_lado_largo(self):
        """El mínimo de 1.95×0.30 son 10.5 cm². Lo más justo eran cuatro #6, cada 60 cm. Con
        1.00 alcanzaban tres #5 cada 42 cm, y van al menos cuatro barras."""
        for ancho, barras in ((1.95, '9Ø1/2" (#4)'), (1.00, '5Ø1/2" (#4)')):
            self.assertEqual(zapatas._capa(0.0, ancho, 0.30, 210.0, 4200.0)["texto"], barras)

    def test_hasta_10_cm_entran(self):
        """20 Tn·m en 1.00×0.30: nueve #7, cada 10.6 cm. Siete #8 gastan más."""
        self.assertEqual(zapatas._capa(20.0, 1.00, 0.30, 210.0, 4200.0)["texto"], '9Ø7/8" (#7)')

    def test_si_ni_las_8_caben_a_10_cm_van_mas_juntas(self):
        """150 Tn·m en 1.00×0.80: 13 #8 cada 7.1 cm. Es lo que hace falta; no se recorta."""
        self.assertEqual(zapatas._capa(150.0, 1.00, 0.80, 210.0, 4200.0)["texto"], '13Ø1" (#8)')


class TestEsquineraMomento(unittest.TestCase):
    KW = dict(PD=40, PL=12, PDx=50, PLx=18, Lx=5.0, t_x=0.40,
              PDy=55, PLy=20, Ly=4.5, t_y=0.40, t_esq=0.40,
              sigma_t=2.0, hf=1.2, gamma_m=1.8, fc=210, fy=4200)

    def test_momento_esquina_propaga(self):
        base = zapata_esquinera(**self.KW)
        con = zapata_esquinera(**self.KW, Mex=15, Mey=10)
        a0 = base["esquinera"]["Lx"] * base["esquinera"]["Ly"]
        a1 = con["esquinera"]["Lx"] * con["esquinera"]["Ly"]
        self.assertGreaterEqual(a1, a0 - 0.01)           # la esquina (exterior) crece
        self.assertIn("sin_despegue", con)


class TestColumnasRectangulares(unittest.TestCase):
    """La conectada y la esquinera recibían un solo lado por columna. Con una de 1.20×0.90 había
    que mentirles: con 1.20 el voladizo del lado corto queda 15 cm más largo de lo que se
    diseñó."""

    CON = dict(PD1=63.0, PL1=27.0, PD2=90.0, PL2=40.0, L=6.0, sigma_t=2.5, hf=1.0, gamma_m=1.8)
    ESQ = dict(PD=50.0, PL=20.0, PDx=90.0, PLx=40.0, Lx=6.0, PDy=80.0, PLy=30.0, Ly=5.5,
               sigma_t=2.5, hf=1.0, gamma_m=1.8)
    M = dict(M1x=6.0, M1y=4.0, M2x=5.0, M2y=3.0)

    def test_dos_lados_iguales_es_la_cuadrada(self):
        for kw in ({}, self.M):
            self.assertEqual(zapata_conectada(**self.CON, **kw, t1=(0.4, 0.4), t2=(0.5, 0.5)),
                             zapata_conectada(**self.CON, **kw, t1=0.4, t2=0.5))
        self.assertEqual(zapata_esquinera(**self.ESQ, t_x=(0.5, 0.5), t_y=[0.4, 0.4], t_esq=(0.4, 0.4), Mex=3.0),
                         zapata_esquinera(**self.ESQ, t_x=0.5, t_y=0.4, t_esq=0.4, Mex=3.0))

    def test_los_lados_van_en_x_y_en_y(self):
        """La viga en Y con la columna girada es la misma zapata. En la interior, Mx y My
        también se cruzan."""
        en_x = zapata_conectada(**self.CON, t1=(0.3, 0.6), t2=(0.4, 0.8), M1x=6.0, M1y=4.0, M2x=5.0, M2y=3.0)
        en_y = zapata_conectada(**self.CON, t1=(0.6, 0.3), t2=(0.8, 0.4), M1x=4.0, M1y=6.0, M2x=3.0, M2y=5.0,
                                eje_t1="y")
        for parte in ("exterior", "interior", "viga"):
            self.assertEqual(en_x[parte], en_y[parte], msg=parte)
        a = zapata_esquinera(**self.ESQ, t_esq=(0.3, 0.6), t_x=(0.4, 0.8), t_y=(0.5, 0.7), Mex=2.0, Mey=5.0)
        giro = {"PDx": "PDy", "PLx": "PLy", "Lx": "Ly", "PDy": "PDx", "PLy": "PLx", "Ly": "Lx"}
        b = zapata_esquinera(**{giro.get(k, k): v for k, v in self.ESQ.items()},
                             t_esq=(0.6, 0.3), t_y=(0.8, 0.4), t_x=(0.7, 0.5), Mex=5.0, Mey=2.0)
        self.assertEqual((a["esquinera"]["Lx"], a["esquinera"]["Ly"]), (b["esquinera"]["Ly"], b["esquinera"]["Lx"]))
        self.assertEqual(a["esquinera"]["h"], b["esquinera"]["h"])
        self.assertEqual((a["viga_x"], a["viga_y"]), (b["viga_y"], b["viga_x"]))
        self.assertEqual((a["interior_x"], a["interior_y"]), (b["interior_y"], b["interior_x"]))

    def test_conectada_a_mano(self):
        """Columna de 0.30 a lo largo de la viga y 0.90 a lo largo del lindero."""
        r = zapata_conectada(**self.CON, t1=(0.30, 0.90), t2=(0.40, 1.00))
        e, v = r["exterior"], r["viga"]
        wv = 2.4 * v["b"] * v["h"]
        # el brazo y el voladizo de la viga, con 0.30; el volado de la losa, con 0.90
        self.assertAlmostEqual(e["RN"], (90 * 6.0 + wv * 6.15 ** 2 / 2) / (6.0 - (e["S1"] - 0.30) / 2), delta=0.01)
        lv = (e["T1"] - 0.90) / 2
        self.assertAlmostEqual(e["Mu"], e["RNU"] / e["T1"] * lv ** 2 / 2, delta=0.01)
        Pu, wvu = 1.2 * 63 + 1.6 * 27, 1.2 * wv
        self.assertAlmostEqual(e["RNU"], (Pu * 6.0 + wvu * 6.15 ** 2 / 2) / (6.0 - (e["S1"] - 0.30) / 2), delta=0.01)
        w = e["RNU"] / e["S1"] - wvu
        self.assertAlmostEqual(v["Mu"], w * v["Xo"] ** 2 / 2 - Pu * (v["Xo"] - 0.15), delta=0.1)
        self.assertGreaterEqual(v["b"], min((6.0 - 0.35) / 20, 0.45) - 1e-9)
        # la interior, cuadrada y con la parrilla del voladizo mayor: el de 0.40
        i = r["interior"]
        self.assertAlmostEqual(i["Mu"], i["P2uef"] / i["B"] * ((i["B"] - 0.40) / 2) ** 2 / 2, delta=0.02)
        self.assertIn("columna de 0.30×0.90", " ".join(r["memoria"]))

    def test_la_luz_libre_es_la_de_la_viga(self):
        """De eje a eje, 7.40; libres, 7.40 − (0.30 + 0.40)/2 = 7.05: la viga DES va de 0.3525
        o más, 0.40 (C.21.12.3.2). Con los otros lados daría 0.35."""
        chica = dict(PD1=10.0, PL1=5.0, PD2=40.0, PL2=20.0, L=7.4, sigma_t=2.5, hf=1.0, gamma_m=1.8)
        self.assertEqual(zapata_conectada(**chica, t1=(0.3, 1.2), t2=(0.4, 1.2))["viga"]["b"], 0.40)
        self.assertEqual(zapata_conectada(**chica, t1=(1.2, 0.3), t2=(1.2, 0.4), eje_t1="y")["viga"]["b"], 0.40)
        esq = {**self.ESQ, "PD": 10.0, "PL": 5.0, "Ly": 7.4}
        self.assertEqual(zapata_esquinera(**esq, t_esq=0.3, t_x=0.4, t_y=(1.2, 0.4))["viga_y"]["b"], 0.40)

    def test_nunca_mas_chicas_que_la_columna(self):
        chica = dict(PD1=6.0, PL1=2.0, PD2=6.0, PL2=2.0, L=6.0, sigma_t=3.0, hf=1.0, gamma_m=1.8)
        larga, honda = (zapata_conectada(**chica, t1=t, t2=(0.4, 1.6)) for t in ((0.3, 1.5), (1.5, 0.3)))
        self.assertGreaterEqual(larga["exterior"]["T1"], 1.5)
        self.assertLess(larga["exterior"]["S1"], 1.0)
        self.assertGreaterEqual(honda["exterior"]["S1"], 1.5)
        self.assertLess(honda["exterior"]["T1"], 1.0)
        self.assertGreaterEqual(larga["interior"]["B"], 1.6)
        esq = zapata_esquinera(**{**self.ESQ, "PD": 6.0, "PL": 2.0}, t_esq=(1.5, 0.3), t_x=0.4, t_y=0.4)["esquinera"]
        self.assertGreaterEqual(esq["Lx"], 1.5)
        self.assertLess(esq["Ly"], 1.0)

    def test_columnas_juntas_segun_la_direccion_de_la_viga(self):
        """A 1.00 entre ejes entran una de 0.30 y una de 0.40; que la primera mida 1.80 a lo
        largo del lindero no estorba."""
        k = dict(PD1=4.0, PL1=1.0, PD2=30.0, PL2=10.0, L=1.0, t2=0.4, sigma_t=3.0, hf=1.0, gamma_m=1.8)
        self.assertEqual(zapata_conectada(**k, t1=(0.3, 1.8))["tipo"], "conectada")
        with self.assertRaises(ValueError):
            zapata_conectada(**k, t1=(1.8, 0.3))

    def test_lo_que_se_montan(self):
        r = zapata_conectada(**{**self.CON, "L": 2.2}, t1=(0.3, 0.8), t2=0.4)
        S1, B = r["exterior"]["S1"], r["interior"]["B"]
        self.assertGreater(r["solape"], 0.0)
        self.assertAlmostEqual(r["solape"], S1 - 0.15 + B / 2 - 2.2, places=2)
        r = zapata_esquinera(**{**self.ESQ, "Ly": 2.4, "Lx": 9.0}, t_esq=(0.9, 0.3), t_x=0.4, t_y=0.4)
        self.assertGreater(r["solape"], 0.0)
        self.assertAlmostEqual(r["solape"], r["esquinera"]["Ly"] - 0.15 + r["interior_y"]["B"] / 2 - 2.4, places=2)

    def test_la_interior_punzona_con_sus_dos_lados(self):
        """0.40×1.20: βc = 3, y el momento de cada dirección con su lado (C.11.11.7)."""
        r = zapata_conectada(**self.CON, t1=0.4, t2=(0.40, 1.20), M2x=9.0, M2y=2.0)
        i = r["interior"]
        renglon = [m for m in r["memoria"] if m.startswith("Z.int: P2ef")][0]
        vu, vc = map(float, re.search(r"Vu (\d+\.\d) con el momento \(C\.11\.11\.7\) ≤ φVc (\d+\.\d)", renglon).groups())
        db = DB[int(re.search(r"#(\d+)", i["barras"]).group(1))]
        d, f = i["h"] - 0.075 - db, i["P2uef"] / i["P2ef"]
        V = i["P2uef"] * (1 - (0.40 + d) * (1.20 + d) / i["B"] ** 2)
        self.assertAlmostEqual(vu, TestPunzonamientoConMomento._equivalente(V, 9.0 * f, 2.0 * f, 0.40, 1.20, d), delta=0.15)
        self.assertAlmostEqual(vc, 0.75 * 0.2833333 * 3.193299 * math.sqrt(210) * 2 * (1.6 + 2 * d) * d * 10, delta=0.15)

    def test_la_esquinera_con_sus_dos_lados(self):
        """La viga en X puede ser tan ancha como la columna en Y, y al revés. A la columna le
        cae encima el peso de cada viga en su propio lado."""
        k = {**self.ESQ, "PD": 110.0, "PL": 40.0, "PDx": 200.0, "PDy": 200.0, "sigma_t": 4.0}
        r = zapata_esquinera(**k, t_esq=(0.35, 1.10), t_x=0.6, t_y=0.6)
        e, vx, vy = r["esquinera"], r["viga_x"], r["viga_y"]
        self.assertGreaterEqual(vx["b"], 0.80)                  # P/(31·L) = 0.81, y entra en 1.10
        self.assertLess(vy["b"], vx["b"])                       # arranca de 0.35
        d = peraltes(e["h"], e["barras_x"], e["barras_y"])[2]
        Pu = 1.2 * 110 + 1.6 * 40 + 1.2 * 2.4 * (vx["b"] * vx["h"] * (0.35 + d / 2) + vy["b"] * vy["h"] * (1.10 + d / 2))
        media = (e["RNU"] / e["Lx"] / e["Ly"], 0.0, 0.0)
        V = zapatas._punz_lindero(Pu, media, (0.35, 1.10), d * 100, e["Lx"], e["Ly"], 210.0,
                                  esquina=True)[0]
        renglon = [m for m in r["memoria"] if "punz. de esquina" in m][0]
        self.assertAlmostEqual(float(re.search(r"punz\. de esquina: Vu (\d+\.\d)", renglon).group(1)), V, delta=0.15)

    def test_punzonamiento_de_borde_con_dos_lados(self):
        """Caras de 0.30 + d/2 hacia adentro y 0.90 + d a lo largo, y βc = 3 (C.11.11.2.1(a)):
        0.17·(1 + 2/3) = 0.283 en vez de 0.33."""
        V, fiVc = zapatas._punz_lindero(100.0, (10.0, 0.0, 0.0), (0.30, 0.90), 50.0, 3.0, 4.0, 210.0)
        self.assertAlmostEqual(V, 100.0 - 10.0 * 0.55 * 1.40, places=9)
        self.assertAlmostEqual(fiVc, 0.75 * 0.2833333 * 3.193299 * math.sqrt(210) * 250 * 50 / 1000, places=2)

    def test_datos_que_no_sirven(self):
        for t in ((0.3, 0.0), (0.3,), (0.3, 0.4, 0.5), 0.0, (-0.3, 0.4)):
            with self.assertRaises(ValueError, msg=t) as e:
                zapata_conectada(**self.CON, t1=t, t2=0.4)
            self.assertIn("columna", str(e.exception))


class TestVigaMasAnchaQueAlta(unittest.TestCase):
    """El ancho de arranque, P/(31·L), no tenía tope: con 200 Tn a 2.50 m daba una viga de 2.60 de
    ancho por 0.40 de alto. Con una columna de 0.40, en DES no puede pasar de 1.00 (C.21.5.1.4)."""

    def test_arranca_cuadrada_como_mucho(self):
        self.assertEqual(zapatas._seccion_viga(200, 2.5, 2.05), (0.40, 0.40))
        self.assertEqual(zapatas._seccion_viga(120, 5.0, 4.55), (0.75, 0.75))             # 0.774
        self.assertEqual(zapatas._seccion_viga(60, 5.0, 4.55), (0.40, 0.75))              # 0.387

    def test_ninguna_sale_mas_ancha_que_alta(self):
        for P1, L, st in itertools.product((40.0, 80.0, 120.0, 200.0), (2.5, 3.5, 5.0, 7.0), (2.5, 4.0)):
            r = zapata_conectada(0.7 * P1, 0.3 * P1, 90.0, 40.0, L=L, t1=0.4, t2=0.5, sigma_t=st, hf=1.2,
                                 gamma_m=1.8)
            self.assertLessEqual(r["viga"]["b"], r["viga"]["h"], msg=(P1, L, st))

    def test_una_zapata_muy_larga_se_avisa(self):
        r = zapata_conectada(140.0, 60.0, 56.0, 24.0, L=2.5, t1=0.4, t2=0.5, sigma_t=1.5, hf=1.2, gamma_m=1.8)
        self.assertGreater(r["exterior"]["T1"], 6)
        self.assertIn("m a lo largo del lindero: revisar tipología", " ".join(r["memoria"]))
        r = zapata_conectada(**TestVigaConMomento.CON)
        self.assertNotIn("a lo largo del lindero: revisar", " ".join(r["memoria"]))


class TestVigaConMomento(unittest.TestCase):
    """El momento de la columna del lindero lo puede tomar la zapata, con su presión, o la viga,
    que es más rígida: las dos lo aguantan entero. Solo lo miraba la zapata, y la viga quedaba
    corta en 74 de 108 casos."""

    CON = dict(PD1=63.0, PL1=27.0, PD2=90.0, PL2=40.0, L=6.0, t1=0.4, t2=0.5, sigma_t=2.5, hf=1.0,
               gamma_m=1.8)

    def _a_mano(self, r, M):
        """(momento mayor, el que llega a la otra columna) por equilibrio, con cargas últimas."""
        v, S1, Pu = r["viga"], r["exterior"]["S1"], 1.2 * 63 + 1.6 * 27
        Mu, w = M * Pu / 90, 1.2 * v["b"] * v["h"] * 2.4
        RNU = (Pu * 6 + w * 6.2 ** 2 / 2 + Mu) / (6 - S1 / 2 + 0.2)
        q = RNU / S1 - w
        x = Pu / q
        return (q * x ** 2 / 2 - Pu * (x - 0.2) - Mu,
                RNU * (6.2 - S1 / 2) - Pu * 6 - w * 6.2 ** 2 / 2 - Mu)

    def test_equilibrio(self):
        for M in (0.0, 9.0, 18.0):
            r = zapata_conectada(**self.CON, M1y=M)
            mayor, al_final = self._a_mano(r, M)
            self.assertAlmostEqual(r["viga"]["Mu"], mayor, delta=0.01)
            self.assertAlmostEqual(al_final, 0.0, places=9)
        self.assertIn("lo aguantan enteros la zapata y la viga", " ".join(r["memoria"]))

    def test_solo_el_que_va_a_lo_largo_de_la_viga_y_en_los_dos_sentidos(self):
        fija = dict(self.CON, S1=1.6, b_viga=0.7, h_viga=0.9)
        sin, transversal = (zapata_conectada(**fija, M1x=m)["viga"] for m in (0.0, 9.0))
        self.assertEqual(sin, transversal)
        ida, vuelta = (zapata_conectada(**fija, M1y=m)["viga"] for m in (9.0, -9.0))
        self.assertEqual(ida, vuelta)
        self.assertGreater(-ida["Mu"], -sin["Mu"] + 11.88)
        en_y = zapata_conectada(**fija, M1x=9.0, eje_t1="y")["viga"]
        self.assertEqual(ida, en_y)

    def test_al_reves_pide_acero_abajo(self):
        """Pu 50 a 0.25 del borde, RNU 55 en 0.60 y 60 Tn·m: en la cara de la columna quedan
        60 + (55/0.60 − 0.5)·0.5²/2 − 50·0.25 = 58.9 Tn·m con la tracción abajo."""
        v, _ = zapatas._viga_conexion(50.0, 55.0, 0.6, 0.5, 0.5, 0.5, 0.8, 210.0, 4200.0, M=60.0)
        d = zapatas._d_util(0.8, 2.54)
        self.assertAlmostEqual(v["As_inf"], flexion.as_flexion(58.896, 50.0, d, 210.0, 4200.0), delta=0.02)
        self.assertGreater(v["As_inf"], v["As_sup"] / 2)

    def test_la_interior_recibe_o_pierde_lo_que_mueve_el_momento(self):
        """M/brazo, para los dos lados: carga más el suelo, o levanta la columna que sujeta."""
        fija = dict(self.CON, S1=3.0, b_viga=0.7, h_viga=0.9)
        w = 0.7 * 0.9 * 2.4
        for M in (0.0, 9.0):
            r = zapata_conectada(**fija, M1y=M)
            brazo = 6 - r["exterior"]["S1"] / 2 + 0.2
            for clave, P1, P2, f, fM in (("P2ef", 63.0, 130.0, 1.0, 1.0), ("P2uef", 75.6, 172.0, 1.2, 1.32)):
                RN = (P1 * 6 + f * w * 6.2 ** 2 / 2) / brazo            # sin la viva de la exterior
                self.assertAlmostEqual(r["interior"][clave], P1 + P2 + f * w * 6.2 - RN
                                       + M * fM / brazo, delta=0.006, msg=(M, clave))
        # mayorada, la viga levanta 29.03 Tn (brazo 4.70), o 37.97 + 2.67 con el momento (brazo 4.45):
        # la muerta de la interior, 0.8 de lo que pesa, tiene que ser 24.2 o 33.9
        for P2, M, alcanza in ((30.0, 0.0, False), (30.5, 0.0, True), (42.0, 9.0, False), (42.0, -9.0, False),
                               (42.5, 9.0, True)):
            r = zapata_conectada(**{**fija, "PD2": 0.8 * P2, "PL2": 0.2 * P2}, M1y=M)["interior"]
            self.assertGreater(r["P2ef"], 0)
            self.assertIs(r["cumple_presion"], alcanza, msg=(P2, M))
        r = zapata_conectada(**{**fija, "PD2": 24.0, "PL2": 6.0}, M1y=9.0)
        self.assertIn("la viga levanta esa columna", " ".join(r["memoria"]))
        # con 42.5 Tn quedan 12.0 si la exterior tiene su viva y el momento levanta: 4 Tn·m en la
        # columna interior caen a 0.33 m del centro, y la zapata tiene que medir seis veces eso
        r = zapata_conectada(**{**fija, "PD2": 34.0, "PL2": 8.5}, M1y=9.0, M2x=4.0)
        brazo = 6 - r["exterior"]["S1"] / 2 + 0.2
        menor = 42.5 + 90 + w * 6.2 - (90 * 6 + w * 6.2 ** 2 / 2) / brazo - 9 / brazo
        self.assertAlmostEqual(menor, 11.97, delta=0.01)
        self.assertGreaterEqual(r["interior"]["B"], 6 * 4.0 / menor - 0.01)
        self.assertLess(r["interior"]["B"], 6 * 4.0 / menor + 0.05)

    def test_esquinera(self):
        """R y las dos fuerzas de las vecinas, resueltas aparte como tres ecuaciones."""
        P, A, B, Lx, Ly, tx, ty, wx, wy, Mx, My = 70.0, 2.2, 2.6, 6.0, 5.5, 0.4, 0.5, 1.2, 1.4, 7.0, 4.0
        Wx, Wy = wx * (Lx + tx / 2), wy * (Ly + ty / 2)
        ex, ey = (A - tx) / 2, (B - ty) / 2
        esperado = np.linalg.solve(
            [[1, -1, -1], [ex, -Lx, 0], [ey, 0, -Ly]],
            [P + Wx + Wy, Wx * (Lx / 2 - tx / 4) - Mx, Wy * (Ly / 2 - ty / 4) - My])
        for a, b in zip(zapatas._equilibrio_esquina(P, A, B, Lx, Ly, (tx, ty), wx, wy, (Mx, My)), esperado):
            self.assertAlmostEqual(a, b, places=9)
        E = dict(TestColumnasRectangulares.ESQ, t_esq=(0.4, 0.5), t_x=0.5, t_y=0.5)
        r = zapata_esquinera(**E, Mex=5.0, Mey=8.0)
        z, vx, vy, Pu = r["esquinera"], r["viga_x"], r["viga_y"], 1.2 * 50 + 1.6 * 20
        w = [1.2 * v["b"] * v["h"] * 2.4 for v in (vx, vy)]
        f = Pu / 70
        Ru, *H = zapatas._equilibrio_esquina(Pu, z["Lx"], z["Ly"], 6.0, 5.5, (0.4, 0.5), *w, (8 * f, 5 * f))
        for v, lado, t, wi, M, otra, L in ((vx, z["Lx"], 0.4, w[0], 8 * f, H[1] + w[1] * 5.75, 0),
                                           (vy, z["Ly"], 0.5, w[1], 5 * f, H[0] + w[0] * 6.2, 1)):
            q = Ru / lado - wi
            x = (Pu + otra) / q
            self.assertAlmostEqual(v["Mu"], q * x ** 2 / 2 - (Pu + otra) * (x - t / 2) - M, delta=0.01, msg=L)
        sin = zapatas._equilibrio_esquina(70.0, z["Lx"], z["Ly"], 6.0, 5.5, (0.4, 0.5), w[0] / 1.2, w[1] / 1.2)
        con = zapatas._equilibrio_esquina(70.0, z["Lx"], z["Ly"], 6.0, 5.5, (0.4, 0.5), w[0] / 1.2, w[1] / 1.2, (8.0, 5.0))
        sin_u = zapatas._equilibrio_esquina(Pu, z["Lx"], z["Ly"], 6.0, 5.5, (0.4, 0.5), *w)
        # a las vecinas les llega más si la viva de la esquina no está
        D = zapatas._equilibrio_esquina(50.0, z["Lx"], z["Ly"], 6.0, 5.5, (0.4, 0.5), w[0] / 1.2, w[1] / 1.2)
        D_u = zapatas._equilibrio_esquina(60.0, z["Lx"], z["Ly"], 6.0, 5.5, (0.4, 0.5), *w)
        for lado, i, P2, P2u in (("interior_x", 1, 130.0, 172.0), ("interior_y", 2, 110.0, 144.0)):
            self.assertAlmostEqual(r[lado]["P2ef"], P2 - D[i] + (con[i] - sin[i]), delta=0.01)
            self.assertAlmostEqual(r[lado]["P2uef"], P2u - D_u[i] + (H[i - 1] - sin_u[i]), delta=0.01)
        self.assertEqual(r, zapata_esquinera(**E, Mex=-5.0, Mey=-8.0))

    def test_fuerza_de_amarre(self):
        """A.3.6.4.2: 0.25·Aa por la carga de la columna que más tiene, 0.25·0.25·172 = 10.75 Tn.
        Repartida arriba y abajo son 10750/(0.9·4200)/2 = 1.422 cm² en cada cara."""
        fija = dict(self.CON, S1=1.8, b_viga=0.5, h_viga=0.7)
        sin, con = zapata_conectada(**fija), zapata_conectada(**fija, Aa=0.25)
        self.assertAlmostEqual(con["viga"]["T"], 10.75, places=6)
        self.assertAlmostEqual(con["viga"]["As_sup"] - sin["viga"]["As_sup"], 1.422, delta=0.001)
        self.assertAlmostEqual(con["viga"]["As_inf"], sin["viga"]["As_sup"] / 2 + 1.422, delta=0.01)
        self.assertIsNone(sin["viga"]["T"])
        E = dict(TestColumnasRectangulares.ESQ, t_esq=0.4, t_x=0.5, t_y=0.5)
        esq = zapata_esquinera(**E, Aa=0.20)
        self.assertAlmostEqual(esq["viga_x"]["T"], 0.05 * (1.2 * 90 + 1.6 * 40), places=6)
        self.assertAlmostEqual(esq["viga_y"]["T"], 0.05 * (1.2 * 80 + 1.6 * 30), places=6)
        for r, falta in ((sin, 1), (con, 0), (zapata_esquinera(**E), 1), (esq, 0)):
            self.assertEqual(sum("A.3.6.4.2" in m and "Sin revisar" in m for m in r["memoria"]), falta)
        with self.assertRaisesRegex(ValueError, "Aa"):
            zapata_conectada(**fija, Aa=-0.1)


class TestArranques(unittest.TestCase):
    """El paso de la columna a la zapata (C.15.8). No se revisaba: con barras #6, a 9 de cada
    10 zapatas aisladas les faltaba alto para desarrollarlas."""

    CHICA = dict(PD=10.5, PL=4.5, sigma_t=1.5, hf=1.5, gamma_m=1.8, t1=0.4, t2=0.4)

    def test_a_mano(self):
        """Columna de 0.40×0.40 con 8 #5 y f'c 210. Aplastamiento: 0.65·0.85·210·1600 = 185.6 Tn.
        Cruzan por lo menos 0.005·1600 = 8 cm² y hay 15.92. Largo: 21.79·1.59 = 34.64 cm. Con 45
        de alto la parrilla es de #5 y quedan 45 − 7.5 − 3.18 = 34.32; con 50, de #6 y 38.68."""
        sin = zapatas.zapata_aislada(**self.CHICA)
        r = zapatas.zapata_aislada(**self.CHICA, arranques=(8, 5))
        self.assertEqual((sin["h"], r["h"]), (0.30, 0.50))
        self.assertIn("(#6)", r["barras"])
        u = r["arranques"]
        self.assertAlmostEqual(u["apoyo"], 185.64, places=2)
        self.assertAlmostEqual(u["As_pide"], 8.0, places=9)
        self.assertAlmostEqual(u["As_hay"], 15.92, places=9)
        self.assertAlmostEqual(u["largo"], 34.64, delta=0.01)
        self.assertAlmostEqual(u["hay"], 38.68, places=6)
        self.assertTrue(u["cumple"] and r["cumple_todo"])
        self.assertIn("se desarrollan en 35 cm ≤ 39", " ".join(r["memoria"]))

    def test_lo_que_no_pasa_por_aplastamiento_va_por_las_barras(self):
        """0.30×0.30 con Pu = 158.4 Tn: por el concreto pasan 104.42 y las otras 53.98 piden
        53980/(0.65·4200) = 19.77 cm²."""
        for barras, cumple in (((8, 6), True), ((8, 5), False)):
            r = zapatas.zapata_aislada(84.0, 36.0, 2.0, 1.5, 1.8, 0.3, 0.3, arranques=barras)
            self.assertAlmostEqual(r["arranques"]["As_pide"], 19.77, delta=0.01)
            self.assertEqual((r["arranques"]["cumple"], r["cumple_todo"]), (cumple, cumple))
        self.assertIn("Pu 158.4 > 104.4 Tn", " ".join(r["memoria"]))
        self.assertIn("15.9 cm² < 19.8", " ".join(r["memoria"]))

    def test_el_minimo_que_cruza(self):
        r = zapatas.zapata_aislada(**self.CHICA, arranques=(6, 4))                # 7.74 de 8 cm²
        self.assertEqual((r["arranques"]["cumple"], r["cumple_todo"]), (False, False))

    def test_sin_las_barras_lo_dice(self):
        for r in (zapatas.zapata_aislada(**self.CHICA), zapatas.zapata_conectada(**TestColumnasRectangulares.CON, t1=0.4, t2=0.5),
                  zapatas.zapata_esquinera(**TestColumnasRectangulares.ESQ, t_esq=0.4, t_x=0.5, t_y=0.5)):
            self.assertEqual(sum("Sin revisar" in m and "C.15.8" in m for m in r["memoria"]), 1)
            self.assertEqual((r["cumple_arranques"], r["cumple_todo"]), (None, True))
        self.assertIsNone(zapatas.zapata_aislada(**self.CHICA)["arranques"])

    def test_barras_que_no_existen(self):
        for barras in ((8, 3), (8, 9), (0, 5), (-4, 5), 5):
            with self.assertRaisesRegex(ValueError, "arranques", msg=barras):
                zapatas.zapata_aislada(**self.CHICA, arranques=barras)

    def test_si_ni_el_tope_alcanza(self):
        """Con f'c 175 y fy 5250, una #8 pide 0.24·514.8/4.143·2.54 = 75.8 cm; con h_max de 60 no
        entra, y la zapata no cumple."""
        with patch.object(zapatas, "H_MAX_AISLADA", 0.60):
            r = zapatas.zapata_aislada(**self.CHICA, fc=175.0, fy=5250.0, arranques=(8, 8))
        self.assertEqual((r["h"], r["arranques"]["cumple"], r["cumple_todo"]), (0.60, False, False))
        self.assertIn("se desarrollan en 76 cm > ", " ".join(r["memoria"]))

    def test_cada_columna_con_su_carga_y_sus_lados(self):
        """La carga última de cada columna, no la que baja al suelo después de lo que la viga
        levanta; y el área de sus dos lados."""
        C, E = TestColumnasRectangulares.CON, TestColumnasRectangulares.ESQ
        a = zapatas.zapata_aislada(**{**self.CHICA, "t2": 0.6}, arranques=(8, 5))
        c = zapatas.zapata_conectada(**C, t1=(0.4, 0.6), t2=(0.5, 0.3), arranques1=(9, 5), arranques2=(10, 6))
        e = zapatas.zapata_esquinera(**E, t_esq=(0.4, 0.5), t_x=(0.5, 0.3), t_y=(0.3, 0.6),
                                     arranques_esq=(11, 5), arranques_x=(12, 5), arranques_y=(13, 5))
        for r, dato, z, PD, PL, A1, As in (
                (a, "arranques", a, 10.5, 4.5, 2400, 8 * 1.99),
                (c, "arranques1", c["exterior"], C["PD1"], C["PL1"], 2400, 9 * 1.99),
                (c, "arranques2", c["interior"], C["PD2"], C["PL2"], 1500, 10 * 2.84),
                (e, "arranques_esq", e["esquinera"], E["PD"], E["PL"], 2000, 11 * 1.99),
                (e, "arranques_x", e["interior_x"], E["PDx"], E["PLx"], 1500, 12 * 1.99),
                (e, "arranques_y", e["interior_y"], E["PDy"], E["PLy"], 1800, 13 * 1.99)):
            u = z["arranques"]
            for clave, esperado in (("Pu", 1.2 * PD + 1.6 * PL), ("As_hay", As), ("apoyo", 0.116025 * A1)):
                self.assertAlmostEqual(u[clave], esperado, places=6, msg=(dato, clave))
            self.assertIn(f"({dato}, C.15.8): Pu {u['Pu']:.1f}", " ".join(r["memoria"]))
            self.assertIn(f"cruzan: {As:.1f} cm²", " ".join(r["memoria"]))
            self.assertTrue(r["cumple_arranques"] and r["cumple_todo"], msg=dato)
        # con una sin dar no se puede decir que cumplen
        c = zapatas.zapata_conectada(**C, t1=0.4, t2=0.5, arranques2=(10, 6))
        self.assertEqual((c["cumple_arranques"], c["cumple_todo"]), (None, True))

    def test_conectada_y_esquinera(self):
        """Cada columna con las suyas, y la carga de la columna, no la que baja al suelo."""
        base = zapatas.zapata_conectada(**TestColumnasRectangulares.CON, t1=0.4, t2=0.5)
        r = zapatas.zapata_conectada(**TestColumnasRectangulares.CON, t1=0.4, t2=0.5,
                                     arranques1=(8, 8), arranques2=(12, 7))
        for lado, n, area, lados, db in (("exterior", 8, 5.10, 1600, 2.54), ("interior", 12, 3.87, 2500, 2.22)):
            u = r[lado]["arranques"]
            self.assertAlmostEqual(u["As_hay"], n * area, places=6)
            self.assertAlmostEqual(u["apoyo"], 0.65 * 0.85 * 0.210 * lados, places=6)
            self.assertGreaterEqual(u["hay"], u["largo"])
            self.assertAlmostEqual(u["largo"], flexion.desarrollo_a_compresion(db, 210.0, 4200.0), places=9)
            self.assertGreater(r[lado]["h"], base[lado]["h"])
        self.assertAlmostEqual(r["interior"]["arranques"]["Pu"], 1.2 * TestColumnasRectangulares.CON["PD2"]
                               + 1.6 * TestColumnasRectangulares.CON["PL2"], places=6)
        malo = zapatas.zapata_conectada(**TestColumnasRectangulares.CON, t1=0.4, t2=0.5, arranques2=(4, 4))
        self.assertEqual((malo["interior"]["arranques"]["cumple"], malo["cumple_todo"]), (False, False))
        self.assertIsNone(malo["exterior"]["arranques"])
        self.assertEqual(sum("Sin revisar" in m and "C.15.8" in m for m in malo["memoria"]), 1)
        e = zapatas.zapata_esquinera(**TestColumnasRectangulares.ESQ, t_esq=0.4, t_x=0.5, t_y=0.5,
                                     arranques_esq=(8, 6), arranques_x=(12, 6), arranques_y=(10, 6))
        for z, n in (("esquinera", 8), ("interior_x", 12), ("interior_y", 10)):
            self.assertAlmostEqual(e[z]["arranques"]["As_hay"], n * 2.84, places=6)
            self.assertGreaterEqual(e[z]["arranques"]["hay"], e[z]["arranques"]["largo"])
        malo = zapatas.zapata_esquinera(**TestColumnasRectangulares.ESQ, t_esq=0.4, t_x=0.5, t_y=0.5,
                                        arranques_esq=(4, 4))
        self.assertFalse(malo["cumple_todo"])


class TestAnclajeDeLaParrilla(unittest.TestCase):
    """C.15.6: las barras se desarrollan desde la cara de la columna hasta el borde. No se
    revisaba, y una de cada cinco zapatas aisladas chicas necesita gancho."""

    def _formas(self, r, *claves):
        return [r[k]["forma"] for k in claves]

    def test_recta_o_con_gancho(self):
        # 1.15×1.15 con columna de 0.50: vuela 0.325, quedan 25 cm y una #4 recta pide 33.5
        r = zapatas.zapata_aislada(10.5, 4.5, 1.5, 1.5, 1.8, 0.5, 0.5)
        self.assertEqual(r["B"], 1.15)
        self.assertEqual(self._formas(r, "anclaje_x", "anclaje_y"), ["con gancho", "con gancho"])
        self.assertAlmostEqual(r["anclaje_x"]["hay"], 25.0, places=6)
        self.assertAlmostEqual(r["anclaje_x"]["recta"], 33.53, delta=0.01)
        self.assertEqual(r["anclaje_x"]["gancho"], 15.0)
        self.assertIn("con gancho de 90° (rectas piden 34 cm y hay 25)", " ".join(r["memoria"]))
        # con columna de 0.30 vuela 0.425 y quedan 35 cm
        r = zapatas.zapata_aislada(10.5, 4.5, 1.5, 1.5, 1.8, 0.3, 0.3)
        self.assertEqual((r["B"], r["anclaje_x"]["forma"]), (1.15, "rectas"))
        # 0.30×0.60: en X vuela 0.425 y en Y, 0.275
        r = zapatas.zapata_aislada(10.5, 4.5, 1.5, 1.5, 1.8, 0.3, 0.6)
        self.assertEqual(self._formas(r, "anclaje_x", "anclaje_y"), ["rectas", "con gancho"])
        self.assertIn("X rectas · Y con gancho de 90°", " ".join(r["memoria"]))
        # con más vuelo entran rectas
        r = zapatas.zapata_aislada(42.0, 18.0, 1.5, 1.5, 1.8, 0.3, 0.3)
        self.assertEqual(self._formas(r, "anclaje_x", "anclaje_y"), ["rectas", "rectas"])
        self.assertIn("Anclaje desde la cara de la columna (C.15.6): rectas", " ".join(r["memoria"]))

    def test_cuenta_a_mano(self):
        """Barras #5 cada 15 cm en 1.50 de ancho con 10 Tn·m: As 8.38 de 19.9 cm² puestos,
        0.42 de su resistencia. La recta pide los 41.98 completos: en un edificio DES no se
        descuenta el acero de más (C.12.2.5). Daba 17.7, y mandaba el mínimo de 30."""
        c = dict(n=10, db=1.59, d=31.7, uso=0.42)
        a = zapatas._anclaje(c, 10.0, 1.50, 0.80, 0.40, 210.0, 4200.0)
        self.assertEqual(a["forma"], "rectas")
        self.assertAlmostEqual(a["recta"], 41.98, delta=0.01)
        self.assertAlmostEqual(a["hay"], 72.5, places=9)
        # el gancho sí lo descuenta (C.12.5.3(d)): 0.7·0.24·4200/√210·1.59·0.42 = 10.2, y mandan 15
        self.assertEqual(a["gancho"], 15.0)
        # una #4 con f'c = 350 pide 26, el mínimo es 30, y volando 0.375 quedan los 30 justos
        a = zapatas._anclaje({**c, "db": 1.27}, 10.0, 1.50, (1.15 - 0.40) / 2, 0.40, 350.0, 4200.0)
        self.assertEqual((a["forma"], a["recta"], a["hay"]), ("rectas", 30.0, 30.0))
        # separadas 7.5 entre ejes manda la separación: cb = 3.75, 41.98·2.5/2.358 = 44.5
        a = zapatas._anclaje({**c, "n": 19, "uso": 1.0}, 40.0, 1.50, 0.50, 0.40, 210.0, 4200.0)
        self.assertAlmostEqual(a["recta"], 44.50, delta=0.05)
        self.assertEqual(a["forma"], "con gancho")                              # hay 42.5
        # y si el borde está más cerca, el recubrimiento: con d = 37, cb = 3
        a = zapatas._anclaje({**c, "d": 37.0, "uso": 1.0}, 40.0, 1.50, 0.50, 0.40, 210.0, 4200.0)
        self.assertAlmostEqual(a["recta"], 41.98 * 2.5 / (3.0 / 1.59), delta=0.05)

    def test_cuanto_trabaja_la_capa(self):
        """El acero que pide el momento sobre el que hay; el de la franja central, con su γs."""
        c = zapatas._capa(20.0, 1.0, 0.50, 210.0, 4200.0, 0.0, 1.3)
        As = flexion.as_flexion(20.0, 100.0, c["d"], 210.0, 4200.0)
        self.assertAlmostEqual(c["uso"], 1.3 * As / c["As_prop"], places=3)

    def test_vuela_lo_que_pide_el_gancho_mas_corto(self):
        """15 cm (C.12.5.1) y 7.5 de recubrimiento. Con una columna de 0.50 y buen suelo la zapata
        salía de 0.85, y a la barra le quedaban 10 cm."""
        r = zapatas.zapata_aislada(10.5, 4.5, 4.0, 1.5, 1.8, 0.5, 0.5)
        self.assertEqual((r["B"], r["cumple_todo"]), (0.95, True))
        self.assertEqual(self._formas(r, "anclaje_x", "anclaje_y"), ["con gancho", "con gancho"])
        r = zapatas.zapata_aislada(10.5, 4.5, 4.0, 1.5, 1.8, 1.0, 0.4)
        self.assertEqual(r["B"], 1.45)
        c = zapatas.zapata_conectada(7.0, 3.0, 14.0, 6.0, L=5.0, t1=(0.4, 0.9), t2=(0.4, 0.9), sigma_t=4.0,
                                     hf=1.0, gamma_m=1.8)
        self.assertEqual((c["exterior"]["T1"], c["interior"]["B"]), (1.35, 1.35))
        e = zapatas.zapata_esquinera(7.0, 3.0, 14.0, 6.0, 5.0, 0.9, 14.0, 6.0, 5.0, 0.9, (0.7, 0.9), 4.0, 1.0, 1.8)
        self.assertEqual((e["esquinera"]["Lx"], e["esquinera"]["Ly"]), (0.95, 1.15))
        self.assertEqual(e["interior_x"]["B"], 1.35)

    def test_si_no_se_puede_anclar_crece(self):
        """Una capa que no se desarrolla cuenta como flexión que no cumple."""
        corta = (3.0, 1.0, 0.18)
        x, _ = zapatas._parrilla(corta, corta, 0.30, 210.0, 4200.0)
        self.assertEqual((x["anclaje"]["forma"], x["permitida"]), ("no alcanza", False))
        x, _ = zapatas._parrilla(corta, corta, 0.45, 210.0, 4200.0)
        self.assertEqual((x["anclaje"]["forma"], x["permitida"]), ("no alcanza", False))
        larga = (3.0, 1.0, 0.24)
        x, _ = zapatas._parrilla(larga, larga, 0.30, 210.0, 4200.0)
        self.assertEqual((x["anclaje"]["forma"], x["permitida"]), ("con gancho", True))

    def test_todas_las_zapatas_lo_dicen(self):
        con = zapatas.zapata_conectada(**TestColumnasRectangulares.CON, t1=0.4, t2=0.5)
        esq = zapatas.zapata_esquinera(**TestColumnasRectangulares.ESQ, t_esq=0.4, t_x=0.5, t_y=0.5)
        for r, claves in ((con["exterior"], ["anclaje"]), (con["interior"], ["anclaje"]),
                          (esq["esquinera"], ["anclaje_x", "anclaje_y"]), (esq["interior_x"], ["anclaje"])):
            for k in claves:
                self.assertIn(r[k]["forma"], ("rectas", "con gancho"))
        self.assertEqual(sum("Anclaje desde" in m for m in con["memoria"]), 2)
        self.assertEqual(sum("Anclaje desde" in m for m in esq["memoria"]), 3)


class TestSolapesZapatas(unittest.TestCase):
    """Detección de zapatas que se solapan → señal de que van combinadas/mat."""

    def _pr(self, B):
        # dos columnas a 2 m con zapatas aisladas B×B → se solapan si B > 2
        return {"cimentacion": {
            "reacciones": [{"nudo": "1", "x": 0.0, "y": 0.0},
                           {"nudo": "2", "x": 2.0, "y": 0.0}],
            "zapatas": [{"tipo": "aislada", "nudos": ["1"], "resultado": {"B": B}},
                        {"tipo": "aislada", "nudos": ["2"], "resultado": {"B": B}}]}}

    def test_el_lado_de_la_columna_en_cada_direccion(self):
        """C120x30 con la viga en Y: la zapata de 2.00 arranca a 0.15 del eje y llega a 1.85.
        Tomaba 1.20 en las dos direcciones y no veía que se monta con la de al lado. Con
        «C27.5x30» leía 5 cm."""
        def grupos(col, y):
            return zapatas.solapes_zapatas({
                "geometria": {"secciones": {"col": col}},
                "cimentacion": {
                    "reacciones": [{"nudo": "1", "x": 0.0, "y": 0.0}, {"nudo": "2", "x": 0.0, "y": 9.0},
                                   {"nudo": "3", "x": 0.0, "y": y}],
                    "zapatas": [{"tipo": "conectada", "nudos": ["1", "2"],
                                 "resultado": {"exterior": {"T1": 2.0, "S1": 2.0}, "interior": {"B": 1.0}}},
                                {"tipo": "aislada", "nudos": ["3"], "resultado": {"B": 1.0}}]}})
        self.assertEqual(grupos("C120x30", 2.19), [["1", "3"]])
        self.assertEqual(grupos("C120x30", 2.21), [])
        self.assertEqual(grupos("C30x120", 1.74), [["1", "3"]])
        self.assertEqual(grupos("C30x120", 1.76), [])
        self.assertEqual(grupos("C27.5x27.5", 2.20), [["1", "3"]])        # hasta 1.8625
        self.assertEqual(grupos("C27.5x27.5", 2.23), [])

    def test_no_solapan_cuando_caben(self):
        from engine.zapatas import solapes_zapatas
        self.assertEqual(solapes_zapatas(self._pr(1.5)), [])     # 1.5 < 2 → no se tocan

    def test_solapan_cuando_grandes(self):
        from engine.zapatas import solapes_zapatas
        self.assertEqual(solapes_zapatas(self._pr(3.0)), [["1", "2"]])   # 3.0 > 2 → un grupo

    @staticmethod
    def _planta(nudos, *zapatas):
        """`nudos`: {nudo: (x, y)}; cada zapata, (tipo, nudos, resultado). Columnas de 0.40."""
        from engine.zapatas import solapes_zapatas
        return solapes_zapatas({"cimentacion": {
            "reacciones": [{"nudo": n, "x": x, "y": y} for n, (x, y) in nudos.items()],
            "zapatas": [{"tipo": t, "nudos": list(nn), "resultado": r}
                        for t, nn, r in zapatas]}})

    def test_la_exterior_va_larga_por_el_lindero(self):
        """T1 = 3.00 va a lo largo del lindero y S1 = 1.20 a lo largo de la viga: la zapata
        ocupa 1.50 a cada lado de la columna y solo 1.00 hacia adentro."""
        con = ("conectada", "12", {"exterior": {"T1": 3.0, "S1": 1.2}, "interior": {"B": 1.0}})
        ais = ("aislada", "3", {"B": 1.0})
        for ux, uy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            with self.subTest(viga=(ux, uy)):
                def planta(largo, lado):
                    return self._planta({"1": (0, 0), "2": (5 * ux, 5 * uy),
                                         "3": (largo * ux - lado * uy, largo * uy + lado * ux)},
                                        con, ais)
                self.assertEqual(planta(0.0, 1.8), [["1", "3"]])   # 1.30 < 1.50
                self.assertEqual(planta(0.0, -1.8), [["1", "3"]])
                self.assertEqual(planta(1.2, 0.0), [["1", "3"]])   # 0.70 < 1.00
                self.assertEqual(planta(1.5, 0.0), [])             # 1.00: se tocan apenas
                self.assertEqual(planta(-1.0, 0.0), [])            # del otro lado del lindero

    def test_la_esquinera_tambien_ocupa_lugar(self):
        """Lx = 3.00 y Ly = 1.50, desde la esquina hacia las dos vecinas: 2.80 y 1.30."""
        esq = ("esquinera", "123", {"esquinera": {"Lx": 3.0, "Ly": 1.5},
                                    "interior_x": {"B": 1.0}, "interior_y": {"B": 1.0}})
        ais = ("aislada", "4", {"B": 1.0})
        for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            with self.subTest(hacia=(sx, sy)):
                def planta(x, y):
                    return self._planta({"1": (0, 0), "2": (5 * sx, 0), "3": (0, 5 * sy),
                                         "4": (x * sx, y * sy)}, esq, ais)
                self.assertEqual(planta(3.0, 1.0), [["1", "4"]])   # 2.50 < 2.80
                self.assertEqual(planta(1.0, 2.2), [])             # 1.70 > 1.30
                self.assertEqual(planta(1.0, -1.0), [])            # fuera del lote

    def test_la_esquinera_se_monta_sobre_su_vecina(self):
        esq = ("esquinera", "123", {"esquinera": {"Lx": 2.9, "Ly": 1.5},
                                    "interior_x": {"B": 3.0}, "interior_y": {"B": 1.0}})
        self.assertEqual(self._planta({"1": (0, 0), "2": (3.2, 0), "3": (0, 5)}, esq),
                         [["1", "2"]])

    def test_una_interior_con_dos_vigas_va_con_la_zapata_mayor(self):
        """La columna 2 sujeta las vigas de la 1 y de la 4: sale con 1.00 de una y 3.00 de otra."""
        def con(n, b):
            return ("conectada", n, {"exterior": {"T1": 1.0, "S1": 1.0}, "interior": {"B": b}})
        nudos = {"1": (0, 0), "2": (5, 0), "4": (10, 0), "3": (5, 1.8)}
        ais = ("aislada", "3", {"B": 1.0})
        for a, b in ((1.0, 3.0), (3.0, 1.0)):
            with self.subTest(a=a, b=b):
                self.assertEqual(self._planta(nudos, con("12", a), con("42", b), ais),
                                 [["2", "3"]])

    def test_la_zapata_propia_manda_sobre_la_de_la_viga(self):
        """La 2 tiene su aislada de 1.00: no cuenta la de 3.00 que le puso la conectada."""
        con = ("conectada", "12", {"exterior": {"T1": 1.0, "S1": 1.0}, "interior": {"B": 3.0}})
        nudos = {"1": (0, 0), "2": (5, 0), "3": (5, 1.8)}
        self.assertEqual(self._planta(nudos, con, ("aislada", "2", {"B": 1.0}),
                                      ("aislada", "3", {"B": 1.0})), [])


class TestAmarre(unittest.TestCase):
    """Malla de amarre: ata columnas adyacentes (grilla) que no tengan viga de conexión."""

    def _grid(self, zaps):
        # 2×2: nudos 1(0,0) 2(4,0) 3(0,3) 4(4,3)
        return {"cimentacion": {
            "reacciones": [{"nudo": "1", "x": 0.0, "y": 0.0}, {"nudo": "2", "x": 4.0, "y": 0.0},
                           {"nudo": "3", "x": 0.0, "y": 3.0}, {"nudo": "4", "x": 4.0, "y": 3.0}],
            "zapatas": zaps}}

    def test_grilla_completa(self):
        from engine.zapatas import amarre_pares
        zaps = [{"tipo": "aislada", "nudos": [n]} for n in ("1", "2", "3", "4")]
        pares = {frozenset(p) for p in amarre_pares(self._grid(zaps))}
        # las 4 aristas del cuadrado: 1-2, 3-4 (en X) y 1-3, 2-4 (en Y); NO las diagonales
        self.assertEqual(pares, {frozenset(("1", "2")), frozenset(("3", "4")),
                                 frozenset(("1", "3")), frozenset(("2", "4"))})

    def test_excluye_las_ya_conectadas(self):
        from engine.zapatas import amarre_pares
        zaps = [{"tipo": "conectada", "nudos": ["1", "2"]},   # 1-2 ya tiene viga de conexión
                {"tipo": "aislada", "nudos": ["3"]}, {"tipo": "aislada", "nudos": ["4"]}]
        pares = {frozenset(p) for p in amarre_pares(self._grid(zaps))}
        self.assertNotIn(frozenset(("1", "2")), pares)        # no se duplica
        self.assertIn(frozenset(("3", "4")), pares)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestPeralteQueNoAlcanza(unittest.TestCase):
    """El dimensionador de peralte sube h hasta un tope y ahí paraba en falso.

    Tres defectos en el mismo bucle:

    1. El renglón de la memoria traía el «≤» escrito a mano, no evaluado. Una
       zapata que no daba imprimía `Vu 1635.5 ≤ φVc 1016.5 Tn` — una
       desigualdad falsa en el documento que se firma.
    2. Los Vu/φVc reportados eran los de la última vuelta del bucle. Al agotarse
       el tope quedaban una vuelta atrás (h−0.05) mientras el renglón los
       rotulaba con la h final.
    3. El tope nunca se llegaba a probar: al llegar h al máximo la condición del
       `while` fallaba y se salía sin evaluarlo.

    El punzonamiento es falla FRÁGIL — la columna atraviesa la zapata sin aviso
    previo — así que un déficit callado ahí es de lo peor que puede pasar. En el
    caso probado el faltante llega al 50 %.
    """

    # Suelo firme + carga grande + columna chica: B queda corta, la presión
    # sube y el punzonamiento no cierra ni con el peralte del tope.
    NO_DA = dict(PD=780.0, PL=520.0, sigma_t=4.0, hf=1.0, gamma_m=1.8,
                 t1=0.25, t2=0.25)

    def test_se_declara_que_no_cumple(self):
        r = zapatas.zapata_aislada(**self.NO_DA)
        self.assertFalse(r["cumple_cortante"])
        self.assertEqual(r["h"], zapatas.H_MAX_AISLADA)

    def test_la_memoria_no_afirma_una_desigualdad_falsa(self):
        r = zapatas.zapata_aislada(**self.NO_DA)
        linea = [m for m in r["memoria"] if "punz" in m][0]
        self.assertIn(">", linea)
        self.assertNotIn("≤", linea)

    def test_la_memoria_dice_que_hay_que_cambiar_de_tipologia(self):
        """Subir el peralte no es la salida: hay que cambiar de cimentación."""
        r = zapatas.zapata_aislada(**self.NO_DA)
        texto = " ".join(r["memoria"])
        self.assertIn("NO CUMPLE", texto)
        for palabra in ("combinada", "losa", "pilotes"):
            self.assertIn(palabra, texto)

    def test_los_cortantes_reportados_son_los_de_la_h_devuelta(self):
        """El defecto 2: la memoria rotulaba con la h final unos Vu/φVc de la
        vuelta anterior. Se recalcula acá con la h devuelta y tiene que dar lo
        mismo que imprime."""
        import re
        for caso in (self.NO_DA, dict(PD=60.0, PL=30.0, sigma_t=2.0, hf=1.0,
                                      gamma_m=1.8)):
            r = zapatas.zapata_aislada(**caso)
            linea = [m for m in r["memoria"] if "punz" in m][0]
            nums = [float(x) for x in re.findall(r"(\d+\.\d+)", linea)]
            Vu_dicho, phiVc_dicho = nums[0], nums[1]
            t = caso.get("t1", 0.30)
            d = 100 * peraltes(r["h"], r["barras_x"], r["barras_y"])[2]
            bo = 2 * ((t + d / 100) + (t + d / 100)) * 100
            Pu = 1.2 * caso["PD"] + 1.6 * caso["PL"]
            Vu = Pu - r["Wnu"] * (t + d / 100) * (t + d / 100)
            phiVc = 0.75 * flexion.vc_punzonamiento(bo, d, 210.0,
                                                    t * 100, t * 100)
            self.assertAlmostEqual(Vu_dicho, Vu, places=1)
            self.assertAlmostEqual(phiVc_dicho, phiVc, places=1)

    def test_el_tope_si_se_prueba(self):
        """El defecto 3: si la zapata cierra JUSTO en el peralte del tope, tiene
        que darse por buena, no descartarse sin evaluar."""
        anterior = None
        for PL in range(100, 900, 20):
            r = zapatas.zapata_aislada(PD=400.0, PL=float(PL), sigma_t=4.0,
                                       hf=1.0, gamma_m=1.8, t1=0.30, t2=0.30)
            if r["h"] == zapatas.H_MAX_AISLADA and r["cumple_cortante"]:
                anterior = r
                break
        self.assertIsNotNone(
            anterior, "no se halló un caso que cierre justo en el tope")
        linea = [m for m in anterior["memoria"] if "punz" in m][0]
        self.assertIn("≤", linea)

    def test_el_caso_normal_sigue_cumpliendo(self):
        for PD, PL, sig in ((30.0, 20.0, 2.0), (60.0, 30.0, 2.0),
                            (100.0, 60.0, 1.5), (45.0, 25.0, 3.0)):
            r = zapatas.zapata_aislada(PD, PL, sigma_t=sig, hf=1.0,
                                       gamma_m=1.8)
            self.assertTrue(r["cumple_cortante"], msg=f"P={PD+PL} σ={sig}")
            texto = " ".join(r["memoria"])
            self.assertNotIn("NO CUMPLE", texto)

    def test_cuando_dice_que_cumple_el_punzonamiento_de_verdad_pasa(self):
        """Comprobación física, recalculando por fuera del módulo."""
        for PD, PL, sig, t in ((30.0, 20.0, 2.0, 0.30), (60.0, 30.0, 2.0, 0.30),
                               (100.0, 60.0, 1.5, 0.40), (200.0, 100.0, 3.0, 0.40)):
            r = zapatas.zapata_aislada(PD, PL, sigma_t=sig, hf=1.0,
                                       gamma_m=1.8, t1=t, t2=t)
            if not r["cumple_cortante"]:
                continue
            d = 100 * peraltes(r["h"], r["barras_x"], r["barras_y"])[2]
            bo = 2 * ((t + d / 100) + (t + d / 100)) * 100
            Vu = (1.2 * PD + 1.6 * PL) - r["Wnu"] * (t + d / 100) ** 2
            phiVc = 0.75 * flexion.vc_punzonamiento(bo, d, 210.0,
                                                    t * 100, t * 100)
            self.assertLessEqual(Vu, phiVc * 1.001, msg=f"P={PD+PL} σ={sig}")

    def test_la_conectada_tambien_declara_sus_dos_zapatas(self):
        c = zapatas.zapata_conectada(50.0, 30.0, 70.0, 40.0, L=5.0, t1=0.30,
                                     t2=0.30, sigma_t=2.0, hf=1.2, gamma_m=1.8)
        self.assertIn("cumple_cortante", c)
        self.assertIn("cumple_cortante", c["exterior"])
        self.assertIn("cumple_cortante", c["interior"])
        self.assertTrue(c["cumple_cortante"])

    def test_la_esquinera_propaga_el_veredicto(self):
        e = zapatas.zapata_esquinera(
            PD=40.0, PL=25.0, PDx=60.0, PLx=35.0, Lx=5.0, t_x=0.30,
            PDy=55.0, PLy=30.0, Ly=4.5, t_y=0.30, t_esq=0.30,
            sigma_t=2.0, hf=1.2, gamma_m=1.8)
        self.assertIn("cumple_cortante", e)
        self.assertIsInstance(e["cumple_cortante"], bool)


class TestLaFlexionTambienDecide(unittest.TestCase):
    """C.10.3.5: εt ≥ 0.004. Solo se miraba el cortante."""

    ALTA = dict(PD1=168, PL1=72, PD2=168, PL2=72, L=8.0, hf=1.0, gamma_m=1.8, h_viga=0.40)

    def test_viga_de_conexion_a_la_que_no_le_cabe_el_momento(self):
        """V100x40 con 136.7 Tn·m: salían 5 #6, que resisten 17.3, y «cumple»."""
        r = zapata_conectada(**self.ALTA, t1=0.3, t2=0.3, sigma_t=10)
        self.assertAlmostEqual(r["viga"]["Mu"], -136.73, places=2)
        self.assertEqual(r["viga"]["barras_sup"], "sección insuficiente")
        self.assertFalse(r["viga"]["cumple_flexion"] or r["cumple_flexion"])
        self.assertIn("⚠ NO CUMPLE flexión", " ".join(r["memoria"]))

    def test_viga_de_conexion_con_demasiado_acero(self):
        """15 #8 en V100x40 resisten el momento, pero con εt = 0.0032."""
        r = zapata_conectada(**self.ALTA, t1=0.5, t2=0.5, sigma_t=20)
        self.assertEqual(r["viga"]["barras_sup"], '15Ø1" (#8)')
        self.assertFalse(r["viga"]["cumple_flexion"] or r["cumple_flexion"])

    def test_las_vigas_validadas_cumplen(self):
        for kw in (HOJA, TestGanchosVigaConexion.V30):
            r = zapata_conectada(**kw)
            self.assertTrue(r["viga"]["cumple_flexion"] and r["cumple_flexion"])
            self.assertNotIn("NO CUMPLE", " ".join(r["memoria"]))
        kw = TestEsquinera.KW
        self.assertTrue(zapata_esquinera(**kw)["cumple_flexion"])

    def test_el_peralte_crece_tambien_por_flexion(self):
        """Suelo muy blando: 40 cm pasaban por cortante y no por flexión."""
        r = zapata_conectada(70.0, 30.0, 100.0, 40.0, L=6.0, t1=1.0, t2=0.3, sigma_t=0.5,
                             hf=1.0, gamma_m=1.8)["exterior"]
        self.assertGreater(r["h"], 0.40)
        self.assertTrue(r["cumple_flexion"])
        d = 100 * peraltes(r["h"], r["barras"], r["barras_transv"])[0]
        self.assertTrue(flexion.chequeo_cuantia(r["As"], r["S1"] * 100, d, 210.0,
                                                4200.0)["seccion_suficiente"])

    def _con_tope(self, h, funcion, *args, **kw):
        """La zapata sin poder pasar de ese peralte, para que falle una sola pieza."""
        with patch.multiple(zapatas, H_MAX_AISLADA=h, H_MAX_CONECTADA=h):
            r = funcion(*args, hf=1.0, gamma_m=1.8, sigma_t=0.5, **kw)
        self.assertEqual("⚠ NO CUMPLE flexión" in " ".join(r["memoria"]),
                         not r["cumple_flexion"])
        return r

    def test_si_ni_el_tope_alcanza_se_dice(self):
        for t1, t2, cumple in ((3.0, 3.0, True), (3.0, 0.3, False), (0.3, 3.0, False)):
            r = self._con_tope(0.30, zapata_aislada, 112.0, 48.0, t1=t1, t2=t2)
            self.assertEqual(r["cumple_flexion"], cumple, msg=(t1, t2))
        for cargas, falla in (((56.0, 24.0, 80.0, 32.0), "exterior"),
                              ((14.0, 6.0, 210.0, 90.0), "interior")):
            r = self._con_tope(0.40, zapata_conectada, *cargas, L=6.0, t1=0.3, t2=0.3)
            self.assertFalse(r["cumple_flexion"])
            self.assertEqual([k for k in ("viga", "exterior", "interior")
                              if not r[k]["cumple_flexion"]], [falla])
        for Lx, Ly in ((4.0, 8.0), (8.0, 4.0)):        # falla la losa, no las vigas
            r = self._con_tope(0.25, zapata_esquinera, 14.0, 6.0, 40.0, 20.0, Lx, 0.3,
                               40.0, 20.0, Ly, 0.3, t_esq=0.3)
            self.assertFalse(r["cumple_flexion"], msg=(Lx, Ly))
            self.assertTrue(r["viga_x"]["cumple_flexion"] and r["viga_y"]["cumple_flexion"])


class TestPresionBiaxialFormula(unittest.TestCase):
    """σ = P/A·(1 ± 6ex/Bx ± 6ey/By) y el núcleo central."""

    def test_sin_momento_es_presion_uniforme(self):
        p = zapatas.presion_biaxial(100.0, 0.0, 0.0, 2.0, 2.0)
        self.assertAlmostEqual(p["smax"], 25.0, places=3)
        self.assertAlmostEqual(p["smin"], 25.0, places=3)
        self.assertTrue(p["sin_despegue"])

    def test_el_promedio_se_conserva(self):
        """(σmax + σmin)/2 = P/A siempre, con o sin momento."""
        for Mx, My in ((0.0, 0.0), (10.0, 0.0), (0.0, 15.0), (8.0, 12.0)):
            p = zapatas.presion_biaxial(100.0, Mx, My, 2.5, 3.0)
            self.assertAlmostEqual((p["smax"] + p["smin"]) / 2,
                                   100.0 / 7.5, places=2, msg=f"{Mx},{My}")

    def test_el_borde_del_nucleo_deja_sigma_min_en_cero(self):
        """ex = Bx/6 en una dirección: σmin = 0 justo, sin despegue todavía."""
        B = 3.0
        P = 90.0
        My = P * B / 6.0
        p = zapatas.presion_biaxial(P, 0.0, My, B, B)
        self.assertAlmostEqual(p["smin"], 0.0, places=3)
        self.assertTrue(p["sin_despegue"])

    def test_fuera_del_nucleo_hay_despegue(self):
        B, P = 3.0, 90.0
        p = zapatas.presion_biaxial(P, 0.0, P * B / 4.0, B, B)
        self.assertLess(p["smin"], 0.0)
        self.assertFalse(p["sin_despegue"])

    def test_la_excentricidad_es_momento_sobre_axial(self):
        p = zapatas.presion_biaxial(80.0, 24.0, 16.0, 2.0, 2.0)
        self.assertAlmostEqual(p["ex"], 16.0 / 80.0, places=4)
        self.assertAlmostEqual(p["ey"], 24.0 / 80.0, places=4)

    def test_axial_nulo_no_revienta(self):
        p = zapatas.presion_biaxial(0.0, 10.0, 10.0, 2.0, 2.0)
        self.assertEqual(p["smax"], 0.0)


class TestPresionBiaxialEfectivaNoTraccion(unittest.TestCase):
    """σmax con despegue parcial: el suelo no toma tracción."""

    def test_dentro_del_nucleo_coincide_con_el_lineal(self):
        for Mx, My in ((0.0, 0.0), (5.0, 0.0), (0.0, 6.0), (4.0, 5.0)):
            lin = zapatas.presion_biaxial(200.0, Mx, My, 3.0, 3.0)
            efe = zapatas.presion_biaxial_efectiva(200.0, Mx, My, 3.0, 3.0)
            if not lin["sin_despegue"]:
                continue
            self.assertAlmostEqual(efe["smax"], lin["smax"], places=2,
                                   msg=f"{Mx},{My}")
            self.assertEqual(efe["contacto"], 1.0)

    def test_con_despegue_el_pico_sube_sobre_el_lineal(self):
        """Al perder área de contacto, la que queda tiene que tomar más carga:
        el σmax real es MAYOR que el que da la fórmula lineal."""
        P, B = 100.0, 3.0
        lin = zapatas.presion_biaxial(P, 0.0, P * B / 4.0, B, B)
        efe = zapatas.presion_biaxial_efectiva(P, 0.0, P * B / 4.0, B, B)
        self.assertFalse(lin["sin_despegue"])
        self.assertLess(efe["contacto"], 1.0)
        self.assertGreater(efe["smax"], lin["smax"])

    def test_la_resultante_fuera_de_la_zapata_se_rechaza(self):
        """e ≥ lado/2: no hay equilibrio posible con σ ≥ 0, la zapata volcaría.
        Se marca inválida para que el dimensionador la agrande."""
        P, B = 100.0, 2.0
        efe = zapatas.presion_biaxial_efectiva(P, 0.0, P * B, B, B)
        self.assertEqual(efe["contacto"], 0.0)
        self.assertGreater(efe["smax"], 1e8)

    def test_mas_momento_menos_contacto(self):
        P, B = 100.0, 3.0
        previo = 1.1
        for k in (0.20, 0.25, 0.30, 0.35):
            c = zapatas.presion_biaxial_efectiva(P, 0.0, P * B * k, B, B)["contacto"]
            self.assertLessEqual(c, previo, msg=f"k={k}")
            previo = c


class TestPresionNeta(unittest.TestCase):

    def test_descuenta_relleno_y_piso(self):
        self.assertAlmostEqual(
            zapatas.presion_neta(sigma_t=2.0, hf=1.5, gamma_m=1.8, s_piso=0.4),
            2.0 * 10.0 - 1.5 * 1.8 - 0.4, places=9)

    def test_mas_profundidad_menos_presion_disponible(self):
        a = zapatas.presion_neta(2.0, 1.0, 1.8)
        b = zapatas.presion_neta(2.0, 2.5, 1.8)
        self.assertLess(b, a)
