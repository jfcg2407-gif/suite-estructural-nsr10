"""
Pruebas de engine/nudos.py — columna fuerte y viga débil, cortante del nudo, barras de la viga
dentro del nudo y cortante de la columna por capacidad (NSR-10 C.21).

Las cuentas de comparación van en N y mm, con la norma escrita aparte.
"""
import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine import despiece, nudos  # noqa: E402

AREA = {4: 129.0, 5: 199.0, 6: 284.0, 7: 387.0, 8: 510.0}               # mm²
DIAM = {4: 12.7, 5: 15.9, 6: 19.1, 7: 22.2, 8: 25.4}                     # mm
NOMBRE = {4: 'Ø1/2" (#4)', 5: 'Ø5/8" (#5)', 6: 'Ø3/4" (#6)', 7: 'Ø7/8" (#7)', 8: 'Ø1" (#8)'}


def col(seccion="C40x40", n=8, num=6, **k):
    return {"seccion": seccion, "propuesta": f"{n}{NOMBRE[num]}", **k}


def viga(seccion="V30x50", sup=(4, 6), inf=(2, 6), losa=0.0, **k):
    return {"seccion": seccion, "sup_propuesta": f"{sup[0]}{NOMBRE[sup[1]]}",
            "inf_propuesta": f"{inf[0]}{NOMBRE[inf[1]]}", "As_losa_cm2": losa, **k}


def curva(c, b, h, capas, fc, fy):
    """(P, M) en N y N·mm de una sección b×h, con M a media altura; `capas` = [(mm, mm²)]."""
    a = min((0.85 if fc <= 28 else max(0.65, 0.85 - 0.05 * (fc - 28) / 7)) * c, h)
    P = 0.85 * fc * a * b
    M = P * (h - a) / 2
    for d, As in capas:
        fs = 200_000 * 0.003 * (c - d) / c
        fs = math.copysign(min(abs(fs), fy), fs) - (0.85 * fc if d < a else 0)
        P, M = P + As * fs, M + As * fs * (h / 2 - d)
    return P, M


def momento(P, b, h, capas, fc, fy):
    """Momento en N·mm con la carga P en N, por bisección sobre `curva`."""
    lo, hi = 1e-3, 1e6
    for _ in range(60):
        c = math.sqrt(lo * hi)
        lo, hi = (c, hi) if curva(c, b, h, capas, fc, fy)[0] < P else (lo, c)
    return curva(hi, b, h, capas, fc, fy)[1]


class TestMomentoNominal(unittest.TestCase):
    """C.10.2: deformaciones planas, εcu = 0.003 y bloque rectangular."""
    C40 = [(0.40, 0.40)], [(0.05905, 8.52), (0.20, 5.68), (0.34095, 8.52)]        # 8 #6

    def test_viga_con_una_sola_capa(self):
        """As·fy·(d − a/2), la de siempre."""
        for As, fc in ((8.0, 21.0), (15.0, 28.0), (20.0, 35.0)):
            a = As * 42 / (0.85 * fc * 1000 * 0.30)
            self.assertAlmostEqual(nudos.momento_nominal(0, [(0.30, 0.50)], [(0.44, As)], fc, 420),
                                   As * 42 * (0.44 - a / 2), 5)

    def test_viga_con_acero_en_las_dos_caras(self):
        """V30x50 con 4 #6 en tracción y 2 #6 en compresión, que no fluyen. A mano, con la
        ecuación de segundo grado en c: 0.85·fc·b·0.85c + As'·(600(1 − 60/c) − 0.85·fc) = As·fy."""
        A, Ac = 4 * 284, 2 * 284
        q = 0.85 * 21 * 300 * 0.85
        k = Ac * (600 - 0.85 * 21) - A * 420
        c = (-k + math.sqrt(k * k + 4 * q * Ac * 600 * 60)) / (2 * q)
        self.assertAlmostEqual(c, 85.0, 1)
        M = q * c * (440 - 0.425 * c) + Ac * (600 * (1 - 60 / c) - 0.85 * 21) * 380
        self.assertAlmostEqual(nudos.momento_nominal(0, [(0.3, 0.5)], [(0.06, 5.68), (0.44, 11.36)],
                                                     21, 420), M / 1e6, 4)
        self.assertAlmostEqual(M / 1e6, 190.5, 1)

    def test_punto_balanceado_a_mano(self):
        """C40x40 con 8 #6, f'c 21: cb = 0.003/0.0051·340.95 = 200.56 mm; el concreto pone
        1217.2 kN, la capa de arriba 342.6, la del medio 0.9 y la de abajo −357.8."""
        self.assertAlmostEqual(nudos.momento_nominal(1202.93, *self.C40, 21, 420), 238.42, 1)

    def test_compresion_y_traccion_puras(self):
        """En los dos extremos de la curva no queda momento."""
        As = 22.72
        P0 = 0.85 * 21 * (1600 - As) / 10 + As * 42
        self.assertAlmostEqual(nudos.momento_nominal(P0 * (1 - 1e-7), *self.C40, 21, 420), 0, 1)
        self.assertAlmostEqual(nudos.momento_nominal(-As * 42, *self.C40, 21, 420), 0, 1)
        for P in (P0 * 1.01, -As * 42 * 1.01):
            with self.assertRaisesRegex(ValueError, "aguanta entre"):
                nudos.momento_nominal(P, *self.C40, 21, 420)

    def test_ala_comprimida(self):
        """Si el bloque queda en el ala, es una viga del ancho del ala. Si baja al alma, las
        dos partes a mano."""
        ala = [(1.2, 0.10), (0.30, 0.40)]
        self.assertAlmostEqual(nudos.momento_nominal(0, ala, [(0.44, 20)], 21, 420),
                               nudos.momento_nominal(0, [(1.2, 0.5)], [(0.44, 20)], 21, 420), 6)
        ala = [(0.6, 0.05), (0.30, 0.45)]
        T, C1 = 2000 * 420, 0.85 * 21 * 600 * 50
        a = (T - C1) / (0.85 * 21 * 300)
        self.assertAlmostEqual(nudos.momento_nominal(0, ala, [(0.44, 20)], 21, 420),
                               (C1 * (440 - 25) + (T - C1) * (440 - 50 - a / 2)) / 1e6, 4)

    def test_contra_la_otra_cuenta(self):
        """200 columnas al azar, con carga axial de tracción a compresión alta."""
        random.seed(1)
        for _ in range(200):
            b, h, fc = random.randint(30, 70) * 10, random.randint(30, 90) * 10, random.uniform(21, 45)
            n = random.randint(2, 6)
            capas = [(60 + i * (h - 120) / (n - 1), random.uniform(400, 2500)) for i in range(n)]
            As = sum(a for _, a in capas)
            fy = random.choice((420, 525))
            P = random.uniform(-0.8 * As * fy, 0.7 * 0.85 * fc * b * h)
            esta = nudos.momento_nominal(P / 1e3, [(b / 1e3, h / 1e3)],
                                         [(d / 1e3, a / 1e2) for d, a in capas], fc, fy)
            otra = momento(P, b, h, capas, fc, fy) / 1e6
            # el salto al descontar el concreto de una capa que entra al bloque
            salto = 0.85 * fc * max(a for _, a in capas) * h / 2 / 1e6
            self.assertAlmostEqual(esta, otra, delta=max(0.002 * abs(otra), salto) + 0.05)

    def test_datos_en_otra_unidad(self):
        with self.assertRaises(ValueError):
            nudos.momento_nominal(0, [(0.3, 0.5)], [(0.44, 10)], 210, 4200)


class TestLaColumna(unittest.TestCase):
    def test_capas_de_las_dos_direcciones(self):
        """C40x60 con 12 #6, 3 en cada cara corta y 5 en cada larga."""
        x, y = (nudos._columna(col("C40x60", 12, n_b=3, n_h=5), d) for d in "xy")
        self.assertEqual([round(a, 2) for _, a in x["capas"]], [14.2, 5.68, 14.2])
        self.assertEqual([round(a, 2) for _, a in y["capas"]], [8.52, 5.68, 5.68, 5.68, 8.52])
        self.assertAlmostEqual(y["capas"][0][0], 0.05905)               # 4 + 0.95 + 1.91/2 cm
        self.assertAlmostEqual(y["capas"][-1][0], 0.60 - 0.05905)
        self.assertEqual((x["prof"], x["ancho"], y["prof"], y["ancho"]), (40, 60, 60, 40))

    def test_reparto_parejo(self):
        for n, b, h, va in ((4, 30, 30, (2, 2)), (8, 40, 40, (3, 3)), (12, 40, 60, (3, 5)),
                            (12, 60, 40, (5, 3)), (10, 30, 70, (3, 4)), (6, 30, 40, (2, 3))):
            self.assertEqual(nudos.repartir_barras(n, b, h), va)
        for n in (2, 7):
            with self.assertRaisesRegex(ValueError, "de a pares"):
                nudos.repartir_barras(n, 40, 40)

    def test_lo_que_no_se_entiende(self):
        bien = viga()
        for fila, texto in ((col(n_b=4, n_h=3), "no se reparten"), (col("columna"), "sección"),
                            ({"seccion": "C40x40", "propuesta": "8 #6"}, "barras"),
                            (col(n=1), "barras"), (col(num=8) | {"propuesta": '8Ø1 3/8" (#11)'}, "barras")):
            with self.assertRaisesRegex(ValueError, texto):
                nudos.revisar_nudo(fila, bien, bien, 500, fc=21, fy=420)
        with self.assertRaisesRegex(ValueError, "No se entienden las barras"):       # van dos o más
            nudos.revisar_nudo(col(), viga(inf=(1, 6)), None, 500, fc=21, fy=420)
        with self.assertRaisesRegex(ValueError, "ninguna viga"):
            nudos.revisar_nudo(col(), None, None, 500, fc=21, fy=420)
        with self.assertRaisesRegex(ValueError, "dirección"):
            nudos.revisar_nudo(col(), bien, bien, 500, fc=21, fy=420, direccion="z")


class TestColumnaFuerte(unittest.TestCase):
    """C.21.6.2.2 y C.21.3.6.2: ΣMnc ≥ 1.2·ΣMnb."""

    def revisar(self, c=None, izq=None, der=None, Pu=600, Pu_sup=400, **k):
        k = {"fc": 21, "fy": 420, **k}
        return nudos.revisar_nudo(c or col("C40x40", 12), izq, der, Pu, Pu_sup, **k)

    def test_a_mano(self):
        """Las dos columnas y las dos vigas, en N y mm."""
        r = self.revisar(izq=viga(), der=viga())
        capas = [(59.05, 4 * 284), (59.05 + 281.9 / 3, 568), (59.05 + 563.8 / 3, 568), (340.95, 1136)]
        Mc = [momento(P * 1e3, 400, 400, capas, 21, 420) / 1e6 for P in (400, 600)]
        neg = momento(0, 300, 500, [(60, 568), (440, 1136)], 21, 420) / 1e6
        pos = momento(0, 300, 500, [(60, 1136), (440, 568)], 21, 420) / 1e6
        for esta, otra in zip((*r["Mnc_kNm"], r["Mnb_kNm"]), (*Mc, neg + pos)):
            self.assertAlmostEqual(esta, otra, delta=0.5)
        self.assertAlmostEqual(r["razon"], sum(Mc) / (neg + pos), 2)

    def test_el_limite_es_1_2(self):
        """La misma columna con más y más losa: deja de cumplir justo al bajar de 1.2."""
        vistos = set()
        for losa in range(0, 20):
            r = self.revisar(izq=viga(losa=losa), der=viga(losa=losa))
            self.assertEqual("columna fuerte" in r["no_cumple"], r["razon"] < 1.2, msg=losa)
            vistos.add(r["razon"] < 1.2)
        self.assertEqual(vistos, {True, False})

    def test_manda_el_peor_de_los_dos_sentidos(self):
        """Una viga con mucho arriba y la otra con mucho abajo: juntas en un solo sentido."""
        fuerte, floja = viga(sup=(6, 7), inf=(3, 6)), viga(sup=(3, 5), inf=(2, 5))
        a, b = self.revisar(izq=fuerte, der=floja), self.revisar(izq=floja, der=fuerte)
        self.assertEqual(a["Mnb_kNm"], b["Mnb_kNm"])
        solo = [self.revisar(izq=v, der=None)["Mnb_kNm"] for v in (fuerte, floja)]
        self.assertLess(a["Mnb_kNm"], sum(solo))                  # las dos no van arriba a la vez
        self.assertGreater(a["Mnb_kNm"], max(solo))

    def test_con_la_carga_axial_que_mas_debilita(self):
        """La menor suele ser la de poca carga, y si pasa del punto balanceado, la de mucha."""
        def Mnc(Pu):
            return self.revisar(izq=viga(), der=viga(), Pu=Pu)["Mnc_kNm"][1]
        self.assertEqual(Mnc((100, 900)), Mnc(100))
        self.assertEqual(Mnc((900, 100)), Mnc(100))
        self.assertEqual(Mnc((900, 2900)), Mnc(2900))
        self.assertLess(Mnc(-200), Mnc(100))                      # y en tracción, menos

    def test_en_la_cubierta_hay_una_sola_columna(self):
        r = self.revisar(izq=viga(), der=viga(), Pu_sup=None)
        self.assertEqual(r["Mnc_kNm"][0], 0)
        self.assertIn("columna fuerte", r["no_cumple"])

    def test_la_columna_de_arriba_puede_ser_otra(self):
        r = self.revisar(izq=viga(), der=viga(), columna_sup=col("C30x30", 8))
        self.assertLess(r["Mnc_kNm"][0], 0.6 * r["Mnc_kNm"][1])

    def test_el_acero_de_la_losa_cuenta_arriba(self):
        """C.21.6.2.2. Sin el dato queda por revisar; con él, se suma."""
        sin = self.revisar(izq=viga(losa=None), der=viga())
        self.assertEqual((sin["falta"], sin["cumple_todo"]), (["acero de la losa"],
                                                              False if sin["no_cumple"] else None))
        grande = self.revisar(col("C60x60", 16), izq=viga(losa=None), der=None)
        self.assertEqual((grande["no_cumple"], grande["falta"], grande["cumple_todo"]),
                         ([], ["acero de la losa"], None))
        cero, diez = (self.revisar(izq=viga(losa=x), der=viga(losa=x)) for x in (0, 10))
        self.assertEqual(cero["falta"], [])
        self.assertEqual(cero["razon"], sin["razon"])
        self.assertGreater(diez["Mnb_kNm"], cero["Mnb_kNm"] + 100)

    def test_el_ala_sube_el_momento_positivo(self):
        a = self.revisar(izq=viga(sup=(2, 5), inf=(5, 7)), der=None)
        b = self.revisar(izq=viga(sup=(2, 5), inf=(5, 7), bf_cm=120, hf_cm=12), der=None)
        self.assertGreater(b["Mnb_kNm"], 1.05 * a["Mnb_kNm"])
        fina, todo = (self.revisar(izq=viga(sup=(2, 5), inf=(5, 7), bf_cm=120, hf_cm=x), der=None)
                      for x in (2, 50))                            # el bloque pasa del ala al alma
        self.assertLess(a["Mnb_kNm"], fina["Mnb_kNm"])
        self.assertLess(fina["Mnb_kNm"], todo["Mnb_kNm"])

    def test_con_poca_carga_axial_en_des_no_se_exige(self):
        """C.21.6.1: solo si Pu no pasa de Ag·f'c/10 en ninguna combinación. Hay que decirlo."""
        limite = 1600 * 21 / 100                                              # 336 kN
        flojo = dict(izq=viga(sup=(6, 7), inf=(4, 7)), der=viga(sup=(6, 7), inf=(4, 7)), Pu=(100, 200),
                     Pu_sup=None)
        self.assertIn("columna fuerte", self.revisar(**flojo)["no_cumple"])
        justo, pasa = (self.revisar(**flojo, Pu_max_kN=limite + x) for x in (0, 1))
        self.assertEqual((justo["exige_razon"], "columna fuerte" in justo["no_cumple"]), (False, False))
        self.assertEqual((pasa["exige_razon"], "columna fuerte" in pasa["no_cumple"]), (True, True))
        dmo = self.revisar(**flojo, Pu_max_kN=10, nivel="DMO")
        self.assertEqual((dmo["exige_razon"], dmo["no_cumple"]), (True, ["columna fuerte"]))

    def test_cada_direccion_con_su_lado(self):
        """En una C30x60 el lado corto es el de X."""
        x, y = (self.revisar(col("C30x60", 12), viga(), viga(), direccion=d) for d in "xy")
        self.assertLess(x["razon"], 0.7 * y["razon"])


class TestCortanteDelNudo(unittest.TestCase):
    """C.21.7.4.1 (Decreto 092 de 2011), en DES."""

    def revisar(self, c=None, izq=None, der=None, Pu=600, Pu_sup=400, **k):
        k = {"fc": 21, "fy": 420, "H_sup_m": 3.0, **k}
        return nudos.revisar_nudo(c or col("C40x40", 12), izq, der, Pu, Pu_sup, **k)

    def test_interior_a_mano(self):
        """4 #6 arriba de un lado y 2 #6 abajo del otro, a 525 MPa: 894.6 kN, menos el cortante
        de la columna, los dos momentos probables entre 3 m."""
        r = self.revisar(izq=viga(), der=viga())
        neg = momento(0, 300, 500, [(60, 568), (440, 1136)], 21, 525)
        pos = momento(0, 300, 500, [(60, 1136), (440, 568)], 21, 525)
        self.assertAlmostEqual(r["V_columna_kN"], (neg + pos) / 3000 / 1000, delta=0.3)
        self.assertAlmostEqual(r["Vj_kN"], 6 * 284 * 525 / 1000 - r["V_columna_kN"], delta=0.2)
        self.assertAlmostEqual(r["phiVn_kN"], 0.85 * 1.2 * math.sqrt(21) * 400 * 400 / 1000, delta=0.1)
        self.assertEqual("cortante del nudo" in r["no_cumple"], r["Vj_kN"] > r["phiVn_kN"])

    def test_la_losa_tambien_tira(self):
        a, b = (self.revisar(izq=viga(losa=x), der=viga(), H_sup_m=None) for x in (0, 5))
        self.assertAlmostEqual(b["Vj_kN"] - a["Vj_kN"], 500 * 525 / 1000, delta=0.2)

    def test_en_la_cubierta_no_ayuda_la_columna(self):
        """Arriba del nudo no hay cortante que restar, ni si no se da la altura del piso."""
        for k in (dict(Pu_sup=None), dict(H_sup_m=None)):
            r = self.revisar(izq=viga(), der=viga(), **k)
            self.assertAlmostEqual(r["Vj_kN"], 6 * 284 * 525 / 1000, delta=0.1)

    def test_de_borde_tira_una_sola(self):
        r = self.revisar(izq=None, der=viga(), H_sup_m=None)
        self.assertAlmostEqual(r["Vj_kN"], 4 * 284 * 525 / 1000, delta=0.1)
        self.assertEqual(r["gamma"], 1.0)

    def test_gamma_segun_las_caras_que_tapan(self):
        """1.7 con las cuatro, 1.2 con tres o con dos opuestas y 1.0 con lo demás."""
        v, t = viga("V30x50"), "V30x50"
        for izq, der, trans, gamma, caras in (
                (v, v, [t, t], 1.7, 4), (v, v, [t], 1.2, 3), (v, None, [t, t], 1.2, 3),
                (v, v, [], 1.2, 2), (v, None, [t], 1.0, 2), (v, None, [], 1.0, 1)):
            r = self.revisar(izq=izq, der=der, transversales=trans)
            self.assertEqual((r["gamma"], r["caras_confinadas"]), (gamma, caras))

    def test_tapar_es_tres_cuartos_de_la_cara(self):
        """Del ancho de la columna y de la altura de la viga más alta."""
        for seccion, caras in (("V30x50", 2), ("V29x50", 0), ("V40x50", 2), ("V60x50", 2)):
            r = self.revisar(izq=viga(seccion), der=viga(seccion))
            self.assertEqual(r["caras_confinadas"], caras, msg=seccion)
        baja = self.revisar(izq=viga("V40x37"), der=viga("V40x50"))              # 37/50 < 0.75
        self.assertEqual((baja["caras_confinadas"], baja["gamma"]), (1, 1.0))
        alta = self.revisar(izq=viga("V40x40"), der=viga("V40x40"), transversales=["V40x60"] * 2)
        self.assertEqual((alta["caras_confinadas"], alta["gamma"]), (2, 1.2))    # 40/60 < 0.75
        ancha = self.revisar(izq=viga("V80x30"), der=viga("V80x30"), transversales=["V40x50"] * 2)
        self.assertEqual(ancha["caras_confinadas"], 2)             # lo que sobra a los lados no tapa

    def test_la_otra_direccion_se_mide_con_el_otro_lado(self):
        """C40x60: V30 tapa tres cuartos del lado de 40 y la mitad del de 60."""
        x, y = (self.revisar(col("C40x60", 12), viga(), viga(), direccion=d,
                             transversales=["V30x50"] * 2) for d in "xy")
        self.assertEqual((x["caras_confinadas"], y["caras_confinadas"]), (2, 2))
        self.assertEqual((x["ancho_efectivo_cm"], y["ancho_efectivo_cm"]), (60, 40))
        for r in (x, y):
            self.assertAlmostEqual(r["phiVn_kN"], 0.85 * 1.2 * math.sqrt(21) * 600 * 400 / 1000, delta=0.1)

    def test_ancho_efectivo(self):
        """El de la columna si la viga es más ancha; si no, el menor entre la viga más el
        fondo del nudo y dos veces la distancia del eje al costado."""
        for c, v, va in (("C40x40", viga("V50x50"), 40), ("C30x80", viga("V25x50"), 55),
                         ("C40x40", viga("V30x50", borde_cm=15), 30),
                         ("C40x40", viga("V30x50", borde_cm=20), 40),
                         ("C40x40", viga("V40x50", borde_cm=15), 40)):
            self.assertAlmostEqual(self.revisar(col(c, 12), v, v)["ancho_efectivo_cm"], va)
        al_filo = self.revisar(izq=viga("V30x50", borde_cm=0), der=None)       # 0 no es «sin dato»
        self.assertEqual((al_filo["ancho_efectivo_cm"], "cortante del nudo" in al_filo["no_cumple"]), (0, True))
        dos = self.revisar(izq=viga("V30x50", borde_cm=15), der=viga("V40x50"))
        self.assertEqual(dos["ancho_efectivo_cm"], 30)

    def test_en_dmo_no_va(self):
        r = self.revisar(izq=viga(), der=viga(), nivel="DMO")
        self.assertNotIn("Vj_kN", r)
        self.assertTrue(set(r["no_cumple"]) <= {"columna fuerte"})


class TestBarrasEnElNudo(unittest.TestCase):
    """C.21.7.2.3 y C.21.7.5.1, en DES."""

    def revisar(self, c, izq, der, fc=21):
        r = nudos.revisar_nudo(c, izq, der, 600, 400, fc=fc, fy=420)
        return r["barras_pasan"], r["pide_barra_cm"], r["hay_barra_cm"], \
            "barras de la viga en el nudo" not in r["no_cumple"]

    def test_si_pasan_veinte_diametros(self):
        c = col("C40x40", 12)
        for num, pide, ok in ((6, 38.2, True), (7, 44.4, False)):
            for v in (viga(sup=(3, num)), viga(inf=(3, num))):              # la más gruesa, de cualquier cara
                self.assertEqual(self.revisar(c, v, viga(sup=(3, 4), inf=(2, 4))),
                                 (True, pide, 40.0, ok) if num == 7 or v["sup_propuesta"][0] == "3" else
                                 (True, 38.2, 40.0, True))

    def test_si_terminan_el_gancho_hasta_el_fondo_del_nucleo(self):
        """420·db/(5.4·√21): 32.4 cm una #6 y 37.7 una #7. En una de 40 hay 40 − 4 − 0.95."""
        c = col("C40x40", 12)
        for num, pide, ok in ((5, 27.0, True), (6, 32.4, True), (7, 37.7, False)):
            v = viga(sup=(3, num), inf=(2, 4))
            for izq, der in ((v, None), (None, v)):
                self.assertEqual(self.revisar(c, izq, der), (False, pide, 35.05, ok))

    def test_minimos_del_gancho(self):
        """8 diámetros y 15 cm, aunque la ecuación dé menos."""
        self.assertEqual(self.revisar(col("C40x40", 12), viga(sup=(3, 4), inf=(2, 4)), None, 70)[1], 15.0)

    def test_con_estribo_de_media_el_gancho_tiene_menos(self):
        c = col("C40x40", 12, estribo=4)
        self.assertEqual(self.revisar(c, viga(), None)[2], 34.73)

    def test_cuenta_el_lado_paralelo_a_la_viga(self):
        for d, hay in (("x", 30.0), ("y", 60.0)):
            r = nudos.revisar_nudo(col("C30x60", 12), viga(), viga(), 600, 400, fc=21, fy=420, direccion=d)
            self.assertEqual(r["hay_barra_cm"], hay)


class TestCortanteDeLaColumna(unittest.TestCase):
    """C.21.6.5 en DES y C.21.3.3.2 en DMO (Decreto 092 de 2011)."""
    CAPAS = [(59.05, 1136), (59.05 + 281.9 / 3, 568), (59.05 + 563.8 / 3, 568), (340.95, 1136)]

    def cortante(self, Pu, L=2.5, **k):
        k = {"fc": 21, "fy": 420, **k}
        return nudos.cortante_columna(col("C40x40", 12), L, Pu, **k)

    def mayor(self, P1, P2, fy):
        """El mayor momento del rango, probando 60 cargas (kN·m)."""
        return max(momento((P1 + i * (P2 - P1) / 59) * 1e3, 400, 400, self.CAPAS, 21, fy)
                   for i in range(60)) / 1e6

    def test_des_con_los_momentos_probables(self):
        r = self.cortante(600)
        M = momento(600e3, 400, 400, self.CAPAS, 21, 525) / 1e6
        self.assertAlmostEqual(r["M_columna_kNm"], M, delta=0.3)
        self.assertAlmostEqual(r["Ve_kN"], 2 * M / 2.5, delta=0.3)

    def test_manda_la_carga_axial_que_da_el_mayor_momento(self):
        """El rango pasa por la carga balanceada: el máximo está adentro, no en una punta."""
        r = self.cortante((300, 2300))
        puntas = [self.cortante(P)["M_columna_kNm"] for P in (300, 2300)]
        self.assertGreater(r["M_columna_kNm"], max(puntas) + 5)
        self.assertAlmostEqual(r["M_columna_kNm"], self.mayor(300, 2300, 525), delta=0.5)

    def test_las_vigas_ponen_tope_en_cada_extremo(self):
        libre = self.cortante(600)
        M = libre["M_columna_kNm"]
        for topes, suma in (((100, None), 100 + M), ((None, 100), 100 + M), ((100, 80), 180),
                            ((9999, 9999), 2 * M)):
            self.assertAlmostEqual(self.cortante(600, M_vigas_kNm=topes)["V_capacidad_kN"], suma / 2.5,
                                   delta=0.1)

    def test_nunca_menos_que_el_analisis(self):
        r = self.cortante(600, M_vigas_kNm=(50, 50), Vu_kN=-90)
        self.assertEqual((r["V_capacidad_kN"], r["Ve_kN"]), (40.0, 90.0))

    def test_el_concreto_no_cuenta_con_poca_carga_axial(self):
        """C.21.6.5.2: el sismo pone la mitad o más, y Pu < Ag·f'c/20 = 168 kN."""
        self.assertEqual(self.cortante(167.9)["Vc_kN"], 0)
        self.assertGreater(self.cortante(168.1)["Vc_kN"], 100)
        self.assertEqual(self.cortante((100, 900))["Vc_kN"], 0)                 # con la menor
        mitad = dict(M_vigas_kNm=(50, 50))                                       # 40 kN
        self.assertEqual(self.cortante(100, Vu_kN=80, **mitad)["Vc_kN"], 0)
        self.assertGreater(self.cortante(100, Vu_kN=80.1, **mitad)["Vc_kN"], 100)

    def test_vc_con_la_carga_axial(self):
        """C.11.2.1.2, y con tracción C.11.2.2.3."""
        base = 0.17 * math.sqrt(21) * 400 * 340.95 / 1000
        self.assertAlmostEqual(self.cortante(600)["Vc_kN"], base * (1 + 600e3 / 160000 / 14), delta=0.1)
        t = self.cortante(-200, M_vigas_kNm=(20, 20), Vu_kN=90)
        self.assertAlmostEqual(t["Vc_kN"], base * (1 - 0.29 * 200e3 / 160000), delta=0.1)
        self.assertEqual(self.cortante(-700, M_vigas_kNm=(5, 5), Vu_kN=90)["Vc_kN"], 0)

    def test_dmo_con_los_nominales_o_con_omega(self):
        r = self.cortante(600, nivel="DMO")
        M = momento(600e3, 400, 400, self.CAPAS, 21, 420) / 1e6
        self.assertAlmostEqual(r["Ve_kN"], 2 * M / 2.5, delta=0.3)
        for V, va in ((100, 100), (9999, r["Ve_kN"])):
            self.assertEqual(self.cortante(600, nivel="DMO", V_omega_kN=V)["Ve_kN"], va)
        self.assertEqual(self.cortante(600, nivel="DMO", V_omega_kN=60, Vu_kN=80)["Ve_kN"], 80)
        self.assertEqual(self.cortante(600, V_omega_kN=100)["Ve_kN"], self.cortante(600)["Ve_kN"])   # DES
        tope = self.cortante(600, nivel="DMO", M_vigas_kNm=(1, 1))
        self.assertEqual(tope["Ve_kN"], r["Ve_kN"])                              # el tope es de DES
        self.assertGreater(self.cortante(100, nivel="DMO")["Vc_kN"], 100)

    def test_phi_si_queda_mas_debil_a_cortante_que_a_flexion(self):
        """C.9.3.4(a): con el tope de las vigas, o con Ω0 en DMO, Vn puede no llegar al cortante
        de los momentos nominales de la columna. Ahí φ = 0.60."""
        V_Mn = 2 * momento(100e3, 400, 400, self.CAPAS, 21, 420) / 1e6 / 1.2
        for nivel, como in (("DES", lambda V: dict(M_vigas_kNm=(0.6 * V, 0.6 * V))),
                            ("DMO", lambda V: dict(V_omega_kN=V))):
            for V, Vn, phi in ((0.55 * V_Mn, 0.55 * V_Mn / 0.60, 0.60), (0.70 * V_Mn, V_Mn, 0.75),
                               (0.80 * V_Mn, 0.80 * V_Mn / 0.75, 0.75)):
                r = self.cortante(100, L=1.2, nivel=nivel, **como(V))
                self.assertAlmostEqual(r["Ve_kN"], V, delta=0.1)
                self.assertAlmostEqual(r["Vs_kN"] + r["Vc_kN"], Vn, delta=0.4)
                self.assertEqual(r["phi"], phi)
        libre = self.cortante(100, L=1.2)
        self.assertEqual(libre["phi"], 0.75)
        self.assertAlmostEqual(libre["Vs_kN"], libre["Ve_kN"] / 0.75, delta=0.1)

    def test_el_estribo_que_pide(self):
        """Ve/φ − Vc, con fyt hasta 420."""
        r = self.cortante(600, L=1.5)
        Vs = r["Ve_kN"] / 0.75 - r["Vc_kN"]
        self.assertAlmostEqual(r["Av_m2m"], Vs / (420 * 340.95), 5)
        self.assertAlmostEqual(self.cortante(600, L=1.5, fyt=240)["Av_m2m"], Vs / (240 * 340.95), 5)
        self.assertEqual(self.cortante(600, L=1.5, fyt=500)["Av_m2m"], r["Av_m2m"])

    def test_si_la_seccion_no_da(self):
        """Tope de Vs: 0.66·√f'c·b·d = 412 kN."""
        vistos = set()
        for i in range(8, 26):
            r = self.cortante(600, L=i / 10)
            self.assertEqual(r["cumple_seccion"], r["Vs_kN"] <= 0.66 * math.sqrt(21) * 0.4 * 340.95)
            vistos.add(r["cumple_seccion"])
        self.assertEqual(vistos, {True, False})

    def test_un_largo_que_no_es(self):
        for L in (0, -1, float("nan")):
            with self.assertRaisesRegex(ValueError, "mayor que 0"):
                self.cortante(600, L=L)


class TestEstribosDelNudo(unittest.TestCase):
    """C.21.7.3. El peso de los estribos de la columna es el de la altura libre: los del nudo, un
    20 % más, no estaban en ningún lado.

    C40x40 con 8 #6 y f'c 28, 3×3 ramas de Ø3/8", a mano: núcleo de 32 cm y Ash/(s·bc) =
    0.3·(1600/1024 − 1)·28/420 = 0.01125, así que s = 3·0.71/(32·0.01125) = 5.92 cm. Un juego son el
    estribo, 1.43 m, y dos ganchos de 0.47 m: 1.32 kg."""

    def nudo(self, x, y, c=None, **k):
        return nudos.estribos_nudo(c or col(), x, y, **{"fc": 28, "fyt": 420, **k})

    def test_los_de_lo_seguidos(self):
        r = self.nudo(["V30x50"], ["V30x50"])
        self.assertEqual((r["s_cm"], r["juegos"], r["mitad"]), (5.0, 10, False))
        self.assertAlmostEqual(r["kg"], 10 * (1.43 + 2 * 0.47) * 0.557, delta=0.05)
        self.assertIn("@5 en 50 cm", r["texto"])

    def test_la_mitad_con_vigas_en_los_cuatro_lados(self):
        """Dos veces 5.92 son 11.8: cada 10 cm. Con f'c 24, dos veces 6.90: cada 12.5, aunque en ℓo
        vayan cada 5."""
        r = self.nudo(["V30x50"] * 2, ["V30x50"] * 2)
        self.assertEqual((r["s_cm"], r["juegos"], r["mitad"]), (10.0, 5, True))
        self.assertEqual(self.nudo(["V30x50"] * 2, ["V30x50"] * 2, fc=24)["s_cm"], 12.5)

    def test_los_ganchos_dependen_de_las_barras(self):
        """Con 4 barras no hay dónde enganchar: un juego es solo el estribo."""
        self.assertAlmostEqual(self.nudo(["V30x50"], [], col(n=4, num=8))["kg"], 10 * 1.43 * 0.557, delta=0.05)

    def test_cuando_no_alcanza_para_la_mitad(self):
        """Falta un lado, o una viga no llega a tres cuartos del ancho, o es DMO."""
        x4 = ["V30x50"] * 2
        for x, y, k in ((x4, x4[:1], {}), (x4[:1], x4, {}), (["V30x50", "V29x50"], x4, {}),
                        (x4, ["V30x50", "V29x50"], {}), (x4, x4, {"nivel": "DMO"})):
            self.assertFalse(self.nudo(x, y, **k)["mitad"])
        angosta = col("C40x30", 8)                  # las de X tapan el lado de 30 y las de Y, el de 40
        self.assertTrue(self.nudo(["V25x50"] * 2, x4, angosta)["mitad"])
        self.assertFalse(self.nudo(x4, ["V25x50"] * 2, angosta)["mitad"])

    def test_no_pasa_de_15_cm(self):
        """C70x70 con 24 #6 y f'c 21, 4×4 ramas: 0.3·(4900/3844 − 1) = 0.082, así que manda 0.09 y
        s = 4·0.71/(62·0.0045) = 10.2 cm. Para la mitad serían 20."""
        x4 = ["V55x50"] * 2
        self.assertEqual(self.nudo(x4, x4, col("C70x70", 24), fc=21)["s_cm"], 15.0)

    def test_vigas_de_distinta_altura(self):
        """La mitad va solo en la altura de la más baja (C.21.7.3.2): 4 juegos cada 10 y 4 cada 5."""
        r = self.nudo(["V30x60"] * 2, ["V30x40"] * 2)
        self.assertEqual(r["juegos"], 4 + 4)
        self.assertIn("@10 en 40 cm de nudo y @5 en los otros 20", r["texto"])
        self.assertEqual(self.nudo(["V30x60"], ["V30x40"])["juegos"], 12)

    def test_en_dmo_los_de_lo(self):
        c = col()
        lo = despiece.estribos_columna(0, 40, 40, 1.91, 3.0, fc=28, n_long=8, nivel="DMO")
        self.assertEqual(self.nudo(["V30x50"], [], c, nivel="DMO")["s_cm"], lo["s_conf_cm"])

    def test_con_estribo_de_media(self):
        tres, cuatro = (self.nudo(["V30x50"], [], col(estribo=e)) for e in (3, 4))
        self.assertIn('Ø1/2" (#4)', cuatro["texto"])
        self.assertGreater(cuatro["s_cm"], tres["s_cm"])

    def test_entran_las_filas_del_despiece_y_su_resumen(self):
        c = despiece.procesar_columnas([{"seccion": "C40x40", "L": 2.5, "As_pmm_m2": 20e-4}], fc=28)[0]
        r = self.nudo([viga()], [viga()], c)
        self.assertEqual(r, self.nudo(["V30x50"], ["V30x50"], c))
        sin, con = (despiece.resumen_acero([f], [], fc=28, fy=420)["total_kg"]
                    for f in (c, {**c, "kg_estribos_nudo": r["kg"]}))
        self.assertAlmostEqual(con - sin, r["kg"], delta=0.11)
        with self.assertRaisesRegex(ValueError, "ninguna viga"):
            self.nudo([], [], c)


class TestHuecosDeLaTabla(unittest.TestCase):
    """Las filas suelen venir de una tabla: lo que falta llega como NaN."""
    NAN = float("nan")

    def test_en_las_vigas_es_como_no_tener_el_dato(self):
        hueco = viga(losa=self.NAN, bf_cm=self.NAN, hf_cm=self.NAN, borde_cm=self.NAN)
        a, b = (nudos.revisar_nudo(col("C60x60", 16), v, v, 600, 400, fc=21, fy=420)
                for v in (hueco, viga(losa=None)))
        self.assertEqual(a, b)
        self.assertEqual(a["falta"], ["acero de la losa"])
        with self.assertRaisesRegex(ValueError, "As_losa_cm2 = -3"):
            nudos.revisar_nudo(col(), viga(losa=-3.0), None, 600, 400, fc=21, fy=420)

    def test_en_los_cortantes_no(self):
        for k in (dict(Vu_kN=self.NAN), dict(V_omega_kN=self.NAN), dict(M_vigas_kNm=(self.NAN, None)),
                  dict(M_vigas_kNm=(None, self.NAN))):
            with self.assertRaisesRegex(ValueError, "hace falta un número"):
                nudos.cortante_columna(col("C40x40", 12), 2.5, 600, fc=21, fy=420, **k)

    def test_la_gravedad_de_la_viga_des(self):
        """`Vg_kN` en NaN es no tenerla: va el camino del lado seguro."""
        fila = {"seccion": "V30x50", "L": 4.0, "As_top_m2": 12e-4, "As_bot_m2": 7e-4, "Av_m2m": 9e-4}
        sin, hueco = (despiece.procesar_vigas([f], fc=21, fy=420)[0]["Av_diseno_m2m"]
                      for f in (fila, {**fila, "Vg_kN": self.NAN}))
        self.assertEqual(sin, hueco)


class TestConElDespiece(unittest.TestCase):
    """De punta a punta: las filas de `despiece` entran tal cual."""

    def test_columna_vigas_nudo_y_estribos(self):
        c = despiece.procesar_columnas([{"seccion": "C50x50", "L": 2.7, "As_pmm_m2": 30e-4}],
                                       fc=28, fyt=420)[0]
        v = despiece.procesar_vigas([{"seccion": "V35x50", "L": 5.5, "As_top_m2": 11e-4,
                                      "As_bot_m2": 6e-4, "As_losa_cm2": 4.0}], fc=28, fy=420)[0]
        r = nudos.revisar_nudo(c, v, v, (500, 1500), (400, 1200), fc=28, fy=420, H_sup_m=3.2)
        self.assertEqual((r["no_cumple"], r["falta"], r["cumple_todo"]), ([], [], True))
        q = nudos.cortante_columna(c, 2.7, (500, 1500), fc=28, fy=420, M_vigas_kNm=(r["Mpr_vigas_kNm"] / 2,) * 2)
        self.assertTrue(q["cumple_seccion"])
        otra = despiece.procesar_columnas([{**c, "Av_m2m": q["Av_m2m"]}], fc=28, fyt=420)[0]
        self.assertTrue(otra["cumple_cortante"])

    def test_el_area_de_las_barras_es_la_del_despiece(self):
        for num, (area, db) in nudos.BARRA.items():
            self.assertAlmostEqual(area * 100, AREA[num])
            self.assertAlmostEqual(db * 10, DIAM[num])
        self.assertEqual(set(nudos.BARRA), set(AREA))


if __name__ == "__main__":
    unittest.main()
