"""
Diseños ya resueltos y publicados por otros, contra la suite. Los valores esperados son los de cada
publicación, no los que devuelve el motor.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.fhe import StoreyInput, calcular_fhe, periodo_aproximado  # noqa: E402
from engine.flexion import as_flexion  # noqa: E402


class TestVigaDelCuadernoDeETABS(unittest.TestCase):
    def test_acero_a_flexion(self):
        """CSI, «ETABS Software Verification», ACI 318-08 Example 001: viga de 10 × 13.5 in (b × d), f'c 4 ksi,
        fy 60 ksi, Mu 1460.4 k-in → As = 2.37 in². Con el ACI 318-08, en que se basa el Título C (pág. C-1): las
        reglas que usa son las de C.10.2.7, C.10.3.4 y C.9.3.2.1, que dicen lo mismo.
        docs.csiamerica.com/manuals/etabs/Software%20Verification.pdf, págs. 270 a 272."""
        Mu = 1460.4 * 4.4482216 * 0.0254 / 9.80665                               # k-in → t·m
        As = as_flexion(Mu, 10 * 2.54, 13.5 * 2.54, 4 * 70.307, 60 * 70.307)     # ksi → kg/cm²
        self.assertAlmostEqual(As / 6.4516, 2.37, delta=0.005)


class TestCortanteEnBucaramanga(unittest.TestCase):
    def test_elastico_y_de_diseno(self):
        """Piscal-Arévalo y López-Almansa, DYNA 85(207), 2018, tablas 14 y 15, base fija: pórtico de 4 pisos, suelo B,
        2.800 kN, R = 7. Grupo I: 1.750 kN elástico y 250 de diseño. Grupo IV (I = 1.5): 2.626 y 375."""
        pisos = [StoreyInput(f"P{k}", 3.0 * k, 700.0) for k in range(1, 5)]
        for I, elastico, diseno in ((1.0, 1750, 250), (1.5, 2626, 375)):
            for R, V in ((1.0, elastico), (7.0, diseno)):
                r = calcular_fhe(0.25, 0.25, "B", I, R, 0.40, pisos, sistema="Pórtico de concreto — DES")
                self.assertAlmostEqual(r.V, V, delta=1.0, msg=f"I {I}, R {R}")


class TestQuinceMurosDeLaUIS(unittest.TestCase):
    """Benjumea, Sotelo, Celis y Chio, Tecnura 20(50), 2016, págs. 15-28 (redalyc.org/pdf/2570/257049511002.pdf):
    muros de 6, 12 y 18 pisos con la NSR-10, Aa = Av = 0.10 y suelo D."""

    # (pisos, tw, Lw, área tributaria m², M/(V·Lw) de la tabla 3)
    MUROS = [(6, .15, 2.3, 24, 4.9), (6, .20, 2.0, 24, 5.5), (6, .20, 2.5, 45, 4.4), (6, .25, 1.9, 24, 5.8),
             (6, .30, 1.8, 24, 6.1), (12, .15, 4.5, 24, 4.8), (12, .20, 4.2, 24, 5.1), (12, .25, 3.9, 24, 5.5),
             (12, .25, 4.7, 45, 4.6), (12, .30, 3.7, 24, 5.8), (18, .15, 6.6, 24, 4.9), (18, .20, 6.1, 24, 5.3),
             (18, .25, 5.7, 24, 5.7), (18, .30, 5.5, 24, 5.9), (18, .30, 6.4, 45, 5.1)]

    def _fhe(self, n, tw, Lw, At):
        D = At * (3.0 + 0.15 * 24) + tw * Lw * 2.55 * 24        # sobreimpuesta, placa de 15 cm y el muro (kN por piso)
        pisos = [StoreyInput(f"P{k}", 2.55 * k, D) for k in range(1, n + 1)]
        sistema = "Muro de concreto — DMO"
        return calcular_fhe(0.10, 0.10, "D", 1.0, 1.0, periodo_aproximado(sistema, 2.55 * n), pisos, sistema=sistema)

    def test_el_espectro(self):
        """Figura 2: Fa 1.60, Fv 2.40, T0 0.15 s, TC 0.72 s y meseta de 0.40 g."""
        r = self._fhe(12, .15, 4.5, 24)
        self.assertEqual([round(x, 2) for x in (r.Fa, r.Fv, r.T0, r.Ts, r.SMS)], [1.60, 2.40, 0.15, 0.72, 0.40])

    def test_el_brazo_del_sismo(self):
        """El momento en la base sobre V·Lw sale del reparto en altura de A.4.3.2. La tabla trae un decimal."""
        for n, tw, Lw, At, publicado in self.MUROS:
            r = self._fhe(n, tw, Lw, At)
            M = sum(p["Fx"] * p["h_acum"] for p in r.pisos)
            self.assertAlmostEqual(M / r.V / Lw, publicado, delta=0.105, msg=f"{n} pisos, {tw} × {Lw}")


class TestCortanteEnLaBaseDeTresTesis(unittest.TestCase):
    """Edificios de tesis colombianas, con la NSR-10. El cortante es el elástico, de la fuerza horizontal equivalente."""

    def _fhe(self, Aa, Av, suelo, hn, W, sistema):
        return calcular_fhe(Aa, Av, suelo, 1.0, 1.0, periodo_aproximado(sistema, hn), [StoreyInput("P", hn, W)], sistema=sistema)

    def test_nueve_pisos_de_muros_en_rionegro(self):
        """Tuberquia, U. de Medellín, 2025, capítulo 7: Ta 0.491 s, Sa 0.563 g, 3.415.587 kg y 18.847,6 kN."""
        self.assertAlmostEqual(periodo_aproximado("Muro de concreto — DMO", 21.6), 0.491, places=3)
        r = self._fhe(0.15, 0.20, "D", 21.6, 3415586.871 * 9.81 / 1000, "Muro de concreto — DMO")
        self.assertEqual((r.Fa, r.Fv, round(r.SMS, 3), round(r.Ts, 3)), (1.5, 2.0, 0.562, 0.853))
        self.assertAlmostEqual(r.V, 18847.6, delta=1.0)

    def test_bogota_y_villavicencio_en_suelo_e(self):
        """Barragán, U. Distrital, 2020, tablas 9 y 10: 18.887,92 kN con Sa 0.7875 y 22.453,48 con 0.9188. En la tabla 3 el Fv
        de Bogotá sale 2.5 y es 3.2 (Tabla A.2.4-4); no cambia el cortante, que está en la meseta."""
        for Aa, Av, Fa, Fv, W, V in ((0.15, 0.20, 2.10, 3.20, 23984.66, 18887.92), (0.35, 0.30, 1.05, 2.80, 24437.83, 22453.48)):
            r = self._fhe(Aa, Av, "E", 24.5, W, "Muro de concreto — DES")
            self.assertAlmostEqual(r.Fa, Fa, places=6)
            self.assertAlmostEqual(r.Fv, Fv, places=6)
            self.assertAlmostEqual(r.V, V, delta=1.5)


class TestEspectroDeUnVideo(unittest.TestCase):
    def test_villavicencio_suelo_d(self):
        """«Como graficar un espectro de diseño de la NSR-10», Alexander Solarte (youtube R1SaSUQZCvA): Fa 1.15, Fv 1.8, meseta de
        1.006 g, T0 0.134 s, TC 0.644 s y TL 4.32 s."""
        r = calcular_fhe(0.35, 0.30, "D", 1.0, 1.0, 0.5, [StoreyInput("P", 3.0, 100.0)], sistema="Pórtico de concreto — DES")
        self.assertEqual([round(x, 3) for x in (r.Fa, r.Fv, r.SMS, r.T0, r.Ts, r.TL)], [1.15, 1.8, 1.006, 0.134, 0.644, 4.32])


if __name__ == "__main__":
    unittest.main()
