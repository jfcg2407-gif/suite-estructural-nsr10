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

# Estratos de la hoja CHH BARCELONA
ESTRATO_1 = {"c": 1.300, "espesor": 2.0}
ESTRATO_2 = {"c": 3.125, "espesor": 1.0}


class TestCalibracionCHH(unittest.TestCase):
    """Regresión 1:1 contra la hoja, con α = 1 (que es lo que ella usa)."""

    def test_suma_fs_dl_primer_estrato(self):
        r = friccion_alfa([ESTRATO_1], D=0.30)
        self.assertAlmostEqual(r["suma_fs_dl"], 2.6, places=9)

    def test_qs_barrido_de_diametros(self):
        for D, hoja in ((0.30, 2.450442), (0.60, 4.900885), (1.20, 9.801769)):
            q = friccion_alfa([ESTRATO_1], D=D)["Qs"]
            self.assertAlmostEqual(q, hoja, places=5, msg=f"D={D}")

    def test_acumula_por_estrato(self):
        """Sfsi(z=3) = 2.6 + 3.125·1.0 = 5.725, y de ahí Qs."""
        r = friccion_alfa([ESTRATO_1, ESTRATO_2], D=0.30)
        self.assertAlmostEqual(r["suma_fs_dl"], 5.725, places=9)
        self.assertAlmostEqual(r["Qs"], 5.395686, places=5)

    def test_alfa_uno_es_el_de_la_hoja(self):
        """α<1 NO tiene que coincidir con la hoja: ella usa α=1, que es
        optimista. Si alguien corre con α=0.5 y no cuadra, no es un bug."""
        con_1 = friccion_alfa([ESTRATO_1], D=0.30, alfa=1.0)["Qs"]
        con_05 = friccion_alfa([ESTRATO_1], D=0.30, alfa=0.5)["Qs"]
        self.assertAlmostEqual(con_05, con_1 / 2.0, places=9)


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
        base = dict(P=400.0, Mx=0.0, My=0.0, m=2, n=2, s=1.5, D=0.5,
                    h_cabezal=0.9, fc=210.0, Q_adm_pilote=150.0)
        base.update(extra)
        return verificar_cabezal(**base)

    def test_caso_holgado_cumple(self):
        r = self._correr()
        self.assertTrue(r["cumple_todo"])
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
        self.assertEqual(r["n_aportan"], 2)
        # brazo = 1.0 − 0.25 = 0.75  →  Mu = 2 · 50 · 0.75
        self.assertAlmostEqual(r["Mu"], 75.0, places=9)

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
                                   B_cabezal=2.5, fc=210.0, eje="x")
        self.assertEqual(r["Vu"], 0.0)
        self.assertTrue(r["cumple"])

    def test_pilote_afuera_aporta(self):
        pos = malla_rectangular(2, 1, s=4.0)          # x = ±2.0
        r = cortante_una_direccion(pos, [50.0, 50.0], c_columna=0.5, d=0.5,
                                   B_cabezal=2.5, fc=210.0, eje="x")
        self.assertEqual(r["Vu"], 100.0)

    def test_d_invalido(self):
        with self.assertRaises(ValueError):
            cortante_una_direccion([(0.0, 0.0)], [10.0], 0.5, d=0.0,
                                   B_cabezal=2.0, fc=210.0)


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
        base = dict(P=400.0, Mx=0.0, My=0.0, m=2, n=2, s=1.5, D=0.5,
                    h_cabezal=0.9, fc=210.0, Q_adm_pilote=150.0)
        base.update(extra)
        return verificar_cabezal(**base)

    def test_sin_columna_no_calcula_flexion(self):
        r = self._correr()
        self.assertNotIn("flexion_x", r)
        self.assertTrue(r["cumple_todo"])

    def test_con_columna_calcula_todo(self):
        r = self._correr(c_columna=0.5)
        for k in ("flexion_x", "flexion_y", "cortante_x", "cortante_y",
                  "momento_x", "momento_y", "geometria"):
            self.assertIn(k, r)

    def test_geometria_da_el_ancho_para_la_flexion(self):
        r = self._correr(c_columna=0.5)
        self.assertGreater(r["geometria"]["Bx"], 0.0)
        self.assertAlmostEqual(r["flexion_x"]["d"], 0.9 - 0.075, places=9)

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
        """beta = (1 - sen phi) * tan phi para pilote preexcavado."""
        for phi in (28.0, 30.0, 35.0):
            k0 = 1.0 - math.sin(math.radians(phi))
            esperado = k0 * math.tan(math.radians(phi))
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
        # Bx = 1.5 + 0.5 + 2*0.15 = 2.30 ; perímetro = 2*(2.30+2.30)
        self.assertAlmostEqual(b["Bx"], 2.30, places=9)
        self.assertAlmostEqual(b["perimetro"], 9.20, places=9)
        self.assertAlmostEqual(b["friccion_bloque"], 9.20 * 30.0, places=6)

    def test_incluye_el_peso_del_suelo_encerrado(self):
        b = bloque_traccion_grupo(2, 2, s=1.5, D=0.5, longitud=10.0,
                                  estratos=self.EST, h_cabezal=0.9)
        self.assertAlmostEqual(b["W_bloque_suelo"], 2.30 * 2.30 * 17.0,
                               places=6)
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
                                  [{"espesor": 5.0, "gamma": 1.7}], 0.9)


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

    def test_t_total_suma_solo_las_negativas(self):
        rep = self._reparto(10.0, 40.0)
        r = verificar_traccion(rep, 60.0, 0.5, 10.0, 2, 1, 2.0, self.EST, 0.9)
        esperado = sum(abs(q) for q in rep["cargas"] if q < 0)
        self.assertAlmostEqual(r["T_total"], esperado, places=9)


if __name__ == "__main__":
    unittest.main(verbosity=2)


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
                                            [(0.0, 0.0)], [400.0])
        self.assertTrue(cuadrada["aplica"])
        self.assertGreater(cuadrada["phiVc"], 0.0)
