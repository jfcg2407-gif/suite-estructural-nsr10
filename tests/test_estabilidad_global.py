"""
Pruebas de engine/estabilidad_global.py.

Acá no hay hoja de referencia contra la cual calibrar, y no hace falta: el
método de dovelas tiene invariantes que se pueden comprobar solos y que no
dependen de nadie.

  · Bishop da SIEMPRE un FS mayor que Fellenius sobre el mismo círculo.
    Fellenius ignora las fuerzas entre dovelas y por eso subestima.
  · Con φ = 0 y sin agua, FS = Σ(c·Δl)/Σ(W·senα) es LINEAL en c: duplicar la
    cohesión duplica el FS, exacto.
  · Un talud más parado, agua, o una sobrecarga encima bajan el FS.

Si alguien toca el motor y rompe cualquiera de esas, la batería lo caza sin
tener que confiar en un número copiado.

Además se compara con dos resultados publicados (Taylor, 1937, y el talud simple de
ACADS, 1989) y con una integración aparte de 4.000 franjas.
"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.estabilidad_global import (FS_GLOBAL_MIN, buscar_circulo_critico,
                                        factor_seguridad)

# Talud 1:2 de 6 m de altura
PERFIL = [(0.0, 0.0), (10.0, 0.0), (22.0, 6.0), (40.0, 6.0)]
SUELO = [{"espesor": 20.0, "gamma": 1.9, "c": 2.0, "phi": 20.0}]
CIRCULO = dict(xc=16.0, yc=14.0, R=15.0)


class TestInvariantes(unittest.TestCase):

    def test_bishop_mayor_que_fellenius(self):
        """Fellenius ignora las fuerzas entre dovelas y subestima. La
        desigualdad se cumple para cualquier círculo válido."""
        fel = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                               metodo="fellenius")
        bis = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                               metodo="bishop")
        self.assertGreater(bis["FS"], fel["FS"])

    def test_desigualdad_en_varios_circulos(self):
        for xc, yc, R in ((14.0, 12.0, 13.0), (16.0, 14.0, 15.0),
                          (18.0, 16.0, 18.0)):
            fel = factor_seguridad(xc, yc, R, PERFIL, SUELO, "fellenius")
            bis = factor_seguridad(xc, yc, R, PERFIL, SUELO, "bishop")
            if fel["valido"] and bis["valido"]:
                self.assertGreater(bis["FS"], fel["FS"],
                                   msg=f"círculo {xc},{yc},{R}")

    def test_phi_cero_es_lineal_en_cohesion(self):
        """Sin fricción, FS = Σ(c·Δl)/Σ(W·senα): duplicar c duplica FS."""
        base = None
        for factor in (1.0, 2.0, 4.0):
            suelo = [{"espesor": 20.0, "gamma": 1.9, "c": 2.0 * factor,
                      "phi": 0.0}]
            r = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=suelo,
                                 metodo="fellenius")
            if base is None:
                base = r["FS"]
            else:
                self.assertAlmostEqual(r["FS"] / base, factor, places=9)

    def test_mas_friccion_mas_seguridad(self):
        flojo = factor_seguridad(**CIRCULO, perfil=PERFIL,
                                 estratos=[{"espesor": 20.0, "gamma": 1.9,
                                            "c": 2.0, "phi": 10.0}])
        firme = factor_seguridad(**CIRCULO, perfil=PERFIL,
                                 estratos=[{"espesor": 20.0, "gamma": 1.9,
                                            "c": 2.0, "phi": 32.0}])
        self.assertGreater(firme["FS"], flojo["FS"])

    def test_convergencia_por_numero_de_dovelas(self):
        """30 dovelas ya converge: pasar a 80 no cambia el FS más de 1 %."""
        pocas = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                                 n_dovelas=30)
        muchas = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                                  n_dovelas=80)
        self.assertLess(abs(muchas["FS"] - pocas["FS"]) / pocas["FS"], 0.01)


class TestValoresPublicados(unittest.TestCase):

    def test_cortes_en_arcilla_de_taylor(self):
        """Con φ = 0, FS = N·c/(γ·H): N = 5.24 a 60°, 4.57 a 75° y 3.83 a 90°. El corte
        vertical daba 12 % de más: el arco que sale por el pie sigue por debajo del
        terreno de adelante y se contaban las dos masas como una."""
        H, gamma, c = 6.0, 1.8, 3.0
        for beta, N in ((60.0, 5.24), (75.0, 4.57), (90.0, 3.83)):
            a = H / math.tan(math.radians(beta)) if beta < 90 else 0.0
            r = buscar_circulo_critico([(-60.0, 0.0), (0.0, 0.0), (a, H), (60.0, H)],
                                       [{"espesor": 99.0, "gamma": gamma, "c": c, "phi": 0.0}],
                                       (-16.0, 6.0, 5), (6.5, 22.0, 4), (6.0, 26.0, 4))
            publicado = N * c / (gamma * H)
            self.assertLess(abs(r["FS"] / publicado - 1.0), 0.015, msg=f"{beta}: {r['FS']:.3f}")

    def test_talud_simple_de_acads(self):
        """10 m de alto, 2H:1V, c 3.0 kPa, φ 19.6°, γ 20 kN/m³: FS = 1.00."""
        g = 9.80665
        r = buscar_circulo_critico([(20.0, 25.0), (30.0, 25.0), (50.0, 35.0), (70.0, 35.0)],
                                   [{"espesor": 99.0, "gamma": 20.0 / g, "c": 3.0 / g, "phi": 19.6}],
                                   (24.0, 40.0, 4), (44.0, 62.0, 4), (18.0, 38.0, 5))
        self.assertLess(abs(r["FS"] - 0.99), 0.015)
        self.assertFalse(r["cumple"])


class TestContraOtraCuenta(unittest.TestCase):
    """El mismo círculo integrado aparte con 4.000 franjas, en kN."""

    def fs(self, metodo, estratos=SUELO, **kw):
        return factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=estratos, metodo=metodo, **kw)["FS"]

    def test_los_dos_metodos(self):
        dos = [{"espesor": 3.0, "gamma": 1.5, "c": 1.0, "phi": 15.0},
               {"espesor": 20.0, "gamma": 2.0, "c": 3.0, "phi": 28.0}]
        angosta = [{"x_ini": 21.5, "x_fin": 22.5, "q": 20.0}]
        casos = {"un suelo": ({}, 2.60346, 2.48483),
                 # pesaba toda la columna con el estrato de abajo
                 "dos estratos": (dict(estratos=dos), 4.00799, 3.82754),
                 "agua": (dict(nivel_freatico=2.0), 2.25891, 2.15244),
                 # el agua no puede estar más arriba que el terreno
                 "agua alta": (dict(nivel_freatico=9.0), 1.82236, 1.70991),
                 # una carga entraba o no según el centro de la dovela
                 "carga angosta": (dict(sobrecargas=angosta), 2.26995, 2.16921),
                 "sismo": (dict(kh=0.15), 1.78436, 1.69790),
                 "sismo y carga": (dict(kh=0.15, sobrecargas=[{"x_ini": 22.0, "x_fin": 26.0, "q": 5.0}]),
                                   1.53471, 1.44611)}
        for nombre, (kw, bishop, fellenius) in casos.items():
            for metodo, esperado in (("bishop", bishop), ("fellenius", fellenius)):
                self.assertLess(abs(self.fs(metodo, **kw) / esperado - 1.0), 0.004, msg=f"{nombre}, {metodo}")

    def test_dos_masas_en_un_circulo(self):
        """Una berma: la de abajo da 8.70 y la de arriba 3.64. Se juntaban y daba 4.92."""
        berma = [(0.0, 0.0), (10.0, 0.0), (14.0, 5.0), (20.0, 5.0), (24.0, 10.0), (50.0, 10.0)]
        r = factor_seguridad(7.0, 32.0, 28.9, berma, SUELO)
        self.assertLess(abs(r["FS"] / 3.6377 - 1.0), 0.004)
        self.assertAlmostEqual(r["x_ini"], 21.70, places=1)
        self.assertAlmostEqual(r["x_fin"], 25.73, places=1)
        # entre las dos el arco va por el aire: una carga ahí no es otra masa
        carga = [{"x_ini": 18.0, "x_fin": 21.0, "q": 10.0}]
        self.assertAlmostEqual(factor_seguridad(7.0, 32.0, 28.9, berma, SUELO, sobrecargas=carga)["FS"], r["FS"], places=9)

    def test_si_bishop_no_es_de_fiar_se_da_fellenius(self):
        """Con mα < 0.2 en alguna dovela, Bishop da números sin sentido: acá, −2.49."""
        r = factor_seguridad(15.8, 11.7, 11.7, [(0.0, 0.0), (20.0, 0.0), (26.0, 6.0), (60.0, 6.0)],
                             [{"espesor": 99.0, "gamma": 1.8, "c": 0.0, "phi": 25.0}], nivel_freatico=6.0)
        self.assertEqual(r["metodo"], "fellenius")
        self.assertAlmostEqual(r["FS"], 0.0269, places=3)
        # y acá convergía a 2.36, «cumple»; Fellenius da 1.25
        suelo = [{"espesor": 99.0, "gamma": 1.8, "c": 0.0, "phi": 40.0}]
        perfil = [(0.0, 0.0), (20.0, 0.0), (26.0, 6.0), (60.0, 6.0)]
        r = factor_seguridad(23.0, 6.5, 14.0, perfil, suelo, nivel_freatico=6.0)
        self.assertAlmostEqual(r["FS"], 1.254, places=2)
        self.assertFalse(r["cumple"])
        b = buscar_circulo_critico(perfil, suelo, (23.0, 23.0, 1), (6.5, 6.5, 1), (14.0, 14.0, 1), nivel_freatico=6.0)
        self.assertEqual(len(b["avisos"]), 1)                   # una malla de un solo círculo no tiene borde
        self.assertIn("Fellenius", b["avisos"][0])
        self.assertEqual(factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO)["metodo"], "bishop")


class TestHaciaDondeDesliza(unittest.TestCase):

    ESPEJO = [(-x, y) for x, y in reversed(PERFIL)]

    def test_un_talud_y_su_espejo_dan_lo_mismo(self):
        """Si el terreno bajaba hacia la derecha, los círculos se descartaban sin aviso."""
        a = factor_seguridad(16.0, 14.0, 15.0, PERFIL, SUELO, nivel_freatico=2.0, kh=0.1)
        b = factor_seguridad(-16.0, 14.0, 15.0, self.ESPEJO, SUELO, nivel_freatico=2.0, kh=0.1)
        self.assertAlmostEqual(a["FS"], b["FS"], places=9)
        self.assertEqual((a["desliza_hacia"], b["desliza_hacia"]), ("izquierda", "derecha"))
        malla = dict(y_centros=(9.0, 18.0, 4), radios=(10.0, 20.0, 4))
        a = buscar_circulo_critico(PERFIL, SUELO, x_centros=(10.0, 20.0, 4), **malla)
        b = buscar_circulo_critico(self.ESPEJO, SUELO, x_centros=(-20.0, -10.0, 4), **malla)
        self.assertAlmostEqual(a["FS"], b["FS"], places=3)

    def test_en_un_terraplen_manda_el_lado_mas_parado(self):
        """Solo se miraba el que baja hacia la izquierda: decía 14.05 y es 1.7."""
        perfil = [(-40.0, 0.0), (-10.0, 6.0), (10.0, 6.0), (12.0, 0.0), (40.0, 0.0)]
        r = buscar_circulo_critico(perfil, SUELO, (-14.0, 26.0, 6), (6.5, 16.5, 3), (6.0, 18.0, 4))
        self.assertEqual(r["critico"]["desliza_hacia"], "derecha")
        self.assertLess(r["FS"], 1.75)

    def test_terreno_plano_no_tiene_circulo_critico(self):
        """Con el momento casi en cero daba FS = 5·10¹⁵ y «cumple»."""
        perfil = [(0.0, 0.0), (10.0, 0.0), (12.0, 20.0), (40.0, 20.0)]
        r = factor_seguridad(18.0, 22.0, 6.0, perfil, [{"espesor": 40.0, "gamma": 1.9, "c": 0.5, "phi": 35.0}])
        self.assertFalse(r["valido"])
        self.assertIn("no desliza", r["motivo"])
        plano = buscar_circulo_critico([(0.0, 0.0), (40.0, 0.0)], SUELO, (10.0, 30.0, 3), (2.0, 6.0, 3), (4.0, 9.0, 3))
        self.assertFalse(plano["valido"])
        self.assertIn("no desliza", plano["motivo"])
        # con sismo sí hay hacia dónde
        self.assertTrue(factor_seguridad(18.0, 22.0, 6.0, perfil, SUELO, kh=0.2)["valido"])


class TestAvisosDeLaBusqueda(unittest.TestCase):

    def test_avisa_si_el_critico_quedo_en_el_borde(self):
        chica = buscar_circulo_critico(PERFIL, SUELO, (15.0, 16.0, 2), (12.0, 13.0, 2), (12.0, 13.0, 2))
        self.assertTrue(any("borde de la malla" in a for a in chica["avisos"]))
        amplia = buscar_circulo_critico(PERFIL, SUELO, (5.0, 25.0, 4), (7.0, 30.0, 4), (6.0, 36.0, 5))
        self.assertEqual(amplia["avisos"], [])
        self.assertLess(amplia["FS"], chica["FS"])

    def test_avisa_si_se_sale_del_perfil(self):
        corto = [(9.0, 0.0), (10.0, 0.0), (22.0, 6.0), (23.0, 6.0)]
        r = factor_seguridad(**CIRCULO, perfil=corto, estratos=SUELO)
        self.assertTrue(r["fuera_del_perfil"])
        self.assertFalse(factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO)["fuera_del_perfil"])
        b = buscar_circulo_critico(corto, SUELO, (14.0, 18.0, 3), (12.0, 16.0, 3), (13.0, 17.0, 3))
        self.assertTrue(any("perfil" in a for a in b["avisos"]))

    def test_cuenta_los_descartados(self):
        r = buscar_circulo_critico(PERFIL, SUELO, (13.0, 19.0, 4), (11.0, 40.0, 4), (12.0, 19.0, 4))
        # 4 × 4 centros con 4 radios, más los que pasan por los quiebres del terreno
        self.assertGreaterEqual(r["evaluados"] + sum(r["descartados"].values()), 64)
        self.assertGreater(r["descartados"]["el círculo no corta el terreno"], 0)

    def test_afina_alrededor_del_mejor_de_la_malla(self):
        """La malla sola daba 1.52 y «cumple» en un corte a 60° que está en 1.46."""
        malla = dict(x_centros=(13.0, 19.0, 4), y_centros=(11.0, 17.0, 4), radios=(12.0, 19.0, 4))
        r = buscar_circulo_critico(PERFIL, SUELO, **malla)
        sola = min(f["FS"] for x in (13.0, 15.0, 17.0, 19.0) for y in (11.0, 13.0, 15.0, 17.0)
                   for R in (12.0, 12.0 + 7 / 3, 12.0 + 14 / 3, 19.0)
                   if (f := factor_seguridad(x, y, R, PERFIL, SUELO))["valido"])
        self.assertLess(r["FS"], sola - 0.005)
        for k, (a, b, _) in (("xc", malla["x_centros"]), ("yc", malla["y_centros"]), ("R", malla["radios"])):
            self.assertTrue(a <= r["circulo"][k] <= b)              # sin salir de la malla

    def test_no_corta_la_zapata(self):
        malla = ((5.0, 25.0, 4), (7.0, 25.0, 4), (6.0, 30.0, 4))
        libre = buscar_circulo_critico(PERFIL, SUELO, *malla)
        x0, x1 = libre["critico"]["x_ini"], libre["critico"]["x_fin"]
        zapata = (x0 - 0.5, x0 + 1.5)
        con = buscar_circulo_critico(PERFIL, SUELO, *malla, no_cortar=zapata)
        self.assertGreater(con["FS"], libre["FS"])
        for x in (con["critico"]["x_ini"], con["critico"]["x_fin"]):
            self.assertFalse(zapata[0] < x < zapata[1])
        c = libre["circulo"]
        r = factor_seguridad(c["xc"], c["yc"], c["R"], PERFIL, SUELO, no_cortar=(x1 - 1.0, x1 + 1.0))
        self.assertEqual(r["motivo"], "el círculo corta la zapata")


class TestSismo(unittest.TestCase):

    def test_baja_el_fs_y_el_minimo_es_otro(self):
        """Tabla H.2.4-1: 1.50 estático y 1.05 seudo-estático."""
        quieto = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO)
        sismo = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO, kh=0.30)
        self.assertLess(sismo["FS"], quieto["FS"])
        self.assertEqual((quieto["minimo"], sismo["minimo"]), (1.5, 1.05))
        self.assertLess(sismo["FS"], 1.5)
        self.assertTrue(sismo["cumple"])
        self.assertFalse(factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO, kh=0.60)["cumple"])

    def test_la_busqueda_tambien(self):
        malla = dict(x_centros=(13.0, 19.0, 3), y_centros=(11.0, 17.0, 3), radios=(12.0, 19.0, 3))
        quieto, sismo = (buscar_circulo_critico(PERFIL, SUELO, **malla, kh=k) for k in (0.0, 0.2))
        self.assertLess(sismo["FS"], quieto["FS"])
        self.assertEqual(sismo["minimo"], 1.05)


class TestEfectosDesfavorables(unittest.TestCase):

    def test_agua_baja_el_fs(self):
        seco = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO)
        mojado = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                                  nivel_freatico=4.0)
        self.assertLess(mojado["FS"], seco["FS"])

    def test_sobrecarga_encima_baja_el_fs(self):
        """El muro entra por acá: como carga sobre el terreno."""
        sin = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO)
        con = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                               sobrecargas=[{"x_ini": 22.0, "x_fin": 30.0,
                                             "q": 10.0}])
        self.assertLess(con["FS"], sin["FS"])

    def test_talud_mas_parado_baja_el_fs(self):
        """Hay que comparar el círculo CRÍTICO de cada talud, no un círculo
        fijo: uno bien colocado para el talud suave queda mal colocado para el
        parado y da un FS mayor que no significa nada."""
        suave = [(0.0, 0.0), (10.0, 0.0), (26.0, 6.0), (40.0, 6.0)]
        parado = [(0.0, 0.0), (10.0, 0.0), (16.0, 6.0), (40.0, 6.0)]
        malla = dict(x_centros=(11.0, 22.0, 6), y_centros=(9.0, 20.0, 6),
                     radios=(10.0, 22.0, 6))
        a = buscar_circulo_critico(suave, SUELO, **malla)
        b = buscar_circulo_critico(parado, SUELO, **malla)
        self.assertTrue(a["valido"] and b["valido"])
        self.assertLess(b["FS"], a["FS"])


class TestValidaciones(unittest.TestCase):

    def test_metodo_desconocido(self):
        with self.assertRaises(ValueError):
            factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO,
                             metodo="janbu")

    def test_sin_estratos(self):
        with self.assertRaises(ValueError):
            factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=[])

    def test_radio_invalido(self):
        with self.assertRaises(ValueError):
            factor_seguridad(16.0, 14.0, -1.0, PERFIL, SUELO)

    def test_datos_que_se_tragaba(self):
        """Un perfil al revés daba cualquier cosa y un estrato sin peso, 1.8 Tn/m³."""
        for perfil, estratos, kh, palabra in (
                (PERFIL[::-1], SUELO, 0.0, "izquierda a derecha"),
                (PERFIL[:1], SUELO, 0.0, "dos puntos"),
                (PERFIL, [{"espesor": 20.0, "c": 2.0, "phi": 20.0}], 0.0, "gamma"),
                (PERFIL, SUELO, -0.1, "kh")):
            with self.assertRaises(ValueError) as e:
                factor_seguridad(**CIRCULO, perfil=perfil, estratos=estratos, kh=kh)
            self.assertIn(palabra, str(e.exception))

    def test_circulo_que_no_corta_el_terreno(self):
        r = factor_seguridad(16.0, 200.0, 2.0, PERFIL, SUELO)
        self.assertFalse(r["valido"])
        self.assertIn("motivo", r)

    def test_circulo_con_el_centro_mas_bajo_que_la_corona(self):
        """El arco de abajo termina adentro del terreno: no hay superficie de falla."""
        r = factor_seguridad(16.0, 5.0, 8.0, PERFIL, SUELO)
        self.assertEqual(r["motivo"], "el círculo no corta el terreno")

    def test_veredicto_contra_el_minimo(self):
        r = factor_seguridad(**CIRCULO, perfil=PERFIL, estratos=SUELO)
        self.assertEqual(r["minimo"], FS_GLOBAL_MIN)
        self.assertEqual(r["cumple"], r["FS"] >= FS_GLOBAL_MIN)


class TestBusquedaCritica(unittest.TestCase):

    MALLA = dict(x_centros=(13.0, 19.0, 4), y_centros=(11.0, 17.0, 4),
                 radios=(12.0, 19.0, 4))

    def test_encuentra_un_critico(self):
        r = buscar_circulo_critico(PERFIL, SUELO, **self.MALLA)
        self.assertTrue(r["valido"])
        self.assertGreater(r["evaluados"], 0)
        self.assertIn("xc", r["circulo"])

    def test_el_critico_es_el_minimo_de_la_malla(self):
        """Fuerza bruta a propósito: ningún círculo evaluado puede tener un FS
        menor que el reportado como crítico."""
        r = buscar_circulo_critico(PERFIL, SUELO, **self.MALLA)
        for xc in (13.0, 15.0, 17.0, 19.0):
            for yc in (11.0, 13.0, 15.0, 17.0):
                for R in (12.0, 14.0, 16.0, 19.0):
                    one = factor_seguridad(xc, yc, R, PERFIL, SUELO)
                    if one["valido"]:
                        self.assertLessEqual(r["FS"] - 1e-9, one["FS"])

    def test_malla_sin_circulos_validos(self):
        r = buscar_circulo_critico(PERFIL, SUELO,
                                   x_centros=(500.0, 500.0, 1),
                                   y_centros=(500.0, 500.0, 1),
                                   radios=(1.0, 1.0, 1))
        self.assertFalse(r["valido"])

    def test_pasos_invalidos(self):
        with self.assertRaises(ValueError):
            buscar_circulo_critico(PERFIL, SUELO, x_centros=(1.0, 2.0, 0),
                                   y_centros=(1.0, 2.0, 2),
                                   radios=(1.0, 2.0, 2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
