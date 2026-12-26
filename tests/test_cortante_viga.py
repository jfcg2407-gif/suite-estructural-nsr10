"""
Pruebas del cortante de vigas por capacidad (engine/cortante_viga.py):
momento probable (1.25·fy), Ve, Vc=0 si domina el sismo, separación de estribos.

Ejecutar:  python -m unittest discover -s tests
"""
import itertools
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import cortante_viga as CV
from engine import despiece, flexion
from engine.cortante_viga import AV_3_MM2, disenar_cortante


class TestMomentoProbable(unittest.TestCase):
    def test_mpr_30x50(self):
        # As=10 cm², 0.30x0.50 (d=0.45), fc28 fy420 → Mpr ≈ 216.9 kN·m
        self.assertAlmostEqual(CV.momento_probable(10.0, 0.30, 0.45, 28, 420),
                               216.9, delta=2.0)

    def test_mpr_cero(self):
        self.assertEqual(CV.momento_probable(0.0, 0.30, 0.45, 28, 420), 0.0)

    def test_mpr_crece_con_As(self):
        self.assertGreater(CV.momento_probable(12, 0.3, 0.45, 28, 420),
                           CV.momento_probable(6, 0.3, 0.45, 28, 420))


class TestCortante(unittest.TestCase):
    def test_estructura_y_estribos(self):
        r = CV.disenar_cortante(10.0, 6.0, 0.30, 0.50, 6.0, fc=28, fy=420, Vg_kN=40)
        for k in ("Mpr_neg", "Mpr_pos", "Ve", "Vc", "Vs", "s_conf_m", "s_resto_m",
                  "estribos", "zona_conf_m"):
            self.assertIn(k, r)
        self.assertGreater(r["Ve"], r["V_cap"])           # Ve = capacidad + gravedad
        self.assertIn('Ø3/8"', r["estribos"])

    def test_vc_cero_si_domina_sismo(self):
        # con Vg pequeño, el cortante por capacidad domina → Vc=0 (C.21.5.4.2)
        r = CV.disenar_cortante(10.0, 6.0, 0.30, 0.50, 5.0, fc=28, fy=420, Vg_kN=5)
        self.assertTrue(r["vc_cero"])
        self.assertEqual(r["Vc"], 0.0)

    def test_confinamiento_respeta_limites(self):
        r = CV.disenar_cortante(10.0, 6.0, 0.30, 0.50, 6.0, fc=28, fy=420,
                                Vg_kN=40, db_long_mm=15.9)
        d = 0.45
        # zona confinada DES (C.21.5.3.2): s ≤ min(d/4, 6db, 150mm)
        self.assertLessEqual(r["s_conf_m"] - 1e-9, min(d / 4, 6 * 0.0159, 0.150))
        self.assertGreaterEqual(r["s_conf_m"], 0.05)       # ≥ 5 cm
        self.assertLessEqual(r["s_resto_m"] - 1e-9, d / 2)


class TestZonaConfinada(unittest.TestCase):
    """Separación máxima en 2h desde la cara del apoyo, en mm:
      DES, C.21.5.3.2 (Decreto 092 de 2011, anexo técnico, pág. 30 de 97):
           mín(d/4; 6·db; 150)
      DMO, C.21.3.4.6: mín(d/4; 8·db; 24·db del estribo; 300)
    El texto de 2010 traía en C.21.5.3.2 los mismos límites de DMO; el decreto
    lo reemplazó."""

    def test_des_cada_limite_gobierna_en_su_caso(self):
        s = CV.s_max_zona_confinada
        self.assertAlmostEqual(s(340.0, 25.4, 9.5, "DES"), 85.0)       # d/4
        self.assertAlmostEqual(s(590.0, 15.9, 9.5, "DES"), 95.4)       # 6·db
        self.assertAlmostEqual(s(900.0, 32.3, 9.5, "DES"), 150.0)      # 150 mm

    def test_dmo_cada_limite_gobierna_en_su_caso(self):
        s = CV.s_max_zona_confinada
        self.assertAlmostEqual(s(340.0, 25.4, 9.5, "DMO"), 85.0)       # d/4
        self.assertAlmostEqual(s(590.0, 15.9, 9.5, "DMO"), 127.2)      # 8·db
        self.assertAlmostEqual(s(1200.0, 32.3, 9.5, "DMO"), 228.0)     # 24·db,e
        self.assertAlmostEqual(s(1600.0, 43.0, 12.7, "DMO"), 300.0)    # 300 mm

    def _s_conf_mm(self, **kw):
        # V30x60, d = 540 mm, barra #4, sin cortante de gravedad: gobierna el
        # confinamiento, no la resistencia.
        r = CV.disenar_cortante(5.0, 5.0, 0.30, 0.60, 6.0, fc=28.0, fy=420.0,
                                db_long_mm=12.7, recub=0.06, **kw)
        return r["s_conf_m"] * 1000.0

    def test_disenar_cortante_aplica_el_limite_de_su_nivel(self):
        self.assertAlmostEqual(self._s_conf_mm(nivel="DES"), 75.0)     # 76.2
        self.assertAlmostEqual(self._s_conf_mm(nivel="DMO"), 100.0)    # 101.6

    def test_los_dos_modulos_dan_la_misma_separacion(self):
        """Eran dos copias de la regla y ya se habían separado: `despiece` se
        quedó con el 8·db mientras acá regía el 6·db."""
        for kw in ({}, {"nivel": "DES"}, {"nivel": "DMO"}):
            de = despiece.estribos_viga(0.0, 30.0, 60.0, 1.27, 6.0, **kw)
            self.assertAlmostEqual(self._s_conf_mm(**kw), de["s_conf_cm"] * 10.0,
                                   msg=str(kw))


class TestSeparacionMaximaPorCortante(unittest.TestCase):
    """C.11.4.5.1: s ≤ mín(d/2; 600 mm). C.11.4.5.3: la mitad si Vs pasa de
    0.33·√f'c·bw·d. Con f'c 21 MPa, 0.33·√21 = 1.512 MPa."""

    def test_los_dos_topes(self):
        s = CV.s_max_cortante
        self.assertAlmostEqual(s(340.0, 1.0, 21.0), 170.0)       # d/2
        self.assertAlmostEqual(s(1400.0, 1.0, 21.0), 600.0)      # 600 mm

    def test_la_mitad_con_cortante_alto(self):
        s = CV.s_max_cortante
        self.assertAlmostEqual(s(340.0, 1.51, 21.0), 170.0)
        self.assertAlmostEqual(s(340.0, 1.52, 21.0), 85.0)       # d/4
        self.assertAlmostEqual(s(1400.0, 1.52, 21.0), 300.0)

    def _r(self, As, **kw):
        # V30x40, d = 340 mm, luz 3 m: 0.33·√21·300·340 = 154.2 kN
        return CV.disenar_cortante(As, As, 0.30, 0.40, 3.0, fc=21.0, fy=420.0,
                                   Vg_kN=40.0, recub=0.06, **kw)

    def test_disenar_cortante_baja_a_d_cuartos(self):
        """20 cm² por cara, en DMO, donde el concreto cuenta en toda la viga: Vs = 169.2 kN > 154.2
        → d/4 = 85 → @75. Por resistencia alcanza con 119 y salía @100."""
        r = self._r(20.0, nivel="DMO")
        self.assertAlmostEqual(r["Vs"], 169.2, delta=0.1)
        self.assertAlmostEqual(r["s_req_mm"], 119.8, delta=0.15)
        self.assertEqual(r["s_resto_m"], 0.075)

    def test_en_des_el_concreto_cuenta_fuera_de_2h(self):
        """C.21.5.4.2 lo anula solo en 2h. 9 cm² por cara: Mpr = 139.8 kN·m, Ve = 133.2 y en 2h
        Vs = 177.6 kN. En el resto quedan 177.6 − 79.5 = 98.1, que piden 207 mm: manda d/2 = 170 →
        @150. Con 12.5 cm² quedan 136.4, que piden 149 → @125. Salían @75 en los dos."""
        for As, Vs, resto in ((9.0, 177.6, 0.150), (12.5, 215.9, 0.125)):
            r = self._r(As)
            self.assertAlmostEqual(r["Vs"], Vs, delta=0.1)
            self.assertEqual((r["Vc"], r["s_conf_m"], r["s_resto_m"]), (0.0, 0.075, resto))

    def test_si_manda_la_gravedad_las_dos_zonas_piden_lo_mismo(self):
        """El concreto ya cuenta en 2h: no se descuenta dos veces."""
        r = CV.disenar_cortante(9.0, 9.0, 0.30, 0.40, 3.0, fc=21.0, fy=420.0, Vg_kN=130.0, recub=0.06)
        self.assertAlmostEqual(r["Vc"], 79.5, delta=0.1)
        self.assertAlmostEqual(r["Vs"], r["Ve"] / 0.75 - 79.5, delta=0.1)
        self.assertEqual(r["s_resto_m"], 0.075)                      # Vs = 218 > 154.2 → d/4

    def test_los_dos_modulos_dan_la_misma_separacion(self):
        for As in (7.0, 9.0, 12.5):
            r = self._r(As)
            Av, resto = (Vs / (420.0 * 340.0) for Vs in (r["Vs"], r["Vs"] - 79.46))    # m²/m
            de = despiece.estribos_viga(Av, 30.0, 40.0, 1.59, 3.0, fc=21.0, Av_resto_m2m=resto)
            for zona in ("conf", "resto"):
                self.assertAlmostEqual(r[f"s_{zona}_m"] * 100.0, de[f"s_{zona}_cm"], msg=(As, zona))
            solo = despiece.estribos_viga(Av, 30.0, 40.0, 1.59, 3.0, fc=21.0)
            self.assertLess(solo["s_resto_cm"], de["s_resto_cm"])                # sin él, el mismo Av

    def test_avisa_si_d_cuartos_baja_de_50_mm(self):
        """V25x24, d = 190 mm, Vs = 86.6 kN > 71.8: d/4 = 47.5 y el mínimo
        constructivo son 50. El Ø3/8" da el Vs, así que subir el diámetro no lo
        arregla: el aviso tiene que nombrar la separación."""
        r = CV.disenar_cortante(4.0, 4.0, 0.25, 0.24, 2.0, fc=21.0, fy=420.0,
                                Vg_kN=30.0)
        self.assertGreater(r["s_req_mm"], 50.0)
        self.assertFalse(r["cumple_cortante"])
        self.assertEqual(len(r["avisos"]), 1, r["avisos"])
        self.assertIn("C.11.4.5", r["avisos"][0])


class TestEstriboMinimo(unittest.TestCase):
    """C.11.4.6.3: Av ≥ máx(0.062·√f'c; 0.35)·bw·s/fyt donde Vu > ½·φ·Vc
    (C.11.4.6.1). Con dos ramas #3 (142 mm²) manda en vigas grandes."""

    def test_los_dos_coeficientes(self):
        s = CV.s_max_av_min
        self.assertAlmostEqual(s(142.0, 600.0, 28.0, 420.0), 284.0)     # 0.35
        # 0.062·√42 = 0.4018 → 59640/(0.4018·600)
        self.assertAlmostEqual(s(142.0, 600.0, 42.0, 420.0), 247.4, places=1)

    def _r(self, As, nivel="DMO"):
        # V60x80, d = 740 mm, luz 4 m: d/2 = 370 mm, Vc = 0.17·√28·600·740 =
        # 399.4 kN y ½·φ·Vc = 149.8 kN
        return CV.disenar_cortante(As, As, 0.60, 0.80, 4.0, fc=28.0, fy=420.0,
                                   Vg_kN=10.0, recub=0.06, nivel=nivel)

    def test_el_resto_no_pasa_del_estribo_minimo(self):
        """18 cm² por cara: Ve = 279.7 kN. El concreto solo alcanza (Vs = 0) y
        por d/2 salía @350, pero 279.7 > 149.8 y el mínimo pide 284 → @275."""
        r = self._r(18.0)
        self.assertAlmostEqual(r["Ve"], 279.7, delta=0.1)
        self.assertEqual(r["Vs"], 0.0)
        self.assertEqual(r["s_resto_m"], 0.275)

    def test_con_poco_cortante_no_se_exige(self):
        """5 cm² por cara: Ve = 86.9 kN < 149.8 → d/2 = 370 → @350."""
        r = self._r(5.0)
        self.assertAlmostEqual(r["Ve"], 86.9, delta=0.1)
        self.assertEqual(r["s_resto_m"], 0.35)

    def test_en_des_el_umbral_usa_el_vc_de_la_seccion(self):
        """C.21.5.4.2 anula Vc en la zona confinada, no en el resto de la viga.
        5 cm² por cara: Ve = 105.9 kN < 149.8, no se exige el mínimo. En el resto alcanza
        el concreto y queda d/2 = 370 → @350; con el mínimo irían @275."""
        r = self._r(5.0, nivel="DES")
        self.assertTrue(r["vc_cero"])
        self.assertAlmostEqual(r["Ve"], 105.9, delta=0.1)
        self.assertEqual(r["s_resto_m"], 0.35)

    def test_el_estribo_cuenta_con_420_como_maximo(self):
        """C.11.4.2: con acero de 500 MPa el estribo se calcula con 420."""
        r = CV.disenar_cortante(9.0, 9.0, 0.30, 0.40, 3.0, fc=21.0, fy=500.0,
                                Vg_kN=40.0, recub=0.06)
        self.assertAlmostEqual(r["s_req_mm"], 142 * 420 * 340 / (r["Vs"] * 1000),
                               delta=0.1)


class TestTopeVnMax(unittest.TestCase):
    """C.11.4.7.9: Vs ≤ 0.66·√f'c·b·d (MPa). El coef. viejo 2.2 (kg/cm²)
    inflaba el tope ×3.3 y el aviso de sección insuficiente nunca salía."""

    def test_avisa_cuando_excede_tope(self):
        # 0.25x0.40 (d=0.35), fc=21, As=20 cm² c/cara, luz corta 2 m:
        # Ve/φ ≈ 339 kN > 0.66·√21·b·d ≈ 265 kN → DEBE avisar
        r = CV.disenar_cortante(20.0, 20.0, 0.25, 0.40, 2.0, fc=21, fy=420,
                                Vg_kN=10)
        self.assertTrue(any("máxima" in a for a in r["avisos"]),
                        f"debió avisar sección insuficiente: {r['avisos']}")
        self.assertFalse(r["cumple_cortante"])

    def test_es_el_mismo_en_mpa_y_en_kg_cm2(self):
        """0.66·√21 = 3.02 MPa. Las zapatas trabajan en kg/cm², con `flexion.K_VS_MAX`."""
        self.assertAlmostEqual(CV.vs_maximo(21.0), 3.0245, places=4)
        k = 10.19716213                                   # kg/cm² por MPa
        for fc in (21.0, 28.0, 42.0):
            self.assertAlmostEqual(CV.vs_maximo(fc) * k,
                                   flexion.K_VS_MAX * math.sqrt(fc * k), places=9)

    def test_los_dos_modulos_tienen_el_mismo_tope(self):
        """El Vs que en `disenar_cortante` pasa del tope también lo pasa en `despiece`:
        el Av de esos estribos es Vs/(fyt·d)."""
        for As, b, h, fc in itertools.product((8.0, 14.0, 20.0, 26.0), (0.25, 0.30),
                                              (0.40, 0.55), (21.0, 28.0)):
            r = disenar_cortante(As, As, b, h, 2.5, fc=fc, Vg_kN=30.0)
            d = h - 0.05
            pasa = r["Vs"] > 660.0 * math.sqrt(fc) * b * d
            self.assertEqual(any("máxima" in a for a in r["avisos"]), pasa)
            e = despiece.estribos_viga(r["Vs"] / (420e3 * d), b * 100, h * 100, 1.91, 2.5,
                                       fc=fc)
            self.assertEqual(e["cumple_cortante"], not pasa, msg=(As, b, h, fc))

    def test_no_avisa_caso_normal(self):
        r = CV.disenar_cortante(10.0, 6.0, 0.30, 0.50, 6.0, fc=28, fy=420,
                                Vg_kN=40)
        self.assertEqual(r["avisos"], [])


class TestNivelDMO(unittest.TestCase):
    """DMO (C.21.3.3): cortante por capacidad con Mn (1.0·fy), sin la regla Vc=0."""

    def test_mn_menor_que_mpr(self):
        mpr = CV.momento_probable(10.0, 0.30, 0.45, 28, 420)                  # 1.25fy
        mn = CV.momento_probable(10.0, 0.30, 0.45, 28, 420, factor_fy=1.0)    # 1.0fy
        self.assertLess(mn, mpr)

    def test_dmo_menor_cortante_y_sin_vc_cero(self):
        des = CV.disenar_cortante(10.0, 6.0, 0.30, 0.50, 5.0, fc=28, fy=420,
                                  Vg_kN=5, nivel="DES")
        dmo = CV.disenar_cortante(10.0, 6.0, 0.30, 0.50, 5.0, fc=28, fy=420,
                                  Vg_kN=5, nivel="DMO")
        self.assertLess(dmo["Ve"], des["Ve"])       # Mn < Mpr → menos cortante
        self.assertFalse(dmo["vc_cero"])            # Vc=0 es regla de DES
        self.assertGreater(dmo["Vc"], 0)
        self.assertEqual(dmo["nivel"], "DMO")


class TestLuzLibreMinima(unittest.TestCase):
    """C.21.5.1.2 (DES): la luz libre no puede ser menor que 4·d. C.21.3.4 (DMO) no
    trae ese límite."""

    def _r(self, L, h=0.50, nivel="DES", **kw):
        return CV.disenar_cortante(5.0, 5.0, 0.30, h, L, fc=21.0, fy=420.0,
                                   nivel=nivel, **kw)

    def test_cuatro_veces_la_altura_util_solo_en_des(self):
        for nivel in ("DES", "des"):
            self.assertEqual(CV.luz_libre_minima(440.0, nivel), 1760.0, msg=nivel)
        self.assertEqual(CV.luz_libre_minima(440.0), 1760.0)       # sin nivel, DES
        self.assertEqual(CV.luz_libre_minima(440.0, "DMO"), 0.0)

    def test_avisa_si_la_luz_no_llega_a_4d(self):
        """V30x50 con d = 45 cm: 4·d = 1.80 m. Justo ahí todavía cumple."""
        corta, justa = self._r(1.75), self._r(1.80)
        self.assertFalse(corta["cumple_luz"])
        self.assertEqual(len(corta["avisos"]), 1, corta["avisos"])
        self.assertIn("C.21.5.1.2", corta["avisos"][0])
        self.assertTrue(justa["cumple_luz"])
        self.assertEqual(justa["avisos"], [])

    def test_en_dmo_no_se_exige(self):
        r = self._r(1.0, nivel="DMO", V2max_kN=60.0)
        self.assertTrue(r["cumple_luz"])
        self.assertEqual(r["avisos"], [])

    def test_revisa_la_luz_real_no_la_del_ve(self):
        """El Ve no baja de 1 m de luz. V30x30 de 90 cm: 4·d = 1.00 m, no cumple."""
        self.assertFalse(self._r(0.90, h=0.30)["cumple_luz"])

    def test_los_dos_modulos_dicen_lo_mismo(self):
        for h, L, nivel in itertools.product((30, 40, 50, 65, 80),
                                             (0.9, 1.36, 1.76, 2.35, 2.36, 2.96, 6.0),
                                             ("DES", "DMO")):
            cv = self._r(L, h=h / 100.0, nivel=nivel, recub=0.06)["cumple_luz"]
            de = despiece.procesar_vigas([{"seccion": f"V30x{h}", "L": L}],
                                         nivel=nivel)[0]["cumple_luz"]
            self.assertEqual(cv, de, msg=(h, L, nivel))


class TestAnchoMinimo(unittest.TestCase):
    """Ancho mínimo de la viga, en mm:
      DES, C.21.5.1.3 (Decreto 340 de 2012, pág. 6 del PDF): máx(0.3·h; 250)
      DMO, C.21.3.4.1: 200
    El texto de 2010 pedía «el más pequeño de 0.3h y 250 mm»; el decreto lo cambió."""

    def _r(self, b, h, nivel):
        return CV.disenar_cortante(3.0, 3.0, b, h, 6.0, fc=21.0, fy=420.0, nivel=nivel)

    def test_en_des_el_mayor_de_los_dos(self):
        for nivel in ("DES", "des"):
            self.assertEqual(CV.ancho_minimo(500.0, nivel), 250.0, msg=nivel)
            self.assertEqual(CV.ancho_minimo(1000.0, nivel), 300.0, msg=nivel)
        self.assertEqual(CV.ancho_minimo(500.0), 250.0)            # sin nivel, DES

    def test_en_dmo_200_mm_con_cualquier_altura(self):
        self.assertEqual(CV.ancho_minimo(500.0, "DMO"), 200.0)
        self.assertEqual(CV.ancho_minimo(1000.0, "DMO"), 200.0)

    def test_avisa_con_el_numeral_de_su_nivel(self):
        """Justo en el mínimo todavía cumple. La V26x90 distingue 0.3·h = 27 cm de 0.3·d."""
        for b, h, nivel, numeral in ((0.20, 0.40, "DES", "C.21.5.1.3"),
                                     (0.26, 0.90, "DES", "C.21.5.1.3"),
                                     (0.15, 0.40, "DMO", "C.21.3.4.1")):
            r = self._r(b, h, nivel)
            self.assertFalse(r["cumple_ancho"], msg=(b, h, nivel))
            self.assertEqual(len(r["avisos"]), 1, r["avisos"])
            self.assertIn(numeral, r["avisos"][0])
        for b, h, nivel in ((0.25, 0.40, "DES"), (0.27, 0.90, "DES"), (0.20, 0.40, "DMO")):
            r = self._r(b, h, nivel)
            self.assertTrue(r["cumple_ancho"], msg=(b, h, nivel))
            self.assertEqual(r["avisos"], [], msg=(b, h, nivel))

    def test_los_dos_modulos_dicen_lo_mismo(self):
        for b, h, nivel in itertools.product((15, 20, 24, 25, 26, 27, 30), (30, 40, 80, 90, 100),
                                             ("DES", "DMO")):
            cv = self._r(b / 100.0, h / 100.0, nivel)["cumple_ancho"]
            de = despiece.procesar_vigas([{"seccion": f"V{b}x{h}", "L": 6.0}],
                                         nivel=nivel)[0]["cumple_ancho"]
            self.assertEqual(cv, de, msg=(b, h, nivel))


class TestPhiDeLaVigaFragil(unittest.TestCase):
    """C.9.3.4(a), en DMO y en DES: φ = 0.60 si Vn no llega al cortante que acompaña a la
    resistencia nominal a flexión. Con la ruta del sismo doble salía siempre 0.75."""

    def viga(self, V2max, L=3.0, nivel="DMO"):
        return disenar_cortante(16, 10, 0.30, 0.50, L, fc=21, fy=420, Vg_kN=20, nivel=nivel,
                                V2max_kN=V2max)

    def test_los_tres_tramos(self):
        """V de Mn = (Mn⁻ + Mn⁺)/3 + 20. Con poco sismo pide Ve/0.60; cuando eso pasa de V de
        Mn, alcanza con llegar a V de Mn; y más arriba, Ve/0.75."""
        Mn = [As * 42 * (0.45 - As * 42 / (2 * 0.85 * 21000 * 0.30)) for As in (16, 10)]
        V_Mn = sum(Mn) / 3 + 20
        Vc = 0.17 * math.sqrt(21) * 300 * 450 / 1000
        vistos = set()
        for V2 in range(40, 92, 2):
            r = self.viga(V2)
            Ve = 2 * V2 - 20
            self.assertLess(Ve, V_Mn)
            if Ve / 0.60 < V_Mn:
                Vn, phi = Ve / 0.60, 0.60
            elif Ve / 0.75 < V_Mn:
                Vn, phi = V_Mn, 0.75
            else:
                Vn, phi = Ve / 0.75, 0.75
            vistos.add((phi, Vn == V_Mn))
            self.assertAlmostEqual(r["Vs"], max(Vn - Vc, 0), delta=0.06, msg=V2)
            self.assertEqual(r["phi"], phi, msg=V2)
            self.assertAlmostEqual(CV.vn_necesario(Ve, V_Mn), Vn)
        self.assertEqual(vistos, {(0.60, False), (0.75, True), (0.75, False)})

    def test_por_capacidad_sigue_en_0_75(self):
        for nivel in ("DMO", "DES"):
            r = self.viga(None, nivel=nivel)
            self.assertEqual(r["phi"], 0.75)
            self.assertAlmostEqual(r["Vs"], r["Ve"] / 0.75 - r["Vc"], delta=0.2)

    def test_la_seccion_y_el_estribo_minimo_van_con_ese_phi(self):
        """Con Vn = Ve/0.60: el tope de C.11.4.7.9 llega antes, y el estribo mínimo también
        (Ve > ½·φ·Vc)."""
        r = disenar_cortante(60, 40, 0.30, 0.50, 1.5, fc=21, fy=420, Vg_kN=5, nivel="DMO", V2max_kN=160)
        Vc = 0.17 * math.sqrt(21) * 135
        self.assertLess(315 / 0.75 - Vc, 0.66 * math.sqrt(21) * 135)
        self.assertGreater(315 / 0.60 - Vc, 0.66 * math.sqrt(21) * 135)
        self.assertFalse(r["cumple_cortante"])
        self.assertTrue(any("excede" in a for a in r["avisos"]))
        ancha = dict(b_m=0.80, h_m=0.50, fc=21, fy=420, Vg_kN=5, nivel="DMO", V2max_kN=45)
        Vc = 0.17 * math.sqrt(21) * 800 * 450 / 1000                   # 280.5 kN
        self.assertTrue(0.5 * 0.60 * Vc < 85 < 0.5 * 0.75 * Vc)        # Ve = 85
        # V de Mn: 322 y 148 kN. En la segunda la pasa el concreto solo
        for L, phi, s in ((1.8, 0.60, 200), (4.0, 0.75, 225)):
            r = disenar_cortante(20, 12, L_m=L, **ancha)
            self.assertEqual((r["phi"], round(1000 * r["s_resto_m"])), (phi, s))


class TestDatosDeLaViga(unittest.TestCase):
    BIEN = dict(As_sup=11.0, As_inf=6.0, b_m=0.30, h_m=0.50, L_m=5.0, fc=28, fy=420, Vg_kN=30.0)

    def test_un_hueco_o_un_signo_no_pasan(self):
        """Con `Vg_kN` en NaN, que es como llega una celda vacía, la gravedad no se contaba y salía
        «cumple». Con `L_m` en 0 tomaba 4 m."""
        for k, malos in (("Vg_kN", (float("nan"), None)), ("As_sup", (float("nan"), -11.0)),
                         ("As_inf", (float("nan"), -6.0)), ("b_m", (0, -0.3, float("nan"))),
                         ("h_m", (0, 0.05, float("nan"))), ("L_m", (0, None, -5.0, float("nan"))),
                         ("V2max_kN", (float("nan"),))):
            for v in malos:
                with self.assertRaises(ValueError, msg=(k, v)):
                    disenar_cortante(**{**self.BIEN, "nivel": "DMO", k: v})

    def test_una_luz_de_menos_de_un_metro_cuenta_como_es(self):
        """El cortante de los momentos se partía por 1 m aunque la luz fuera de 0.60."""
        a, b = (disenar_cortante(**{**self.BIEN, "L_m": L, "Vg_kN": 0.0}) for L in (0.6, 1.2))
        self.assertAlmostEqual(a["V_cap"], 2 * b["V_cap"], delta=0.2)


class TestRuta2E(unittest.TestCase):
    """DMO C.21.3.3: Ve = MENOR entre (a) capacidad con Mn y (b) combos con el
    sismo DUPLICADO (2·V2max − Vg). La (b) salva las vigas de LUZ CORTA, donde
    (a) explota al dividir por ln (bug real 2026-07-12: 245 vigas condenadas
    por capacidad cuando ETABS, que aplica el mín, las pasaba)."""

    def test_luz_corta_dmo_gobierna_2E(self):
        # viga corta (ln→1 m) con As alto: capacidad ≈ (Mn+Mn)/1 = enorme;
        # V2max real de combos = 60 kN, Vg = 20 → (b) = 2·60−20 = 100 kN
        r = CV.disenar_cortante(15.0, 15.0, 0.30, 0.50, 0.95, fc=21, fy=420,
                                Vg_kN=20, nivel="DMO", V2max_kN=60.0)
        self.assertEqual(r["Ve"], 100.0)
        self.assertIn("2E", r["ruta"])
        self.assertEqual(r["Ve_2E"], 100.0)
        self.assertEqual(r["avisos"], [])           # ya no excede el tope

    def test_luz_normal_gobierna_capacidad(self):
        # viga larga: capacidad (Mn/ln) es menor que 2E → gobierna (a)
        r = CV.disenar_cortante(10.0, 6.0, 0.30, 0.50, 6.0, fc=28, fy=420,
                                Vg_kN=40, nivel="DMO", V2max_kN=200.0)
        self.assertEqual(r["ruta"], "capacidad")
        self.assertEqual(r["Ve"], round(r["V_cap"] + 40.0, 1))

    def test_des_ignora_v2max(self):
        # DES (C.21.5.4) NO tiene la alternativa 2E: capacidad siempre
        des = CV.disenar_cortante(15.0, 15.0, 0.30, 0.50, 0.95, fc=21, fy=420,
                                  Vg_kN=20, nivel="DES", V2max_kN=60.0)
        self.assertEqual(des["ruta"], "capacidad")
        self.assertIsNone(des["Ve_2E"])
        self.assertGreater(des["Ve"], 100.0)

    def test_sin_v2max_queda_capacidad(self):
        # sin dato de combos la (b) no aplica (conservador, legacy)
        r = CV.disenar_cortante(15.0, 15.0, 0.30, 0.50, 0.95, fc=21, fy=420,
                                Vg_kN=20, nivel="DMO")
        self.assertEqual(r["ruta"], "capacidad")
        self.assertTrue(any("máxima" in a for a in r["avisos"]))

    def test_combo_sin_sismo_no_se_duplica(self):
        # V2max ≤ Vg (gobierna gravedad): (b) = max(V2, 2V2−Vg) = V2max
        r = CV.disenar_cortante(15.0, 15.0, 0.30, 0.50, 0.95, fc=21, fy=420,
                                Vg_kN=80, nivel="DMO", V2max_kN=80.0)
        self.assertEqual(r["Ve_2E"], 80.0)



class TestMaterialesEnMPa(unittest.TestCase):
    """Este módulo y `despiece` van en MPa; las cimentaciones, en kg/cm²."""

    def test_raiz_de_fc_hasta_8_3(self):
        """C.11.1.2 y, en los traslapos, C.12.1.2."""
        self.assertAlmostEqual(CV.vs_maximo(80.0), 0.66 * 8.3, places=9)
        self.assertAlmostEqual(CV.vs_maximo(60.0), 0.66 * math.sqrt(60.0), places=9)
        self.assertEqual((CV.raiz_fc_mpa(25.0), CV.raiz_fc_mpa(90.0)), (5.0, 8.3))
        # C.11.4.2: fyt ≤ 420 en el estribo mínimo; con 500 lo separaba más
        self.assertEqual(CV.s_max_av_min(142.0, 300.0, 28.0, 500.0), CV.s_max_av_min(142.0, 300.0, 28.0, 420.0))
        self.assertEqual(CV.s_max_cortante(500.0, 2.80, 100.0), 125.0)               # 0.33·8.3 = 2.74
        self.assertAlmostEqual(CV.s_max_av_min(142.0, 300.0, 100.0, 420.0), 142.0 * 420.0 / (0.062 * 8.3 * 300.0), places=6)
        r = CV.disenar_cortante(10.0, 6.0, 0.30, 0.50, 5.0, fc=100.0, nivel="DMO")
        self.assertAlmostEqual(r["Vc"], 0.17 * 8.3 * 300 * 450 / 1000, places=1)
        self.assertAlmostEqual(despiece.traslapo_clase_b(6, 80.0, 414.0), 0.588, places=3)

    def test_kg_cm2_donde_van_mpa_se_rechaza(self):
        """f'c = 210 y fy = 4200 daban una viga con la décima parte de los estribos."""
        for f in (lambda fc, fy: CV.disenar_cortante(10.0, 6.0, 0.30, 0.50, 5.0, fc=fc, fy=fy),
                  lambda fc, fy: CV.momento_probable(10.0, 0.30, 0.45, fc, fy),
                  lambda fc, fy: despiece.traslapo_clase_b(6, fc, fy),
                  lambda fc, fy: despiece.procesar_vigas([], fc=fc, fy=fy),
                  lambda fc, fy: despiece.procesar_columnas([], fc=fc, fyt=fy)):
            for fc, fy in ((210.0, 420.0), (21.0, 4200.0), (14.0, 420.0), (21.0, 600.0)):
                with self.assertRaises(ValueError, msg=(fc, fy)) as e:
                    f(fc, fy)
                self.assertIn("Acá va en MPa", str(e.exception))
            f(17.0, 420.0)
            f(28.0, 500.0)
        for f in (CV.vs_maximo, CV.raiz_fc_mpa):
            with self.assertRaises(ValueError):
                f(210.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestPisoDe50mm(unittest.TestCase):
    """`_redondea` tiene un piso constructivo de 50 mm y ahí se escondía un
    déficit de cortante.

    Redondear hacia abajo es conservador; el piso no lo es. Si el cortante pide
    menos de 50 mm, el estribo a 50 mm NO da el Vs y la salida salía igual a la
    de una viga que cumple.

    El tope de C.11.4.7.9 no lo tapaba: los dos límites solo coinciden en vigas
    angostas. El hueco se abre cuando `b > Av·fy/50 ÷ 0.66·√f'c` ≈ 342 mm y
    crece con el ancho.
    """

    # Casos medidos: (b, h, L, As) que caen dentro del hueco.
    EN_EL_HUECO = [(0.60, 0.90, 6.5, 125.5), (0.50, 0.80, 5.5, 83.5),
                   (0.40, 0.70, 6.5, 138.0)]

    def _s_provisto(self, r, h_m, Av=AV_3_MM2, fy=420.0, zona="s_conf_m"):
        """Vs que de verdad entregan los estribos al espaciamiento devuelto."""
        d = (h_m - 0.05) * 1000.0
        return Av * fy * d / (r[zona] * 1000.0) / 1000.0

    def test_el_hueco_se_reporta(self):
        for b, h, L, As in self.EN_EL_HUECO:
            r = disenar_cortante(As, As, b, h, L, fc=28.0, fy=420.0, Vg_kN=80.0)
            self.assertFalse(r["cumple_cortante"], msg=f"V{b*100:.0f}x{h*100:.0f}")
            self.assertLess(r["s_req_mm"], 50.0)
            self.assertTrue(any("no alcanza el Vs" in a for a in r["avisos"]),
                            msg=f"V{b*100:.0f}x{h*100:.0f}: {r['avisos']}")

    def test_el_deficit_es_grande_en_vigas_anchas(self):
        """No es un redondeo: en una V60 el estribo entrega 43 % menos Vs del
        requerido, y antes salía sin un solo aviso."""
        r = disenar_cortante(125.5, 125.5, 0.60, 0.90, 6.5, fc=28.0, fy=420.0,
                             Vg_kN=80.0)
        falta = 1 - self._s_provisto(r, 0.90) / r["Vs"]
        self.assertGreater(falta, 0.35)

    def test_el_deficit_crece_con_el_ancho(self):
        """La cota del hueco es 1 − Av·fy/50 ÷ (0.66·√f'c·b), así que depende
        solo del ancho. Si esta relación se invierte, el análisis está mal."""
        faltas = []
        for b, h, L, As in sorted(self.EN_EL_HUECO):
            r = disenar_cortante(As, As, b, h, L, fc=28.0, fy=420.0, Vg_kN=80.0)
            faltas.append((b, 1 - self._s_provisto(r, h) / r["Vs"]))
        for (b0, f0), (b1, f1) in zip(faltas, faltas[1:]):
            self.assertLess(f0, f1, msg=f"b={b0} vs b={b1}")

    def test_la_viga_angosta_la_atrapaba_el_tope(self):
        """Por debajo de ~342 mm de ancho el aviso de C.11.4.7.9 salta primero,
        que es por lo que el hueco no se veía en las vigas de vivienda."""
        r = disenar_cortante(40.0, 40.0, 0.30, 0.50, 2.5, fc=28.0, fy=420.0,
                             Vg_kN=80.0)
        self.assertTrue(any("resistencia máxima" in a for a in r["avisos"]))

    def test_el_caso_normal_sigue_cumpliendo(self):
        for As in (5.0, 10.0, 20.0, 30.0):
            r = disenar_cortante(As, As, 0.30, 0.50, 6.0, fc=28.0, fy=420.0,
                                 Vg_kN=50.0)
            self.assertTrue(r["cumple_cortante"], msg=f"As={As}")
            self.assertEqual(r["avisos"], [], msg=f"As={As}")

    def test_cuando_dice_que_cumple_el_estribo_da_el_vs(self):
        """Comprobación física: si `cumple_cortante` es True, el Av al
        espaciamiento devuelto tiene que alcanzar el Vs de verdad."""
        for As in (5.0, 10.0, 20.0, 30.0, 45.0, 60.0):
            for b, h in ((0.30, 0.50), (0.40, 0.70), (0.60, 0.90)):
                r = disenar_cortante(As, As, b, h, 6.0, fc=28.0, fy=420.0,
                                     Vg_kN=50.0)
                if not r["cumple_cortante"] or r["Vs"] <= 0:
                    continue
                self.assertGreaterEqual(self._s_provisto(r, h) * 1.001, r["Vs"],
                                        msg=f"As={As} V{b*100:.0f}x{h*100:.0f}")
                Vc = 0.17 * math.sqrt(28) * b * (h - 0.05) * 1000
                self.assertGreaterEqual((self._s_provisto(r, h, zona="s_resto_m") + Vc) * 1.001,
                                        r["Ve"] / 0.75, msg=f"As={As} V{b*100:.0f}x{h*100:.0f}, resto")

    def test_un_estribo_mayor_resuelve_el_hueco(self):
        """El aviso dice que se suba el diámetro, así que eso tiene que
        funcionar: con Ø1/2" (#4, 2 ramas = 258 mm²) el mismo caso cumple. Si
        no, el consejo del aviso no sirve."""
        for b, h, L, As in self.EN_EL_HUECO:
            malo = disenar_cortante(As, As, b, h, L, fc=28.0, fy=420.0,
                                    Vg_kN=80.0)
            bueno = disenar_cortante(As, As, b, h, L, fc=28.0, fy=420.0,
                                     Vg_kN=80.0, Av_mm2=2 * 129.0)
            self.assertFalse(malo["cumple_cortante"])
            self.assertTrue(bueno["cumple_cortante"],
                            msg=f"V{b*100:.0f}x{h*100:.0f}: {bueno['avisos']}")

    def test_sin_cortante_no_hay_deficit(self):
        r = disenar_cortante(0.0, 0.0, 0.30, 0.50, 6.0, fc=28.0, fy=420.0)
        self.assertTrue(r["cumple_cortante"])


class TestInvariantesFisicas(unittest.TestCase):
    """Relaciones que tienen que cumplirse siempre, sin referencia externa."""

    def _r(self, **kw):
        base = dict(As_sup=20.0, As_inf=15.0, b_m=0.30, h_m=0.50, L_m=6.0,
                    fc=28.0, fy=420.0, Vg_kN=50.0)
        base.update(kw)
        return disenar_cortante(**base)

    def test_luz_mas_corta_mas_cortante_de_capacidad(self):
        """Ve = (Mpr⁻ + Mpr⁺)/ln: la luz está en el denominador. Es lo que
        condenaba las vigas cortas en DES."""
        previo = 0.0
        for L in (8.0, 6.0, 4.0, 2.5):
            v = self._r(L_m=L)["V_cap"]
            self.assertGreater(v, previo, msg=f"L={L}")
            previo = v

    def test_mas_acero_mas_cortante_de_diseno(self):
        """El contrasentido del diseño por capacidad: más acero de flexión
        exige MÁS estribos, no menos."""
        previo = 0.0
        for As in (10.0, 20.0, 35.0):
            v = self._r(As_sup=As, As_inf=As)["V_cap"]
            self.assertGreater(v, previo, msg=f"As={As}")
            previo = v

    def test_des_exige_mas_que_dmo(self):
        """1.25·fy contra 1.0·fy, y además Vc=0 en la zona confinada."""
        des = self._r(nivel="DES")
        dmo = self._r(nivel="DMO")
        self.assertGreater(des["V_cap"], dmo["V_cap"])
        self.assertGreaterEqual(des["Vs"], dmo["Vs"])

    def test_la_gravedad_suma_al_cortante(self):
        self.assertGreater(self._r(Vg_kN=120.0)["Ve"], self._r(Vg_kN=0.0)["Ve"])

    def test_el_signo_de_la_gravedad_no_importa(self):
        self.assertAlmostEqual(self._r(Vg_kN=-80.0)["Ve"],
                               self._r(Vg_kN=80.0)["Ve"], places=9)

    def test_confinada_nunca_mas_floja_que_el_resto(self):
        for As in (5.0, 15.0, 30.0, 50.0):
            r = self._r(As_sup=As, As_inf=As)
            self.assertLessEqual(r["s_conf_m"], r["s_resto_m"], msg=f"As={As}")

    def test_espaciamientos_multiplos_de_25_mm(self):
        for As in (5.0, 15.0, 30.0, 50.0):
            r = self._r(As_sup=As, As_inf=As)
            for s in (r["s_conf_m"] * 1000.0, r["s_resto_m"] * 1000.0):
                self.assertAlmostEqual(s / 25.0, round(s / 25.0), places=9,
                                       msg=f"As={As} s={s}")

    def test_si_d_medios_es_justo_un_multiplo_va_ese(self):
        """h = 60: d = 55 y d/2 = 27.5 cm. El decimal de la resta lo dejaba en 274.9999 mm y salía cada 25."""
        for h, s in ((0.60, 0.275), (0.70, 0.325), (0.85, 0.40), (0.95, 0.45)):
            r = disenar_cortante(6.0, 4.0, 0.30, h, 7.0, fc=21.0, fy=420.0, Vg_kN=10.0, nivel="DMO")
            self.assertEqual(r["s_resto_m"], s, h)

    def test_sin_acero_no_hay_cortante_de_capacidad(self):
        r = self._r(As_sup=0.0, As_inf=0.0, Vg_kN=0.0)
        self.assertEqual(r["V_cap"], 0.0)
        self.assertEqual(r["Ve"], 0.0)

    def test_concreto_mas_resistente_aporta_mas_vc(self):
        flojo = self._r(fc=21.0, As_sup=2.0, As_inf=2.0, Vg_kN=200.0)
        duro = self._r(fc=35.0, As_sup=2.0, As_inf=2.0, Vg_kN=200.0)
        self.assertGreater(duro["Vc"], flojo["Vc"])
