"""
Pruebas de INTEGRIDAD de los datos NSR-10 (engine/nsr10_data.py).

Blindan las tablas oficiales contra ediciones erróneas — el bug de "18/22
ciudades mal" (Aa/Av equivocados, sub-dimensionamiento sísmico) ya ocurrió dos
veces. Estas pruebas fijan valores oficiales conocidos y validan rangos,
consistencia de claves y la coherencia entre el nombre de cada sistema (R₀=X) y
su valor.

Ejecutar:  python -m unittest discover -s tests
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import nsr10_data as D

# Conjunto válido de Aa/Av en NSR-10 (múltiplos de 0.05, Tabla A.2.3-2)
_VALIDOS = {round(0.05 * k, 2) for k in range(1, 11)}   # 0.05 … 0.50

# Valores OFICIALES (Tabla A.2.3-2) de capitales clave — regresión dura.
# Incluye los que ya estuvieron MAL alguna vez (Ibagué, Cúcuta).
_OFICIALES = {
    "Ibagué (Tolima)": (0.20, 0.20),
    "Cúcuta (N. Santander)": (0.35, 0.30),
    "Bogotá D.C.": (0.15, 0.20),
    "Medellín (Antioquia)": (0.15, 0.20),
    "Cali (Valle)": (0.25, 0.25),
    "Barranquilla (Atlántico)": (0.10, 0.10),
    "Quibdó (Chocó)": (0.35, 0.35),
}
_OTRA = "Otra (ingresar manual)"


class TestGrupoUso(unittest.TestCase):
    """Tabla A.2.5-1 y clasificación A.2.5.1 — auditoría 2026-07-11: los ejemplos
    estaban ROTADOS un grupo (hospitales en III, bomberos en IV) y el I de
    Grupo III decía 1.3. Oficial: I = 1.00 / 1.10 / 1.25 / 1.50; hospitales =
    Grupo IV (indispensables); bomberos/policía/colegios = Grupo III."""

    def test_coeficientes_oficiales(self):
        self.assertEqual(sorted(D.GRUPO_USO.values()), [1.00, 1.10, 1.25, 1.50])

    def test_i_por_grupo(self):
        por_grupo = {}
        for etiqueta, i_val in D.GRUPO_USO.items():
            m = re.match(r"Grupo (I{1,3}V?|IV)\b", etiqueta)
            self.assertIsNotNone(m, f"etiqueta sin grupo romano: {etiqueta}")
            por_grupo[m.group(1)] = i_val
        self.assertEqual(por_grupo,
                         {"I": 1.00, "II": 1.10, "III": 1.25, "IV": 1.50})

    def test_ejemplos_en_el_grupo_correcto(self):
        etiquetas = {re.match(r"Grupo (\w+)", k).group(1): k.lower()
                     for k in D.GRUPO_USO}
        self.assertIn("hospital", etiquetas["IV"])      # A.2.5.1.1 indispensables
        self.assertNotIn("hospital", etiquetas["III"])  # el bug: estaban acá
        self.assertIn("bomberos", etiquetas["III"])     # A.2.5.1.2 atención comunidad
        self.assertNotIn("bomberos", etiquetas["IV"])
        self.assertIn("colegios", etiquetas["III"])     # A.2.5.1.2 (d)


class TestCiudades(unittest.TestCase):
    def test_otra_presente_y_vacia(self):
        self.assertIn(_OTRA, D.CIUDADES)
        self.assertEqual(D.CIUDADES[_OTRA], (None, None))

    def test_32_capitales_mas_otra(self):
        reales = [k for k in D.CIUDADES if k != _OTRA]
        self.assertEqual(len(reales), 32)

    def test_aa_av_en_conjunto_valido(self):
        for ciudad, (aa, av) in D.CIUDADES.items():
            if ciudad == _OTRA:
                continue
            self.assertIn(round(aa, 2), _VALIDOS, f"Aa inválido en {ciudad}: {aa}")
            self.assertIn(round(av, 2), _VALIDOS, f"Av inválido en {ciudad}: {av}")

    def test_valores_oficiales_fijos(self):
        for ciudad, esperado in _OFICIALES.items():
            self.assertIn(ciudad, D.CIUDADES)
            self.assertEqual(D.CIUDADES[ciudad], esperado,
                             f"{ciudad}: A.2.3-2 oficial {esperado}")


class TestAeAd(unittest.TestCase):
    def test_mismas_claves_que_ciudades(self):
        self.assertEqual(set(D.AE_AD), set(D.CIUDADES))

    def test_otra_vacia(self):
        self.assertEqual(D.AE_AD[_OTRA], (None, None))

    def test_rangos_ae_ad(self):
        for ciudad, (ae, ad) in D.AE_AD.items():
            if ciudad == _OTRA:
                continue
            self.assertTrue(0.0 < ae <= 0.30, f"Ae fuera de rango en {ciudad}: {ae}")
            self.assertTrue(0.0 < ad <= 0.20, f"Ad fuera de rango en {ciudad}: {ad}")


class TestSistemas(unittest.TestCase):
    def test_otro_manual_none(self):
        otros = [k for k in D.SISTEMAS if D.SISTEMAS[k] is None]
        self.assertTrue(otros, "Debe existir una opción 'Otro' con R₀ manual (None)")

    def test_R0_del_nombre_coincide_con_valor(self):
        # El número embebido en 'R₀=X' DEBE ser igual al valor del diccionario.
        for nombre, r in D.SISTEMAS.items():
            m = re.search(r"R₀\s*=\s*([\d.]+)", nombre)
            if m:
                self.assertAlmostEqual(
                    float(m.group(1)), r, places=3,
                    msg=f"'{nombre}' dice R₀={m.group(1)} pero el valor es {r}")

    def test_R0_en_rango(self):
        for nombre, r in D.SISTEMAS.items():
            if r is None:
                continue
            self.assertTrue(1.0 <= r <= 8.0, f"R₀ fuera de rango en {nombre}: {r}")


class TestTablasFaFv(unittest.TestCase):
    SUELOS = {"A", "B", "C", "D", "E"}

    def test_claves_suelo(self):
        self.assertEqual(set(D.FA_TABLE), self.SUELOS)
        self.assertEqual(set(D.FV_TABLE), self.SUELOS)

    def test_referencias_anclas_oficiales(self):
        # Anclas OFICIALES de las Tablas A.2.4-3/4 (columnas <=0.1, 0.2, 0.3,
        # 0.4, >=0.5). Antes habia una grilla 0.05-0.40 con filas C/E CORRIDAS
        # (espectro -17%: inseguro) — corregido 2026-07-05.
        self.assertEqual(D.FA_AA, [0.10, 0.20, 0.30, 0.40, 0.50])
        self.assertEqual(D.FV_AV, [0.10, 0.20, 0.30, 0.40, 0.50])

    def test_longitud_filas(self):
        for s, row in {**D.FA_TABLE, **D.FV_TABLE}.items():
            self.assertEqual(len(row), 5, f"Fila {s} debe tener 5 valores")

    def test_valores_oficiales_de_la_norma(self):
        # Valores 1:1 de las Tablas A.2.4-3 (Fa) y A.2.4-4 (Fv)
        self.assertEqual(D.FA_TABLE["C"], [1.2, 1.2, 1.1, 1.0, 1.0])
        self.assertEqual(D.FA_TABLE["D"], [1.6, 1.4, 1.2, 1.1, 1.0])
        self.assertEqual(D.FA_TABLE["E"], [2.5, 1.7, 1.2, 0.9, 0.9])
        self.assertEqual(D.FV_TABLE["C"], [1.7, 1.6, 1.5, 1.4, 1.3])
        self.assertEqual(D.FV_TABLE["D"], [2.4, 2.0, 1.8, 1.6, 1.5])
        self.assertEqual(D.FV_TABLE["E"], [3.5, 3.2, 2.8, 2.4, 2.4])

    def test_roca_y_referencia(self):
        # Suelo A (roca dura) de-amplifica (0.8); suelo B es referencia (1.0)
        self.assertTrue(all(v == 0.8 for v in D.FA_TABLE["A"]))
        self.assertTrue(all(v == 1.0 for v in D.FA_TABLE["B"]))
        self.assertTrue(all(v == 0.8 for v in D.FV_TABLE["A"]))
        self.assertTrue(all(v == 1.0 for v in D.FV_TABLE["B"]))

    def test_amplificacion_no_creciente(self):
        # La amplificación NO crece al aumentar Aa/Av (a mayor sismo, menos Fa/Fv)
        for tabla in (D.FA_TABLE, D.FV_TABLE):
            for s, row in tabla.items():
                for i in range(len(row) - 1):
                    self.assertGreaterEqual(
                        row[i] + 1e-9, row[i + 1],
                        f"Suelo {s}: Fa/Fv debe ser no creciente ({row})")

    def test_rangos_fa_fv(self):
        for s, row in D.FA_TABLE.items():
            for v in row:
                self.assertTrue(0.8 <= v <= 2.5, f"Fa fuera de rango suelo {s}: {v}")
        for s, row in D.FV_TABLE.items():
            for v in row:
                self.assertTrue(0.8 <= v <= 3.5, f"Fv fuera de rango suelo {s}: {v}")


class TestUsoPermitido(unittest.TestCase):
    """Dónde se puede usar cada sistema y hasta qué altura (A.3.1.3 y A.3.2.3).

    Copiado aparte de las Tablas A.3-1, A.3-2 y A.3-3: amenaza alta, intermedia y
    baja. «no» = no se permite, «si» = sin límite, «50 m», «2 p» = pisos, «I» =
    solo grupo de uso I."""

    TABLAS = {
        "Muro de concreto — DES (R₀=5)":                      ("50 m", "si", "si"),
        "Muro de concreto — DMO (R₀=4)":                      ("no", "50 m", "si"),
        "Muro de concreto — DMI (R₀=2.5)":                    ("no", "no", "50 m"),
        "Mampostería reforzada celdas llenas — DES (R₀=3.5)": ("50 m", "si", "si"),
        "Mampostería reforzada — DMO (R₀=2.5)":               ("30 m", "50 m", "si"),
        "Mampostería confinada (R₀=2)":                       ("2 p I", "12 m I", "18 m I"),
        "Mampostería no reforzada (R₀=1)":                    ("no", "no", "2 p I"),
        "Dual pórtico-muro concreto — DES (R₀=7)":            ("72 m", "si", "si"),
        "Dual pórtico-muro concreto — DMO (R₀=5)":            ("no", "72 m", "si"),
        "Pórtico de concreto — DES (R₀=7)":                   ("si", "si", "si"),
        "Pórtico de concreto — DMO (R₀=5)":                   ("no", "si", "si"),
        "Pórtico de concreto — DMI (R₀=2.5)":                 ("no", "no", "si"),
        "Pórtico de acero — DES (R₀=7)":                      ("si", "si", "si"),
        "Pórtico de acero — DMO (R₀=5)":                      ("no", "si", "si"),
    }

    def valida(self, sistema, A, **kw):
        return D.validar_disipacion(sistema, A, A, **kw)["valida"]

    def test_las_tablas_completas(self):
        self.assertEqual(set(self.TABLAS), {s for s, r in D.SISTEMAS.items() if r})
        for sistema, usos in self.TABLAS.items():
            for A, uso in zip((0.25, 0.15, 0.05), usos):
                donde = f"{sistema} con A = {A}"
                edificio = {"altura": 200.0, "niveles": 60, "I": 1.5}
                if uso in ("no", "si"):
                    self.assertIs(self.valida(sistema, A, **edificio), uso == "si", msg=donde)
                    continue
                tope, unidad, *grupo = uso.split()
                llave, sobra = ("altura", 0.1) if unidad == "m" else ("niveles", 1)
                edificio = {"altura": 1.0, "niveles": 1, "I": 1.0 if grupo else 1.5}
                self.assertIs(self.valida(sistema, A, **{**edificio, llave: float(tope)}), True, msg=donde)
                self.assertIs(self.valida(sistema, A, **{**edificio, llave: float(tope) + sobra}), False, msg=donde)
                if grupo:
                    self.assertIs(self.valida(sistema, A, **{**edificio, "I": 1.1}), False, msg=donde)

    def test_mamposteria_reforzada_dmo_se_permite_en_amenaza_alta(self):
        """Se rechazaba por ser DMO; la Tabla A.3-1 la deja hasta 30 m."""
        v = D.validar_disipacion("Mampostería reforzada — DMO (R₀=2.5)", 0.25, 0.25)
        self.assertTrue(v["valida"])
        self.assertEqual(v["limite"], "30 m")
        self.assertIn("30 m", v["mensaje"])
        self.assertIn("aunque sea DMO", v["mensaje"])
        self.assertNotIn("mínimo DES", v["mensaje"])        # se contradecía

    def test_sin_la_altura_dice_el_limite(self):
        v = D.validar_disipacion("Muro de concreto — DES (R₀=5)", 0.25, 0.25)
        self.assertTrue(v["valida"])
        self.assertIn("50 m", v["mensaje"])
        self.assertIn("A.3.2.3", v["mensaje"])
        self.assertIsNone(D.validar_disipacion("Pórtico de concreto — DES (R₀=7)", 0.25, 0.25)["limite"])

    def test_la_confinada_pide_los_datos(self):
        v = D.validar_disipacion("Mampostería confinada (R₀=2)", 0.25, 0.25)
        self.assertIsNone(v["valida"])
        self.assertEqual(v["limite"], "2 pisos, solo grupo de uso I")
        for falta in ({"niveles": 2}, {"I": 1.0}, {"I": 1.0, "altura": 5.0}):
            self.assertIsNone(self.valida("Mampostería confinada (R₀=2)", 0.25, **falta), msg=falta)
        self.assertIs(self.valida("Mampostería confinada (R₀=2)", 0.25, I=1.25), False)
        bien = D.validar_disipacion("Mampostería confinada (R₀=2)", 0.15, 0.15, altura=9.0, I=1.0)
        self.assertIn("la Tabla A.3-1 permite este sistema.", bien["mensaje"])
        self.assertNotIn("None", bien["mensaje"])
        self.assertIs(self.valida("Mampostería confinada (R₀=2)", 0.25, niveles=3), False)

    def test_la_no_reforzada_solo_con_aa_hasta_0_05(self):
        """Nota 3 de la Tabla A.3-1."""
        casa = {"niveles": 2, "altura": 5.0, "I": 1.0}
        self.assertIs(self.valida("Mampostería no reforzada (R₀=1)", 0.05, **casa), True)
        v = D.validar_disipacion("Mampostería no reforzada (R₀=1)", 0.10, 0.05, **casa)
        self.assertIs(v["valida"], False)
        self.assertIn("0.05", v["mensaje"])
        self.assertIs(D.validar_disipacion("Mampostería no reforzada (R₀=1)", 0.05, 0.10, **casa)["valida"], True)
        # con Av = 0.15 la zona ya es intermedia, y ahí no se permite
        self.assertIs(D.validar_disipacion("Mampostería no reforzada (R₀=1)", 0.05, 0.15, **casa)["valida"], False)

    def test_el_redondeo_no_tumba_el_limite(self):
        self.assertIs(self.valida("Muro de concreto — DES (R₀=5)", 0.25, altura=50.0 + 1e-9), True)

    def test_cita_el_numeral_y_la_tabla(self):
        no = D.validar_disipacion("Muro de concreto — DMO (R₀=4)", 0.25, 0.25)["mensaje"]
        self.assertIn("A.3.1.3", no)
        self.assertIn("Tabla A.3-1", no)
        self.assertIn("DES", no)                    # lo que sí se puede
        alto = D.validar_disipacion("Dual pórtico-muro concreto — DES (R₀=7)", 0.25, 0.25, altura=80.0)["mensaje"]
        for parte in ("VIOLA", "A.3.2.3", "Tabla A.3-2", "72 m", "80.0 m"):
            self.assertIn(parte, alto)

    def test_el_detallado_es_el_del_material(self):
        for sistema, donde in (("Pórtico de concreto — DES (R₀=7)", "C.21"),
                               ("Mampostería reforzada celdas llenas — DES (R₀=3.5)", "Título D"),
                               ("Pórtico de acero — DES (R₀=7)", "F.3")):
            mensaje = D.validar_disipacion(sistema, 0.15, 0.15)["mensaje"]
            self.assertIn("OBLIGA", mensaje)
            self.assertIn(donde, mensaje)

    def test_un_nombre_que_no_esta_en_las_tablas_va_por_su_nivel(self):
        self.assertIs(self.valida("Muro de concreto — DMO", 0.25), False)       # sin el (R₀=4)
        self.assertIs(self.valida("Pórtico losa-columna — DMI", 0.15), False)
        self.assertIs(self.valida("Pórtico losa-columna — DMO", 0.15), True)
        self.assertIsNone(self.valida("Otro (ingresar manual)", 0.15))
        self.assertIsNone(self.valida(None, 0.15))


class TestIrregularidades(unittest.TestCase):
    # Tablas A.3-7 (altura) y A.3-6 (planta), copiadas aparte.
    ALTURA = {"1aA": 0.9, "1bA": 0.8, "2A": 0.9, "3A": 0.9, "4A": 0.8, "5aA": 0.9, "5bA": 0.8}
    PLANTA = {"1aP": 0.9, "1bP": 0.8, "2P": 0.9, "3P": 0.9, "4P": 0.8, "5P": 0.9}

    def test_estan_todos_los_tipos_con_su_phi(self):
        """Faltaban 1bA, 5aA, 5bA y 4P: tres de los cinco que bajan R un 20 %.
        El 5bA y el 5aA son de los pocos que la norma no deja saltarse nunca
        (A.3.3.6)."""
        for lista, oficial in ((D.IRREG_ALTURA, self.ALTURA), (D.IRREG_PLANTA, self.PLANTA)):
            hay = {D.TIPO_IRREGULARIDAD[e[0].split(" — ")[0]]: e[1] for e in lista}
            self.assertEqual(hay, oficial)
            self.assertEqual(len(lista), len(oficial))

    def test_cada_nombre_va_con_su_tipo(self):
        nombres = {
            "1aA": "Piso blando", "1bA": "Piso blando extremo", "2A": "Masa irregular",
            "3A": "Irregularidad geométrica vertical",
            "4A": "Discontinuidad en el sistema resistente", "5aA": "Piso débil por resistencia",
            "5bA": "Piso débil extremo por resistencia", "1aP": "Torsión", "1bP": "Torsión extrema",
            "2P": "Esquinas entrantes", "3P": "Discontinuidad de diafragma",
            "4P": "Desplazamiento del plano de acción", "5P": "Sistemas no paralelos"}
        for etiqueta, *_ in D.IRREG_ALTURA + D.IRREG_PLANTA:
            codigo, nombre = etiqueta.split(" — ")
            self.assertEqual(nombres[D.TIPO_IRREGULARIDAD[codigo]], nombre)

    def test_cada_una_dice_que_es_y_como_se_verifica(self):
        for nombre, phi, ayuda, pasos in D.IRREG_ALTURA + D.IRREG_PLANTA:
            self.assertIn("¿Qué es?", ayuda, msg=nombre)
            self.assertIn("¿Cómo verifico?", ayuda, msg=nombre)
            self.assertTrue(pasos is None or all(isinstance(p, str) for p in pasos), msg=nombre)

    def test_los_limites_de_la_norma_estan_en_la_ayuda(self):
        ayuda = {e[0].split(" — ")[0]: e[2] for e in D.IRREG_ALTURA + D.IRREG_PLANTA}
        for codigo, textos in {"A1": ("70%", "80%"), "A1b": ("60%", "70%"), "A2": ("1.50", "cubierta"),
                               "A3": ("130%", "altillo"), "A4": ("cubierta",),
                               "A5a": ("80%", "65%"), "A5b": ("65%",), "P1": ("1.2", "Ax = 1.0"),
                               "P2": ("1.40", "Ax = 1.0"), "P3": ("15%", "a ambos lados"),
                               "P4": ("50%", "rigidez"), "P6": ("plano", "un solo piso")}.items():
            for t in textos:
                self.assertIn(t.lower(), ayuda[codigo].lower(), msg=codigo)

    def test_no_inventa_prohibiciones(self):
        """La ayuda decía que la torsión extrema está prohibida con DMO en
        amenaza alta. El Título A no lo dice en ninguna parte."""
        for nombre, _, ayuda, _ in D.IRREG_ALTURA + D.IRREG_PLANTA:
            self.assertNotIn("prohíbe", ayuda, msg=nombre)


class TestRDeDiseno(unittest.TestCase):
    """R = φa·φp·φr·R₀ (A.3.3.3, ecuación A.3.3-1)."""

    def test_regular_y_redundante_no_cambia(self):
        r = D.r_diseno(7.0)
        self.assertEqual((r["R"], r["phi_a"], r["phi_p"], r["phi_r"]), (7.0, 1.0, 1.0, 1.0))

    def test_entre_varias_manda_la_menor_de_cada_grupo(self):
        # 7.0 × 0.8 (4A, no 0.8·0.9) × 0.9 (1aP y 2P) × 0.75 = 3.78
        varias = ["A4 — Discontinuidad en el sistema resistente", "A2 — Masa irregular",
                  "P3 — Esquinas entrantes", "P1 — Torsión"]
        for lista in (varias, varias[::-1]):
            r = D.r_diseno(7.0, lista, phi_r=0.75)
            self.assertEqual((r["phi_a"], r["phi_p"], r["phi_r"]), (0.8, 0.9, 0.75))
            self.assertAlmostEqual(r["R"], 3.78, places=12)

    def test_sirve_la_etiqueta_el_codigo_o_el_tipo_de_la_norma(self):
        for lista in (D.IRREG_ALTURA, D.IRREG_PLANTA):
            for nombre, phi, _, _ in lista:
                codigo = nombre.split(" — ")[0]
                for forma in (nombre, codigo, D.TIPO_IRREGULARIDAD[codigo]):
                    self.assertAlmostEqual(D.r_diseno(5.0, [forma])["R"], 5.0 * phi, places=12, msg=forma)

    def test_acero_soldado_en_obra(self):
        # Nota 3 de la Tabla A.3-3: R₀ por 0.90
        self.assertAlmostEqual(D.r_diseno(7.0, ["1bP"], soldado_en_obra=True)["R"], 7.0 * 0.9 * 0.8, places=12)

    def test_lo_que_no_existe_se_rechaza(self):
        for args, kw, palabra in (((7.0, ["A9"]), {}, "A9"), ((7.0, ["1cP"]), {}, "1cP"),
                                  ((None,), {}, "R₀"), ((0.0,), {}, "R₀"),
                                  ((7.0,), {"phi_r": 0.9}, "0.75"), ((7.0, "P1"), {}, "lista")):
            with self.assertRaises(ValueError, msg=str(args)) as e:
                D.r_diseno(*args, **kw)
            self.assertIn(palabra, str(e.exception))


class TestZonaDisipacion(unittest.TestCase):
    def test_fronteras_zona(self):
        self.assertEqual(D.zona_amenaza(0.05, 0.05), "baja")
        self.assertEqual(D.zona_amenaza(0.10, 0.10), "baja")       # frontera
        self.assertEqual(D.zona_amenaza(0.10, 0.15), "intermedia")  # el MAYOR manda
        self.assertEqual(D.zona_amenaza(0.20, 0.20), "intermedia")  # frontera
        self.assertEqual(D.zona_amenaza(0.25, 0.25), "alta")
        self.assertEqual(D.zona_amenaza(0.35, 0.30), "alta")

    def test_dmo_en_alta_viola(self):
        v = D.validar_disipacion("Pórtico de concreto — DMO (R₀=5)", 0.25, 0.25)
        self.assertFalse(v["valida"])
        self.assertIn("VIOLA", v["mensaje"])

    def test_des_en_intermedia_valido_con_aviso(self):
        v = D.validar_disipacion("Pórtico de concreto — DES (R₀=7)", 0.20, 0.20)
        self.assertTrue(v["valida"])
        self.assertEqual(v["disipacion"], "DES")     # regresión: el regex DEBE
        self.assertIn("OBLIGA", v["mensaje"])        # leer DES del nombre real

    def test_minimo_justo(self):
        v = D.validar_disipacion("Pórtico de concreto — DMO (R₀=5)", 0.20, 0.20)
        self.assertTrue(v["valida"])

    def test_sistema_sin_etiqueta(self):
        v = D.validar_disipacion("Mampostería confinada (R₀=2)", 0.20, 0.20)
        self.assertIsNone(v["valida"])               # verificar manualmente

    def test_sin_aa_ni_av_no_inventa_la_zona(self):
        """Con la ciudad «Otra» Aa y Av son None, y salía «zona baja, DMI ✓»."""
        for Aa, Av in ((None, None), (0.0, 0.0), (0.25, None), (None, 0.05), (0.2, 0.0)):
            with self.assertRaises(ValueError, msg=(Aa, Av)):
                D.zona_amenaza(Aa, Av)
            with self.assertRaises(ValueError, msg=(Aa, Av)):
                D.validar_disipacion("Pórtico de concreto — DMI (R₀=2.5)", Aa, Av)

    def test_nivel_y_es_des(self):
        self.assertEqual(D.nivel_disipacion("Pórtico de concreto — DES (R₀=7)"), "DES")
        self.assertEqual(D.nivel_disipacion("Pórtico de concreto — DMO (R₀=5)"), "DMO")
        self.assertIsNone(D.nivel_disipacion("Mampostería confinada (R₀=2)"))
        # es_des: solo DES (los chequeos C.21.6/C.21.7 SOLO aplican ahí)
        self.assertTrue(D.es_des({"sismo": {"sistema": "Pórtico de concreto — DES (R₀=7)", "R": 7}}))
        self.assertFalse(D.es_des({"sismo": {"sistema": "Pórtico de concreto — DMO (R₀=5)", "R": 5}}))
        self.assertFalse(D.es_des({"sismo": {"R": 5}}))      # 'Otro' R bajo → no DES
        self.assertTrue(D.es_des({"sismo": {"R": 7}}))       # 'Otro' R alto → DES

    def test_sin_caracteres_de_control_en_fuente(self):
        # Regresión: un \\x08 (backspace) invisible en el regex lo rompía en
        # silencio (parecía correcto al leerlo). Ningún control char en el módulo.
        src = (Path(__file__).resolve().parent.parent /
               "engine" / "nsr10_data.py").read_text(encoding="utf-8")
        malos = [c for c in src if ord(c) < 32 and c not in "\n\r\t"]
        self.assertEqual(malos, [])


class TestCoherenciaFHE(unittest.TestCase):
    def test_interpolacion_exacta_en_tabulados(self):
        # En un Aa tabulado, _interpolar devuelve el valor de la tabla sin error.
        from engine.fhe import _interpolar
        for suelo in ("C", "D", "E"):
            self.assertAlmostEqual(
                _interpolar(D.FA_TABLE, D.FA_AA, suelo, 0.20),
                D.FA_TABLE[suelo][1], places=6)   # 0.20 es el índice 1 (anclas)


if __name__ == "__main__":
    unittest.main(verbosity=2)
