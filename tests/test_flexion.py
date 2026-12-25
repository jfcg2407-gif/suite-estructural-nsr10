"""
Pruebas de engine/flexion.py — la fórmula ÚNICA de flexión del repo.

`TestConsistenciaEntreModulos` es el motivo de que este módulo exista. El
cálculo del bloque de compresión estaba copiado en `zapatas.py` y en
`muro_contencion.py`, y `cabezal_pilotes.py` iba a ser la tercera copia. Es la
misma situación que la auditoría de 2026-07-11 encontró con el parser de
secciones: copias que divergen solas y una divergencia que no se ve hasta que
sale un resultado mal.

Los módulos conservan wrappers finos porque cada uno tiene su firma y sus
unidades. Esta batería exige que TODOS den el mismo número sobre la misma
entrada física. Si alguien vuelve a implementar la fórmula por su cuenta, acá
se cae.
"""
import itertools
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from engine import flexion, muro_contencion, zapatas
from engine.muro_contencion import _as_flexion as as_muro
from engine.zapatas import _as_flexion as as_zapata

# Casos con las unidades del repo: Mu en Tn·m, dimensiones en cm, f'c y fy en
# kg/cm². Cubren desde un momento chico hasta uno que exige mucha sección.
CASOS = [
    # (Mu, b_cm, d_cm, fc, fy)
    (5.0, 100.0, 22.5, 210.0, 4200.0),
    (20.767, 100.0, 42.5, 210.0, 4200.0),   # pantalla del muro de referencia
    (32.572, 255.0, 34.05, 210.0, 4200.0),  # zapata de la hoja de Jorge
    (75.0, 100.0, 52.5, 280.0, 4200.0),
    (150.0, 250.0, 82.5, 350.0, 4200.0),
]


class TestConsistenciaEntreModulos(unittest.TestCase):
    """Todos los caminos tienen que llegar al mismo número."""

    def test_muro_coincide_con_el_motor(self):
        for Mu, b, d, fc, fy in CASOS:
            if b != 100.0:
                continue                     # el muro siempre es franja de 1 m
            self.assertAlmostEqual(as_muro(Mu, d, fc, fy),
                                   flexion.as_flexion(Mu, b, d, fc, fy),
                                   places=12, msg=f"Mu={Mu}")

    def test_zapata_coincide_con_el_motor_salvo_redondeo(self):
        """zapatas.py redondea a 2 decimales porque sus pruebas de regresión
        contra la hoja de Jorge esperan ese formato. La diferencia no puede
        pasar de medio centésimo."""
        for Mu, b, d, fc, fy in CASOS:
            mio = as_zapata(Mu, b, d, fc, fy)
            motor = flexion.as_flexion(Mu, b, d, fc, fy)
            self.assertLessEqual(abs(mio - motor), 0.005, msg=f"Mu={Mu}")

    def test_los_dos_wrappers_entre_si(self):
        for Mu, b, d, fc, fy in CASOS:
            if b != 100.0:
                continue
            self.assertAlmostEqual(as_muro(Mu, d, fc, fy),
                                   as_zapata(Mu, b, d, fc, fy),
                                   places=2, msg=f"Mu={Mu}")


class TestAsMinimo(unittest.TestCase):

    def test_c_10_5_1(self):
        """En MPa y mm: 1.4/411.88·1000·243.65 = 828.2 mm²; desde f'c = 31.4 MPa manda
        0.25·√f'c, que con 34.3 es 1.465 MPa: 866.4 mm²."""
        self.assertAlmostEqual(flexion.as_minimo(100.0, 24.365, 210.0, 4200.0), 8.2817, places=3)
        self.assertAlmostEqual(flexion.as_minimo(100.0, 24.365, 350.0, 4200.0), 8.6641, places=3)


class TestAsFlexion(unittest.TestCase):

    def test_momento_cero_no_pide_acero(self):
        self.assertEqual(flexion.as_flexion(0.0, 100.0, 40.0, 210.0, 4200.0),
                         0.0)

    def test_dimensiones_invalidas_devuelven_cero(self):
        """Un canto o ancho no positivo no es excepción: es que no hay sección
        que calcular. Lo cubre el mínimo por retracción."""
        self.assertEqual(flexion.as_flexion(10.0, 100.0, 0.0, 210.0, 4200.0),
                         0.0)
        self.assertEqual(flexion.as_flexion(10.0, 0.0, 40.0, 210.0, 4200.0),
                         0.0)

    def test_signo_del_momento_no_importa(self):
        pos = flexion.as_flexion(30.0, 100.0, 40.0, 210.0, 4200.0)
        neg = flexion.as_flexion(-30.0, 100.0, 40.0, 210.0, 4200.0)
        self.assertAlmostEqual(pos, neg, places=12)

    def test_mas_momento_mas_acero(self):
        previo = 0.0
        for Mu in (5.0, 15.0, 30.0, 60.0):
            As = flexion.as_flexion(Mu, 100.0, 40.0, 210.0, 4200.0)
            self.assertGreater(As, previo, msg=f"Mu={Mu}")
            previo = As

    def test_mas_canto_menos_acero(self):
        delgada = flexion.as_flexion(30.0, 100.0, 25.0, 210.0, 4200.0)
        gruesa = flexion.as_flexion(30.0, 100.0, 60.0, 210.0, 4200.0)
        self.assertLess(gruesa, delgada)

    def test_contra_la_seccion_por_deformaciones(self):
        """Los valores salen de buscar el eje neutro, sin usar la fórmula del acero. El
        segundo, el cuarto y el último están en transición (φ < 0.90)."""
        for caso, As in (((24.0, 30, 45, 210, 4200), 16.4746),
                         ((26.3, 30, 45, 210, 4200), 20.4009),
                         ((20.0, 30, 45, 210, 2800), 19.9487),
                         ((13.8, 20, 40, 210, 4200), 11.2108),
                         ((33.5, 30, 45, 280, 5600), 17.4131),
                         ((36.0, 100, 25, 280, 4200), 48.2835)):
            r = flexion.as_flexion(*caso, detalle=True)
            self.assertAlmostEqual(r["As_cm2"], As, places=3, msg=caso)
            self.assertTrue(r["permitida"], msg=caso)
        r = flexion.as_flexion(26.3, 30, 45, 210, 4200, detalle=True)
        self.assertEqual((r["phi"], r["eps_t"]), (0.83, 0.00417))

    def test_el_momento_maximo_de_la_seccion(self):
        """Hasta εt = 0.004 (C.10.3.5). Con acero de 5600 el máximo está antes, en 0.005:
        de ahí en adelante φ baja más rápido de lo que sube Mn."""
        for b, d, fc, fy, maximo in ((30, 45, 210, 4200, 26.3307), (30, 45, 280, 5600, 34.8673)):
            for Mu, cabe in ((maximo - 0.001, True), (maximo + 0.001, False)):
                r = flexion.as_flexion(Mu, b, d, fc, fy, detalle=True)
                self.assertEqual(r["permitida"], cabe, msg=(fy, Mu))

    def test_si_el_momento_no_cabe_ningun_acero_alcanza(self):
        """Daba −73.686 cm² y «permitida»; quien toma el mayor con el mínimo armaba el
        mínimo. En la segunda sección oscilaba sin avisar."""
        for caso in ((200.0, 30, 10, 210, 4200), (8.0, 20, 20, 210, 4200)):
            self.assertEqual(flexion.as_flexion(*caso), math.inf)
            r = flexion.as_flexion(*caso, detalle=True)
            self.assertFalse(r["permitida"])
            self.assertIn("ningún acero", r["avisos"][0])

    def test_en_todo_el_rango_equilibra_o_avisa(self):
        b, d = 30.0, 45.0
        for fc, fy, k in itertools.product((175, 210, 350, 490), (2800, 4200, 5600), range(1, 56)):
            Mu = 0.01 * k * fc * b * d * d / 1e5
            r = flexion.as_flexion(Mu, b, d, fc, fy, detalle=True)
            As, caso = r["As_cm2"], (fc, fy, k)
            cuantia = flexion.chequeo_cuantia(As, b, d, fc, fy)
            if r["permitida"]:
                self.assertTrue(cuantia["seccion_suficiente"], msg=caso)
                c = As * fy / (0.85 * fc * b * flexion.beta1(fc))
                phi = flexion.phi_flexion(flexion.ECU * (d - c) / c, fy)
                Mn = As * fy * (d - flexion.beta1(fc) * c / 2) / 1e5
                self.assertAlmostEqual(phi * Mn / Mu, 1.0, places=9, msg=caso)
            else:
                self.assertFalse(cuantia["seccion_suficiente"], msg=caso)

    def test_equilibrio_de_la_seccion(self):
        """Comprobación física: con el As calculado, el momento resistente
        φ·As·fy·(d − a/2) tiene que devolver el Mu de entrada."""
        for Mu, b, d, fc, fy in CASOS:
            det = flexion.as_flexion(Mu, b, d, fc, fy, detalle=True)
            As = det["As_cm2"]
            a = As * fy / (0.85 * fc * b)
            # el momento resistente se arma con el φ que USÓ el cálculo, no con
            # un 0.9 quemado: desde C.9.3.2 el φ depende de la sección
            Mr = det["phi"] * As * fy * (d - a / 2.0) / 1e5      # Tn·m
            self.assertAlmostEqual(Mr / Mu, 1.0, places=2, msg=f"Mu={Mu}")


class TestCortante(unittest.TestCase):

    def test_vc_unidireccional(self):
        """C.11.2.1.1 = 0.17·√f'c en MPa. El coeficiente de obra se DERIVA
        (≈0.5429); escribirlo redondeado a 0.53 daba 2.4 % menos."""
        v = flexion.vc_unidireccional(100.0, 40.0, 210.0)
        esperado = 0.17 * math.sqrt(10.19716213) * math.sqrt(210.0) * 100.0 * 40.0 / 1000.0
        self.assertAlmostEqual(v, esperado, places=9)

    def test_la_razon_punzonamiento_cortante_es_033_sobre_017(self):
        """Con columna cuadrada y bo grande manda la tercera expresión, así que
        la razón es 0.33/0.17 = 1.94 — NO 2.0. El «doble» era un artefacto de
        los coeficientes redondeados (1.06/0.53)."""
        uni = flexion.vc_unidireccional(100.0, 40.0, 210.0)
        pun = flexion.vc_punzonamiento(100.0, 40.0, 210.0)
        self.assertAlmostEqual(pun / uni, 0.33 / 0.17, places=9)


class TestCuantias(unittest.TestCase):

    def test_beta1_es_085_hasta_280(self):
        for fc in (175.0, 210.0, 250.0, 280.0):
            self.assertAlmostEqual(flexion.beta1(fc), 0.85, places=12)

    def test_beta1_baja_005_cada_70(self):
        self.assertAlmostEqual(flexion.beta1(350.0), 0.80, places=12)
        self.assertAlmostEqual(flexion.beta1(420.0), 0.75, places=12)

    def test_beta1_tiene_piso_en_065(self):
        self.assertAlmostEqual(flexion.beta1(1000.0), 0.65, places=12)

    def test_rho_max_es_075_de_la_balanceada(self):
        for fc in (210.0, 280.0, 350.0):
            self.assertAlmostEqual(flexion.rho_max(fc, 4200.0),
                                   0.75 * flexion.rho_balanceada(fc, 4200.0),
                                   places=12)

    def test_rho_balanceada_de_referencia(self):
        """f'c=210, fy=4200: ρb ≈ 0.0212 en las tablas de concreto reforzado."""
        self.assertAlmostEqual(flexion.rho_balanceada(210.0, 4200.0), 0.0212,
                               places=4)

    def test_chequeo_marca_seccion_insuficiente(self):
        holgada = flexion.chequeo_cuantia(10.0, 100.0, 40.0, 210.0, 4200.0)
        apretada = flexion.chequeo_cuantia(90.0, 100.0, 40.0, 210.0, 4200.0)
        self.assertTrue(holgada["seccion_suficiente"])
        self.assertFalse(apretada["seccion_suficiente"])
        self.assertGreater(apretada["rho"], apretada["rho_max"])


class TestChequeoConLasDosCaras(unittest.TestCase):
    """C.10.3.5.1: el acero de la cara comprimida deja poner más a tracción."""

    def test_cuenta_a_mano(self):
        """30x50, d = 44 y d' = 6 cm, f'c 210 y fy 4200. Con εt = 0.004, c = 3/7·44 =
        18.86 cm y a = 16.03: el concreto da 0.85·210·30·16.03 = 85 833 kg. Arriba, el
        acero se acorta 0.003·12.86/18.86 y trabaja a 4173 − 178.5 = 3994 kg/cm² (se
        descuenta el concreto que reemplaza). Con 5.1 cm²: 106 203/4200 = 25.29 cm²."""
        def chequeo(As, **otra):
            return flexion.chequeo_cuantia(As, 30.0, 44.0, 210.0, 4200.0, **otra)
        dos = dict(As_comp_cm2=5.1, d_comp_cm=6.0)
        self.assertAlmostEqual(chequeo(1.0)["As_max_cm2"], 85833 / 4200, places=2)
        self.assertAlmostEqual(chequeo(1.0, **dos)["As_max_cm2"], 25.29, places=2)
        self.assertFalse(chequeo(25.2)["seccion_suficiente"])
        self.assertTrue(chequeo(25.2, **dos)["seccion_suficiente"])
        self.assertFalse(chequeo(25.4, **dos)["seccion_suficiente"])

    def test_si_queda_bajo_el_eje_neutro_no_ayuda(self):
        """40x18, d = 12: c = 5.14 y a = 4.37 cm; el concreto da 31 212 kg. El otro acero,
        a 6 cm, está a tracción con 6120·0.857/5.14 = 1020 kg/cm² y no reemplaza concreto
        comprimido: 5 cm² restan 5100 kg y caben (31 212 − 5100)/4200 = 6.22 cm²."""
        sola = flexion.chequeo_cuantia(5.0, 40.0, 12.0, 210.0, 4200.0)["As_max_cm2"]
        con = flexion.chequeo_cuantia(5.0, 40.0, 12.0, 210.0, 4200.0,
                                      As_comp_cm2=5.0, d_comp_cm=6.0)["As_max_cm2"]
        self.assertAlmostEqual(sola, 31212 / 4200, places=2)
        self.assertAlmostEqual(con, (31212 - 5100) / 4200, places=2)


class TestDatosQueNoSonNumeros(unittest.TestCase):
    """Un dato imposible se rechaza diciendo cuál es. Antes, un desplante de −1.50 m le sumaba
    capacidad al suelo y un NaN se perdía en un `max`, y salía «cumple»."""

    def test_no_es_un_numero(self):
        for v in (None, float("nan"), float("inf"), "50", "1,5"):
            for k in (dict(hf=v), dict(libres={"hf": v})):
                with self.assertRaisesRegex(ValueError, "hf = .*hace falta un número"):
                    flexion.revisar_numeros(**k)

    def test_el_signo(self):
        with self.assertRaisesRegex(ValueError, "hf = -1.5: va sin signo"):
            flexion.revisar_numeros(hf=-1.5)
        flexion.revisar_numeros({"Mx": -3.0, "P": 0}, hf=0, q=np.float64(2.0), n=np.int64(3))

    def test_en_las_zapatas(self):
        suelo = dict(sigma_t=2.0, hf=1.5, gamma_m=1.8, s_piso=0.4)
        aislada = dict(PD=50.0, PL=20.0, t1=0.4, t2=0.4, Mx=3.0, My=2.0, **suelo)
        conectada = dict(PD1=30.0, PL1=10.0, PD2=50.0, PL2=20.0, L=5.0, t1=0.4, t2=0.4, M1x=1.0,
                         M1y=1.0, M2x=1.0, M2y=1.0, **suelo)
        esquinera = dict(PD=15.0, PL=5.0, PDx=50.0, PLx=20.0, Lx=5.0, t_x=0.4, PDy=50.0, PLy=20.0,
                         Ly=5.0, t_y=0.4, t_esq=0.4, Mex=1.0, Mey=1.0, Mxx=1.0, Mxy=1.0, Myx=1.0,
                         Myy=1.0, **suelo)
        for funcion, base in ((zapatas.zapata_aislada, aislada), (zapatas.zapata_conectada, conectada),
                              (zapatas.zapata_esquinera, esquinera)):
            self.assertTrue(funcion(**base)["cumple_todo"])
            for k in base:
                with self.assertRaises(ValueError, msg=(funcion.__name__, k)) as e:
                    funcion(**{**base, k: float("nan")})
                self.assertRegex(str(e.exception), "hace falta un número|lados de la columna")
                if not k.startswith("M"):                       # los momentos sí llevan signo
                    with self.assertRaises(ValueError, msg=(funcion.__name__, k)):
                        funcion(**{**base, k: -base[k]})

    def test_la_muerta_que_tira_no_se_tapa_con_la_viva(self):
        with self.assertRaisesRegex(ValueError, "hacia arriba"):
            zapatas.zapata_aislada(-5.0, 20.0, sigma_t=2.0, hf=1.5, gamma_m=1.8)

    def test_en_los_muros(self):
        base = dict(H=4.0, t_zapata=0.5, L_base=3.8, a_punta=0.8, t_pantalla=0.35, gamma_relleno=1.8,
                    phi_grados=30.0, sigma_adm=20.0, mu_friccion=0.45, q=1.0, gamma_concreto=2.4,
                    D_empotramiento=1.0, cohesion=0.0)
        for funcion, k0 in ((muro_contencion.verificar, {}), (muro_contencion.verificar_sismo, {"kh": 0.1})):
            caso = {**base, **k0}
            self.assertTrue(funcion(**caso)["cumple_todo"], msg=funcion.__name__)
            for k in caso:
                for v in (float("nan"), -1.0) + ((0.0,) if k in ("t_zapata", "t_pantalla") else ()):
                    with self.assertRaises(ValueError, msg=(funcion.__name__, k, v)):
                        funcion(**{**caso, k: v})
        with self.assertRaisesRegex(ValueError, "q = -1"):
            muro_contencion.empuje_activo(4.0, 1.8, 30.0, q=-1.0)
        with self.assertRaisesRegex(ValueError, "kh = -0.1"):
            muro_contencion.kpe_mononobe_okabe(30.0, -0.1)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestPhiVariable(unittest.TestCase):
    """φ de C.9.3.2 — dejó de ser 0.90 fijo.

    El motor aplicaba φ = 0.90 a TODA sección, así que cualquiera que no
    estuviera controlada por tracción salía con menos acero del que la norma
    exige. Y este motor lo comparten zapatas, muro de contención y cabezal de
    pilotes: el error iba a los tres a la vez.

    Los cinco casos calibrados contra hojas reales NO se movieron: todos dan
    εt entre 0.016 y 0.069, muy por encima del 0.005, así que su φ ya era 0.90.
    Eso es lo que hace que el arreglo entre sin romper las regresiones.

    La aplicación privada ya lo había corregido (Ciclo 2, `PHI-FLEX`); este
    espejo se había quedado con el φ fijo.
    """

    def test_traccion_controlada_da_090(self):
        self.assertAlmostEqual(flexion.phi_flexion(0.005, 4200.0), 0.90, places=9)
        self.assertAlmostEqual(flexion.phi_flexion(0.020, 4200.0), 0.90, places=9)

    def test_compresion_controlada_da_065(self):
        ey = 4200.0 / flexion.ES_ACERO
        self.assertAlmostEqual(flexion.phi_flexion(ey, 4200.0), 0.65, places=9)
        self.assertAlmostEqual(flexion.phi_flexion(ey / 2, 4200.0), 0.65, places=9)

    def test_la_transicion_es_lineal(self):
        """Entre εy y 0.005, φ interpola recto: el punto medio da el promedio."""
        ey = 4200.0 / flexion.ES_ACERO
        medio = (ey + flexion.EPS_T_TC) / 2
        self.assertAlmostEqual(flexion.phi_flexion(medio, 4200.0),
                               (0.65 + 0.90) / 2, places=9)

    def test_phi_crece_con_la_deformacion(self):
        previo = 0.0
        for eps in (0.001, 0.002, 0.003, 0.004, 0.0045, 0.005, 0.010):
            p = flexion.phi_flexion(eps, 4200.0)
            self.assertGreaterEqual(p, previo, msg=f"εt={eps}")
            previo = p

    def test_nunca_sale_del_rango(self):
        for eps in (0.0, 0.0005, 0.002, 0.004, 0.006, 0.05):
            p = flexion.phi_flexion(eps, 4200.0)
            self.assertGreaterEqual(p, 0.65)
            self.assertLessEqual(p, 0.90)

    def test_los_casos_calibrados_no_se_movieron(self):
        """La razón de que el arreglo no rompa las regresiones: las cinco
        secciones de referencia ya estaban controladas por tracción."""
        for Mu, b, d, fc, fy in CASOS:
            det = flexion.as_flexion(Mu, b, d, fc, fy, detalle=True)
            self.assertGreaterEqual(det["eps_t"], flexion.EPS_T_TC,
                                    msg=f"Mu={Mu}")
            self.assertAlmostEqual(det["phi"], 0.90, places=9, msg=f"Mu={Mu}")
            self.assertTrue(det["permitida"])

    def test_la_seccion_apretada_pide_mas_acero_que_con_090(self):
        """El bug, medido: una sección sobreexigida necesita ~20 % más acero
        del que daba el φ fijo."""
        Mu, b, d, fc, fy = 60.0, 100.0, 30.0, 210.0, 4200.0
        con_09 = flexion.as_flexion(Mu, b, d, fc, fy, phi=0.9)
        real = flexion.as_flexion(Mu, b, d, fc, fy)
        self.assertGreater(real / con_09, 1.15)

    def test_la_seccion_no_permitida_se_declara(self):
        """C.10.3.5: por debajo de εt = 0.004 la sección no está permitida."""
        det = flexion.as_flexion(40.0, 100.0, 25.0, 210.0, 4200.0, detalle=True)
        self.assertLess(det["eps_t"], flexion.EPS_T_MIN)
        self.assertFalse(det["permitida"])
        self.assertTrue(any("C.10.3.5" in a for a in det["avisos"]))

    def test_phi_no_baja_del_piso_de_0004(self):
        """Sin piso, el bucle se realimenta (más acero → menos εt → menos φ) y
        escupe un As que la sección no puede desarrollar."""
        piso = flexion.phi_flexion(flexion.EPS_T_MIN, 4200.0)
        for Mu in (40.0, 60.0, 90.0):
            det = flexion.as_flexion(Mu, 100.0, 25.0, 210.0, 4200.0,
                                     detalle=True)
            self.assertGreaterEqual(det["phi"], piso - 1e-9, msg=f"Mu={Mu}")

    def test_forzar_phi_sigue_funcionando(self):
        """Pasar un número lo fija — sirve para reproducir una hoja que trabajó
        con φ constante."""
        for Mu, b, d, fc, fy in CASOS:
            self.assertAlmostEqual(
                flexion.as_flexion(Mu, b, d, fc, fy, phi=0.9),
                flexion.as_flexion(Mu, b, d, fc, fy), places=6, msg=f"Mu={Mu}")


class TestCriterioDeDuctilidad(unittest.TestCase):
    """C.10.3.5 (εt ≥ 0.004) contra el viejo ρmáx = 0.75·ρb.

    El 0.75·ρb es el criterio del **ACI 318-99**. Desde el 318-02 —y la NSR-10
    lo sigue— el límite se escribe en DEFORMACIÓN, no en cuantía, y los dos no
    coinciden: 0.75·ρb cae en εt = 0.00380, así que aprobaba secciones con εt
    entre 0.0038 y 0.004 que la norma rechaza.

    Tener los dos criterios conviviendo era el problema: `as_flexion` ya usaba
    εt y `chequeo_cuantia` seguía con la cuantía, o sea dos respuestas a la
    misma pregunta.
    """

    def test_el_viejo_rho_max_cae_en_00038(self):
        """La medida del desacuerdo, para los cuatro f'c usuales."""
        for fc in (210.0, 280.0, 350.0, 420.0):
            rmax = flexion.rho_max(fc, 4200.0)
            c_d = rmax * 4200.0 / (0.85 * fc) / flexion.beta1(fc)
            eps = flexion.ECU * (1 - c_d) / c_d
            self.assertAlmostEqual(eps, 0.0038, places=4, msg=f"f'c={fc}")
            self.assertLess(eps, flexion.EPS_T_MIN)     # más permisivo que la norma

    def test_el_veredicto_lo_da_la_norma(self):
        """En la franja de desacuerdo, `chequeo_cuantia` tiene que decir NO."""
        fc, fy, b, d = 210.0, 4200.0, 100.0, 40.0
        r_norma = flexion.rho_eps_t(flexion.EPS_T_MIN, fc, fy)
        rmax = flexion.rho_max(fc, fy)
        self.assertLess(r_norma, rmax)                  # la norma es más estricta
        medio = (r_norma + rmax) / 2                    # justo en la franja
        chk = flexion.chequeo_cuantia(medio * b * d, b, d, fc, fy)
        self.assertFalse(chk["seccion_suficiente"])
        self.assertLess(chk["rho"], chk["rho_max"])     # el viejo la aprobaba

    def test_rho_eps_t_es_la_inversa_de_la_deformacion(self):
        """Comprobación cruzada: la cuantía que da εt, metida en el cálculo de
        εt, tiene que devolver el mismo εt."""
        for fc in (210.0, 280.0, 350.0):
            for eps in (0.004, 0.005, 0.0075):
                rho = flexion.rho_eps_t(eps, fc, 4200.0)
                c_d = rho * 4200.0 / (0.85 * fc) / flexion.beta1(fc)
                self.assertAlmostEqual(flexion.ECU * (1 - c_d) / c_d, eps,
                                       places=9, msg=f"f'c={fc} εt={eps}")

    def test_mas_deformacion_exigida_menos_cuantia(self):
        previo = 1e9
        for eps in (0.004, 0.005, 0.0075, 0.010):
            rho = flexion.rho_eps_t(eps, 210.0, 4200.0)
            self.assertLess(rho, previo, msg=f"εt={eps}")
            previo = rho

    def test_coincide_con_el_veredicto_de_as_flexion(self):
        """Las dos puertas tienen que decir lo mismo: si `as_flexion` marca la
        sección como no permitida, `chequeo_cuantia` tampoco puede aprobarla."""
        for Mu, b, d, fc, fy in [(30.0, 100.0, 40.0, 210.0, 4200.0),
                                 (60.0, 100.0, 30.0, 210.0, 4200.0),
                                 (90.0, 100.0, 35.0, 280.0, 4200.0),
                                 (150.0, 250.0, 82.5, 350.0, 4200.0)]:
            det = flexion.as_flexion(Mu, b, d, fc, fy, detalle=True)
            chk = flexion.chequeo_cuantia(det["As_cm2"], b, d, fc, fy)
            self.assertEqual(det["permitida"], chk["seccion_suficiente"],
                             msg=f"Mu={Mu} b={b} d={d}")


class TestConstantesDeNormaSonUnaSola(unittest.TestCase):
    """φ y las cuantías de norma se declaran UNA vez, en `flexion`.

    `PHI_FLEX`, `PHI_CORTE` y la cuantía de retracción estaban re-declarados en `zapatas`,
    `muro_contencion` y `cabezal_pilotes` — hasta tres copias del mismo número.
    Coincidían hoy; el problema es el próximo cambio, que es exactamente cómo
    nacieron el parser de secciones duplicado y las tres copias del bloque de
    compresión.

    `zapatas._vc_uni` era además una copia carácter por carácter de
    `flexion.vc_unidireccional`, y el punzonamiento estaba escrito en línea en
    dos sitios.
    """

    def test_las_constantes_vienen_de_flexion(self):
        from engine import cabezal_pilotes as CP
        from engine import muro_contencion as MC
        from engine import zapatas as ZAP
        for mod in (ZAP, MC):
            self.assertIs(mod.PHI_CORTE, flexion.PHI_CORTE, msg=mod.__name__)
            self.assertIs(mod.PHI_FLEX, flexion.PHI_FLEX, msg=mod.__name__)
        self.assertIs(CP.PHI_CORTE, flexion.PHI_CORTE)
        # la cuantía de retracción: ver TestMateriales
        for mod in (ZAP, MC, CP):
            self.assertFalse(hasattr(mod, "RHO_TEMP"), msg=mod.__name__)

    def test_el_cortante_de_zapatas_es_el_del_motor(self):
        from engine import zapatas as ZAP
        for b, d, fc in ((100.0, 40.0, 210.0), (255.0, 34.05, 210.0),
                         (300.0, 90.0, 280.0)):
            self.assertAlmostEqual(ZAP._vc_uni(b, d, fc),
                                   flexion.vc_unidireccional(b, d, fc),
                                   places=12, msg=f"{b}x{d} f'c={fc}")

    def test_los_valores_siguen_siendo_los_de_la_norma(self):
        self.assertAlmostEqual(flexion.PHI_CORTE, 0.75, places=12)   # C.9.3.2
        self.assertAlmostEqual(flexion.PHI_FLEX, 0.90, places=12)    # C.9.3.2
        self.assertAlmostEqual(flexion.cuantia_retraccion(4200.0), 0.0018, places=12)  # C.7.12

    def test_flexion_no_depende_de_nadie(self):
        """Es la hoja del grafo: si empieza a importar del motor, deja de poder
        ser la fuente de todos."""
        import ast
        from pathlib import Path
        raiz = Path(__file__).resolve().parent.parent
        arbol = ast.parse((raiz / "engine" / "flexion.py").read_text(encoding="utf-8"))
        internos = []
        for n in ast.walk(arbol):
            if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("engine"):
                internos.append(n.module)
            if isinstance(n, ast.Import):
                internos += [a.name for a in n.names if a.name.startswith("engine")]
        self.assertEqual(internos, [])


class TestPunzonamientoTresTerminos(unittest.TestCase):
    """C.11.11.2.1 pide el MENOR de tres expresiones; acá estaba solo la tercera.

    La tercera —0.33·√f'c— es la MAYOR de las tres, así que usarla sola
    SOBRESTIMA la capacidad. Faltaban la de βc (relación de lados de la columna)
    y la de αs·d/bo. En una columna alargada eso hace que una zapata que NO
    cumple punzonamiento se reporte «ok»:

        0.30×0.60 → sin diferencia
        0.25×1.00 → **+29 %**
        0.20×1.20 → **+46 %**

    Sin las dimensiones de columna se asume βc = 1 (cuadrada), donde el primer
    término da 0.51 y nunca gobierna: el resultado es el de antes, así que
    ningún llamador viejo cambia de golpe.
    """

    def _bo(self, cb, ch, d):
        return 2 * ((cb + d) + (ch + d)) * 100      # cm, columna interior

    def test_la_columna_cuadrada_no_cambia(self):
        for lado, d in ((0.30, 0.40), (0.40, 0.50), (0.50, 0.60)):
            bo = self._bo(lado, lado, d)
            con = flexion.vc_punzonamiento(bo, d * 100, 210.0,
                                           lado * 100, lado * 100)
            sin = flexion.vc_punzonamiento(bo, d * 100, 210.0)
            self.assertAlmostEqual(con, sin, places=9, msg=f"{lado}x{lado}")

    def test_la_columna_alargada_baja_la_capacidad(self):
        casos = [((0.25, 1.00, 0.50), 0.20), ((0.20, 1.20, 0.35), 0.30)]
        for (cb, ch, d), minimo in casos:
            bo = self._bo(cb, ch, d)
            con = flexion.vc_punzonamiento(bo, d * 100, 210.0, cb * 100, ch * 100)
            sin = flexion.vc_punzonamiento(bo, d * 100, 210.0)
            self.assertLess(con, sin * (1 - minimo), msg=f"{cb}x{ch}")

    def test_nunca_supera_la_tercera_expresion(self):
        """El mínimo de tres nunca puede pasarse del tercer término."""
        for cb, ch, d in ((0.30, 0.30, 0.40), (0.25, 1.00, 0.50),
                          (0.20, 1.20, 0.35), (0.40, 0.80, 0.60)):
            bo = self._bo(cb, ch, d)
            tope = flexion.K_VC_PUN * math.sqrt(210.0) * bo * (d * 100) / 1000.0
            self.assertLessEqual(
                flexion.vc_punzonamiento(bo, d * 100, 210.0, cb * 100, ch * 100),
                tope + 1e-9, msg=f"{cb}x{ch}")

    def test_mas_alargada_menos_capacidad(self):
        d = 0.50
        previo = 1e9
        for ch in (0.30, 0.60, 1.00, 1.50):
            bo = self._bo(0.30, ch, d)
            vc = flexion.vc_punzonamiento(bo, d * 100, 210.0, 30.0, ch * 100)
            unit = vc * 1000.0 / (bo * d * 100)      # vc unitario
            self.assertLessEqual(unit, previo + 1e-12, msg=f"ch={ch}")
            previo = unit

    def test_la_esquina_es_mas_exigente_que_el_interior(self):
        """αs: 40 interior, 30 borde, 20 esquina (C.11.11.2.1)."""
        bo, d = self._bo(0.30, 0.30, 0.40), 40.0
        vals = [flexion.vc_punzonamiento(bo, d, 210.0, 30.0, 30.0,
                                         flexion.ALFA_S[k])
                for k in ("interior", "borde", "esquina")]
        self.assertGreaterEqual(vals[0], vals[1])
        self.assertGreaterEqual(vals[1], vals[2])

    def test_los_coeficientes_se_derivan(self):
        K = math.sqrt(10.19716213)
        self.assertAlmostEqual(flexion.K_VC_UNI, 0.17 * K, places=12)
        self.assertAlmostEqual(flexion.K_VC_PUN, 0.33 * K, places=12)
        self.assertAlmostEqual(flexion.K_VS_MAX, 0.66 * K, places=12)
        self.assertNotAlmostEqual(flexion.K_VC_UNI, 0.53, places=3)


class TestDesarrollo(unittest.TestCase):

    def test_barra_recta(self):
        """C.12.2.3 sin estribos: fy·ψs/(1.1·√f'c·cb/db)·db, con cb/db hasta 2.5 y ψs = 0.8
        hasta la #6. f'c = 210 y fy = 4200, en cm."""
        for datos, esperado in (((1.59, 210.0, 4200.0, 7.5), 41.98), ((2.54, 210.0, 4200.0, 7.5), 83.83),
                                ((2.54, 210.0, 4200.0, 3.0), 177.43), ((1.91, 280.0, 4200.0, 4.0), 52.13),
                                ((2.22, 280.0, 4200.0, 4.0), 88.04)):
            self.assertAlmostEqual(flexion.desarrollo_recto(*datos), esperado, delta=0.02, msg=datos)
        self.assertEqual(flexion.desarrollo_recto(1.59, 210.0, 4200.0, 7.5, uso=0.5), 30.0)       # C.12.2.1
        self.assertAlmostEqual(flexion.desarrollo_recto(2.54, 210.0, 4200.0, 7.5, uso=0.5), 41.92, delta=0.02)

    def test_a_compresion(self):
        """C.12.3.2: 0.24·fy/√f'c·db, desde 0.043·fy·db y desde 20 cm (C.12.3.1)."""
        for datos, esperado in (((1.91, 210.0, 4200.0), 41.61), ((1.91, 350.0, 4200.0), 33.83),
                                ((0.95, 210.0, 2800.0), 20.0)):
            self.assertAlmostEqual(flexion.desarrollo_a_compresion(*datos), esperado, delta=0.02, msg=datos)
        # el gancho a tracción nunca pide más: el de compresión sirve para los dos
        for db in (1.27, 1.59, 1.91, 2.22, 2.54):
            for fc in (170.0, 210.0, 280.0, 350.0, 420.0, 700.0):
                for fy in (2800.0, 4200.0):
                    self.assertGreaterEqual(flexion.desarrollo_a_compresion(db, fc, fy),
                                            flexion.desarrollo_con_gancho(db, fc, fy))

    def test_con_gancho(self):
        """C.12.5.2 (Decreto 945 de 2017): 0.24·fy/√f'c·db, por 0.7 con 5 cm o más de
        recubrimiento en la punta; al menos 8·db y 15 cm."""
        for datos, esperado in (((1.59, 210.0, 4200.0), 24.24), ((2.54, 210.0, 4200.0), 38.73),
                                ((2.54, 210.0, 4200.0, 0.4), 20.32), ((1.27, 210.0, 4200.0, 0.3), 15.0)):
            self.assertAlmostEqual(flexion.desarrollo_con_gancho(*datos), esperado, delta=0.02, msg=datos)


class TestMateriales(unittest.TestCase):
    """Rangos de f'c y fy, y los límites que dependen de ellos."""

    def test_cuantia_de_retraccion_segun_el_grado(self):
        """C.7.12.2.1, como quedó con el Decreto 340 de 2012. Usaba 0.0018 con cualquier
        acero: con grado 280 queda un 10 % corto."""
        for fy, esperado in ((2800.0, 0.0020), (3500.0, 0.0020), (4200.0, 0.0018), (4280.0, 0.0018),
                             (5000.0, 0.00154181), (5608.0, 0.0014)):
            self.assertAlmostEqual(flexion.cuantia_retraccion(fy), esperado, places=7, msg=fy)

    def test_la_usan_las_zapatas_los_muros_y_los_cabezales(self):
        from engine.cabezal_pilotes import acero_cabezal
        from engine.muro_contencion import _as_minimo_zapata, disenar, verificar
        from engine.zapatas import _capa
        geom = dict(t_zapata=0.6, L_base=2.4, a_punta=0.6, t_pantalla=0.3)
        r = verificar(H=3.0, **geom, gamma_relleno=1.8, phi_grados=30.0, sigma_adm=20.0,
                      mu_friccion=0.5, D_empotramiento=1.0)
        muro = disenar(r, **geom, gamma_relleno=1.8, phi_grados=30.0, fc=210.0, fy=2800.0)
        self.assertAlmostEqual(muro["punta"]["As_min_cm2_m"], 12.0, places=9)       # 0.0020·60·100
        self.assertAlmostEqual(muro["talon"]["As_min_cm2_m"], 12.0, places=9)
        for fy, rho in ((2800.0, 0.0020), (4200.0, 0.0018), (5000.0, 0.00154181)):
            self.assertAlmostEqual(acero_cabezal(0.0, 2.0, 0.9, 210.0, fy)["As_min_cm2"], rho * 200 * 90, places=3)
            self.assertAlmostEqual(_as_minimo_zapata(0.5, fy)(0.0, 40.0, None), rho * 50 * 100, places=3)
            self.assertAlmostEqual(_capa(0.0, 2.0, 0.6, 210.0, fy)["As"], rho * 200 * 60, places=3)

    def test_raiz_de_fc_hasta_8_3_mpa_en_cortante(self):
        """C.11.1.2. Desde f'c = 69 MPa la resistencia a cortante no sigue creciendo."""
        self.assertAlmostEqual(flexion.vc_unidireccional(100.0, 50.0, 816.0), 71.94098, places=4)
        self.assertAlmostEqual(flexion.vc_punzonamiento(400.0, 50.0, 1000.0), 558.60054, places=4)
        self.assertLess(flexion.vc_unidireccional(100.0, 50.0, 700.0), 71.94098)       # 68.6 MPa, sin tope
        self.assertAlmostEqual(flexion.raiz_fc(210.0), math.sqrt(210.0), places=12)
        # Vs = 90 Tn en una viga de 30×56 con f'c = 98 MPa: el máximo es 83.8, no 100
        from engine.zapatas import _estribos_cortante
        estribos = _estribos_cortante(0.75 * (90.0 + 21.58), 30.0, 50.0, 1000.0, 4200.0, 2.54, 4)
        self.assertFalse(estribos["seccion_ok"])
        # el acero mínimo de vigas (C.10.5.1) no lleva ese tope
        self.assertGreater(flexion.as_minimo(30.0, 50.0, 1000.0, 4200.0), flexion.as_minimo(30.0, 50.0, 800.0, 4200.0))

    def test_unidades_cruzadas_o_fuera_de_la_norma_se_rechazan(self):
        """f'c ≥ 17 MPa (C.5.1.1) y fy ≤ 550 MPa (C.9.4). Estos módulos van en kg/cm²: con
        f'c = 21 la zapata salía enorme, y nada lo decía."""
        funciones = (lambda fc, fy: flexion.as_flexion(5.0, 100.0, 40.0, fc, fy),
                     lambda fc, fy: flexion.as_minimo(30.0, 40.0, fc, fy))
        for f in funciones:
            for fc, fy, palabra in ((21.0, 4200.0, "C.5.1.1"), (160.0, 4200.0, "C.5.1.1"), (2100.0, 4200.0, "f'c"),
                                    (210.0, 420.0, "C.9.4"), (210.0, 6000.0, "C.9.4")):
                with self.assertRaises(ValueError, msg=(fc, fy)) as e:
                    f(fc, fy)
                self.assertIn(palabra, str(e.exception))
                self.assertIn("Acá va en kg/cm²", str(e.exception))
            for fc, fy in ((170.0, 2800.0), (210.0, 4200.0), (1200.0, 5608.0)):
                f(fc, fy)
        for f in (flexion.vc_unidireccional, flexion.vc_punzonamiento):
            with self.assertRaises(ValueError):
                f(100.0, 40.0, 21.0)
        self.assertIsNone(flexion.revisar_materiales(17.0, 550.0, "MPa"))
        self.assertIsNone(flexion.revisar_materiales())
