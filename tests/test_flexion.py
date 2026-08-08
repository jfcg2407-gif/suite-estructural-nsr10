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
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import flexion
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

    def test_converge_con_mas_iteraciones(self):
        """4 vueltas ya converge: pasar a 20 no mueve el As ni 0.01 cm²."""
        for Mu, b, d, fc, fy in CASOS:
            corto = flexion.as_flexion(Mu, b, d, fc, fy, iteraciones=4)
            largo = flexion.as_flexion(Mu, b, d, fc, fy, iteraciones=20)
            self.assertLess(abs(largo - corto), 0.01, msg=f"Mu={Mu}")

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
        v = flexion.vc_unidireccional(100.0, 40.0, 210.0)
        self.assertAlmostEqual(v, 0.53 * math.sqrt(210.0) * 100.0 * 40.0 / 1000.0,
                               places=9)

    def test_punzonamiento_es_el_doble_de_coeficiente(self):
        """1.06 contra 0.53: en dos direcciones el concreto da el doble."""
        uni = flexion.vc_unidireccional(100.0, 40.0, 210.0)
        pun = flexion.vc_punzonamiento(100.0, 40.0, 210.0)
        self.assertAlmostEqual(pun / uni, 2.0, places=9)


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

    `PHI_FLEX`, `PHI_CORTE` y `RHO_TEMP` estaban re-declarados en `zapatas`,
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
            self.assertIs(mod.RHO_TEMP, flexion.RHO_TEMP, msg=mod.__name__)
        self.assertIs(CP.PHI_CORTE, flexion.PHI_CORTE)
        self.assertIs(CP.RHO_TEMP, flexion.RHO_TEMP)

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
        self.assertAlmostEqual(flexion.RHO_TEMP, 0.0018, places=12)  # C.7.12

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
