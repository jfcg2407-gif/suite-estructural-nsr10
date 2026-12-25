"""
Pruebas de engine/cabezal_pilotes.py.

Las cifras de referencia salen de `Capacidad Portante de Pilotes CHH BARCELONA`,
una hoja profesional de terceros que vive en un proyecto privado — por eso los
valores están INLINE acá. Se aceptaron después de reproducir la relación POR
FUERA del Excel: Qs = π·D·Σ(fs·ΔL) con fs = c reproduce cuatro columnas de la
hoja con error < 1e-06.

La otra hoja del banco, PILOTES HINCADOS, quedó FUERA de acá a propósito: su
estrato 1 no sigue el método α que ella misma declara (αu·su daría 13.15 y la
hoja pone 8.16), y fijar eso como test sería fijar un error ajeno.
"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import cabezal_pilotes as CP
from engine.cabezal_pilotes import (FS_LIMITE, acero_cabezal, beta_desde_phi,
                                     borde_minimo, capacidad_pilote,
                                     capacidad_pilote_mixto,
                                     cortante_una_direccion, eficiencia_grupo,
                                     esfuerzo_efectivo, friccion_alfa,
                                     friccion_beta, malla_rectangular,
                                     momento_cara_columna, nq_meyerhof,
                                     punta_cohesivo, punta_granular,
                                     punzonamiento_cabezal, reparto_cargas,
                                     bloque_traccion_grupo, traccion_pilote,
                                     verificar_cabezal, verificar_traccion)
from engine.memoria import memoria_cabezal

# Estratos de la hoja CHH BARCELONA
ESTRATO_1 = {"c": 1.300, "espesor": 2.0}
ESTRATO_2 = {"c": 3.125, "espesor": 1.0}


class TestCalibracionCHH(unittest.TestCase):
    """Regresión 1:1 contra la hoja, con α = 1 (que es lo que ella usa)."""

    def test_suma_fs_dl_primer_estrato(self):
        r = friccion_alfa([ESTRATO_1], D=0.30, alfa=1.0)
        self.assertAlmostEqual(r["suma_fs_dl"], 2.6, places=9)

    def test_qs_barrido_de_diametros(self):
        for D, hoja in ((0.30, 2.450442), (0.60, 4.900885), (1.20, 9.801769)):
            q = friccion_alfa([ESTRATO_1], D=D, alfa=1.0)["Qs"]
            self.assertAlmostEqual(q, hoja, places=5, msg=f"D={D}")

    def test_acumula_por_estrato(self):
        """Sfsi(z=3) = 2.6 + 3.125·1.0 = 5.725, y de ahí Qs."""
        r = friccion_alfa([ESTRATO_1, ESTRATO_2], D=0.30, alfa=1.0)
        self.assertAlmostEqual(r["suma_fs_dl"], 5.725, places=9)
        self.assertAlmostEqual(r["Qs"], 5.395686, places=5)

    def test_alfa_uno_es_el_de_la_hoja(self):
        """α<1 NO tiene que coincidir con la hoja: ella usa α=1, que es
        optimista. Si alguien corre con α=0.5 y no cuadra, no es un bug."""
        con_1 = friccion_alfa([ESTRATO_1], D=0.30, alfa=1.0)["Qs"]
        con_05 = friccion_alfa([ESTRATO_1], D=0.30, alfa=0.5)["Qs"]
        self.assertAlmostEqual(con_05, con_1 / 2.0, places=9)


class TestFriccionDeLaNorma(unittest.TestCase):
    """H.4.7.2. Se tomaba toda la resistencia del suelo en la cara del pilote: en una
    arcilla de su = 15 Tn/m² eso da 3.8 veces la fricción que deja la norma."""

    def test_alfa_de_la_norma(self):
        # α = 0.2 + 0.8·exp(0.35 − 2·su/PA) ≤ 1, con PA = 10.332 Tn/m²
        for su, esperado in ((1.3, 1.0), (3.125, 0.819995), (5.0, 0.631286), (10.0, 0.363846), (15.0, 0.262246)):
            self.assertAlmostEqual(CP.alfa_nsr(su), esperado, places=5, msg=su)

    def test_es_el_valor_por_defecto_en_cada_estrato(self):
        r = friccion_alfa([ESTRATO_1, ESTRATO_2], D=0.30)
        self.assertAlmostEqual(r["suma_fs_dl"], 2.6 + 3.125 * 0.819995, places=4)
        self.assertEqual([round(d["alfa"], 3) for d in r["detalle"]], [1.0, 0.82])
        solo = capacidad_pilote([{"su": 10.0, "espesor": 8.0}], D=0.5, su_punta=10.0)
        self.assertAlmostEqual(solo["friccion"]["Qs"], math.pi * 0.5 * 8.0 * 3.63846, places=3)
        mixto = capacidad_pilote_mixto([{"su": 10.0, "espesor": 8.0, "gamma": 1.8}], D=0.5)
        self.assertAlmostEqual(mixto["friccion"]["Qs"], solo["friccion"]["Qs"], places=9)
        self.assertEqual(mixto["friccion"]["detalle"][0]["metodo"], "α=0.364")

    def test_en_arena_dos_tercios_salvo_ensayos(self):
        """H.4.7.2(b): τL = 2/3·τF."""
        self.assertAlmostEqual(beta_desde_phi(30.0), 0.1924501, places=6)
        self.assertAlmostEqual(beta_desde_phi(30.0, interfaz=1.0), 0.2886751, places=6)
        arena = [{"tipo": "granular", "espesor": 6.0, "gamma": 1.8, "phi": 30.0}]
        # σ'v medio 5.4 → 0.19245·5.4·6 m
        self.assertAlmostEqual(friccion_beta(arena, D=0.5)["suma_fs_dl"], 6.235383, places=5)
        self.assertAlmostEqual(friccion_beta(arena, D=0.5, interfaz=1.0)["suma_fs_dl"], 9.353074, places=5)
        for interfaz, suma in ((2.0 / 3.0, 6.235383), (1.0, 9.353074)):
            r = capacidad_pilote_mixto(arena, D=0.5, interfaz=interfaz)
            self.assertAlmostEqual(r["friccion"]["suma_fs_dl"], suma, places=5)
        self.assertAlmostEqual(capacidad_pilote_mixto(arena, D=0.5)["friccion"]["suma_fs_dl"], 6.235383, places=5)


class TestFriccion(unittest.TestCase):

    def test_escala_lineal_con_diametro(self):
        q1 = friccion_alfa([ESTRATO_1], D=0.40)["Qs"]
        q2 = friccion_alfa([ESTRATO_1], D=0.80)["Qs"]
        self.assertAlmostEqual(q2, 2.0 * q1, places=9)

    def test_aportes_suman_el_total(self):
        r = friccion_alfa([ESTRATO_1, ESTRATO_2], D=0.50)
        self.assertAlmostEqual(sum(d["aporte"] for d in r["detalle"]),
                               r["Qs"], places=9)

    def test_acepta_su_o_c(self):
        con_c = friccion_alfa([{"c": 2.0, "espesor": 3.0}], D=0.4)["Qs"]
        con_su = friccion_alfa([{"su": 2.0, "espesor": 3.0}], D=0.4)["Qs"]
        self.assertAlmostEqual(con_c, con_su, places=12)

    def test_entradas_invalidas(self):
        with self.assertRaises(ValueError):
            friccion_alfa([ESTRATO_1], D=0.0)
        with self.assertRaises(ValueError):
            friccion_alfa([], D=0.4)
        with self.assertRaises(ValueError):
            friccion_alfa([{"espesor": 1.0}], D=0.4)


class TestPunta(unittest.TestCase):

    def test_area_y_capacidad(self):
        r = punta_cohesivo(su_punta=5.0, D=0.60)
        self.assertAlmostEqual(r["Ap"], math.pi * 0.36 / 4.0, places=12)
        self.assertAlmostEqual(r["Qp"], 9.0 * 5.0 * r["Ap"], places=12)

    def test_factores_separados(self):
        """Fricción y punta llevan FS distintos a propósito: no se movilizan
        con el mismo asentamiento."""
        r = capacidad_pilote([ESTRATO_1, ESTRATO_2], D=0.5, su_punta=5.0,
                             fs_friccion=2.0, fs_punta=3.0)
        esperado = r["friccion"]["Qs"] / 2.0 + r["punta"]["Qp"] / 3.0
        self.assertAlmostEqual(r["Q_adm"], esperado, places=9)
        self.assertLess(r["Q_adm"], r["Qu"])


class TestEficienciaGrupo(unittest.TestCase):

    def test_pilote_solo_no_pierde_nada(self):
        self.assertEqual(eficiencia_grupo(1, 1, s=1.5, D=0.5)["eficiencia"], 1.0)

    def test_mas_separacion_mejor_eficiencia(self):
        junto = eficiencia_grupo(3, 3, s=1.0, D=0.5)["eficiencia"]
        lejos = eficiencia_grupo(3, 3, s=3.0, D=0.5)["eficiencia"]
        self.assertGreater(lejos, junto)
        self.assertLess(lejos, 1.0)

    def test_marca_separacion_insuficiente(self):
        self.assertFalse(eficiencia_grupo(2, 2, s=1.0, D=0.5)["separacion_suficiente"])
        self.assertTrue(eficiencia_grupo(2, 2, s=1.5, D=0.5)["separacion_suficiente"])

    def test_entradas_invalidas(self):
        with self.assertRaises(ValueError):
            eficiencia_grupo(0, 2, s=1.5, D=0.5)
        with self.assertRaises(ValueError):
            eficiencia_grupo(2, 2, s=0.0, D=0.5)


class TestMallaYReparto(unittest.TestCase):

    def test_malla_centrada_en_el_origen(self):
        pos = malla_rectangular(3, 2, s=1.5)
        self.assertEqual(len(pos), 6)
        self.assertAlmostEqual(sum(x for x, _ in pos), 0.0, places=12)
        self.assertAlmostEqual(sum(y for _, y in pos), 0.0, places=12)

    def test_carga_axial_pura_se_reparte_igual(self):
        pos = malla_rectangular(2, 2, s=1.5)
        r = reparto_cargas(P=100.0, Mx=0.0, My=0.0, posiciones=pos)
        for q in r["cargas"]:
            self.assertAlmostEqual(q, 25.0, places=9)
        self.assertFalse(r["hay_traccion"])

    def test_momento_descarga_un_lado_y_carga_el_otro(self):
        pos = malla_rectangular(2, 1, s=2.0)
        r = reparto_cargas(P=100.0, Mx=0.0, My=40.0, posiciones=pos)
        self.assertAlmostEqual(sum(r["cargas"]), 100.0, places=9)
        self.assertGreater(r["Q_max"], 50.0)
        self.assertLess(r["Q_min"], 50.0)

    def test_detecta_traccion(self):
        pos = malla_rectangular(2, 1, s=2.0)
        r = reparto_cargas(P=10.0, Mx=0.0, My=40.0, posiciones=pos)
        self.assertTrue(r["hay_traccion"])
        self.assertEqual(len(r["traccionados"]), 1)

    def test_sin_pilotes(self):
        with self.assertRaises(ValueError):
            reparto_cargas(P=10.0, Mx=0.0, My=0.0, posiciones=[])

    def test_el_reparto_equilibra_en_cualquier_planta(self):
        """Las cargas de los pilotes tienen que dar P, Mx y My. Con plantas sin
        simetría o con la columna fuera del centro no los daban."""
        plantas = {
            "malla": malla_rectangular(3, 2, 1.5),
            "triángulo": [(0.0, 0.866), (-0.75, -0.433), (0.75, -0.433)],
            "L": [(0.0, 0.0), (1.5, 0.0), (3.0, 0.0), (0.0, 1.5), (0.0, 3.0)],
            "corrida": [(x + 0.4, y - 0.2) for x, y in malla_rectangular(2, 2, 1.5)],
            "en diagonal": [(-1.0, -1.0), (0.0, 0.0), (1.0, 1.0)],
            "la otra diagonal": [(-1.0, 1.0), (0.0, 0.0), (1.0, -1.0)],
        }
        for nombre, pos in plantas.items():
            for P, Mx, My in ((100.0, 0.0, 0.0), (100.0, 12.0, 0.0), (100.0, 0.0, -7.0), (80.0, 9.0, 9.0),
                              (80.0, 9.0, -9.0)):
                if (nombre, Mx) in (("en diagonal", -My), ("la otra diagonal", My)) and Mx \
                        or "diagonal" in nombre and abs(Mx) != abs(My):
                    continue
                q = reparto_cargas(P, Mx, My, pos)["cargas"]
                self.assertAlmostEqual(sum(q), P, places=9, msg=nombre)
                self.assertAlmostEqual(sum(a * y for a, (_, y) in zip(q, pos)), Mx, places=9, msg=nombre)
                self.assertAlmostEqual(sum(a * x for a, (x, _) in zip(q, pos)), My, places=9, msg=nombre)
        # y varían en línea recta: el del medio lleva el promedio de los otros dos
        q = reparto_cargas(100.0, 5.0, 8.0, plantas["L"])["cargas"]
        self.assertAlmostEqual(q[1], (q[0] + q[2]) / 2, places=9)
        self.assertAlmostEqual(q[3], (q[0] + q[4]) / 2, places=9)

    def test_un_momento_que_ningun_pilote_toma_se_rechaza(self):
        """Con los pilotes en una línea, el momento que la hace girar se perdía sin
        aviso: 1×3 con My = 100 daba 100 Tn en cada uno y «cumple»."""
        linea = malla_rectangular(1, 3, 1.5)                                # x = 0
        diagonal = [(-1.0, -1.0), (0.0, 0.0), (1.0, 1.0)]
        for Mx, My, pos in ((0.0, 100.0, linea), (100.0, 0.0, malla_rectangular(3, 1, 1.5)),
                            (50.0, 0.0, diagonal), (0.0, 1.0, [(0.0, 0.0)]), (1.0, 0.0, [(0.0, 0.0)])):
            with self.assertRaises(ValueError, msg=str(pos)) as e:
                reparto_cargas(300.0, Mx, My, pos)
            self.assertIn("momento", str(e.exception))
        self.assertEqual(reparto_cargas(300.0, 0.0, 0.0, linea)["cargas"], [100.0] * 3)
        self.assertEqual(reparto_cargas(300.0, 0.0, 0.0, [(0.0, 0.0)])["cargas"], [300.0])
        # el que va a lo largo de la línea sí: ±Mx/3.0
        for q, esperado in zip(reparto_cargas(300.0, 60.0, 0.0, linea)["cargas"], (80.0, 100.0, 120.0)):
            self.assertAlmostEqual(q, esperado, places=9)
        with self.assertRaises(ValueError):
            verificar_cabezal(P=100.0, Mx=0.0, My=5.0, m=1, n=2, s=1.5, D=0.5, h_cabezal=0.9,
                              fc=210.0, Q_adm_pilote=150.0, c_columna=0.4)


class TestPunzonamiento(unittest.TestCase):

    def test_engrosar_mejora(self):
        delgado = punzonamiento_cabezal(80.0, D=0.5, h_cabezal=0.6, fc=210.0)
        grueso = punzonamiento_cabezal(80.0, D=0.5, h_cabezal=1.0, fc=210.0)
        self.assertGreater(grueso["phiVc"], delgado["phiVc"])
        self.assertLess(grueso["aprovechamiento"], delgado["aprovechamiento"])

    def test_recubrimiento_mayor_que_el_canto(self):
        with self.assertRaises(ValueError):
            punzonamiento_cabezal(80.0, D=0.5, h_cabezal=0.05, fc=210.0)


class TestVerificacionCompleta(unittest.TestCase):

    def _correr(self, **extra):
        base = dict(P=240.0, Mx=0.0, My=0.0, m=2, n=2, s=1.5, D=0.5,
                    h_cabezal=0.9, fc=210.0, Q_adm_pilote=150.0, c_columna=0.5)
        base.update(extra)
        return verificar_cabezal(**base)

    def test_caso_holgado_cumple(self):
        r = self._correr()
        self.assertTrue(r["cumple_todo"])
        self.assertEqual((r["no_cumple"], r["falta"]), ([], []))
        self.assertTrue(r["capacidad"]["cumple"])
        self.assertTrue(r["punzonamiento"]["cumple"])

    def test_eficiencia_castiga_la_capacidad(self):
        """La capacidad admisible del grupo es MENOR que la del pilote solo."""
        r = self._correr()
        self.assertLess(r["Q_adm_efectiva"], r["Q_adm_pilote"])

    def test_pilotes_muy_juntos_no_cumple(self):
        r = self._correr(s=1.0)
        self.assertFalse(r["grupo"]["separacion_suficiente"])
        self.assertFalse(r["cumple_todo"])

    def test_momento_grande_traccion_y_no_cumple(self):
        r = self._correr(P=60.0, My=200.0)
        self.assertTrue(r["reparto"]["hay_traccion"])
        self.assertFalse(r["cumple_todo"])

    def test_estructura_del_resultado(self):
        r = self._correr()
        for k in ("posiciones", "reparto", "grupo", "punzonamiento",
                  "capacidad", "cumple_todo"):
            self.assertIn(k, r)
        self.assertEqual(len(r["posiciones"]), 4)


class TestMomentoCaraColumna(unittest.TestCase):
    """La sección crítica es la cara de la columna (C.15.4.2)."""

    def test_solo_aportan_los_pilotes_de_afuera(self):
        pos = malla_rectangular(2, 1, s=2.0)          # x = ±1.0
        r = momento_cara_columna(pos, [50.0, 50.0], c_columna=0.5, eje="x")
        self.assertEqual(r["n_aportan"], 1)
        # brazo = 1.0 − 0.25 = 0.75  →  Mu = 50 · 0.75, el de UN lado (C.15.4.1)
        self.assertAlmostEqual(r["Mu"], 37.5, places=9)

    def test_gobierna_el_lado_mas_cargado(self):
        """Sumaba los dos lados: 100 · 0.75 en vez de 80 · 0.75."""
        pos = malla_rectangular(2, 2, s=2.0)          # (-1,-1) (-1,1) (1,-1) (1,1)
        for cargas, esperado in (([10.0, 10.0, 40.0, 40.0], 60.0), ([40.0, 40.0, 10.0, 10.0], 60.0)):
            r = momento_cara_columna(pos, cargas, c_columna=0.5, eje="x")
            self.assertAlmostEqual(r["Mu"], esperado, places=9)
            self.assertEqual({p["Q"] for p in r["pilotes_que_aportan"]}, {40.0})
        self.assertAlmostEqual(momento_cara_columna(pos, [10.0, 10.0, 40.0, 40.0], 0.5, "y")["Mu"],
                               37.5, places=9)

    def test_columna_que_cubre_los_pilotes_no_genera_momento(self):
        pos = malla_rectangular(2, 1, s=2.0)
        r = momento_cara_columna(pos, [50.0, 50.0], c_columna=3.0, eje="x")
        self.assertEqual(r["n_aportan"], 0)
        self.assertEqual(r["Mu"], 0.0)

    def test_pilote_traccionado_no_suma(self):
        """Una carga negativa no aporta al momento de flexión del cabezal
        hacia abajo; se ignora en vez de restar."""
        pos = malla_rectangular(2, 1, s=2.0)
        r = momento_cara_columna(pos, [80.0, -10.0], c_columna=0.5, eje="x")
        self.assertEqual(r["n_aportan"], 1)

    def test_eje_invalido(self):
        pos = malla_rectangular(2, 1, s=2.0)
        with self.assertRaises(ValueError):
            momento_cara_columna(pos, [50.0, 50.0], 0.5, eje="z")

    def test_longitudes_desiguales(self):
        with self.assertRaises(ValueError):
            momento_cara_columna([(0.0, 0.0)], [1.0, 2.0], 0.5)


class TestCortanteUnaDireccion(unittest.TestCase):

    def test_pilote_dentro_de_la_seccion_no_aporta(self):
        pos = malla_rectangular(2, 1, s=2.0)          # x = ±1.0
        # sección a c/2 + d = 0.25 + 1.0 = 1.25 > 1.0 → ningún pilote afuera
        r = cortante_una_direccion(pos, [50.0, 50.0], c_columna=0.5, d=1.0,
                                   B_cabezal=2.5, fc=210.0, eje="x", D=0.5)
        self.assertEqual(r["Vu"], 0.0)
        self.assertTrue(r["cumple"])

    def test_pilote_afuera_aporta(self):
        pos = malla_rectangular(2, 1, s=4.0)          # x = ±2.0
        r = cortante_una_direccion(pos, [50.0, 50.0], c_columna=0.5, d=0.5,
                                   B_cabezal=2.5, fc=210.0, eje="x", D=0.5)
        self.assertEqual(r["Vu"], 50.0)               # un solo lado: sumaba los dos
        self.assertAlmostEqual(r["aprovechamiento"], 50.0 / r["phiVc"], places=12)

    def test_pilote_a_caballo_se_interpola(self):
        """C.15.5.4.3. Sección a 0.20 + 0.825 = 1.025 m: el pilote en 1.00 daba cero."""
        def Vu(x, D=0.5, cargas=(100.0, 100.0)):
            return cortante_una_direccion([(x, 0.0), (-x, 0.0)], list(cargas), 0.4, 0.825, 2.5, 210.0, D=D)["Vu"]
        self.assertAlmostEqual(Vu(1.0), 45.0, places=9)        # (1.0 − 1.025 + 0.25) / 0.5
        self.assertAlmostEqual(Vu(1.025), 50.0, places=9)      # en la sección, la mitad
        self.assertAlmostEqual(Vu(1.275), 100.0, places=9)     # a D/2 hacia afuera, toda
        self.assertAlmostEqual(Vu(0.775), 0.0, places=9)       # a D/2 hacia adentro, nada
        self.assertAlmostEqual(Vu(1.5), 100.0, places=9)
        self.assertAlmostEqual(Vu(0.5), 0.0, places=9)
        self.assertAlmostEqual(Vu(1.0, D=1.0), 47.5, places=9)
        self.assertAlmostEqual(Vu(1.0, cargas=(20.0, 80.0)), 36.0, places=9)

    def test_con_los_pilotes_dentro_de_d_queda_el_tope_en_la_cara(self):
        """Un cabezal alto deja la sección a d más allá de los pilotes: Vu = 0 y
        cualquier carga pasaba. CR15.5.4 pide un límite en la cara de la columna."""
        pos = malla_rectangular(2, 2, s=1.5)
        def r(q):
            return cortante_una_direccion(pos, [q] * 4, 0.4, 0.7869, 2.30, 210.0, D=0.5)
        self.assertAlmostEqual(r(100.0)["Vu"], 5.24, places=2)              # 200 · 0.0262
        self.assertAlmostEqual(r(100.0)["phiVc"], 106.784, places=2)
        self.assertAlmostEqual(r(100.0)["Vu_cara"], 200.0, places=9)
        self.assertAlmostEqual(r(100.0)["phiVc_cara"], 213.568, places=2)
        self.assertTrue(r(106.7)["cumple"])
        self.assertFalse(r(106.9)["cumple"])
        self.assertAlmostEqual(r(106.784)["aprovechamiento"], 1.0, places=4)

    def test_d_invalido(self):
        with self.assertRaises(ValueError):
            cortante_una_direccion([(0.0, 0.0)], [10.0], 0.5, d=0.0,
                                   B_cabezal=2.0, fc=210.0, D=0.5)


class TestAceroCabezal(unittest.TestCase):

    def test_momento_cero_manda_el_minimo(self):
        r = acero_cabezal(0.0, B_cabezal=2.5, h_cabezal=0.9, fc=210.0, fy=4200.0)
        self.assertTrue(r["manda_minimo"])
        self.assertEqual(r["As_req_cm2"], r["As_min_cm2"])

    def test_mas_momento_mas_acero(self):
        poco = acero_cabezal(50.0, 2.5, 0.9, 210.0, 4200.0)
        mucho = acero_cabezal(150.0, 2.5, 0.9, 210.0, 4200.0)
        self.assertGreater(mucho["As_req_cm2"], poco["As_req_cm2"])

    def test_reporta_cuantia(self):
        r = acero_cabezal(150.0, 2.5, 0.9, 210.0, 4200.0)
        self.assertIn("rho", r["cuantia"])
        self.assertTrue(r["cuantia"]["seccion_suficiente"])

    def test_recubrimiento_mayor_que_el_canto(self):
        with self.assertRaises(ValueError):
            acero_cabezal(50.0, 2.5, h_cabezal=0.05, fc=210.0, fy=4200.0)

    def test_el_momento_no_cabe_en_la_seccion(self):
        """Pedía −1.144 cm² por flexión, ponía el mínimo y decía «sección suficiente»."""
        r = acero_cabezal(60.0, B_cabezal=0.5, h_cabezal=0.30, fc=210.0, fy=4200.0)
        self.assertEqual(r["As_req_cm2"], math.inf)
        self.assertFalse(r["cuantia"]["seccion_suficiente"])


class TestBordeMinimo(unittest.TestCase):

    def test_dimension_incluye_diametro_y_dos_bordes(self):
        r = borde_minimo(m=2, n=2, s=1.5, D=0.5, borde_libre=0.15)
        self.assertAlmostEqual(r["Bx"], 1.5 + 0.5 + 0.30, places=9)
        self.assertAlmostEqual(r["By"], r["Bx"], places=9)

    def test_un_solo_pilote(self):
        r = borde_minimo(1, 1, s=1.5, D=0.5)
        self.assertAlmostEqual(r["Bx"], 0.5 + 0.30, places=9)

    def test_borde_negativo(self):
        with self.assertRaises(ValueError):
            borde_minimo(2, 2, 1.5, 0.5, borde_libre=-0.1)


class TestCabezalCompleto(unittest.TestCase):
    """Con c_columna se activan flexión y cortante; sin él, solo capacidad."""

    def _correr(self, **extra):
        base = dict(P=240.0, Mx=0.0, My=0.0, m=2, n=2, s=1.5, D=0.5,
                    h_cabezal=0.9, fc=210.0, Q_adm_pilote=150.0)
        base.update(extra)
        return verificar_cabezal(**base)

    def test_sin_columna_no_calcula_flexion(self):
        r = self._correr()
        self.assertNotIn("flexion_x", r)

    def test_sin_columna_no_hay_veredicto(self):
        """Decía «cumple» sin mirar flexión, cortante ni punzonamiento de la columna."""
        r = self._correr()
        self.assertIsNone(r["cumple_todo"])
        self.assertEqual(r["no_cumple"], [])
        self.assertEqual(r["falta"], ["punzonamiento de la columna", "cortante en una dirección", "flexión",
                          "anclaje de la parrilla (C.15.6)"])
        # si algo de lo que sí se miró falla, no cumple
        self.assertIs(self._correr(Q_adm_pilote=50.0)["cumple_todo"], False)

    def test_con_columna_calcula_todo(self):
        r = self._correr(c_columna=0.5)
        for k in ("flexion_x", "flexion_y", "cortante_x", "cortante_y",
                  "momento_x", "momento_y", "geometria"):
            self.assertIn(k, r)

    def test_geometria_da_el_ancho_para_la_flexion(self):
        r = self._correr(c_columna=0.5)
        self.assertGreater(r["geometria"]["Bx"], 0.0)
        # recubrimiento y barra y media de #8: la capa de arriba de la parrilla
        self.assertAlmostEqual(r["flexion_x"]["d"], 0.9 - 0.075 - 1.5 * 0.0254, places=9)
        fina = self._correr(c_columna=0.5, db_cm=1.59)
        for k in ("flexion_x", "flexion_y", "punzonamiento", "punzonamiento_columna", "altura"):
            self.assertAlmostEqual(fina[k]["d"], 0.9 - 0.075 - 1.5 * 0.0159, places=9, msg=k)

    def test_cabezal_delgado_falla_punzonamiento(self):
        r = self._correr(h_cabezal=0.35, c_columna=0.5)
        self.assertFalse(r["punzonamiento"]["cumple"])
        self.assertFalse(r["cumple_todo"])



class TestEsfuerzoEfectivo(unittest.TestCase):
    """El paso que más se equivoca a mano: bajo el nivel freático el suelo
    pesa gamma − gamma_w. Con arena saturada la diferencia ronda el 40 %."""

    def test_sin_agua_es_gamma_por_z(self):
        c = esfuerzo_efectivo([{"espesor": 5.0, "gamma": 1.8}])[0]
        self.assertAlmostEqual(c["sigma_v_base"], 9.0, places=9)
        self.assertAlmostEqual(c["sigma_v_medio"], 4.5, places=9)

    def test_con_agua_descuenta_el_empuje(self):
        c = esfuerzo_efectivo([{"espesor": 5.0, "gamma": 1.8}], 3.0)[0]
        # 3*1.8 + 2*(1.8-1.0) = 7.0
        self.assertAlmostEqual(c["sigma_v_base"], 7.0, places=9)
        self.assertAlmostEqual(c["sumergido_m"], 2.0, places=9)

    def test_nf_dentro_del_estrato(self):
        """El promedio de verdad, no el de las dos puntas: 4 m de 1.8 con el agua a 2 m.
        De 0 a 2 m, 1.8 de promedio; de 2 a 4, (3.6 + 5.2)/2 = 4.4. Daba 2.6 y es 3.1."""
        c = esfuerzo_efectivo([{"espesor": 4.0, "gamma": 1.8}], 2.0)[0]
        self.assertAlmostEqual(c["sigma_v_medio"], 3.1, places=9)
        # partir el estrato en el nivel del agua da lo mismo
        dos = esfuerzo_efectivo([{"espesor": 2.0, "gamma": 1.8}] * 2, 2.0)
        self.assertAlmostEqual(sum(x["sigma_v_medio"] for x in dos) / 2, 3.1, places=9)

    def test_nf_bajo_el_estrato_no_afecta(self):
        seco = esfuerzo_efectivo([{"espesor": 5.0, "gamma": 1.8}])[0]
        con = esfuerzo_efectivo([{"espesor": 5.0, "gamma": 1.8}], 20.0)[0]
        self.assertAlmostEqual(seco["sigma_v_base"], con["sigma_v_base"],
                               places=12)

    def test_acumula_entre_estratos(self):
        capas = esfuerzo_efectivo([{"espesor": 2.0, "gamma": 1.7},
                                   {"espesor": 3.0, "gamma": 1.9}])
        self.assertAlmostEqual(capas[0]["sigma_v_base"], 3.4, places=9)
        self.assertAlmostEqual(capas[1]["sigma_v_base"], 3.4 + 5.7, places=9)

    def test_entradas_invalidas(self):
        with self.assertRaises(ValueError):
            esfuerzo_efectivo([{"espesor": 0.0, "gamma": 1.8}])
        with self.assertRaises(ValueError):
            esfuerzo_efectivo([{"espesor": 1.0}])
        with self.assertRaises(ValueError):
            esfuerzo_efectivo([{"espesor": 1.0, "gamma": 1.8}], -1.0)


class TestParametrosGranulares(unittest.TestCase):

    def test_beta_es_k0_por_tan_phi(self):
        """beta = (1 - sen phi) * 2/3 * tan phi para pilote preexcavado."""
        for phi in (28.0, 30.0, 35.0):
            k0 = 1.0 - math.sin(math.radians(phi))
            esperado = k0 * 2.0 / 3.0 * math.tan(math.radians(phi))
            self.assertAlmostEqual(beta_desde_phi(phi), esperado, places=12)

    def test_hincado_sube_beta(self):
        """El hincado densifica y K sube: va explícito en k0_factor."""
        self.assertGreater(beta_desde_phi(30.0, k0_factor=1.8),
                           beta_desde_phi(30.0, k0_factor=1.0))

    def test_nq_tiende_a_uno_sin_friccion(self):
        self.assertAlmostEqual(nq_meyerhof(0.001), 1.0, places=3)

    def test_nq_de_tabla(self):
        """Nq(30) es 18.4 en las tablas de Meyerhof/Vesic."""
        self.assertAlmostEqual(nq_meyerhof(30.0), 18.4011, places=3)

    def test_nq_crece_con_phi(self):
        self.assertGreater(nq_meyerhof(38.0), nq_meyerhof(30.0))


class TestFriccionBeta(unittest.TestCase):

    ARENA = [{"espesor": 6.0, "gamma": 1.8, "phi": 30.0}]

    def test_qs_es_perimetro_por_suma(self):
        r = friccion_beta(self.ARENA, D=0.5)
        self.assertAlmostEqual(r["Qs"], math.pi * 0.5 * r["suma_fs_dl"],
                               places=9)

    def test_agua_baja_la_friccion(self):
        seco = friccion_beta(self.ARENA, D=0.5)["Qs"]
        mojado = friccion_beta(self.ARENA, D=0.5, profundidad_nf=0.0)["Qs"]
        self.assertLess(mojado, seco)

    def test_tope_de_practica_se_aplica_y_se_reporta(self):
        """Un estrato muy profundo satura fs: no crece indefinidamente."""
        hondo = [{"espesor": 60.0, "gamma": 2.0, "phi": 35.0}]
        con = friccion_beta(hondo, D=0.5, limitar=True)
        sin = friccion_beta(hondo, D=0.5, limitar=False)
        self.assertTrue(con["alguna_topada"])
        self.assertLess(con["Qs"], sin["Qs"])
        for d in con["detalle"]:
            self.assertLessEqual(d["fs"], FS_LIMITE + 1e-9)

    def test_el_tope_va_en_cada_punto_y_no_en_el_promedio(self):
        """β = 0.3997 (φ 40°, K = 2·K₀, 2/3 en la interfaz): fs = 0.7194·z llega a 10 Tn/m² a 13.90 m de los
        30. Media: (10·13.90/2 + 10·16.10)/30 = 7.68; topando el promedio, 10.79, salían 10."""
        capa = [{"espesor": 30.0, "gamma": 1.8, "phi": 40.0}]
        d, = friccion_beta(capa, D=0.5, k0_factor=2.0)["detalle"]
        self.assertAlmostEqual(d["fs"], 7.68, delta=0.01)
        self.assertTrue(d["topado"])

    def test_partir_la_capa_no_cambia_la_friccion(self):
        """Con agua adentro de la capa y topada en parte: igual que en 400 capas finas."""
        for nf in (None, 0.0, 6.0, 25.0):
            for espesor, k in ((8.0, 1.0), (18.0, 2.0), (40.0, 1.5)):
                capas = [{"tipo": "granular", "espesor": espesor, "gamma": 1.9, "phi": 36.0}]
                finas = [{**capas[0], "espesor": espesor / 400}] * 400
                for f in (lambda e: friccion_beta(e, 0.5, nf, k0_factor=k)["Qs"],
                          lambda e: capacidad_pilote_mixto(e, 0.5, nf, k0_factor=k)["friccion"]["Qs"]):
                    self.assertAlmostEqual(f(capas) / f(finas), 1.0, places=4, msg=(nf, espesor, k))
                    self.assertAlmostEqual(f(capas), friccion_beta(capas, 0.5, nf, k0_factor=k)["Qs"], places=6)

    def test_estrato_sin_phi(self):
        with self.assertRaises(ValueError):
            friccion_beta([{"espesor": 3.0, "gamma": 1.8}], D=0.5)


class TestPuntaGranular(unittest.TestCase):

    def test_qp_es_sigma_por_nq(self):
        r = punta_granular(10.0, 30.0, D=0.5, limitar=False)
        self.assertAlmostEqual(r["qp"], 10.0 * nq_meyerhof(30.0), places=9)
        self.assertAlmostEqual(r["Qp"], r["qp"] * r["Ap"], places=9)

    def test_tope_evita_capacidades_irreales(self):
        r = punta_granular(200.0, 40.0, D=0.5, limitar=True)
        self.assertTrue(r["topado"])
        self.assertLess(r["qp"], r["qp_bruto"])


class TestPiloteMixto(unittest.TestCase):
    """Estratigrafías reales casi nunca son de un solo tipo."""

    PERFIL = [
        {"tipo": "cohesivo", "espesor": 4.0, "gamma": 1.7, "su": 3.0},
        {"tipo": "granular", "espesor": 6.0, "gamma": 1.9, "phi": 32.0},
    ]

    def test_usa_cada_metodo_donde_toca(self):
        r = capacidad_pilote_mixto(self.PERFIL, D=0.5, profundidad_nf=2.0)
        metodos = [d["metodo"] for d in r["friccion"]["detalle"]]
        self.assertTrue(metodos[0].startswith("α"))
        self.assertTrue(metodos[1].startswith("β"))

    def test_la_punta_sigue_al_ultimo_estrato(self):
        r = capacidad_pilote_mixto(self.PERFIL, D=0.5)
        self.assertEqual(r["tipo_punta"], "granular")
        self.assertIn("Nq", r["punta"])

        invertido = list(reversed(self.PERFIL))
        r2 = capacidad_pilote_mixto(invertido, D=0.5)
        self.assertEqual(r2["tipo_punta"], "cohesivo")
        self.assertIn("Nc", r2["punta"])

    def test_admisible_menor_que_ultima(self):
        r = capacidad_pilote_mixto(self.PERFIL, D=0.5)
        self.assertLess(r["Q_adm"], r["Qu"])
        self.assertAlmostEqual(
            r["Q_adm"], r["friccion"]["Qs"] / 2.0 + r["punta"]["Qp"] / 3.0,
            places=9)

    def test_tipo_desconocido(self):
        with self.assertRaises(ValueError):
            capacidad_pilote_mixto(
                [{"tipo": "roca", "espesor": 2.0, "gamma": 2.4}], D=0.5)

    def test_coincide_con_alfa_si_todo_es_cohesivo(self):
        """Regresión cruzada: el camino mixto y el camino alfa puro tienen que
        dar la MISMA fricción sobre el mismo perfil."""
        perfil = [{"tipo": "cohesivo", "espesor": 2.0, "gamma": 1.7, "c": 1.3},
                  {"tipo": "cohesivo", "espesor": 1.0, "gamma": 1.7, "c": 3.125}]
        mixto = capacidad_pilote_mixto(perfil, D=0.30)["friccion"]["Qs"]
        puro = friccion_alfa([{"c": 1.3, "espesor": 2.0},
                              {"c": 3.125, "espesor": 1.0}], D=0.30)["Qs"]
        self.assertAlmostEqual(mixto, puro, places=9)

    def test_en_arena_hace_falta_el_peso_de_lo_de_arriba(self):
        """Suponía 1.8 Tn/m³ sin decirlo; una turba pesa 1.1 y σ'v sale de ahí."""
        arena = {"tipo": "granular", "espesor": 6.0, "gamma": 1.9, "phi": 32.0}
        with self.assertRaises(ValueError) as e:
            capacidad_pilote_mixto([{"su": 1.0, "espesor": 4.0}, arena], D=0.5)
        self.assertIn("gamma", str(e.exception))
        capacidad_pilote_mixto([{"su": 1.0, "espesor": 4.0}, {"su": 3.0, "espesor": 6.0}], D=0.5)     # sin arena da igual



class TestTraccionPilote(unittest.TestCase):
    """Al levantar, la punta no aporta y el peso propio sí. Es al revés que en
    compresión y es donde se equivoca el que copia la fórmula."""

    def test_qu_es_friccion_reducida_mas_peso(self):
        r = traccion_pilote(60.0, D=0.5, longitud=10.0)
        V = math.pi * 0.25 / 4.0 * 10.0
        self.assertAlmostEqual(r["volumen"], V, places=9)
        self.assertAlmostEqual(r["W_pilote"], V * 2.4, places=9)
        self.assertAlmostEqual(r["Qu_traccion"], 0.75 * 60.0 + V * 2.4,
                               places=9)

    def test_bajo_el_agua_el_pilote_pesa_menos(self):
        """0.50 × 10 m con el agua a 2 m: π/16·(2·2.4 + 8·1.4) = 3.142 Tn y no 4.712."""
        self.assertAlmostEqual(traccion_pilote(60.0, 0.5, 10.0)["W_pilote"], 4.712389, places=5)
        self.assertAlmostEqual(traccion_pilote(60.0, 0.5, 10.0, profundidad_nf=2.0)["W_pilote"], 3.141593, places=5)
        self.assertAlmostEqual(traccion_pilote(60.0, 0.5, 10.0, profundidad_nf=30.0)["W_pilote"], 4.712389, places=5)

    def test_friccion_en_traccion_es_menor(self):
        """0.75 por defecto: al estirarse el pilote adelgaza y baja el
        esfuerzo normal sobre el fuste."""
        r = traccion_pilote(100.0, D=0.5, longitud=10.0)
        self.assertLess(r["Qs_traccion"], 100.0)
        self.assertAlmostEqual(r["Qs_traccion"], 75.0, places=9)

    def test_pilote_corto_y_grueso_depende_del_peso(self):
        largo = traccion_pilote(60.0, D=0.4, longitud=15.0)
        corto = traccion_pilote(6.0, D=1.0, longitud=3.0)
        self.assertGreater(corto["fraccion_peso_propio"],
                           largo["fraccion_peso_propio"])

    def test_admisible_aplica_el_fs(self):
        r = traccion_pilote(60.0, D=0.5, longitud=10.0, fs=2.0)
        self.assertAlmostEqual(r["Q_adm_traccion"], r["Qu_traccion"] / 2.0,
                               places=9)

    def test_entradas_invalidas(self):
        with self.assertRaises(ValueError):
            traccion_pilote(60.0, D=0.0, longitud=10.0)
        with self.assertRaises(ValueError):
            traccion_pilote(60.0, D=0.5, longitud=0.0)


class TestBloqueTraccion(unittest.TestCase):
    """Con pilotes juntos manda el bloque, y es el modo que se olvida."""

    EST = [{"espesor": 10.0, "gamma": 1.7, "su": 3.0}]

    def test_geometria_y_friccion_del_bloque(self):
        b = bloque_traccion_grupo(2, 2, s=1.5, D=0.5, longitud=10.0,
                                  estratos=self.EST, h_cabezal=0.9)
        # la envolvente de los pilotes, 1.5 + 0.5 (H.4.4.1): usaba el cabezal, 2.30
        self.assertAlmostEqual(b["Bx"], 2.00, places=9)
        self.assertAlmostEqual(b["perimetro"], 8.00, places=9)
        self.assertAlmostEqual(b["friccion_bloque"], 240.0, places=6)

    def test_incluye_el_peso_del_suelo_encerrado(self):
        b = bloque_traccion_grupo(2, 2, s=1.5, D=0.5, longitud=10.0,
                                  estratos=self.EST, h_cabezal=0.9)
        self.assertAlmostEqual(b["W_bloque_suelo"], 2.00 * 2.00 * 17.0,
                               places=6)
        self.assertAlmostEqual(b["W_cabezal"], 11.4264, places=6)            # ese sí mide 2.30
        self.assertAlmostEqual(
            b["Qu_bloque"],
            b["friccion_bloque"] + b["W_bloque_suelo"] + b["W_cabezal"],
            places=9)

    def test_grupo_mas_separado_da_bloque_mayor(self):
        junto = bloque_traccion_grupo(2, 2, 1.5, 0.5, 10.0, self.EST, 0.9)
        lejos = bloque_traccion_grupo(2, 2, 3.0, 0.5, 10.0, self.EST, 0.9)
        self.assertGreater(lejos["Qu_bloque"], junto["Qu_bloque"])

    def test_estrato_sin_su(self):
        with self.assertRaises(ValueError):
            bloque_traccion_grupo(2, 2, 1.5, 0.5, 10.0,
                                  [{"espesor": 10.0, "gamma": 1.7}], 0.9)

    def test_llega_hasta_la_punta_del_pilote(self):
        """Contaba el estrato completo: con pilotes de 4 m daba lo mismo que con 10."""
        b = bloque_traccion_grupo(2, 2, 1.5, 0.5, 4.0, self.EST, 0.9)
        self.assertAlmostEqual(b["friccion_bloque"], 96.0, places=6)
        self.assertAlmostEqual(b["W_bloque_suelo"], 4.0 * 6.8, places=6)
        capas = [{"espesor": 3.0, "gamma": 1.6, "su": 2.0}, {"espesor": 9.0, "gamma": 1.9, "su": 5.0}]
        b = bloque_traccion_grupo(2, 2, 1.5, 0.5, 4.0, capas, 0.9)
        self.assertAlmostEqual(b["friccion_bloque"], 8.0 * (3 * 2 + 1 * 5), places=6)
        self.assertAlmostEqual(b["W_bloque_suelo"], 4.0 * (3 * 1.6 + 1 * 1.9), places=6)
        with self.assertRaises(ValueError) as e:
            bloque_traccion_grupo(2, 2, 1.5, 0.5, 12.5, capas, 0.9)
        self.assertIn("12.00", str(e.exception))

    def test_bajo_el_agua_el_suelo_pesa_menos(self):
        """Recibía el nivel freático y no hacía nada con él."""
        b = bloque_traccion_grupo(2, 2, 1.5, 0.5, 10.0, self.EST, 0.9, profundidad_nf=2.0)
        self.assertAlmostEqual(b["W_bloque_suelo"], 4.0 * (2 * 1.7 + 8 * 0.7), places=6)

    def test_estrato_sin_peso(self):
        with self.assertRaises(ValueError):
            bloque_traccion_grupo(2, 2, 1.5, 0.5, 10.0, [{"espesor": 10.0, "su": 3.0}], 0.9)


class TestVerificarTraccion(unittest.TestCase):

    EST = [{"espesor": 10.0, "gamma": 1.7, "su": 3.0}]

    def _reparto(self, P, My):
        pos = malla_rectangular(2, 1, s=2.0)
        return reparto_cargas(P=P, Mx=0.0, My=My, posiciones=pos)

    def test_sin_traccion_no_aplica(self):
        r = verificar_traccion(self._reparto(200.0, 0.0), 60.0, 0.5, 10.0,
                               2, 1, 2.0, self.EST, 0.9)
        self.assertFalse(r["aplica"])
        self.assertTrue(r["cumple"])

    def test_con_traccion_chequea_los_dos_modos(self):
        r = verificar_traccion(self._reparto(10.0, 40.0), 60.0, 0.5, 10.0,
                               2, 1, 2.0, self.EST, 0.9)
        self.assertTrue(r["aplica"])
        self.assertIn("individual", r)
        self.assertIn("bloque", r)
        self.assertIn(r["modo_critico"], ("ninguno", "individual", "bloque"))

    def test_traccion_enorme_no_cumple_y_dice_el_modo(self):
        rep = self._reparto(10.0, 4000.0)
        r = verificar_traccion(rep, 5.0, 0.4, 4.0, 2, 1, 2.0, self.EST, 0.9)
        self.assertTrue(rep["hay_traccion"])
        self.assertFalse(r["cumple"])
        self.assertNotEqual(r["modo_critico"], "ninguno")

    def test_el_bloque_es_el_de_los_pilotes_a_traccion(self):
        """Con un momento solo tira una fila, y se comparaba con el bloque de todos."""
        pos = malla_rectangular(2, 3, s=1.5)
        rep = reparto_cargas(P=60.0, Mx=0.0, My=67.5, posiciones=pos)        # 10 ± 15 por pilote
        r = verificar_traccion(rep, 60.0, 0.5, 10.0, 2, 3, 1.5, self.EST, 0.9)
        self.assertEqual(r["n_traccionados"], 3)
        self.assertAlmostEqual(r["bloque"]["Bx"], 0.5, places=9)               # una fila
        self.assertAlmostEqual(r["bloque"]["By"], 3.5, places=9)
        # con dos momentos tiran tres de los cuatro de una esquina: el bloque cuenta 3/4
        rep = {"cargas": [-9.0, -5.0, -5.0, 1.0], "Q_min": -9.0, "hay_traccion": True, "traccionados": [0, 1, 2]}
        tres = verificar_traccion(rep, 60.0, 0.5, 10.0, 2, 2, 1.5, self.EST, 0.9)["bloque"]
        entero = bloque_traccion_grupo(2, 2, 1.5, 0.5, 10.0, self.EST, 0.9)
        self.assertAlmostEqual(tres["Q_adm_bloque"], 0.75 * entero["Q_adm_bloque"], places=9)

    def test_el_agua_cuenta_en_los_dos_modos(self):
        rep = self._reparto(10.0, 40.0)
        seco = verificar_traccion(rep, 60.0, 0.5, 10.0, 2, 1, 2.0, self.EST, 0.9)
        agua = verificar_traccion(rep, 60.0, 0.5, 10.0, 2, 1, 2.0, self.EST, 0.9, profundidad_nf=0.0)
        for modo, peso in (("individual", "W_pilote"), ("bloque", "W_bloque_suelo")):
            self.assertLess(agua[modo][peso], seco[modo][peso], msg=modo)

    def test_t_total_suma_solo_las_negativas(self):
        rep = self._reparto(10.0, 40.0)
        r = verificar_traccion(rep, 60.0, 0.5, 10.0, 2, 1, 2.0, self.EST, 0.9)
        esperado = sum(abs(q) for q in rep["cargas"] if q < 0)
        self.assertAlmostEqual(r["T_total"], esperado, places=9)


class TestPunzonamientoDeLaColumna(unittest.TestCase):
    """El modo de falla que faltaba: la COLUMNA atravesando el cabezal.

    `verificar_cabezal` decía «chequeo completo» y verificaba el punzonamiento
    del PILOTE contra el cabezal, pero no el de la columna — que es el mismo
    modo de una zapata y en un cabezal suele ser el que GOBIERNA, porque casi
    toda la carga queda fuera del perímetro crítico.

    Medido: en los cuatro cabezales de referencia la columna gobierna sobre el
    pilote, y un 3×3 que leía «cumple_todo» con el pilote al 18 % está en
    realidad al **112 %** por columna.
    """

    def _r(self, **kw):
        base = dict(P=400.0, Mx=0.0, My=0.0, m=2, n=2, s=1.5, D=0.5,
                    h_cabezal=0.9, fc=210.0, Q_adm_pilote=150.0, c_columna=0.4)
        base.update(kw)
        return CP.verificar_cabezal(**base)

    def test_el_chequeo_existe_y_aplica(self):
        pc = self._r()["punzonamiento_columna"]
        self.assertTrue(pc["aplica"])
        self.assertIn("cumple", pc)
        self.assertGreater(pc["Vu"], 0.0)

    def test_sin_columna_no_aplica(self):
        """`c_columna` es opcional: sin ella no se puede chequear y se dice."""
        pc = self._r(c_columna=0.0)["punzonamiento_columna"]
        self.assertFalse(pc["aplica"])
        self.assertIn("no se dio el lado de la columna", pc["motivo"])

    def test_gobierna_sobre_el_del_pilote(self):
        for kw in ({}, {"s": 2.0}, {"m": 3, "n": 3, "s": 1.8, "h_cabezal": 1.1,
                        "c_columna": 0.5, "P": 900.0}):
            r = self._r(**kw)
            self.assertGreater(r["punzonamiento_columna"]["aprovechamiento"],
                               r["punzonamiento"]["aprovechamiento"],
                               msg=str(kw))

    def test_el_cabezal_que_no_cumplia_ahora_se_ve(self):
        r = self._r(m=3, n=3, s=1.8, h_cabezal=1.1, c_columna=0.5, P=900.0)
        self.assertFalse(r["punzonamiento_columna"]["cumple"])
        self.assertTrue(r["punzonamiento"]["cumple"])   # el del pilote sí pasa
        self.assertFalse(r["cumple_todo"])              # y el veredicto lo recoge

    def test_descuenta_los_pilotes_de_adentro(self):
        """Vu = P − Σ(reacciones dentro del perímetro). Con los pilotes muy
        juntos alguno cae adentro y el Vu baja."""
        juntos = self._r(s=0.6)["punzonamiento_columna"]
        lejos = self._r(s=2.5)["punzonamiento_columna"]
        self.assertGreater(juntos["Q_dentro"], lejos["Q_dentro"])
        self.assertLess(juntos["Vu"], lejos["Vu"])

    def test_un_cabezal_mas_grueso_cumple(self):
        """La salida del problema es engrosar, no poner más acero."""
        delgado = self._r(m=3, n=3, s=1.8, h_cabezal=1.1, c_columna=0.5, P=900.0)
        grueso = self._r(m=3, n=3, s=1.8, h_cabezal=1.6, c_columna=0.5, P=900.0)
        self.assertFalse(delgado["punzonamiento_columna"]["cumple"])
        self.assertTrue(grueso["punzonamiento_columna"]["cumple"])

    def test_el_perimetro_es_cuatro_por_c_mas_d(self):
        pc = self._r()["punzonamiento_columna"]
        self.assertAlmostEqual(pc["bo"], 4.0 * (0.4 + pc["d"]), places=9)
        self.assertAlmostEqual(pc["lado_critico"], 0.4 + pc["d"], places=9)

    def test_columna_alargada_baja_la_capacidad(self):
        """Usa las tres expresiones de C.11.11.2.1, así que βc importa."""
        cuadrada = CP.punzonamiento_columna(400.0, 0.40, 0.9, 210.0,
                                            [(0.0, 0.0)], [400.0], D=0.5)
        self.assertTrue(cuadrada["aplica"])
        self.assertGreater(cuadrada["phiVc"], 0.0)

    def test_pilote_a_caballo_del_perimetro_se_interpola(self):
        """C.15.5.4.3. Descontaba la reacción entera de un pilote con el centro
        apenas adentro. Con 2×2 a 1.50 y c = 0.40, el perímetro está a 0.593 y el
        pilote a (0.157, 0.157) de su esquina: cuenta el 94.3 %."""
        pc = self._r()["punzonamiento_columna"]
        self.assertAlmostEqual(pc["Vu"], 640.0 * 0.94279, places=2)
        self.assertAlmostEqual(pc["phiVc"], 427.876, places=2)
        # de frente a una cara, la distancia es la de esa cara
        solo = lambda x: CP.punzonamiento_columna(
            200.0, 0.40, 0.90, 210.0, [(x, 0.0), (-x, 0.0)], [100.0, 100.0], D=0.5)["Vu"]
        self.assertAlmostEqual(solo(0.59345), 100.0, places=2)         # en la sección, la mitad
        self.assertAlmostEqual(solo(0.59345 + 0.125), 150.0, places=2)
        self.assertAlmostEqual(solo(0.30), 0.0, places=9)
        self.assertAlmostEqual(solo(0.90), 200.0, places=9)

    def test_suma_el_momento_de_la_columna(self):
        """C.11.11.7, como en las zapatas: 0.911 Tn más por cada Tn·m."""
        sin = self._r()["punzonamiento_columna"]["Vu"]
        for kw in ({"Mx": 25.0}, {"My": 25.0}, {"Mx": 12.5, "My": -12.5}):
            con = self._r(**kw)["punzonamiento_columna"]["Vu"]
            self.assertAlmostEqual(con - sin, 1.6 * 25.0 * 0.910936, places=2, msg=str(kw))

    def test_si_el_perimetro_se_sale_del_cabezal_no_aplica(self):
        """Un cabezal de una fila mide 0.80 de ancho y el perímetro cerrado, 1.19:
        contaba 4.75 m de concreto y hay 1.60."""
        r = self._r(m=2, n=1, P=100.0)
        pc = r["punzonamiento_columna"]
        self.assertFalse(pc["aplica"])
        self.assertIn("se sale del cabezal", pc["motivo"])
        self.assertEqual(r["falta"], [])              # lo cubre el corte de lado a lado
        self.assertIn("cortante_x", r)


class TestAnclajeYArranques(unittest.TestCase):
    """C.15.6 y C.15.8, con las mismas funciones de las zapatas. Cabezal de 2×2 pilotes de 50 cm a
    1.50 m: mide 2.30 m, y con una columna de 50 cm quedan 90 − 7.5 = 82.5 cm para anclar."""

    def _r(self, **kw):
        return verificar_cabezal(**{**TestNormaDelCabezal.BASE, **kw})

    def test_la_parrilla_va_con_gancho_si_recta_no_entra(self):
        """#8 con f'c 21 y fy 420, a mano: recta, 420/(1.1·√21·2.5)·25.4 = 847 mm; con gancho,
        0.7·0.24·420/√21·25.4 = 391. Con #6, recta: 0.8·420/(1.1·√21·2.5)·19.1 = 509."""
        for db, recta, gancho, forma in ((2.54, 84.0, 38.8, "con gancho"), (1.91, 50.5, 29.2, "rectas")):
            r = self._r(db_cm=db)
            for eje in "xy":
                an = r[f"anclaje_{eje}"]
                self.assertAlmostEqual(an["hay"], 82.5)
                self.assertAlmostEqual(an["recta"], recta, delta=0.6)
                self.assertAlmostEqual(an["gancho"], gancho, delta=0.4)
                self.assertEqual(an["forma"], forma)

    def test_si_ni_con_gancho_entra_no_cumple(self):
        """Con una columna de 1.45 m quedan 42.5 − 7.5 = 35 cm, y el gancho de la #8 pide 39."""
        r = self._r(c_columna=1.45, P=60.0)
        self.assertEqual((r["anclaje_x"]["hay"], r["anclaje_x"]["forma"]), (35.0, "no alcanza"))
        self.assertIn("anclaje de la parrilla en x (C.15.6)", r["no_cumple"])

    def test_cada_direccion_con_su_largo(self):
        """3×2: en X hay medio paso entre pilotes más que en Y."""
        r = self._r(m=3, n=2)
        self.assertAlmostEqual(r["anclaje_x"]["hay"] - r["anclaje_y"]["hay"],
                               100 * (r["geometria"]["Bx"] - r["geometria"]["By"]) / 2)

    def test_el_paso_de_la_columna(self):
        """Pu = 384 Tn. Por aplastamiento pasan 0.65·0.85·210·2500/1000 = 290 y el resto, por barras:
        93.9·1000/(0.65·4200) = 34.4 cm². Las #8 piden 55 cm y en 90 de alto hay 77."""
        self.assertIsNone(self._r()["arranques"])
        for barras, ok in (((12, 8), True), ((6, 8), False)):                    # 61.2 y 30.6 cm²
            r = self._r(arranques=barras)
            u = r["arranques"]
            self.assertAlmostEqual(u["apoyo"], 290.1, delta=0.1)
            self.assertAlmostEqual(u["As_pide"], 34.4, delta=0.1)
            self.assertAlmostEqual(u["hay"], 90 - 7.5 - 2 * 2.54)
            self.assertAlmostEqual(u["largo"], 55.3, delta=0.1)
            self.assertIs(u["cumple"], ok)
            self.assertEqual("arranques de la columna (C.15.8)" in r["no_cumple"], not ok)

    def test_la_memoria_lo_dice(self):
        sin, con = (memoria_cabezal(self._r(**k)) for k in ({}, {"arranques": (12, 8)}))
        for texto in (sin, con):
            self.assertIn("con gancho   (hay 82 cm; rectas piden 84 y con gancho 39)", texto)
        self.assertIn("paso de la carga de la columna (C.15.8): faltan sus barras", sin)
        self.assertNotIn("C.15.8): faltan", con)


class TestNormaDelCabezal(unittest.TestCase):
    """Lo que `verificar_cabezal` no miraba o miraba con otra carga."""

    BASE = dict(P=240.0, Mx=0.0, My=0.0, m=2, n=2, s=1.5, D=0.5, h_cabezal=0.9,
                fc=210.0, Q_adm_pilote=150.0, c_columna=0.5)

    def _r(self, **kw):
        return verificar_cabezal(**{**self.BASE, **kw})

    def test_la_resistencia_va_con_cargas_mayoradas(self):
        """C.15.2.1. Usaba las de servicio. Sin las mayoradas, 1.6 veces, que cubre
        1.4D y 1.2D + 1.6L con cualquier mezcla."""
        r = self._r(My=20.0)
        self.assertEqual(r["ultimas"], (384.0, 0.0, 32.0))
        # 384/4 + 32·0.75/(4·0.75²)
        self.assertAlmostEqual(r["reparto_mayorado"]["Q_max"], 96.0 + 32.0 / 3.0, places=9)
        self.assertAlmostEqual(r["punzonamiento"]["Vu"], 96.0 + 32.0 / 3.0, places=9)
        self.assertAlmostEqual(r["cortante_x"]["Vu_cara"], 2 * (96.0 + 32.0 / 3.0), places=9)
        self.assertAlmostEqual(r["momento_x"]["Mu"], 2 * (96.0 + 32.0 / 3.0) * 0.5, places=9)
        dadas = self._r(ultimas=(320.0, 0.0, 40.0))
        self.assertAlmostEqual(dadas["punzonamiento"]["Vu"], 80.0 + 40.0 / 3.0, places=9)
        self.assertEqual(dadas["ultimas"], (320.0, 0.0, 40.0))

    def test_la_capacidad_del_suelo_va_con_las_de_servicio(self):
        r = self._r(ultimas=(320.0, 0.0, 0.0))
        self.assertAlmostEqual(r["reparto"]["Q_max"], 60.0, places=9)
        # más el cabezal: 2.4 · 2.30² · 0.90 / 4
        self.assertAlmostEqual(r["capacidad"]["peso_propio"], 2.8566, places=9)
        self.assertAlmostEqual(r["capacidad"]["Q_max"], 62.8566, places=9)
        eta = r["grupo"]["eficiencia"]
        self.assertIs(self._r(Q_adm_pilote=62.86 / eta)["capacidad"]["cumple"], True)
        self.assertIs(self._r(Q_adm_pilote=62.85 / eta)["capacidad"]["cumple"], False)

    def test_el_concreto_del_pilote_tambien_tiene_limite(self):
        """C.15.11.3: D + L ≤ 0.25·f'c·Ag y 1.2D + 1.6L ≤ 0.35·f'c·Ag. Un pilote de
        0.50 con f'c 210 no pasa de 103.1 Tn aunque el suelo dé más."""
        def pilote(Q, **kw):                          # Q de servicio por pilote, con el cabezal
            return self._r(P=4 * (Q - 2.8566), Q_adm_pilote=900.0, **kw)["pilote"]
        self.assertAlmostEqual(pilote(100.0)["Q_limite"], 103.0835, places=3)
        self.assertAlmostEqual(pilote(100.0)["Qu_limite"], 144.3169, places=3)
        ok = dict(ultimas=(0.0, 0.0, 0.0))
        self.assertTrue(pilote(103.0, **ok)["cumple"])
        self.assertFalse(pilote(103.2, **ok)["cumple"])
        self.assertTrue(pilote(136.0, con_sismo=True, **ok)["cumple"])         # 0.33 con sismo
        self.assertFalse(pilote(136.2, con_sismo=True, **ok)["cumple"])
        self.assertTrue(pilote(110.0, fc_pilote=280.0, **ok)["cumple"])        # su propio f'c
        # mayorada, con 1.2 veces el cabezal: 4·(144.3169 − 3.4279) = 563.556
        self.assertTrue(pilote(60.0, ultimas=(563.5, 0.0, 0.0))["cumple"])
        self.assertFalse(pilote(60.0, ultimas=(563.6, 0.0, 0.0))["cumple"])
        r = self._r(P=420.0, Q_adm_pilote=900.0, h_cabezal=1.5)
        self.assertIn("concreto del pilote", " ".join(r["no_cumple"]))
        self.assertIs(r["cumple_todo"], False)

    def test_pilote_de_esquina_y_de_borde(self):
        """C.11.11.1.2: el perímetro es el MENOR a d/2 del pilote. El de esquina tiene
        1.81 m de concreto y contaba 4.04."""
        def p(**kw):
            return punzonamiento_cabezal(100.0, 0.5, 0.9, 210.0, **kw)
        for kw, bo, phiVc, lugar in (({}, 4.04292, 364.367, "interior"),
                                     ({"borde_x": 0.4}, 2.82146, 254.283, "borde"),
                                     ({"borde_y": 0.4}, 2.82146, 254.283, "borde"),
                                     ({"borde_x": 0.4, "borde_y": 0.4}, 1.81073, 163.191, "esquina"),
                                     ({"borde_x": 0.4, "borde_y": 3.0}, 2.82146, 254.283, "borde"),
                                     ({"borde_x": 3.0, "borde_y": 3.0}, 4.04292, 364.367, "interior")):
            r = p(**kw)
            self.assertAlmostEqual(r["bo"], bo, places=4, msg=str(kw))
            self.assertAlmostEqual(r["phiVc"], phiVc, places=2, msg=str(kw))
            self.assertEqual(r["lugar"], lugar, msg=str(kw))
        r = self._r()["punzonamiento"]
        self.assertEqual(r["lugar"], "esquina")
        self.assertAlmostEqual(r["bo"], 1.81073, places=4)          # borde a 0.25 + 0.15
        # muy ancho y muy bajo: manda αs, 20 en la esquina (con 40 daría 66.891)
        ancho = punzonamiento_cabezal(100.0, 1.5, 0.30, 210.0, borde_x=0.9, borde_y=0.9)
        self.assertAlmostEqual(ancho["phiVc"], 53.773, places=2)

    def test_en_una_sola_fila_el_perimetro_va_de_lado_a_lado(self):
        """Con los dos costados a 0.40 del pilote, el cuarto de círculo de 0.64 de radio se sale del
        concreto: contaba 1.81 m donde el cabezal mide 0.80. Lo separa una línea de lado a lado, y
        φVc = 0.75·0.33·√20.6·800·787 mm² = 72.1 Tn. Si es muy ancho vuelve a mandar el borde."""
        r = punzonamiento_cabezal(100.0, 0.5, 0.9, 210.0, borde_x=0.4, borde_y=0.4, ancho=0.8)
        self.assertEqual((r["lugar"], r["bo"], r["cumple"]), ("de lado a lado", 0.8, False))
        self.assertAlmostEqual(r["phiVc"], 0.75 * 0.33 * math.sqrt(210 / 10.19716) * 800 * r["d"] * 1000 / 9806.65,
                               delta=0.02)
        r = punzonamiento_cabezal(100.0, 0.5, 0.9, 210.0, borde_x=0.4, borde_y=0.8, ancho=1.6)
        self.assertEqual((r["lugar"], r["bo"]), ("de lado a lado", 1.6))
        r = punzonamiento_cabezal(100.0, 0.5, 0.9, 210.0, borde_x=0.2, borde_y=1.5, ancho=3.0)
        self.assertEqual(r["lugar"], "borde")                       # 2.42 m, y de lado a lado 3.00
        for m, n in ((3, 1), (1, 3)):
            r = verificar_cabezal(150.0, 0, 0, m, n, 1.5, 0.5, 0.9, 210.0, 80.0, c_columna=0.5)
            ancho = min(r["geometria"]["Bx"], r["geometria"]["By"])
            self.assertEqual((r["punzonamiento"]["lugar"], r["punzonamiento"]["bo"]), ("de lado a lado", ancho))
            self.assertIn("el ancho del cabezal", memoria_cabezal(r))
        # ancho y bajo: manda αs = 20, 0.083·(20·200/3000 + 2) = 0.276 (con 40 llegaría a 0.33)
        r = punzonamiento_cabezal(100.0, 1.5, 0.30, 210.0, ancho=3.0)
        self.assertAlmostEqual(r["coef"] / math.sqrt(10.19716), 0.083 * (20 * r["d"] / 3.0 + 2), places=4)
        # con dos filas el pilote de esquina sigue siendo de esquina, aunque el cabezal sea muy alto
        # y de lado a lado mida menos: esa línea separa dos pilotes y la mira el cortante
        r = verificar_cabezal(200.0, 0, 0, 2, 2, 1.25, 0.5, 1.6, 210.0, 80.0, c_columna=0.5)
        self.assertEqual(r["punzonamiento"]["lugar"], "esquina")
        self.assertGreater(r["punzonamiento"]["bo"], r["geometria"]["Bx"])

    def test_altura_minima_sobre_el_refuerzo(self):
        """C.15.7: 300 mm. Con 25 cm de alto decía que cumplía."""
        poca = dict(P=20.0, ultimas=(0.0, 0.0, 0.0))
        r = self._r(h_cabezal=0.25, **poca)
        self.assertIs(r["cumple_todo"], False)
        self.assertEqual(r["no_cumple"], ["altura sobre el refuerzo (C.15.7)"])
        self.assertTrue(self._r(h_cabezal=0.4132, **poca)["cumple_todo"])       # 0.30 + 0.1131
        self.assertFalse(self._r(h_cabezal=0.4130, **poca)["cumple_todo"])

    def test_limite_del_concreto_del_pilote_a_mano(self):
        r = CP.capacidad_concreto_pilote(100.0, 140.0, D=0.5, fc=210.0)
        self.assertAlmostEqual(r["Ag_cm2"], 1963.495, places=3)
        self.assertTrue(r["cumple"])
        for D, fc in ((0.0, 210.0), (0.5, 0.0)):
            with self.assertRaises(ValueError):
                CP.capacidad_concreto_pilote(1.0, 1.0, D=D, fc=fc)

    def test_un_solo_pilote(self):
        """La columna queda encima: no hay punzonamiento, ni separación que mirar."""
        r = self._r(m=1, n=1, P=60.0, s=0.5)
        self.assertTrue(r["cumple_todo"], msg=r["no_cumple"])
        self.assertFalse(r["punzonamiento"]["aplica"])
        self.assertEqual(r["cortante_x"]["Vu_cara"], 0.0)

    def test_dice_que_es_lo_que_no_cumple(self):
        casos = {"capacidad del suelo": dict(Q_adm_pilote=50.0),
                 "separación entre pilotes": dict(s=1.0),
                 "pilotes a tracción": dict(P=60.0, My=200.0),
                 "punzonamiento de la columna": dict(ultimas=(480.0, 0.0, 0.0), c_columna=0.3),
                 "punzonamiento del pilote": dict(ultimas=(660.0, 0.0, 0.0)),
                 "cortante en x": dict(ultimas=(430.0, 0.0, 0.0)),
                 "cortante en y": dict(ultimas=(430.0, 0.0, 0.0))}
        casos["flexión en x"] = casos["flexión en y"] = dict(s=6.0, h_cabezal=0.5, P=400.0)
        for nombre, kw in casos.items():
            r = self._r(**kw)
            self.assertIn(nombre, r["no_cumple"], msg=nombre)
            self.assertIs(r["cumple_todo"], False, msg=nombre)
        # tracción solo con las mayoradas (0.9D + E)
        self.assertIn("pilotes a tracción", self._r(ultimas=(60.0, 0.0, 200.0))["no_cumple"])
        # o solo con las de servicio
        self.assertIn("pilotes a tracción",
                      self._r(P=60.0, My=200.0, ultimas=(300.0, 0.0, 0.0))["no_cumple"])

    def test_cada_direccion_con_su_ancho(self):
        """3×2 a 1.50: mide 3.80 en x y 2.30 en y. Lo que flexiona en x tiene 2.30 de ancho."""
        r = self._r(m=3, n=2, P=360.0)
        self.assertAlmostEqual(r["flexion_x"]["As_min_cm2"], 0.0018 * 230 * 90, places=6)
        self.assertAlmostEqual(r["flexion_y"]["As_min_cm2"], 0.0018 * 380 * 90, places=6)
        self.assertAlmostEqual(r["cortante_y"]["phiVc"] / r["cortante_x"]["phiVc"], 380 / 230, places=9)
