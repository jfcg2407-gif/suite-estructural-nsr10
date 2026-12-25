"""
Pruebas de engine/memoria.py.

Una memoria de cálculo no es un volcado de números: tiene que dejar RASTREAR
cada resultado hasta su fórmula, y tiene que decir lo que NO verificó. Eso
último es lo que más se prueba acá, porque una memoria que calla sus huecos da
confianza falsa — es peor que no tenerla.
"""
import math
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.cabezal_pilotes import (capacidad_pilote, malla_rectangular,
                                     reparto_cargas, verificar_cabezal,
                                     verificar_traccion)
from engine.memoria import memoria_cabezal, memoria_muro
from engine.muro_contencion import (disenar, verificar,
                                     verificar_estabilidad_global,
                                     verificar_sismo)

GEOM = dict(H=5.0, t_zapata=0.6, L_base=4.1, a_punta=0.9, t_pantalla=0.5)
SUELO = dict(gamma_relleno=2.03, phi_grados=22.27, sigma_adm=15.0,
             mu_friccion=0.65)
MAT = dict(fc=210.0, fy=4200.0)


def _muro(con_sismo=False, con_global=False, con_diseno=True):
    r = verificar(**GEOM, **SUELO, D_empotramiento=1.0)
    d = disenar(r, t_pantalla=0.5, a_punta=0.9, t_zapata=0.6, L_base=4.1,
                gamma_relleno=2.03, phi_grados=22.27, **MAT) if con_diseno else None
    s = verificar_sismo(**GEOM, **SUELO, kh=0.15,
                        D_empotramiento=1.0) if con_sismo else None
    g = None
    if con_global:
        g = verificar_estabilidad_global(
            **GEOM, gamma_relleno=2.03,
            perfil=[(0.0, 0.0), (8.0, 0.0), (20.0, 6.0), (40.0, 6.0)],
            estratos=[{"espesor": 20.0, "gamma": 1.9, "c": 2.5, "phi": 24.0}],
            x_muro=8.0, x_centros=(10.0, 18.0, 3), y_centros=(9.0, 16.0, 3),
            radios=(10.0, 18.0, 3))
    return memoria_muro(r, GEOM, SUELO, diseno=d, sismo=s, global_=g)


class TestMemoriaMuro(unittest.TestCase):

    def test_trae_los_datos_de_entrada(self):
        txt = _muro()
        for clave in ("GEOMETRÍA", "SUELO Y MATERIALES", "5.000", "2.030",
                      "22.270"):
            self.assertIn(clave, txt)

    def test_cada_resultado_va_con_su_formula(self):
        """Rastreabilidad: el revisor tiene que poder seguir la cuenta."""
        txt = _muro()
        for formula in ("tan²(45 − φ/2)", "½·Ka·γ·H²", "= E · brazo",
                        "= H − t_zapata"):
            self.assertIn(formula, txt)

    def test_veredictos_comparan_contra_el_minimo(self):
        txt = _muro()
        self.assertIn("FS volcamiento", txt)
        self.assertIn("FS deslizamiento", txt)
        for fila in (r"FS volcamiento .*≥\s+3\.00", r"FS deslizamiento .*≥\s+1\.60",
                     r"e/B .*≤\s+0\.167", r"desplante .*≥\s+1\.00"):
            self.assertRegex(txt, fila)

    def test_tabla_de_pesos_con_totales(self):
        txt = _muro()
        self.assertIn("zapata", txt)
        self.assertIn("pantalla", txt)
        self.assertIn("relleno", txt)
        self.assertIn("TOTAL", txt)

    def test_declara_que_el_pasivo_no_estabiliza(self):
        txt = _muro()
        self.assertIn("pasivo NO se considera estabilizante", txt)

    def test_el_deslizamiento_se_compara_sin_el_pasivo(self):
        """H.6.7(b). El factor con el pasivo sale aparte y sin veredicto."""
        r = verificar(**GEOM, **SUELO, D_empotramiento=1.5, usar_pasivo=True)
        txt = memoria_muro(r, GEOM, SUELO)
        des = r["deslizamiento"]
        self.assertRegex(txt, rf"FS deslizamiento .*{des['FS_sin_pasivo']:.3f} .*≥\s+1\.60")
        self.assertRegex(txt, rf"con el empuje pasivo .*{des['FS']:.3f}")


class TestMemoriaConAguaYLlave(unittest.TestCase):
    """Con agua escribía «Ea = ½·Ka·γ·H²» y no nombraba el empuje del agua ni la subpresión: con
    los números impresos no salía el factor de seguridad."""

    AGUA = dict(altura_agua=3.0, gamma_sat=2.2)
    LLAVE = dict(d_llave=0.6, phi_cimentacion=30.0, gamma_cimentacion=1.9)

    def _memoria(self, sismo=None, **extra):
        r = verificar(**GEOM, **SUELO, D_empotramiento=1.0, q=1.0, **extra)
        d = disenar(r, 0.5, 0.9, 0.6, 4.1, 2.03, 22.27, **MAT, q=1.0)
        return memoria_muro(r, GEOM, SUELO, diseno=d, sismo=sismo)

    def _n(self, txt, renglon):
        return float(re.search(rf"^\s*{renglon}\s+(-?[\d.,]+)", txt, re.M)[1].replace(",", ""))

    def test_la_cuenta_se_puede_rehacer(self):
        txt = self._memoria(**self.AGUA, **self.LLAVE)
        n = lambda renglon: self._n(txt, renglon)
        E = n("E total")
        self.assertAlmostEqual(n(r"Ea \(relleno\)") + n("E del agua") + n(r"Eq \(sobrecarga\)"), E, delta=0.002)
        self.assertAlmostEqual(n("E del agua"), 0.5 * 3.0 ** 2, places=3)
        self.assertAlmostEqual(n(r"U \(subpresión\)"), 0.5 * 3.0 * 4.1, places=3)
        self.assertAlmostEqual(n("M de la subpresión"), n(r"U \(subpresión\)") * 4.1 * 2 / 3, delta=0.002)
        W, _, M = re.search(r"TOTAL\s+([\d.,]+)(\s+)([\d.,]+)", txt).groups()
        W, M = float(W), float(M)
        self.assertAlmostEqual(M / (n("M volcador") + n("M de la subpresión")), n("FS volcamiento"), delta=0.006)
        self.assertAlmostEqual(n("fuerza que resiste"), 0.65 * (W - n(r"U \(subpresión\)")) + n("ΔEp de la llave"),
                               delta=0.002)
        self.assertAlmostEqual(n("fuerza que resiste") / E, n("FS deslizamiento"), delta=0.006)
        self.assertEqual((n("altura del agua"), n("gamma sat")), (3.0, 2.2))
        self.assertNotIn("½·Ka·γ·H²", txt)
        self.assertIn("H.6.5", txt)

    def test_sin_agua_ni_llave_no_las_nombra(self):
        txt = self._memoria()
        self.assertIn("½·Ka·γ·H²", txt)
        for palabra in ("agua", "subpresión", "llave", "fuerza que resiste", "H.6.5"):
            self.assertNotIn(palabra, txt)
        self.assertIn("ΔEp de la llave", self._memoria(**self.LLAVE))
        self.assertNotIn("subpresión", self._memoria(**self.LLAVE))

    def test_el_sismo_sin_el_agua_se_declara(self):
        sismo = verificar_sismo(**GEOM, **SUELO, kh=0.15, D_empotramiento=1.0)
        self.assertIn("sismo con el agua detrás", self._memoria(sismo, **self.AGUA))
        self.assertNotIn("sismo con el agua detrás", self._memoria(sismo))

    def test_el_talon_que_se_dobla_al_reves(self):
        muro = dict(H=2.817, t_zapata=0.345, L_base=4.177, a_punta=1.618, t_pantalla=0.443)
        suelo = dict(gamma_relleno=1.463, phi_grados=43.86, sigma_adm=11.68, mu_friccion=0.537)
        r = verificar(**muro, **suelo, q=0.519)
        d = disenar(r, 0.443, 1.618, 0.345, 4.177, 1.463, 43.86, **MAT, q=0.519)
        txt = memoria_muro(r, muro, suelo, diseno=d)
        abajo = txt[txt.index("TALÓN, CARA DE ABAJO"):]
        self.assertAlmostEqual(self._n(abajo, "Mu"), d["talon"]["inferior"]["Mu"], places=3)
        self.assertIn(d["talon"]["inferior"]["refuerzo"]["texto"], abajo[:900])
        self.assertNotIn("CARA DE ABAJO", self._memoria())


class TestMemoriaConSobrecarga(unittest.TestCase):

    def test_dice_que_no_pesa_y_con_que_posicion_sale_cada_cifra(self):
        r = verificar(**{**GEOM, "a_punta": 0.4}, **SUELO, D_empotramiento=1.0, q=1.0)
        txt = memoria_muro(r, GEOM, SUELO)
        self.assertIn("sobrecarga empuja y no se cuenta en estos pesos", txt)
        self.assertEqual((r["presiones"]["sobrecarga"], r["excentricidad"]["sobrecarga"]),
                         ("en todo el relleno", "detrás del talón"))
        self.assertRegex(txt, r"σ máxima .*sobrecarga en todo el relleno")
        self.assertRegex(txt, r"e/B .*sobrecarga detrás del talón")
        self.assertRegex(txt, rf"excentricidad .*{r['excentricidad']['e']:.3f}")

    def test_sin_sobrecarga_no_la_nombra(self):
        self.assertNotIn("sobrecarga", _muro().lower())


class TestMemoriaDelSismo(unittest.TestCase):

    def _memoria(self, **otros):
        datos = {**SUELO, "kh": 0.15, "D_empotramiento": 1.0, **otros}
        s = verificar_sismo(**GEOM, **datos)
        return s, memoria_muro(verificar(**GEOM, **SUELO, D_empotramiento=1.0), GEOM,
                               SUELO, sismo=s)

    def test_cada_chequeo_sale_con_su_minimo(self):
        """Decía «NO CUMPLE» sin mostrar qué fallaba cuando era la presión."""
        s, txt = self._memoria(sigma_adm=12.0, phi_grados=30.0)
        self.assertFalse(s["capacidad_portante"]["cumple"])
        for fila in (r"FS volcamiento sismo .*≥\s+2\.00", r"FS deslizamiento sismo .*≥\s+1\.05",
                     r"e/B sismo .*≤\s+0\.250   CUMPLE",
                     rf"σ máxima sismo +{s['presiones']['sigma_max']:.3f} .*≤\s+12\.00   NO"):
            self.assertRegex(txt, fila)

    def test_la_cuenta_se_puede_rehacer(self):
        s, txt = self._memoria(q=1.0, d_llave=0.6, phi_cimentacion=25.0,
                               gamma_cimentacion=1.8)
        caso = s["casos"]["en todo el relleno"]
        for etiqueta, valor in (("E total", caso["sismo"]["E"]),
                                ("inercia kh·W", caso["inercia"]["F"]),
                                ("M volcador", caso["M_volcador"]),
                                ("M estabilizador", caso["M_estabilizador"]),
                                ("ΔEp de la llave", s["llave"]["delta_Ep"])):
            self.assertRegex(txt, rf"{etiqueta} .*{valor:,.3f}")
        self.assertRegex(txt, r"FS volcamiento sismo .*sobrecarga en todo el relleno")

    def test_un_analisis_sin_solucion_no_se_calla(self):
        s, txt = self._memoria(kh=0.6)
        self.assertFalse(s["valido"])
        self.assertIn("SIN SOLUCIÓN", txt)
        self.assertIn(s["motivo"], " ".join(txt.split()))
        self.assertRegex(txt, r"Estabilidad sísmica: +SIN SOLUCIÓN")
        txt = memoria_muro(verificar(**GEOM, **SUELO), GEOM, SUELO,
                           global_={"valido": False, "motivo": "sin círculos"})
        self.assertRegex(txt, r"Estabilidad global: +SIN SOLUCIÓN")
        self.assertIn("sin círculos", txt)


class TestMemoriaDelAcero(unittest.TestCase):

    def _memoria(self, kh=0.0, kh_diseno=None, q=0.0, cambio=None):
        suelo = {**SUELO, "sigma_adm": 25.0}
        r = verificar(**GEOM, **suelo, D_empotramiento=1.0, q=q)
        d = disenar(r, t_pantalla=0.5, a_punta=0.9, t_zapata=0.6, L_base=4.1,
                    gamma_relleno=2.03, phi_grados=22.27, q=q, **MAT,
                    kh=kh if kh_diseno is None else kh_diseno)
        s = verificar_sismo(**GEOM, **suelo, kh=kh, q=q, D_empotramiento=1.0) if kh else None
        return d, memoria_muro(r, GEOM, suelo, diseno={**d, **(cambio or {})}, sismo=s)

    def test_dice_con_que_combinacion_sale_cada_pieza(self):
        d, txt = self._memoria(kh=0.1, q=1.0)
        self.assertRegex(txt, rf"Mu +{d['pantalla']['Mu']:.3f} Tn·m/m +C\.9-5\n")
        self.assertRegex(txt, rf"Mu +{d['talon']['Mu']:.3f} Tn·m/m +C\.9-5, sobrecarga en todo")

    def test_trae_el_refuerzo_horizontal(self):
        d, txt = self._memoria()
        self.assertRegex(txt, r"As horizontal +10\.000 cm²/m +0\.0020·b·t")
        self.assertIn(d["pantalla"]["refuerzo_horizontal"]["texto"], txt)

    def test_una_seccion_que_no_alcanza_no_cumple(self):
        """El veredicto miraba solo el cortante."""
        self.assertRegex(self._memoria()[1], r"Secciones de concreto: CUMPLEN")
        txt = self._memoria(cambio={"secciones_suficientes": False})[1]
        self.assertRegex(txt, r"Secciones de concreto: NO CUMPLEN")
        txt = self._memoria(cambio={"corte_cumple_todo": False})[1]
        self.assertRegex(txt, r"Secciones de concreto: NO CUMPLEN")

    def test_si_el_acero_no_mira_el_sismo_lo_declara(self):
        falta = "refuerzo con el sismo de la sección 7"
        for datos, dicho in (((0.1, 0.0), True), ((0.1, 0.05), True), ((0.1, 0.1), False),
                             ((0.0, 0.0), False)):
            txt = self._memoria(*datos)[1]
            self.assertEqual(falta in txt[txt.index("NO CUBRE"):], dicho, datos)
        txt = self._memoria(kh=0.1, cambio={"kv": 0.05})[1]
        self.assertIn(falta, txt[txt.index("NO CUBRE"):])

    def test_un_diseno_sin_solucion_no_se_calla(self):
        d, txt = self._memoria(kh_diseno=0.6)
        self.assertFalse(d["valido"])
        self.assertIn(d["motivo"], " ".join(txt[txt.index("8. REFUERZO"):].split()))
        self.assertRegex(txt, r"Secciones de concreto: SIN SOLUCIÓN")


class TestAlcanceDeclarado(unittest.TestCase):
    """Lo que no se verificó tiene que aparecer dicho, no omitido."""

    def test_sin_sismo_lo_declara_faltante(self):
        txt = _muro(con_sismo=False)
        self.assertIn("verificación sísmica", txt)
        self.assertIn("NO CUBRE", txt)

    def test_con_sismo_deja_de_estar_en_faltantes(self):
        txt = _muro(con_sismo=True)
        i = txt.index("NO CUBRE")
        self.assertNotIn("verificación sísmica", txt[i:])
        self.assertIn("MONONOBE-OKABE", txt)

    def test_sin_profundidad_declara_que_falta_el_desplante(self):
        txt = memoria_muro(verificar(**GEOM, **SUELO), GEOM, SUELO)
        self.assertIn("desplante de 1 m (H.6.7(a))", txt[txt.index("NO CUBRE"):])
        self.assertNotIn("desplante de 1 m", _muro())

    def test_sin_global_lo_declara_faltante(self):
        txt = _muro(con_global=False)
        i = txt.index("NO CUBRE")
        self.assertIn("falla profunda", txt[i:])

    def test_los_avisos_de_la_busqueda_se_imprimen(self):
        g = verificar_estabilidad_global(
            **GEOM, gamma_relleno=2.03, perfil=[(0.0, 0.0), (8.0, 0.0), (20.0, 6.0), (40.0, 6.0)],
            estratos=[{"espesor": 20.0, "gamma": 1.9, "c": 2.5, "phi": 24.0}], x_muro=8.0, kh=0.1,
            x_centros=(14.0, 15.0, 2), y_centros=(12.0, 13.0, 2), radios=(16.0, 17.0, 2))
        r = verificar(**GEOM, **SUELO, D_empotramiento=1.0)
        txt = memoria_muro(r, GEOM, SUELO, global_=g)
        self.assertIn("ATENCIÓN: El crítico quedó en el borde de la malla", txt)
        self.assertIn("≥   1.05", txt)
        self.assertIn("kh = 0.1", txt)

    def test_el_veredicto_dice_por_que(self):
        """Sin la profundidad de la base (H.6.7(a)) decía «CUMPLE»."""
        sin = verificar(**GEOM, **SUELO)
        txt = memoria_muro(sin, GEOM, SUELO)
        self.assertIn("Estabilidad estática: SIN VEREDICTO, falta: desplante", txt)
        flojo = {**SUELO, "sigma_adm": 1.0}
        r = verificar(**GEOM, **flojo, D_empotramiento=0.5)
        s = verificar_sismo(**GEOM, **flojo, kh=0.15, D_empotramiento=0.5)
        txt = memoria_muro(r, GEOM, flojo, sismo=s)
        for r_, nombre in ((r, "Estabilidad estática: NO CUMPLE: "), (s, "Estabilidad sísmica:  NO CUMPLE: ")):
            self.assertIn("capacidad portante", r_["no_cumple"])
            self.assertIn("desplante", r_["no_cumple"])
            self.assertIn(nombre + ", ".join(r_["no_cumple"]), txt)

    def test_dice_con_que_sobrecarga(self):
        """Decía «(sobrecarga sin sobrecarga)». Con el talón largo, la resultante se corre hacia
        atrás y la excentricidad la decide el muro sin sobrecarga."""
        geo = dict(H=4.0, t_zapata=0.45, t_pantalla=0.35, L_base=6.0, a_punta=1.5)
        suelo = dict(gamma_relleno=1.8, phi_grados=32.0, sigma_adm=18.0, mu_friccion=0.5)
        r = verificar(**geo, **suelo, q=1.0, D_empotramiento=1.0)
        self.assertEqual([r[k]["sobrecarga"] for k in ("presiones", "excentricidad")],
                         ["en todo el relleno", "sin sobrecarga"])
        texto = memoria_muro(r, geo, suelo)
        self.assertNotIn("sobrecarga sin", texto)
        self.assertIn("CUMPLE   (sin sobrecarga)", texto)
        self.assertIn("CUMPLE   (sobrecarga en todo el relleno)", texto)

    def test_en_reposo_lo_dice(self):
        k0 = 1 - math.sin(math.radians(SUELO["phi_grados"]))
        texto = memoria_muro(verificar(**GEOM, **SUELO, ka=k0, D_empotramiento=1.0), GEOM, SUELO)
        self.assertIn("en reposo (H.6.4.3)", texto)
        self.assertNotIn("dado; el de Rankine", texto)

    def test_un_ka_dado_no_se_firma_como_rankine(self):
        dado = verificar(**GEOM, **SUELO, ka=0.51, D_empotramiento=1.0)
        self.assertIn("dado; el de Rankine con φ es 0.450", memoria_muro(dado, GEOM, SUELO))
        self.assertNotIn("[Rankine]", memoria_muro(dado, GEOM, SUELO))
        self.assertIn("[Rankine]", _muro())

    def test_la_llave_que_no_cuenta_se_dice(self):
        r = verificar(**GEOM, **SUELO, D_empotramiento=1.0)
        s = verificar_sismo(**GEOM, **SUELO, kh=0.3, D_empotramiento=1.0, d_llave=0.5,
                            phi_cimentacion=10.0, gamma_cimentacion=1.8)
        self.assertIn("La llave no cuenta: φ < θ", memoria_muro(r, GEOM, SUELO, sismo=s))

    def test_con_global_aparece_la_seccion(self):
        txt = _muro(con_global=True)
        self.assertIn("ESTABILIDAD GLOBAL", txt)
        self.assertIn("círculo crítico", txt)
        i = txt.index("NO CUBRE")
        self.assertNotIn("falla profunda", txt[i:])

    def test_sin_diseno_lo_declara_faltante(self):
        txt = _muro(con_diseno=False)
        i = txt.index("NO CUBRE")
        self.assertIn("refuerzo", txt[i:])

    def test_siempre_declara_los_huecos_estructurales(self):
        """Asentamientos y drenaje NUNCA los cubre este módulo: van siempre."""
        txt = _muro(con_sismo=True, con_global=True)
        i = txt.index("NO CUBRE")
        self.assertIn("asentamientos", txt[i:])
        self.assertIn("drenaje", txt[i:])


class TestMemoriaCabezal(unittest.TestCase):

    def _base(self, **extra):
        base = dict(P=400.0, Mx=0.0, My=0.0, m=2, n=2, s=1.5, D=0.5,
                    h_cabezal=0.9, fc=210.0, Q_adm_pilote=150.0)
        base.update(extra)
        return verificar_cabezal(**base)

    def test_tabla_de_reparto_por_pilote(self):
        txt = memoria_cabezal(self._base())
        self.assertIn("REPARTO DE CARGAS", txt)
        self.assertIn("Qi = P/n", txt)
        self.assertIn("Q máxima", txt)

    def test_punzonamiento_con_formula(self):
        """El coeficiente impreso es el que se usó: 0.33 MPa son 1.054 en kg/cm²."""
        txt = memoria_cabezal(self._base())
        self.assertIn("π(D + d)/4 + los dos bordes", txt)
        self.assertIn("φ·1.054·√f'c·bo·d", txt)
        ancho = memoria_cabezal(self._base(D=1.5, s=4.0, h_cabezal=0.42, P=100.0))
        self.assertIn("φ·1.035·√f'c·bo·d", ancho)         # manda αs = 20 (C.11.11.2.1)

    def test_imprime_todo_lo_que_decide(self):
        """Con todo en «CUMPLE» salía «NO CUMPLE» al final: el punzonamiento de la
        columna, la altura y el concreto del pilote no se imprimían."""
        txt = memoria_cabezal(self._base(P=240.0, c_columna=0.5))
        for parte in ("C.15.11.3", "0.25·f'c·Ag", "0.35·f'c·Ag", "C.15.7", "4(c + d)", "C.11.11.7",
                      "a d de la cara", "en la cara (CR15.5.4)", "Qu [Tn]"):
            self.assertIn(parte, txt)
        self.assertEqual(txt.count("φ·1.054·√f'c·bo·d"), 2)          # pilote y columna
        self.assertNotIn("NO CUMPLE", txt)
        self.assertIn("Cabezal y grupo: CUMPLE", txt)

    def test_el_veredicto_dice_por_que(self):
        for kw, motivos in ((dict(P=400.0, c_columna=0.4), ["punzonamiento de la columna", "cortante en x"]),
                            (dict(P=20.0, h_cabezal=0.35, c_columna=0.4), ["altura sobre el refuerzo (C.15.7)"]),
                            (dict(P=240.0, c_columna=0.5, Q_adm_pilote=50.0), ["capacidad del suelo"])):
            r = self._base(**kw)
            txt = memoria_cabezal(r)
            veredicto = txt[txt.index("VEREDICTO"):txt.index("NO CUBRE")]
            self.assertIn("NO CUMPLE", veredicto)
            for m in motivos:
                self.assertIn("· " + m, veredicto, msg=str(kw))
            # y cada renglón que falla está arriba con su «NO CUMPLE»
            self.assertGreaterEqual(txt[:txt.index("VEREDICTO")].count("NO CUMPLE"), len(r["no_cumple"]))

    def test_sin_columna_no_dice_que_cumple(self):
        """Decía «CUMPLE» y no listaba lo que faltó."""
        txt = memoria_cabezal(self._base(P=240.0))
        self.assertIn("Cabezal y grupo: SIN VEREDICTO", txt)
        alcance = txt[txt.index("NO CUBRE"):]
        for f in ("punzonamiento de la columna", "cortante en una dirección", "flexión",
                  "anclaje de la parrilla (C.15.6)", "capacidad del grupo como bloque (H.4.4.1)"):
            self.assertIn("· " + f, alcance)

    def test_dice_de_donde_salen_las_mayoradas(self):
        self.assertIn("1.6 × servicio", memoria_cabezal(self._base(P=240.0)))
        con = memoria_cabezal(self._base(P=240.0, ultimas=(320.0, 0.0, 12.5)))
        self.assertNotIn("1.6 × servicio", con)
        self.assertIn("Pu = 320.00", con)
        self.assertIn("Muy = 12.50", con)

    def test_la_flexion_que_no_cabe_se_dice(self):
        txt = memoria_cabezal(self._base(s=6.0, h_cabezal=0.5, c_columna=0.5))
        self.assertIn("la sección no alcanza", txt)

    def test_cabezal_de_una_fila_y_de_un_pilote(self):
        fila = memoria_cabezal(self._base(m=2, n=1, P=100.0, c_columna=0.4))
        self.assertIn("se sale del cabezal", fila)
        uno = memoria_cabezal(self._base(m=1, n=1, P=60.0, c_columna=0.4))
        self.assertIn("la columna queda encima del pilote", uno)
        self.assertIn("Cabezal y grupo: CUMPLE", uno)

    def test_marca_los_pilotes_traccionados(self):
        r = verificar_cabezal(P=20.0, Mx=0.0, My=200.0, m=2, n=1, s=2.0,
                              D=0.5, h_cabezal=0.9, fc=210.0,
                              Q_adm_pilote=150.0)
        txt = memoria_cabezal(r)
        self.assertEqual(txt.count("← tracción"), 1)
        # también si solo aparece con las mayoradas (0.9D + E)
        self.assertEqual(memoria_cabezal(self._base(ultimas=(60.0, 0.0, 200.0))).count("← tracción"), 2)

    def test_avisa_si_hay_traccion_sin_verificar(self):
        """El aviso que evita que la memoria se lea como completa cuando no
        lo está."""
        r = verificar_cabezal(P=20.0, Mx=0.0, My=200.0, m=2, n=1, s=2.0,
                              D=0.5, h_cabezal=0.9, fc=210.0,
                              Q_adm_pilote=150.0)
        txt = memoria_cabezal(r, traccion=None)
        self.assertIn("ATENCIÓN", txt)
        self.assertIn("arrancamiento", txt)

    def test_con_traccion_verificada_no_avisa(self):
        pos = malla_rectangular(2, 1, s=2.0)
        rep = reparto_cargas(P=20.0, Mx=0.0, My=200.0, posiciones=pos)
        tr = verificar_traccion(rep, 60.0, 0.5, 10.0, 2, 1, 2.0,
                                [{"espesor": 10.0, "gamma": 1.7, "su": 3.0}],
                                0.9)
        r = verificar_cabezal(P=20.0, Mx=0.0, My=200.0, m=2, n=1, s=2.0,
                              D=0.5, h_cabezal=0.9, fc=210.0,
                              Q_adm_pilote=150.0)
        txt = memoria_cabezal(r, traccion=tr)
        self.assertNotIn("ATENCIÓN", txt)
        self.assertIn("ARRANCAMIENTO", txt)
        self.assertIn("(perímetro·Σ(su·ΔL) + W_suelo + W_cabezal)/2.0", txt)      # faltaba el FS
        self.assertIn("modo crítico", txt)

    def test_con_capacidad_muestra_los_estratos(self):
        cap = capacidad_pilote([{"c": 1.3, "espesor": 2.0},
                                {"c": 3.125, "espesor": 1.0}],
                               D=0.5, su_punta=5.0)
        txt = memoria_cabezal(self._base(), capacidad=cap)
        self.assertIn("CAPACIDAD DE UN PILOTE", txt)
        self.assertIn("Qs fricción", txt)
        self.assertIn("Qp punta", txt)

    def test_avisa_si_la_capacidad_no_es_la_que_se_uso(self):
        """Imprimía 6.94 Tn en la sección 2 y revisaba contra 150 en la 4."""
        cap = capacidad_pilote([{"c": 1.3, "espesor": 2.0}, {"c": 3.125, "espesor": 1.0}],
                               D=0.5, su_punta=5.0)
        self.assertIn("NO es la que se usó", memoria_cabezal(self._base(), capacidad=cap))
        igual = self._base(Q_adm_pilote=cap["Q_adm"], P=8.0)
        self.assertNotIn("NO es la que se usó", memoria_cabezal(igual, capacidad=cap))


class TestRobustez(unittest.TestCase):
    """Una memoria de un diseño que NO cumple tiene que salir igual, diciendo
    que no cumple. Fallar al renderizar el caso malo sería lo peor."""

    def test_muro_que_no_cumple_se_renderiza(self):
        r = verificar(H=8.0, t_zapata=0.3, L_base=2.0, a_punta=0.2,
                      t_pantalla=0.3, gamma_relleno=2.1, phi_grados=18.0,
                      sigma_adm=8.0, mu_friccion=0.4)
        txt = memoria_muro(r, dict(H=8.0), dict(phi_grados=18.0))
        self.assertIn("NO CUMPLE", txt)
        self.assertGreater(len(txt), 500)

    def test_cabezal_que_no_cumple_se_renderiza(self):
        r = verificar_cabezal(P=2000.0, Mx=0.0, My=0.0, m=2, n=2, s=1.0,
                              D=0.5, h_cabezal=0.35, fc=210.0,
                              Q_adm_pilote=50.0)
        txt = memoria_cabezal(r)
        self.assertIn("NO CUMPLE", txt)

    def test_sin_proyecto_no_rompe(self):
        self.assertNotIn("Proyecto:", _muro())


if __name__ == "__main__":
    unittest.main(verbosity=2)
