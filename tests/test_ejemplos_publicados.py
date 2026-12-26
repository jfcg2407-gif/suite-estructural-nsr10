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


if __name__ == "__main__":
    unittest.main()
