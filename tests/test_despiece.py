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
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import despiece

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

    def test_el_texto_trae_el_numero_de_barra(self):
        p = despiece.proponer_barras(8.0)
        self.assertRegex(p["texto"], r"^\d+Ø.+\(#\d\)$")
        self.assertEqual(despiece._n_barras(p["texto"]), p["n"])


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
        """C.21.3.3: ninguna longitudinal a más de 15 cm libres de una rama."""
        self.assertEqual(self._r(b=25.0)["n_ramas"], 2)
        self.assertGreater(self._r(b=60.0)["n_ramas"], 2)

    def test_las_ramas_extra_aparecen_en_el_texto(self):
        self.assertIn("gancho", self._r(b=60.0)["texto"])
        self.assertNotIn("gancho", self._r(b=25.0)["texto"])

    def test_mas_ramas_pesan_mas(self):
        self.assertGreater(self._r(b=60.0)["kg"], self._r(b=25.0)["kg"])

    def test_viga_mas_larga_lleva_mas_acero(self):
        self.assertGreater(self._r(L=8.0)["kg"], self._r(L=4.0)["kg"])


class TestEstribosColumna(unittest.TestCase):
    """Columna DMO, NSR-10 C.21.3.5 (la cita vieja, C.21.4.4, es de muros).

    Separación en ℓo, la menor de:
      C.21.3.5.6: 8·db; 16·de; un tercio del lado menor; 15 cm
      C.21.3.5.7: la que da Ash ≥ 0.2·(s·bc·f'c/fyt)·(Ag/Ach − 1)  (C.21-2)
                  y Ash ≥ 0.06·s·bc·f'c/fyt                        (C.21-3)
    ℓo ≥ máx(ℓn/6; lado mayor; 50 cm). Fuera de ℓo, 2·s (C.21.3.5.11)."""

    def _r(self, Av=0.0, b=40.0, h=40.0, db=1.91, L=3.0, **kw):
        return despiece.estribos_columna(Av, b, h, db, L, **kw)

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


class TestRamasColumna(unittest.TestCase):
    """Una rama cada ≤ 30 cm de cara útil y ninguna sin barra que enlazar."""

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


class TestProcesarColumnas(unittest.TestCase):

    def _una(self, **kw):
        base = {"seccion": "C40x40", "L": 3.0, "As_pmm_m2": 20e-4,
                "Av_m2m": 0.0006}
        base.update(kw)
        return despiece.procesar_columnas([base])[0]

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
        """20 cm² en una C40x40 salen con 4#8: 2 ramas, @7.5 (C.21.3.5.7)."""
        f = self._una(Av_m2m=0.0)
        self.assertIn("(#8)", f["propuesta"])
        self.assertEqual(despiece._n_barras(f["propuesta"]), 4)
        self.assertIn("@7.5 en lo=50", f["estribos"])
        self.assertTrue(f["cumple_confinamiento"])

    def test_la_que_no_confina_sale_en_error(self):
        col = {"seccion": "C40x40", "L": 3.0, "As_pmm_m2": 20e-4, "Av_m2m": 0.0}
        self.assertEqual(despiece.procesar_columnas([col])[0]["estado"], "ok")
        f = despiece.procesar_columnas([col], fc=42.0)[0]
        self.assertFalse(f["cumple_confinamiento"])
        self.assertEqual(f["estado"], "error")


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
        d = max(h - 6.0, 0.8 * h)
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

    def test_confina_con_la_barra_mas_delgada_y_el_nivel(self):
        """El db de C.21.5.3.2(b) y C.21.3.4.6(b) es el de la barra más pequeña
        de las dos caras, no el de la superior. V25x60: arriba 2#8, abajo 4#4.
          DES: mín(13.5; 6·1.27 = 7.62; 15) → @7.5
          DMO: mín(13.5; 8·1.27 = 10.16; 22.8; 30) → @10
        Con la #8 de arriba las dos daban 13.5 → @12.5."""
        viga = {"seccion": "V25x60", "L": 6.0, "As_top_m2": 10e-4,
                "As_bot_m2": 1e-4, "Av_m2m": 0.0}
        sin_nivel = despiece.procesar_vigas([viga])[0]
        self.assertIn("(#8)", sin_nivel["sup_propuesta"])
        self.assertIn("(#4)", sin_nivel["inf_propuesta"])
        self.assertIn("@7.5 en 2h", sin_nivel["estribos"])
        for nivel, esperado in (("DES", "@7.5 en 2h"), ("DMO", "@10 en 2h")):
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
            return texto.split("resto ")[1]
        self.assertEqual(resto(12e-4), "@7.5 cm")
        self.assertEqual(resto(12e-4, fc=28.0), "@10 cm")
        self.assertEqual(resto(12e-4, fy=280.0), "@10 cm")
        self.assertEqual(resto(10.5e-4, fy=500.0), "@12.5 cm")

    def test_seccion_desconocida_usa_el_default(self):
        self.assertEqual(despiece._dims_cm("PLACA"), (30.0, 30.0))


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
        col = {"seccion": "C120x120", "L": 3.0, "As_pmm_m2": 150e-4,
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

    def test_fc_por_debajo_del_minimo_no_infla_el_resultado(self):
        """C.1.1.1: f'c ≥ 17 MPa. Pasar 10 no puede dar un traslapo mayor que
        el de 17 — se satura, no se extrapola."""
        self.assertAlmostEqual(despiece.traslapo_clase_b(5, fc_MPa=10.0),
                               despiece.traslapo_clase_b(5, fc_MPa=17.0),
                               places=9)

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
