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
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import estabilidad_global
from engine.muro_contencion import (acero_pantalla, acero_punta, acero_talon,
                                     barras_por_metro, coeficiente_sismico,
                                     disenar, empuje_activo,
                                     empuje_pasivo, empuje_sismico,
                                     kae_mononobe_okabe, ka_rankine,
                                     kp_rankine, kpe_mononobe_okabe,
                                     llave_cortante,
                                     presiones_base, pesos_muro,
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
        self.assertIsInstance(self.r["cumple_todo"], bool)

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
                         sigma_adm=sigma_adm, mu_friccion=mu, **otros)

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
        """H.6.7(a). Sin el dato no se revisa, y se dice."""
        for D, cumple, todo in ((0.0, None, True), (0.8, False, False), (1.0, True, True)):
            r = self._muro(2.6, 0.9, 30.0, 0.55, D_empotramiento=D)
            self.assertEqual((r["desplante"]["cumple"], r["cumple_todo"]), (cumple, todo),
                             msg=D)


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

    def test_horizontal_usa_cuantia_mayor_que_vertical(self):
        r = acero_pantalla(4.6, 0.3, 2.03, 22.27, 210.0, 4200.0)
        self.assertGreater(r["As_horizontal_cm2_m"], r["As_min_cm2_m"])

    def test_punta_sin_punta_no_aplica(self):
        r = acero_punta(0.0, 0.4, 14.0, 5.0, 4.1, 210.0, 4200.0)
        self.assertFalse(r["aplica"])

    def test_talon_sin_talon_no_aplica(self):
        r = acero_talon(0.0, 0.4, 4.6, 2.03, 5.0, 210.0, 4200.0)
        self.assertFalse(r["aplica"])

    def test_talon_mas_largo_pide_mas_acero(self):
        corto = acero_talon(1.0, 0.4, 4.6, 2.03, 5.0, 210.0, 4200.0)
        largo = acero_talon(2.5, 0.4, 4.6, 2.03, 5.0, 210.0, 4200.0)
        self.assertGreater(largo["As_req_cm2_m"], corto["As_req_cm2_m"])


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

    def test_cuantia_siempre_reportada(self):
        _, d = _disenar(GEOM_ROBUSTA)
        for pieza in ("pantalla", "punta", "talon"):
            c = d[pieza]["cuantia"]
            self.assertIn("rho", c)
            self.assertIn("rho_max", c)
            self.assertGreater(c["rho_max"], 0.0)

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
        r = verificar_sismo(**self.MURO, mu_friccion=0.6, kh=0.2)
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
        for D, todo in ((0.0, True), (0.8, False), (1.0, True)):
            r = verificar_sismo(**self.MURO, mu_friccion=0.6, kh=0.2, D_empotramiento=D)
            self.assertEqual(r["cumple_todo"], todo, msg=D)


GEOM_GLOBAL = dict(H=5.0, t_zapata=0.6, L_base=4.1, a_punta=0.9,
                   t_pantalla=0.5, gamma_relleno=2.03)
PERFIL_TALUD = [(0.0, 0.0), (8.0, 0.0), (20.0, 6.0), (40.0, 6.0)]
SUELO_TALUD = [{"espesor": 20.0, "gamma": 1.9, "c": 2.5, "phi": 24.0}]
MALLA = dict(x_centros=(10.0, 20.0, 5), y_centros=(9.0, 18.0, 5),
             radios=(10.0, 20.0, 5))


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


if __name__ == "__main__":
    unittest.main(verbosity=2)
