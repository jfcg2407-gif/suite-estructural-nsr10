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
            As = flexion.as_flexion(Mu, b, d, fc, fy)
            a = As * fy / (0.85 * fc * b)
            Mr = 0.9 * As * fy * (d - a / 2.0) / 1e5      # Tn·m
            self.assertAlmostEqual(Mr / Mu, 1.0, places=3, msg=f"Mu={Mu}")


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
