"""
Pruebas de engine/zapatas.py — VALIDADO contra la hoja de referencia de Jorge
'ZAPATA CONECTADA.xlsx' (método clásico, combos E.060 1.4D+1.7L). Los 12
valores del método se fijan como regresión; producción usa NSR-10 (1.2D+1.6L).
"""
import itertools
import math
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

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
        self._cerca(self.r["interior"]["P2ef"], 161.011)
        self._cerca(self.r["interior"]["P2uef"], 238.341)
        self._cerca(self.r["interior"]["Az_req"], 5.095)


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
            return zapata_conectada(**{**self.V30, **cargas, "b_viga": b})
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

    def test_la_viga_ya_guardada_dice_los_mismos_ganchos(self):
        for kw in (self.V30, HOJA):
            v = zapata_conectada(**kw)["viga"]
            self.assertEqual(zapatas._estribos_desde_viga(v).split(" + ")[1],
                             v["barras_transv"].split(" + ")[1])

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
        """P1 = 110 Tn con 22 y 11 Tn·m: para en 6.00 m de lado con 19.6 Tn/m² donde el
        suelo da 12.4, y no lo decía. La interior y la aislada paran igual."""
        kw = dict(sigma_t=1.5, hf=1.2, gamma_m=1.8, t1=0.3, t2=0.3)
        r = zapata_conectada(77, 33, 132, 55, L=3.5, M1x=22.0, M1y=11.0, eje_t1="y", **kw)
        self.assertIs(r["exterior"]["cumple_presion"], False)
        self.assertIs(r["interior"]["cumple_presion"], True)
        self.assertIs(r["cumple_presion"], False)
        self.assertIn("Z.ext NO CUMPLE presión", " ".join(r["memoria"]))
        r = zapata_conectada(20, 5, 200, 100, L=5.0, M2x=150.0, **kw)
        self.assertIs(r["exterior"]["cumple_presion"], True)
        self.assertIs(r["interior"]["cumple_presion"], False)
        self.assertIs(r["cumple_presion"], False)
        self.assertIn("Z.int NO CUMPLE presión", " ".join(r["memoria"]))
        for vecinas, M in (((200, 100, 5.0, 0.3, 40, 10, 5.0, 0.3), dict(Mxx=150.0)),
                           ((40, 10, 5.0, 0.3, 200, 100, 5.0, 0.3), dict(Myx=150.0))):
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

    def test_esquinera_contiene_la_zapata_de_cada_viga(self):
        """La viga en X pide S1 en X y T1 en Y; la viga en Y, al revés. Con luces distintas
        la envolvente salía girada: 2.35×2.25 donde van 2.25×2.35."""
        kw = dict(t1=0.4, t2=0.4, sigma_t=2.0, hf=1.5, gamma_m=1.8)
        a = zapata_conectada(30, 10, 40, 14, L=3.0, **kw)["exterior"]
        b = zapata_conectada(30, 10, 40, 14, L=6.5, **kw)["exterior"]
        z = zapatas.zapata_esquinera(PD=30, PL=10, PDx=40, PLx=14, Lx=3.0, t_x=0.4,
                                     PDy=40, PLy=14, Ly=6.5, t_y=0.4, t_esq=0.4,
                                     sigma_t=2.0, hf=1.5, gamma_m=1.8)["esquinera"]
        self.assertNotEqual(a["T1"], b["T1"])
        self.assertEqual((z["Lx"], z["Ly"]), (2.25, 2.35))
        self.assertEqual((z["Lx"], z["Ly"]),
                         (max(a["S1"], b["T1"]), max(a["T1"], b["S1"])))

    def test_el_acero_de_la_esquinera_va_en_su_direccion(self):
        """El principal de la viga en X va en Y, a lo largo de T1, y cada parrilla cubre
        al menos 0.0018·b·h del lado completo (C.7.12.2.1). Salían 11.6 donde van 16.9 cm²."""
        area = {"4": 1.29, "5": 1.99, "6": 2.84, "7": 3.87, "8": 5.10}
        kw = dict(t1=0.4, t2=0.4, sigma_t=1.0, hf=1.5, gamma_m=1.8)
        for P, Lx, Ly in itertools.product((30, 60), (3.0, 6.5), (3.0, 6.5)):
            a, b = (zapata_conectada(P, 10, 80, 14, L=L, **kw)["exterior"] for L in (Lx, Ly))
            z = zapatas.zapata_esquinera(P, 10, 80, 14, Lx, 0.4, 80, 14, Ly, 0.4, 0.4,
                                         1.0, 1.5, 1.8)["esquinera"]
            for barras, As, lado in (("barras_x", b["As"], z["Ly"]),
                                     ("barras_y", a["As"], z["Lx"])):
                n, num = re.match(r"(\d+)Ø.*#(\d)", z[barras]).groups()
                self.assertGreaterEqual(int(n) * area[num] + 0.01,
                                        max(As, 18 * lado * z["h"]), (P, Lx, Ly, barras))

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
    """Doble excéntrica = dos zapatas conectadas (X e Y), envolvente (Calavera)."""

    KW = dict(PD=40, PL=12, PDx=50, PLx=18, Lx=5.0, t_x=0.40,
              PDy=55, PLy=20, Ly=4.5, t_y=0.40, t_esq=0.40,
              sigma_t=2.0, hf=1.2, gamma_m=1.8, fc=210, fy=4200)

    def setUp(self):
        self.r = zapata_esquinera(**self.KW)

    def test_estructura(self):
        for k in ("esquinera", "viga_x", "viga_y", "interior_x", "interior_y"):
            self.assertIn(k, self.r)
        self.assertEqual(self.r["tipo"], "esquinera")

    def test_dos_vigas_traccion_arriba(self):
        # cada viga de conexión tiene el momento principal ARRIBA (Mu < 0)
        self.assertLess(self.r["viga_x"]["Mu"], 0)
        self.assertLess(self.r["viga_y"]["Mu"], 0)

    def test_envolvente_de_las_dos_direcciones(self):
        # la zapata esquinera es la envolvente de los volados exteriores de
        # correr la conectada en X y en Y con la carga COMPLETA de la esquina
        rx = zapata_conectada(40, 12, 50, 18, L=5.0, t1=0.40, t2=0.40,
                              sigma_t=2.0, hf=1.2, gamma_m=1.8, fc=210, fy=4200)
        ry = zapata_conectada(40, 12, 55, 20, L=4.5, t1=0.40, t2=0.40,
                              sigma_t=2.0, hf=1.2, gamma_m=1.8, fc=210, fy=4200)
        ez = self.r["esquinera"]
        self.assertAlmostEqual(ez["Lx"], max(rx["exterior"]["T1"],
                                             ry["exterior"]["S1"]), places=2)
        self.assertAlmostEqual(ez["Ly"], max(ry["exterior"]["T1"],
                                             rx["exterior"]["S1"]), places=2)
        self.assertEqual(ez["h"], max(rx["exterior"]["h"], ry["exterior"]["h"]))

    def test_dice_en_que_direccion_no_caben_las_barras(self):
        """C.7.6.1. La esquinera arma su propia memoria: si no copia el aviso de cada
        viga, se pierde. Con estas cargas la viga de 5 m entra y la de 3.5 m no."""
        def avisos(**kw):
            r = zapata_esquinera(**{**self.KW, **kw})
            return ["no cabe" in p for p in r["memoria"] if p.startswith("Dirección")]
        self.assertEqual(avisos(), [False, False])
        mucha = dict(PD=250, PL=150, PLx=80, PLy=80, t_esq=0.25, sigma_t=5, hf=1.5)
        self.assertEqual(avisos(**mucha, PDx=300, Lx=5.0, PDy=500, Ly=3.5), [False, True])
        self.assertEqual(avisos(**mucha, PDx=500, Lx=3.5, PDy=300, Ly=5.0), [True, False])

    def test_mas_carga_mas_zapata(self):
        chico = zapata_esquinera(**self.KW)
        grande = zapata_esquinera(**{**self.KW, "PD": 120, "PL": 40})
        self.assertGreaterEqual(grande["esquinera"]["Lx"] * grande["esquinera"]["Ly"],
                                chico["esquinera"]["Lx"] * chico["esquinera"]["Ly"])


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


class TestSolapesZapatas(unittest.TestCase):
    """Detección de zapatas que se solapan → señal de que van combinadas/mat."""

    def _pr(self, B):
        # dos columnas a 2 m con zapatas aisladas B×B → se solapan si B > 2
        return {"cimentacion": {
            "reacciones": [{"nudo": "1", "x": 0.0, "y": 0.0},
                           {"nudo": "2", "x": 2.0, "y": 0.0}],
            "zapatas": [{"tipo": "aislada", "nudos": ["1"], "resultado": {"B": B}},
                        {"tipo": "aislada", "nudos": ["2"], "resultado": {"B": B}}]}}

    def test_no_solapan_cuando_caben(self):
        from engine.zapatas import solapes_zapatas
        self.assertEqual(solapes_zapatas(self._pr(1.5)), [])     # 1.5 < 2 → no se tocan

    def test_solapan_cuando_grandes(self):
        from engine.zapatas import solapes_zapatas
        self.assertEqual(solapes_zapatas(self._pr(3.0)), [["1", "2"]])   # 3.0 > 2 → un grupo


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
            d = zapatas._d_util(r["h"])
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
            d = zapatas._d_util(r["h"])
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
        r = zapata_conectada(56.0, 24.0, 80.0, 32.0, L=6.0, t1=0.3, t2=0.3, sigma_t=0.5,
                             hf=1.0, gamma_m=1.8)["exterior"]
        self.assertGreater(r["h"], 0.40)
        self.assertTrue(r["cumple_flexion"])
        d = zapatas._d_util(r["h"])
        self.assertTrue(flexion.chequeo_cuantia(r["As"], r["S1"] * 100, d, 210.0,
                                                4200.0)["seccion_suficiente"])

    def _con_tope(self, h, funcion, *args, **kw):
        """La zapata sin poder pasar de ese peralte, para que falle una sola pieza."""
        with patch.multiple(zapatas, H_MAX_AISLADA=h, H_MAX_CONECTADA=h):
            r = funcion(*args, hf=1.0, gamma_m=1.8, sigma_t=0.5, **kw)
        self.assertEqual("⚠ NO CUMPLE flexión" in " ".join(r["memoria"]),
                         not r["cumple_flexion"] and r["tipo"] != "esquinera")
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
        for Lx, Ly in ((4.0, 6.0), (6.0, 4.0)):        # falla la dirección corta
            r = self._con_tope(0.40, zapata_esquinera, 42.0, 18.0, 40.0, 20.0, Lx, 0.3,
                               40.0, 20.0, Ly, 0.3, t_esq=0.3)
            self.assertFalse(r["cumple_flexion"], msg=(Lx, Ly))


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
