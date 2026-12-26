"""
Despiece global — convierte las áreas de acero requeridas (del diseño ETABS)
en configuraciones de barras comerciales, verifica cuantías NSR-10 y estima
el peso total de acero.

Barras (denominación colombiana, diámetros en octavos de pulgada):
  Ø3/8"(#3)=0.71 cm² · Ø1/2"(#4)=1.29 · Ø5/8"(#5)=1.99 · Ø3/4"(#6)=2.84
  Ø7/8"(#7)=3.87 · Ø1"(#8)=5.10

Cuantías NSR-10:
  Columnas (C.10.9.1): 1% ≤ ρ ≤ 4% del área bruta
  Vigas (C.10.5):      As_min = max(0.25·√f'c/fy, 1.4/fy)·b·d  (≈0.0033·b·d con
                       f'c=21, fy=414)
        (C.21.5.2.1 y C.21.3.4.3): ρ ≤ 2.5 % arriba y abajo
        (C.10.3.5): εt ≥ 0.004, contando el acero de las dos caras
        (C.21.5.2.2 y C.21.3.4.4): abajo, al menos la mitad de lo de arriba en DES
                       y un tercio en DMO

Cada viga y cada columna se arma por separado. El nudo donde se juntan (columna fuerte y viga
débil, cortante del nudo, barras que pasan) se revisa con esas mismas filas en `nudos`.

Módulo PURO.
"""
from __future__ import annotations

import math
import re
from engine import secciones as SEC
from engine.cortante_viga import (PHI_V, ancho_minimo, es_nivel_des, luz_libre_minima,
                                  momento_probable, raiz_fc_mpa, s_max_av_min, s_max_cortante,
                                  s_max_zona_confinada, vs_maximo)
from engine.flexion import KGCM2_POR_MPA, RHO_MAX_VIGA, chequeo_cuantia, revisar_materiales

# (nombre, área cm²) — orden preferido para proponer
BARRAS = [
    ("Ø1/2\"", 1.29),
    ("Ø5/8\"", 1.99),
    ("Ø3/4\"", 2.84),
    ("Ø7/8\"", 3.87),
    ("Ø1\"",   5.10),
]
DENSIDAD_ACERO = 7850.0   # kg/m³

# Diámetros nominales (mm) por nº de barra US — ÚNICA fuente (la comparte bim.refuerzo para
# pesar IGUAL). El peso de fábrica del acero se calcula por la SECCIÓN GEOMÉTRICA del Ø
# (π/4·Ø²·ρ = el kg/m de catálogo, verificado contra tabla ASTM A615 en las 9 barras dentro
# de 0.7%), NO por el área NOMINAL redondeada, que es solo para As/resistencia. El desfase de
# pesar por área nominal depende de cuánto redondeó esa barra: #4 (1.29 cm²) sobre-reporta
# 1.8%, la #6 SUB-reporta 0.4% y el resto queda por debajo de 0.7%. Por eso no se corrige con
# un factor: se pesa por el diámetro.
NUM_DIAM_MM = {2: 6.4, 3: 9.5, 4: 12.7, 5: 15.9, 6: 19.05, 7: 22.2,
               8: 25.4, 9: 28.65, 10: 32.26, 11: 35.81}


def kg_m_barra(num: int) -> float:
    """Peso lineal REAL (kg/m) de UNA barra #num por su sección geométrica (peso de fábrica)."""
    d = NUM_DIAM_MM.get(int(num), 19.05) / 1000.0
    return math.pi / 4.0 * d * d * DENSIDAD_ACERO


def _n_barras(txt: str) -> int:
    """Nº de barras al inicio del texto ('4Ø1/2\" (#4)' -> 4)."""
    m = re.match(r"\s*(\d+)", txt or "")
    return int(m.group(1)) if m else 0

# Estribos: área de UNA rama (cm²), diámetro (cm) y peso (kg/m). El estándar es Ø3/8" (#3); el
# de Ø1/2" (#4) va en las columnas donde ese no alcanza
ESTRIBOS = {3: (0.71, 0.95, 0.557), 4: (1.29, 1.27, 0.994)}
ESTRIBO_AREA, ESTRIBO_DE, ESTRIBO_KG_M = ESTRIBOS[3]
NOMBRE_ESTRIBO = {3: 'Ø3/8" (#3)', 4: 'Ø1/2" (#4)'}

# Diámetro de barra longitudinal (cm) por denominación
DB_CM = {'Ø1/2"': 1.27, 'Ø5/8"': 1.59, 'Ø3/4"': 1.91, 'Ø7/8"': 2.22, 'Ø1"': 2.54}

# Número de barra (octavos de pulgada): Ø1/2"=#4 · Ø5/8"=#5 · Ø3/4"=#6 ...
NUM_BARRA = {'Ø3/8"': 3, 'Ø1/2"': 4, 'Ø5/8"': 5, 'Ø3/4"': 6, 'Ø7/8"': 7, 'Ø1"': 8}


def _floor_cm(v_cm: float, paso: float = 2.5, minimo: float = 5.0) -> float:
    """Redondea HACIA ABAJO a múltiplos de 2.5 cm (espaciamientos prácticos)."""
    return max(minimo, math.floor(v_cm / paso) * paso)


def _vs_MPa(Av_m2m: float, bw_cm: float, fyt: float) -> float:
    """vs = Vs/(bw·d), en MPa, con el Vs que toman los estribos que dan `Av_m2m`:
    (Av/s)·fyt/bw."""
    return Av_m2m * fyt / (bw_cm / 100)


def _s_max_cortante_cm(Av_m2m: float, bw_cm: float, h_cm: float,
                       fc: float, fyt: float) -> float:
    """`s_max_cortante` en cm para la sección bw×h, con d = h − 6 cm."""
    return s_max_cortante((h_cm - 6.0) * 10.0, _vs_MPa(Av_m2m, bw_cm, fyt), fc) / 10.0


def _av_por_capacidad(Av_m2m: float, caras: list[tuple[float, float]], b_cm: float,
                      d_cm: float, luz_m: float, fc: float, fy: float,
                      Vg_kN: float | None = None) -> tuple[float, float]:
    """Av (m²/m), en 2h y en el resto, que pide una viga DES con las barras que se PONEN: el
    cortante de diseño sale de sus momentos probables (C.21.5.4.1). `caras` = [(As pedido, As
    puesto), …] en cm², la de arriba y la de abajo.

    `Vg_kN` = el cortante de la gravedad que va con el sismo. En 2h el concreto cuenta solo si
    pasa del de los momentos (C.21.5.4.2); en el resto, siempre. Sin él, al Av que llega, que
    sale de los momentos del acero pedido, se le suma lo que crecen con el de más; no baja del
    de los momentos solos, y si pudo mandar la gravedad y ya no, se toma ese caso: uno solo para
    toda la viga."""
    b, d = b_cm / 100, d_cm / 100
    pedido, puesto = (sum(momento_probable(cara[k], b, d, fc, fy) for cara in caras) / luz_m
                      for k in (0, 1))                            # kN
    Vc = 0.17 * raiz_fc_mpa(fc) * b * d * 1000                    # kN
    por_kN = 1 / (min(fy, 420.0) * 1000 * d)                      # m²/m de estribo por kN
    Vs = Av_m2m / por_kN
    if Vg_kN is not None and not math.isnan(Vg_kN):           # NaN: un hueco en la tabla
        Vn = (puesto + abs(Vg_kN)) / PHI_V
        en_2h = Vn - (Vc if abs(Vg_kN) > puesto else 0.0)
        return max(Vs, en_2h) * por_kN, max(Vs, Vn - Vc) * por_kN
    piden = [Vs + max(puesto - pedido, 0.0) / PHI_V, min(puesto / PHI_V, 2 * puesto / PHI_V - Vc)]
    Vg = PHI_V * (Vs + Vc) - pedido               # la gravedad, si el análisis contó el concreto
    if pedido < Vg <= puesto:                     # con las barras puestas ya no manda ella
        piden.append((puesto + Vg) / PHI_V)
    return max(piden) * por_kN, max(piden) * por_kN


def _largo_m(fila: dict, defecto: float) -> float:
    """El `L` de una fila, en metros. Sin él, `defecto`."""
    L = float(fila.get("L", defecto))
    if not L > 0:
        raise ValueError(f"{fila.get('seccion', '')}: el largo va en metros y mayor que 0, no {L:g}")
    return L


def _caben_por_capa(b_cm: float, db_cm: float = 0.0) -> int:
    """Barras que caben en una capa de una viga de ancho b. C.7.6.1: separación libre
    ≥ db y ≥ 2.5 cm. Hasta la #6 se usa el paso de la #6, que a las más delgadas les
    deja holgura; de ahí para arriba, el de la barra: en una V25, 4 #6 pero 3 #8.
    Medio milímetro de tolerancia: esas 4 #6 piden 15.14 cm y hay 15.10."""
    b_util = max(b_cm - 2 * 4.0 - 2 * ESTRIBO_DE, 4.0)      # ancho − 2·recubr − 2·Ø estribo
    db = max(db_cm, DB_CM['Ø3/4"'])
    libre = max(db, 2.5)
    return max(2, int((b_util + libre + 0.05) / (db + libre)))


def ramas_viga(b_cm: float, n_cara: int = 0) -> tuple[int, int]:
    """Ramas del estribo de viga, (en 2h desde cada apoyo, en el resto).

    En toda la viga, una rama cada ≤ 30 cm de ancho útil: ninguna barra queda a
    más de 150 mm libres de una apoyada. En 2h van estribos de confinamiento, y ahí
    C.21.5.3.3 (DES) y C.21.3.4.7 (DMO) piden todo el apoyo lateral de C.7.10.5.3
    (Decreto 092 de 2011), también el de la barra alterna: entre dos ramas cabe una
    sola barra sin apoyo, así que r ramas alcanzan para 2r − 1 barras por cara.
    Supone una barra en cada rama y las demás, de a una entre rama y rama.
    `n_cara` = barras de la cara que más tiene; si no entran en una capa cuentan las
    de afuera, que son las que manda apoyar C.21.5.3.3. Sin ese dato la barra
    alterna no se revisa.
    """
    util = max(b_cm - 2 * 4.0 - 2 * ESTRIBO_DE, 4.0)
    resto = max(2, int(math.ceil(util / 30.0)) + 1)
    capa = min(int(n_cara), _caben_por_capa(b_cm))
    return max(resto, capa // 2 + 1), resto


def estribos_viga(Av_m2m: float, b_cm: float, h_cm: float,
                  db_long_cm: float, L_m: float, *, nivel: str = "DES",
                  fc: float = 21.0, fyt: float = 420.0, n_cara: int = 0,
                  traslapo_m: float = 0.0, Av_resto_m2m: float | None = None) -> dict:
    """
    Estribos de viga según el `nivel` de disipación ("DES" o "DMO"):
      Zona confinada 2h desde la cara: `cortante_viga.s_max_zona_confinada`
      (C.21.5.3.2 en DES, C.21.3.4.6 en DMO), primer estribo a 5 cm. Si la viga
      mide menos de 4h, las dos zonas se juntan a media luz y no hay resto.
      Resto: s ≤ d/2 (C.11.4.5.1), o d/4 si el cortante es alto (C.11.4.5.3), y
      lo que pida el cortante.
      En las dos, el estribo mínimo de C.11.4.6.3: acá no llega el Vu, así que se
      exige siempre.
      Traslapos: en DES van fuera de 2h y con estribos cada d/4 o 10 cm (C.21.5.2.3).
      `traslapo_m` = lo que miden entre todos los de la viga; solo cuenta para el peso.
      Ramas: las de `ramas_viga`. `n_cara` = barras de la cara que más tiene; sin ese
      dato la barra alterna no se revisa. Devuelve `n_ramas`, las de todos los
      estribos, y `n_ramas_conf`, las de 2h.
    `db_long_cm` = la barra longitudinal MÁS PEQUEÑA. Sin `nivel` rige DES, el
    más estricto. `fc` y `fyt` en MPa; el fyt cuenta hasta 420 (C.11.4.2).
    Av_m2m = área de cortante requerida por metro (de ETABS, 2 ramas); `Av_resto_m2m`, la de
    afuera de 2h si es otra.
    `cumple_cortante` es False si el Ø3/8" a 5 cm no alcanza o si Vs pasa de
    0.66·√f'c·bw·d (C.11.4.7.9): ahí la que no alcanza es la sección.
    `cumple_confinamiento` es False si en 2h harían falta a menos de 5 cm: pasa con
    menos de 26 cm de alto, por el d/4.
    """
    d = h_cm - 6.0
    fyt = min(fyt, 420.0)
    # Los ganchos que solo pide la barra alterna van en 2h y no se cuentan para el
    # cortante: el Av que llega es uno para toda la viga, y en el resto no están.
    n_ramas_conf, n_ramas = ramas_viga(b_cm, n_cara)
    s_conf = s_max_zona_confinada(d * 10.0, db_long_cm * 10.0,
                                  ESTRIBO_DE * 10.0, nivel) / 10.0

    def por_cortante(Av):
        """(separación que da ese Av, la máxima) en cm; más ramas dan más Av."""
        return ((n_ramas * ESTRIBO_AREA) / (Av * 1e4) * 100 if Av * 1e4 > 0.01 else 999.0,
                min(_s_max_cortante_cm(Av, b_cm, h_cm, fc, fyt),
                    s_max_av_min(n_ramas * ESTRIBO_AREA * 100.0, b_cm * 10.0, fc, fyt) / 10.0))

    s_cort, s_max_v = por_cortante(Av_m2m)
    en_resto = por_cortante(Av_m2m if Av_resto_m2m is None else Av_resto_m2m)
    s_zona  = _floor_cm(min(s_conf, s_cort, s_max_v))
    s_resto = _floor_cm(min(*en_resto, 30.0))
    s_tras = min(s_resto, _floor_cm(min(d / 4, 10.0))) if es_nivel_des(nivel) else s_resto
    # El redondeo de `_floor_cm` es conservador (baja el espaciamiento) SALVO en su
    # piso de 5 cm: si el cortante pide menos de eso, el estribo Ø3/8" a 5 cm NO
    # alcanza y el dato salía sin avisar. Se reporta en vez de callarse: la salida
    # es la sección o el diámetro de estribo, y eso lo decide quien llama.
    # Si Vs pasa del tope de C.11.4.7.9 no hay estribo que valga: es la sección.
    cumple_cortante = (s_zona <= min(s_cort, s_max_v) + 1e-9 and s_resto <= min(en_resto) + 1e-9
                       and _vs_MPa(Av_m2m, b_cm, fyt) <= vs_maximo(fc) + 1e-9)
    Lconf = min(2 * h_cm / 100, L_m / 2)                     # m por extremo, sin montarse
    n_2h = 2 * Lconf / (s_zona / 100) + 2                    # estribos en las dos zonas
    n_est = (n_2h + (L_m - 2 * Lconf) / (s_resto / 100)
             + min(traslapo_m, L_m - 2 * Lconf) * (100 / s_tras - 100 / s_resto))
    long_estribo = 2 * ((b_cm - 8) + (h_cm - 8)) / 100 + 0.15           # estribo rectang. (2 ramas)
    long_rama = (h_cm - 8) / 100 + 0.15                                 # gancho/rama suplementaria
    long_set = long_estribo + (n_ramas - 2) * long_rama                 # estribo + ganchos suplem.
    de_mas_2h = n_2h * (n_ramas_conf - n_ramas) * long_rama             # los de la barra alterna
    if n_ramas_conf > n_ramas:
        rama_txt = f" + {n_ramas_conf - 2} gancho(s) suplem. en 2h ({n_ramas_conf} ramas)"
        if n_ramas > 2:
            rama_txt += f" y {n_ramas - 2} en el resto ({n_ramas} ramas)"
    else:
        rama_txt = "" if n_ramas <= 2 else f" + {n_ramas - 2} gancho(s) suplem. ({n_ramas} ramas)"
    if s_tras < s_resto:
        rama_txt = f", @{s_tras:g} en los traslapos" + rama_txt
    return {
        "texto": f'Ø3/8" (#3): 1@5, @{s_zona:g} en 2h={2*h_cm:g} cm, resto @{s_resto:g} cm{rama_txt}',
        "s_conf_cm": s_zona, "s_resto_cm": s_resto, "s_traslapo_cm": s_tras,
        "cumple_confinamiento": s_zona <= s_conf + 1e-9,
        "n_ramas": n_ramas, "n_ramas_conf": n_ramas_conf,
        "s_req_cortante_cm": round(s_cort, 2),
        "cumple_cortante": cumple_cortante,
        "kg": round((n_est * long_set + de_mas_2h) * ESTRIBO_KG_M, 1),
    }


def _caben_por_cara(lado_cm: float, db_cm: float, con_traslapo: bool = False,
                    estribo: int = 3) -> int:
    """Barras que caben en una cara de columna, contando las dos de esquina. C.7.6.3:
    separación libre ≥ 1.5·db y ≥ 4 cm; `con_traslapo`, con la otra barra al lado (C.7.6.4)."""
    util = lado_cm - 2 * 4.0 - 2 * ESTRIBOS[estribo][1] - db_cm     # entre ejes de las de esquina
    return int(util / (db_cm * (2 if con_traslapo else 1) + max(1.5 * db_cm, 4.0))) + 1


def caben_en_columna(b_cm: float, h_cm: float, db_cm: float, con_traslapo: bool = False,
                     estribo: int = 3) -> int:
    """Barras que caben en el perímetro de una columna, en una fila (C.7.6.3). Las 4 de
    esquina están en dos caras a la vez. `con_traslapo`: todas empalmadas al mismo nivel."""
    return 2 * sum(_caben_por_cara(x, db_cm, con_traslapo, estribo) for x in (b_cm, h_cm)) - 4


def ramas_columna(b_cm: float, h_cm: float, n_long: int | None = None,
                  db_long_cm: float = 0.0, estribo: int = 3) -> tuple[int, int]:
    """Ramas del estribo de columna en cada dirección, (n_x, n_y): las n_x corren
    paralelas a X y se reparten sobre h; las n_y, paralelas a Y, sobre b.

    Una rama cada ≤ 30 cm de cara útil, el mismo criterio de la viga. Cada gancho
    suplementario enlaza una barra del perímetro en cada extremo (C.21.3.5.8): con
    `n_long`, descontadas las 4 de esquina, alcanza para (n_long − 4)/2 ganchos.
    Si faltan barras se quita el gancho que deja menos separación entre ramas.
    Si sobran, se agrega el que deja más separación, hasta que entre dos barras
    apoyadas quede a lo sumo una sin apoyo (C.7.10.5.3, Decreto 092 de 2011).
    Supone las barras intermedias colocadas donde van las ramas y las que no llevan
    gancho, de a una entre rama y rama: en una columna alargada, en las caras largas.
    Con `db_long_cm`, en ninguna cara cuenta más barras de las que caben. Si no caben
    en el perímetro (`caben_en_columna`), un gancho no lo arregla: va otra sección, y
    las ramas salen como sin ese dato.
    """
    def ramas(lado_cm):
        util = max(lado_cm - 2 * 4.0 - 2 * ESTRIBO_DE, 4.0)
        return max(2, int(math.ceil(util / 30.0)) + 1)

    def separacion(lado_cm, n):
        return (lado_cm - 8.0) / (n - 1) if n > 1 else math.inf

    n_x, n_y = ramas(h_cm), ramas(b_cm)
    if n_long:
        ganchos = max(int(n_long) - 4, 0) // 2
        while n_x + n_y - 4 > ganchos:
            if separacion(h_cm, n_x - 1) <= separacion(b_cm, n_y - 1):
                n_x -= 1
            else:
                n_y -= 1
        n = int(n_long)
        if db_long_cm and n <= caben_en_columna(b_cm, h_cm, db_long_cm, estribo=estribo):
            en_h, en_b = (_caben_por_cara(x, db_long_cm, estribo=estribo) for x in (h_cm, b_cm))
        else:
            en_h = en_b = math.inf

        def lugares(n_x, n_y):
            # Por cara, una barra en cada rama y, si entra, una suelta entre rama y
            # rama. Las 4 de esquina están en dos caras a la vez.
            return 2 * (min(2 * n_x - 1, en_h) + min(2 * n_y - 1, en_b)) - 4

        while lugares(n_x, n_y) < n:
            con_x, con_y = min(lugares(n_x + 1, n_y), n), min(lugares(n_x, n_y + 1), n)
            if (con_x, separacion(h_cm, n_x + 1)) > (con_y, separacion(b_cm, n_y + 1)):
                n_x += 1
            else:
                n_y += 1
    return n_x, n_y


def repartir_barras(n: int, b_cm: float, h_cm: float, ramas: tuple[int, int] | None = None,
                    db_cm: float = 0.0, estribo: int = 3) -> tuple[int, int]:
    """(n_b, n_h): barras en cada cara de ancho b y en cada cara de largo h, las de esquina
    contadas en las dos, con la separación más pareja. Con las `ramas` de `ramas_columna`
    queda una barra en cada rama, a lo sumo una suelta entre dos (C.7.10.5.3) y las que
    entran en la cara (C.7.6.3)."""
    if n < 4 or n % 2:
        raise ValueError(f"Las barras de una columna van de a pares y son 4 o más, no {n}.")
    repartos = [(i, n // 2 + 2 - i) for i in range(2, n // 2 + 1)]
    if ramas:
        n_x, n_y = ramas
        en_b, en_h = (_caben_por_cara(x, db_cm, estribo=estribo) for x in (b_cm, h_cm))
        repartos = [(i, j) for i, j in repartos if n_y <= i <= min(2 * n_y - 1, en_b)
                    and n_x <= j <= min(2 * n_x - 1, en_h)] or repartos
    return min(repartos, key=lambda r: max((b_cm - 8) / (r[0] - 1), (h_cm - 8) / (r[1] - 1)))


def estribos_columna(Av_m2m: float, b_cm: float, h_cm: float,
                     db_long_cm: float, L_m: float, *, fc: float = 21.0,
                     fyt: float = 420.0, n_long: int | None = None,
                     nivel: str = "DES", traslapo_m: float = 0.0, estribo: int = 3) -> dict:
    """
    Estribos de columna según el `nivel` de disipación ("DES" o "DMO"). Sin él rige DES,
    el más estricto. `fc` y `fyt` en MPa. `estribo`: 3 (Ø3/8") o 4 (Ø1/2").
      En ℓo, en los dos extremos, la menor de la que pida el cortante y:
        DES, ℓo = máx(ℓn/6, lado mayor, 45 cm) (C.21.6.4.1):
        · C.21.6.4.3: 6·db, un cuarto del lado menor y so = 10 + (35 − hx)/3 cm, entre
          10 y 15, con hx = separación entre ramas;
        · C.21.6.4.4: la que da el Ash de C.21-7 y C.21-8 en las dos direcciones.
        DMO, ℓo = máx(ℓn/6, lado mayor, 50 cm):
        · C.21.3.5.6: 8·db, 16·de, un tercio del lado menor, 15 cm;
        · C.21.3.5.7: la que da el Ash de C.21-2 y C.21-3 en las dos direcciones,
          o @10 cm si aplica la alternativa de C.21.3.5.9.
      Primer estribo a ≤ so/2 de la cara (C.21.3.5.10; en DES, el mismo criterio).
      Fuera de ℓo, la del cortante y: en DES, 6·db y 15 cm (C.21.6.4.5); en DMO, el
      doble de la usada en ℓo (C.21.3.5.11). Si la columna mide menos de 2ℓo, las dos
      zonas se juntan a media altura.
      Traslapo: va en la mitad central, y en DES con la separación de C.21.6.4.3
      (C.21.6.3). `traslapo_m` = lo que mide; solo cuenta para el peso.
      Donde el análisis pide Av, s ≤ d/2 (C.11.4.5.1) o d/4 si el cortante es
      alto (C.11.4.5.3).
    `n_long` = nº de barras longitudinales; con él y `db_long_cm` se ajustan las ramas
    (`ramas_columna`).
    `kg` = los de la altura libre `L_m`; los del nudo salen de `nudos.estribos_nudo`.
    `cumple_confinamiento` es False si el estribo a 5 cm no da el Ash o si las ramas
    quedan a más de 35 cm (C.21.6.4.2 y C.21.3.5.8). `cumple_cortante`, como en
    `estribos_viga`, con el lado menor de ancho: el Av no dice en qué dirección va. El
    de una columna DES sale del cortante de C.21.6.5: lo da `nudos.cortante_columna`.
    """
    des = es_nivel_des(nivel)
    lado_min = min(b_cm, h_cm)
    area, de, kg_m = ESTRIBOS[estribo]
    n_x, n_y = ramas_columna(b_cm, h_cm, n_long, db_long_cm, estribo)
    # bc: el núcleo entre bordes externos del estribo
    nucleo_b, nucleo_h = max(b_cm - 8.0, 1.0), max(h_cm - 8.0, 1.0)

    # Ash ≥ ρ·s·bc, con la mayor de C.21-7 y C.21-8 (DES) o de C.21-2 y C.21-3 (DMO)
    Ag_Ach = b_cm * h_cm / (nucleo_b * nucleo_h)
    k_ag, k_min = (0.3, 0.09) if des else (0.2, 0.06)
    rho = max(k_ag * (Ag_Ach - 1.0), k_min) * fc / fyt
    # round: 10 cm justos salen 9.999… y `_floor_cm` los bajaría a 7.5
    s_ash = round(area * min(n_y / nucleo_b, n_x / nucleo_h) / rho, 6)
    sep_ramas = max(nucleo_b / (n_y - 1), nucleo_h / (n_x - 1))
    if des:
        so = min(15.0, max(10.0, 10.0 + (35.0 - sep_ramas) / 3.0))        # C.21-5
        s_21643 = min(6 * db_long_cm, lado_min / 4, so)
        s_conf = min(s_21643, s_ash)
    else:
        # C.21.3.5.9: en vez de Ash, N.º 3 @ 10 cm con f'c ≤ 35 MPa y ramas a
        # ≤ mín(lado menor/2, 20 cm). El acero de 420 MPa también se escribe 414.
        alternativa = fc <= 35.0 and fyt >= 414.0 and sep_ramas <= min(lado_min / 2, 20.0)
        s_conf = min(8 * db_long_cm, 16 * de, lado_min / 3, 15.0,
                     max(s_ash, 10.0) if alternativa else s_ash)

    # El Av que llega es uno solo y no dice en qué dirección: manda la peor.
    Av_cm2m = Av_m2m * 1e4
    s_cort = s_max_v = 999.0
    if Av_cm2m > 0.01:
        s_cort = (min(n_x, n_y) * area) / Av_cm2m * 100
        s_max_v = min(_s_max_cortante_cm(Av_m2m, b_cm, h_cm, fc, fyt),
                      _s_max_cortante_cm(Av_m2m, h_cm, b_cm, fc, fyt))
    s_zona  = _floor_cm(min(s_conf, s_cort, s_max_v))
    s_resto = _floor_cm(min(min(6 * db_long_cm, 15.0) if des else 2 * s_zona, s_cort, s_max_v))
    s_tras = min(s_resto, _floor_cm(s_21643)) if des else s_resto
    # ver nota en estribos_viga
    cumple_cortante = (max(s_zona, s_resto) <= min(s_cort, s_max_v) + 1e-9
                       and _vs_MPa(Av_m2m, min(b_cm, h_cm), fyt) <= vs_maximo(fc) + 1e-9)
    cumple_confinamiento = s_zona <= s_conf + 1e-9 and sep_ramas <= 35.0
    # cm, hacia arriba: 73.3 no son 73
    lo_cm = math.ceil(round(max(b_cm, h_cm, L_m * 100 / 6, 45.0 if des else 50.0), 6))
    lo = lo_cm / 100                                     # m
    Lconf = min(lo, L_m / 2)                             # m por extremo, sin montarse
    n_est = (2 * Lconf / (s_zona / 100)
             + (L_m - 2 * Lconf) / (s_resto / 100)
             + min(traslapo_m, L_m - 2 * Lconf) * (100 / s_tras - 100 / s_resto)) + 2
    long_estribo = 2 * (nucleo_b + nucleo_h) / 100 + 0.15
    long_set = (long_estribo + (n_x - 2) * (nucleo_b / 100 + 0.15)
                + (n_y - 2) * (nucleo_h / 100 + 0.15))         # estribo + ganchos suplem.
    n_supl = n_x + n_y - 4
    rama_txt = "" if n_supl == 0 else f" + {n_supl} gancho(s) suplem. ({n_x}×{n_y} ramas)"
    if s_tras < s_resto:
        rama_txt = f", @{s_tras:g} en el traslapo" + rama_txt
    return {
        "texto": f'{NOMBRE_ESTRIBO[estribo]}: @{s_zona:g} en lo={lo_cm} cm, resto @{s_resto:g} cm'
                 f'{rama_txt}',
        "s_conf_cm": s_zona, "s_resto_cm": s_resto, "s_traslapo_cm": s_tras, "lo_cm": lo_cm,
        "s_primer_estribo_cm": s_zona / 2,
        "n_ramas_x": n_x, "n_ramas_y": n_y, "sep_ramas_cm": round(sep_ramas, 1),
        "s_ash_cm": round(s_ash, 2), "cumple_confinamiento": cumple_confinamiento,
        "s_req_cortante_cm": round(s_cort, 2),
        "cumple_cortante": cumple_cortante,
        "kg": round(n_est * long_set * kg_m, 1), "kg_juego": round(long_set * kg_m, 3),
    }


def _dims_cm(seccion: str) -> tuple[float, float]:
    """'C30x30' / 'V30x60' → (b, h) en cm, con la gramática ÚNICA (engine/secciones, A10).
    ValueError si el nombre no trae medidas: antes se tomaba 30×30 y salía «ok»."""
    p = SEC.parse(seccion)
    if p is None:
        raise ValueError(f"No se entiende la sección «{seccion}»: va con sus medidas, como C30x50. "
                         "Los nombres de ETABS se arreglan antes con `renombrar_por_dims`.")
    return p[1], p[2]


def proponer_barras(As_cm2: float, n_min: int = 2, n_max: int = 20,
                    simetrica: bool = False, b_cm: float | None = None,
                    caben: dict | None = None) -> dict:
    """
    Elige la combinación de barras de UN diámetro que cubre As_cm2 con el
    menor exceso. simetrica=True fuerza número par (columnas). Con `b_cm`, el
    ancho de una viga, cuentan solo las que entran en una capa. `caben` = {barra: cuántas
    se pueden poner}, en vez de `n_max`; las que no están no se usan.
    Devuelve {texto, n, barra, As_prop_cm2, cabe}. Si ninguna alcanza dentro del
    tope van las #8 que hagan falta, y `cabe` en False avisa que no entran: van en
    2 capas o en otra sección. Con As infinito (`flexion.as_flexion`: el momento no cabe
    en la sección) no propone ninguna.
    """
    if As_cm2 <= 0:
        return {"texto": "—", "n": 0, "barra": "", "As_prop_cm2": 0.0, "cabe": True}
    if math.isinf(As_cm2):
        return {"texto": "sección insuficiente", "n": 0, "barra": "",
                "As_prop_cm2": 0.0, "cabe": False}
    mejor = None
    for nombre, area in BARRAS:
        n = max(n_min, math.ceil(As_cm2 / area))
        if simetrica and n % 2:
            n += 1
        tope = n_max if caben is None else caben.get(nombre, 0)
        if n > tope or (b_cm and n > _caben_por_capa(b_cm, DB_CM[nombre])):
            continue
        As_prop = n * area
        exceso = As_prop - As_cm2
        if mejor is None or exceso < mejor[0]:
            mejor = (exceso, nombre, n, As_prop)
    cabe = mejor is not None
    if mejor is None:   # ni la barra más grande alcanza con ese tope
        nombre, area = BARRAS[-1]
        n = math.ceil(As_cm2 / area)
        if simetrica and n % 2:
            n += 1
        mejor = (n * area - As_cm2, nombre, n, n * area)
        cabe = bool(b_cm) and n <= _caben_por_capa(b_cm, DB_CM[nombre])
    _, nombre, n, As_prop = mejor
    num = NUM_BARRA.get(nombre)
    return {"texto": f"{n}{nombre}" + (f" (#{num})" if num else ""),
            "n": n, "barra": nombre,
            "As_prop_cm2": round(As_prop, 2), "cabe": cabe}


def fracciones_momento(nivel: str = "DES") -> tuple[float, float]:
    """Resistencia mínima de una viga de pórtico: (la positiva en la cara del nudo, como
    parte de la negativa de esa cara; la de cualquier sección, como parte de la mayor de
    los nudos). DES, C.21.5.2.2 (Decreto 092 de 2011): 1/2 y 1/4. DMO, C.21.3.4.4: 1/3 y 1/5."""
    return (1 / 2, 1 / 4) if es_nivel_des(nivel) else (1 / 3, 1 / 5)


def barras_viga(As_sup_cm2: float, As_inf_cm2: float, b_cm: float,
                n_max: int, nivel: str = "DES") -> tuple[dict, dict]:
    """Propuesta de `proponer_barras` para las dos caras de una viga, (sup, inf), en
    una capa cada una (C.7.6.1). Si no entra, la cara sale con `cabe` en False.

    Cada rama intermedia abraza una barra arriba y otra abajo (C.2.2, gancho
    suplementario). La cara que sale con menos barras que ramas en 2h se vuelve a
    proponer con una por rama: más barras y más delgadas cerrarían los estribos.

    Las barras propuestas cumplen las `fracciones_momento` del `nivel`, aunque se pida
    menos área. Se comparan áreas: con menos acero el brazo es mayor, así que los
    momentos cumplen con holgura. Comparar los de cada cara sola quedaría corto, porque
    las barras de la otra también suman resistencia.
    """
    en_la_cara, en_todas = fracciones_momento(nivel)
    areas = (As_sup_cm2, As_inf_cm2)
    if math.inf in areas:
        # El momento no cabe: ninguna barra lo cubre y el bucle de abajo no terminaría
        return tuple(proponer_barras(As, n_max=n_max, b_cm=b_cm) for As in areas)
    while True:
        props = [proponer_barras(As, n_min=2, n_max=n_max, b_cm=b_cm) for As in areas]
        ramas = ramas_viga(b_cm, max(p["n"] for p in props))[0]
        sup, inf = (p if p["n"] >= ramas else
                    proponer_barras(As, n_min=ramas, n_max=ramas, b_cm=b_cm)
                    for As, p in zip(areas, props))
        minimas = (en_todas * inf["As_prop_cm2"] - 1e-6, en_la_cara * sup["As_prop_cm2"] - 1e-6)
        if sup["As_prop_cm2"] >= minimas[0] and inf["As_prop_cm2"] >= minimas[1]:
            return sup, inf
        areas = tuple(map(max, areas, minimas))     # otras barras: se recuentan las ramas


def cumple_cuantia_viga(sup: dict, inf: dict, b: float, h: float, d: float,
                        fc: float, fy: float) -> bool:
    """¿Las barras propuestas de cada cara dejan εt ≥ 0.004 (`flexion.chequeo_cuantia`,
    contando las de la otra) y no pasan de `RHO_MAX_VIGA`? En cm y kg/cm²."""
    return all(
        traccion["As_prop_cm2"] <= RHO_MAX_VIGA * b * d + 1e-6
        and chequeo_cuantia(traccion["As_prop_cm2"], b, d, fc, fy, comp["As_prop_cm2"],
                            h - d)["seccion_suficiente"]
        for traccion, comp in ((sup, inf), (inf, sup)))


def renombrar_por_dims(datos: dict) -> dict:
    """Reetiqueta `seccion` en columnas/vigas por las DIMS REALES que el script
    de diseño leyó del modelo (`props_dims`: {nombre: [b_cm, h_cm]}).

    Bug real 2026-07-12: tras la iteración, el NOMBRE de la prop en ETABS es el
    viejo (el iterador redimensiona SIN renombrar) — «Correr diseño» reportaba
    columnas 'C120x120' que medían 45×45 y la cuantía salía con dims falsas
    (ρ 7× subestimada, estado «ok» mentiroso). Los nombres pueden mentir; las
    dimensiones del modelo no. Sin `props_dims` (script viejo) no toca nada.
    Muta y devuelve `datos`. PURO."""
    pd_ = datos.get("props_dims") or {}
    mapa = {}
    for nombre, dims in pd_.items():
        try:
            b, h = float(dims[0]), float(dims[1])
        except (TypeError, ValueError, IndexError):
            continue
        mm = re.match(r"([A-Za-z]+)", str(nombre))
        pre = mm.group(1) if mm else "C"
        nuevo = f"{pre}{b:g}x{h:g}"
        if nuevo != str(nombre):
            mapa[str(nombre)] = nuevo
    if mapa:
        for c in datos.get("columnas", []) or []:
            c["seccion"] = mapa.get(str(c.get("seccion")), c.get("seccion"))
        for v in datos.get("vigas", []) or []:
            v["seccion"] = mapa.get(str(v.get("seccion")), v.get("seccion"))
    return datos


def _dimensiones_columna(b_cm: float, h_cm: float, nivel: str = "DES") -> tuple[bool, bool]:
    """(cumple_lado, cumple_proporcion) de una columna rectangular.
    DES, C.21.6.1.1: lado menor ≥ 30 cm. C.21.6.1.2 (Decreto 340 de 2012): menor/mayor ≥
    0.35 con lado menor hasta 30 cm, 0.25 hasta 50 cm y 0.20 de ahí para arriba.
    DMO, C.21.3.5.1: lado menor ≥ 25 cm, sin proporción (la proporción vale True)."""
    lado, otro = min(b_cm, h_cm), max(b_cm, h_cm)
    if not es_nivel_des(nivel):
        return lado >= 25.0 - 1e-9, True
    minima = 0.35 if lado <= 30.0 else 0.25 if lado <= 50.0 else 0.20
    return lado >= 30.0 - 1e-9, lado / otro >= minima - 1e-9


def procesar_columnas(columnas: list[dict], fc: float = 21.0,
                      fyt: float = 420.0, nivel: str = "DES",
                      fy: float | None = None) -> list[dict]:
    """Diseño de columnas: As requerida vs mínimos NSR-10 + propuesta de barras.
    `fc` y `fyt` (MPa) entran en el confinamiento: hay que pasar los del proyecto. `fy` es el
    de las barras largas y entra en el traslapo; si falta, el `fyt`, pero no menos de 414: el
    estribo puede ser de un acero más blando y las barras no.
    `nivel` ("DES" o "DMO") fija los estribos (`estribos_columna`) y las medidas mínimas:
    hay que pasar el del proyecto. Sin él se usa DES, el más estricto.
    Con un lado muy corto sale `cumple_lado` en False y estado «error»; si es muy
    alargada, `cumple_proporcion`. Son de columnas de pórtico con Pu > 0.1·f'c·Ag; como
    acá no llega el Pu, se exigen siempre.
    Si las barras no entran en el perímetro (`caben_en_columna`) sale `cabe` en False
    y estado «error», aunque la cuantía no llegue al 4 %.
    Los estribos son de Ø3/8" y, donde ese no alcanza ni cada 5 cm, de Ø1/2": sale en
    `estribo` (3 o 4). Si así tampoco cierran, se busca con más barras o con otras.
    `n_b` y `n_h` = las barras en cada cara de ancho b y de largo h (`repartir_barras`).
    El traslapo (`traslapo_m`, clase B) tiene que entrar en la mitad central de la altura
    (C.21.6.3 y C.21.3.5.3): se prefieren las barras a las que les entra, más juntas si hace
    falta. Si ninguna da, sale `cabe_traslapo` en False y estado «warn»: pide empalme
    mecánico, otra sección u otro concreto."""
    fy = max(fyt, FY_DEFAULT_MPA) if fy is None else fy
    revisar_materiales(fc, fyt, "MPa")
    out = []
    for c in columnas:
        b, h = _dims_cm(c.get("seccion", ""))
        Ag = b * h                                  # cm²
        As_req = float(c.get("As_pmm_m2", 0)) * 1e4   # m² → cm²
        As_min = 0.01 * Ag                          # C.10.9.1
        As_max = 0.04 * Ag
        As_diseno = max(As_req, As_min)
        # Máx de barras ESCALA con el perímetro de la sección: barras a ~12 cm
        # c.a.c. (separación libre ~10 cm ≥ máx(1.5·db, 4 cm), C.7.6.3 — vibrable
        # en obra). C30→8 · C40→10 · C45→12 · C60→16. Así se prefieren MÁS
        # barras de MENOR calibre (#5-#7) en vez de pocas #8, como se arma en
        # vivienda; el #8 queda solo para demandas que de verdad lo exijan.
        per_util = 2 * ((b - 8) + (h - 8))            # cm, descontando recubr.
        n_max = max(8, min(20, int(per_util / 12) // 2 * 2))
        # Mínimo de barras: 4 (esquinas) solo si la cara libre ≤ 35 cm; si la
        # columna es más grande, C.21 pide barra intermedia arriostrada por cara
        # (hx ≤ 35 cm) → mínimo 8. Evita el '4Ø1\"' en una C45 (cara de 37 cm).
        n_min = 4 if (max(b, h) - 8) <= 35 else 8
        L = _largo_m(c, 3.0)
        se_traslapan = [x for x in DB_CM if _lap_m(x, fc, fy) <= L / 2]

        def armar(prop, estribo):
            """(estribos, ¿cierran?) con esas barras."""
            est = estribos_columna(float(c.get("Av_m2m", 0)), b, h, DB_CM.get(prop["barra"], 1.59),
                                   L, fc=fc, fyt=fyt, n_long=prop["n"], nivel=nivel,
                                   traslapo_m=_lap_m(prop["barra"], fc, fy), estribo=estribo)
            return est, est["cumple_cortante"] and est["cumple_confinamiento"]

        for estribo in ESTRIBOS:
            for caben in ({x: n_max for x in se_traslapan},
                          {x: caben_en_columna(b, h, DB_CM[x], True, estribo) for x in se_traslapan},
                          None):
                prop = proponer_barras(As_diseno, n_min=n_min, n_max=n_max, simetrica=True,
                                       caben=caben)
                if prop["cabe"]:
                    break
            est, cierra = armar(prop, estribo)
            if cierra:
                break
        if not cierra:      # con más barras entran más ganchos: las de menos acero que cierren
            for As, n, barra, e in sorted(
                    (n * area, n, barra, e) for barra, area in BARRAS if barra in se_traslapan
                    for e in ESTRIBOS
                    for n in range(n_min, caben_en_columna(b, h, DB_CM[barra], True, e) + 1, 2)
                    if As_diseno <= n * area):
                otra = {"texto": f"{n}{barra} (#{NUM_BARRA[barra]})", "n": n, "barra": barra,
                        "As_prop_cm2": round(As, 2)}
                est_otra, cierra = armar(otra, e)
                if cierra:
                    prop, est, estribo = otra, est_otra, e
                    break
        db = DB_CM.get(prop["barra"], 1.59)
        traslapo = _lap_m(prop["barra"], fc, fy)
        cuantia = prop["As_prop_cm2"] / Ag
        estado = "ok"
        if c.get("error"):
            estado = "error"
        elif cuantia > 0.04:
            estado = "error"
        elif As_req > As_min:
            estado = "warn" if cuantia > 0.03 else "ok"
        ramas = est["n_ramas_x"], est["n_ramas_y"]
        n_b, n_h = repartir_barras(prop["n"], b, h, ramas, db, estribo) if prop["n"] else (0, 0)
        cabe = 0 < prop["n"] <= caben_en_columna(b, h, db, estribo=estribo)
        cabe_traslapo = traslapo <= L / 2
        if estado == "ok" and not cabe_traslapo:
            estado = "warn"
        cumple_lado, cumple_prop = _dimensiones_columna(b, h, nivel)
        if not (cabe and est["cumple_cortante"] and est["cumple_confinamiento"]
                and cumple_lado and cumple_prop):
            estado = "error"     # las barras no entran, el estribo a 5 cm no da o la forma no va
        out.append({
            **c,
            "Ag_cm2": round(Ag, 1),
            "As_req_cm2": round(As_req, 2),
            "As_min_cm2": round(As_min, 2),
            "As_max_cm2": round(As_max, 2),
            "propuesta": prop["texto"],
            "As_prop_cm2": prop["As_prop_cm2"],
            "cuantia_pct": round(cuantia * 100, 2),
            "cabe": cabe,
            "estribos": est["texto"],
            "kg_estribos": est["kg"],
            "estribo": estribo,
            "n_ramas_x": est["n_ramas_x"], "n_ramas_y": est["n_ramas_y"],
            "n_b": n_b, "n_h": n_h,
            "cumple_cortante": est["cumple_cortante"],
            "cumple_confinamiento": est["cumple_confinamiento"],
            "cumple_lado": cumple_lado, "cumple_proporcion": cumple_prop,
            "traslapo_m": traslapo, "cabe_traslapo": cabe_traslapo,
            "estado": estado,
        })
    return out


def procesar_vigas(vigas: list[dict], fc: float = 21.0, fy: float = 414.0,
                   nivel: str = "DES") -> list[dict]:
    """Diseño de vigas: As top/bot vs mínimo C.10.5 + propuesta de barras.
    `nivel` ("DES" o "DMO") fija la separación en la zona confinada y cuánto acero va
    abajo por el de arriba (`fracciones_momento`): hay que pasar el del proyecto. Sin
    él se usa DES, el más estricto.
    `L` = luz libre de la viga entera, de cara a cara de las columnas (m). En DES, con
    menos de 4·d sale `cumple_luz` en False y estado «error» (C.21.5.1.2). Con menos
    del `ancho_minimo` de su nivel, lo mismo en `cumple_ancho`. Son mínimos de vigas de
    pórtico: no aplican a viguetas ni a vigas que no resisten sismo.
    Lo mismo con una viga de menos de 26 cm de alto en `cumple_confinamiento`: en 2h
    irían a menos de 5 cm (`estribos_viga`).
    Si el acero de una cara no entra en una capa (C.7.6.1) sale `cabe` en False y
    estado «error». Si las barras de una cara son tantas que no llegan a εt = 0.004
    (`flexion.chequeo_cuantia`), se agrega acero en la otra; si no alcanza, o si pasan de
    `RHO_MAX_VIGA`, lo mismo en `cumple_cuantia`.
    `n_corridas` = las barras de arriba que van de punta a punta; las demás son bastones de L/3 en
    cada apoyo.
    `traslapo_sup_m` y `traslapo_inf_m` = lo que mide cada traslapo. Si no entra fuera de 2h
    (DES, C.21.5.2.3) o de los nudos (DMO, C.21.3.4.5) sale `cabe_traslapo` en False: las
    barras tienen que pasar corridas por esa luz.
    `Av_m2m` = el estribo que pide el análisis con el acero PEDIDO. En DES los estribos son para
    el cortante de las barras que se ponen (`_av_por_capacidad`): sale en `Av_diseno_m2m`, el de
    2h. Con `Vg_kN`, el cortante de la gravedad que acompaña al sismo, la cuenta es exacta y
    fuera de 2h el concreto ayuda; sin él queda del lado seguro. En DMO rige el Av que llega: ahí el sismo duplicado también vale
    (C.21.3.3) y acá no se sabe cuál lo decidió."""
    revisar_materiales(fc, fy, "MPa")
    out = []
    for v in vigas:
        b, h = _dims_cm(v.get("seccion", ""))
        d = h - 6.0                                 # peralte efectivo: el mismo de los estribos
        As_min = max(0.25 * math.sqrt(fc) / fy, 1.4 / fy) * b * d   # cm²
        As_sup, As_inf = (float(v.get(k, 0)) * 1e4 for k in ("As_top_m2", "As_bot_m2"))
        # Si no entran en una capa, proponer_barras usa barras MÁS grandes.
        materiales = fc * KGCM2_POR_MPA, fy * KGCM2_POR_MPA
        pedidas = [max(As_sup, As_min), max(As_inf, As_min)]
        otras = sup, inf = barras_viga(*pedidas, b, n_max=12, nivel=nivel)
        cumple_cuantia = cumple_cuantia_viga(sup, inf, b, h, d, *materiales)
        while not cumple_cuantia and otras[0]["cabe"] and otras[1]["cabe"]:
            # Con más acero en la cara comprimida, el de tracción llega a εt = 0.004 (C.10.3.5)
            puestas = [cara["As_prop_cm2"] for cara in otras]
            if puestas[0] == puestas[1]:
                break
            menor = puestas.index(min(puestas))
            pedidas[menor] = puestas[menor] + 0.01
            otras = barras_viga(*pedidas, b, n_max=12, nivel=nivel)
            if cumple_cuantia_viga(*otras, b, h, d, *materiales):
                (sup, inf), cumple_cuantia = otras, True
        cabe = sup["cabe"] and inf["cabe"]
        # En cualquier sección, arriba también va el mínimo (C.21.5.2.1 en DES, C.21.3.4.3 en DMO):
        # corren las barras que lo dan, dos o más, y el resto son bastones
        corridas = (min(max(2, math.ceil(sup["n"] * As_min / sup["As_prop_cm2"] - 1e-6)), sup["n"])
                    if sup["As_prop_cm2"] > 0 else 0)
        estado = "ok" if cabe and not v.get("error") else "error"   # 2 capas u otra sección
        # C.21.5.3.2(b) / C.21.3.4.6(b): el db de la barra MÁS PEQUEÑA de las dos
        # caras. La superior sola suele ser la mayor y deja los estribos flojos.
        db_min = min(DB_CM.get(cara["barra"], 1.59) for cara in (sup, inf))
        luz = _largo_m(v, 5.0)
        cumple_luz = luz >= luz_libre_minima(d * 10.0, nivel) / 1000.0 - 1e-9
        cumple_ancho = b * 10.0 >= ancho_minimo(h * 10.0, nivel) - 1e-6
        lap_sup, lap_inf = _lap_m(sup["barra"], fc, fy, superior=True), _lap_m(inf["barra"], fc, fy)
        Av = Av_resto = float(v.get("Av_m2m", 0))
        if es_nivel_des(nivel):
            Av, Av_resto = _av_por_capacidad(
                Av, [(As_sup, sup["As_prop_cm2"]), (As_inf, inf["As_prop_cm2"])], b, d, luz, fc, fy,
                v.get("Vg_kN"))
        est = estribos_viga(Av, b, h, db_min, luz, nivel=nivel, fc=fc, Av_resto_m2m=Av_resto,
                            fyt=fy, n_cara=max(sup["n"], inf["n"]), traslapo_m=lap_sup + lap_inf)
        if not (est["cumple_cortante"] and est["cumple_confinamiento"] and cumple_luz
                and cumple_ancho and cumple_cuantia):
            estado = "error"     # ver nota en procesar_columnas
        out.append({
            **v,
            "As_min_cm2": round(As_min, 2),
            "As_sup_req": round(As_sup, 2),
            "sup_propuesta": sup["texto"],
            "As_sup_prop": sup["As_prop_cm2"],
            "n_corridas": corridas,
            "As_inf_req": round(As_inf, 2),
            "inf_propuesta": inf["texto"],
            "As_inf_prop": inf["As_prop_cm2"],
            "cabe": cabe,
            "Av_diseno_m2m": round(Av, 7),
            "estribos": est["texto"],
            "kg_estribos": est["kg"],
            "n_ramas": est["n_ramas"],
            "n_ramas_conf": est["n_ramas_conf"],
            "cumple_cortante": est["cumple_cortante"],
            "cumple_confinamiento": est["cumple_confinamiento"],
            "cumple_luz": cumple_luz,
            "cumple_ancho": cumple_ancho,
            "cumple_cuantia": cumple_cuantia,
            "traslapo_sup_m": lap_sup, "traslapo_inf_m": lap_inf,
            "cabe_traslapo": max(lap_sup, lap_inf)
            <= luz - (4 * h / 100 if es_nivel_des(nivel) else 0) + 1e-9,
            "estado": estado,
        })
    return out


# ── Traslapos a tracción CLASE B (NSR-10 C.12.15.1) ─────────────────────────
# Acá había una tabla FIJA {#3:0.35 … #8:1.35}. Eso es ~36·db: el ℓd SIMPLE, y
# encima evaluado a un f'c mayor que el del proyecto. Le faltaba el factor 1.3
# de la clase B, así que los traslapos salían entre 23 % y 37 % CORTOS:
#
#     #3  0.35 vs 0.531 (−34 %)   #6  0.75 vs 1.065 (−30 %)
#     #4  0.45 vs 0.710 (−37 %)   #7  1.05 vs 1.534 (−32 %)
#     #5  0.60 vs 0.889 (−33 %)   #8  1.35 vs 1.755 (−23 %)
#
# ℓd de la Tabla C.12.2.2 (caso general, barras espaciadas o con estribos):
#     #6 y menores → ℓd = fy·ψt·ψe/(2.1·λ·√f'c)·db
#     #7 y mayores → ℓd = fy·ψt·ψe/(1.7·λ·√f'c)·db
# Empalme clase B = 1.3·ℓd (C.12.15.1), nunca menor que 300 mm.
FC_DEFAULT_MPA = 21.0
FY_DEFAULT_MPA = 414.0
PSI_T_SUPERIOR = 1.3    # C.12.2.4(a): barra con >300 mm de concreto fresco debajo


def traslapo_clase_b(num: int, fc_MPa: float = FC_DEFAULT_MPA,
                     fy_MPa: float = FY_DEFAULT_MPA, *,
                     superior: bool = False, psi_e: float = 1.0,
                     lam: float = 1.0, otros_casos: bool = False) -> float:
    """Longitud (m) del empalme por traslapo CLASE B de una barra #num.

    `superior=True` aplica ψt=1.3 (C.12.2.4(a)) — acero superior de viga, que se
    funde con más de 300 mm de concreto fresco debajo.
    Vale con recubrimiento ≥ db y, entre barras (contando las que se empalman, C.7.6.4),
    db libre y los estribos mínimos, o 2·db libres. Con menos van los «otros casos» de
    C.12.2.2: `otros_casos=True`, la mitad más largo.
    """
    n = int(num)
    db = NUM_DIAM_MM.get(n, 19.05) / 1000.0
    k = (1.4 if n <= 6 else 1.1) if otros_casos else (2.1 if n <= 6 else 1.7)
    fc, fy = float(fc_MPa or FC_DEFAULT_MPA), float(fy_MPa or FY_DEFAULT_MPA)
    revisar_materiales(fc, fy, "MPa")
    psi_t = PSI_T_SUPERIOR if superior else 1.0
    ld = fy * psi_t * psi_e / (k * lam * raiz_fc_mpa(fc)) * db
    return round(max(1.3 * ld, 0.30), 3)                # C.12.15.1: mínimo 300 mm


def tabla_traslapos(fc_MPa: float = FC_DEFAULT_MPA, fy_MPa: float = FY_DEFAULT_MPA,
                    *, superior: bool = False) -> dict:
    """{'#3': m, …} de traslapos clase B para unos materiales dados."""
    return {f"#{n}": traslapo_clase_b(n, fc_MPa, fy_MPa, superior=superior)
            for n in sorted(NUM_DIAM_MM)}


def _lap_m(barra_txt: str, fc_MPa: float = FC_DEFAULT_MPA,
           fy_MPa: float = FY_DEFAULT_MPA, *, superior: bool = False) -> float:
    """Longitud de traslapo clase B (m) de un texto con «#6» o que sea «Ø3/4"». 0 sin barra."""
    m = re.search(r"#(\d+)", barra_txt or "")
    num = int(m.group(1)) if m else NUM_BARRA.get(barra_txt)
    return traslapo_clase_b(num, fc_MPa, fy_MPa, superior=superior) if num else 0.0


def resumen_acero(cols_proc: list[dict], vigas_proc: list[dict], fc: float = FC_DEFAULT_MPA,
                  fy: float = FY_DEFAULT_MPA) -> dict:
    """Peso de acero longitudinal por diámetro y total (kg). `fc` y `fy` (MPa), los del
    proyecto, entran en los traslapos; los de arriba de las vigas llevan ψt = 1.3 (C.12.2.4(a)).

    `total_kg` = NETO (barra a lo largo del elemento, sin empalmes). Además se
    calcula el peso de los TRASLAPOS clase B aparte (`kg_traslapos`): columnas
    +1 empalme por piso, vigas +1 empalme por corrida (sup e inf). El total con
    empalmes (cantidad de COMPRA) va en `total_con_traslapos`.
    Los estribos de los nudos entran si la columna trae `kg_estribos_nudo`, el `kg` de
    `nudos.estribos_nudo`.
    """
    kg_por_barra: dict[str, float] = {}
    kg_lap = 0.0

    def acum(barra_txt: str, n_bars: float, L: float, n_laps: int = 0, superior: bool = False):
        # Pesa por Nº de barras × kg/m REAL (Ø geométrico = peso de fábrica), NO por área
        # nominal × densidad (que sobre-reporta ~1.9%). Así el cuadro pesa lo MISMO que el
        # modelo de Revit (bim.refuerzo), que dibuja la barra real → reconcilian EXACTO.
        nonlocal kg_lap
        if not barra_txt or barra_txt == "—" or n_bars <= 0:
            return
        nombre = barra_txt.lstrip("0123456789")
        mn = re.search(r"#(\d+)", barra_txt)
        klm = kg_m_barra(int(mn.group(1)) if mn else 6)
        kg_por_barra[nombre] = kg_por_barra.get(nombre, 0.0) + klm * n_bars * L
        kg_lap += klm * n_bars * n_laps * _lap_m(barra_txt, fc, fy, superior=superior)

    for c in cols_proc:
        acum(c.get("propuesta", ""), _n_barras(c.get("propuesta", "")),
             float(c.get("L", 3.0)), n_laps=1)
    for v in vigas_proc:
        L = float(v.get("L", 5.0))
        # SUP: barras CORRIDAS (toda la luz) + bastones CORTADOS ~L/3 sobre cada apoyo —
        # IGUAL que el BIM (bim.refuerzo) y que la minuta. Antes corría TODO el As_sup a la
        # luz completa → sobrecontaba los bastones (~2% de más en el pórtico vs el modelo).
        sup_txt = v.get("sup_propuesta", "")
        n_sup = _n_barras(sup_txt)
        if n_sup >= 1:
            n_per = min(int(v.get("n_corridas") or 2), n_sup); n_bas = n_sup - n_per
            acum(sup_txt, n_per, L, n_laps=1, superior=True)             # corridas
            if n_bas > 0:
                acum(sup_txt, n_bas, 2.0 * L / 3.0)                      # bastones (2 apoyos × L/3)
        acum(v.get("inf_propuesta", ""), _n_barras(v.get("inf_propuesta", "")), L, n_laps=1)

    # Estribos (ya calculados por elemento; no llevan traslapo). Los de viga son todos Ø3/8"
    for num, nombre in NOMBRE_ESTRIBO.items():
        kg_est = sum(float(e.get("kg_estribos", 0)) + float(e.get("kg_estribos_nudo", 0))
                     for e in cols_proc + vigas_proc
                     if e.get("estribo", 3) == num)
        if kg_est > 0:
            kg_por_barra[f"{nombre} estribos"] = kg_est   # sin redondear → cuadra con el BIM al gramo

    total = round(sum(kg_por_barra.values()), 1)
    lap = round(kg_lap, 1)
    return {
        "total_kg": total,
        "kg_traslapos": lap,
        "total_con_traslapos": round(total + lap, 1),   # = total_kg + kg_traslapos (sin desfase)
        "por_diametro": {k: round(v, 1) for k, v in sorted(kg_por_barra.items())},
    }
