"""
Pruebas de engine/despiece.py — el módulo que decide el acero que se COMPRA y
se AMARRA en obra.

Estaba sin una sola prueba, y es el de consecuencia más directa del repo: sus
salidas se vuelven una minuta, un pedido a la ferretería y un armado. Un error
acá no da un número feo en pantalla, da varillas mal cortadas.

Las cifras de peso NO se copian de la salida del módulo: se contrastan contra
la tabla de catálogo ASTM A615 (la que usan las siderúrgicas colombianas), que
es una fuente independiente del código.

`TestCortanteNoSeCalla` fija el bug encontrado al escribir estas pruebas: con
cortante alto el estribo Ø3/8" a 5 cm no da el Av requerido, y el módulo lo
devolvía sin decirlo.
"""
import itertools
import math
import random
import re
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import cortante_viga, despiece

# Peso lineal de catálogo (kg/m), ASTM A615 — fuente INDEPENDIENTE del módulo.
CATALOGO_KG_M = {3: 0.560, 4: 0.994, 5: 1.552, 6: 2.235, 7: 3.042,
                 8: 3.973, 9: 5.060, 10: 6.404, 11: 7.907}


class TestPesoDeBarra(unittest.TestCase):
    """El peso se calcula por la sección geométrica del diámetro. Si alguien
    lo cambia al área nominal, el cuadro deja de cuadrar con el modelo BIM."""

    def test_coincide_con_el_catalogo(self):
        for num, kg in CATALOGO_KG_M.items():
            calc = despiece.kg_m_barra(num)
            self.assertLess(abs(calc / kg - 1), 0.01,
                            msg=f"#{num}: {calc:.4f} vs catálogo {kg}")

    def test_es_pi_cuarto_d_cuadrado_por_densidad(self):
        d = despiece.NUM_DIAM_MM[6] / 1000.0
        self.assertAlmostEqual(despiece.kg_m_barra(6),
                               math.pi / 4 * d * d * despiece.DENSIDAD_ACERO,
                               places=12)

    def test_area_nominal_pesaria_distinto(self):
        """Por qué no se pesa con el área nominal: en la #4 sobre-reporta 1.8 %
        y en la #6 SUB-reporta. No es un sesgo constante que se pueda corregir
        con un factor."""
        sobre_4 = (1.29e-4 * despiece.DENSIDAD_ACERO) / despiece.kg_m_barra(4) - 1
        sobre_6 = (2.84e-4 * despiece.DENSIDAD_ACERO) / despiece.kg_m_barra(6) - 1
        self.assertGreater(sobre_4, 0.015)
        self.assertLess(sobre_6, 0.0)

    def test_numero_desconocido_no_revienta(self):
        self.assertGreater(despiece.kg_m_barra(99), 0.0)

    def test_mas_grueso_pesa_mas(self):
        previo = 0.0
        for num in sorted(despiece.NUM_DIAM_MM):
            kg = despiece.kg_m_barra(num)
            self.assertGreater(kg, previo, msg=f"#{num}")
            previo = kg


class TestProponerBarras(unittest.TestCase):

    def test_siempre_cubre_el_area_pedida(self):
        for As in (0.5, 2.0, 5.0, 8.13, 15.0, 27.4, 40.0):
            p = despiece.proponer_barras(As)
            self.assertGreaterEqual(p["As_prop_cm2"] + 1e-9, As, msg=f"As={As}")

    def test_elige_el_menor_exceso_posible(self):
        """Comprobación por fuerza bruta contra TODAS las combinaciones
        legales: la elegida tiene que ser la de menor sobrante."""
        for As in (2.0, 5.0, 8.13, 15.0, 27.4):
            p = despiece.proponer_barras(As, n_min=2, n_max=20)
            excesos = []
            for _, area in despiece.BARRAS:
                n = max(2, math.ceil(As / area))
                if n <= 20:
                    excesos.append(n * area - As)
            self.assertTrue(excesos, msg=f"As={As}: ninguna combinación legal")
            self.assertGreaterEqual(min(excesos), 0.0)
            self.assertAlmostEqual(p["As_prop_cm2"] - As, min(excesos),
                                   places=2, msg=f"As={As}")

    def test_simetrica_da_numero_par(self):
        for As in (2.0, 5.0, 8.13, 15.0, 27.4, 33.0):
            p = despiece.proponer_barras(As, simetrica=True)
            self.assertEqual(p["n"] % 2, 0, msg=f"As={As} → {p['texto']}")

    def test_respeta_el_minimo_de_barras(self):
        p = despiece.proponer_barras(0.4, n_min=4)
        self.assertGreaterEqual(p["n"], 4)

    def test_area_cero_no_propone_nada(self):
        for As in (0.0, -1.0):
            p = despiece.proponer_barras(As)
            self.assertEqual(p["n"], 0)
            self.assertEqual(p["texto"], "—")

    def test_area_enorme_sigue_devolviendo_algo(self):
        """Si ni la barra más gruesa alcanza con n_max, devuelve la #8 con las
        que hagan falta en vez de reventar. Excede n_max a propósito: el aviso
        es que el número sale absurdo, no una excepción."""
        p = despiece.proponer_barras(200.0, n_max=20)
        self.assertGreater(p["n"], 20)
        self.assertEqual(p["barra"], 'Ø1"')

    def test_con_el_ancho_cada_diametro_tiene_su_tope(self):
        """C.7.6.1: en una capa, separación libre ≥ db y ≥ 2.5 cm. V30: entre
        estribos hay 20.1 cm. 5 #7 piden 21.1 y no entran; 4 #8 piden 17.8."""
        self.assertEqual(despiece.proponer_barras(19.0, n_max=5)["texto"],
                         '5Ø7/8" (#7)')
        self.assertEqual(despiece.proponer_barras(19.0, n_max=5, b_cm=30.0)["texto"],
                         '4Ø1" (#8)')

    def test_cuantas_entran_segun_el_diametro(self):
        """Entre estribos: V25 15.1 cm, V30 20.1, V40 30.1, V58 48.1. La #4 y la #5
        van con el paso de la #6. En la V58, 10 #8 piden 48.26: su separación libre
        es el diámetro, 2.54, y no 2.5."""
        for b, esperado in ((25.0, [4, 4, 4, 3, 3]), (30.0, [5, 5, 5, 4, 4]),
                            (40.0, [7, 7, 7, 6, 6]), (58.0, [11, 11, 11, 10, 9])):
            self.assertEqual([despiece._caben_por_capa(b, db)
                              for db in despiece.DB_CM.values()], esperado, msg=b)

    def test_dice_si_ninguna_entra(self):
        self.assertTrue(despiece.proponer_barras(15.0, b_cm=25.0)["cabe"])
        self.assertFalse(despiece.proponer_barras(17.0, b_cm=25.0)["cabe"])
        self.assertFalse(despiece.proponer_barras(200.0, n_max=20)["cabe"])

    def test_en_una_viga_ancha_entran_mas_de_doce(self):
        """El tope de 12 es para elegir la barra, no lo que entra. V80: 13 #8 piden
        63.5 cm y entre estribos hay 70.1."""
        p = despiece.proponer_barras(65.0, n_max=12, b_cm=80.0)
        self.assertEqual((p["texto"], p["cabe"]), ('13Ø1" (#8)', True))

    def test_el_texto_trae_el_numero_de_barra(self):
        p = despiece.proponer_barras(8.0)
        self.assertRegex(p["texto"], r"^\d+Ø.+\(#\d\)$")
        self.assertEqual(despiece._n_barras(p["texto"]), p["n"])


class TestSeccionQueNoAlcanza(unittest.TestCase):

    def test_no_propone_ninguna_barra(self):
        """`flexion.as_flexion` da infinito cuando el momento no cabe en la sección."""
        p = despiece.proponer_barras(math.inf)
        self.assertEqual((p["texto"], p["n"], p["cabe"]), ("sección insuficiente", 0, False))
        for cara in despiece.barras_viga(math.inf, math.inf, 30.0, n_max=12):
            self.assertFalse(cara["cabe"])

    def test_cuantia_de_las_barras_propuestas(self):
        """V30x50, d = 44: sola admite 20.39 cm² con εt = 0.004 (C.10.3.5), y con otro
        tanto en la cara comprimida, hasta el 2.5 % (C.21.5.2.1): 33 cm²."""
        def cumple(sup, inf):
            return despiece.cumple_cuantia_viga({"As_prop_cm2": sup}, {"As_prop_cm2": inf},
                                                30.0, 50.0, 44.0, 210.0, 4200.0)
        self.assertTrue(cumple(20.3, 0.0))
        self.assertFalse(cumple(20.5, 0.0))
        self.assertFalse(cumple(0.0, 20.5))
        self.assertTrue(cumple(32.9, 32.9))
        self.assertFalse(cumple(33.1, 33.1))


class TestEstribosViga(unittest.TestCase):
    """Zona confinada de 2h, según el nivel de disipación:
      DES, C.21.5.3.2 (Decreto 092 de 2011): s ≤ mín(d/4; 6·db; 15 cm)
      DMO, C.21.3.4.6: s ≤ mín(d/4; 8·db; 24·de; 30 cm)"""

    # (b, h, db) en cm
    VIGAS = ((25.0, 40.0, 1.27), (30.0, 50.0, 1.59), (40.0, 70.0, 2.54),
             (20.0, 30.0, 1.27), (30.0, 60.0, 1.27), (40.0, 90.0, 2.54))

    def _r(self, Av=0.0006, b=30.0, h=50.0, db=1.59, L=6.0, **kw):
        return despiece.estribos_viga(Av, b, h, db, L, **kw)

    def test_sin_nivel_rige_el_limite_de_des(self):
        """V30x60 con barra #4 y sin cortante que gobierne: d = 54 cm →
        mín(13.5; 6·1.27 = 7.62; 15) = 7.62 → @7.5. Con el 8·db del texto de
        2010 salía 10.16 → @10, más separado de lo permitido."""
        r = self._r(Av=0.0, h=60.0, db=1.27)
        self.assertEqual(r["s_conf_cm"], 7.5)
        self.assertIn("@7.5 en 2h", r["texto"])

    def test_des_respeta_los_tres_limites_del_decreto_092(self):
        for b, h, db in self.VIGAS:
            limite = min((h - 6.0) / 4, 6 * db, 15.0)
            self.assertLessEqual(self._r(Av=0.0, b=b, h=h, db=db, nivel="DES")["s_conf_cm"],
                                 limite + 1e-9, msg=f"{b}x{h}, db={db}")

    def test_dmo_respeta_los_cuatro_limites(self):
        for b, h, db in self.VIGAS:
            limite = min((h - 6.0) / 4, 8 * db, 24 * despiece.ESTRIBO_DE, 30.0)
            self.assertLessEqual(self._r(Av=0.0, b=b, h=h, db=db, nivel="DMO")["s_conf_cm"],
                                 limite + 1e-9, msg=f"{b}x{h}, db={db}")

    def test_dmo_conserva_el_ocho_db(self):
        """La misma V30x60 en DMO: mín(13.5; 8·1.27 = 10.16; 22.8; 30) → @10."""
        r = self._r(Av=0.0, h=60.0, db=1.27, nivel="DMO")
        self.assertEqual(r["s_conf_cm"], 10.0)

    def test_resto_no_pasa_de_medio_peralte(self):
        for h in (30.0, 50.0, 70.0):
            r = self._r(h=h)
            self.assertLessEqual(r["s_resto_cm"], (h - 6.0) / 2 + 1e-9)

    def test_cortante_alto_reduce_el_limite_a_la_mitad(self):
        """C.11.4.5.3. V30x40, d = 34 cm, f'c 21: con Av = 11 cm²/m, Vs/(bw·d) =
        0.0011·420/0.30 = 1.54 MPa > 0.33·√21 = 1.512 → d/4 = 8.5 → @7.5. Por
        resistencia alcanza con 12.9 y salía @12.5. Con 10 cm²/m son 1.40 MPa."""
        self.assertEqual(self._r(Av=11e-4, h=40.0)["s_resto_cm"], 7.5)
        self.assertEqual(self._r(Av=10e-4, h=40.0)["s_resto_cm"], 12.5)

    def test_el_limite_del_cortante_alto_depende_del_concreto(self):
        """La misma viga con f'c 28: 0.33·√28 = 1.746 MPa y sigue en d/2."""
        self.assertEqual(self._r(Av=11e-4, h=40.0, fc=28.0)["s_resto_cm"], 12.5)

    def test_marca_que_no_llega_a_d_cuartos(self):
        """V25x25 con cortante alto: d/4 = 4.75 y el mínimo constructivo es 5."""
        self.assertFalse(self._r(Av=10e-4, b=25.0, h=25.0)["cumple_cortante"])

    def test_el_resto_no_pasa_del_estribo_minimo(self):
        """C.11.4.6.3. V65x80 con 3 ramas #3 y acero de 280 MPa: 213·280/(0.35·
        650) = 262 mm → @25. Con 420 son 393 y manda el tope práctico de 30."""
        self.assertEqual(self._r(Av=0.0, b=65.0, h=80.0, fyt=280.0)["s_resto_cm"], 25.0)
        self.assertEqual(self._r(Av=0.0, b=65.0, h=80.0)["s_resto_cm"], 30.0)

    def test_confinada_mas_apretada_que_el_resto(self):
        r = self._r()
        self.assertLessEqual(r["s_conf_cm"], r["s_resto_cm"])

    def test_espaciamientos_son_multiplos_practicos(self):
        """Nadie amarra a 7.3 cm: la salida va a múltiplos de 2.5 cm."""
        for Av in (0.0, 0.0003, 0.0006, 0.0012, 0.0020):
            r = self._r(Av=Av)
            for s in (r["s_conf_cm"], r["s_resto_cm"]):
                self.assertAlmostEqual(s / 2.5, round(s / 2.5), places=9,
                                       msg=f"Av={Av} → s={s}")

    def test_mas_cortante_menos_separacion(self):
        previo = 1e9
        for Av in (0.0002, 0.0006, 0.0012, 0.0020):
            s = self._r(Av=Av)["s_resto_cm"]
            self.assertLessEqual(s, previo, msg=f"Av={Av}")
            previo = s

    def test_viga_ancha_pide_ramas_suplementarias(self):
        """C.7.10.5.3: ninguna longitudinal a más de 15 cm libres de una rama."""
        self.assertEqual(self._r(b=25.0)["n_ramas"], 2)
        self.assertGreater(self._r(b=60.0)["n_ramas"], 2)

    def test_las_ramas_extra_aparecen_en_el_texto(self):
        self.assertIn("gancho", self._r(b=60.0)["texto"])
        self.assertNotIn("gancho", self._r(b=25.0)["texto"])

    def test_mas_ramas_pesan_mas(self):
        self.assertGreater(self._r(b=60.0)["kg"], self._r(b=25.0)["kg"])

    def test_viga_mas_larga_lleva_mas_acero(self):
        self.assertGreater(self._r(L=8.0)["kg"], self._r(L=4.0)["kg"])

    def test_el_gancho_de_la_barra_alterna_va_solo_en_2h(self):
        """El apoyo lateral se pide donde van estribos de confinamiento (C.21.5.3.3
        en DES, C.21.3.4.7 en DMO). El resto sigue con las ramas de siempre."""
        sin, con = self._r(), self._r(n_cara=4)
        self.assertEqual((con["n_ramas_conf"], con["n_ramas"]), (3, 2))
        self.assertEqual(con["texto"],
                         sin["texto"] + " + 1 gancho(s) suplem. en 2h (3 ramas)")
        self.assertIn("+ 2 gancho(s) suplem. en 2h (4 ramas) y 1 en el resto (3 ramas)",
                      self._r(b=50.0, h=60.0, n_cara=6)["texto"])

    def test_el_gancho_de_2h_no_cuenta_para_el_cortante(self):
        """El Av llega para toda la viga y fuera de 2h ese gancho no está. V30x50 con
        14 cm²/m: 1.42/14 → @10 (con 3 ramas sería @15). V80x80 con acero de 280:
        manda el Av mínimo, 4·71·280/(0.35·800) = 284 mm → @27.5."""
        for kw, resto in ((dict(Av=14e-4), 10.0),
                          (dict(Av=0.0, b=80.0, h=80.0, fyt=280.0), 27.5)):
            sin, con = self._r(**kw), self._r(n_cara=10, **kw)
            self.assertGreater(con["n_ramas_conf"], con["n_ramas"], msg=kw)
            self.assertEqual(con["s_resto_cm"], resto, msg=kw)
            for k in ("s_conf_cm", "s_resto_cm", "s_req_cortante_cm", "cumple_cortante"):
                self.assertEqual(con[k], sin[k], msg=(kw, k))

    def test_el_gancho_de_2h_pesa_solo_en_2h(self):
        """V30x60 con #4: @7.5 en 120 cm de cada extremo → 240/7.5 + 2 = 34 estribos
        con un gancho de 0.52 + 0.15 = 0.67 m: 34·0.67·0.557 = 12.7 kg."""
        kw = dict(Av=0.0, h=60.0, db=1.27)
        de_mas = self._r(n_cara=4, **kw)["kg"] - self._r(n_cara=3, **kw)["kg"]
        self.assertAlmostEqual(de_mas, 12.7, delta=0.1)

    def test_en_una_viga_corta_las_zonas_de_2h_llegan_a_media_luz(self):
        """V30x65 de 1.05 m en DMO con #4: las dos zonas de 130 cm no entran y va @10
        en toda la luz, 105/10 + 2 = 12.5 estribos de 1.73 m. Sumando 2h por extremo
        salían 28. Con 5 barras por cara, cada uno lleva un gancho de 0.72 m."""
        kw = dict(Av=0.0, h=65.0, db=1.27, L=1.05, nivel="DMO")
        self.assertEqual(self._r(**kw)["s_conf_cm"], 10.0)
        for n_cara, largo in ((3, 1.73), (5, 1.73 + 0.72)):
            self.assertAlmostEqual(self._r(n_cara=n_cara, **kw)["kg"],
                                   12.5 * largo * 0.557, places=1, msg=n_cara)

    def test_el_peso_crece_con_la_luz_tambien_por_debajo_de_4h(self):
        """V30x50, 4h = 2 m, todo @7.5 hasta ahí: medio metro más de luz son siempre
        0.5/0.075 = 6.7 estribos de 1.43 m, 5.3 kg. Después de 4h va el resto, @20."""
        luces = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)
        kg = [self._r(Av=0.0, L=L)["kg"] for L in luces]
        for i, esperado in enumerate((5.3, 5.3, 5.3, 2.0, 2.0)):
            self.assertAlmostEqual(kg[i + 1] - kg[i], esperado, delta=0.1, msg=luces[i])


class TestRamasViga(unittest.TestCase):
    """Ramas (en 2h, en el resto): una cada ≤ 30 cm de ancho útil y, en 2h, nunca
    dos barras seguidas sin apoyo."""

    def test_la_barra_alterna_queda_apoyada(self):
        """C.7.10.5.3 (Decreto 092): entre dos barras apoyadas cabe una sin apoyo,
        no dos. En una V30, 2 ramas alcanzan para 3 barras por cara y cada gancho
        más, para otras 2."""
        for n, en_2h in ((0, 2), (2, 2), (3, 2), (4, 3), (5, 3)):
            self.assertEqual(despiece.ramas_viga(30.0, n), (en_2h, 2), msg=n)

    def test_en_la_viga_ancha_manda_la_mayor_de_las_dos_reglas(self):
        """V50: 40.1 cm útiles → 3 ramas en toda la viga, que alcanzan para 5."""
        self.assertEqual(despiece.ramas_viga(50.0, 5), (3, 3))
        self.assertEqual(despiece.ramas_viga(50.0, 6), (4, 3))
        self.assertEqual(despiece.ramas_viga(50.0, 8), (5, 3))

    def test_con_dos_capas_cuenta_la_de_afuera(self):
        """C.21.5.3.3 pide el apoyo de las barras más cercanas a la cara. En una V25
        caben 4 por capa: 6 van en dos, y se apoyan las 4 de afuera."""
        self.assertEqual(despiece.ramas_viga(25.0, 6), despiece.ramas_viga(25.0, 4))


class TestBarrasViga(unittest.TestCase):
    """C.2.2: el gancho suplementario abraza una barra en cada extremo, así que
    ninguna cara puede llevar menos barras que ramas tiene el estribo."""

    def test_si_alcanzan_quedan_las_de_menor_exceso(self):
        sup, inf = despiece.barras_viga(8.0, 6.0, 30.0, 5)
        self.assertEqual(sup, despiece.proponer_barras(8.0, n_max=5))
        self.assertEqual(inf, despiece.proponer_barras(6.0, n_max=5))

    def test_la_cara_corta_queda_con_una_barra_por_rama(self):
        """V50: abajo 4 #8 piden 3 ramas; arriba, para 10.1 cm², salían 2 #8. Pasan
        a 3 #7, no a las 8 #4 que darían menos exceso: ésas pedirían 5 ramas y, por
        ser más delgadas, estribos más juntos."""
        sup, inf = despiece.barras_viga(10.1, 20.0, 50.0, 9)
        self.assertEqual(inf["texto"], '4Ø1" (#8)')
        self.assertEqual(sup["texto"], '3Ø7/8" (#7)')


def _mn(As_t, As_c, b, h, fc=21.0, fy=414.0):
    """Mn (kN·m) de una viga con acero en las dos caras, a 6 cm de cada borde, por
    compatibilidad de deformaciones (C.10.2). cm, cm² y MPa; β1 = 0.85."""
    d, menos, mas = h - 6.0, 0.01, float(h)
    for _ in range(40):
        c = (menos + mas) / 2                               # profundidad del eje neutro
        fs, fsc = (max(-fy, min(fy, 600.0 * x / c)) for x in (d - c, c - 6.0))
        Cc = 0.85 * fc * 0.85 * c * b
        Cs = As_c * (fsc - (0.85 * fc if 0.85 * c > 6.0 else 0.0))
        menos, mas = (menos, c) if Cc + Cs > As_t * fs else (c, mas)
    return (Cc * (d - 0.85 * c / 2) + Cs * (d - 6.0)) / 1000.0


class TestDeformacionMinimaViga(unittest.TestCase):
    """C.10.3.5: el acero a tracción llega al menos a εt = 0.004. En vigas bajas falla
    antes de llegar al 2.5 % de cuantía."""

    def _una(self, nivel):
        viga = {"seccion": "V40x30", "L": 6.0, "As_top_m2": 22e-4}
        return despiece.procesar_vigas([viga], nivel=nivel)[0]

    def test_a_mano(self):
        """V40x30, d = 24: con εt = 0.004, c = 10.29 cm y el concreto da 0.85·21·40·8.74
        = 624 kN. Los 6 #7 de arriba halan 23.22·414 = 961 kN. En DMO irían 6 #4 abajo,
        que ayudan con 7.74·232 = 180 kN y no alcanzan. Faltan 337/0.232 = 14.5 cm²: 4 #7, que
        en DES ya van por la mitad de lo de arriba."""
        fc, fy = 21 * 10.19716, 414 * 10.19716
        for abajo, alcanza in ((7.74, False), (14.2, False), (15.48, True)):
            self.assertIs(despiece.cumple_cuantia_viga({"As_prop_cm2": 23.22}, {"As_prop_cm2": abajo},
                                                       40, 30, 24, fc, fy), alcanza)
        for nivel in ("DMO", "DES"):
            f = self._una(nivel)
            self.assertEqual((f["sup_propuesta"], f["inf_propuesta"]),
                             ('6Ø7/8" (#7)', '4Ø7/8" (#7)'))
            self.assertTrue(f["cumple_cuantia"])
            self.assertEqual(f["estado"], "ok")

    def test_al_borde(self):
        """V35x35, d = 29: el concreto da 660 kN y los 4 #4 de arriba, 5.16·292 = 151. Los 5
        #7 de abajo halan 19.35·414 = 801 kN: alcanza por el 1 %. V40x40, d = 34: 884 y
        11.36·335 = 381 dan 1265 kN, y los 6 #8 de arriba halan 30.6·414 = 1267: no, así que
        abajo van 4 #7 en vez de 4 #6."""
        for nivel, seccion, cara, As, barras in (
                ("DES", "V35x35", "As_bot_m2", 18, ('4Ø1/2" (#4)', '5Ø7/8" (#7)', "ok")),
                ("DMO", "V40x40", "As_top_m2", 26, ('6Ø1" (#8)', '4Ø7/8" (#7)', "ok"))):
            viga = {"seccion": seccion, "L": 6.0, cara: As / 1e4}
            f = despiece.procesar_vigas([viga], nivel=nivel)[0]
            self.assertEqual((f["sup_propuesta"], f["inf_propuesta"], f["estado"]), barras)

    def test_tambien_con_el_acero_abajo(self):
        viga = {"seccion": "V40x30", "L": 6.0, "As_bot_m2": 22e-4}
        f = despiece.procesar_vigas([viga], nivel="DMO")[0]
        self.assertEqual((f["sup_propuesta"], f["inf_propuesta"], f["cumple_cuantia"]),
                         ('4Ø7/8" (#7)', '6Ø7/8" (#7)', True))

    def test_el_acero_de_mas_es_el_justo_y_no_siempre_alcanza(self):
        """Con un poco menos en la otra cara ya no cumple. Y si las barras de tracción pasan del
        2.5 %, no hay acero que lo arregle: sigue en error con la propuesta de siempre."""
        random.seed(3)
        agregadas = 0
        for _ in range(1500):
            b, h = random.choice((30, 35, 40, 50)), random.choice((30, 35, 40, 50))
            A = b * (h - 6)
            As = [random.uniform(0.014, 0.026) * A, random.uniform(0.003, 0.012) * A]
            random.shuffle(As)
            nivel = random.choice(("DES", "DMO"))
            f = despiece.procesar_vigas([{"seccion": f"V{b}x{h}", "L": 6.0, "As_top_m2": As[0] / 1e4,
                                          "As_bot_m2": As[1] / 1e4}], nivel=nivel)[0]
            minimo = f["As_min_cm2"]
            justas = despiece.barras_viga(max(As[0], minimo), max(As[1], minimo), b, 12, nivel)
            puestas = [f["As_sup_prop"], f["As_inf_prop"]]
            if puestas == [x["As_prop_cm2"] for x in justas]:
                self.assertTrue(f["cumple_cuantia"] or not f["cabe"] or max(puestas) > 0.025 * A, msg=(b, h, As))
                continue
            agregadas += 1
            self.assertTrue(f["cumple_cuantia"])
            menor = puestas.index(min(puestas))
            self.assertGreater(puestas[menor], justas[menor]["As_prop_cm2"])       # solo crece esa
            self.assertEqual(puestas[1 - menor], justas[1 - menor]["As_prop_cm2"])
            fc, fy = 21 * 10.19716, 414 * 10.19716
            self.assertFalse(despiece.cumple_cuantia_viga(*justas, b, h, h - 6, fc, fy))
        self.assertGreater(agregadas, 40)


class TestResistenciaMinimaViga(unittest.TestCase):
    """C.21.5.2.2 (DES, Decreto 092 de 2011) y C.21.3.4.4 (DMO). En la cara del nudo, la
    resistencia a momento positivo es al menos la mitad de la negativa (un tercio en DMO)
    y en ninguna sección baja de un cuarto de la mayor (un quinto). Abajo salía lo que
    pedía el análisis: una V30x50 con 4 #8 arriba llevaba 4 #4, el 25 %, y salía «ok»."""

    def _una(self, nivel, seccion, arriba, abajo):
        viga = {"seccion": seccion, "L": 6.0, "As_top_m2": arriba / 1e4,
                "As_bot_m2": abajo / 1e4}
        return despiece.procesar_vigas([viga], nivel=nivel)[0]

    def test_las_fracciones_de_cada_nivel(self):
        self.assertEqual(despiece.fracciones_momento("DES"), (1 / 2, 1 / 4))
        self.assertEqual(despiece.fracciones_momento("DMO"), (1 / 3, 1 / 5))

    def test_abajo_la_mitad_o_un_tercio_de_lo_de_arriba(self):
        for nivel, abajo in (("DES", '3Ø7/8" (#7)'), ("DMO", '3Ø3/4" (#6)')):
            f = self._una(nivel, "V30x50", 16, 2)
            self.assertEqual((f["sup_propuesta"], f["inf_propuesta"], f["estado"]),
                             ('4Ø1" (#8)', abajo, "ok"), msg=nivel)

    def test_ninguna_cara_baja_del_cuarto_de_la_otra(self):
        """V35x45 con 5 #8 abajo: arriba iba el mínimo, 4 #4, el 20 %."""
        f = self._una("DES", "V35x45", 0, 22)
        self.assertEqual((f["sup_propuesta"], f["inf_propuesta"], f["estado"]),
                         ('5Ø1/2" (#4)', '5Ø1" (#8)', "ok"))

    def test_si_ya_alcanza_quedan_las_mismas_barras(self):
        """V40x35: abajo 5.97 cm² con 8.52 arriba, el 70 %. No hay nada que cambiar."""
        f = self._una("DES", "V40x35", 8, 2)
        self.assertEqual((f["sup_propuesta"], f["inf_propuesta"]),
                         ('3Ø3/4" (#6)', '3Ø5/8" (#5)'))

    def test_por_momentos_en_cualquier_viga(self):
        """La norma compara momentos y el módulo compara áreas. Acá va por momentos, con
        la sección completa: si las áreas cumplen, los momentos también."""
        for nivel, en_la_cara, en_todas in (("DES", 1 / 2, 1 / 4), ("DMO", 1 / 3, 1 / 5)):
            for b, h, arriba, abajo in itertools.product(
                    (25, 30, 40, 60), (30, 40, 60, 80), (0, 6, 11, 16, 25, 40), (0, 5, 14, 28)):
                f = self._una(nivel, f"V{b}x{h}", arriba, abajo)
                sup, inf = f["As_sup_prop"], f["As_inf_prop"]
                negativo, positivo = _mn(sup, inf, b, h), _mn(inf, sup, b, h)
                caso = (nivel, f["seccion"], f["sup_propuesta"], f["inf_propuesta"])
                self.assertGreaterEqual(positivo * 1.0001, en_la_cara * negativo, msg=caso)
                self.assertGreaterEqual(negativo * 1.0001, en_todas * positivo, msg=caso)


class TestEstribosColumna(unittest.TestCase):
    """Columna DMO, NSR-10 C.21.3.5 (la cita vieja, C.21.4.4, es de muros).

    Separación en ℓo, la menor de:
      C.21.3.5.6: 8·db; 16·de; un tercio del lado menor; 15 cm
      C.21.3.5.7: la que da Ash ≥ 0.2·(s·bc·f'c/fyt)·(Ag/Ach − 1)  (C.21-2)
                  y Ash ≥ 0.06·s·bc·f'c/fyt                        (C.21-3)
    ℓo ≥ máx(ℓn/6; lado mayor; 50 cm). Fuera de ℓo, 2·s (C.21.3.5.11)."""

    def _r(self, Av=0.0, b=40.0, h=40.0, db=1.91, L=3.0, **kw):
        return despiece.estribos_columna(Av, b, h, db, L, **{"nivel": "DMO", **kw})

    def test_un_tercio_del_lado_menor(self):
        """C40x40, #6, f'c 17: mín(15.3; 15.2; 40/3 = 13.3; 15) y Ash pide 14.6
        → 13.3 → @12.5. Con la mitad del lado salía @15."""
        self.assertEqual(self._r(fc=17.0)["s_conf_cm"], 12.5)

    def test_ocho_db_de_la_longitudinal(self):
        """C60x60, #4, f'c 21: 8·1.27 = 10.16 manda sobre 15.2, 20, 15 y Ash
        (3 ramas: 3·0.71/(0.0033136·52) = 12.4) → @10."""
        self.assertEqual(self._r(b=60.0, h=60.0, db=1.27)["s_conf_cm"], 10.0)

    def test_ash_ecuacion_c21_2(self):
        """C40x40 con 2 ramas y f'c 21: Ag/Ach = 1600/32² = 1.5625 →
        ρ = 0.2·0.5625·21/420 = 0.005625 → s = 1.42/(0.005625·32) = 7.89 → @7.5."""
        r = self._r(n_long=4)
        self.assertAlmostEqual(r["s_ash_cm"], 7.89, places=2)
        self.assertEqual(r["s_conf_cm"], 7.5)
        self.assertTrue(r["cumple_confinamiento"])

    def test_ash_ecuacion_c21_3(self):
        """C90x90: Ag/Ach − 1 = 0.2046 y 0.2·0.2046 = 0.041 < 0.06, manda la
        C.21-3. Con 4 ramas: s = 4·0.71/(0.06·21/420·82) = 11.54 → @10."""
        r = self._r(b=90.0, h=90.0, db=2.54, n_long=16)
        self.assertEqual((r["n_ramas_x"], r["n_ramas_y"]), (4, 4))
        self.assertAlmostEqual(r["s_ash_cm"], 11.54, places=2)
        self.assertEqual(r["s_conf_cm"], 10.0)

    def test_ash_se_revisa_en_las_dos_direcciones(self):
        """C30x60: ρ = 0.2·(1800/(22·52) − 1)·0.05 = 0.0057343. Con bc = 52 hay
        3 ramas (7.14 cm) y con bc = 22 hay 2 (11.26 cm): manda la menor, y
        girar la columna no la cambia."""
        r = self._r(b=30.0, h=60.0)
        self.assertEqual((r["n_ramas_x"], r["n_ramas_y"]), (3, 2))
        self.assertAlmostEqual(r["s_ash_cm"], 7.14, places=2)
        self.assertEqual(self._r(b=60.0, h=30.0)["s_ash_cm"], r["s_ash_cm"])

    def test_diez_exactos_no_bajan_a_siete_y_medio(self):
        """C40x110, f'c 21, 5 ramas contra bc = 102: 3.55/0.355 = 10 justos. El
        decimal flotante da 9.999… y el redondeo hacia abajo lo dejaba en 7.5."""
        r = self._r(b=40.0, h=110.0, db=2.54)
        self.assertEqual((r["n_ramas_x"], r["n_ramas_y"]), (5, 3))
        self.assertEqual(r["s_conf_cm"], 10.0)

    def test_alternativa_de_estribos_cada_10_cm(self):
        """C.21.3.5.9: con f'c ≤ 35 MPa y ramas a ≤ mín(b/2; 20 cm) vale @10 en
        vez de Ash. C40x40 con 3 ramas (a 16 cm) y f'c 28: Ash pide 8.88."""
        r = self._r(fc=28.0)
        self.assertAlmostEqual(r["s_ash_cm"], 8.88, places=2)
        self.assertEqual(r["s_conf_cm"], 10.0)
        self.assertTrue(r["cumple_confinamiento"])

    def test_la_alternativa_no_aplica_sobre_35_mpa(self):
        """f'c 42: vuelve Ash, 2.13/(0.01125·32) = 5.92 → @5."""
        self.assertEqual(self._r(fc=42.0)["s_conf_cm"], 5.0)

    def test_la_alternativa_no_aplica_con_ramas_separadas(self):
        """Dos ramas en una C40x40 quedan a 32 cm, más de 20."""
        self.assertLess(self._r(fc=28.0, n_long=4)["s_conf_cm"], 10.0)

    def test_marca_que_no_confina(self):
        """2 ramas y f'c 42: Ash pide 1.42/(0.01125·32) = 3.94 cm y el mínimo
        constructivo son 5. No se calla, como con el cortante."""
        r = self._r(fc=42.0, n_long=4)
        self.assertAlmostEqual(r["s_ash_cm"], 3.94, places=2)
        self.assertFalse(r["cumple_confinamiento"])

    def test_ramas_a_mas_de_35_cm_no_cumplen(self):
        """C.21.3.5.8. C30x100, f'c 17. Con 6 barras hay 3 por cara larga y las
        ramas quedan a 92/2 = 46 cm: no cumple aunque el Ash alcance. Con 8 son
        4 por cara, a 92/3 = 30.7 cm."""
        r = self._r(b=30.0, h=100.0, fc=17.0, n_long=6)
        self.assertGreaterEqual(r["s_ash_cm"], r["s_conf_cm"])
        self.assertAlmostEqual(r["sep_ramas_cm"], 46.0)
        self.assertFalse(r["cumple_confinamiento"])
        r = self._r(b=30.0, h=100.0, fc=17.0, n_long=8)
        self.assertAlmostEqual(r["sep_ramas_cm"], 30.7)
        self.assertTrue(r["cumple_confinamiento"])

    def test_longitud_de_confinamiento(self):
        """C.21.3.5.6 (e)–(g)."""
        self.assertEqual(self._r(b=30.0, h=30.0, L=2.4)["lo_cm"], 50)   # piso 50
        self.assertEqual(self._r(b=30.0, h=30.0, L=3.6)["lo_cm"], 60)   # L/6
        self.assertEqual(self._r(b=60.0, h=60.0, L=2.4)["lo_cm"], 60)   # manda h

    def test_fuera_de_lo_el_doble_de_la_confinada(self):
        for b, h in ((25.0, 25.0), (30.0, 60.0), (40.0, 40.0), (90.0, 90.0)):
            r = self._r(b=b, h=h)
            self.assertEqual(r["s_resto_cm"], 2 * r["s_conf_cm"], msg=f"{b}x{h}")

    def test_primer_estribo_a_media_separacion(self):
        """C.21.3.5.10."""
        self.assertAlmostEqual(self._r()["s_primer_estribo_cm"], 5.0)   # @10

    def test_mas_ramas_dan_mas_av(self):
        """C40x40, Av = 12 cm²/m: con 3 ramas s = 3·0.71/12 = 17.75 cm; con las
        2 que permiten 4 barras, 11.83."""
        self.assertAlmostEqual(self._r(Av=12e-4)["s_req_cortante_cm"], 17.75, places=2)
        self.assertAlmostEqual(self._r(Av=12e-4, n_long=4)["s_req_cortante_cm"],
                               11.83, places=2)

    def test_con_cortante_el_resto_no_pasa_de_medio_peralte(self):
        """C.11.4.5.1. C40x40, d = 34 cm: si el análisis no pide Av, el resto va
        @20 (2·10); si lo pide, no puede pasar de 17 → @15."""
        self.assertEqual(self._r()["s_resto_cm"], 20.0)
        r = self._r(Av=6e-4)
        self.assertEqual((r["s_conf_cm"], r["s_resto_cm"]), (10.0, 15.0))

    def test_cortante_alto_reduce_el_limite_a_la_mitad(self):
        """C.11.4.5.3. C40x40, f'c 21: con Av = 15 cm²/m, Vs/(bw·d) =
        0.0015·420/0.40 = 1.575 MPa > 0.33·√21 = 1.512 → d/4 = 8.5 → @7.5 en
        toda la altura, aunque por resistencia alcance con 14.2. Con 14 cm²/m
        son 1.47 MPa y sigue en d/2."""
        r = self._r(Av=15e-4)
        self.assertEqual((r["s_conf_cm"], r["s_resto_cm"]), (7.5, 7.5))
        r = self._r(Av=14e-4)
        self.assertEqual((r["s_conf_cm"], r["s_resto_cm"]), (10.0, 15.0))

    def test_cada_direccion_con_su_ancho_y_su_peralte(self):
        """C25x50, f'c 21, Av = 10 cm²/m (no se sabe en cuál dirección). Contra
        h: bw = 25, 1.68 MPa > 1.512 → 44/4 = 11. Contra b: bw = 50, 0.84 MPa →
        19/2 = 9.5. Manda 9.5, no los 19/4 = 4.75 de mezclar las dos."""
        r = self._r(Av=10e-4, b=25.0, h=50.0, fc=21.0)
        self.assertLessEqual(r["s_resto_cm"], 9.5)
        self.assertTrue(r["cumple_cortante"])

    def test_marca_que_no_llega_a_d_cuartos(self):
        """C25x25 con cortante alto: d/4 = 4.75 y el mínimo constructivo es 5."""
        self.assertFalse(self._r(Av=10e-4, b=25.0, h=25.0)["cumple_cortante"])

    def test_columna_mas_alta_lleva_mas_acero(self):
        self.assertGreater(self._r(L=4.5)["kg"], self._r(L=2.5)["kg"])

    def test_los_ganchos_salen_en_el_texto_y_en_el_peso(self):
        con, sin = self._r(fc=17.0), self._r(fc=17.0, n_long=4)
        self.assertIn("2 gancho(s) suplem. (3×3 ramas)", con["texto"])
        self.assertNotIn("gancho", sin["texto"])
        # C40x40, @10 en 50 cm y @20 en el resto: 2·50/10 + 200/20 + 2 = 22
        # juegos de estribo 1.43 m + 2 ganchos de 0.47 m, a 0.557 kg/m.
        self.assertAlmostEqual(self._r()["kg"], 22 * (1.43 + 0.94) * 0.557, places=1)

    def test_en_una_columna_corta_las_zonas_de_lo_llegan_a_media_altura(self):
        """C60x60 de 1 m: dos zonas de ℓo = 60 cm no entran y va @10 en toda la altura,
        100/10 + 2 = 12 juegos de 2.23 + 2·0.67 = 3.57 m. Sumando ℓo por extremo salían
        14. El ℓo que se informa no cambia."""
        r = self._r(b=60.0, h=60.0, L=1.0)
        self.assertEqual((r["s_conf_cm"], r["lo_cm"]), (10.0, 60))
        self.assertAlmostEqual(r["kg"], 12 * 3.57 * 0.557, places=1)

    def test_el_peso_crece_con_la_altura_tambien_por_debajo_de_2lo(self):
        """C60x60, 2ℓo = 1.2 m: hasta ahí, 20 cm más de altura son 2 juegos a @10,
        4.0 kg; después, uno a @20."""
        alturas = (0.6, 0.8, 1.0, 1.2, 1.4, 1.6)
        kg = [self._r(b=60.0, h=60.0, L=L)["kg"] for L in alturas]
        for i, esperado in enumerate((4.0, 4.0, 4.0, 2.0, 2.0)):
            self.assertAlmostEqual(kg[i + 1] - kg[i], esperado, delta=0.11,
                                   msg=alturas[i])


class TestRamasColumna(unittest.TestCase):
    """Una rama cada ≤ 30 cm de cara útil, ninguna sin barra que enlazar y nunca
    dos barras seguidas sin apoyo."""

    def test_crecen_con_la_seccion(self):
        self.assertEqual(despiece.ramas_columna(30.0, 30.0), (2, 2))
        self.assertEqual(despiece.ramas_columna(40.0, 40.0), (3, 3))
        self.assertEqual(despiece.ramas_columna(90.0, 90.0), (4, 4))

    def test_cada_direccion_por_separado(self):
        """Las paralelas a X se reparten sobre h; las paralelas a Y, sobre b."""
        self.assertEqual(despiece.ramas_columna(60.0, 30.0), (2, 3))

    def test_cada_rama_intermedia_pide_dos_barras(self):
        """C.21.3.5.8: cada extremo del gancho enlaza una barra del perímetro.
        Fuera de las 4 de esquina, hay barras para (n − 4)/2 ganchos."""
        self.assertEqual(despiece.ramas_columna(40.0, 40.0, n_long=4), (2, 2))
        self.assertEqual(sum(despiece.ramas_columna(40.0, 40.0, n_long=6)), 5)
        self.assertEqual(despiece.ramas_columna(40.0, 40.0, n_long=8), (3, 3))

    def test_en_la_columna_alargada_van_a_la_cara_larga(self):
        """C30x100 con 8 barras: 4 en cada cara larga, no 3 por cara."""
        self.assertEqual(despiece.ramas_columna(30.0, 100.0, n_long=8), (4, 2))
        self.assertEqual(despiece.ramas_columna(100.0, 30.0, n_long=8), (2, 4))
        self.assertEqual(despiece.ramas_columna(40.0, 60.0, n_long=6), (3, 2))

    def test_la_barra_alterna_queda_apoyada(self):
        """C.7.10.5.3 (Decreto 092): entre dos barras apoyadas cabe una sin apoyo,
        no dos. En una C60x60, 3×3 ramas apoyan las 4 de esquina y 2 por gancho,
        8 en total, y dejan 8 espacios: hasta 16 barras. Cada gancho más, 4 más."""
        self.assertEqual(despiece.ramas_columna(60.0, 60.0, n_long=16), (3, 3))
        self.assertEqual(despiece.ramas_columna(60.0, 60.0, n_long=18), (3, 4))
        self.assertEqual(despiece.ramas_columna(60.0, 60.0, n_long=20), (3, 4))
        self.assertEqual(despiece.ramas_columna(60.0, 60.0, n_long=22), (4, 4))

    def test_el_gancho_de_mas_va_donde_deja_mas_espacio(self):
        """C35x50 con 14 barras: 3×2 ramas alcanzan para 12. Con otra sobre la cara
        de 50 quedan a 42/3 = 14 cm; sobre la de 35, a 27/2 = 13.5. Va a la de 50."""
        self.assertEqual(despiece.ramas_columna(35.0, 50.0, n_long=12), (3, 2))
        self.assertEqual(despiece.ramas_columna(35.0, 50.0, n_long=14), (4, 2))
        self.assertEqual(despiece.ramas_columna(50.0, 35.0, n_long=14), (2, 4))
        self.assertEqual(despiece.ramas_columna(30.0, 95.0, n_long=18), (5, 2))

    def test_no_cuenta_un_lugar_donde_la_barra_no_entra(self):
        """C.7.6.3: 1.5·db o 4 cm libres. C25x65 con 12 barras. Una #7 entra en el
        medio de la cara de 25 (12.88/2 − 2.22 = 4.2 cm) y alcanzan 3×2 ramas. Una #8
        no (12.56/2 − 2.54 = 3.7): van 6 en cada cara de 65, con un gancho más."""
        self.assertEqual(despiece.ramas_columna(25.0, 65.0, 12, 2.22), (3, 2))
        self.assertEqual(despiece.ramas_columna(25.0, 65.0, 12, 2.54), (4, 2))
        self.assertEqual(despiece.ramas_columna(65.0, 25.0, 12, 2.54), (2, 4))
        # #10 en 28 cm: 14.87/2 − 3.23 = 4.2 cm, más de 4 pero menos de 1.5·3.23 = 4.8
        self.assertEqual(despiece.ramas_columna(28.0, 65.0, 12, 3.23), (4, 2))

    def test_el_gancho_de_mas_va_donde_entran_mas_barras(self):
        """C35x60 con #6: entran 4 barras en la cara de 35 y 9 en la de 60. Con 4×2
        ramas hay lugar para 16. Para 18 sirve otra en cualquiera de las dos y va a la
        de 35, que queda a 13.5 cm y no a 13. Para 20, solo en la de 60."""
        self.assertEqual(despiece.ramas_columna(35.0, 60.0, 16, 1.91), (4, 2))
        self.assertEqual(despiece.ramas_columna(35.0, 60.0, 18, 1.91), (4, 3))
        self.assertEqual(despiece.ramas_columna(35.0, 60.0, 20, 1.91), (5, 2))

    def test_si_no_entran_en_el_perimetro_cuenta_como_sin_diametro(self):
        """C45x70 con 26 #8: entran 5 y 9 por cara, 24 en total. Eso lo arregla otra
        sección, no un gancho."""
        self.assertEqual(despiece.ramas_columna(45.0, 70.0, 26, 2.54),
                         despiece.ramas_columna(45.0, 70.0, 26))

    def test_si_las_barras_entran_hay_un_reparto_que_cumple(self):
        """Una barra en cada rama, a lo sumo una suelta entre rama y rama y ninguna
        cara con más de las que entran."""
        for b, h, n, db in itertools.product(range(25, 125, 5), range(25, 125, 5),
                                             range(4, 42, 2), (1.59, 2.54)):
            entran_b, entran_h = (int((lado - 9.9 - db) / (db + 4.0)) + 1 for lado in (b, h))
            en_b = range(max(2, (n + 4) // 2 - entran_h), min(entran_b, n // 2) + 1)
            if not en_b:
                continue
            n_x, n_y = despiece.ramas_columna(float(b), float(h), n, db)
            self.assertTrue(any(n_y <= m <= 2 * n_y - 1
                                and n_x <= (n + 4) // 2 - m <= 2 * n_x - 1 for m in en_b),
                            msg=(b, h, n, db, n_x, n_y))

    def test_las_dos_reglas_a_la_vez_en_cualquier_columna(self):
        """Ningún gancho sin barra en cada extremo, y ninguna barra alterna suelta."""
        for b in range(25, 125, 5):
            for h in range(25, 125, 5):
                for n in range(4, 42, 2):
                    n_x, n_y = despiece.ramas_columna(float(b), float(h), n_long=n)
                    apoyadas = 4 + 2 * (n_x - 2) + 2 * (n_y - 2)
                    self.assertLessEqual(apoyadas, n, msg=(b, h, n))
                    self.assertLessEqual(n - apoyadas, apoyadas, msg=(b, h, n))


class TestGanchosColumna(unittest.TestCase):
    def test_procesar_columnas_pasa_el_diametro(self):
        """C25x65 al 3.7 %: 12 #8, que piden 4×2 ramas y no 3×2 (TestRamasColumna)."""
        f = despiece.procesar_columnas([{"seccion": "C25x65", "As_pmm_m2": 0.0060}])[0]
        self.assertEqual(f["propuesta"], '12Ø1" (#8)')
        self.assertIn("2 gancho(s) suplem. (4×2 ramas)", f["estribos"])


class TestCortanteNoSeCalla(unittest.TestCase):
    """El bug que encontraron estas pruebas.

    `_floor_cm` redondea HACIA ABAJO, que es conservador... salvo en su piso de
    5 cm. Con un cortante que pida menos de 5 cm, el Ø3/8" a 5 cm NO da el Av,
    y la salida era idéntica a la de un diseño que sí cumple. Silencioso, en el
    dato que se lleva a obra.

    Ahora sale marcado. El módulo NO cambia el diámetro del estribo por su
    cuenta: eso es decisión de quien diseña (subir sección, subir f'c o usar
    Ø1/2"), y la que se toma con el aviso a la vista.
    """

    # Av = 50 cm²/m pide s = 2·0.71/50·100 = 2.84 cm; el piso son 5 cm.
    AV_IMPOSIBLE = 0.0050

    def test_viga_marca_que_no_cumple(self):
        r = despiece.estribos_viga(self.AV_IMPOSIBLE, 30.0, 50.0, 1.59, 6.0)
        self.assertFalse(r["cumple_cortante"])
        self.assertLess(r["s_req_cortante_cm"], 5.0)

    def test_columna_marca_que_no_cumple(self):
        r = despiece.estribos_columna(self.AV_IMPOSIBLE, 40.0, 40.0, 1.59, 3.0)
        self.assertFalse(r["cumple_cortante"])

    def test_el_caso_normal_sigue_cumpliendo(self):
        for Av in (0.0, 0.0002, 0.0006, 0.0012, 0.0020):
            self.assertTrue(
                despiece.estribos_viga(Av, 30.0, 50.0, 1.59, 6.0)["cumple_cortante"],
                msg=f"Av={Av}")

    def test_el_espaciamiento_provisto_da_el_av_cuando_cumple(self):
        """Comprobación física: si dice que cumple, el Av a ese espaciamiento
        tiene que alcanzar de verdad."""
        for Av in (0.0002, 0.0006, 0.0012, 0.0020, 0.0028):
            r = despiece.estribos_viga(Av, 30.0, 50.0, 1.59, 6.0)
            if not r["cumple_cortante"]:
                continue
            provisto = (r["n_ramas"] * despiece.ESTRIBO_AREA
                        / (max(r["s_conf_cm"], r["s_resto_cm"]) / 100))
            self.assertGreaterEqual(provisto + 1e-6, Av * 1e4, msg=f"Av={Av}")

    def test_la_viga_que_no_cumple_sale_en_error(self):
        filas = despiece.procesar_vigas([{"seccion": "V30x50", "L": 6.0,
                                          "As_top_m2": 8e-4, "As_bot_m2": 6e-4,
                                          "Av_m2m": self.AV_IMPOSIBLE}])
        self.assertEqual(filas[0]["estado"], "error")
        self.assertFalse(filas[0]["cumple_cortante"])

    def test_la_columna_que_no_cumple_sale_en_error(self):
        filas = despiece.procesar_columnas([{"seccion": "C40x40", "L": 3.0,
                                             "As_pmm_m2": 20e-4,
                                             "Av_m2m": self.AV_IMPOSIBLE}])
        self.assertEqual(filas[0]["estado"], "error")


class TestCortanteMaximo(unittest.TestCase):
    """C.11.4.7.9: Vs ≤ 0.66·√f'c·bw·d. Por encima no alcanza ningún estribo, hace falta
    más sección. Solo se miraba la separación: una V25x40 con Vs = 328 kN (el máximo
    son 257) salía «ok» con estribos cada 5 cm."""

    # Av que da justo el máximo, por cm de ancho: 0.66·√21/420 = 0.72 cm²/m
    JUSTO = 0.66 * math.sqrt(21.0) / 420.0 / 100.0

    def test_viga(self):
        for k, cumple in ((0.99, True), (1.01, False), (1.28, False)):
            r = despiece.estribos_viga(k * self.JUSTO * 25, 25.0, 40.0, 1.91, 6.0)
            self.assertEqual(r["cumple_cortante"], cumple, msg=k)
            self.assertLessEqual(r["s_resto_cm"], r["s_req_cortante_cm"], msg=k)

    def test_en_la_columna_manda_el_lado_menor(self):
        for b, h in ((30, 30), (30, 60), (60, 30)):
            for k, cumple in ((0.99, True), (1.01, False)):
                r = despiece.estribos_columna(k * self.JUSTO * 30, b, h, 1.91, 3.0)
                self.assertEqual(r["cumple_cortante"], cumple, msg=(b, h, k))
                self.assertLessEqual(r["s_resto_cm"], r["s_req_cortante_cm"], msg=(b, h, k))

    def test_mas_concreto_sube_el_tope(self):
        Av = 1.1 * self.JUSTO * 25
        self.assertFalse(despiece.estribos_viga(Av, 25.0, 40.0, 1.91, 6.0)["cumple_cortante"])
        self.assertTrue(despiece.estribos_viga(Av, 25.0, 40.0, 1.91, 6.0,
                                               fc=28.0)["cumple_cortante"])

    def test_salen_en_error(self):
        viga = {"seccion": "V25x40", "L": 6.0, "As_top_m2": 8e-4, "As_bot_m2": 6e-4,
                "Av_m2m": 23e-4}
        columna = {"seccion": "C30x30", "L": 3.0, "As_pmm_m2": 12e-4, "Av_m2m": 23e-4}
        for f in (despiece.procesar_vigas([viga])[0], despiece.procesar_columnas([columna])[0]):
            self.assertEqual((f["cumple_cortante"], f["estado"]), (False, "error"),
                             msg=f["seccion"])


class TestProcesarColumnas(unittest.TestCase):

    def _una(self, **kw):
        base = {"seccion": "C40x40", "L": 3.0, "As_pmm_m2": 20e-4,
                "Av_m2m": 0.0006}
        base.update(kw)
        return despiece.procesar_columnas([base], nivel="DMO")[0]

    def test_cuantia_minima_del_uno_por_ciento(self):
        """C.10.9.1: aunque el análisis no pida nada, la columna lleva 1 %."""
        f = self._una(As_pmm_m2=0.0)
        self.assertGreaterEqual(f["As_prop_cm2"], 0.01 * f["Ag_cm2"])
        self.assertGreaterEqual(f["cuantia_pct"], 1.0)

    def test_pasarse_del_cuatro_por_ciento_es_error(self):
        f = self._una(seccion="C30x30", As_pmm_m2=45e-4)
        self.assertGreater(f["cuantia_pct"], 4.0)
        self.assertEqual(f["estado"], "error")

    def test_el_area_bruta_sale_de_las_dimensiones(self):
        self.assertAlmostEqual(self._una(seccion="C45x60")["Ag_cm2"], 2700.0)

    def test_columna_grande_no_se_arma_con_cuatro_barras(self):
        """C.21: cara libre > 35 cm exige barra intermedia arriostrada. El
        '4Ø1\"' en una C45 era un armado que no cumple."""
        self.assertGreaterEqual(despiece._n_barras(self._una(seccion="C45x45")["propuesta"]),
                                8)

    def test_columna_chica_si_puede_ir_con_cuatro(self):
        f = self._una(seccion="C30x30", As_pmm_m2=0.0)
        self.assertGreaterEqual(despiece._n_barras(f["propuesta"]), 4)

    def test_barras_pares_por_simetria(self):
        for sec in ("C30x30", "C40x40", "C45x60", "C60x60"):
            n = despiece._n_barras(self._una(seccion=sec)["propuesta"])
            self.assertEqual(n % 2, 0, msg=sec)

    def test_error_de_entrada_se_propaga(self):
        self.assertEqual(self._una(error="sin diseño")["estado"], "error")

    def test_no_pierde_los_campos_de_entrada(self):
        f = self._una(nombre="C-12", piso="Piso 3")
        self.assertEqual(f["nombre"], "C-12")
        self.assertEqual(f["piso"], "Piso 3")

    def test_los_estribos_cuentan_las_barras_propuestas(self):
        """20 cm² en una C40x40 de 4 m salen con 4#8: 2 ramas, @7.5 (C.21.3.5.7)."""
        f = self._una(Av_m2m=0.0, L=4.0)
        self.assertIn("(#8)", f["propuesta"])
        self.assertEqual(despiece._n_barras(f["propuesta"]), 4)
        self.assertIn("@7.5 en lo=67", f["estribos"])
        self.assertTrue(f["cumple_confinamiento"])

    def test_con_muchas_barras_se_agregan_ganchos(self):
        """C60x60 al 2.5 %: 90 cm² salen con 18#8, y 3×3 ramas solo apoyan 16
        (C.7.10.5.3). El gancho de más también pesa."""
        f = self._una(seccion="C60x60", As_pmm_m2=90e-4, Av_m2m=0.0)
        self.assertEqual(despiece._n_barras(f["propuesta"]), 18)
        self.assertIn("3 gancho(s) suplem. (3×4 ramas)", f["estribos"])
        # @10 en 60 cm y @20 en el resto: 2·60/10 + 180/20 + 2 = 23 juegos de
        # estribo 2.23 m + 3 ganchos de 0.67 m, a 0.557 kg/m.
        self.assertAlmostEqual(f["kg_estribos"], 23 * (2.23 + 3 * 0.67) * 0.557, places=1)

    def test_la_que_no_confina_sale_en_error(self):
        """Ni con más barras ni con otras: C30x30 con f'c de 42 MPa."""
        col = {"seccion": "C30x30", "L": 3.0, "As_pmm_m2": 9e-4, "Av_m2m": 0.0}
        self.assertEqual(despiece.procesar_columnas([col])[0]["estado"], "ok")
        f = despiece.procesar_columnas([col], fc=42.0)[0]
        self.assertFalse(f["cumple_confinamiento"])
        self.assertEqual(f["estado"], "error")

    def test_si_las_barras_no_entran_sale_en_error(self):
        """C.7.6.3. En una C60x90 entran 36#8: con 38 la cuantía es de 3.6 %, menos
        del 4 %, y aun así no se puede armar."""
        f = self._una(seccion="C60x90", As_pmm_m2=181e-4, Av_m2m=0.0)
        self.assertEqual(f["propuesta"], '36Ø1" (#8)')
        self.assertTrue(f["cabe"])
        self.assertEqual(f["estado"], "warn")
        f = self._una(seccion="C60x90", As_pmm_m2=188e-4, Av_m2m=0.0)
        self.assertEqual(f["propuesta"], '38Ø1" (#8)')
        self.assertLess(f["cuantia_pct"], 4.0)
        self.assertFalse(f["cabe"])
        self.assertEqual(f["estado"], "error")


class TestCabenEnColumna(unittest.TestCase):
    """C.7.6.3: entre barras de columna quedan libres 1.5·db o 4 cm, lo que sea mayor."""

    def test_cuenta_a_mano(self):
        # C30x30, #5: entre las de esquina hay 30 − 8 − 1.9 − 1.59 = 18.51 cm, y cada
        # barra con su espacio ocupa 1.59 + 4 = 5.59. Son 3 espacios: 4 por cara.
        self.assertEqual(despiece.caben_en_columna(30.0, 30.0, 1.59), 4 * 4 - 4)
        # C60x90, #8: 47.56/6.54 = 7.3 y 77.56/6.54 = 11.9. Son 8 y 12 por cara.
        self.assertEqual(despiece.caben_en_columna(60.0, 90.0, 2.54), 2 * (8 + 12) - 4)
        self.assertEqual(despiece.caben_en_columna(90.0, 60.0, 2.54), 2 * (8 + 12) - 4)

    def test_en_las_gruesas_manda_el_diametro(self):
        # C60x60, #10: 1.5·3.2 = 4.8 cm libres. 46.9/8 = 5.9: 6 por cara. Con 4 cm
        # serían 7.
        self.assertEqual(despiece.caben_en_columna(60.0, 60.0, 3.2), 4 * 6 - 4)


class TestProcesarVigas(unittest.TestCase):

    def _una(self, **kw):
        base = {"seccion": "V30x50", "L": 6.0, "As_top_m2": 8e-4,
                "As_bot_m2": 6e-4, "Av_m2m": 0.0006}
        base.update(kw)
        return despiece.procesar_vigas([base])[0]

    def test_minimo_de_flexion_c105(self):
        """As_min = máx(0.25·√f'c/fy, 1.4/fy)·b·d. Con f'c=21 y fy=414 manda
        el 1.4/fy ≈ 0.00338."""
        f = self._una()
        b, h = 30.0, 50.0
        d = h - 6.0
        esperado = max(0.25 * math.sqrt(21.0) / 414.0, 1.4 / 414.0) * b * d
        self.assertAlmostEqual(f["As_min_cm2"], round(esperado, 2), places=2)

    def test_manda_el_uno_cuatro_sobre_fy_en_fc_bajo(self):
        self.assertGreater(1.4 / 414.0, 0.25 * math.sqrt(21.0) / 414.0)

    def test_el_minimo_se_impone_cuando_el_analisis_pide_menos(self):
        f = self._una(As_top_m2=0.0, As_bot_m2=0.0)
        self.assertGreaterEqual(f["As_sup_prop"], f["As_min_cm2"])
        self.assertGreaterEqual(f["As_inf_prop"], f["As_min_cm2"])

    def test_cubre_lo_que_pide_el_analisis(self):
        f = self._una(As_top_m2=12e-4, As_bot_m2=9e-4)
        self.assertGreaterEqual(f["As_sup_prop"], f["As_sup_req"])
        self.assertGreaterEqual(f["As_inf_prop"], f["As_inf_req"])

    def test_las_barras_caben_en_el_ancho(self):
        """C.7.6.1: no se pueden meter 10 barras en una V25. Si el As lo exige,
        el módulo sube de calibre en vez de amontonar."""
        for sec in ("V25x40", "V30x50", "V40x60"):
            f = self._una(seccion=sec, As_top_m2=25e-4)
            b = despiece._dims_cm(sec)[0]
            n = despiece._n_barras(f["sup_propuesta"])
            libre = (b - 8 - 2 * 0.95 - n * 1.91) / max(n - 1, 1)
            self.assertGreater(libre, 0.0, msg=f"{sec}: {f['sup_propuesta']}")

    def test_si_el_acero_no_entra_en_una_capa_es_error(self):
        """C.7.6.1. V25x75 con 17 cm² arriba: salían 4 #8 y «ok». Piden 17.8 cm y
        entre estribos hay 15.1. Lo más que entra son 3 #8, 15.3 cm²."""
        for cara in ("As_top_m2", "As_bot_m2"):
            f = self._una(seccion="V25x75", **{cara: 17e-4})
            self.assertEqual((f["cabe"], f["estado"]), (False, "error"), msg=cara)
        f = self._una(seccion="V25x75", As_top_m2=15e-4)
        self.assertEqual((f["sup_propuesta"], f["cabe"], f["estado"]),
                         ('3Ø1" (#8)', True, "ok"))

    def test_error_de_entrada_se_propaga(self):
        self.assertEqual(self._una(error="sin diseño")["estado"], "error")

    def test_en_cualquier_ancho_las_barras_entran_o_lo_dice(self):
        """El ancho que ocupan, con el diámetro de cada una, contra el que hay entre
        estribos. Medio milímetro de tolerancia: 4 #6 en una V25 piden 15.14 cm y
        hay 15.10."""
        def entra(b, texto):
            n = despiece._n_barras(texto)
            db = despiece.DB_CM[texto[len(str(n)):].split(" ")[0]]
            return n * db + (n - 1) * max(db, 2.5) <= b - 9.9 + 0.05
        for b in range(20, 101, 5):
            for sup in (4e-4, 10e-4, 13e-4, 16e-4, 19e-4, 25e-4, 40e-4, 70e-4):
                f = self._una(seccion=f"V{b}x60", As_top_m2=sup, As_bot_m2=sup / 2)
                caras = f["sup_propuesta"], f["inf_propuesta"]
                self.assertEqual(f["cabe"], all(entra(b, c) for c in caras),
                                 msg=(b, *caras))

    def test_confina_con_la_barra_mas_delgada_y_el_nivel(self):
        """El db de C.21.5.3.2(b) y C.21.3.4.6(b) es el de la barra más pequeña
        de las dos caras, no el de la superior. V25x70: arriba 3#8, abajo 4#5.
          DES: mín(16; 6·1.59 = 9.54; 15) → @7.5
          DMO: mín(16; 8·1.59 = 12.72; 22.8; 30) → @12.5
        Con la #8 de arriba las dos daban @15."""
        viga = {"seccion": "V25x70", "L": 6.0, "As_top_m2": 15e-4,
                "As_bot_m2": 7.9e-4, "Av_m2m": 0.0}
        sin_nivel = despiece.procesar_vigas([viga])[0]
        self.assertIn("(#8)", sin_nivel["sup_propuesta"])
        self.assertIn("(#5)", sin_nivel["inf_propuesta"])
        self.assertIn("@7.5 en 2h", sin_nivel["estribos"])
        for nivel, esperado in (("DES", "@7.5 en 2h"), ("DMO", "@12.5 en 2h")):
            f = despiece.procesar_vigas([viga], nivel=nivel)[0]
            self.assertIn(esperado, f["estribos"], msg=nivel)

    def test_el_cortante_alto_usa_los_materiales_del_proyecto(self):
        """C.11.4.5.3 en V30x40. Con 12 cm²/m y fy 414 son 1.66 MPa: pasa de
        0.33·√21 = 1.51 (→ d/4, @7.5) y no de 0.33·√28 = 1.75 (→ @10). Con acero
        de 280 son 1.12. El fyt no cuenta más de 420 (C.11.4.2): 10.5 cm²/m con
        fy 500 son 1.47, no 1.75."""
        def resto(Av, **kw):
            viga = {"seccion": "V30x40", "L": 6.0, "As_top_m2": 8e-4,
                    "As_bot_m2": 6e-4, "Av_m2m": Av}
            texto = despiece.procesar_vigas([viga], **kw)[0]["estribos"]
            return texto.split("resto ")[1].split(" + ")[0].split(",")[0]
        self.assertEqual(resto(12e-4), "@7.5 cm")
        self.assertEqual(resto(12e-4, fc=28.0), "@10 cm")
        self.assertEqual(resto(12e-4, fy=280.0), "@10 cm")
        self.assertEqual(resto(10.5e-4, fy=500.0), "@12.5 cm")

    def test_en_des_la_luz_libre_no_baja_de_4d(self):
        """C.21.5.1.2: una V30x65 de 1.05 m no llega a 4·59 = 2.36 m y salía «ok».
        En DMO no hay ese límite."""
        def una(L, nivel):
            viga = {"seccion": "V30x65", "L": L, "As_top_m2": 8e-4,
                    "As_bot_m2": 6e-4, "Av_m2m": 0.0}
            f = despiece.procesar_vigas([viga], nivel=nivel)[0]
            return f["cumple_luz"], f["cumple_cortante"], f["estado"]
        # con 1.05 m tampoco alcanza para el cortante de sus propias barras (C.21.5.4.1)
        self.assertEqual(una(1.05, "DES"), (False, False, "error"))
        self.assertEqual(una(2.35, "DES"), (False, True, "error"))
        self.assertEqual(una(2.36, "DES"), (True, True, "ok"))
        self.assertEqual(una(1.05, "DMO"), (True, True, "ok"))

    def test_el_ancho_minimo_depende_del_nivel(self):
        """DES, C.21.5.1.3 (Decreto 340 de 2012): el mayor entre 0.3·h y 25 cm. DMO,
        C.21.3.4.1: 20 cm. Una V20x40 en DES y una V15x40 en DMO salían «ok»."""
        for seccion, nivel, cumple in (("V20x40", "DES", False), ("V25x40", "DES", True),
                                       ("V26x90", "DES", False), ("V27x90", "DES", True),
                                       ("V15x40", "DMO", False), ("V20x40", "DMO", True),
                                       ("V20x90", "DMO", True)):
            viga = {"seccion": seccion, "L": 6.0, "As_top_m2": 4e-4, "As_bot_m2": 4e-4}
            f = despiece.procesar_vigas([viga], nivel=nivel)[0]
            caso = (seccion, nivel)
            self.assertEqual((f["cumple_ancho"], f["estado"]),
                             (cumple, "ok" if cumple else "error"), msg=caso)
            self.assertTrue(f["cumple_cortante"] and f["cumple_luz"], msg=caso)

    def test_la_cuantia_no_pasa_del_dos_y_medio_por_ciento(self):
        """C.21.5.2.1 (DES) y C.21.3.4.3 (DMO): ρ ≤ 0.025 arriba y abajo. A una V25x30
        solo le entran 3 #8 para 14 cm²: 15.3 en 25×24 son 2.55 %, y salía «ok». Con 5 cm
        más de altura las mismas barras son 2.11 %. Los 12 cm² de la otra cara la dejan en
        εt = 0.0049: es la cuantía la que no cumple."""
        for nivel, cara in itertools.product(("DES", "DMO"), ("As_top_m2", "As_bot_m2")):
            for seccion, cumple in (("V25x30", False), ("V25x35", True)):
                viga = {"seccion": seccion, "L": 6.0, "As_top_m2": 12e-4, "As_bot_m2": 12e-4}
                f = despiece.procesar_vigas([{**viga, cara: 14e-4}], nivel=nivel)[0]
                caso = (seccion, nivel, cara, f["sup_propuesta"], f["inf_propuesta"])
                self.assertIn('3Ø1" (#8)', caso, msg=caso)
                self.assertEqual((f["cabe"], f["cumple_cuantia"], f["estado"]),
                                 (True, cumple, "ok" if cumple else "error"), msg=caso)

    def test_una_seccion_que_no_se_entiende_no_se_inventa(self):
        """«D50», «Muro20» o una fila sin sección se diseñaban como 30×30 y salían «ok»."""
        for nombre in ("D50", "Muro20", "PLACA", "", None):
            for procesar in (despiece.procesar_vigas, despiece.procesar_columnas):
                with self.assertRaisesRegex(ValueError, "No se entiende la sección", msg=nombre):
                    procesar([{"seccion": nombre, "L": 4.0}])
        with self.assertRaisesRegex(ValueError, "C30x50"):
            despiece.procesar_columnas([{"L": 4.0}])

    def test_la_barra_alterna_lleva_gancho(self):
        """V30x50 con 3 #6 arriba y 5 #4 abajo: con 2 ramas, abajo quedan 3 barras
        seguidas sin apoyo. Con 3 #6 en cada cara alcanza el estribo solo."""
        f = self._una()
        self.assertEqual(f["sup_propuesta"], '3Ø3/4" (#6)')
        self.assertEqual(f["inf_propuesta"], '5Ø1/2" (#4)')
        self.assertIn("+ 1 gancho(s) suplem. en 2h (3 ramas)", f["estribos"])
        self.assertNotIn("gancho", self._una(As_bot_m2=8e-4)["estribos"])

    def test_cada_rama_tiene_barra_arriba_y_abajo(self):
        """C.2.2: el gancho suplementario abraza una barra en cada extremo. V25x60:
        abajo 4 #5, que piden 3 ramas. Arriba bastaban 2 #8 para los 10 cm², pero
        la rama del medio no tenía de dónde agarrarse → 3 #7."""
        f = self._una(seccion="V25x60", As_top_m2=10e-4, As_bot_m2=7.9e-4)
        self.assertEqual(f["inf_propuesta"], '4Ø5/8" (#5)')
        self.assertEqual(f["n_ramas_conf"], 3)
        self.assertEqual(f["sup_propuesta"], '3Ø7/8" (#7)')

    def test_las_dos_reglas_a_la_vez_en_cualquier_viga(self):
        """Ninguna rama sin barra arriba y abajo, y ninguna barra alterna suelta."""
        areas = (0.0, 4e-4, 7.7e-4, 10e-4, 16e-4, 25e-4, 40e-4)
        for b in (20, 25, 30, 35, 40, 50, 60, 80, 100):
            caben = int((b - 9.9 + 2.5) / 4.4)          # barras en una capa
            for h, sup, inf in itertools.product((30, 50, 70), areas, areas):
                f = self._una(seccion=f"V{b}x{h}", As_top_m2=sup, As_bot_m2=inf)
                n_sup = despiece._n_barras(f["sup_propuesta"])
                n_inf = despiece._n_barras(f["inf_propuesta"])
                caso = (f["seccion"], sup, inf, f["estribos"])
                ramas = f["n_ramas_conf"]
                self.assertLessEqual(ramas, min(n_sup, n_inf), msg=caso)
                self.assertLessEqual(min(caben, max(n_sup, n_inf)), 2 * ramas - 1,
                                     msg=caso)
                if f["cabe"]:                     # en una capa cuentan todas
                    self.assertLessEqual(max(n_sup, n_inf), 2 * ramas - 1, msg=caso)
                self.assertGreaterEqual(f["As_sup_prop"], round(sup * 1e4, 2), msg=caso)
                self.assertGreaterEqual(f["As_inf_prop"], round(inf * 1e4, 2), msg=caso)


class TestRenombrarPorDims(unittest.TestCase):
    """Bug real 2026-07-12: el iterador redimensiona sin renombrar, así que el
    NOMBRE de la prop miente y la cuantía sale con dimensiones falsas."""

    def test_renombra_por_lo_que_mide_el_modelo(self):
        datos = {"props_dims": {"C120x120": [45.0, 45.0]},
                 "columnas": [{"seccion": "C120x120"}], "vigas": []}
        despiece.renombrar_por_dims(datos)
        self.assertEqual(datos["columnas"][0]["seccion"], "C45x45")

    def test_la_cuantia_cambia_de_verdad(self):
        """Lo que hacía grave el bug: el MISMO acero, dividido por un área
        bruta 7 veces mayor, daba ρ = 1.06 % y estado «ok» cuando la columna
        real iba al 7.56 % — casi el doble del máximo de C.10.9.1.

        Hace falta que mande la DEMANDA, no el mínimo: el 1 % de C.10.9.1
        escala con Ag, así que si gobierna el mínimo la mentira se disimula
        sola. Por eso As_req = 150 cm², por encima del 1 % de la sección
        inventada."""
        col = {"seccion": "C120x120", "L": 4.0, "As_pmm_m2": 150e-4,
               "Av_m2m": 0.0006}
        mintiendo = despiece.procesar_columnas([dict(col)])[0]
        datos = despiece.renombrar_por_dims(
            {"props_dims": {"C120x120": [45.0, 45.0]},
             "columnas": [dict(col)], "vigas": []})
        real = despiece.procesar_columnas(datos["columnas"])[0]
        self.assertAlmostEqual(real["As_prop_cm2"], mintiendo["As_prop_cm2"],
                               places=2)      # mismo acero, distinta lectura
        self.assertGreater(real["cuantia_pct"], mintiendo["cuantia_pct"] * 3)
        self.assertEqual(mintiendo["estado"], "ok")
        self.assertEqual(real["estado"], "error")

    def test_conserva_el_prefijo(self):
        datos = {"props_dims": {"VIGA30x60": [25.0, 45.0]},
                 "columnas": [], "vigas": [{"seccion": "VIGA30x60"}]}
        despiece.renombrar_por_dims(datos)
        self.assertEqual(datos["vigas"][0]["seccion"], "VIGA25x45")

    def test_sin_props_dims_no_toca_nada(self):
        """Script viejo: mejor dejar el nombre que inventar dimensiones."""
        datos = {"columnas": [{"seccion": "C30x30"}], "vigas": []}
        despiece.renombrar_por_dims(datos)
        self.assertEqual(datos["columnas"][0]["seccion"], "C30x30")

    def test_dims_basura_se_ignoran(self):
        datos = {"props_dims": {"C30x30": None, "C40x40": ["a", "b"],
                                "C50x50": [45.0]},
                 "columnas": [{"seccion": "C30x30"}], "vigas": []}
        despiece.renombrar_por_dims(datos)
        self.assertEqual(datos["columnas"][0]["seccion"], "C30x30")

    def test_decimales_sobreviven(self):
        """El caso del parser: 27.5 no se puede volver 5."""
        datos = {"props_dims": {"C30x30": [27.5, 30.0]},
                 "columnas": [{"seccion": "C30x30"}], "vigas": []}
        despiece.renombrar_por_dims(datos)
        self.assertEqual(datos["columnas"][0]["seccion"], "C27.5x30")


class TestResumenAcero(unittest.TestCase):

    def _portico(self):
        cols = despiece.procesar_columnas(
            [{"seccion": "C40x40", "L": 3.0, "As_pmm_m2": 20e-4,
              "Av_m2m": 0.0006} for _ in range(4)])
        vigas = despiece.procesar_vigas(
            [{"seccion": "V30x50", "L": 6.0, "As_top_m2": 8e-4,
              "As_bot_m2": 6e-4, "Av_m2m": 0.0006} for _ in range(4)])
        return despiece.resumen_acero(cols, vigas)

    def test_el_total_con_traslapos_es_la_suma(self):
        r = self._portico()
        self.assertAlmostEqual(r["total_con_traslapos"],
                               round(r["total_kg"] + r["kg_traslapos"], 1),
                               places=6)

    def test_los_traslapos_no_son_despreciables_ni_dominantes(self):
        """Empalmes clase B: entre 5 % y 25 % del neto. Fuera de ese rango es
        que se contó mal, no que el pórtico sea raro."""
        r = self._portico()
        self.assertGreater(r["kg_traslapos"] / r["total_kg"], 0.05)
        self.assertLess(r["kg_traslapos"] / r["total_kg"], 0.25)

    def test_el_desglose_suma_el_total(self):
        r = self._portico()
        self.assertAlmostEqual(sum(r["por_diametro"].values()), r["total_kg"],
                               delta=0.5)

    def test_los_estribos_entran_en_el_total(self):
        r = self._portico()
        self.assertTrue(any("estribos" in k for k in r["por_diametro"]))

    def test_los_bastones_no_corren_toda_la_luz(self):
        """Arriba van 2 perchas corridas + bastones de ~L/3 sobre cada apoyo.
        Correr TODO el As_sup a la luz completa sobrecontaba ~2 % contra el
        modelo BIM."""
        muchas = despiece.procesar_vigas(
            [{"seccion": "V40x60", "L": 6.0, "As_top_m2": 20e-4,
              "As_bot_m2": 6e-4, "Av_m2m": 0.0006}])
        n_sup = despiece._n_barras(muchas[0]["sup_propuesta"])
        self.assertGreater(n_sup, 2, msg="el caso necesita más de 2 perchas")
        real = despiece.resumen_acero([], muchas)
        # Todo corrido: mismas barras, misma luz, sin recorte de bastones.
        klm = despiece.kg_m_barra(
            int(muchas[0]["sup_propuesta"].split("#")[1][0]))
        corrido_de_mas = (n_sup - 2) * klm * (6.0 - 2.0 * 6.0 / 3.0)
        self.assertGreater(corrido_de_mas, 0.0)
        self.assertLess(real["total_kg"],
                        real["total_kg"] + corrido_de_mas)

    def test_portico_vacio_da_cero(self):
        r = despiece.resumen_acero([], [])
        self.assertEqual(r["total_kg"], 0.0)
        self.assertEqual(r["kg_traslapos"], 0.0)

    def test_mas_elementos_mas_acero(self):
        una = despiece.procesar_columnas(
            [{"seccion": "C40x40", "L": 3.0, "As_pmm_m2": 20e-4,
              "Av_m2m": 0.0006}])
        self.assertGreater(self._portico()["total_kg"],
                           despiece.resumen_acero(una, [])["total_kg"])

    def test_el_orden_de_magnitud_es_de_obra(self):
        """Un pórtico de 4 columnas C40 de 3 m y 4 vigas V30x50 de 6 m pesa
        decenas de kg por elemento, no cientos ni gramos. Atrapa un error de
        unidades de 100× o 1000×."""
        r = self._portico()
        self.assertGreater(r["total_kg"], 200.0)
        self.assertLess(r["total_kg"], 3000.0)


class TestDondeVanLosTraslapos(unittest.TestCase):
    """C.21.6.3 (DES) y C.21.3.5.3 (DMO): en columnas, solo en la mitad central; en DES, con
    los estribos de C.21.6.4.3. En vigas DES, fuera de 2h y cada d/4 o 10 cm (C.21.5.2.3).
    No se decía, y la mitad de las columnas de vivienda llevaba barras que no se pueden
    traslapar ahí."""

    def test_columna_prefiere_barras_que_se_puedan_traslapar(self):
        """C60x60 al 1 %: 10 #7 dejan menos acero de sobra, pero su traslapo mide
        1.3·420/(1.7·√21)·0.0222 = 1.556 m y la mitad de 2.80 son 1.40. Van 14 #6: 1.081 m."""
        columna = {"seccion": "C60x60", "L": 2.8, "As_pmm_m2": 0.0}
        r = despiece.procesar_columnas([columna])[0]
        self.assertEqual((r["propuesta"], r["traslapo_m"]), ('14Ø3/4" (#6)', 1.081))
        self.assertTrue(r["cabe_traslapo"])
        # y con f'c 28 (1.347 m), en 2.80 también
        r = despiece.procesar_columnas([columna], fc=28.0, nivel="DMO")[0]
        self.assertEqual((r["propuesta"], r["traslapo_m"]), ('10Ø7/8" (#7)', 1.347))
        # C40x40 al 2 %: 12 #6 van a 9.4 cm, más juntas que las 10 de costumbre
        r = despiece.procesar_columnas([{"seccion": "C40x40", "L": 2.8, "As_pmm_m2": 32e-4}])[0]
        self.assertEqual((r["propuesta"], r["cabe_traslapo"]), ('12Ø3/4" (#6)', True))
        # con 3.20 m de alto ya entran las #7
        r = despiece.procesar_columnas([{**columna, "L": 3.2}])[0]
        self.assertEqual((r["propuesta"], r["traslapo_m"]), ('10Ø7/8" (#7)', 1.556))

    def test_si_ninguna_alcanza_lo_avisa(self):
        """C40x40 al 2.3 %: harían falta 14 #6 y, con el traslapo al lado, entran 12 (4 por
        cara: 28.2/(2·1.91 + 4) = 3.6 espacios). Van #7, que no hay dónde traslapar. No es que
        la columna falle: pide empalme mecánico."""
        columna = {"seccion": "C40x40", "L": 2.8, "As_pmm_m2": 36.8e-4}
        self.assertEqual(despiece.caben_en_columna(40.0, 40.0, 1.91, con_traslapo=True), 12)
        r = despiece.procesar_columnas([columna], nivel="DMO")[0]
        self.assertEqual((r["propuesta"], r["cabe_traslapo"], r["estado"]),
                         ('10Ø7/8" (#7)', False, "warn"))
        r = despiece.procesar_columnas([{**columna, "L": 3.2}], nivel="DMO")[0]
        self.assertEqual((r["cabe_traslapo"], r["estado"]), (True, "ok"))
        # un error no se vuelve aviso
        r = despiece.procesar_columnas([{**columna, "As_pmm_m2": 70e-4}], nivel="DMO")[0]
        self.assertEqual((r["cabe_traslapo"], r["estado"]), (False, "error"))

    def test_el_peso_de_la_columna_cuenta_su_traslapo(self):
        """C40x60 de 3.6 m con #7: 40/4 = 10 en el traslapo y 6·2.22 = 13.3 → 12.5 en el resto."""
        r = despiece.procesar_columnas([{"seccion": "C40x60", "L": 3.6, "As_pmm_m2": 38e-4}])[0]
        self.assertIn("resto @12.5 cm, @10 en el traslapo", r["estribos"])
        n = despiece._n_barras(r["propuesta"])
        sin, con = (despiece.estribos_columna(0.0, 40.0, 60.0, 2.22, 3.6, n_long=n, traslapo_m=t)["kg"]
                    for t in (0.0, r["traslapo_m"]))
        self.assertEqual(r["kg_estribos"], con)
        self.assertGreater(con, sin)

    def test_estribos_en_el_traslapo_de_columna(self):
        """C30x30 con #8, DES: 30/4 = 7.5 cm en el traslapo y 15 en el resto. Con 3 m de alto y
        ℓo = 50 cm van 2·0.5/0.05 + 2/0.15 + 2 = 35.33 estribos; 1.20 m de traslapo suman
        1.20·(1/0.075 − 1/0.15) = 8."""
        sin, con = (despiece.estribos_columna(0.0, 30.0, 30.0, 2.54, 3.0, traslapo_m=t)
                    for t in (0.0, 1.2))
        self.assertEqual((con["s_conf_cm"], con["s_resto_cm"], con["s_traslapo_cm"]), (5.0, 15.0, 7.5))
        self.assertIn("resto @15 cm, @7.5 en el traslapo", con["texto"])
        self.assertAlmostEqual(con["kg"] / sin["kg"], (35.3333 + 8) / 35.3333, places=2)
        # el traslapo no se cuenta más allá de los 2 m que hay entre las dos zonas de ℓo
        largo = despiece.estribos_columna(0.0, 30.0, 30.0, 2.54, 3.0, traslapo_m=9.0)
        self.assertAlmostEqual(largo["kg"] / sin["kg"], (35.3333 + 2 / 0.15) / 35.3333, places=2)

    def test_en_dmo_el_traslapo_no_pide_mas_estribos(self):
        sin, con = (despiece.estribos_columna(0.0, 30.0, 30.0, 2.54, 3.0, nivel="DMO", traslapo_m=t)
                    for t in (0.0, 1.2))
        self.assertEqual(sin, con)
        self.assertEqual(con["s_traslapo_cm"], con["s_resto_cm"])
        self.assertNotIn("traslapo", con["texto"])

    def test_el_cortante_tambien_manda_en_el_traslapo(self):
        for Av in (0.0, 0.002, 0.003):
            r = despiece.estribos_columna(Av, 30.0, 60.0, 2.54, 3.0)
            self.assertLessEqual(r["s_traslapo_cm"], r["s_resto_cm"])
            r = despiece.estribos_viga(Av, 30.0, 60.0, 2.54, 6.0)
            self.assertLessEqual(r["s_traslapo_cm"], r["s_resto_cm"])

    def test_estribos_en_el_traslapo_de_viga(self):
        """V30x50: d/4 = 11 y 10 cm: manda 10. V30x36: d/4 = 7.5."""
        for h, s in ((50.0, 10.0), (36.0, 7.5)):
            r = despiece.estribos_viga(0.0, 30.0, h, 1.91, 6.0)
            self.assertEqual(r["s_traslapo_cm"], s)
            self.assertIn(f"@{s:g} en los traslapos", r["texto"])
        r = despiece.estribos_viga(0.0, 30.0, 50.0, 1.91, 6.0, nivel="DMO")
        self.assertEqual(r["s_traslapo_cm"], r["s_resto_cm"])
        self.assertNotIn("traslapo", r["texto"])

    def test_viga_procesada(self):
        """V30x50 de 6 m con 2 #6 abajo y 3 #6 arriba, a f'c 21 y fy 420: 1.081 m abajo y
        1.3 veces arriba, con 4 m libres fuera de 2h."""
        viga = {"seccion": "V30x50", "L": 6.0, "As_top_m2": 8.4e-4, "As_bot_m2": 5.6e-4, "Av_m2m": 0.0}
        r = despiece.procesar_vigas([viga], fy=420.0)[0]
        self.assertEqual((r["sup_propuesta"], r["inf_propuesta"]), ('3Ø3/4" (#6)', '2Ø3/4" (#6)'))
        self.assertEqual((r["traslapo_sup_m"], r["traslapo_inf_m"], r["cabe_traslapo"]),
                         (1.405, 1.081, True))
        e = despiece.estribos_viga(0.0, 30.0, 50.0, 1.91, 6.0, fyt=420.0, n_cara=3)
        s, resto = e["s_conf_cm"] / 100, e["s_resto_cm"] / 100
        n = 2 / s + 4 / resto + 2
        self.assertAlmostEqual(r["kg_estribos"] / e["kg"],
                               (n + 2.486 * (1 / 0.10 - 1 / resto)) / n, places=2)
        # de 3.20 m quedan 1.20 fuera de 2h: entra el de abajo y el de arriba no. Las barras
        # tienen que pasar corridas, y la viga sigue siendo buena
        r = despiece.procesar_vigas([{**viga, "L": 3.2}], fy=420.0)[0]
        self.assertEqual((r["cabe_traslapo"], r["estado"]), (False, "ok"))
        # en DMO alcanza con no hacerlo dentro del nudo (C.21.3.4.5)
        r = despiece.procesar_vigas([{**viga, "L": 3.0}], fy=420.0, nivel="DMO")[0]
        self.assertTrue(r["cabe_traslapo"])

    def test_otros_casos(self):
        """C.12.2.2, segunda fila: barras apretadas o sin estribos, 1.4 y 1.1 en vez de 2.1 y 1.7."""
        for n, veces in ((4, 2.1 / 1.4), (6, 2.1 / 1.4), (7, 1.7 / 1.1), (8, 1.7 / 1.1)):
            self.assertAlmostEqual(despiece.traslapo_clase_b(n, otros_casos=True)
                                   / despiece.traslapo_clase_b(n), veces, places=2)


class TestTraslaposPorCara(unittest.TestCase):
    """Los traslapos de `resumen_acero` pesan cada cara con su propio ψt y con el f'c y el fy
    del proyecto. C.12.2.4(a): ψt = 1.3 con más de 300 mm de concreto fresco debajo (refuerzo
    horizontal, o sea la cara de arriba de una viga; el Decreto 092 no tocó el literal (a)).
    C.12.15.1: empalme clase B = 1.3·ℓd, mínimo 300 mm."""

    def _viga(self, sup, inf, L=6.0):
        return [{"L": L, "sup_propuesta": sup, "inf_propuesta": inf}]

    def test_la_cara_de_arriba_lleva_psi_t(self):
        """2Ø1" arriba y nada abajo: el traslapo es el de ψt = 1.3."""
        r = despiece.resumen_acero([], self._viga('2Ø1" (#8)', "—"), fc=21.0, fy=414.0)
        esperado = despiece.kg_m_barra(8) * 2 * despiece.traslapo_clase_b(8, 21.0, 414.0, superior=True)
        self.assertAlmostEqual(r["kg_traslapos"], round(esperado, 1), places=6)

    def test_la_de_arriba_pesa_30_por_ciento_mas_que_la_de_abajo(self):
        arriba = despiece.resumen_acero([], self._viga('2Ø1" (#8)', "—"))["kg_traslapos"]
        abajo = despiece.resumen_acero([], self._viga("—", '2Ø1" (#8)'))["kg_traslapos"]
        # La razón de los traslapos sin redondear (ψt 1.3 contra 1.0), no la de los kg redondeados.
        self.assertAlmostEqual(arriba / abajo, despiece.traslapo_clase_b(8, superior=True)
                               / despiece.traslapo_clase_b(8), delta=0.01)

    def test_usa_el_fc_y_el_fy_del_proyecto(self):
        """4Ø3/4 de columna con f'c 28 y fy 420: el traslapo sale con esos materiales."""
        col = [{"propuesta": '4Ø3/4" (#6)', "L": 3.0}]
        r = despiece.resumen_acero(col, [], fc=28.0, fy=420.0)
        esperado = despiece.kg_m_barra(6) * 4 * despiece.traslapo_clase_b(6, 28.0, 420.0)
        self.assertAlmostEqual(r["kg_traslapos"], round(esperado, 1), places=6)

    def test_sin_materiales_queda_21_y_414(self):
        """Sin f'c y fy, lo mismo que antes: 21 MPa y 414 MPa."""
        col = [{"propuesta": '4Ø3/4" (#6)', "L": 3.0}]
        self.assertEqual(despiece.resumen_acero(col, [])["kg_traslapos"],
                         despiece.resumen_acero(col, [], fc=21.0, fy=414.0)["kg_traslapos"])

    def test_los_bastones_no_llevan_traslapo(self):
        """4Ø1" arriba: solo las 2 perchas corridas empalman; los bastones van cortados."""
        r = despiece.resumen_acero([], self._viga('4Ø1" (#8)', "—"), fc=21.0, fy=414.0)
        esperado = despiece.kg_m_barra(8) * 2 * despiece.traslapo_clase_b(8, 21.0, 414.0, superior=True)
        self.assertAlmostEqual(r["kg_traslapos"], round(esperado, 1), places=6)

    def test_en_toda_la_luz_queda_el_minimo_arriba(self):
        """C.21.5.2.1 y C.21.3.4.3: en cualquier sección, la ecuación C.10-3. V30x65: 1.4/414·30·59 = 5.99 cm². Con 5 #4 (6.45)
        corren las cinco, y antes el cuadro contaba dos; con 4 #6 (11.36), tres. V40x40 con 5 #8 (25.5) y 4.6 de mínimo, dos."""
        def viga(seccion, As_cm2):
            return despiece.procesar_vigas([{"seccion": seccion, "L": 6.0, "As_top_m2": As_cm2 * 1e-4,
                                             "As_bot_m2": 0.5e-4 * As_cm2, "Av_m2m": 0.0}], nivel="DMO")[0]
        for seccion, As, texto, corren in (("V30x65", 3.0, '5Ø1/2" (#4)', 5), ("V30x65", 11.0, '4Ø3/4" (#6)', 3),
                                           ("V40x40", 25.0, '5Ø1" (#8)', 2)):
            v = viga(seccion, As)
            self.assertEqual((v["sup_propuesta"], v["n_corridas"]), (texto, corren))
            b, h = despiece._dims_cm(seccion)
            self.assertGreaterEqual(corren * v["As_sup_prop"] / int(texto[0]) * 1.002, 1.4 / 414 * b * (h - 6))
            n, k = int(texto[0]), despiece.kg_m_barra(int(texto[-2]))
            r = despiece.resumen_acero([], [{**v, "inf_propuesta": "—", "kg_estribos": 0.0}])
            self.assertAlmostEqual(r["total_kg"], k * (corren * 6.0 + (n - corren) * 4.0), delta=0.06)

    def test_dos_corridas_arriba_son_la_norma(self):
        """C.21.5.2.1 y C.21.3.4.3: al menos dos barras continuas arriba y abajo. Con 2 barras
        arriba no hay bastones; con 4, dos corridas de toda la luz y dos bastones de 2L/3."""
        L = 6.0
        k8 = despiece.kg_m_barra(8)
        dos = despiece.resumen_acero([], self._viga('2Ø1" (#8)', "—", L))["total_kg"]
        cuatro = despiece.resumen_acero([], self._viga('4Ø1" (#8)', "—", L))["total_kg"]
        self.assertAlmostEqual(dos, round(k8 * 2 * L, 1), places=6)
        self.assertAlmostEqual(cuatro, round(k8 * (2 * L + 2 * 2 * L / 3), 1), places=6)


class TestTraslapos(unittest.TestCase):
    """Empalme por traslapo CLASE B — NSR-10 C.12.15.1.

    Acá había una tabla FIJA `{#3:0.35 … #8:1.35}`. Eso es ~36·db: el ℓd
    SIMPLE, y encima evaluado a un f'c mayor que el del proyecto. Le faltaba el
    factor **1.3** de la clase B, así que los traslapos salían entre 23 % y 37 %
    cortos:

        #3  0.35 vs 0.531 (−34 %)   #6  0.75 vs 1.065 (−30 %)
        #4  0.45 vs 0.710 (−37 %)   #7  1.05 vs 1.534 (−32 %)
        #5  0.60 vs 0.889 (−33 %)   #8  1.35 vs 1.755 (−23 %)

    No era solo cantidad de acero: la longitud de traslapo entra en la longitud
    de CORTE del cuadro de hierros, así que las barras se cortan cortas en obra.

    La aplicación privada ya lo había corregido (Ciclo 1, `LAP-B`, marcado
    crítico) y este espejo se había quedado con la tabla mala.
    """

    # ℓd = fy·ψt·ψe/(k·λ·√f'c)·db  con k = 2.1 (#6 y menores) o 1.7 (#7+)
    # Transcritos aparte del módulo, a f'c = 21 MPa y fy = 414 MPa.
    CLASE_B_21_414 = {3: 0.531, 4: 0.710, 5: 0.889, 6: 1.065,
                      7: 1.534, 8: 1.755}

    def test_coincide_con_la_formula_de_c1222(self):
        for num, esperado in self.CLASE_B_21_414.items():
            self.assertAlmostEqual(despiece.traslapo_clase_b(num), esperado,
                                   places=3, msg=f"#{num}")

    def test_la_tabla_vieja_se_quedaba_corta(self):
        """El regreso del bug se cae acá: ningún traslapo puede volver a los
        valores de la tabla fija."""
        VIEJA = {3: 0.35, 4: 0.45, 5: 0.60, 6: 0.75, 7: 1.05, 8: 1.35}
        for num, viejo in VIEJA.items():
            nuevo = despiece.traslapo_clase_b(num)
            self.assertGreater(nuevo, viejo * 1.20, msg=f"#{num}")

    def test_es_13_veces_el_ld_simple(self):
        """C.12.15.1: clase B = 1.3·ℓd. Se reconstruye el ℓd y se compara."""
        for num in (3, 4, 5, 6, 7, 8):
            db = despiece.NUM_DIAM_MM[num] / 1000.0
            k = 2.1 if num <= 6 else 1.7
            ld = 414.0 / (k * math.sqrt(21.0)) * db
            self.assertAlmostEqual(despiece.traslapo_clase_b(num),
                                   round(1.3 * ld, 3), places=3, msg=f"#{num}")

    def test_el_salto_de_k_en_la_7(self):
        """Tabla C.12.2.2: de la #7 en adelante el denominador baja de 2.1 a
        1.7, así que el traslapo por unidad de diámetro SALTA."""
        # la salida viene redondeada a 3 decimales, así que se compara con
        # tolerancia relativa en vez de igualdad exacta
        por_db = {n: despiece.traslapo_clase_b(n) / despiece.NUM_DIAM_MM[n]
                  for n in (5, 6, 7, 8)}
        self.assertLess(abs(por_db[5] / por_db[6] - 1), 0.005)
        self.assertLess(abs(por_db[7] / por_db[8] - 1), 0.005)
        self.assertGreater(por_db[7], por_db[6] * 1.15)

    def test_concreto_mas_resistente_acorta_el_traslapo(self):
        """ℓd va con 1/√f'c."""
        previo = 1e9
        for fc in (21.0, 28.0, 35.0):
            lap = despiece.traslapo_clase_b(5, fc_MPa=fc)
            self.assertLess(lap, previo, msg=f"f'c={fc}")
            previo = lap

    def test_acero_superior_paga_el_psi_t(self):
        """C.12.2.4(a): con >300 mm de concreto fresco debajo, ψt = 1.3."""
        normal = despiece.traslapo_clase_b(5)
        arriba = despiece.traslapo_clase_b(5, superior=True)
        self.assertLess(abs(arriba / normal - 1.3), 0.005)   # salida redondeada

    def test_nunca_baja_de_300_mm(self):
        """C.12.15.1 fija el piso; con f'c alto y barra fina lo tocaría."""
        self.assertGreaterEqual(despiece.traslapo_clase_b(2, fc_MPa=100.0), 0.30)

    def test_fc_por_debajo_del_minimo_se_rechaza(self):
        """C.5.1.1: f'c ≥ 17 MPa. Con 10 daba el traslapo de 17, más corto del que
        hace falta y sin decirlo."""
        with self.assertRaises(ValueError):
            despiece.traslapo_clase_b(5, fc_MPa=10.0)

    def test_mas_grueso_traslapa_mas_largo(self):
        previo = 0.0
        for num in (3, 4, 5, 6, 7, 8):
            lap = despiece.traslapo_clase_b(num)
            self.assertGreater(lap, previo, msg=f"#{num}")
            previo = lap

    def test_la_tabla_completa_usa_la_misma_formula(self):
        t = despiece.tabla_traslapos()
        for num in (3, 5, 8):
            self.assertAlmostEqual(t[f"#{num}"],
                                   despiece.traslapo_clase_b(num), places=9)

    def test_lee_el_numero_del_texto(self):
        self.assertAlmostEqual(despiece._lap_m('4Ø5/8" (#5)'),
                               despiece.traslapo_clase_b(5), places=9)
        self.assertAlmostEqual(despiece._lap_m('8Ø1" (#8)'),
                               despiece.traslapo_clase_b(8), places=9)

    def test_sin_numero_no_inventa(self):
        for txt in ("", "—", "4Ø5/8\"", None):
            self.assertEqual(despiece._lap_m(txt), 0.0)


class TestNBarras(unittest.TestCase):

    def test_lee_la_cantidad(self):
        self.assertEqual(despiece._n_barras('12Ø3/4" (#6)'), 12)
        self.assertEqual(despiece._n_barras('  4Ø1/2"'), 4)

    def test_sin_cantidad_es_cero(self):
        for txt in ("", "—", "Ø1/2\"", None):
            self.assertEqual(despiece._n_barras(txt), 0)


class TestColumnaDES(unittest.TestCase):
    """Columna DES, NSR-10 C.21.6.4 (págs. C-381 y C-382 del Título C, leídas en imagen):
      C.21.6.4.1: ℓo ≥ máx(lado mayor; ℓn/6; 450 mm)
      C.21.6.4.3: s en ℓo ≤ mín(lado menor/4; 6·db; so), con so = 100 + (350 − hx)/3 mm
                  en [100; 150] mm, hx = espaciamiento entre ramas (C.21.6.4.2: ≤ 350 mm)
      C.21.6.4.4(b), C-21-7 y C-21-8: Ash ≥ s·bc·0.3·(Ag/Ach − 1)·f'c/fyt y ≥ s·bc·0.09·f'c/fyt,
                  en cada dirección
      C.21.6.4.5: fuera de ℓo, s ≤ mín(6·db; 150 mm)
    DES es el nivel por defecto, como en las vigas."""

    def test_lo_de_c21641(self):
        """C40x40, luz de 2 m: mín. 450 mm manda sobre ℓn/6 = 33 cm → ℓo = 45 cm."""
        self.assertEqual(despiece.estribos_columna(0.0, 40.0, 40.0, 1.91, 2.0)["lo_cm"], 45)

    def test_lo_redondea_hacia_arriba(self):
        """C70x50, luz de 4.4 m: ℓn/6 = 73.3 cm. Mostrar 73 cm es quedarse corto; se
        muestra 74 cm."""
        self.assertEqual(despiece.estribos_columna(0.0, 70.0, 50.0, 1.27, 4.4)["lo_cm"], 74)

    def test_lo_sigue_al_lado_mayor(self):
        """C60x60, luz de 3 m: el lado mayor (60) manda sobre 50 y 45 → ℓo = 60."""
        self.assertEqual(despiece.estribos_columna(0.0, 60.0, 60.0, 1.59, 3.0)["lo_cm"], 60)

    def test_lo_sigue_al_lado_mayor_no_al_menor(self):
        """C60x40, luz de 2 m: el lado mayor (60) manda; con el menor serían 45."""
        self.assertEqual(despiece.estribos_columna(0.0, 60.0, 40.0, 1.59, 2.0)["lo_cm"], 60)

    def test_c_21_8_manda_en_un_nucleo_grande(self):
        """C100x100 (ramas 5×5, bc = 92): Ag/Ach − 1 = 0.185 y 0.3·0.185 = 0.056 < 0.09,
        manda C-21-8: ρ = 0.09·0.05 = 0.0045 → s = 0.71·(5/92)/0.0045 = 8.57. Con 0.06
        daría 12.86."""
        self.assertAlmostEqual(despiece.estribos_columna(0.0, 100.0, 100.0, 1.91, 3.0)["s_ash_cm"],
                               8.57, places=2)

    def test_mas_de_35_cm_entre_ramas_aun_con_ocho_barras(self):
        """C80x80 con 8 barras: 3×3 ramas, separación 72/2 = 36 cm > 35 (hx > 350 mm)."""
        r = despiece.estribos_columna(0.0, 80.0, 80.0, 1.59, 3.0, n_long=8)
        self.assertEqual(r["sep_ramas_cm"], 36.0)
        self.assertFalse(r["cumple_confinamiento"])

    def test_lado_menor_manda_un_cuarto(self):
        """C40x40, 24 #7, f'c 17: lado/4 = 10 cm, 6·db = 13.3, Ash = 12.99. Con lado/3
        daría 12.99 y @12.5."""
        self.assertEqual(despiece.estribos_columna(0.0, 40.0, 40.0, 2.22, 3.0, n_long=24,
                                                   fc=17.0)["s_conf_cm"], 10.0)

    def test_seis_db_y_no_ocho(self):
        """C40x40, 20 #4, f'c 17: 6·1.27 = 7.62 manda (8·db = 10.2 daría @10)."""
        self.assertEqual(despiece.estribos_columna(0.0, 40.0, 40.0, 1.27, 3.0, n_long=20,
                                                   fc=17.0)["s_conf_cm"], 7.5)

    def test_so_decide_con_fyt_de_700(self):
        """C50x65, #7, f'c 17, fyt 700 (solo A1035, C.21.6.4.4): hx = 28.5 cm →
        so = 100 + (350 − 285)/3 = 121.7 mm; s_conf = 12.17 y el piso de 2.5 cm da 10.
        Con so/2 daría 12.5. Con fyt 420 la fórmula no cambia el resultado."""
        self.assertEqual(despiece.estribos_columna(0.0, 50.0, 65.0, 2.22, 3.0, fc=17.0,
                                                   fyt=700.0)["s_conf_cm"], 10.0)

    def test_ash_en_cada_direccion_des(self):
        """C30x60, 3 ramas sobre h = 60 (bc = 52) y 2 sobre b = 30 (bc = 22).
        Ag/Ach = 1800/(22·52) = 1.5734 → ρ = max(0.3·0.5734; 0.09)·21/420 = 0.0086014.
        s = min(2·0.71/(0.0086014·22); 3·0.71/(0.0086014·52)) = min(7.50; 4.76) = 4.76."""
        r = despiece.estribos_columna(0.0, 30.0, 60.0, 1.59, 3.0)
        self.assertEqual((r["n_ramas_x"], r["n_ramas_y"]), (3, 2))
        self.assertAlmostEqual(r["s_ash_cm"], 4.76, places=2)

    def test_mas_de_35_cm_entre_ramas_no_cumple(self):
        """C60x60 con 4 barras de esquina: 2 ramas por cara, separación 52 cm (hx > 350 mm)."""
        r = despiece.estribos_columna(0.0, 60.0, 60.0, 1.27, 3.0, n_long=4)
        self.assertEqual(r["sep_ramas_cm"], 52.0)
        self.assertFalse(r["cumple_confinamiento"])

    def test_columna_bien_zunchada_cumple(self):
        """C60x60 con 16 barras y 3×3 ramas: sep = 26 cm → so = 130 mm; Ash pide 8.2 cm
        y lado/4 = 15, así que @7.5 en ℓo, y cumple."""
        r = despiece.estribos_columna(0.0, 60.0, 60.0, 1.59, 3.0, n_long=16)
        self.assertEqual(r["s_conf_cm"], 7.5)
        self.assertTrue(r["cumple_confinamiento"])

    def test_fuera_de_lo_seis_db_o_15_cm(self):
        """C40x40 con #6: 6·1.91 = 11.5 cm, y 15 cm. Sin cortante, a 2.5 cm de múltiplo: 10 cm.
        DMO daba el doble de la confinada (C.21.3.5.11); DES no."""
        self.assertEqual(despiece.estribos_columna(0.0, 40.0, 40.0, 1.91, 3.0)["s_resto_cm"], 10.0)

    def test_menos_de_cinco_cm_no_se_puede_construir(self):
        """C30x60: Ash pide 4.76 cm en ℓo. El piso práctico de 5 cm lo pasa: no cumple."""
        r = despiece.estribos_columna(0.0, 30.0, 60.0, 1.59, 3.0)
        self.assertEqual(r["s_conf_cm"], 5.0)
        self.assertFalse(r["cumple_confinamiento"])

    def test_procesar_columnas_des_por_defecto(self):
        """La misma C30x60 con 1 %: DES pide el estribo de media; DMO (que pide 7.14) no."""
        des = despiece.procesar_columnas([{"seccion": "C30x60", "As_pmm_m2": 0.0}])[0]
        dmo = despiece.procesar_columnas([{"seccion": "C30x60", "As_pmm_m2": 0.0}], nivel="DMO")[0]
        self.assertEqual((des["estribo"], des["estado"]), (4, "ok"))
        self.assertEqual((dmo["estribo"], dmo["estado"]), (3, "ok"))


class TestColumnasContraLaNorma(unittest.TestCase):
    """900 columnas al azar por nivel. La regla está escrita acá aparte, en mm y MPa, y mira
    solo lo que se construye: las barras y los estribos que dicen los textos."""

    REC, ESTRIBO = 40.0, {"3": (9.5, 71.0), "4": (12.7, 129.0)}
    BARRA = {4: (12.7, 129), 5: (15.9, 199), 6: (19.05, 284), 7: (22.2, 387), 8: (25.4, 510)}

    def _no_cumple(self, des, b, h, L, fc, As_req, r):
        n, (db, area) = int(r["propuesta"].split("Ø")[0]), self.BARRA[int(r["propuesta"][-2])]
        s, lo, resto = (10 * float(x) for x in re.search(
            r"@([\d.]+) en lo=(\d+) cm, resto @([\d.]+)", r["estribos"]).groups())
        en_lap = re.search(r"@([\d.]+) en el traslapo", r["estribos"])
        en_lap = 10 * float(en_lap[1]) if en_lap else resto
        de, rama = self.ESTRIBO[re.search(r"\(#(\d)\)", r["estribos"])[1]]
        menor, mayor, nucleo_b, nucleo_h = min(b, h), max(b, h), b - 2 * self.REC, h - 2 * self.REC
        ramas_h, ramas_b = r["n_ramas_x"], r["n_ramas_y"]          # las que se reparten en h y en b
        hx = max(nucleo_h / (ramas_h - 1), nucleo_b / (ramas_b - 1))
        de_mas = b * h / (nucleo_b * nucleo_h) - 1
        cuantia = max((0.3 if des else 0.2) * de_mas, 0.09 if des else 0.06) * fc / 420
        poco_ash = any(ramas * rama / s < cuantia * bc * 0.999
                       for ramas, bc in ((ramas_h, nucleo_h), (ramas_b, nucleo_b)))
        malo = {"acero": not max(As_req, 0.01 * b * h) - 1 <= n * area <= 0.04 * b * h + 1,
                "ramas": hx > 350.1}
        if des:
            so = min(150, max(100, 100 + (350 - hx) / 3))
            minimo = 0.35 if menor <= 300 else 0.25 if menor <= 500 else 0.20
            malo.update(ash=poco_ash, s=max(s, en_lap) > min(menor / 4, 6 * db, so) + 0.1,
                        resto=resto > min(6 * db, 150) + 0.1, lo=lo < max(mayor, L / 6, 450),
                        forma=menor < 300 or menor / mayor < minimo - 1e-9)
        else:
            sin_ash = fc <= 35 and s <= 100 and hx <= min(menor / 2, 200)              # C.21.3.5.9
            malo.update(ash=poco_ash and not sin_ash, resto=resto > 2 * s + 0.1,
                        s=s > min(menor / 3, 8 * db, 16 * de, 150) + 0.1,
                        lo=lo < max(mayor, L / 6, 500), forma=menor < 250)
        return [k for k, v in malo.items() if v]

    def test_lo_que_sale_ok_cumple_y_lo_que_no_tiene_por_que(self):
        for nivel in ("DES", "DMO"):
            azar, cumplen = random.Random(21), 0
            for _ in range(900):
                b, h = azar.randrange(20, 105, 5), azar.randrange(20, 125, 5)
                L, fc = azar.choice((2.2, 2.6, 3.0, 4.4)), azar.choice((21.0, 28.0, 35.0, 42.0))
                As = azar.choice((0, 0.012, 0.02, 0.03)) * b * h
                r = despiece.procesar_columnas([{"seccion": f"C{b}x{h}", "L": L, "As_pmm_m2": As / 1e4}],
                                               fc=fc, nivel=nivel)[0]
                caso = (nivel, b, h, L, fc, As, r["propuesta"], r["estribos"])
                malo = self._no_cumple(nivel == "DES", 10 * b, 10 * h, 1000 * L, fc, 100 * As, r)
                if r["estado"] != "error":
                    self.assertEqual(malo, [], msg=caso)
                    cumplen += 1
                elif r["cabe"]:
                    # lo rechazado incumple algo, o al estribo le faltan milésimas de cm para los 5
                    self.assertTrue(malo or 4.99 < r["s_ash_cm"] < 5, msg=caso)
            self.assertGreater(cumplen, 250, msg=nivel)

    def test_un_acero_que_no_cabe_no_sale_ok(self):
        """Con As infinito decía «sección insuficiente» y, al lado, «ok»."""
        r = despiece.procesar_columnas([{"seccion": "C40x40", "As_pmm_m2": math.inf}])[0]
        self.assertEqual((r["propuesta"], r["cabe"], r["estado"]), ("sección insuficiente", False, "error"))

    def test_nivel_que_no_existe(self):
        """Cualquier cosa distinta de «DES» daba las reglas de DMO, que piden menos: «DSE»,
        o None, que es lo que da `nsr10_data.nivel_disipacion` con un sistema que no conoce."""
        columna = [{"seccion": "C40x40", "As_pmm_m2": 0.0}]
        viga = [{"seccion": "V30x50", "L": 6.0, "As_top_m2": 6e-4, "As_bot_m2": 4e-4}]
        for nivel in ("DSE", None, ""):
            for llamar in (lambda: despiece.procesar_columnas(columna, nivel=nivel),
                           lambda: despiece.procesar_vigas(viga, nivel=nivel),
                           lambda: cortante_viga.disenar_cortante(8, 4, 2, 2, 0.3, 0.5, 6, nivel=nivel)):
                with self.assertRaisesRegex(ValueError, "nivel de disipación"):
                    llamar()
        self.assertEqual([cortante_viga.es_nivel_des(n) for n in ("DES", " des", "DMO", "DMI")],
                         [True, True, False, False])
        # un DMI se puede armar con las de DMO, que piden más
        for f, elementos in ((despiece.procesar_columnas, columna), (despiece.procesar_vigas, viga)):
            self.assertEqual(f(elementos, nivel="DMI"), f(elementos, nivel=" dmo "))
            self.assertNotEqual(f(elementos, nivel="DMI"), f(elementos, nivel="des"))


class TestMomentoQueNoCabe(unittest.TestCase):
    """`flexion.as_flexion` devuelve infinito cuando el momento no cabe en la sección.
    Antes, `barras_viga` no terminaba con infinito: su bucle subía las áreas al máximo de los
    mínimos y max(∞; x) sigue siendo ∞. Ahora la cara sale con `cabe` en False."""

    def _correr_con_limite(self, fn, segundos=3):
        """Corre `fn` en un hilo: si no termina en `segundos`, la prueba falla y no se cuelga."""
        salida = {}
        hilo = threading.Thread(target=lambda: salida.update(v=fn()), daemon=True)
        hilo.start()
        hilo.join(segundos)
        self.assertFalse(hilo.is_alive(), "procesar_vigas no termina con As infinito")
        return salida["v"]

    def test_as_infinito_arriba_sale_en_error(self):
        f = self._correr_con_limite(lambda: despiece.procesar_vigas(
            [{"seccion": "V30x50", "L": 6.0, "As_top_m2": math.inf, "As_bot_m2": 6e-4,
              "Av_m2m": 0.0006}])[0])
        self.assertFalse(f["cabe"])
        self.assertEqual(f["estado"], "error")
        self.assertIn("insuficiente", f["sup_propuesta"])

    def test_as_infinito_abajo_sale_en_error(self):
        f = self._correr_con_limite(lambda: despiece.procesar_vigas(
            [{"seccion": "V30x50", "L": 6.0, "As_top_m2": 8e-4, "As_bot_m2": math.inf,
              "Av_m2m": 0.0006}])[0])
        self.assertFalse(f["cabe"])
        self.assertEqual(f["estado"], "error")

    def test_las_dos_caras_infinitas(self):
        f = self._correr_con_limite(lambda: despiece.procesar_vigas(
            [{"seccion": "V30x50", "L": 6.0, "As_top_m2": math.inf, "As_bot_m2": math.inf,
              "Av_m2m": 0.0006}])[0])
        self.assertEqual(f["estado"], "error")

    def test_barras_viga_con_infinito(self):
        sup, inf = self._correr_con_limite(lambda: despiece.barras_viga(math.inf, 6.0, 30.0, 12))
        self.assertFalse(sup["cabe"])
        self.assertEqual(sup["n"], 0)
        self.assertTrue(inf["cabe"])


class TestVigasContraLaNorma(unittest.TestCase):
    """900 vigas al azar por nivel, de 20 a 70 cm de alto. Como en las columnas, la regla está
    aparte, en mm y MPa, y mira las barras y los estribos que dicen los textos."""

    AE, DE = 71.0, 9.5
    BARRA = TestColumnasContraLaNorma.BARRA

    def _no_cumple(self, des, b, h, L, fc, As_req, Av, r):
        (As, db_s), (Ai, db_i) = ((int(t.split("Ø")[0]) * self.BARRA[int(t[-2])][1],
                                   self.BARRA[int(t[-2])][0])
                                  for t in (r["sup_propuesta"], r["inf_propuesta"]))
        s, resto = (10 * float(x) for x in re.search(
            r"@([\d.]+) en 2h=[\d.]+ cm, resto @([\d.]+)", r["estribos"]).groups())
        en_lap = re.search(r"@([\d.]+) en los traslapos", r["estribos"])
        d, db, raiz = h - 60, min(db_s, db_i), math.sqrt(fc)
        minimo = max(0.25 * raiz / 420, 1.4 / 420) * b * d                          # C.10.5.1
        cara, luz = (1 / 2, 1 / 4) if des else (1 / 3, 1 / 5)       # C.21.5.2.2 y C.21.3.4.4
        s_2h = min(d / 4, 6 * db, 150) if des else min(d / 4, 8 * db, 24 * self.DE, 300)
        if des:        # C.21.5.4.1: el cortante de las barras que hay, no de las que se pidieron
            V = [sum(a * 525 * (d - a * 525 / (1.7 * fc * b)) for a in cara) / L
                 for cara in (As_req, (As, Ai))]
            Vc = 0.17 * raiz * b * d
            Av = max(Av + max(V[1] - V[0], 0) / 0.75 / (420 * d),
                     min(V[1] / 0.75, 2 * V[1] / 0.75 - Vc) / (420 * d))
        vs = Av * 420 / b                                           # Av en mm² por mm de viga
        malo = {"acero": As < max(As_req[0], minimo) - 1 or Ai < max(As_req[1], minimo) - 1,
                "de más": max(As, Ai) > 0.025 * b * d + 1,
                "caras": Ai < cara * As - 1 or As < luz * Ai - 1,
                "s en 2h": s > s_2h + 0.1,
                "s resto": resto > (d / 4 if vs > 0.33 * raiz else d / 2) + 0.1,
                "traslapo": des and (float(en_lap[1]) * 10 if en_lap else resto) > min(d / 4, 100) + 0.1,
                "Av": r["n_ramas"] * self.AE / max(s, resto)
                < 0.999 * max(Av, max(0.062 * raiz, 0.35) * b / 420),
                "Vs": vs > 0.661 * raiz,
                "forma": b < (max(250, 0.3 * h) if des else 200) or (des and L < 4 * d - 1)}
        return [k for k, v in malo.items() if v]

    def test_lo_que_sale_ok_cumple_y_lo_que_no_tiene_por_que(self):
        for nivel in ("DES", "DMO"):
            azar, cumplen = random.Random(34), 0
            for _ in range(900):
                b, h = azar.randrange(20, 65, 5), azar.randrange(20, 71)
                L, fc = azar.choice((1.8, 4.0, 6.0)), azar.choice((21.0, 28.0, 35.0))
                As = [azar.choice((0, 0.004, 0.008, 0.012, 0.018)) * b * (h - 6) for _ in "si"]
                Av = azar.choice((0, 3e-4, 8e-4, 1.5e-3, 3e-3))
                r = despiece.procesar_vigas(
                    [{"seccion": f"V{b}x{h}", "L": L, "As_top_m2": As[0] / 1e4,
                      "As_bot_m2": As[1] / 1e4, "Av_m2m": Av}], fc=fc, fy=420.0, nivel=nivel)[0]
                caso = (nivel, b, h, L, fc, As, Av, r["sup_propuesta"], r["inf_propuesta"], r["estribos"])
                malo = self._no_cumple(nivel == "DES", 10 * b, 10 * h, 1000 * L, fc,
                                       [100 * a for a in As], 1000 * Av, r)
                if r["estado"] != "error":
                    self.assertEqual(malo, [], msg=caso)
                    cumplen += 1
                elif r["cabe"] and r["cumple_cuantia"]:
                    self.assertTrue(malo, msg=caso)
            self.assertGreater(cumplen, 250, msg=nivel)


class TestRepartoDeLasBarras(unittest.TestCase):
    """La columna dice cuántas barras van en cada cara, y es el reparto con el que se contaron los
    ganchos. `nudos` suponía el más parejo, que en una de cada siete dejaba dos barras seguidas sin
    apoyo (C.7.10.5.3)."""

    def test_a_mano(self):
        """C30x80 con 20 #6 y 5×2 ramas: parejo serían 4 y 8, pero en la cara de 30, con una rama en
        cada esquina, las 2 del medio quedarían sueltas. Van 3 y 9."""
        self.assertEqual(despiece.repartir_barras(20, 30, 80), (4, 8))
        self.assertEqual(despiece.repartir_barras(20, 30, 80, (5, 2), 1.91), (3, 9))
        self.assertEqual(despiece.repartir_barras(20, 80, 30, (2, 5), 1.91), (9, 3))
        # una barra para cada rama; y con 12 #8 en una C30x40, 4 no entran en la cara de 30
        self.assertEqual(despiece.repartir_barras(8, 80, 30), (4, 2))
        self.assertEqual(despiece.repartir_barras(8, 80, 30, (3, 3), 1.91), (3, 3))
        self.assertEqual(despiece.repartir_barras(12, 30, 40, (3, 3), 1.27), (4, 4))
        self.assertEqual(despiece.repartir_barras(12, 30, 40, (3, 3), 2.54), (3, 5))

    def test_si_ninguno_sirve_queda_el_parejo(self):
        self.assertEqual(despiece.repartir_barras(8, 40, 40, (9, 9), 1.91), (3, 3))

    def test_en_todas_las_columnas(self):
        random.seed(2)
        distintas = 0
        for _ in range(1500):
            b, h = random.choice(range(30, 85, 5)), random.choice(range(30, 105, 5))
            r = despiece.procesar_columnas([{"seccion": f"C{b}x{h}", "L": 2.7, "As_pmm_m2":
                                             random.uniform(0.004, 0.03) * b * h / 1e4}])[0]
            if r["estado"] == "error":
                continue
            n, db = despiece._n_barras(r["propuesta"]), despiece.DB_CM[re.sub(r"^\d+| .*", "", r["propuesta"])]
            for barras, ramas, lado in ((r["n_b"], r["n_ramas_y"], b), (r["n_h"], r["n_ramas_x"], h)):
                self.assertTrue(ramas <= barras <= 2 * ramas - 1, msg=r)
                self.assertLessEqual(barras, despiece._caben_por_cara(lado, db, estribo=r["estribo"]))
            self.assertEqual(2 * (r["n_b"] + r["n_h"]) - 4, n)
            distintas += (r["n_b"], r["n_h"]) != despiece.repartir_barras(n, b, h)
        self.assertGreater(distintas, 50)

    def test_sin_barras_que_repartir(self):
        r = despiece.procesar_columnas([{"seccion": "C40x40", "L": 3.0, "As_pmm_m2": math.inf}])[0]
        self.assertEqual((r["n_b"], r["n_h"], r["estado"]), (0, 0, "error"))


class TestOtrasBarrasSiElEstriboNoCierra(unittest.TestCase):
    """Con pocas barras gruesas no entran los ganchos que pide el confinamiento y la columna salía
    en error, aunque con otras barras cerrara."""

    def una(self, seccion, L, As, fc=35.0, nivel="DES", Av=0.0):
        return despiece.procesar_columnas([{"seccion": seccion, "L": L, "As_pmm_m2": As / 1e4,
                                            "Av_m2m": Av}], fc=fc, fyt=420.0, nivel=nivel)[0]

    def test_la_de_menos_acero_que_cierra(self):
        """Las respuestas salen de probar una por una todas las barras, con los dos estribos."""
        for caso, propuesta, estribo in (
                (("C30x65", 3.2, 59.2), '16Ø7/8" (#7)', 4), (("C65x35", 3.2, 38.0, 42.0), '14Ø3/4" (#6)', 4),
                (("C30x65", 2.2, 26.2), '14Ø5/8" (#5)', 4), (("C35x40", 2.7, 6.8, 42.0), '12Ø1/2" (#4)', 4),
                (("C50x80", 3.2, 37.8, 42.0), '22Ø5/8" (#5)', 3),
                (("C50x80", 3.2, 30.9, 28.0, "DMO"), '22Ø5/8" (#5)', 3)):
            r = self.una(*caso)
            self.assertEqual((r["propuesta"], r["estribo"]), (propuesta, estribo), msg=caso)
            self.assertNotEqual(r["estado"], "error", msg=caso)
            self.assertIn(despiece.NOMBRE_ESTRIBO[estribo], r["estribos"])
            self.assertTrue(r["cabe"] and r["cabe_traslapo"])
            self.assertGreaterEqual(r["As_prop_cm2"], max(r["As_req_cm2"], r["As_min_cm2"]))

    def test_si_ninguna_cierra_queda_la_de_siempre(self):
        """En las dos primeras, 16 #7 y 12 #5 cerrarían, pero no se pueden traslapar: una no entra
        en media altura y la otra no deja lugar entre barras."""
        for caso, propuesta in ((("C30x65", 2.2, 58.5), '12Ø1" (#8)'),
                                (("C30x30", 3.2, 20.3, 42.0), '4Ø1" (#8)'),
                                (("C35x35", 3.2, 11.2, 42.0), '4Ø7/8" (#7)')):
            r = self.una(*caso)
            self.assertEqual((r["propuesta"], r["cumple_confinamiento"], r["estado"]),
                             (propuesta, False, "error"), msg=caso)


class TestTraslapoConElFyDeLasBarras(unittest.TestCase):
    """C.12.2: el traslapo se calcula con el fy de la barra que se empalma. Con estribos de
    240 MPa salía de 0.89 m para una #7 que pide 1.56."""

    def una(self, **k):
        return despiece.procesar_columnas([{"seccion": "C40x40", "L": 3.0, "As_pmm_m2": 32e-4}],
                                          fc=21.0, **k)[0]

    def test_no_es_el_del_estribo(self):
        for k, fy in ((dict(fyt=240.0), 414), (dict(fyt=240.0, fy=420.0), 420), (dict(fyt=420.0), 420),
                      (dict(fyt=414.0), 414), (dict(fyt=420.0, fy=500.0), 500)):
            r = self.una(**k)
            num = int(r["propuesta"][-2])
            db = {4: 12.7, 5: 15.9, 6: 19.1, 7: 22.2, 8: 25.4}[num]
            pide = 1.3 * fy / ((2.1 if num <= 6 else 1.7) * math.sqrt(21)) * db / 1000
            self.assertAlmostEqual(r["traslapo_m"], pide, delta=0.004, msg=k)
            self.assertEqual(r["cabe_traslapo"], pide <= 1.5, msg=k)

    def test_elige_barras_que_se_traslapan_con_ese_fy(self):
        """Con 240 en los estribos ponía #7, que no entra en media altura."""
        self.assertTrue(self.una(fyt=240.0)["cabe_traslapo"])
        self.assertLessEqual(int(self.una(fyt=240.0)["propuesta"][-2]), 6)

    def test_un_fy_que_no_es(self):
        with self.assertRaises(ValueError):
            self.una(fy=4200.0)


class TestCortantePorCapacidad(unittest.TestCase):
    """C.21.5.4.1: el cortante de una viga DES sale de los momentos probables de las barras que
    tiene. La suite propone un poco más de acero que el pedido y dejaba los mismos estribos."""

    def fila(self, sup, inf, Av, nivel="DES", L=4.0, seccion="V30x50", fc=21.0, **k):
        return despiece.procesar_vigas([{"seccion": seccion, "L": L, "As_top_m2": sup / 1e4,
                                         "As_bot_m2": inf / 1e4, "Av_m2m": Av, **k}], fc=fc,
                                       fy=420.0, nivel=nivel)[0]

    def Vcap(self, As, b, d, L, fc=21.0):
        """kN, con As en mm² y lo demás en mm."""
        return sum(a * 525 * (d - a * 525 / (1.7 * fc * b)) for a in As) / L / 1000

    def test_se_suma_lo_que_crecen_los_momentos(self):
        """12 y 7 cm² pedidos, con Av de análisis de 8 cm²/m. A mano, con las barras puestas."""
        r = self.fila(12.0, 7.0, 8e-4)
        As = [100 * r["As_sup_prop"], 100 * r["As_inf_prop"]]
        self.assertGreater(sum(As), 1950)
        crece = self.Vcap(As, 300, 440, 4000) - self.Vcap([1200, 700], 300, 440, 4000)
        self.assertAlmostEqual(r["Av_diseno_m2m"], 8e-4 + crece / 0.75 / (420e3 * 0.44), 6)

    def test_sin_el_cortante_del_analisis_no_baja_del_de_las_barras(self):
        """Con Av = 0 salía el estribo mínimo. La gravedad no llega: es lo menos que hay."""
        r = self.fila(12.0, 7.0, 0.0)
        V = self.Vcap([100 * r["As_sup_prop"], 100 * r["As_inf_prop"]], 300, 440, 4000)
        self.assertAlmostEqual(r["Av_diseno_m2m"], V / 0.75 / (420e3 * 0.44), 6)       # Vc = 0
        s = float(re.search(r"resto @([\d.]+)", r["estribos"])[1])
        self.assertGreaterEqual(1.42 * r["n_ramas"] / 2 / s * 100, 0.999e4 * r["Av_diseno_m2m"])

    def test_si_puede_mandar_la_gravedad_se_descuenta_vc(self):
        """Luz larga y poco acero: con Vg mayor que el cortante de los momentos cuenta el Vc."""
        a = self.fila(9.0, 5.0, 0.0, L=6.0)               # y pidiendo justo lo que se pone
        r = self.fila(a["As_sup_prop"], a["As_inf_prop"], 0.0, L=6.0)
        V = self.Vcap([100 * r["As_sup_prop"], 100 * r["As_inf_prop"]], 300, 440, 6000)
        Vc = 0.17 * math.sqrt(21) * 300 * 440 / 1000
        self.assertTrue(0 < 2 * V / 0.75 - Vc < V / 0.75)
        self.assertAlmostEqual(r["Av_diseno_m2m"], (2 * V / 0.75 - Vc) / (420e3 * 0.44), 6)

    def test_si_deja_de_mandar_la_gravedad_el_concreto_ya_no_cuenta(self):
        """La gravedad queda entre el cortante del acero pedido, y ahí el análisis descuenta Vc, y
        el de las barras puestas, y ahí los estribos toman todo."""
        a = self.fila(12.0, 7.0, 0.0)
        pedido, puesto = (self.Vcap([100 * x for x in As], 300, 440, 4000)
                          for As in ((12.0, 7.0), (a["As_sup_prop"], a["As_inf_prop"])))
        Vg, Vc = (pedido + puesto) / 2, 0.17 * math.sqrt(21) * 300 * 440 / 1000
        for k in ({}, {"Vg_kN": Vg}):
            r = self.fila(12.0, 7.0, ((pedido + Vg) / 0.75 - Vc) / (420e3 * 0.44), **k)
            self.assertAlmostEqual(r["Av_diseno_m2m"], (puesto + Vg) / 0.75 / (420e3 * 0.44), 6)

    def test_con_la_gravedad_la_cuenta_es_exacta(self):
        """El mismo Av sale de dos gravedades: con 1.02 veces el cortante de los momentos y
        concreto, o con mucha menos y sin él. Sin `Vg_kN` se toma la peor."""
        V = self.Vcap([1200, 700], 300, 440, 4000)
        Vc = 0.17 * math.sqrt(21) * 300 * 440 / 1000
        Av = ((V + 1.02 * V) / 0.75 - Vc) / (420e3 * 0.44)
        poca = 1.02 * V - 0.75 * Vc
        self.assertGreater(poca, 0)
        sin, con = self.fila(12.0, 7.0, Av), self.fila(12.0, 7.0, Av, Vg_kN=poca)
        puesto = self.Vcap([100 * con["As_sup_prop"], 100 * con["As_inf_prop"]], 300, 440, 4000)
        self.assertAlmostEqual(con["Av_diseno_m2m"], (puesto + poca) / 0.75 / (420e3 * 0.44), 6)
        self.assertGreater(sin["Av_diseno_m2m"], 1.3 * con["Av_diseno_m2m"])
        mucha = self.fila(12.0, 7.0, 0.0, Vg_kN=-300.0)                    # el signo no importa
        self.assertAlmostEqual(mucha["Av_diseno_m2m"], ((puesto + 300) / 0.75 - Vc) / (420e3 * 0.44), 6)
        self.assertEqual(self.fila(12.0, 7.0, 5e-3, Vg_kN=10.0)["Av_diseno_m2m"], 5e-3)

    def test_el_estribo_cuenta_hasta_420(self):
        """C.11.4.2, aunque las barras largas sean de más: con fy = 500."""
        r = despiece.procesar_vigas([{"seccion": "V30x50", "L": 4.0, "As_top_m2": 12e-4,
                                      "As_bot_m2": 7e-4, "Av_m2m": 0.0}], fc=21.0, fy=500.0)[0]
        V = sum(100 * a * 625 * (440 - 100 * a * 625 / (1.7 * 21 * 300))
                for a in (r["As_sup_prop"], r["As_inf_prop"])) / 4e6
        self.assertAlmostEqual(r["Av_diseno_m2m"], V / 0.75 / (420e3 * 0.44), 6)

    def test_fuera_de_2h_el_concreto_ayuda(self):
        """C.21.5.4.2 lo anula solo en 2h. V35x50 con f'c 28, 20 y 12 cm² y 90 kN de gravedad: en 2h
        los estribos toman todo y en el resto, lo que pasa del concreto. Sin `Vg_kN` no se puede saber."""
        k = dict(seccion="V35x50", L=5.0, fc=28.0)
        r = self.fila(20.0, 12.0, 0.0, Vg_kN=90.0, **k)
        V = self.Vcap([100 * r["As_sup_prop"], 100 * r["As_inf_prop"]], 350, 440, 5000, 28.0) + 90
        Vc = 0.17 * math.sqrt(28) * 350 * 440 / 1000
        self.assertGreater(V - 90, 90)
        self.assertAlmostEqual(r["Av_diseno_m2m"], V / 0.75 / (420e3 * 0.44), 6)
        en_2h, resto = map(float, re.search(r"@([\d.]+) en 2h.*resto @([\d.]+)", r["estribos"]).groups())
        Av = 0.71e-4 * r["n_ramas"]
        pide_2h, pide_resto = (Av * 100 * 420e3 * 0.44 / Vs for Vs in (V / 0.75, V / 0.75 - Vc))
        self.assertTrue(en_2h <= pide_2h < resto <= pide_resto, msg=(en_2h, pide_2h, resto, pide_resto))
        sin = self.fila(20.0, 12.0, (V / 0.75) / (420e3 * 0.44), **k)["estribos"]
        self.assertLessEqual(float(re.search(r"resto @([\d.]+)", sin)[1]), pide_2h)

    def test_las_dos_zonas_en_kN(self):
        """V30x50 con f'c 21: Vc = 102.8 kN y 1 kN de estribo son 1/(420·440) m²/m."""
        def zonas(Vg, Vs=0.0, As=12.0):
            por_kN = 1 / (420e3 * 0.44)
            return [Av / por_kN for Av in despiece._av_por_capacidad(Vs * por_kN, [(As, As)] * 2, 30, 44, 4.0,
                                                                     21.0, 420.0, Vg)]
        V = self.Vcap([1200, 1200], 300, 440, 4000)
        Vc = 0.17 * math.sqrt(21) * 300 * 440 / 1000
        for Vg, Vs, en_2h, resto in (
                (40.0, 0.0, (V + 40) / 0.75, (V + 40) / 0.75 - Vc),          # manda el sismo
                (200.0, 0.0, (V + 200) / 0.75 - Vc, (V + 200) / 0.75 - Vc),  # la gravedad: Vc una vez
                (40.0, 500.0, 500.0, 500.0),                                 # pide más el análisis
                (40.0, 200.0, (V + 40) / 0.75, 200.0)):
            for da, va in zip(zonas(Vg, Vs), (en_2h, resto)):
                self.assertAlmostEqual(da, va, delta=0.01, msg=(Vg, Vs))

    def test_si_el_analisis_ya_pide_mas_queda_ese(self):
        """Acero pedido igual al que se pone: no crece nada."""
        a = self.fila(12.0, 7.0, 9e-4)
        r = self.fila(a["As_sup_prop"], a["As_inf_prop"], 2e-3)
        self.assertEqual((r["sup_propuesta"], r["inf_propuesta"]), (a["sup_propuesta"], a["inf_propuesta"]))
        self.assertAlmostEqual(r["Av_diseno_m2m"], 2e-3, 7)

    def test_en_dmo_queda_el_que_llega(self):
        self.assertEqual(self.fila(12.0, 7.0, 9e-4, nivel="DMO")["Av_diseno_m2m"], 9e-4)

    def test_puede_dejar_corta_la_seccion(self):
        """Una luz corta con mucho acero: el estribo de 3/8 cada 5 cm no da, y lo dice."""
        r = self.fila(16.0, 12.0, 0.0, L=1.8, seccion="V30x45")
        self.assertFalse(r["cumple_cortante"])
        self.assertEqual(r["estado"], "error")

    def test_un_largo_que_no_es_largo(self):
        for L in (0, -3.0, float("nan")):
            with self.assertRaisesRegex(ValueError, "mayor que 0"):
                self.fila(12.0, 7.0, 0.0, L=L)
            with self.assertRaisesRegex(ValueError, "mayor que 0"):
                despiece.procesar_columnas([{"seccion": "C40x40", "L": L, "As_pmm_m2": 2e-3}])


class TestVigaDe25(unittest.TestCase):
    """Viga de 25 cm de alto. d = h − 6 = 19 cm (un solo d en todo el módulo: el mínimo
    de flexión, la cuantía y los estribos). Zona confinada de 2h: s ≤ mín(d/4; 6·db; 150 mm)
    (C.21.5.3.2 en DES; C.21.3.4.6 en DMO). d/4 = 4.75 cm: el piso práctico de 5 cm no
    llega, y la viga tiene que salir en error, no con un estribo que pasa del máximo."""

    def test_viga_de_25_con_estribo_de_5_sale_en_error(self):
        f = despiece.procesar_vigas([{"seccion": "V30x25", "L": 6.0, "As_top_m2": 8e-4,
                                      "As_bot_m2": 6e-4, "Av_m2m": 0.0006}])[0]
        self.assertFalse(f["cumple_confinamiento"])
        self.assertEqual(f["estado"], "error")

    def test_la_misma_viga_en_dmo_tambien(self):
        """DMO, C.21.3.4.6: mín(d/4; 8·db; 24·db del estribo; 300 mm) = 4.75 cm."""
        self.assertFalse(despiece.estribos_viga(0.0006, 30.0, 25.0, 1.59, 6.0,
                                                nivel="DMO")["cumple_confinamiento"])

    def test_estribos_viga_lo_dice(self):
        r = despiece.estribos_viga(0.0006, 30.0, 25.0, 1.59, 6.0)
        self.assertEqual(r["s_conf_cm"], 5.0)
        self.assertFalse(r["cumple_confinamiento"])

    def test_viga_de_26_si_cumple(self):
        """V30x26: d = 20, d/4 = 5 cm justos: cumple y sale ok."""
        f = despiece.procesar_vigas([{"seccion": "V30x26", "L": 6.0, "As_top_m2": 8e-4,
                                      "As_bot_m2": 6e-4, "Av_m2m": 0.0006}])[0]
        self.assertTrue(f["cumple_confinamiento"])
        self.assertEqual(f["estado"], "ok")

    def test_minimo_de_flexion_con_el_mismo_d(self):
        """As_min = 1.4/fy · b · d con d = 19 (no 20 de 0.8·h): 0.003382·30·19 = 1.93."""
        f = despiece.procesar_vigas([{"seccion": "V30x25", "L": 6.0, "As_top_m2": 8e-4,
                                      "As_bot_m2": 6e-4, "Av_m2m": 0.0}])[0]
        self.assertEqual(f["As_min_cm2"], 1.93)

    def test_nunca_pasa_de_d_cuartos(self):
        """Para toda viga DES de 26 a 60 cm que cumple, la separación en 2h no pasa de d/4."""
        for h in range(26, 61, 2):
            r = despiece.estribos_viga(0.0006, 30.0, float(h), 1.59, 6.0)
            if r["cumple_confinamiento"]:
                self.assertLessEqual(r["s_conf_cm"], (h - 6.0) / 4.0 + 1e-9, msg=f"h={h}")


class TestEstriboDeMedia(unittest.TestCase):
    """Donde el Ø3/8" cada 5 cm no da el Ash de una columna, va el Ø1/2". Antes salían en error
    4 de cada 10 columnas DES normales con f'c 28, y casi todas con f'c 35."""

    def test_a_mano(self):
        """C30x50 DES con f'c 28: 0.3·(1500/924 − 1)·28/420 = 0.01247. Las 3 ramas sobre 42 cm
        dan s = 3·0.71/(42·0.01247) = 4.07 con Ø3/8" y 7.39 con Ø1/2"."""
        for estribo, s, cumple in ((3, 4.07, False), (4, 7.39, True)):
            r = despiece.estribos_columna(0.0, 30.0, 50.0, 1.59, 3.0, fc=28.0, n_long=8, estribo=estribo)
            self.assertAlmostEqual(r["s_ash_cm"], s, places=2)
            self.assertEqual((r["s_conf_cm"], r["cumple_confinamiento"]), (5.0, cumple))
        r = despiece.procesar_columnas([{"seccion": "C30x50"}], fc=28.0)[0]
        self.assertTrue(r["estribos"].startswith('Ø1/2" (#4): @5 en lo=50 cm'), r["estribos"])
        self.assertEqual((r["estribo"], r["estado"]), (4, "ok"))

    def test_solo_donde_hace_falta(self):
        r = despiece.procesar_columnas([{"seccion": "C40x40"}])[0]
        self.assertTrue(r["estribos"].startswith('Ø3/8" (#3): @5 en lo=50 cm'), r["estribos"])
        self.assertEqual(r["estribo"], 3)

    def test_quita_lugar_a_las_barras(self):
        """C30x30 con #6: entre las de esquina hay 30 − 8 − 2·0.95 − 1.91 = 18.19 cm y, con el de
        media, 17.55. A 5.91 entre ejes entran 4 por cara y 3."""
        self.assertEqual([despiece.caben_en_columna(30.0, 30.0, 1.91, estribo=e) for e in (3, 4)], [12, 8])
        # C35x50 con 16 #7: en los 50 cm entran 7 y con el grande 6, y las que pasan a la cara
        # corta piden un gancho más
        self.assertEqual([despiece.ramas_columna(35.0, 50.0, 16, 2.22, estribo=e) for e in (3, 4)],
                         [(4, 2), (4, 3)])
        r = despiece.estribos_columna(0.0, 35.0, 50.0, 2.22, 3.0, n_long=16, estribo=4)
        self.assertEqual((r["n_ramas_x"], r["n_ramas_y"]), (4, 3))
        # C30x55 al 1.9 % con f'c 35: 16 #5 empalmadas entraban con el chico, y con el grande no
        self.assertEqual([despiece.caben_en_columna(30.0, 55.0, 1.59, True, e) for e in (3, 4)], [16, 14])
        r = despiece.procesar_columnas([{"seccion": "C30x55", "As_pmm_m2": 31.35e-4, "L": 2.4}], fc=35.0)[0]
        self.assertEqual((r["propuesta"], r["estribo"], r["estado"]), ('12Ø3/4" (#6)', 4, "ok"))
        # C30x65 al 4.9 %: 20 #8 caben con el chico, y va el grande
        r = despiece.procesar_columnas([{"seccion": "C30x65", "As_pmm_m2": 95.55e-4}], fc=35.0)[0]
        self.assertEqual((r["propuesta"], r["estribo"], r["cabe"]), ('20Ø1" (#8)', 4, False))

    def test_tambien_por_cortante(self):
        """C60x60 DMO con 48 cm²/m y f'c 35: el confinamiento da con el chico, pero 3 ramas piden
        3·0.71/48 = 4.4 cm; con el grande, 3·1.29/48 = 8.1."""
        columna = {"seccion": "C60x60", "Av_m2m": 48e-4}
        r = despiece.procesar_columnas([columna], fc=35.0, nivel="DMO")[0]
        self.assertTrue(r["estribos"].startswith('Ø1/2" (#4): @7.5'), r["estribos"])
        self.assertEqual((r["cumple_cortante"], r["estado"]), (True, "ok"))

    def test_pesa_lo_suyo(self):
        """Mismos estribos, 0.994/0.557 veces el peso, y en el resumen va en su renglón."""
        chico, grande = (despiece.estribos_columna(0.0, 80.0, 80.0, 1.27, 3.0, fc=21.0, fyt=700.0,
                                                   n_long=16, estribo=e) for e in (3, 4))
        self.assertEqual(chico["s_conf_cm"], grande["s_conf_cm"])
        self.assertAlmostEqual(grande["kg"] / chico["kg"], 0.994 / 0.557, places=2)
        columnas = despiece.procesar_columnas([{"seccion": "C30x50"}, {"seccion": "C35x60"}], fc=28.0)
        columnas += despiece.procesar_columnas([{"seccion": "C40x40"}], fc=21.0)
        self.assertEqual([c["estribo"] for c in columnas], [4, 4, 3])
        r = despiece.resumen_acero(columnas, [])["por_diametro"]
        self.assertAlmostEqual(r['Ø1/2" (#4) estribos'],
                               columnas[0]["kg_estribos"] + columnas[1]["kg_estribos"], places=1)
        self.assertEqual(r['Ø3/8" (#3) estribos'], columnas[2]["kg_estribos"])


class TestDimensionesColumna(unittest.TestCase):
    """Lado mínimo y proporción de la columna. DES, NSR-10 C.21.6.1 (Decreto 340 de 2012):
      C.21.6.1.1: la dimensión menor ≥ 300 mm.
      C.21.6.1.2 (340): la relación menor/mayor ≥ 0.35 si la menor es ≤ 300 mm, 0.25 si es
                  ≤ 500 mm y 0.20 si es mayor (imagen de la pág. 7 del decreto).
    DMO, C.21.3.5.1: la dimensión menor ≥ 250 mm, sin proporción.
    El módulo no tiene Pu: aplica estos mínimos a toda columna (criterio, lado seguro)."""

    def _una(self, b, h, nivel=None, **kw):
        base = {"seccion": f"C{b}x{h}", "As_pmm_m2": 0.0, "L": 3.0, "Av_m2m": 0.0}
        base.update(kw)
        return despiece.procesar_columnas([base], **({} if nivel is None else {"nivel": nivel}))[0]

    def test_des_lado_menor_de_30_cm_no_cumple(self):
        """C20x40 y C25x40 no llegan a 300 mm: en error. Hoy salían «ok»."""
        for b in (20, 25):
            f = self._una(b, 40)
            self.assertFalse(f["cumple_lado"])
            self.assertEqual(f["estado"], "error")

    def test_des_proporcion_de_0_35_si_la_menor_es_de_300(self):
        """C30x100: 0.30 < 0.35 (C.21.6.1.2a). C30x60 con 0.5 sí."""
        self.assertFalse(self._una(30, 100)["cumple_proporcion"])
        self.assertEqual(self._una(30, 100)["estado"], "error")
        self.assertTrue(self._una(30, 60)["cumple_proporcion"])

    def test_des_proporcion_de_0_25_entre_300_y_500(self):
        """C40x160: 0.25 justo (C.21.6.1.2b) cumple; C40x170 con 0.235 no."""
        self.assertTrue(self._una(40, 160)["cumple_proporcion"])
        self.assertFalse(self._una(40, 170)["cumple_proporcion"])
        self.assertEqual(self._una(40, 170)["estado"], "error")

    def test_des_limite_de_500_mm_incluido(self):
        """C50x210: lado 500 mm está en el tramo de 0.25 (≤ 500), no en el de 0.20:
        0.238 no cumple. C50x200 con 0.25 sí."""
        self.assertFalse(self._una(50, 210)["cumple_proporcion"])
        self.assertTrue(self._una(50, 200)["cumple_proporcion"])

    def test_des_proporcion_de_0_20_sobre_500(self):
        """C60x320: 0.1875 < 0.20 (C.21.6.1.2c); C60x180 con 0.333 sí."""
        self.assertFalse(self._una(60, 320)["cumple_proporcion"])
        self.assertTrue(self._una(60, 180)["cumple_proporcion"])

    def test_dmo_lado_de_250_mm(self):
        """DMO, C.21.3.5.1: C24x40 no llega a 250 mm; C25x40 sí."""
        self.assertFalse(self._una(24, 40, nivel="DMO")["cumple_lado"])
        self.assertTrue(self._una(25, 40, nivel="DMO")["cumple_lado"])

    def test_dmo_no_pide_proporcion(self):
        """C25x120 tiene 0.21: en DMO sale ok y en DES, no."""
        f = self._una(25, 120, nivel="DMO")
        self.assertEqual((f["cumple_proporcion"], f["estado"]), (True, "ok"))
        self.assertFalse(self._una(25, 120)["cumple_proporcion"])

    def test_lado_de_menos_de_30_se_dice_aunque_el_resto_cumpla(self):
        """C20x20 tiene barras y estribos de sobra; igual sale en error por lado."""
        f = self._una(20, 20)
        self.assertEqual(f["estado"], "error")
        self.assertFalse(f["cumple_lado"])

    def test_la_minima_se_prueba_directo(self):
        """Lo mismo que las claves, sin pasar por el diseño: la función es la misma."""
        self.assertTrue(despiece._dimensiones_columna(30.0, 60.0, "DES")[0])
        self.assertFalse(despiece._dimensiones_columna(29.0, 60.0, "DES")[0])
        self.assertFalse(despiece._dimensiones_columna(30.0, 100.0, "DES")[1])
        self.assertTrue(despiece._dimensiones_columna(25.0, 120.0, "DMO")[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
