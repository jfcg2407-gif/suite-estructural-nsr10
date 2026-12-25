"""
Pruebas de engine/muro_contencion.py.

Los casos de referencia salen de hojas de cálculo profesionales de terceros.
El banco vive en un proyecto privado, así que los valores están INLINE acá: esta
batería tiene que correr sin nada externo. De cada hoja se reprodujo la relación
física POR FUERA del Excel antes de aceptarla — copiar un número sin verificarlo
da un test que pasa contra un valor equivocado.

Los tres hallazgos de esa verificación, que están fijados abajo como pruebas:
  · MUROS EN VOLADIZO.xlsx  → Ka y Kp reproducen Rankine a 1e-07 con φ=22.27°
  · Geotextil               → Ka con φ=32° da 0.307259 exacto
  · Gaviones                → declara φ=25° pero usa Ka=0.51; Rankine da 0.406.
                              Por eso el módulo acepta `ka` explícito.
"""
import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import estabilidad_global
from engine.muro_contencion import (acero_pantalla, acero_punta, acero_talon,
                                     barras_por_metro, coeficiente_sismico,
                                     disenar, empuje_activo, k0_reposo,
                                     empuje_pasivo, empuje_sismico,
                                     kae_mononobe_okabe, ka_rankine,
                                     kp_rankine, kpe_mononobe_okabe,
                                     llave_cortante,
                                     presiones_base, pesos_muro,
                                     reacciones_mayoradas,
                                     sobrecarga_equivalente, verificar,
                                     verificar_estabilidad_global,
                                     verificar_sismo)


class TestCoeficientesRankine(unittest.TestCase):
    """Contra los valores exactos de las hojas del banco de calibración."""

    def test_ka_muros_en_voladizo(self):
        # MUROS EN VOLADIZO.xlsx, pestaña DISEÑO MURO
        self.assertAlmostEqual(ka_rankine(22.27), 0.450356, places=6)

    def test_kp_muros_en_voladizo(self):
        self.assertAlmostEqual(kp_rankine(22.27), 2.220465, places=6)

    def test_ka_geotextil(self):
        # MUROS DE CONTENCIÓN REFORZADOS CON GEOTEXTIL.xls, Estab. Interna
        self.assertAlmostEqual(ka_rankine(32.0), 0.307259, places=6)

    def test_kp_es_reciproco_de_ka(self):
        for phi in (18.0, 22.27, 30.0, 32.0, 38.0):
            self.assertAlmostEqual(ka_rankine(phi) * kp_rankine(phi), 1.0,
                                   places=10, msg=f"φ={phi}")

    def test_ka_crece_al_bajar_phi(self):
        self.assertGreater(ka_rankine(20.0), ka_rankine(35.0))

    def test_phi_invalido(self):
        for phi in (0.0, -5.0, 90.0, 120.0):
            with self.assertRaises(ValueError, msg=f"φ={phi}"):
                ka_rankine(phi)


class TestEnReposo(unittest.TestCase):
    """H.6.4.3 y H.6.4.4: contra un muro que no se puede mover, el suelo empuja por lo menos en
    reposo. Con φ = 30°, K0 = 0.5, que son 1.5 veces el Ka de 1/3."""

    def test_las_tres_ecuaciones(self):
        self.assertAlmostEqual(k0_reposo(30.0), 0.5)
        self.assertAlmostEqual(k0_reposo(30.0, rsc=4.0), 1.0)                       # 0.5·√4
        self.assertAlmostEqual(k0_reposo(30.0, rsc=4.0, beta_grados=30.0), 1.5)     # ·(1 + 0.5)
        self.assertAlmostEqual(k0_reposo(30.0, beta_grados=-30.0), 0.25)
        self.assertAlmostEqual(k0_reposo(30.0) / ka_rankine(30.0), 1.5)

    def test_se_pasa_como_ka(self):
        """½·0.5·1.8·4² = 7.2 Tn/m de suelo y 0.5·1·4 = 2 de sobrecarga."""
        e = empuje_activo(4.0, 1.8, q=1.0, ka=k0_reposo(30.0))
        self.assertAlmostEqual(e["Ea"], 7.2)
        self.assertAlmostEqual(e["Eq"], 2.0)

    def test_datos_imposibles(self):
        for k in (dict(phi_grados=0), dict(phi_grados=90), dict(phi_grados=30, rsc=0.9),
                  dict(phi_grados=30, rsc=float("nan")), dict(phi_grados=30, beta_grados=31),
                  dict(phi_grados=30, beta_grados=-31)):
            with self.assertRaises(ValueError, msg=k):
                k0_reposo(**k)


class TestEmpujes(unittest.TestCase):

    def test_empuje_triangular_y_brazo(self):
        """Sin sobrecarga: Ea = ½·Ka·γ·H² y el brazo es H/3 exacto."""
        r = empuje_activo(H=5.0, gamma=1.8, phi_grados=30.0)
        self.assertAlmostEqual(r["Ea"], 0.5 * r["ka"] * 1.8 * 25.0, places=9)
        self.assertAlmostEqual(r["brazo"], 5.0 / 3.0, places=9)
        self.assertEqual(r["Eq"], 0.0)

    def test_sobrecarga_sube_el_brazo(self):
        """La sobrecarga es rectangular (brazo H/2), así que corre el punto
        de aplicación hacia arriba y aumenta el momento volcador."""
        sin_q = empuje_activo(H=5.0, gamma=1.8, phi_grados=30.0)
        con_q = empuje_activo(H=5.0, gamma=1.8, phi_grados=30.0, q=2.0)
        self.assertGreater(con_q["brazo"], sin_q["brazo"])
        self.assertLess(con_q["brazo"], 5.0 / 2.0)
        self.assertGreater(con_q["M_volcador"], sin_q["M_volcador"])

    def test_ka_explicito_ignora_phi(self):
        """Caso gaviones: la hoja usa Ka=0.51 con φ=25°, que no es Rankine.
        Con ka explícito el módulo reproduce P = Ka·γ·H de la hoja."""
        r = empuje_activo(H=3.5, gamma=1.927, phi_grados=25.0, ka=0.51)
        self.assertEqual(r["ka"], 0.51)
        self.assertNotAlmostEqual(r["ka"], ka_rankine(25.0), places=3)
        # P = Ka·γs·H de la hoja TIPO I = 3.439695
        self.assertAlmostEqual(0.51 * 1.927 * 3.5, 3.439695, places=6)

    def test_pasivo_separa_friccion_y_cohesion(self):
        r = empuje_pasivo(D=1.0, gamma=1.8, phi_grados=30.0, c=0.5)
        self.assertAlmostEqual(r["Ep"], r["Ep_friccion"] + r["Ep_cohesion"],
                               places=9)
        self.assertGreater(r["Ep_cohesion"], 0.0)
        sin_c = empuje_pasivo(D=1.0, gamma=1.8, phi_grados=30.0)
        self.assertEqual(sin_c["Ep_cohesion"], 0.0)

    def test_H_invalida(self):
        with self.assertRaises(ValueError):
            empuje_activo(H=0.0, gamma=1.8, phi_grados=30.0)


class TestPesos(unittest.TestCase):

    def test_suma_de_piezas(self):
        r = pesos_muro(H=5.0, t_zapata=0.4, L_base=4.1, a_punta=0.4,
                       t_pantalla=0.3, gamma_relleno=2.03)
        self.assertAlmostEqual(r["W"], sum(d["W"] for d in r["detalle"]),
                               places=9)
        self.assertAlmostEqual(r["M_estabilizador"],
                               sum(d["M"] for d in r["detalle"]), places=9)

    def test_geometria_incoherente(self):
        with self.assertRaises(ValueError):
            pesos_muro(H=5.0, t_zapata=5.0, L_base=4.1, a_punta=0.4,
                       t_pantalla=0.3, gamma_relleno=2.03)
        with self.assertRaises(ValueError):
            pesos_muro(H=5.0, t_zapata=0.4, L_base=0.5, a_punta=0.4,
                       t_pantalla=0.3, gamma_relleno=2.03)


class TestPresiones(unittest.TestCase):

    def test_resultante_centrada_da_presion_uniforme(self):
        r = presiones_base(W=100.0, M_neto=100.0 * 2.0, L_base=4.0)
        self.assertAlmostEqual(r["excentricidad"], 0.0, places=9)
        self.assertAlmostEqual(r["sigma_max"], 25.0, places=9)
        self.assertAlmostEqual(r["sigma_min"], 25.0, places=9)

    def test_fuera_del_tercio_central_se_despega(self):
        # x = 0.5 m en una base de 4 m: e = 1.5 > L/6 = 0.667
        r = presiones_base(W=100.0, M_neto=50.0, L_base=4.0)
        self.assertFalse(r["dentro_tercio_central"])
        self.assertEqual(r["sigma_min"], 0.0)
        self.assertAlmostEqual(r["sigma_max"], 2 * 100.0 / (3 * 0.5), places=9)

    def test_hacia_el_talon_es_el_espejo(self):
        """Con la resultante a 0.5 m del talón la presión es la misma que a 0.5 m de la
        punta. Se dividía por la distancia a la punta: 19 en vez de 133 Tn/m²."""
        r = presiones_base(W=100.0, M_neto=350.0, L_base=4.0)
        self.assertAlmostEqual(r["sigma_max"], 400.0 / 3.0, places=9)
        self.assertAlmostEqual(r["excentricidad"], -1.5, places=9)
        for M_neto in (-10.0, 0.0, 400.0, 410.0):               # se sale por un lado o por el otro
            self.assertEqual(presiones_base(100.0, M_neto, 4.0)["sigma_max"], math.inf)


class TestVerificacionCompleta(unittest.TestCase):
    """Geometría de MUROS EN VOLADIZO.xlsx. La hoja no detalla el desglose de
    pesos, así que se fija el comportamiento del módulo, no sus cifras."""

    @classmethod
    def setUpClass(cls):
        cls.r = verificar(H=5.0, t_zapata=0.4, L_base=4.1, a_punta=0.4,
                          t_pantalla=0.3, gamma_relleno=2.03,
                          phi_grados=22.27, sigma_adm=15.0, mu_friccion=0.65,
                          D_empotramiento=1.0)

    def test_ka_kp_de_la_hoja(self):
        self.assertAlmostEqual(self.r["empuje"]["ka"], 0.450356, places=6)
        self.assertAlmostEqual(self.r["pasivo"]["kp"], 2.220465, places=6)

    def test_pasivo_no_estabiliza_por_defecto(self):
        """Criterio conservador: ese suelo se puede excavar después."""
        self.assertGreater(self.r["pasivo"]["Ep"], 0.0)
        self.assertAlmostEqual(
            self.r["deslizamiento"]["F_resistente"],
            self.r["pesos"]["W"] * 0.65, places=9)

    def test_usar_pasivo_mejora_ambos_factores(self):
        con = verificar(H=5.0, t_zapata=0.4, L_base=4.1, a_punta=0.4,
                        t_pantalla=0.3, gamma_relleno=2.03, phi_grados=22.27,
                        sigma_adm=15.0, mu_friccion=0.65, D_empotramiento=1.0,
                        usar_pasivo=True)
        self.assertGreater(con["deslizamiento"]["FS"],
                           self.r["deslizamiento"]["FS"])
        self.assertGreater(con["volcamiento"]["FS"],
                           self.r["volcamiento"]["FS"])

    def test_estructura_del_resultado(self):
        for k in ("empuje", "pasivo", "pesos", "presiones", "volcamiento",
                  "deslizamiento", "capacidad_portante", "cumple_todo"):
            self.assertIn(k, self.r)
        self.assertIs(self.r["cumple_todo"], True)
        self.assertEqual((self.r["no_cumple"], self.r["falta"]), ([], []))

    def test_sobrecarga_empeora_el_volcamiento(self):
        con_q = verificar(H=5.0, t_zapata=0.4, L_base=4.1, a_punta=0.4,
                          t_pantalla=0.3, gamma_relleno=2.03, phi_grados=22.27,
                          sigma_adm=15.0, mu_friccion=0.65, q=2.0)
        sin_q = verificar(H=5.0, t_zapata=0.4, L_base=4.1, a_punta=0.4,
                          t_pantalla=0.3, gamma_relleno=2.03, phi_grados=22.27,
                          sigma_adm=15.0, mu_friccion=0.65)
        self.assertLess(con_q["volcamiento"]["FS"], sin_q["volcamiento"]["FS"])

    def test_base_mas_ancha_mejora_volcamiento(self):
        angosta = verificar(H=5.0, t_zapata=0.4, L_base=2.5, a_punta=0.4,
                            t_pantalla=0.3, gamma_relleno=2.03,
                            phi_grados=22.27, sigma_adm=15.0, mu_friccion=0.65)
        ancha = verificar(H=5.0, t_zapata=0.4, L_base=4.5, a_punta=0.4,
                          t_pantalla=0.3, gamma_relleno=2.03,
                          phi_grados=22.27, sigma_adm=15.0, mu_friccion=0.65)
        self.assertGreater(ancha["volcamiento"]["FS"],
                           angosta["volcamiento"]["FS"])


class TestMinimosDeEstabilidad(unittest.TestCase):
    """Tabla H.6.9-1 y H.6.7. El módulo pedía 1.5 y 2.0 «por práctica corriente»."""

    def _muro(self, L_base, a_punta, phi, mu, sigma_adm=20.0, **otros):
        return verificar(H=4.0, t_zapata=0.4, L_base=L_base, a_punta=a_punta,
                         t_pantalla=0.3, gamma_relleno=1.8, phi_grados=phi,
                         sigma_adm=sigma_adm, mu_friccion=mu, **{"D_empotramiento": 1.0, **otros})

    def test_deslizamiento_de_160(self):
        """Base de 2.6 m: W = 2.50 + 2.59 + 9.07 = 14.16 Tn/m contra 4.80 de empuje. Con
        μ = 0.53 el factor es 1.56 y con 0.55, 1.62."""
        for mu, fs, cumple in ((0.53, 1.5635, False), (0.55, 1.6225, True)):
            r = self._muro(2.6, 0.9, 30.0, mu)
            self.assertAlmostEqual(r["deslizamiento"]["FS"], fs, places=4)
            self.assertEqual((r["deslizamiento"]["cumple"], r["cumple_todo"]),
                             (cumple, cumple), msg=mu)

    def test_volcamiento_de_300(self):
        """Base de 2.0 m y φ = 34°: 14.49 Tn·m/m contra 5.43 son 2.67. Lo demás cumple:
        deslizamiento 1.66 y e/B = 0.13."""
        r = self._muro(2.0, 0.5, 34.0, 0.55)
        self.assertAlmostEqual(r["volcamiento"]["FS"], 2.67, places=2)
        self.assertEqual((r["volcamiento"]["cumple"], r["deslizamiento"]["cumple"],
                          r["excentricidad"]["cumple"], r["cumple_todo"]),
                         (False, True, True, False))

    def test_excentricidad_de_un_sexto(self):
        """Con casi todo el ancho en la punta, W = 7.10 Tn/m y la resultante queda a
        (10.34 − 6.40)/7.10 = 0.555 m de la punta: e/B = 0.22."""
        r = self._muro(2.6, 0.9, 30.0, 0.55)
        self.assertAlmostEqual(r["excentricidad"]["e_B"], 0.1133 / 2.6, places=4)
        self.assertAlmostEqual(r["excentricidad"]["maximo"], 1 / 6, places=12)
        r = self._muro(2.0, 1.3, 30.0, 0.55)
        self.assertAlmostEqual(r["excentricidad"]["e_B"], 0.2224, places=4)
        self.assertEqual((r["excentricidad"]["cumple"], r["cumple_todo"]), (False, False))

    def test_la_presion_cuenta_en_el_veredicto(self):
        """14.16/2.6·(1 + 6·0.1133/2.6) = 6.87 Tn/m²."""
        for sigma_adm, cumple in ((6.8, False), (6.9, True)):
            r = self._muro(2.6, 0.9, 30.0, 0.55, sigma_adm=sigma_adm)
            self.assertEqual((r["capacidad_portante"]["cumple"], r["cumple_todo"]),
                             (cumple, cumple), msg=sigma_adm)

    def test_el_pasivo_no_cuenta_para_el_deslizamiento(self):
        """H.6.7(b): se garantiza sin el empuje pasivo del frente. Se informa el factor con
        él, y el veredicto sale sin él."""
        r = self._muro(2.6, 0.9, 30.0, 0.53, D_empotramiento=1.0, usar_pasivo=True)
        self.assertGreater(r["deslizamiento"]["FS"], 1.6)
        self.assertAlmostEqual(r["deslizamiento"]["FS_sin_pasivo"], 1.5635, places=4)
        self.assertEqual((r["deslizamiento"]["cumple"], r["cumple_todo"]), (False, False))

    def test_desplante_de_un_metro(self):
        """H.6.7(a). Sin el dato no hay veredicto: decía «cumple»."""
        for D, cumple, no_cumple, falta in ((0.0, None, [], ["desplante"]), (0.8, False, ["desplante"], []),
                                            (1.0, True, [], [])):
            r = self._muro(2.6, 0.9, 30.0, 0.55, D_empotramiento=D)
            self.assertEqual((r["desplante"]["cumple"], r["cumple_todo"]), (cumple, cumple), msg=D)
            self.assertEqual((r["no_cumple"], r["falta"]), (no_cumple, falta), msg=D)
        # si algo de lo que sí se miró falla, no cumple aunque falte el dato
        r = self._muro(2.6, 0.9, 30.0, 0.55, sigma_adm=1.0, D_empotramiento=0.0)
        self.assertIs(r["cumple_todo"], False)
        self.assertEqual((r["no_cumple"], r["falta"]), (["capacidad portante"], ["desplante"]))


class TestSobrecargaSobreElRelleno(unittest.TestCase):
    """La sobrecarga es variable. Puede no estar, cubrir todo el relleno o quedar solo
    detrás del talón, donde empuja y no pesa. Cada chequeo se hace con la peor.

    Muro de 4.0 m y base de 2.6 m: sin sobrecarga, W = 14.160 Tn/m a 1.639 m de la punta
    y 4.80 Tn/m de empuje. Con q = 1 Tn/m², 1.333 Tn/m más de empuje a 2.0 m; sobre el
    talón pesa 1.40 Tn/m a 1.90 m."""

    def _muro(self, q, a_punta=0.9, L_base=2.6):
        return verificar(H=4.0, t_zapata=0.4, L_base=L_base, a_punta=a_punta,
                         t_pantalla=0.3, gamma_relleno=1.8, phi_grados=30.0,
                         sigma_adm=20.0, mu_friccion=0.55, q=q)

    def test_empuja_y_no_estabiliza(self):
        """Volcamiento: 23.203/(6.40 + 2.667) = 2.559. Deslizamiento: 0.55·14.16/6.133."""
        r = self._muro(1.0)
        self.assertAlmostEqual(r["volcamiento"]["FS"], 23.2032 / (6.4 + 8 / 3), places=6)
        self.assertAlmostEqual(r["deslizamiento"]["FS"], 0.55 * 14.16 / (4.8 + 4 / 3), places=6)
        self.assertNotIn("sobrecarga", [d["pieza"] for d in r["pesos"]["detalle"]])

    def test_la_excentricidad_es_la_mayor_de_las_tres(self):
        """Solo detrás del talón: x = (23.203 − 9.067)/14.16 = 0.9983 y e = 0.3017 m. En
        todo el relleno, e = 0.221 m, y sin ella 0.113 m."""
        r = self._muro(1.0)
        self.assertAlmostEqual(r["excentricidad"]["e_B"], 0.30166 / 2.6, places=5)
        self.assertEqual(r["excentricidad"]["sobrecarga"], "detrás del talón")

    def test_la_presion_es_la_mayor_de_las_tres(self):
        """Detrás del talón, 14.16/2.6·(1 + 6·0.30166/2.6) = 9.237 Tn/m²; en todo el
        relleno, 9.030. Con un talón de 3.4 m pesa más de lo que alivia: 10.012 contra
        9.544."""
        r = self._muro(1.0)
        self.assertAlmostEqual(r["presiones"]["sigma_max"], 9.2374, places=4)
        self.assertEqual(r["presiones"]["sobrecarga"], "detrás del talón")
        r = self._muro(1.0, a_punta=0.3, L_base=4.0)
        self.assertAlmostEqual(r["presiones"]["sigma_max"], 10.0115, places=4)
        self.assertEqual(r["presiones"]["sobrecarga"], "en todo el relleno")
        self.assertEqual(r["excentricidad"]["sobrecarga"], "detrás del talón")

    def test_con_la_resultante_hacia_el_talon_manda_sin_sobrecarga(self):
        """Punta de 2.5 m: e = 2.0 − (40.987 − 6.4)/14.208 = −0.434 m sin ella, y el
        empuje de la sobrecarga la acerca al centro."""
        exc = self._muro(1.0, a_punta=2.5, L_base=4.0)["excentricidad"]
        self.assertEqual(exc["sobrecarga"], "sin sobrecarga")
        self.assertAlmostEqual(exc["e"], -0.4343, places=4)
        self.assertAlmostEqual(exc["e_B"], 0.4343 / 4.0, places=4)

    def test_sin_sobrecarga_hay_un_solo_caso(self):
        r = self._muro(0.0)
        self.assertEqual(set(r["casos"]), {"sin sobrecarga"})
        self.assertEqual(set(self._muro(1.0)["casos"]),
                         {"sin sobrecarga", "detrás del talón", "en todo el relleno"})


# Geometría de MUROS EN VOLADIZO.xlsx, con la que se valida el módulo.
GEOM_DELGADA = dict(H=5.0, t_zapata=0.4, L_base=4.1, a_punta=0.4,
                    t_pantalla=0.3)
GEOM_ROBUSTA = dict(H=5.0, t_zapata=0.6, L_base=4.1, a_punta=0.9,
                    t_pantalla=0.5)
SUELO = dict(gamma_relleno=2.03, phi_grados=22.27)
MAT = dict(fc=210.0, fy=4200.0)


def _disenar(geom):
    """verificar() necesita H; disenar() no, porque lo lee del resultado."""
    r = verificar(sigma_adm=15.0, mu_friccion=0.65, D_empotramiento=1.0,
                  **geom, **SUELO)
    sin_H = {k: v for k, v in geom.items() if k != "H"}
    return r, disenar(r, **sin_H, **SUELO, **MAT)


class TestBarrasPorMetro(unittest.TestCase):

    def test_devuelve_barra_y_separacion(self):
        r = barras_por_metro(10.0)
        self.assertIn("@", r["texto"])
        self.assertGreater(r["s_cm"], 0)
        self.assertGreaterEqual(r["As_prov_cm2_m"], 10.0)

    def test_separacion_es_multiplo_de_2_5(self):
        for As in (3.0, 7.5, 12.0, 20.0, 35.0):
            s = barras_por_metro(As)["s_cm"]
            self.assertAlmostEqual(s % 2.5, 0.0, places=6, msg=f"As={As}")

    def test_respeta_separacion_maxima(self):
        # Un As chico no debe dar barras a 80 cm: hay tope de 30 cm
        self.assertLessEqual(barras_por_metro(1.0)["s_cm"], 30.0)

    def test_la_separacion_se_escribe_entera(self):
        """Salía «0.23 m» para 22.5 cm y «0.12 m» para 12.5: el paso del plano no era el
        de la cuenta, y con 0.23 el acero no alcanza."""
        for As, texto in ((12.0, 'Ø3/4" (#6) @ 0.225 m'), (30.0, 'Ø7/8" (#7) @ 0.125 m'),
                          (67.0, 'Ø1" (#8) @ 0.075 m'), (16.5, 'Ø1" (#8) @ 0.30 m')):
            self.assertEqual(barras_por_metro(As)["texto"], texto)

    def test_si_ninguna_barra_alcanza_lo_dice(self):
        """Con 80 cm²/m proponía Ø1" cada 7.5 cm, que son 68, sin avisar."""
        r = barras_por_metro(80.0)
        self.assertEqual(r["texto"], "no cabe en una capa")
        self.assertEqual((r["barra"], r["s_cm"], r["As_prov_cm2_m"]), ("", 0.0, 0.0))
        self.assertEqual(barras_por_metro(68.0)["As_prov_cm2_m"], 68.0)

    def test_as_cero(self):
        self.assertEqual(barras_por_metro(math.inf)["texto"], "sección insuficiente")
        r = barras_por_metro(0.0)
        self.assertEqual(r["As_prov_cm2_m"], 0.0)


class TestAceroPiezas(unittest.TestCase):

    def test_pantalla_manda_flexion_no_minimo(self):
        r = acero_pantalla(4.6, 0.3, 2.03, 22.27, 210.0, 4200.0)
        self.assertFalse(r["manda_minimo"])
        self.assertGreater(r["As_flexion_cm2_m"], r["As_min_cm2_m"])

    def test_pantalla_muy_baja_manda_minimo(self):
        r = acero_pantalla(0.8, 0.3, 2.03, 22.27, 210.0, 4200.0)
        self.assertTrue(r["manda_minimo"])
        self.assertEqual(r["As_req_cm2_m"], r["As_min_cm2_m"])

    def test_minimo_vertical_es_el_de_flexion(self):
        """C.14.1.2 manda el voladizo al capítulo C.10. El mínimo es el de C.10.5.1 o un
        tercio más que el calculado (C.10.5.3), y en la junta el vertical de C.14.3.2
        (C.15.8.2.2). Se ponía ese último solo: 3.6 donde van 8.2 cm²/m."""
        for h, As, minimo in ((3.3, 6.444, 8.282),              # C.10.5.1
                              (2.5, 2.751, 4.0 / 3.0 * 2.751),  # 4/3 del calculado
                              (1.5, 0.588, 3.6)):               # 0.0012·b·h en la junta
            r = acero_pantalla(h, 0.30, 1.8, 30.0, 210.0, 4200.0)
            self.assertAlmostEqual(r["As_flexion_cm2_m"], As, places=2, msg=h)
            self.assertAlmostEqual(r["As_min_cm2_m"], minimo, places=2, msg=h)
            self.assertAlmostEqual(r["As_req_cm2_m"], minimo, places=2, msg=h)
            self.assertTrue(r["manda_minimo"])

    def test_cuantias_mayores_con_barra_gruesa_o_acero_de_menor_grado(self):
        """C.14.3.2 y C.14.3.3: 0.0012 y 0.0020 valen hasta la barra No. 5 y con fy de
        420 MPa; si no, 0.0015 y 0.0025."""
        for t, fy, rho_v, rho_h in ((0.30, 4200.0, 0.0012, 0.0020), (0.30, 2800.0, 0.0015, 0.0025)):
            r = acero_pantalla(1.0, t, 1.8, 30.0, 210.0, fy)
            self.assertAlmostEqual(r["As_min_cm2_m"], rho_v * t * 1e4, places=6)
            self.assertAlmostEqual(r["As_horizontal_cm2_m"], rho_h * t * 1e4, places=6)
        r = acero_pantalla(6.0, 1.0, 1.8, 30.0, 210.0, 4200.0)
        self.assertIn("(#8)", r["refuerzo_horizontal"]["texto"])
        self.assertAlmostEqual(r["As_horizontal_cm2_m"], 25.0, places=6)

    def test_separacion_vertical_por_fisuracion(self):
        """C.10.6.4 con 5 cm de recubrimiento: 38·280/fs − 2.5·5 = 26.2 cm."""
        for h in (1.0, 2.5, 3.3, 4.6):
            r = acero_pantalla(h, 0.30, 1.8, 30.0, 210.0, 4200.0)
            self.assertLessEqual(r["refuerzo"]["s_cm"], 25.0)

    def test_punta_y_talon_que_no_existen_no_aplican(self):
        self.assertFalse(acero_punta(0.0, 0.4, [], 210.0, 4200.0)["aplica"])
        self.assertFalse(acero_talon(0.0, 0.4, 3.5, [], 210.0, 4200.0)["aplica"])


class TestCargasMayoradas(unittest.TestCase):
    """Las tres piezas con la envolvente de C.9.2.1. La zapata se arma con las reacciones
    que dan las cargas MAYORADAS (C.15.2.1), que no son las de servicio por un factor: se
    mayora el empuje más que el peso y la resultante se corre.

    Los valores salen de una cuenta aparte, que integra la presión por franjas."""

    MURO = dict(t_zapata=0.40, L_base=3.5, a_punta=0.8, t_pantalla=0.30)
    TODO, DETRAS, SIN = "en todo el relleno", "detrás del talón", "sin sobrecarga"

    def _disenar(self, q=1.0, muro=None, gamma_concreto=2.4, **otros):
        muro = {**self.MURO, **(muro or {})}
        r = verificar(H=4.0, gamma_relleno=1.8, phi_grados=30.0, sigma_adm=30.0,
                      mu_friccion=0.6, q=q, gamma_concreto=gamma_concreto, **muro)
        return disenar(r, gamma_relleno=1.8, phi_grados=30.0, q=q, fc=210.0, fy=4200.0,
                       **muro, **otros)

    def _revisar(self, d, **piezas):
        for nombre, (Mu, Vu, combinacion, *lugar) in piezas.items():
            with self.subTest(nombre):
                self.assertAlmostEqual(d[nombre]["Mu"], Mu, places=3)
                self.assertAlmostEqual(d[nombre]["Vu"], Vu, places=3)
                self.assertEqual(d[nombre]["combinacion"], combinacion)
                if lugar:
                    self.assertEqual(d[nombre]["sobrecarga"], lugar[0])

    def test_sin_sismo(self):
        self._revisar(self._disenar(), pantalla=(10.9210, 8.1408, "C.9-2"),
                      punta=(3.0696, 4.6367, "C.9-2", self.TODO),
                      talon=(9.8385, 7.3368, "C.9-2", self.DETRAS))

    def test_sin_sobrecarga(self):
        self._revisar(self._disenar(q=0.0), pantalla=(7.4650, 6.2208, "C.9-1"),
                      punta=(2.5347, 3.8236, "C.9-1", self.SIN),
                      talon=(6.7347, 5.6373, "C.9-7 sin sismo", self.SIN))

    def test_con_sismo(self):
        """El talón pide el doble que sin sismo, y el diseño no lo miraba."""
        d = self._disenar(kh=0.2)
        self._revisar(d, pantalla=(15.1716, 10.0751, "C.9-5"),
                      punta=(5.2717, 8.0581, "C.9-5", self.TODO),
                      talon=(20.4467, 12.8223, "C.9-5", self.TODO))
        self.assertEqual((d["kh"], d["kv"]), (0.2, 0.0))

    def test_con_componente_vertical(self):
        self._revisar(self._disenar(kh=0.2, kv=0.1), pantalla=(14.1867, 9.6191, "C.9-5"),
                      punta=(5.2401, 8.0229, "C.9-5"), talon=(19.5700, 12.5548, "C.9-5"))

    def test_la_inercia_usa_el_concreto_de_la_estabilidad(self):
        """Con 2.3 en vez de 2.4: 0.2·0.1·0.30·3.6²/2 = 0.0389 Tn·m menos."""
        d = self._disenar(kh=0.2, gamma_concreto=2.3)
        self.assertAlmostEqual(d["pantalla"]["Mu"], 15.1716 - 0.0389, places=3)

    def test_con_ka_impuesto(self):
        d = self._disenar(ka=0.5)
        for pieza, Mu in (("pantalla", 16.3814), ("punta", 4.0332), ("talon", 15.2237)):
            self.assertAlmostEqual(d[pieza]["Mu"], Mu, places=3)

    def test_el_cortante_mayor_del_talon_puede_no_estar_en_la_cara(self):
        """Sin punta la presión se junta contra la pantalla y en la cara quedan 5.59 Tn;
        a media luz del talón son 15.59, y el φVc es 18.7."""
        d = self._disenar(muro={"a_punta": 0.0}, kh=0.2)
        self.assertAlmostEqual(d["talon"]["Vu"], 15.5939, places=3)
        self.assertAlmostEqual(d["talon"]["Mu"], 31.3305, places=3)

    def test_punta_mas_corta_que_d_no_tiene_seccion_critica(self):
        d = self._disenar(muro={"a_punta": 0.30})
        self.assertAlmostEqual(d["punta"]["Mu"], 0.6553, places=3)
        self.assertEqual(d["punta"]["Vu"], 0.0)

    def test_base_que_se_despega_dentro_de_la_punta(self):
        d = self._disenar(muro={"L_base": 2.8}, kh=0.2)
        self.assertAlmostEqual(d["punta"]["Mu"], 10.4140, places=3)

    def test_la_reaccion_equilibra_la_carga(self):
        r = verificar(H=4.0, gamma_relleno=1.8, phi_grados=30.0, sigma_adm=30.0,
                      mu_friccion=0.6, q=1.0, **self.MURO)
        casos = reacciones_mayoradas(r["pesos"], 0.40, 3.5, 1.8, 30.0, q=1.0, kh=0.2)
        self.assertEqual({c["combinacion"] for c in casos},
                         {"C.9-1", "C.9-2", "C.9-5", "C.9-7", "C.9-7 sin sismo"})
        for c in casos:
            x0, x1 = c["contacto"]
            self.assertAlmostEqual((c["sigma_punta"] + c["sigma_talon"]) / 2 * (x1 - x0),
                                   c["W"], places=9)

    def test_si_la_resultante_se_sale_de_la_base_no_hay_seccion(self):
        d = self._disenar(muro={"L_base": 1.6}, kh=0.3)
        self.assertEqual(d["punta"]["Mu"], math.inf)
        self.assertFalse(d["punta"]["corte_cumple"])
        self.assertFalse(d["secciones_suficientes"])

    def test_sin_solucion_de_mononobe_okabe(self):
        d = self._disenar(kh=0.6)
        self.assertFalse(d["valido"])
        self.assertIn("θ", d["motivo"])
        with self.assertRaises(ValueError):
            acero_pantalla(3.6, 0.3, 1.8, 30.0, 210.0, 4200.0, kh=0.6)

    def test_el_acero_puesto_resiste_con_su_propio_d(self):
        """Se descontaban 7.5 cm hasta el centro de la barra, y son hasta su borde
        (C.7.7.1): 7.5 en la zapata, contra el suelo, y 5 en la pantalla, encofrada."""
        for kh in (0.0, 0.1, 0.2):
            d = self._disenar(kh=kh)
            for nombre, h, rec in (("pantalla", 30.0, 5.0), ("punta", 40.0, 7.5),
                                   ("talon", 40.0, 7.5)):
                p = d[nombre]
                db = {'Ø1/2"': 1.27, 'Ø5/8"': 1.59, 'Ø3/4"': 1.91, 'Ø7/8"': 2.22,
                      'Ø1"': 2.54}[p["refuerzo"]["barra"]]
                self.assertAlmostEqual(p["d_cm"], h - rec - db / 2.0, places=9)
                As = p["refuerzo"]["As_prov_cm2_m"]
                a = As * 4200.0 / (0.85 * 210.0 * 100.0)
                self.assertGreater((h - rec - db / 2.0) * 0.003 / (a / 0.85) - 0.003, 0.005)
                self.assertGreaterEqual(
                    0.9 * As * 4200.0 * (h - rec - db / 2.0 - a / 2.0) / 1e5, p["Mu"] - 0.02)


class TestSeccionInsuficiente(unittest.TestCase):
    """El diagnóstico correcto de un muro sub-dimensionado no es 'más acero',
    es 'sección más gruesa'. El módulo tiene que poder decirlo."""

    def test_geometria_delgada_no_cumple_corte(self):
        _, d = _disenar(GEOM_DELGADA)
        self.assertFalse(d["corte_cumple_todo"])

    def test_engrosar_resuelve_el_corte(self):
        _, d = _disenar(GEOM_ROBUSTA)
        self.assertTrue(d["corte_cumple_todo"])
        self.assertTrue(d["secciones_suficientes"])

    def test_engrosar_baja_el_acero_de_la_pantalla(self):
        _, delgada = _disenar(GEOM_DELGADA)
        _, robusta = _disenar(GEOM_ROBUSTA)
        self.assertLess(robusta["pantalla"]["As_req_cm2_m"],
                        delgada["pantalla"]["As_req_cm2_m"])

    def test_si_el_acero_no_cabe_en_una_capa_la_seccion_no_alcanza(self):
        r = acero_pantalla(9.5, 0.75, 1.8, 25.0, 210.0, 4200.0)
        self.assertEqual(r["refuerzo"]["texto"], "no cabe en una capa")
        self.assertLess(r["cuantia"]["rho"], r["cuantia"]["rho_max"])
        self.assertFalse(r["cuantia"]["seccion_suficiente"])

    def test_cada_barra_se_prueba_con_su_d(self):
        """Con el d de una barra de 1" (18.73) no alcanzaba; la de 7/8" tiene 18.89 y con
        25.8 cm²/m da φ·Mn = 15.37 para Mu = 15.31 Tn·m, con εt = 0.0049."""
        r = acero_pantalla(4.7, 0.25, 1.8, 32.0, 210.0, 4200.0)
        self.assertEqual(r["refuerzo"]["texto"], 'Ø7/8" (#7) @ 0.15 m')
        self.assertAlmostEqual(r["d_cm"], 18.89, places=9)
        self.assertTrue(r["cuantia"]["seccion_suficiente"])

    def test_el_cortante_tambien_elige_la_barra(self):
        """Con barra de 1" (la de menos acero) φVc es 25.21 y Vu 25.28; con 7/8", 25.31."""
        r = acero_pantalla(6.44, 0.49, 1.8, 28.0, 210.0, 4200.0, q=1.0)
        self.assertEqual(r["refuerzo"]["barra"], 'Ø7/8"')
        self.assertTrue(r["corte_cumple"])

    def test_si_ninguna_alcanza_muestra_la_que_cabe(self):
        r = acero_pantalla(5.5, 0.30, 1.8, 30.0, 210.0, 4200.0)
        self.assertFalse(r["cuantia"]["seccion_suficiente"])
        self.assertEqual(r["refuerzo"]["texto"], 'Ø1" (#8) @ 0.10 m')

    def test_la_cuantia_maxima_es_la_que_decide(self):
        """C.10.3.5 (εt ≥ 0.004) da 0.85²·210/4200·3/7 = 0.01548. Se mostraba 0.75·ρb,
        0.01594, y una sección rechazada aparecía por debajo del máximo."""
        for h in (3.6, 5.0, 5.3, 5.4, 5.5):
            c = acero_pantalla(h, 0.30, 1.8, 30.0, 210.0, 4200.0)["cuantia"]
            self.assertAlmostEqual(c["rho_max"], 0.0154821, places=7)
            self.assertEqual(c["seccion_suficiente"], c["rho"] <= c["rho_max"], h)

    def test_la_cuantia_es_la_del_acero_que_se_pone(self):
        r = acero_pantalla(3.6, 0.30, 1.8, 30.0, 210.0, 4200.0)
        self.assertAlmostEqual(r["cuantia"]["rho"],
                               r["refuerzo"]["As_prov_cm2_m"] / (100.0 * r["d_cm"]), places=9)

    def test_cuantia_siempre_reportada(self):
        _, d = _disenar(GEOM_ROBUSTA)
        for pieza in ("pantalla", "punta", "talon"):
            c = d[pieza]["cuantia"]
            self.assertIn("rho", c)
            self.assertIn("rho_max", c)
            self.assertGreater(c["rho_max"], 0.0)

    def test_un_ka_dado_no_se_mezcla_con_el_sismo(self):
        """El incremento de Mononobe-Okabe sale de φ: sumado a otro Ka no es de ningún
        suelo."""
        r, _ = _disenar(GEOM_ROBUSTA)
        geom = {k: v for k, v in GEOM_ROBUSTA.items() if k != "H"}
        disenar(r, **geom, **SUELO, **MAT, ka=0.51)
        disenar(r, **geom, **SUELO, **MAT, kh=0.1)
        with self.assertRaises(ValueError) as e:
            disenar(r, **geom, **SUELO, **MAT, ka=0.51, kh=0.1)
        self.assertIn("ka", str(e.exception))

    def test_el_veredicto_de_estabilidad_viaja_en_el_diseno(self):
        r, d = _disenar(GEOM_ROBUSTA)
        self.assertEqual(d["estabilidad_cumple"], r["cumple_todo"])


class TestLlaveCortante(unittest.TestCase):

    def test_sin_llave_no_aplica(self):
        r = llave_cortante(0.0, 1.0, 2.03, 22.27)
        self.assertFalse(r["aplica"])
        self.assertEqual(r["delta_Ep"], 0.0)

    def test_aporta_solo_el_incremento(self):
        """El pasivo que ya existía a la cota de la punta no es aporte nuevo:
        contarlo otra vez sería duplicarlo."""
        r = llave_cortante(0.5, 1.0, 2.03, 22.27)
        self.assertAlmostEqual(r["delta_Ep"],
                               r["Ep_con_llave"] - r["Ep_sin_llave"], places=9)
        self.assertGreater(r["delta_Ep"], 0.0)
        self.assertLess(r["delta_Ep"], r["Ep_con_llave"])

    def test_llave_mas_profunda_aporta_mas(self):
        poca = llave_cortante(0.3, 1.0, 2.03, 22.27)
        mucha = llave_cortante(0.8, 1.0, 2.03, 22.27)
        self.assertGreater(mucha["delta_Ep"], poca["delta_Ep"])


class TestMononobeOkabe(unittest.TestCase):
    """La verificación fuerte no viene de ninguna hoja: con kh=0 la fórmula
    TIENE que reducirse a Rankine. Si alguien la toca, esto lo caza."""

    def test_kh_cero_es_rankine(self):
        for phi in (20.0, 22.27, 30.0, 35.0, 40.0):
            kae = kae_mononobe_okabe(phi, kh=0.0)["kae"]
            self.assertAlmostEqual(kae, ka_rankine(phi), places=12,
                                   msg=f"φ={phi}")

    def test_kae_crece_con_kh(self):
        previo = 0.0
        for kh in (0.0, 0.05, 0.10, 0.15, 0.20):
            kae = kae_mononobe_okabe(30.0, kh=kh)["kae"]
            self.assertGreater(kae, previo, msg=f"kh={kh}")
            previo = kae

    def test_theta_es_arctan_kh_sobre_1_menos_kv(self):
        import math
        r = kae_mononobe_okabe(30.0, kh=0.15, kv=0.05)
        esperado = math.degrees(math.atan(0.15 / (1 - 0.05)))
        self.assertAlmostEqual(r["theta_grados"], esperado, places=9)

    def test_sismo_excesivo_no_devuelve_numero(self):
        """φ−θ−i<0: no hay solución real. Devolver un número ahí sería
        inventar capacidad que el talud no tiene."""
        r = kae_mononobe_okabe(20.0, kh=0.60)
        self.assertFalse(r["valido"])
        self.assertIsNone(r["kae"])
        self.assertIn("talud", r["motivo"])

    def test_kv_invalido(self):
        for coeficiente in (kae_mononobe_okabe, kpe_mononobe_okabe):
            with self.assertRaises(ValueError):
                coeficiente(30.0, kh=0.1, kv=1.0)

    def test_contra_el_equilibrio_de_la_cuna(self):
        """Los valores salen de buscar el plano de falla más desfavorable con el peso,
        la fricción y la inercia de la cuña, sin usar estas fórmulas."""
        for phi, kh, kv, kae, kpe in ((30.0, 0.20, 0.0, 0.47326, 2.62913),
                                      (35.0, 0.20, 0.0, 0.39559, 3.28549),
                                      (30.0, 0.20, 0.1, 0.49266, 2.58408),
                                      (22.27, 0.15, 0.0, 0.56942, 1.97854)):
            self.assertAlmostEqual(kae_mononobe_okabe(phi, kh, kv)["kae"], kae, places=5)
            self.assertAlmostEqual(kpe_mononobe_okabe(phi, kh, kv)["kpe"], kpe, places=5)

    def test_kpe_sin_sismo_es_rankine_y_baja_con_el(self):
        for phi in (15.0, 22.27, 30.0, 40.0):
            self.assertAlmostEqual(kpe_mononobe_okabe(phi, 0.0)["kpe"] / kp_rankine(phi),
                                   1.0, places=12)
            self.assertLess(kpe_mononobe_okabe(phi, 0.1)["kpe"], kp_rankine(phi))
        self.assertEqual(kpe_mononobe_okabe(10.0, 0.3)["valido"], False)


class TestEmpujeSismico(unittest.TestCase):

    def test_incremento_dinamico_va_mas_arriba(self):
        """Seed-Whitman: el ΔPae actúa a 0.6H, no a H/3. Poner todo a H/3
        subestima el momento, que es justo lo que el sismo empeora."""
        r = empuje_sismico(5.0, 2.03, 30.0, kh=0.15)
        self.assertAlmostEqual(r["brazo_estatico"], 5.0 / 3.0, places=9)
        self.assertAlmostEqual(r["brazo_dinamico"], 3.0, places=9)
        self.assertGreater(r["brazo_dinamico"], r["brazo_estatico"])

    def test_pae_se_descompone(self):
        r = empuje_sismico(5.0, 2.03, 30.0, kh=0.15)
        self.assertAlmostEqual(r["Pae"], r["Pa"] + r["delta_Pae"], places=9)
        self.assertGreater(r["delta_Pae"], 0.0)

    def test_sin_sismo_el_incremento_es_cero(self):
        r = empuje_sismico(5.0, 2.03, 30.0, kh=0.0)
        self.assertAlmostEqual(r["delta_Pae"], 0.0, places=9)
        self.assertAlmostEqual(r["M_volcador"], r["Pa"] * 5.0 / 3.0, places=9)

    def test_sin_sismo_no_hay_incremento_con_friccion_ni_con_talud(self):
        """La parte estática sale con el mismo talud y la misma fricción; con el Ka de
        Rankine, el talud de 15° dejaba un «incremento» sin sismo."""
        for otros in (dict(i_grados=15.0), dict(delta_grados=20.0), dict(beta_grados=5.0)):
            r = empuje_sismico(5.0, 2.03, 30.0, kh=0.0, **otros)
            self.assertAlmostEqual(r["delta_Pae"], 0.0, places=9, msg=otros)

    def test_la_componente_vertical_va_en_el_empuje(self):
        """Pae = ½·Kae·γ·H²·(1 − kv) = 0.5·0.49266·1.8·16·0.9."""
        r = empuje_sismico(4.0, 1.8, 30.0, kh=0.2, kv=0.1)
        self.assertAlmostEqual(r["Pae"], 0.5 * 0.49266 * 1.8 * 16 * 0.9, places=3)

    def test_la_sobrecarga_tambien_se_amplifica(self):
        """Ka·q·H a H/2 y (Kae − Ka)·q·H a 0.6·H."""
        sin_q, con_q = (empuje_sismico(4.0, 1.8, 30.0, kh=0.2, q=q) for q in (0.0, 1.5))
        self.assertAlmostEqual(con_q["E"] - sin_q["E"], 0.47326 * 1.5 * 4, places=3)
        self.assertAlmostEqual(con_q["M_volcador"] - sin_q["M_volcador"],
                               1.5 * 4 * (2.0 / 3 + (0.47326 - 1 / 3) * 2.4), places=3)
        self.assertEqual(con_q["Pae"], sin_q["Pae"])


class TestCoeficienteSismico(unittest.TestCase):
    """H.6.8 manda a H.5.2.5: kh ≥ 0.80·a_máx en suelos, con a_máx = Aa·Fa·I."""

    def test_ibague_suelo_c(self):
        self.assertAlmostEqual(coeficiente_sismico(0.20, 1.2), 0.192, places=12)
        self.assertAlmostEqual(coeficiente_sismico(0.20, 1.2, I=1.5), 0.288, places=12)

    def test_relaciones_de_la_tabla(self):
        for analisis, relacion in (("ninguno", 0.80), ("ninguno, en roca", 1.00),
                                   ("unidimensional", 0.67), ("bidimensional", 0.50)):
            self.assertAlmostEqual(coeficiente_sismico(0.25, 1.0, amplificacion=analisis),
                                   0.25 * relacion, places=12, msg=analisis)
        with self.assertRaises(ValueError):
            coeficiente_sismico(0.25, 1.0, amplificacion="espectral")


class TestVerificacionSismica(unittest.TestCase):

    GEOM = dict(H=5.0, t_zapata=0.6, L_base=4.1, a_punta=0.9, t_pantalla=0.5)

    def _correr(self, **extra):
        base = dict(gamma_relleno=2.03, phi_grados=30.0, sigma_adm=19.5,
                    mu_friccion=0.65, D_empotramiento=1.0)
        return verificar_sismo(**self.GEOM, **base, **extra)

    def test_sismo_exige_menos_pero_da_menos(self):
        """La tabla H.6.9-1 baja los mínimos (2.00, 1.05 y 1/4) porque el sismo es
        transitorio, pero el empuje sube: el margen se achica por los dos lados."""
        est = verificar(**self.GEOM, gamma_relleno=2.03, phi_grados=30.0,
                        sigma_adm=15.0, mu_friccion=0.65, D_empotramiento=1.0)
        sis = self._correr(kh=0.15)
        self.assertEqual(sis["volcamiento"]["minimo"], 2.0)
        self.assertEqual(sis["deslizamiento"]["minimo"], 1.05)
        self.assertEqual(sis["excentricidad"]["maximo"], 0.25)
        self.assertLess(sis["volcamiento"]["FS"], est["volcamiento"]["FS"])

    def test_la_llave_mejora_el_deslizamiento(self):
        sin_llave = self._correr(kh=0.15)
        con_llave = self._correr(kh=0.15, d_llave=0.6, phi_cimentacion=25.0,
                                 gamma_cimentacion=1.8)
        self.assertGreater(con_llave["deslizamiento"]["FS"],
                           sin_llave["deslizamiento"]["FS"])
        self.assertGreater(con_llave["deslizamiento"]["aporte_llave"], 0.0)

    def test_kv_alivia_el_peso_estabilizador(self):
        sin_kv = self._correr(kh=0.15)
        con_kv = self._correr(kh=0.15, kv=0.10)
        self.assertLess(con_kv["volcamiento"]["FS"], sin_kv["volcamiento"]["FS"])

    def test_sismo_imposible_se_reporta(self):
        r = verificar_sismo(**self.GEOM, gamma_relleno=2.03, phi_grados=20.0,
                            sigma_adm=19.5, mu_friccion=0.65, kh=0.60)
        self.assertFalse(r["valido"])
        self.assertIn("motivo", r)


class TestSismoContraLaCuentaAparte(unittest.TestCase):
    """Muro de 4.0 m, base de 3.5 m, kh = 0.2. Pesos: zapata 3.36, pantalla 2.592 y
    relleno 15.552 Tn/m, a 0.2, 2.2 y 2.2 m de altura. La inercia es 0.2·21.504 = 4.30
    Tn/m contra 6.82 del empuje, y no se contaba."""

    MURO = dict(H=4.0, t_zapata=0.4, L_base=3.5, a_punta=0.8, t_pantalla=0.3,
                gamma_relleno=1.8, phi_grados=30.0, sigma_adm=20.0)

    def _ver(self, r, fs_vol, fs_desl, e_B, sigma_max):
        self.assertAlmostEqual(r["volcamiento"]["FS"], fs_vol, places=4)
        self.assertAlmostEqual(r["deslizamiento"]["FS"], fs_desl, places=4)
        self.assertAlmostEqual(r["excentricidad"]["e_B"], e_B, places=4)
        self.assertAlmostEqual(r["presiones"]["sigma_max"], sigma_max, places=3)

    def test_sin_sobrecarga(self):
        """Volcamiento: 44.112/(6.40 + 2.015·2.4 + 0.2·40.589) = 2.279. Deslizamiento:
        0.6·21.504/(6.815 + 4.301) = 1.161."""
        r = verificar_sismo(**self.MURO, mu_friccion=0.6, kh=0.2, D_empotramiento=1.0)
        self._ver(r, 2.27924, 1.16073, 0.17105, 12.4517)
        self.assertTrue(r["cumple_todo"])

    def test_con_sobrecarga_manda_la_peor(self):
        """Completa: empuja, pesa y tiene inercia a la altura H."""
        r = verificar_sismo(**self.MURO, mu_friccion=0.6, kh=0.2, q=1.0)
        self._ver(r, 1.96300, 1.06328, 0.20898, 15.6453)
        self.assertEqual((r["volcamiento"]["cumple"], r["deslizamiento"]["cumple"],
                          r["cumple_todo"]), (False, True, False))
        self.assertEqual(set(r["casos"]), {"sin sobrecarga", "en todo el relleno"})

    def test_puede_mandar_el_caso_sin_sobrecarga(self):
        """Punta de 2.5 m: sin ella, la resultante queda más lejos del centro."""
        r = verificar_sismo(**{**self.MURO, "a_punta": 2.5, "L_base": 4.0},
                            mu_friccion=0.6, kh=0.05, q=1.0)
        self.assertEqual(r["excentricidad"]["sobrecarga"], "sin sobrecarga")
        self.assertEqual(r["volcamiento"]["sobrecarga"], "en todo el relleno")

    def test_con_componente_vertical(self):
        r = verificar_sismo(**self.MURO, mu_friccion=0.6, kh=0.2, kv=0.1, q=1.0)
        self._ver(r, 1.86395, 0.99760, 0.22503, 14.9031)

    def test_la_llave_empuja_contra_el_suelo_de_cimentacion(self):
        """Solo bajo la base y con Kpe: ½·1.756·1.7·0.8² + 2·1.8·√1.756·0.8 = 4.77 Tn/m."""
        r = verificar_sismo(**self.MURO, mu_friccion=0.35, kh=0.2, q=1.0, d_llave=0.8,
                            phi_cimentacion=20.0, gamma_cimentacion=1.7, cohesion=1.8,
                            D_empotramiento=1.0)
        self._ver(r, 1.96300, 0.96866, 0.20898, 15.6453)
        r = verificar_sismo(**self.MURO, mu_friccion=0.35, kh=0.2, kv=0.1, d_llave=0.8,
                            phi_cimentacion=20.0, gamma_cimentacion=1.7, cohesion=1.8)
        self.assertAlmostEqual(r["deslizamiento"]["FS"], 1.05835, places=4)
        with self.assertRaises(ValueError):
            verificar_sismo(**self.MURO, mu_friccion=0.35, kh=0.2, d_llave=0.8)

    def test_excentricidad_de_un_cuarto(self):
        """Sin punta, volcamiento 2.028 y deslizamiento 1.424 cumplen, y e/B = 0.253 no."""
        r = verificar_sismo(**{**self.MURO, "a_punta": 0.0, "L_base": 3.0, "sigma_adm": 21.0},
                            mu_friccion=0.6, kh=0.15)
        self.assertEqual((r["volcamiento"]["cumple"], r["deslizamiento"]["cumple"],
                          r["capacidad_portante"]["cumple"], r["excentricidad"]["cumple"],
                          r["cumple_todo"]), (True, True, True, False, False))

    def test_desplante_de_un_metro(self):
        for D, todo in ((0.0, None), (0.8, False), (1.0, True)):
            r = verificar_sismo(**self.MURO, mu_friccion=0.6, kh=0.2, D_empotramiento=D)
            self.assertIs(r["cumple_todo"], todo, msg=D)

    def test_la_llave_que_el_sismo_anula_dice_por_que(self):
        """Con φ < θ el suelo no da empuje pasivo. Se la descartaba callada."""
        dato = dict(mu_friccion=0.6, d_llave=0.8, gamma_cimentacion=1.7)
        r = verificar_sismo(**self.MURO, **dato, kh=0.3, phi_cimentacion=10.0)
        self.assertFalse(r["llave"]["aplica"])
        self.assertIn("φ < θ", r["llave"]["motivo"])
        self.assertNotIn("motivo", verificar_sismo(**self.MURO, **dato, kh=0.1, phi_cimentacion=20.0)["llave"])
        self.assertNotIn("motivo", verificar_sismo(**self.MURO, mu_friccion=0.6, kh=0.3)["llave"])


GEOM_GLOBAL = dict(H=5.0, t_zapata=0.6, L_base=4.1, a_punta=0.9,
                   t_pantalla=0.5, gamma_relleno=2.03)
PERFIL_TALUD = [(0.0, 0.0), (8.0, 0.0), (20.0, 6.0), (40.0, 6.0)]
SUELO_TALUD = [{"espesor": 20.0, "gamma": 1.9, "c": 2.5, "phi": 24.0}]
MALLA = dict(x_centros=(10.0, 20.0, 3), y_centros=(9.0, 18.0, 3),
             radios=(10.0, 20.0, 3))


class TestSobrecargaEquivalente(unittest.TestCase):
    """El relleno sobre el talón ya está en el perfil del terreno. Meterlo
    también como sobrecarga lo cuenta dos veces."""

    def test_solo_cuenta_el_concreto(self):
        sc = sobrecarga_equivalente(**GEOM_GLOBAL)
        pes = pesos_muro(**GEOM_GLOBAL)
        concreto = sum(d["W"] for d in pes["detalle"]
                       if d["pieza"] in ("zapata", "pantalla"))
        self.assertAlmostEqual(sc["W_concreto"], concreto, places=9)
        self.assertLess(sc["W_concreto"], pes["W"])

    def test_el_relleno_excluido_no_es_despreciable(self):
        """No es un detalle: en esta geometría el relleno es el 68 % del peso.
        Contarlo dos veces triplicaría la sobrecarga."""
        sc = sobrecarga_equivalente(**GEOM_GLOBAL)
        pes = pesos_muro(**GEOM_GLOBAL)
        self.assertGreater(sc["W_relleno_excluido"] / pes["W"], 0.5)

    def test_presion_es_peso_sobre_ancho(self):
        sc = sobrecarga_equivalente(**GEOM_GLOBAL)
        self.assertAlmostEqual(sc["presion"],
                               sc["W_concreto"] / GEOM_GLOBAL["L_base"],
                               places=9)

    def test_sobrecarga_externa_si_entra(self):
        """La q externa NO está en el perfil, así que esa sí se suma."""
        sin_q = sobrecarga_equivalente(**GEOM_GLOBAL)
        con_q = sobrecarga_equivalente(**GEOM_GLOBAL, q=2.0)
        self.assertGreater(con_q["presion"], sin_q["presion"])
        self.assertGreater(con_q["q_externa"], 0.0)


class TestEstabilidadGlobalDelMuro(unittest.TestCase):

    def test_devuelve_fs_y_veredicto(self):
        r = verificar_estabilidad_global(**GEOM_GLOBAL, perfil=PERFIL_TALUD,
                                         estratos=SUELO_TALUD, x_muro=8.0,
                                         **MALLA)
        self.assertTrue(r["valido"])
        self.assertGreater(r["FS"], 0.0)
        self.assertEqual(r["cumple"], r["FS"] >= r["minimo"])
        self.assertIn("xc", r["circulo"])

    def test_la_superficie_no_corta_la_zapata(self):
        """El modo es que se vaya todo el conjunto: pasa por DEBAJO de la zapata. Con el
        muro a media ladera el crítico salía por la mitad de la base."""
        malla = dict(x_centros=(8.0, 20.0, 4), y_centros=(7.0, 18.0, 4), radios=(6.0, 20.0, 4))
        libre = estabilidad_global.buscar_circulo_critico(PERFIL_TALUD, SUELO_TALUD, **malla)
        x_muro = libre["critico"]["x_ini"] - 2.0
        r = verificar_estabilidad_global(**GEOM_GLOBAL, perfil=PERFIL_TALUD, estratos=SUELO_TALUD,
                                         x_muro=x_muro, **malla)
        for x in (r["critico"]["x_ini"], r["critico"]["x_fin"]):
            self.assertFalse(x_muro < x < x_muro + GEOM_GLOBAL["L_base"])

    def test_con_sismo(self):
        quieto, sismo = (verificar_estabilidad_global(
            **GEOM_GLOBAL, perfil=PERFIL_TALUD, estratos=SUELO_TALUD, x_muro=8.0, kh=kh, **MALLA)
            for kh in (0.0, 0.15))
        self.assertLess(sismo["FS"], quieto["FS"])
        self.assertEqual((quieto["minimo"], sismo["minimo"]), (1.5, 1.05))

    def test_pasa_los_avisos_de_la_busqueda(self):
        chica = dict(x_centros=(14.0, 15.0, 2), y_centros=(12.0, 13.0, 2), radios=(16.0, 17.0, 2))
        r = verificar_estabilidad_global(**GEOM_GLOBAL, perfil=PERFIL_TALUD, estratos=SUELO_TALUD,
                                         x_muro=8.0, **chica)
        self.assertTrue(any("borde de la malla" in a for a in r["avisos"]))
        # y si todos los círculos cortan la zapata, no hay respuesta y se dice por qué
        chica["radios"] = (12.0, 13.0, 2)
        r = verificar_estabilidad_global(**GEOM_GLOBAL, perfil=PERFIL_TALUD, estratos=SUELO_TALUD,
                                         x_muro=8.0, **chica)
        self.assertFalse(r["valido"])
        self.assertIn("corta la zapata", r["motivo"])

    def test_doble_conteo_cambia_el_fs_de_forma_material(self):
        """La trampa NO es que el FS baje: es que cambia, y el signo depende
        de DONDE esta el muro.

        Un muro al PIE del talud carga la masa que resiste, asi que su peso
        SUBE el FS. Contar el relleno dos veces infla esa carga y hace que el
        conjunto parezca MAS seguro de lo que es — un error del lado
        inseguro, que es el peor. Con el muro en la corona pasa lo contrario.

        Por eso el modulo cuenta solo el concreto: el suelo ya esta en el
        perfil.
        """
        correcto = verificar_estabilidad_global(**GEOM_GLOBAL,
                                                perfil=PERFIL_TALUD,
                                                estratos=SUELO_TALUD,
                                                x_muro=8.0, **MALLA)
        pes = pesos_muro(**GEOM_GLOBAL)
        inflado = estabilidad_global.buscar_circulo_critico(
            PERFIL_TALUD, SUELO_TALUD, **MALLA,
            sobrecargas=[{"x_ini": 8.0, "x_fin": 8.0 + GEOM_GLOBAL["L_base"],
                          "q": pes["W"] / GEOM_GLOBAL["L_base"]}])
        # 8.0 es el pie del talud en PERFIL_TALUD: inflar la carga sube el FS
        self.assertGreater(inflado["FS"], correcto["FS"])
        diferencia = abs(inflado["FS"] - correcto["FS"]) / correcto["FS"]
        self.assertGreater(diferencia, 0.05)

    def test_carga_al_pie_estabiliza_y_en_corona_desestabiliza(self):
        """Mecanica de taludes: al pie la carga resiste la masa deslizante,
        en la corona la empuja. El signo del efecto no es una opinion."""
        base = estabilidad_global.buscar_circulo_critico(
            PERFIL_TALUD, SUELO_TALUD, **MALLA)
        pie = estabilidad_global.buscar_circulo_critico(
            PERFIL_TALUD, SUELO_TALUD, **MALLA,
            sobrecargas=[{"x_ini": 8.0, "x_fin": 12.0, "q": 8.6}])
        corona = estabilidad_global.buscar_circulo_critico(
            PERFIL_TALUD, SUELO_TALUD, **MALLA,
            sobrecargas=[{"x_ini": 20.0, "x_fin": 24.0, "q": 8.6}])
        self.assertGreater(pie["FS"], base["FS"])
        self.assertLess(corona["FS"], base["FS"])

    def test_suelo_mas_flojo_baja_el_fs(self):
        flojo = [{"espesor": 20.0, "gamma": 1.9, "c": 1.0, "phi": 15.0}]
        a = verificar_estabilidad_global(**GEOM_GLOBAL, perfil=PERFIL_TALUD,
                                         estratos=SUELO_TALUD, x_muro=8.0,
                                         **MALLA)
        b = verificar_estabilidad_global(**GEOM_GLOBAL, perfil=PERFIL_TALUD,
                                         estratos=flojo, x_muro=8.0, **MALLA)
        self.assertLess(b["FS"], a["FS"])

    def test_agua_baja_el_fs(self):
        seco = verificar_estabilidad_global(**GEOM_GLOBAL, perfil=PERFIL_TALUD,
                                            estratos=SUELO_TALUD, x_muro=8.0,
                                            **MALLA)
        mojado = verificar_estabilidad_global(**GEOM_GLOBAL,
                                              perfil=PERFIL_TALUD,
                                              estratos=SUELO_TALUD, x_muro=8.0,
                                              nivel_freatico=3.0, **MALLA)
        self.assertLess(mojado["FS"], seco["FS"])

    def test_malla_lejos_no_encuentra_circulo(self):
        r = verificar_estabilidad_global(**GEOM_GLOBAL, perfil=PERFIL_TALUD,
                                         estratos=SUELO_TALUD, x_muro=8.0,
                                         x_centros=(900.0, 900.0, 1),
                                         y_centros=(900.0, 900.0, 1),
                                         radios=(1.0, 1.0, 1))
        self.assertFalse(r["valido"])
        self.assertIn("sobrecarga", r)


class TestLlaveSinSismo(unittest.TestCase):
    """La llave solo contaba en el chequeo con sismo."""

    MURO = dict(H=5.0, t_zapata=0.5, L_base=3.2, a_punta=0.7, t_pantalla=0.35, gamma_relleno=1.8,
                phi_grados=30.0, sigma_adm=30.0, mu_friccion=0.45, D_empotramiento=1.0)
    LLAVE = dict(d_llave=0.6, phi_cimentacion=32.0, gamma_cimentacion=1.9)

    def test_a_mano(self):
        """Kp = tan²(61°) = 3.2546; el diente empuja ½·3.2546·1.9·0.6² = 1.113 Tn/m. El suelo de
        enfrente no cuenta (H.6.7(b)), aunque se declare el desplante."""
        sin, con = verificar(**self.MURO), verificar(**self.MURO, **self.LLAVE)
        s, c = sin["deslizamiento"], con["deslizamiento"]
        self.assertAlmostEqual(c["aporte_llave"], 1.1131, places=4)
        self.assertAlmostEqual(c["F_resistente"], s["F_resistente"] + 1.1131, places=4)
        self.assertAlmostEqual(c["FS_sin_pasivo"], (s["F_resistente"] + 1.1131) / 7.5, places=4)
        self.assertEqual((s["cumple"], c["cumple"]), (False, True))
        self.assertEqual(s["aporte_llave"], 0.0)
        for chequeo in ("volcamiento", "excentricidad", "capacidad_portante", "desplante"):
            self.assertEqual(sin[chequeo], con[chequeo])

    def test_la_cohesion_es_la_del_suelo_de_abajo(self):
        c = verificar(**self.MURO, **self.LLAVE, cohesion=0.5)["deslizamiento"]
        self.assertAlmostEqual(c["aporte_llave"], 1.1131 + 2 * 0.5 * math.sqrt(3.2546) * 0.6, places=3)

    def test_pide_el_suelo_contra_el_que_empuja(self):
        for falta in ("phi_cimentacion", "gamma_cimentacion"):
            datos = {k: v for k, v in self.LLAVE.items() if k != falta}
            with self.assertRaisesRegex(ValueError, "suelo de cimentación"):
                verificar(**self.MURO, **datos)
            with self.assertRaisesRegex(ValueError, "suelo de cimentación"):
                verificar_sismo(**self.MURO, kh=0.1, **datos)


class TestAguaDetrasDelMuro(unittest.TestCase):
    """H.6.5: agua detrás del muro. Con altura_agua = 0 todo queda como antes. Con agua, el
    relleno bajo el nivel freático empuja con γ' = γsat − γw, se suma el empuje del agua
    completo, la subpresión ocupa la base y el relleno saturado pesa más."""

    MURO = dict(H=4.0, t_zapata=0.4, L_base=3.0, a_punta=0.6, t_pantalla=0.3,
                gamma_relleno=1.8, phi_grados=30.0, sigma_adm=30.0, mu_friccion=0.6,
                D_empotramiento=1.0)

    def test_contra_la_integracion(self):
        """60 muros al azar, sumando tajadas de 1 cm o menos: empujes en la altura, pesos y
        subpresión en la base. Sin fórmulas de resultantes."""
        azar = random.Random(65)
        for _ in range(60):
            H, tz = azar.uniform(2, 6), azar.uniform(0.3, 0.6)
            L = H * azar.uniform(0.55, 0.95)
            a, tp, phi = L * azar.uniform(0.1, 0.3), azar.uniform(0.2, 0.5), azar.uniform(26, 36)
            g, q, hw = azar.uniform(1.6, 1.9), azar.choice((0, 0.5, 1.0)), H * azar.uniform(0.05, 1)
            gs, n = g + azar.uniform(0.05, 0.3), 600
            r = verificar(H, tz, L, a, tp, g, phi, 20.0, 0.5, q=q, altura_agua=hw, gamma_sat=gs)
            ka, dz, dx = math.tan(math.radians(45 - phi / 2)) ** 2, H / n, L / n
            suelo = agua = M_suelo = M_agua = U = M_U = 0.0
            for i in range(n):
                z, x = (i + 0.5) * dz, (i + 0.5) * dx
                u = max(hw - z, 0.0)
                total = g * (H - z) if z > hw else g * (H - hw) + gs * (hw - z)
                suelo, M_suelo = suelo + ka * (total - u) * dz, M_suelo + ka * (total - u) * z * dz
                agua, M_agua = agua + u * dz, M_agua + u * z * dz
                U, M_U = U + hw * x / L * dx, M_U + hw * x / L * x * dx
            talon, sat = L - a - tp, max(hw - tz, 0.0)
            w_talon = g * (H - tz - sat) + gs * sat
            pesos = {"zapata": (2.4 * tz * L, L / 2), "pantalla": (2.4 * tp * (H - tz), a + tp / 2),
                     "relleno": (w_talon * talon, L - talon / 2)}

            def carga(D, F_H, extra):
                piezas = [((F_H if k == "relleno" else D) * W, x) for k, (W, x) in pesos.items()]
                piezas.append((extra * talon, L - talon / 2))
                return sum(W for W, _ in piezas), sum(W * x for W, x in piezas)

            W, M = carga(1, 1, 0)
            Eq, M_q = ka * q * H, ka * q * H ** 2 / 2
            self.assertAlmostEqual(r["volcamiento"]["FS"] / (M / (M_suelo + M_agua + M_q + M_U)), 1, places=3)
            self.assertAlmostEqual(r["deslizamiento"]["FS"] / ((W - U) * 0.5 / (suelo + agua + Eq)), 1, places=3)
            lugares = ((0, 0), (1, 0), (1, 1)) if q else ((0, 0),)
            e = []
            for empuja, pesa in lugares:
                W, M = carga(1, 1, q * pesa)
                e.append(L / 2 - (M - M_suelo - M_agua - empuja * M_q - M_U) / (W - U) if W > U else math.inf)
            self.assertAlmostEqual(r["excentricidad"]["e_B"], max(map(abs, e)) / L, places=3)
            # las reacciones mayoradas: carga total, su lugar y lo que baja sobre el talón
            casos = iter(reacciones_mayoradas(r["pesos"], tz, L, g, phi, q=q, altura_agua=hw, gamma_sat=gs))
            for D, viva in ((1.4, 0.0), (1.2, 1.6), (0.9, 0.0)):
                for empuja, pesa in lugares if viva else ((0, 0),):
                    for F_H in (0.9, 1.6):
                        W, M = carga(D, F_H, viva * q * pesa)
                        caso = next(casos)
                        self.assertAlmostEqual(caso["W"] / W, 1, places=9)
                        M -= 1.6 * (M_suelo + M_agua) + viva * empuja * M_q
                        self.assertAlmostEqual(caso["excentricidad"] / L, 0.5 - M / W / L, places=3)
                        self.assertAlmostEqual(caso["w_talon"], F_H * w_talon + viva * q * pesa, places=9)
            self.assertIsNone(next(casos, None))

    def test_sin_agua_el_resultado_es_el_de_hoy(self):
        self.assertEqual(verificar(**self.MURO), verificar(**self.MURO, altura_agua=0.0))

    def test_empuje_con_agua_a_media_altura(self):
        # Ka = 1/3. Seco: ½·Ka·γ·2² = 1,2 con brazo 2,667. Bajo el agua: Ka·γ·2·2 = 2,4 con brazo 1;
        # Ka·½·γ'·2² = 0,667 con brazo 0,667 (γ' = 1,0). Agua: ½·γw·2² = 2,0 con brazo 0,667.
        e = empuje_activo(4.0, 1.8, 30.0, hw=2.0, gamma_sat=2.0)
        self.assertAlmostEqual(e["Ea"], 1.2 + 2.4 + 2 / 3, places=4)
        self.assertAlmostEqual(e["Eagua"], 2.0, places=6)
        self.assertAlmostEqual(e["E"], 6.2667, places=4)
        self.assertAlmostEqual(e["M_volcador"], 72.376 / 9.81, places=4)
        self.assertAlmostEqual(e["brazo"], e["M_volcador"] / e["E"], places=9)

    def test_agua_hasta_arriba_con_gamma_sat_igual_al_agua_deja_solo_agua(self):
        # γ = γsat = γw: el relleno no pesa de más que el agua (γ' = 0)
        e = empuje_activo(4.0, 1.0, 30.0, hw=4.0, gamma_sat=1.0)
        self.assertAlmostEqual(e["Ea"], 0.0, places=12)
        self.assertAlmostEqual(e["E"], 8.0, places=9)
        self.assertAlmostEqual(e["brazo"], 4.0 / 3.0, places=9)

    def test_gamma_sat_igual_al_agua_quita_el_peso_efectivo_bajo_el_nivel(self):
        # γ = γsat = γw = 1: seco ½·(1/3)·1·2² = 0,667 y rectángulo (1/3)·1·2·2 = 1,333; sin
        # triángulo saturado, que sería ½·(1/3)·γ'·2² con γ' = 0.
        e = empuje_activo(4.0, 1.0, 30.0, hw=2.0, gamma_sat=1.0)
        self.assertAlmostEqual(e["Ea"], 2.0, places=9)
        self.assertAlmostEqual(e["Esat"], 4 / 3, places=9)

    def test_cuenta_a_mano_con_agua_a_media_altura(self):
        r = verificar(**self.MURO, altura_agua=2.0, gamma_sat=2.0)
        self.assertAlmostEqual(r["volcamiento"]["FS"], 2.5498, places=3)
        self.assertAlmostEqual(r["deslizamiento"]["FS_sin_pasivo"], 1.6039, places=3)
        self.assertAlmostEqual(r["excentricidad"]["e_B"], 0.0875, places=4)
        self.assertAlmostEqual(r["presiones"]["sigma_max"], 8.5145, places=3)
        self.assertAlmostEqual(r["agua"]["U_Tn_m"], 3.0, places=9)
        self.assertAlmostEqual(r["agua"]["E_agua_Tn_m"], 2.0, places=9)
        self.assertEqual(r["no_cumple"], ["volcamiento"])
        self.assertFalse(r["cumple_todo"])

    def test_la_subpresion_resta_del_peso_en_el_deslizamiento(self):
        r = verificar(**self.MURO, altura_agua=2.0, gamma_sat=2.0)
        W = r["pesos"]["W"]
        self.assertAlmostEqual(r["deslizamiento"]["F_resistente"], (W - 3.0) * 0.6, places=9)

    def test_la_subpresion_suma_al_volcamiento(self):
        r = verificar(**self.MURO, altura_agua=2.0, gamma_sat=2.0)
        M_est = r["volcamiento"]["M_estabilizador"]
        self.assertAlmostEqual(r["volcamiento"]["M_volcador"], r["empuje"]["M_volcador"]
                               + 3.0 * 2 * 3.0 / 3, places=9)
        self.assertAlmostEqual(r["volcamiento"]["FS"], M_est / r["volcamiento"]["M_volcador"],
                               places=12)

    def test_sigma_max_con_la_carga_total_y_la_excentricidad_con_la_efectiva(self):
        # σmáx se revisa con la carga total (no se le resta la subpresión). e/B sale de la
        # resultante efectiva. Aquí la resultante cae hacia la punta, donde la subpresión vale
        # cero: la presión de la punta no cambia y el σmáx efectivo da lo mismo (8,51).
        r = verificar(**self.MURO, altura_agua=2.0, gamma_sat=2.0)
        self.assertAlmostEqual(r["presiones"]["sigma_max"], 8.5145, places=3)
        W_efectivo, e = r["pesos"]["W"] - 3.0, r["excentricidad"]["e"]
        self.assertGreater(e, 0.0)
        sigma_toe_efectiva = W_efectivo / 3.0 * (1 + 6 * e / 3.0)
        self.assertAlmostEqual(sigma_toe_efectiva, r["presiones"]["sigma_max"], places=3)

    def test_si_el_talon_manda_la_subpresion_no_baja_sigma_max(self):
        # Resultante hacia el talón: la subpresión bajaría el σ del talón en γw·hw (0,40). No se
        # resta: σmáx queda con la carga total (3,89); la efectiva daría 3,49.
        r = verificar(H=2.0, t_zapata=0.4, L_base=3.7, a_punta=0.3, t_pantalla=0.25,
                      gamma_relleno=1.8, phi_grados=36.0, sigma_adm=30.0, mu_friccion=0.6,
                      D_empotramiento=1.0, altura_agua=0.4, gamma_sat=2.0)
        c = r["casos"]["sin sobrecarga"]
        self.assertLess(c["excentricidad"], 0.0)
        self.assertAlmostEqual(c["sigma_max"], 3.8884, places=3)
        self.assertAlmostEqual(c["sigma_max"], c["sigma_talon"], places=9)
        self.assertAlmostEqual(c["sigma_talon"] - 0.4, 3.4884, places=3)

    def test_talon_saturado_pesa_con_gamma_sat_bajo_el_agua(self):
        p = pesos_muro(4.0, 0.4, 3.0, 0.6, 0.3, 1.8, altura_agua=2.0, gamma_sat=2.0)
        self.assertAlmostEqual(p["w_relleno_m2"], 2 * 1.8 + 1.6 * 2.0, places=9)
        self.assertAlmostEqual(p["W"] - pesos_muro(4.0, 0.4, 3.0, 0.6, 0.3, 1.8)["W"],
                               2.1 * 1.6 * (2.0 - 1.8), places=6)
        # su centro, sobre la zapata: (3.6·2.6 + 3.2·0.8)/6.8 = 1.753
        self.assertAlmostEqual(p["detalle"][2]["altura"], 0.4 + 11.92 / 6.8, places=9)

    def test_pantalla_lleva_el_agua_que_queda_sobre_la_zapata(self):
        # La pantalla mide 3,6 m desde el arranque. El agua está a 2,0 m de la base, es decir
        # 1,6 m sobre el arranque (hw_pantalla = 2,0 − 0,4). Bajo ella, 2,0 m de suelo seco.
        # Momento en el arranque, con factor 1,6: seco 2,720 + rect 1,536 + tri 0,228 + agua 0,683
        # = 5,166 ×1,6 = 8,266. Cortante: 1,6 ×(1,200 + 1,920 + 0,427 + 1,280) = 7,723.
        d = acero_pantalla(3.6, 0.3, 1.8, 30.0, 210.0, 4200.0, hw_pantalla=1.6, gamma_sat=2.0)
        self.assertAlmostEqual(d["Mu"], 8.266, places=2)
        self.assertAlmostEqual(d["Vu"], 7.723, places=2)

    def test_disenar_toma_el_agua_del_resultado_de_verificar(self):
        r = verificar(**self.MURO, altura_agua=2.0, gamma_sat=2.0)
        d = disenar(r, t_pantalla=0.3, a_punta=0.6, t_zapata=0.4, L_base=3.0,
                    gamma_relleno=1.8, phi_grados=30.0, fc=210.0, fy=4200.0)
        self.assertAlmostEqual(d["pantalla"]["Mu"], 8.266, places=2)

    def test_validaciones_del_agua(self):
        with self.assertRaises(ValueError):
            verificar(**self.MURO, altura_agua=-0.1, gamma_sat=2.0)
        with self.assertRaises(ValueError):
            verificar(**self.MURO, altura_agua=4.5, gamma_sat=2.0)
        with self.assertRaises(ValueError):
            verificar(**self.MURO, altura_agua=2.0)
        with self.assertRaises(ValueError):
            verificar(**{**self.MURO, "gamma_relleno": 1.8}, altura_agua=2.0, gamma_sat=1.7)
        with self.assertRaises(ValueError):
            verificar(**{**self.MURO, "gamma_relleno": 0.8}, altura_agua=2.0, gamma_sat=0.9)

    def test_con_sismo_y_agua_no_se_calcula(self):
        with self.assertRaises(ValueError):
            verificar_sismo(H=4.0, t_zapata=0.4, L_base=3.0, a_punta=0.6, t_pantalla=0.3,
                            gamma_relleno=1.8, phi_grados=30.0, sigma_adm=30.0,
                            mu_friccion=0.6, kh=0.2, altura_agua=2.0, gamma_sat=2.0)
        with self.assertRaises(ValueError):
            acero_pantalla(3.6, 0.3, 1.8, 30.0, 210.0, 4200.0, hw_pantalla=1.6,
                           gamma_sat=2.0, kh=0.2)
        # con el agua por debajo del arranque de la pantalla también empuja en la zapata
        r = verificar(**self.MURO, altura_agua=0.3, gamma_sat=2.0)
        with self.assertRaises(ValueError):
            disenar(r, t_pantalla=0.3, a_punta=0.6, t_zapata=0.4, L_base=3.0, gamma_relleno=1.8,
                    phi_grados=30.0, fc=210.0, fy=4200.0, kh=0.2)

    def test_la_respuesta_dice_que_pone_el_agua_y_recuerda_el_drenaje(self):
        r = verificar(**self.MURO, altura_agua=2.0, gamma_sat=2.0)
        self.assertIn("H.6.5", r["drenaje"])
        self.assertIn("drenaje", r["drenaje"])
        self.assertEqual(verificar(**self.MURO)["agua"]["altura_m"], 0.0)


class TestTalonInvertido(unittest.TestCase):
    """Talón con tracción abajo: la reacción vence al peso del talón en alguna combinación. La
    cara inferior lo toma (recubrimiento de zapata y mínimo de C.10.5.4). Pasa en muros anchos
    con un relleno que empuja poco."""

    INVERTIDO = dict(H=2.817, t_zapata=0.345, L_base=4.177, a_punta=1.618, t_pantalla=0.443,
                     gamma_relleno=1.463, phi_grados=43.86, sigma_adm=11.68, mu_friccion=0.537,
                     D_empotramiento=1.0)

    def _talon(self, muro, q):
        r = verificar(**muro, q=q)
        pes = r["pesos"]
        reac = reacciones_mayoradas(pes, muro["t_zapata"], muro["L_base"],
                                    muro["gamma_relleno"], muro["phi_grados"], q=q)
        return acero_talon(pes["L_talon"], muro["t_zapata"], muro["L_base"], reac, 210.0, 4200.0)

    def test_el_momento_invertido_va_a_la_cara_inferior(self):
        t = self._talon(self.INVERTIDO, q=0.519)
        self.assertLess(t["Mu"], 0.0)                       # la cara superior no tracciona
        self.assertTrue(t["inferior"]["aplica"])
        self.assertAlmostEqual(t["inferior"]["Mu"], 0.7398, places=3)
        self.assertEqual(t["inferior"]["combinacion"], "C.9-1")

    def test_si_el_invertido_es_chico_manda_el_minimo(self):
        t = self._talon(self.INVERTIDO, q=0.519)
        self.assertTrue(t["inferior"]["manda_minimo"])
        self.assertAlmostEqual(t["inferior"]["As_req_cm2_m"], 0.0018 * 0.345 * 1e4, places=6)
        self.assertEqual(t["inferior"]["refuerzo"]["barra"], "Ø1/2\"")
        # cara contra el suelo: recubrimiento de zapata, 7,5 cm hasta el borde de la barra
        self.assertAlmostEqual(t["inferior"]["d_cm"], 34.5 - 7.5 - 1.27 / 2, places=6)

    def test_sin_talon(self):
        muro = dict(H=3.0, t_zapata=0.5, L_base=2.0, a_punta=1.5, t_pantalla=0.5, gamma_relleno=1.8,
                    phi_grados=30.0, sigma_adm=30.0, mu_friccion=0.6)
        d = disenar(verificar(**muro), 0.5, 1.5, 0.5, 2.0, 1.8, 30.0, 210.0, 4200.0)
        self.assertEqual((d["talon"]["aplica"], d["talon"]["inferior"]["aplica"]), (False, False))
        self.assertTrue(d["secciones_suficientes"])

    def test_una_seccion_que_no_aguanta_el_invertido_no_pasa(self):
        """Una losa de 0.30 con 19 m de talón: solo falla por abajo."""
        ancho = dict(H=5.0, t_zapata=0.30, L_base=22.0, a_punta=2.0, t_pantalla=0.9,
                     gamma_relleno=1.6, phi_grados=44.0, sigma_adm=30.0, mu_friccion=0.6)
        d = disenar(verificar(**ancho), 0.9, 2.0, 0.30, 22.0, 1.6, 44.0, 210.0, 4200.0)
        for pieza in ("pantalla", "punta", "talon"):
            self.assertTrue(d[pieza]["cuantia"]["seccion_suficiente"])
        self.assertFalse(d["talon"]["inferior"]["cuantia"]["seccion_suficiente"])
        self.assertFalse(d["secciones_suficientes"])

    def test_sin_inversion_la_cara_inferior_no_aplica(self):
        t = self._talon(dict(H=4.0, t_zapata=0.4, L_base=3.0, a_punta=0.6, t_pantalla=0.3,
                             gamma_relleno=1.8, phi_grados=30.0, sigma_adm=30.0,
                             mu_friccion=0.6, D_empotramiento=1.0), q=0.0)
        self.assertFalse(t["inferior"]["aplica"])

    def test_el_inferior_puede_mandar_la_flexion(self):
        # Talón de 9,6 m con tracción abajo de 8,3 Tn·m/m: el mínimo no alcanza, el armado sí.
        muro = dict(H=8.139, t_zapata=0.327, L_base=12.556, a_punta=3.492, t_pantalla=0.538,
                    gamma_relleno=1.678, phi_grados=43.44, sigma_adm=12.05, mu_friccion=0.496,
                    D_empotramiento=1.0)
        t = self._talon(muro, q=0.0)
        self.assertFalse(t["inferior"]["manda_minimo"])
        self.assertAlmostEqual(t["inferior"]["Mu"], 8.2772, places=3)
        self.assertAlmostEqual(t["inferior"]["As_req_cm2_m"], 9.4666, places=3)
        self.assertAlmostEqual(t["inferior"]["d_cm"], 24.245, places=3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
