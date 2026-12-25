"""
Datos tabulados NSR-10 para la calculadora FHE.
Tablas A.2.4-3 (Fa) y A.2.4-4 (Fv), ciudades, sistemas estructurales.
"""

# ── Ciudades capitales: {nombre: (Aa, Av)} ───────────────────────────────────
# Fuente: NSR-10 Tabla A.2.3-2 "Valor de Aa y de Av para las ciudades
# capitales de departamento" (verificado contra el PDF oficial AIS/SCG,
# Decreto 2010-01-13). Para municipios NO capitales usar Apéndice A-4.
CIUDADES = {
    "Arauca (Arauca)":              (0.15, 0.15),  # Intermedia
    "Armenia (Quindío)":            (0.25, 0.25),  # Alta
    "Barranquilla (Atlántico)":     (0.10, 0.10),  # Baja
    "Bogotá D.C.":                  (0.15, 0.20),  # Intermedia
    "Bucaramanga (Santander)":      (0.25, 0.25),  # Alta
    "Cali (Valle)":                 (0.25, 0.25),  # Alta
    "Cartagena (Bolívar)":          (0.10, 0.10),  # Baja
    "Cúcuta (N. Santander)":        (0.35, 0.30),  # Alta
    "Florencia (Caquetá)":          (0.20, 0.15),  # Intermedia
    "Ibagué (Tolima)":              (0.20, 0.20),  # Intermedia
    "Leticia (Amazonas)":           (0.05, 0.05),  # Baja
    "Manizales (Caldas)":           (0.25, 0.25),  # Alta
    "Medellín (Antioquia)":         (0.15, 0.20),  # Intermedia
    "Mitú (Vaupés)":                (0.05, 0.05),  # Baja
    "Mocoa (Putumayo)":             (0.30, 0.25),  # Alta
    "Montería (Córdoba)":           (0.10, 0.15),  # Intermedia
    "Neiva (Huila)":                (0.25, 0.25),  # Alta
    "Pasto (Nariño)":               (0.25, 0.25),  # Alta
    "Pereira (Risaralda)":          (0.25, 0.25),  # Alta
    "Popayán (Cauca)":              (0.25, 0.20),  # Alta
    "Puerto Carreño (Vichada)":     (0.05, 0.05),  # Baja
    "Puerto Inírida (Guainía)":     (0.05, 0.05),  # Baja
    "Quibdó (Chocó)":               (0.35, 0.35),  # Alta
    "Riohacha (La Guajira)":        (0.10, 0.15),  # Intermedia
    "San Andrés (Isla)":            (0.10, 0.10),  # Baja
    "Santa Marta (Magdalena)":      (0.15, 0.10),  # Intermedia
    "San José del Guaviare (Guav.)":(0.05, 0.05),  # Baja
    "Sincelejo (Sucre)":            (0.10, 0.15),  # Intermedia
    "Tunja (Boyacá)":               (0.20, 0.20),  # Intermedia
    "Valledupar (Cesar)":           (0.10, 0.10),  # Baja
    "Villavicencio (Meta)":         (0.35, 0.30),  # Alta
    "Yopal (Casanare)":             (0.30, 0.20),  # Alta
    "Otra (ingresar manual)":       (None, None),
}

# ── Ae y Ad por ciudad: {nombre: (Ae, Ad)} ───────────────────────────────────
# Ae = aceleración para edificaciones EXISTENTES / seguridad limitada
#      (NSR-10 Cap. A.10, Tabla A.10.3-2).
# Ad = aceleración del UMBRAL DE DAÑO (NSR-10 Cap. A.12, Tabla A.12.2-2),
#      usada en la verificación de daño de edificaciones Grupo III y IV.
# Ninguna afecta el espectro de DISEÑO (que sale de Aa, Av, Fa, Fv, I).
# Mismas claves que CIUDADES. Verificado contra el PDF oficial AIS/SCG.
AE_AD = {
    "Arauca (Arauca)":              (0.10, 0.04),
    "Armenia (Quindío)":            (0.15, 0.10),
    "Barranquilla (Atlántico)":     (0.05, 0.03),
    "Bogotá D.C.":                  (0.13, 0.06),
    "Bucaramanga (Santander)":      (0.15, 0.09),
    "Cali (Valle)":                 (0.15, 0.09),
    "Cartagena (Bolívar)":          (0.05, 0.03),
    "Cúcuta (N. Santander)":        (0.25, 0.10),
    "Florencia (Caquetá)":          (0.10, 0.05),
    "Ibagué (Tolima)":              (0.15, 0.06),
    "Leticia (Amazonas)":           (0.04, 0.02),
    "Manizales (Caldas)":           (0.20, 0.10),
    "Medellín (Antioquia)":         (0.13, 0.07),
    "Mitú (Vaupés)":                (0.04, 0.02),
    "Mocoa (Putumayo)":             (0.20, 0.10),
    "Montería (Córdoba)":           (0.07, 0.04),
    "Neiva (Huila)":                (0.20, 0.08),
    "Pasto (Nariño)":               (0.15, 0.08),
    "Pereira (Risaralda)":          (0.20, 0.10),
    "Popayán (Cauca)":              (0.15, 0.08),
    "Puerto Carreño (Vichada)":     (0.04, 0.02),
    "Puerto Inírida (Guainía)":     (0.04, 0.02),
    "Quibdó (Chocó)":               (0.25, 0.13),
    "Riohacha (La Guajira)":        (0.07, 0.04),
    "San Andrés (Isla)":            (0.05, 0.03),
    "Santa Marta (Magdalena)":      (0.10, 0.04),
    "San José del Guaviare (Guav.)":(0.04, 0.02),
    "Sincelejo (Sucre)":            (0.07, 0.04),
    "Tunja (Boyacá)":               (0.15, 0.07),
    "Valledupar (Cesar)":           (0.05, 0.03),
    "Villavicencio (Meta)":         (0.20, 0.07),
    "Yopal (Casanare)":             (0.15, 0.06),
    "Otra (ingresar manual)":       (None, None),
}

# ── Tabla Fa — NSR-10 Tabla A.2.4-3 (ANCLAS OFICIALES) ──────────────────────
# Columnas oficiales: Aa ≤ 0.1, 0.2, 0.3, 0.4, ≥ 0.5 — interpolación lineal
# entre ellas (la permite la norma); _interpolar acota en los extremos.
# ⚠ Corregida 2026-07-05 (auditoría): la versión anterior usaba una grilla
# 0.05–0.40 con las filas C y E CORRIDAS una columna (espectro subestimado
# hasta −17%: INSEGURO en suelos blandos) y la fila D de Fa con valores que no
# son de la norma (1.48 en Aa=0.2 vs 1.40 oficial — conservador).
FA_AA    = [0.10, 0.20, 0.30, 0.40, 0.50]
FA_TABLE = {
    "A": [0.8, 0.8, 0.8, 0.8, 0.8],
    "B": [1.0, 1.0, 1.0, 1.0, 1.0],
    "C": [1.2, 1.2, 1.1, 1.0, 1.0],
    "D": [1.6, 1.4, 1.2, 1.1, 1.0],
    "E": [2.5, 1.7, 1.2, 0.9, 0.9],
}

# ── Tabla Fv — NSR-10 Tabla A.2.4-4 (ANCLAS OFICIALES) ──────────────────────
# Columnas oficiales: Av ≤ 0.1, 0.2, 0.3, 0.4, ≥ 0.5.
FV_AV    = [0.10, 0.20, 0.30, 0.40, 0.50]
FV_TABLE = {
    "A": [0.8, 0.8, 0.8, 0.8, 0.8],
    "B": [1.0, 1.0, 1.0, 1.0, 1.0],
    "C": [1.7, 1.6, 1.5, 1.4, 1.3],
    "D": [2.4, 2.0, 1.8, 1.6, 1.5],
    "E": [3.5, 3.2, 2.8, 2.4, 2.4],
}

PERFIL_SUELO = {
    "A — Roca dura (Vs > 1500 m/s)": "A",
    "B — Roca (760 < Vs ≤ 1500 m/s)": "B",
    "C — Suelo muy denso (360 < Vs ≤ 760 m/s)": "C",
    "D — Suelo rígido (180 < Vs ≤ 360 m/s)": "D",
    "E — Suelo blando (Vs < 180 m/s)": "E",
    "F — Requiere evaluación específica": "F",
}

# ── Grupo de uso → I (NSR-10 A.2.5.1 + Tabla A.2.5-1) ────────────────────────
# ⚠ Auditoría 2026-07-11: los ejemplos estaban ROTADOS un grupo (hospitales en
# III, bomberos en IV, colegios en II) y el I de Grupo III decía 1.3 (oficial:
# 1.25) → subdimensionaba edificaciones esenciales. Clasificación oficial:
# IV = indispensables (A.2.5.1.1: hospitales con cirugía/urgencias, líneas
# vitales); III = atención a la comunidad (A.2.5.1.2: bomberos, policía,
# colegios, guarderías); II = ocupación especial (A.2.5.1.3: >200 personas en
# un salón, graderías, almacenes >500 m²). Test 1:1 en
# tests/test_datos_nsr10.py::TestGrupoUso. Los proyectos guardan la etiqueta
# como texto y el I numérico aparte → el cambio no los rompe; el I viejo queda
# obsoleto y se corrige al re-guardar el paso Sismo.
GRUPO_USO = {
    "Grupo I — Ocupación normal (vivienda, comercio, industria)":            1.00,
    "Grupo II — Ocupación especial (>200 personas en un salón, graderías)":  1.10,
    "Grupo III — Atención a la comunidad (colegios, bomberos, policía)":     1.25,
    "Grupo IV — Indispensables (hospitales, líneas vitales)":                1.50,
}

# ── Sistemas estructurales → R₀ (coeficiente BÁSICO de disipación) ───────────
# Fuente: NSR-10 Tabla A.3-1 (muros de carga), A.3-2 (combinado), A.3-3 (pórtico).
# Verificado contra el PDF oficial AIS/SCG. El nivel de disipación (DMI/DMO/DES)
# define el R₀ del MISMO sistema. El R efectivo = R₀·φa·φp·φr lo da `r_diseno`.
SISTEMAS = {
    # Pórtico resistente a momentos de concreto (Tabla A.3-3)
    "Pórtico de concreto — DES (R₀=7)":                   7.0,
    "Pórtico de concreto — DMO (R₀=5)":                   5.0,
    "Pórtico de concreto — DMI (R₀=2.5)":                 2.5,
    # Muros de carga de concreto (Tabla A.3-1)
    "Muro de concreto — DES (R₀=5)":                      5.0,
    "Muro de concreto — DMO (R₀=4)":                      4.0,
    "Muro de concreto — DMI (R₀=2.5)":                    2.5,
    # Muros y pórticos de concreto (Tabla A.3-2, sistema combinado). El dual de la
    # Tabla A.3-4 tiene 8.0 (DES) y 6.0 (DMO), pero hay que demostrar su Nota 1: el
    # pórtico solo resiste el 25 % del cortante en la base y los muros no menos del
    # 75 %. criterio: sin esa cuenta van los del combinado, que son menores.
    "Dual pórtico-muro concreto — DES (R₀=7)":            7.0,
    "Dual pórtico-muro concreto — DMO (R₀=5)":            5.0,
    # Mampostería estructural (Tabla A.3-1)
    "Mampostería reforzada celdas llenas — DES (R₀=3.5)": 3.5,
    "Mampostería reforzada — DMO (R₀=2.5)":               2.5,
    "Mampostería confinada (R₀=2)":                       2.0,
    "Mampostería no reforzada (R₀=1)":                    1.0,
    # Pórtico resistente a momentos de acero (Tabla A.3-3)
    "Pórtico de acero — DES (R₀=7)":                      7.0,
    "Pórtico de acero — DMO (R₀=5)":                      5.0,
    "Otro (ingresar manual)":                             None,
}

# ── Dónde se permite cada sistema y hasta qué altura (A.3.1.3 y A.3.2.3) ─────
# Leído en la imagen de las Tablas A.3-1, A.3-2 y A.3-3 (págs. A-52, A-53 y A-55);
# los decretos 092 y 945 cambian otras filas. (tabla, alta, intermedia, baja), y en
# cada zona: None = no se permite; si no, lo que limita: `m` metros desde la base,
# `pisos`, y `grupo_i` si solo vale para el grupo de uso I.
_LIBRE: dict = {}
USO_PERMITIDO = {
    "Pórtico de concreto — DES": ("A.3-3", _LIBRE, _LIBRE, _LIBRE),
    "Pórtico de concreto — DMO": ("A.3-3", None, _LIBRE, _LIBRE),
    "Pórtico de concreto — DMI": ("A.3-3", None, None, _LIBRE),
    "Muro de concreto — DES": ("A.3-1", {"m": 50}, _LIBRE, _LIBRE),
    "Muro de concreto — DMO": ("A.3-1", None, {"m": 50}, _LIBRE),
    "Muro de concreto — DMI": ("A.3-1", None, None, {"m": 50}),
    "Dual pórtico-muro concreto — DES": ("A.3-2", {"m": 72}, _LIBRE, _LIBRE),
    "Dual pórtico-muro concreto — DMO": ("A.3-2", None, {"m": 72}, _LIBRE),
    "Mampostería reforzada celdas llenas — DES": ("A.3-1", {"m": 50}, _LIBRE, _LIBRE),
    "Mampostería reforzada — DMO": ("A.3-1", {"m": 30}, {"m": 50}, _LIBRE),
    "Mampostería confinada": ("A.3-1", {"pisos": 2, "grupo_i": True},
                              {"m": 12, "grupo_i": True}, {"m": 18, "grupo_i": True}),
    "Mampostería no reforzada": ("A.3-1", None, None, {"pisos": 2, "grupo_i": True}),
    "Pórtico de acero — DES": ("A.3-3", _LIBRE, _LIBRE, _LIBRE),
    "Pórtico de acero — DMO": ("A.3-3", None, _LIBRE, _LIBRE),
}

# ── Irregularidades — A.3.3.4 (Tabla A.3-6, planta) y A.3.3.5 (A.3-7, altura) ─
# Cada entrada: (nombre, factor_phi, ayuda_texto, pasos_etabs_o_None)
# ayuda_texto usa \n\n para separar secciones: ¿Qué es? / ¿Cómo verifico? / Casos típicos
# Con la deriva de cada piso menor de 1.3 veces la del piso de arriba no hacen falta
# 1aA, 1bA, 2A ni 3A (A.3.3.5.1). En amenaza baja, grupos I y II, basta mirar 1aP,
# 1bP, 5aA y 5bA (A.3.3.6); en intermedia, grupo I, además 3P, 4P y 4A (A.3.3.7).
IRREG_ALTURA = [
    ("A1 — Piso blando",
     0.90,
     "¿Qué es? Un piso es mucho más flexible que el de arriba — como un primer piso "
     "con columnas muy delgadas y los demás con muros.\n\n"
     "¿Cómo verifico? Necesitas ETABS: compara la rigidez lateral de cada piso. "
     "Si Ki < 70% de Ki+1 (piso de arriba) → aplica. "
     "También si Ki < 80% del promedio de los 3 pisos superiores. "
     "Si baja del 60% o del 70% de ese promedio, es A1b.\n\n"
     "Casos típicos: primer piso abierto para estacionamiento (pilotis), "
     "piso con ventanas muy grandes sin muros.",
     [
         "Corre el análisis: Run → Run Analysis (F5)",
         "Ve a: Display → Show Tables",
         "En el árbol: Analysis Results → Story Results → Story Stiffness",
         "La tabla muestra la rigidez Ki de cada piso en X y en Y",
         "Calcula: Ki / Ki+1 — si el resultado < 0.70 → aplica A1",
         "Verifica también: Ki / promedio(Ki+1, Ki+2, Ki+3) < 0.80 → también aplica",
     ]),

    ("A1b — Piso blando extremo",
     0.80,
     "¿Qué es? Lo mismo que A1, pero más grave.\n\n"
     "¿Cómo verifico? Igual que A1, con otros límites: si Ki < 60% de Ki+1, o "
     "Ki < 70% del promedio de los 3 pisos superiores → aplica A1b y no A1.\n\n"
     "Casos típicos: primer piso sin muros y los pisos de arriba llenos de ellos.",
     [
         "Mismo procedimiento que A1 (Display → Show Tables → Story Stiffness)",
         "Calcula: Ki / Ki+1 — si el resultado < 0.60 → aplica A1b",
         "Verifica también: Ki / promedio(Ki+1, Ki+2, Ki+3) < 0.70 → también aplica",
     ]),

    ("A2 — Masa irregular",
     0.90,
     "¿Qué es? Un piso pesa más del 150% que el piso adyacente de arriba o abajo.\n\n"
     "¿Cómo verifico? Con los Wi que ya ingresaste en esta calculadora: "
     "compara cada piso con el inmediatamente superior e inferior. "
     "Si Wi > 1.50 × Wi±1 → aplica. También puedes sacar los Wi de ETABS. "
     "No cuenta una cubierta más liviana que el piso de abajo.\n\n"
     "Casos típicos: piso con tanque de agua, mezzanine muy cargado, "
     "piso de maquinaria pesada.",
     [
         "Corre el análisis: Run → Run Analysis (F5)",
         "Ve a: Display → Show Tables",
         "En el árbol: Analysis Results → Story Results → Story Masses",
         "La columna 'Mass X' (o Mass Y) muestra la masa de cada piso en toneladas",
         "Multiplica por 9.81 para obtener Wi en kN",
         "Calcula: Wi / Wi+1 — si el resultado > 1.50 → aplica A2",
     ]),

    ("A3 — Irregularidad geométrica vertical",
     0.90,
     "¿Qué es? Un piso vuela o se retira más del 30% respecto al piso adyacente.\n\n"
     "¿Cómo verifico? Solo con los planos de planta: mide la dimensión en planta "
     "del sistema resistente en cada piso. Si un piso tiene dimensión > 130% "
     "del piso inmediatamente encima o abajo → aplica. "
     "No cuenta un altillo de un solo piso.\n\n"
     "Casos típicos: edificio escalonado, pisos que vuelan hacia afuera, "
     "torre sobre podio.",
     None),  # Solo planos, no requiere ETABS

    ("A4 — Discontinuidad en el sistema resistente",
     0.80,
     "¿Qué es? Una columna o muro que termina en el aire (apoyado en una viga) "
     "en lugar de llegar hasta la cimentación.\n\n"
     "¿Cómo verifico? Solo con los planos estructurales: ¿hay columnas que no bajan "
     "hasta la cimentación? ¿Muros que terminan a mitad de altura? → aplica. "
     "No cuenta si solo sostienen la cubierta, sin tanques ni equipos.\n\n"
     "Casos típicos: columnas que arrancan desde una viga de transferencia, "
     "muros que desaparecen en planta baja.",
     None),  # Solo planos, no requiere ETABS

    ("A5a — Piso débil por resistencia",
     0.90,
     "¿Qué es? La resistencia de un piso está entre el 65% y el 80% de la del "
     "piso inmediatamente superior. Es resistencia, no rigidez (eso es A1).\n\n"
     "¿Cómo verifico? Con el diseño ya hecho: suma la resistencia a cortante de "
     "columnas y muros de cada piso, en X y en Y. Si la del piso es menor del 80% "
     "de la del piso de arriba, y al menos el 65% → aplica.\n\n"
     "Casos típicos: primer piso con menos refuerzo o menor f'c, muros que "
     "arrancan en el segundo nivel.",
     None),  # Sale del diseño, no de una tabla de ETABS

    ("A5b — Piso débil extremo por resistencia",
     0.80,
     "¿Qué es? Lo mismo que A5a, pero más grave: la resistencia del piso es menor "
     "del 65% de la del piso inmediatamente superior.\n\n"
     "¿Cómo verifico? Igual que A5a. Si da menos del 65% → aplica A5b y no A5a.\n\n"
     "Casos típicos: sistemas estructurales distintos en la altura; la norma los "
     "clasifica como 5aA o 5bA (A.3.2.4.1).",
     None),  # Sale del diseño, no de una tabla de ETABS
]

IRREG_PLANTA = [
    ("P1 — Torsión",
     0.90,
     "¿Qué es? El edificio tiende a girar cuando vibra porque el centro de masa "
     "y el centro de rigidez no coinciden.\n\n"
     "¿Cómo verifico? Necesitas ETABS: compara la deriva máxima en un extremo del piso "
     "con la deriva promedio del mismo piso. "
     "Si δ_max > 1.2 × δ_prom → aplica P1. Las derivas van con la torsión "
     "accidental del 5% sin amplificar (Ax = 1.0).\n\n"
     "Casos típicos: edificio con muros solo en un lado, planta asimétrica, "
     "escalera o ascensor en esquina.",
     [
         "Corre el análisis: Run → Run Analysis (F5)",
         "Ve a: Display → Show Tables",
         "En el árbol: Analysis Results → Story Results → Story Drifts",
         "Filtra por caso sísmico (SismoX o SismoY)",
         "Busca los valores 'Max Drift' y 'Avg Drift' de cada piso",
         "Calcula: Max Drift / Avg Drift — si > 1.20 → aplica P1",
         "Repite para ambas direcciones (X e Y)",
     ]),

    ("P2 — Torsión extrema",
     0.80,
     "¿Qué es? Igual que P1 pero más grave — el edificio gira excesivamente.\n\n"
     "¿Cómo verifico? En ETABS: Max Drift / Avg Drift > 1.40 → aplica P2, con la "
     "torsión accidental del 5% sin amplificar (Ax = 1.0). Al diseñar, esa torsión "
     "sí se multiplica por Ax (A.3.6.7.1).\n\n"
     "Si tienes P2, debes redistribuir la rigidez — agregar muros o cambiar "
     "la posición de los elementos resistentes.",
     [
         "Mismo procedimiento que P1 (Display → Show Tables → Story Drifts)",
         "Si Max Drift / Avg Drift > 1.40 → aplica P2 (no solo P1)",
         "Verifica también en ETABS: Design → Seismic Checks → Torsional Irregularity",
         "ETABS puede reportar automáticamente si hay P1 o P2 en el reporte de diseño",
     ]),

    ("P3 — Esquinas entrantes",
     0.90,
     "¿Qué es? La planta tiene forma de L, T, U, C o similar con esquinas "
     "entrantes grandes.\n\n"
     "¿Cómo verifico? Solo con el plano de planta: mide las proyecciones a ambos "
     "lados de la entrante. Si pasan del 15% de la dimensión total de la planta en "
     "su dirección → aplica.\n\n"
     "Ejemplo: edificio de 20 m con entrante de 4 m → 4/20 = 20% > 15% → aplica. "
     "Edificio rectangular simple → NO aplica.",
     None),  # Solo planos

    ("P4 — Discontinuidad de diafragma",
     0.90,
     "¿Qué es? La losa de piso tiene huecos o aberturas muy grandes que impiden "
     "que actúe como un diafragma rígido.\n\n"
     "¿Cómo verifico? Solo con el plano de planta: suma el área de todos los vacíos "
     "(patios, atrios, vanos). Si supera el 50% del área bruta del piso → aplica. "
     "También si la rigidez del diafragma cambia más del 50% entre dos niveles "
     "seguidos.\n\n"
     "Casos típicos: edificio con patio central grande, rampas vehiculares, "
     "atrios en centros comerciales.",
     None),  # Solo planos

    ("P5 — Sistemas no paralelos",
     0.90,
     "¿Qué es? Las columnas, vigas o muros están en ángulo — no son paralelos "
     "a los ejes X o Y del edificio.\n\n"
     "¿Cómo verifico? Solo con el plano estructural: ¿hay elementos inclinados "
     "en planta? Si los ejes no son ortogonales → aplica.\n\n"
     "Casos típicos: edificio en esquina con fachada en ángulo, plantas con "
     "ejes rotados. Edificio rectangular ortogonal → NO aplica.",
     None),  # Solo planos

    ("P6 — Desplazamiento del plano de acción",
     0.80,
     "¿Qué es? Un grupo de columnas o muros se traslada a un plano PARALELO "
     "distinto al pasar de un piso a otro, y la fuerza tiene que cruzar el "
     "diafragma para seguir bajando. En A4 el corrimiento es dentro del mismo "
     "plano; acá es a otro.\n\n"
     "¿Cómo verifico? Solo con los planos: superpone la planta de dos pisos "
     "seguidos. ¿Un eje de muros o pórticos aparece corrido perpendicularmente a "
     "sí mismo? → aplica. No cuentan los altillos o mansardas de un solo piso.\n\n"
     "Casos típicos: torre sobre un podio con los muros del núcleo corridos, "
     "fachada que retrocede sobre una viga de transferencia.",
     None),  # Solo planos
]

# Código de la suite → tipo de las Tablas A.3-6 y A.3-7. Los códigos no se renombran:
# los proyectos guardan la etiqueta como texto.
TIPO_IRREGULARIDAD = {
    "A1": "1aA", "A1b": "1bA", "A2": "2A", "A3": "3A", "A4": "4A", "A5a": "5aA", "A5b": "5bA",
    "P1": "1aP", "P2": "1bP", "P3": "2P", "P4": "3P", "P5": "5P", "P6": "4P",
}


def r_diseno(R0: float, irregularidades=(), phi_r: float = 1.0,
             soldado_en_obra: bool = False) -> dict:
    """R = φa·φp·φr·R₀ (A.3.3.3, ecuación A.3.3-1).

    `irregularidades` es una lista con la etiqueta («P1 — Torsión»), el código
    («P1») o el tipo de la norma («1aP»). Con varias del mismo grupo manda la de
    menor φ, no se multiplican. `phi_r` es la ausencia de redundancia: 1.0, o 0.75
    si no se cumple A.3.3.8. `soldado_en_obra` multiplica R₀ por 0.90, para
    pórticos de acero (Nota 3 de la Tabla A.3-3).

    Devuelve {R, phi_a, phi_p, phi_r}."""
    if not R0 or not R0 > 0:
        raise ValueError("R₀ tiene que ser mayor que cero (Tablas A.3-1 a A.3-4).")
    if phi_r not in (0.75, 1.0):
        raise ValueError("φr es 1.0 o 0.75 (A.3.3.8).")
    if isinstance(irregularidades, str):
        raise ValueError("`irregularidades` es una lista, aunque sea de una sola.")
    phi = {}
    for grupo, tabla in (("a", IRREG_ALTURA), ("p", IRREG_PLANTA)):
        for nombre, valor, *_ in tabla:
            codigo = nombre.split(" — ")[0]
            for forma in (nombre, codigo, TIPO_IRREGULARIDAD[codigo]):
                phi[forma] = (grupo, valor)
    menor = {"a": 1.0, "p": 1.0}
    for x in irregularidades:
        if x not in phi:
            raise ValueError(f"No conozco la irregularidad «{x}». Los tipos son "
                             + ", ".join(TIPO_IRREGULARIDAD.values()) + ".")
        grupo, valor = phi[x]
        menor[grupo] = min(menor[grupo], valor)
    R = R0 * (0.90 if soldado_en_obra else 1.0) * menor["a"] * menor["p"] * phi_r
    return {"R": R, "phi_a": menor["a"], "phi_p": menor["p"], "phi_r": phi_r}

# ── Período aproximado — A.4.2.2, ecuación A.4.2-3: Ta = Ct · hn^α ───────────
COEF_PERIODO = {
    "Pórtico de concreto":  (0.047, 0.9),
    "Pórtico de acero":     (0.072, 0.8),
    "Pórtico arriostrado de acero (diagonales excéntricas)": (0.073, 0.75),
    # Tabla A.4.2-1: los sistemas basados en MUROS (concreto o mampostería)
    # usan Ct=0.049, α=0.75. (Antes duplicaba la fila de pórtico 0.047/0.9 →
    # Ta inflado ~44% → Cs en la rama descendente → V del FHE hasta 35-45%
    # MENOR de lo que exige A.4.2: inseguro. Auditoría 2026-07-05.)
    "Muros de concreto":    (0.049, 0.75),
    "Mampostería":          (0.049, 0.75),
}


def fila_periodo(sistema: str | None) -> tuple[float, float] | None:
    """(Ct, α) de la Tabla A.4.2-1 según el NOMBRE del sistema estructural de
    la suite ('Muro de concreto — DES', 'Pórtico de concreto — DMO', dual...), o
    None si el nombre no dice cuál es ('Otro').

    Los muros se miran primero: en un dual con pórtico de acero la rigidez la
    ponen los muros, y leer antes «pórtico de acero» alargaba el período un 74 %
    en un edificio de 30 m.

    criterio: las diagonales concéntricas no tienen fila propia; van con «todos
    los otros sistemas» (0.049/0.75), que es la de menor período."""
    s = (sistema or "").lower().replace("ó", "o").replace("é", "e")
    if any(p in s for p in ("muro", "mamposter", "dual", "combinado")):
        return COEF_PERIODO["Muros de concreto"]
    acero = "acero" in s
    if "diagonal" in s or "arriostrad" in s:
        return COEF_PERIODO["Pórtico arriostrado de acero (diagonales excéntricas)"
                            if acero and "excentric" in s else "Muros de concreto"]
    if "portico" in s:
        return COEF_PERIODO["Pórtico de acero" if acero else "Pórtico de concreto"]
    return None


def coef_periodo(sistema: str) -> tuple[float, float]:
    """Lo mismo que `fila_periodo`, suponiendo pórtico de concreto cuando el
    nombre no dice nada."""
    return fila_periodo(sistema) or COEF_PERIODO["Pórtico de concreto"]


def cu_periodo(Av: float, Fv: float) -> float:
    """Cu de la ecuación A.4.2-2: `1.75 − 1.2·Av·Fv`, «pero Cu no debe ser menor
    de 1.2». El período calculado no puede pasar de Cu·Ta (A.4.2.1, con el texto
    del Decreto 092 de 2011)."""
    return max(1.75 - 1.2 * Av * Fv, 1.2)


# ── Zona de amenaza sísmica y disipación mínima (A.2.3 + A.3.1.3) ────────────
# La zona la define el MAYOR de Aa/Av (Tabla A.2.3-1); la zona dicta la
# capacidad de disipación de energía MÍNIMA del sistema (Tablas A.3-1 a A.3-4).
# Siempre se puede usar una capacidad MAYOR que la mínima, nunca menor. La
# mampostería reforzada DMO es la excepción: se permite en amenaza alta.

DISIPACION_MINIMA = {"baja": "DMI", "intermedia": "DMO", "alta": "DES"}
_RANGO_DISIPACION = {"DMI": 1, "DMO": 2, "DES": 3}


def nivel_disipacion(sistema: str | None) -> str | None:
    """DES/DMO/DMI leído del nombre del sistema, o None si no lo trae ('Otro')."""
    import re
    m = re.search(r"(DES|DMO|DMI)", sistema or "")
    return m.group(1) if m else None


def es_des(proyecto: dict) -> bool:
    """¿El proyecto usa disipación ESPECIAL (DES)? Los chequeos C.21.6.2 (columna
    fuerte-viga débil) y C.21.7 (cortante de nudo) SOLO se exigen en pórticos DES;
    en DMO/DMI no aplican. Lee el sistema; si es 'Otro' (sin nivel), cae a R₀≥6.5."""
    sis = proyecto.get("sismo", {}) or {}
    niv = nivel_disipacion(sis.get("sistema"))
    if niv:
        return niv == "DES"
    return float(sis.get("R", 0) or 0) >= 6.5


def zona_amenaza(Aa: float, Av: float) -> str:
    """'baja' (≤0.10) · 'intermedia' (≤0.20) · 'alta' (>0.20), por el mayor."""
    if not (Aa and Av and Aa > 0 and Av > 0):
        raise ValueError("Sin Aa y Av no hay zona de amenaza (Tabla A.2.3-2 y "
                         "Apéndice A-4).")
    peor = max(float(Aa), float(Av))
    if peor <= 0.10:
        return "baja"
    if peor <= 0.20:
        return "intermedia"
    return "alta"


def _detallado(sistema: str) -> str:
    """Dónde está el detallado sísmico del material."""
    s = sistema.lower()
    return "Título D" if "mamposter" in s else "F.3" if "acero" in s else "C.21"


def validar_disipacion(sistema: str, Aa: float, Av: float, altura: float | None = None,
                       niveles: int | None = None, I: float | None = None) -> dict:
    """
    ¿Se permite el sistema en esa zona de amenaza, y con esa altura? (A.3.1.3 y
    A.3.2.3, con las Tablas A.3-1 a A.3-3.) Devuelve:
      {zona, minima, disipacion (DMI/DMO/DES o None si el nombre no la trae),
       limite (texto con el máximo de la tabla, o None), valida (True/False/None),
       mensaje}

    `altura` (m desde la base), `niveles` e `I` sirven para revisar el límite; sin
    ellos solo se menciona. `valida` es None cuando falta un dato para decidir. Un
    sistema que no está en las tablas de la suite se mira solo por su nivel.
    """
    zona = zona_amenaza(Aa, Av)
    minima = DISIPACION_MINIMA[zona]
    disip = nivel_disipacion(sistema)

    def dice(valida, mensaje, limite=None):
        return {"zona": zona, "minima": minima, "disipacion": disip, "limite": limite,
                "valida": valida, "mensaje": mensaje}

    fila = USO_PERMITIDO.get((sistema or "").split(" (R₀")[0].strip())
    if fila is None and disip is None:
        return dice(None, f"Zona {zona} → mínimo {minima}. No pude leer la capacidad de "
                          "tu sistema; verifícala manualmente (Tablas A.3-1 a A.3-4).")
    if fila is None:
        tabla = "Tablas A.3-1 a A.3-4"
        uso = {} if _RANGO_DISIPACION[disip] >= _RANGO_DISIPACION[minima] else None
    else:
        tabla = f"Tabla {fila[0]}"
        uso = dict(zip(("alta", "intermedia", "baja"), fila[1:]))[zona]
    if uso is None:
        return dice(False, f"VIOLA NSR-10 A.3.1.3 ({tabla}): en zona de amenaza {zona} no "
                           f"se permite; el mínimo es {minima}. Cambia el sistema estructural.")
    if "no reforzada" in sistema and Aa > 0.05:
        return dice(False, f"VIOLA NSR-10 A.3.1.3 ({tabla}, Nota 3): la mampostería no "
                           f"reforzada solo se permite con Aa ≤ 0.05, y acá es {Aa:.2f}.")

    m, pisos, grupo_i = uso.get("m"), uso.get("pisos"), uso.get("grupo_i")
    limite = ", ".join([f"{m} m"] * bool(m) + [f"{pisos} pisos"] * bool(pisos)
                       + ["solo grupo de uso I"] * bool(grupo_i)) or None
    pasa = ([f"tiene {altura:.1f} m"] if m and altura is not None and altura > m + 1e-6 else []) \
        + ([f"tiene {niveles} pisos"] if pisos and niveles is not None and niveles > pisos else []) \
        + ([f"es de otro grupo (I = {I:.2f})"] if grupo_i and I is not None and I > 1.0 else [])
    if pasa:
        return dice(False, f"VIOLA NSR-10 A.3.2.3 ({tabla}): en zona de amenaza {zona} este "
                           f"sistema llega hasta {limite}, y el edificio {' y '.join(pasa)}.", limite)
    hasta = f" Llega hasta {limite} (A.3.2.3, {tabla})." if limite else ""
    if grupo_i and (I is None or (altura if m else niveles) is None):
        return dice(None, f"Zona {zona}: se permite con límites.{hasta} Faltan datos del "
                          "edificio para revisarlos.", limite)
    sobra = _RANGO_DISIPACION[disip] - _RANGO_DISIPACION[minima] if disip else -1
    if sobra > 0:
        return dice(True, f"Zona {zona} (mínimo {minima}): {disip} es válido, pero te OBLIGA "
                          f"al detallado {disip} del {_detallado(sistema)}. Si no vas a "
                          f"construirlo, elige un sistema de menos capacidad.{hasta}", limite)
    if sobra < 0:
        return dice(True, f"Zona {zona}: la {tabla} permite este sistema"
                          + (f", aunque sea {disip}." if disip else ".") + hasta, limite)
    return dice(True, f"Zona {zona} → mínimo {minima} ✓ (tu sistema: {disip}).{hasta}", limite)
