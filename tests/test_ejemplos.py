"""
Pruebas de examples/: que corran, que lo que muestran cumpla y que el análisis del pórtico, que
vive en el ejemplo, esté en equilibrio.
"""
import contextlib
import io
import sys
import unittest
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "examples")]

import muro_en_voladizo  # noqa: E402
import portico_des  # noqa: E402
from engine import muro_contencion, nudos, zapatas  # noqa: E402


def correr(ejemplo):
    with contextlib.redirect_stdout(io.StringIO()) as salida:
        resultado = ejemplo.main()
    return resultado, salida.getvalue()


class TestAnalisisDelPortico(unittest.TestCase):
    """Rigideces contra la estática y contra dos casos que se resuelven a mano."""
    COL, VIGA = (0.25, 0.0036), (0.175, 0.0013)

    def test_equilibrio_global(self):
        w, F = [30.0, 20.0, 40.0], [100.0, 200.0, 300.0]
        f = portico_des.portico_plano(self.VIGA, self.COL, w, F)
        N, V, M = (np.array([f["col", 0, e][i] for e in range(4)]) for i in range(3))
        self.assertAlmostEqual(N.sum(), 3 * 6 * sum(w), 6)
        self.assertAlmostEqual(abs(V.sum()), sum(F), 6)
        # momentos alrededor del pie de la primera columna: reacciones contra cargas y vuelco
        cargas = 3 * 6 * (30 * 3 + 20 * 9 + 40 * 15) + 100 * 3.2 + 200 * 6.4 + 300 * 9.6
        self.assertAlmostEqual((N * [0, 6, 12, 18]).sum() + M.sum(), cargas, 6)

    def test_cada_nudo_en_equilibrio(self):
        f = portico_des.portico_plano(self.VIGA, self.COL, [30.0, 20.0, 40.0], [100.0, 200.0, 300.0])
        for p in range(3):
            for e in range(4):
                M = f["col", p, e][5] + (f["col", p + 1, e][2] if p < 2 else 0)
                M += (f["viga", p, e - 1][5] if e else 0) + (f["viga", p, e][2] if e < 3 else 0)
                self.assertAlmostEqual(M, 0, 6)

    def test_con_vigas_muy_rigidas(self):
        """Los nudos no giran: cada columna toma F/4 y M = V·h/2 en las dos puntas."""
        f = portico_des.portico_plano((1e3, 1e3), self.COL, [0] * 3, [0, 0, 400.0])
        for e in range(4):
            self.assertAlmostEqual(abs(f["col", 0, e][1]), 100.0, delta=0.1)
            for punta in (2, 5):
                self.assertAlmostEqual(abs(f["col", 0, e][punta]), 160.0, delta=0.5)

    def test_con_columnas_muy_rigidas(self):
        """Las vigas quedan empotradas: w·L²/12 en los apoyos y w·L²/24 en el centro."""
        f = portico_des.portico_plano(self.VIGA, (1e4, 1e4), [30.0] * 3, [0] * 3)["viga", 1, 1]
        self.assertAlmostEqual(f[2], 90.0, delta=0.05)
        neg, pos = portico_des.momentos_de_viga(f, 30.0, 6.0, 0.0)
        self.assertAlmostEqual(neg, 90.0, delta=0.05)
        self.assertAlmostEqual(pos, 45.0, delta=0.05)


class TestPorticoDES(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.texto = correr(portico_des)

    def test_columnas_de_50(self):
        """Con 40 no cumple la columna fuerte y con 45 no pasa la barra de la viga."""
        self.assertEqual((self.r["lado"], self.r["fallas"]), (50, []))
        self.assertIn("columna fuerte", self.texto.split("C45x45")[0])
        self.assertIn("C45x45: no cumplen 1: barras de la viga en el nudo", self.texto)
        self.assertIn("C50x50: cumple todo", self.texto)

    def test_las_vigas_resisten_lo_que_se_les_pide(self):
        for v in self.r["vigas"]:
            sup, inf = v["As_sup_prop"], v["As_inf_prop"]
            for Mu, tira, otra in ((v["Mu_neg"], sup, inf), (v["Mu_pos"], inf, sup)):
                Mn = nudos.momento_nominal(0, [(0.35, 0.50)], [(0.06, otra), (0.44, tira)], 28, 420)
                self.assertGreaterEqual(0.9 * Mn, Mu)
            self.assertEqual(v["estado"], "ok")

    def test_nudos_y_columnas(self):
        for clave, n in self.r["nudos"].items():
            self.assertTrue(n["cumple_todo"], msg=clave)
            self.assertTrue(n["razon"] >= 1.2 or not n["exige_razon"], msg=clave)
        for clave, c in self.r["columnas"].items():
            self.assertNotEqual(c["estado"], "error", msg=clave)
            self.assertGreater(c["kg_estribos_nudo"], 0)

    def test_la_zapata_sirve_para_las_cuatro_combinaciones(self):
        """Con esa planta, ninguna pide más alto ni más acero que la que se muestra."""
        z, P = self.r["zapata"], portico_des
        _, D, L, E = P.analizar(0.50, 0.35, 0.50, [p["Fx"] / P.PORTICOS for p in self.r["sismo"].pisos])
        PD, PL, ME = (abs(f["col", 0, 1][i]) / P.G for f, i in ((D, 0), (L, 0), (E, 2)))
        self.assertTrue(z["cumple_todo"] and z["cumple_arranques"])
        for D, L, M in ((PD, PL, 0), (PD, 0, 0.7 * ME), (PD, 0.75 * PL, 0.525 * ME), (0.6 * PD, 0, 0.7 * ME)):
            otra = zapatas.zapata_aislada(D, L, Mx=M, B_min=z["Bx"], t1=0.5, t2=0.5, fc=28 * 10.197,
                                          fy=420 * 10.197, arranques=(14, 5), **P.SUELO)
            self.assertEqual((otra["Bx"], otra["By"], otra["cumple_todo"]), (z["Bx"], z["Bx"], True))
            self.assertLessEqual(otra["h"], z["h"])
            self.assertLessEqual(max(otra["As_x"], otra["As_y"]), z["As_x"] + 1e-9)


class TestColumnasDelEjemplo(unittest.TestCase):
    """C40x40 con 8 #6 y f'c 28: P0 = 0.85·28·(1600 − 22.7)/10 + 42·22.7 = 4708 kN, y el tope de
    C.10.3.6.2 es 0.65·0.75·P0 = 2295."""

    def test_el_tope_de_carga_axial(self):
        c = nudos._columna({"seccion": "C40x40", "propuesta": '8Ø3/4" (#6)'}, "x")
        self.assertTrue(portico_des.resiste(c, 2294, 0))
        self.assertFalse(portico_des.resiste(c, 2296, 0))
        self.assertFalse(portico_des.resiste(c, 9999, 0))                    # ni se cae
        Mn = nudos.momento_nominal(1000 / 0.65, c["franjas"], c["capas"], 28, 420)
        self.assertTrue(portico_des.resiste(c, 1000, 0.65 * Mn - 0.1))
        self.assertFalse(portico_des.resiste(c, 1000, 0.65 * Mn + 0.1))

    def test_una_carga_que_ninguna_aguanta(self):
        fila = portico_des.columnas_que_alcanzan(40, 2.7, [(9999.0, 10.0)])
        self.assertEqual(fila["estado"], "error")


class TestMuroEnVoladizo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.texto = correr(muro_en_voladizo)

    def test_cumple_y_es_la_base_mas_corta(self):
        geo, estatico, sismico, acero = self.r
        self.assertTrue(estatico["cumple_todo"] and sismico["cumple_todo"])
        self.assertNotIn("NO CUMPLE", self.texto)
        base = round(geo["L_base"] - 0.1, 1)
        corto = dict(geo, L_base=base, a_punta=round(base / 4, 2))
        otros = {**muro_en_voladizo.SUELO, **muro_en_voladizo.OTROS}
        self.assertEqual(muro_contencion.verificar_sismo(**corto, **otros, kh=0.18)["no_cumple"],
                         ["deslizamiento"])


if __name__ == "__main__":
    unittest.main()
