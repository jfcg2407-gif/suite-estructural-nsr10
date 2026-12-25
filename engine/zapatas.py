"""
Cimentaciones — zapata AISLADA y zapata CONECTADA (viga de conexión).

Método de la zapata conectada (columna medianera): la zapata exterior no puede
centrarse bajo la columna (lindero) → se conecta con una viga rígida a la
zapata interior. La viga toma el momento de la excentricidad como palanca
(ΣM en la columna interior) y la zapata exterior queda con presión ~uniforme.

Implementa el flujo de la hoja de referencia de Jorge ("ZAPATA CONECTADA.xlsx",
método clásico tipo E.060/ACI) pero con combos parametrizados:
    COMBO_NSR10 = (1.2, 1.6)   ← producción (B.2.4.2)
    COMBO_E060  = (1.4, 1.7)   ← solo para validar contra la hoja

UNIDADES (las de obra, como la hoja): cargas en Tn, longitudes en m,
σt en kg/cm², f'c y fy en kg/cm². (1 kg/cm² ≈ 10 Tn/m².)
La página convierte las reacciones de ETABS (kN → Tn: /9.80665).

Módulo PURO.
"""
from __future__ import annotations

import math
import re

import numpy as np

from engine import flexion, secciones
from engine.despiece import (BARRAS, DB_CM, ESTRIBO_DE, NUM_BARRA, _n_barras, barras_viga,
                             cumple_cuantia_viga, ramas_viga)

COMBO_NSR10 = (1.2, 1.6)
COMBO_E060 = (1.4, 1.7)

GAMMA_CONCRETO = 2.4      # Tn/m³
# φ y las cuantías de norma viven en `flexion` (fuente única del repo). Estaban
# re-declaradas acá, en `muro_contencion` y en `cabezal_pilotes`.
from engine.flexion import PHI_CORTE, PHI_FLEX  # noqa: F401

# Topes del dimensionador de peralte. NO son límites de la norma: son el punto
# donde una zapata deja de ser la solución y toca cambiar de tipología
# (combinada, losa, pilotes). Al agotarse, la función lo DECLARA en vez de
# devolver un peralte que no cumple como si cumpliera.
H_MIN_AISLADA, H_MAX_AISLADA = 0.30, 1.50
H_MIN_CONECTADA, H_MAX_CONECTADA = 0.40, 1.20

_NO_FLEXION = "⚠ NO CUMPLE flexión (εt ≥ 0.004, C.10.3.5) con"

# Lo menos que vuela una zapata desde la cara de su columna [m]: el recubrimiento y los 15 cm
# del gancho más corto (C.12.5.1). Con menos, la barra no tiene dónde desarrollarse (C.15.6).
VUELO_MIN = 0.225

# Lado hasta el que el tanteo agranda una zapata con momento. Tampoco es de la norma.
LADO_MAX = 6.0
_NO_PRESION = (f"NO CUMPLE presión: con un lado de {LADO_MAX:g} m todavía pasa de la admisible "
               f"o se despega. Revisar tipología (combinada, losa o pilotes).")


def _ceil5(v: float, minimo: float = 0.0) -> float:
    return round(max(minimo, math.ceil(round(v, 6) / 0.05) * 0.05), 2)


def presion_neta(sigma_t: float, hf: float, gamma_m: float,
                 s_piso: float = 0.4) -> float:
    """σn [Tn/m²] = σt·10 − hf·γm − sobrecarga de piso. Lo que queda del suelo
    para la carga de la columna.

    `hf` = profundidad del fondo de la zapata [m]. `gamma_m` = peso promedio de todo lo que hay
    encima de ese fondo, el suelo y la zapata [Tn/m³]: con el del suelo solo, el peso propio se
    queda sin contar (de 0.2 a 0.5 Tn/m²)."""
    return sigma_t * 10.0 - hf * gamma_m - s_piso


def _sigma_n(sigma_t: float, hf: float, gamma_m: float, s_piso: float, *cargas) -> float:
    """σn para dimensionar. Sin suelo que alcance o con una columna que tira hacia arriba no
    hay zapata que calcular."""
    flexion.revisar_numeros({"sigma_t": sigma_t}, hf=hf, gamma_m=gamma_m, s_piso=s_piso)
    sn = presion_neta(sigma_t, hf, gamma_m, s_piso)
    if sn < 1e-6:
        raise ValueError(f"el suelo no aguanta ni el relleno y el piso: σn = {sn:.1f} Tn/m²")
    if min(cargas) < 0:
        raise ValueError(f"la columna tira hacia arriba ({min(cargas):.1f} Tn): estas zapatas "
                         f"no sirven para tracción")
    return sn


_MUY_JUNTAS = ("las columnas están muy juntas para una viga de conexión: "
               "usar zapata combinada (engine/zapata_combinada.py)")


def _as_flexion(Mu_Tnm: float, b_cm: float, d_cm: float,
                fc: float, fy: float) -> float:
    """As [cm²] por flexión. Wrapper fino sobre engine.flexion.as_flexion
    (fórmula ÚNICA del repo); acá se conserva el redondeo a 2 decimales que
    esperan las pruebas de regresión contra la hoja de Jorge."""
    return round(flexion.as_flexion(Mu_Tnm, b_cm, d_cm, fc, fy), 2)


def _vc_uni(b_cm: float, d_cm: float, fc: float) -> float:
    """Vc unidireccional [Tn] — envoltorio sobre `flexion.vc_unidireccional`.

    Era una copia idéntica carácter por carácter de la fórmula de `flexion`, que
    es la fuente única del repo. Se deja el nombre privado porque lo usan ~10
    sitios de este módulo."""
    return flexion.vc_unidireccional(b_cm, d_cm, fc)


def _d_util(h_m: float, db_cm: float) -> float:
    """d [cm] = h − 7.5 cm (recubrimiento a fondo) − db/2."""
    return h_m * 100 - 7.5 - db_cm / 2


_DB_CM = {3: 0.95, 4: 1.27, 5: 1.59, 6: 1.91, 7: 2.22, 8: 2.54}   # diámetros de barra (cm)


def _db_min(*textos) -> float:
    """Diámetro [cm] de la barra longitudinal MÁS DELGADA de los textos ('4Ø1/2\" (#4)')."""
    ns = [int(m) for t in textos for m in re.findall(r"#(\d+)", t or "")]
    return min((_DB_CM.get(n, 1.27) for n in ns), default=1.27)


def _estribos_cortante(Vu: float, b_cm: float, d_cm: float, fc: float, fy: float,
                       db_long_cm: float, n_cara: int) -> dict:
    """Diseña los estribos de la viga de conexión: cortante (NSR-10 C.11), confinamiento en 2h
    (C.21.5.3.2) y, en toda la viga, la separación de las vigas de amarre (C.15.13.4). En
    unidades de obra (Vu en Tn, fc/fy en kg/cm², dims en cm). Estribo Ø3/8\" (#3) de 2
    ramas y, en 2h, los ganchos suplementarios que apoyan las barras (C.21.5.3.3), que no
    se cuentan para el cortante. `n_cara` = barras de la cara que más tiene.
    Devuelve {texto, s_conf, s_resto, Vs, Vc, seccion_ok}; el texto trae las DOS
    zonas ('@s_conf en 2h, resto @s_resto') que el plano dibuja."""
    Vc = _vc_uni(b_cm, d_cm, fc)                          # Tn
    phiVc = PHI_CORTE * Vc
    Av = 2 * 0.71                                         # cm² (2 ramas Ø3/8")
    fyt = min(fy, 4200.0)                                 # C.11.4.2: fyt ≤ 420 MPa
    raiz = flexion.raiz_fc(fc)
    Vs = max(Vu / PHI_CORTE - Vc, 0.0)                    # Tn que deben tomar los estribos
    s_max = min(d_cm / 2.0, 60.0)                         # C.11.4.5.1
    if Vs > flexion.K_VC_PUN * raiz * b_cm * d_cm / 1000.0:   # C.11.4.5.3
        s_max = min(d_cm / 4.0, 30.0)
    # C.15.13.4 (y C.21.12.3.2): la mitad del lado menor o 30 cm. h/2 no manda: d/2 es menor
    s_max = min(s_max, b_cm / 2.0, 30.0)
    s_avmin = Av * fyt / b_cm / max(0.062 * math.sqrt(flexion.KGCM2_POR_MPA) * raiz,
                                    0.35 * flexion.KGCM2_POR_MPA)     # área mínima C.11.4.6.3
    if Vs > 1e-6:                                         # gobierna la resistencia
        s_resto = min(Av * fyt * d_cm / (Vs * 1000.0), s_max, s_avmin)
    elif Vu > 0.5 * phiVc:                                # estribos mínimos
        s_resto = min(s_max, s_avmin)
    else:                                                 # Vu ≤ ½φVc → solo montaje
        s_resto = s_max
    s_conf = min(d_cm / 4.0, 6.0 * db_long_cm, 15.0, s_resto)   # en 2h: C.21.5.3.2 (Decreto 092)
    _r = lambda s: max(5.0, math.floor(s / 2.5) * 2.5)   # múltiplo práctico de 2.5 cm, mín 5
    s_resto, s_conf = _r(s_resto), _r(s_conf)
    seccion_ok = Vs <= flexion.K_VS_MAX * raiz * b_cm * d_cm / 1000.0   # C.11.4.7.9
    n_ramas = ramas_viga(b_cm, n_cara)[0]
    ganchos = ("" if n_ramas <= 2 else
               f" + {n_ramas - 2} gancho(s) suplem. en 2h ({n_ramas} ramas)")
    return {"texto": f'Ø3/8" (#3): @{s_conf:g} en 2h, resto @{s_resto:g} cm{ganchos}',
            "s_conf": s_conf, "s_resto": s_resto, "Vs": round(Vs, 2),
            "Vc": round(Vc, 2), "seccion_ok": seccion_ok}


def _ultima(PD: float, PL: float, combo: tuple) -> tuple[float, float]:
    """(Pu [Tn], por cuánto va la muerta). Con la combinación de la norma, si la viva es poca
    manda 1.4D (C.9-1). Con cualquier otra va la que se pide y nada más."""
    Pu = combo[0] * PD + combo[1] * PL
    return (1.4 * PD, 1.4) if tuple(combo) == COMBO_NSR10 and 1.4 * PD > Pu else (Pu, combo[0])


def _dice_combo(combo: tuple) -> str:
    return f"combo {combo[0]}D+{combo[1]}L" + " o 1.4D" * (tuple(combo) == COMBO_NSR10)


def _capa(Mu: float, ancho: float, h: float, fc: float, fy: float,
          debajo: float | None = 0.0, veces: float = 1.0) -> dict:
    """Una capa de la PARRILLA de una zapata: las barras que toman Mu [Tn·m], repartidas en
    `ancho` [m], que es el lado que cruzan y no el que recorren. `debajo` es el diámetro [cm]
    de la capa en que se apoya: 0 si va contra el suelo, None si es de la misma barra. `veces`
    multiplica el acero que hace falta (C.15.4.4.2).

    Cada diámetro se prueba con su propio d y queda el que menos acero gasta. Entre barras hay
    a lo sumo 45 cm (C.7.6.5 y C.10.5.4: s ≤ mín(3h; 450 mm)) y al menos 10, que no es de la
    norma: es para poder vaciar. Si ni las #8 alcanzan así, van las que hagan falta."""
    util = ancho - 0.15
    n_min = max(4, math.ceil(util / 0.45) + 1)
    n_max = max(n_min, math.floor(util / 0.10 + 1e-6) + 1)
    capas = []
    for nombre, area in BARRAS:
        db = DB_CM[nombre]
        d = _d_util(h, db) - (db if debajo is None else debajo)
        As_flexion = _as_flexion(Mu, ancho * 100, d, fc, fy)
        As = veces * max(As_flexion, flexion.cuantia_retraccion(fy) * ancho * 100 * h * 100)
        n = max(n_min, math.ceil(As / area)) if As < math.inf else 0
        cuantia = flexion.chequeo_cuantia(n * area, ancho * 100, d, fc, fy)
        capas.append({
            "texto": f"{n}{nombre} (#{NUM_BARRA[nombre]})" if n else "sección insuficiente",
            "n": n, "As": As, "As_prop": n * area, "d": d, "db": db,
            "uso": veces * As_flexion / (n * area) if n else math.inf,
            "permitida": n > 0 and cuantia["seccion_suficiente"]})
    entran = [c for c in capas if 0 < c["n"] <= n_max]
    return min(entran, key=lambda c: c["As_prop"]) if entran else capas[-1]


def _anclaje(c: dict, Mu: float, ancho: float, lv: float, h: float, fc: float,
             fy: float) -> dict:
    """Cómo se desarrolla la capa `c` desde la cara de la columna hasta el borde (C.15.6), con
    `lv` [m] de voladizo y 7.5 cm de recubrimiento. `forma`: «rectas», «con gancho» o, si ni
    así entran, «no alcanza». Largos en cm."""
    hay = round(lv * 100 - 7.5, 6)                # 0.375 m daba 29.999999
    cb = min(h * 100 - c["d"], (ancho * 100 - 15) / max(c["n"] - 1, 1) / 2)
    recta = flexion.desarrollo_recto(c["db"], fc, fy, cb)
    gancho = flexion.desarrollo_con_gancho(c["db"], fc, fy, c["uso"])
    forma = ("rectas" if recta <= hay or Mu <= 0 else "con gancho" if gancho <= hay
             else "no alcanza")
    return {"forma": forma, "hay": hay, "recta": recta, "gancho": gancho}


def _dice_anclaje(*capas: tuple[str, dict]) -> str:
    """Renglón de la memoria con el anclaje de cada (dirección, capa)."""
    partes = []
    for nombre, c in capas:
        a = c["anclaje"]
        pide = f"rectas piden {a['recta']:.0f} cm y hay {max(a['hay'], 0):.0f}"
        partes.append(nombre + {
            "rectas": "rectas", "con gancho": f"con gancho de 90° ({pide})",
            "no alcanza": f"⚠ NO alcanzan a anclar ni con gancho ({pide})"}[a["forma"]])
    return "Anclaje desde la cara de la columna (C.15.6): " + " · ".join(partes)


def _parrilla(x: tuple, y: tuple, h: float, fc: float, fy: float) -> tuple[dict, dict]:
    """Las dos capas de la parrilla, (x, y). Cada una se pide con (Mu, ancho, voladizo[, veces]):
    contra el suelo va la del voladizo mayor. Si piden lo mismo llevan la misma barra, la que
    hace falta arriba. Una capa que no se puede anclar no está `permitida`."""
    if x == y:
        arriba = _capa(*x[:2], h, fc, fy, None, *x[3:])
        capas = {**arriba, "d": arriba["d"] + arriba["db"]}, arriba
    elif x[2] < y[2]:
        return _parrilla(y, x, h, fc, fy)[::-1]
    else:
        abajo = _capa(*x[:2], h, fc, fy, 0.0, *x[3:])
        capas = abajo, _capa(*y[:2], h, fc, fy, abajo["db"], *y[3:])
    return tuple({**c, "anclaje": (a := _anclaje(c, *pide[:3], h, fc, fy)),
                  "permitida": c["permitida"] and a["forma"] != "no alcanza"}
                 for c, pide in zip(capas, (x, y), strict=True))


PHI_APOYO = 0.65                 # aplastamiento del concreto, C.9.3.2.4


def _union(arranques, Pu: float, t: tuple[float, float], fc: float, fy: float) -> dict | None:
    """Lo que pide el paso de la columna a la zapata (C.15.8) con sus barras, `arranques` =
    (cuántas, número). None si no se dan. En Tn, cm² y cm:

    `apoyo`    lo que pasa por aplastamiento, φ·0.85·f'c·A1 (C.10.14.1), con el f'c de la zapata
               y sin contar lo que la ensancha;
    `As_pide`  lo que cruza por barras: el resto de Pu, y al menos 0.005·Ag (C.15.8.2.1);
    `largo`    su desarrollo a compresión (C.12.3.2). Criterio: completo, aunque sobre acero;
               así cubre el del gancho a tracción que piden las columnas DES (C.21.12.2.1)."""
    if arranques is None:
        return None
    nombres = {num: nombre for nombre, num in NUM_BARRA.items() if nombre in DB_CM}
    try:
        n, num = arranques
        nombre = nombres[num]
    except (TypeError, ValueError, KeyError):
        nombre = n = None
    if not n or n < 0:
        raise ValueError(f"arranques = {arranques}: va (cuántas, número), como (8, 6) para 8 #6, "
                         f"de la #{min(nombres)} a la #{max(nombres)}")
    A1 = t[0] * t[1] * 1e4
    apoyo = PHI_APOYO * 0.85 * fc * A1 / 1000
    return {"Pu": Pu, "apoyo": apoyo, "As_hay": n * dict(BARRAS)[nombre],
            "As_pide": max(0.005 * A1, (Pu - apoyo) * 1000 / (PHI_APOYO * fy)),
            "largo": flexion.desarrollo_a_compresion(DB_CM[nombre], fc, fy)}


def _entra(union: dict | None, h: float, *capas: dict) -> dict:
    """Para `_peralte`: la `union` con una zapata de `h` metros. Las barras bajan hasta la
    parrilla, y ahí doblan."""
    if union is None:
        return {"union": None, "arranques": True}
    hay = round(h * 100 - 7.5 - sum(c["db"] for c in capas), 6)
    return {"union": {**union, "hay": hay, "cumple": union["As_hay"] >= union["As_pide"]
                      and hay >= union["largo"]},
            "arranques": hay >= union["largo"]}


def _dice_union(**uniones: dict | None) -> tuple[bool | None, list[str]]:
    """(¿cumplen?, renglones de la memoria) de las uniones, cada una con el nombre de su dato.
    None si alguna no se revisó y las demás cumplen."""
    def signo(a, b):
        return ">" if a > b else "≤"
    mem = [f"Paso de la columna a la zapata ({dato}, C.15.8): Pu {u['Pu']:.1f} "
           f"{signo(u['Pu'], u['apoyo'])} {u['apoyo']:.1f} Tn por aplastamiento · barras que "
           f"cruzan: {u['As_hay']:.1f} cm² {'≥' if u['As_hay'] >= u['As_pide'] else '<'} "
           f"{u['As_pide']:.1f} · se desarrollan en {u['largo']:.0f} cm "
           f"{signo(u['largo'], u['hay'])} {u['hay']:.0f}{'' if u['cumple'] else ' ⚠ NO CUMPLE'}"
           for dato, u in uniones.items() if u]
    faltan = [dato for dato, u in uniones.items() if u is None]
    if faltan:
        mem.append("Sin revisar: el paso de la columna a la zapata (C.15.8). Faltan sus barras, en "
                   + ", ".join(faltan) + ".")
    if not all(u["cumple"] for u in uniones.values() if u):
        return False, mem
    return None if faltan else True, mem


def _peralte(h_min: float, h_max: float, con) -> tuple[float, dict]:
    """(h, con(h)) con el menor h, de 5 en 5 cm, en que pasan "corte", "flexion" y "arranques";
    si no pasa con ninguno, el tope. `con(h)` hace los chequeos."""
    h, chk = h_min, con(h_min)
    while h < h_max and not (chk["corte"] and chk["flexion"] and chk["arranques"]):
        h = round(h + 0.05, 2)
        chk = con(h)
    return h, chk


def presion_biaxial(P: float, Mx: float, My: float, Bx: float, By: float) -> dict:
    """Presión del suelo bajo zapata rectangular Bx×By con axial P (Tn) y
    momentos de servicio Mx, My (Tn·m). Fórmula de flexión biaxial:

        σ = P/A · (1 ± 6·ex/Bx ± 6·ey/By),  ex = |My|/P,  ey = |Mx|/P

    Convención: Mx flexiona en Y (ey), My flexiona en X (ex). σ en Tn/m².
    Devuelve {smax, smin, ex, ey, sin_despegue}. `sin_despegue` = la resultante
    cae en el núcleo central (kern): ex/Bx + ey/By ≤ 1/6 → toda la zapata
    comprime (σmin ≥ 0). Si False, una esquina se despega (hay que agrandar)."""
    A = Bx * By
    if P <= 0 or A <= 0:                     # con momento y sin carga no hay equilibrio
        return {"smax": 0.0, "smin": 0.0, "ex": 0.0, "ey": 0.0,
                "sin_despegue": not (Mx or My)}
    ex = abs(My) / P
    ey = abs(Mx) / P
    base = P / A
    fx, fy_ = 6.0 * ex / Bx, 6.0 * ey / By
    return {"smax": round(base * (1 + fx + fy_), 3),
            "smin": round(base * (1 - fx - fy_), 3),
            "ex": round(ex, 4), "ey": round(ey, 4),
            "sin_despegue": (ex / Bx + ey / By) <= 1.0 / 6.0 + 1e-9}


def _presion_ok(P: float, Mx: float, My: float, Bx: float, By: float, sn_chk: float,
                permite_despegue: bool, contacto_min: float) -> tuple[bool, dict]:
    """¿Pasa la presión de una zapata Bx×By? σmax ≤ σn y toda la zapata comprimida; con
    `permite_despegue` (sismo) alcanza con el contacto mínimo. Devuelve también el estado."""
    if permite_despegue:
        p = presion_biaxial_efectiva(P, Mx, My, Bx, By)
        return p["smax"] <= sn_chk and p["contacto"] >= contacto_min, p
    p = presion_biaxial(P, Mx, My, Bx, By)
    return p["smax"] <= sn_chk and p["sin_despegue"], p


def _solve3(M, r):
    """Resuelve un sistema 3×3 M·x = r por Cramer. None si es singular."""
    a, b, c = M[0]; d, e, f = M[1]; g, h, i = M[2]
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    if abs(det) < 1e-12:
        return None
    r0, r1, r2 = r
    dx = r0 * (e * i - f * h) - b * (r1 * i - f * r2) + c * (r1 * h - e * r2)
    dy = a * (r1 * i - f * r2) - r0 * (d * i - f * g) + c * (d * r2 - r1 * g)
    dz = a * (e * r2 - r1 * h) - b * (d * r2 - r1 * g) + r0 * (d * h - e * g)
    return dx / det, dy / det, dz / det


def _plano_presion(P: float, Mx: float, My: float, Bx: float, By: float, n: int = 20
                   ) -> tuple[float, float, float, float] | None:
    """(a, b, c, contacto): la presión a + b·x + c·y [Tn/m²] desde el centro de la zapata, con el
    pico en la esquina (+x, +y), y la parte que queda apoyada. El suelo no toma tracción: si la
    resultante cae fuera del núcleo resuelve el plano con σ ≥ 0 en una malla de n×n, iterando
    las celdas apoyadas. None si no hay carga o si la resultante cae fuera de la zapata."""
    if P <= 0 or Bx * By <= 0:
        return None
    ex, ey = abs(My) / P, abs(Mx) / P
    if ex / Bx + ey / By <= 1.0 / 6.0 + 1e-9:          # en el núcleo: la fórmula lineal
        return P / (Bx * By), 12 * P * ex / (By * Bx ** 3), 12 * P * ey / (Bx * By ** 3), 1.0
    if ex >= Bx / 2 - 1e-9 or ey >= By / 2 - 1e-9:     # volcaría
        return None
    celda = (np.arange(n) + 0.5) / n - 0.5
    x, y = np.repeat(celda * Bx, n), np.tile(celda * By, n)
    base, dA = np.stack([np.ones(n * n), x, y]), Bx * By / (n * n)
    apoya = np.ones(n * n, dtype=bool)
    abc, contacto = None, 1.0
    for _ in range(60):
        celdas = base[:, apoya]
        abc = _solve3((celdas @ celdas.T * dA).tolist(), [P, P * ex, P * ey])
        if abc is None:                                # el contacto colapsó
            return None
        nuevo = abc[0] + abc[1] * x + abc[2] * y > 1e-9
        contacto = float(nuevo.mean())
        if (nuevo == apoya).all():
            break
        apoya = nuevo
    return (*abc, contacto)


def _empuja(plano, x0: float, x1: float, y0: float, y1: float, n: int = 60
            ) -> tuple[float, float, float]:
    """(F, ∫σ·x, ∫σ·y) de lo que empuja el suelo en el rectángulo [x0, x1]×[y0, y1], medido desde
    el centro de la zapata, con el `plano` de `_plano_presion`. Exacto si todo el rectángulo
    apoya; si no, en una malla de n×n. Sin plano no empuja nada."""
    if plano is None or x1 <= x0 or y1 <= y0:
        return 0.0, 0.0, 0.0
    a, b, c = plano[:3]
    esquinas = [a + b * x + c * y for x in (x0, x1) for y in (y0, y1)]
    if min(esquinas) >= 0:
        A, X, Y = (x1 - x0) * (y1 - y0), (x0 + x1) / 2, (y0 + y1) / 2
        Ix, Iy = (x1 - x0) ** 2 / 12, (y1 - y0) ** 2 / 12
        q = a + b * X + c * Y
        return q * A, (q * X + b * Ix) * A, (q * Y + c * Iy) * A
    m = (np.arange(n) + 0.5) / n
    x, y = np.meshgrid(x0 + m * (x1 - x0), y0 + m * (y1 - y0))
    f = np.maximum(a + b * x + c * y, 0.0) * (x1 - x0) * (y1 - y0) / (n * n)
    return float(f.sum()), float((f * x).sum()), float((f * y).sum())


def _voladizo(P: float, plano, lados: tuple[float, float], eje: int, cara: float,
              d: float = 0.0) -> tuple[float, float]:
    """(Mu, Vu) [Tn·m, Tn] de lo que vuela más allá de la cara de la columna, del lado que más
    carga: el momento en esa cara con todo el suelo que queda afuera (C.15.4.1, C.15.4.2) y el
    cortante a `d` [cm] de ella (C.11.11.1.1). `lados` = (Bx, By) de la zapata, `eje` = 0 si vuela
    en X y 1 en Y, y `cara` = a qué distancia del centro de la zapata está la cara. Si vuelca
    (sin `plano`) va toda la carga en la punta, que es a lo que tiende."""
    punta = lados[eje] / 2
    if plano is None:
        return P * max(punta - cara, 0.0), P

    def desde(x: float) -> tuple[float, float]:           # (fuerza, momento respecto al centro)
        zona = [(-lado / 2, lado / 2) for lado in lados]
        zona[eje] = (x, punta)
        F, *M = _empuja(plano, *zona[0], *zona[1])
        return F, M[eje]
    F, M = desde(cara)
    return M - F * cara, desde(cara + d / 100)[0]


def presion_biaxial_efectiva(P: float, Mx: float, My: float,
                             Bx: float, By: float, n: int = 20) -> dict:
    """σmax REAL bajo zapata Bx×By con P, Mx, My (Tn, Tn·m), permitiendo
    DESPEGUE PARCIAL: el suelo NO toma tracción (`_plano_presion`). Si la
    resultante cae en el núcleo es idéntico a presion_biaxial.

    Devuelve {smax, contacto, ex, ey}. `contacto` = fracción del área en
    compresión (NSR-10 H / práctica: bajo sismo se admite despegue con contacto
    ≥ 50%). PURO."""
    if P <= 0 or Bx * By <= 0:
        return {"smax": 0.0, "contacto": 0.0 if Mx or My else 1.0, "ex": 0.0, "ey": 0.0}
    e = {"ex": round(abs(My) / P, 4), "ey": round(abs(Mx) / P, 4)}
    plano = _plano_presion(P, Mx, My, Bx, By, n)
    if plano is None:
        # volcaría: contacto 0 y σmax enorme, para que el dimensionador la AGRANDE
        return {"smax": 1e9, "contacto": 0.0, **e}
    # el máximo de un plano está en una esquina de la zapata, no en el centro de una celda
    a, b, c, contacto = plano
    smax = max(a + b * sx * Bx / 2 + c * sy * By / 2 for sx in (-1, 1) for sy in (-1, 1))
    return {"smax": round(smax, 3), "contacto": round(contacto, 3), **e}


# ══════════════════════════════════════════════════════════════════════════════
# ZAPATA AISLADA
# ══════════════════════════════════════════════════════════════════════════════

def _bajo_columna(suelo, b1: float, b2: float) -> float:
    """Lo que empuja el suelo [Tn] dentro de la sección crítica b1×b2 de una columna centrada."""
    return _empuja(suelo, -b1 / 2, b1 / 2, -b2 / 2, b2 / 2)[0]


def _vp_con_momento(Vp: float, Mx: float, My: float, t1: float, t2: float, d: float) -> float:
    """Punzonamiento [Tn] de una columna interior de t1×t2 [m] que además le pasa momento a la
    zapata (C.11.11.7). La parte γv de cada momento baja como cortante que crece hacia una cara,
    y en la esquina se suman las dos direcciones. Devuelve la fuerza pareja que da ese mismo
    esfuerzo, para comparar con φVc. Mx flexiona en Y y My en X, últimos; `d` en cm."""
    bx, by, d = t1 + d / 100, t2 + d / 100, d / 100       # lados de la sección crítica
    for M, b1, b2 in ((My, bx, by), (Mx, by, bx)):
        gamma_v = 1 - 1 / (1 + 2 / 3 * math.sqrt(b1 / b2))            # C.11-37 y C.13-1
        J_d = b1 ** 3 / 6 + b1 * d ** 2 / 6 + b2 * b1 ** 2 / 2        # Jc / d (CR11.11.7.2)
        Vp += gamma_v * abs(M) * (b1 / 2) / J_d * 2 * (bx + by)
    return Vp


def zapata_aislada(PD: float, PL: float, sigma_t: float, hf: float,
                   gamma_m: float, t1: float = 0.30, t2: float = 0.30,
                   fc: float = 210.0, fy: float = 4200.0,
                   combo: tuple = COMBO_NSR10, s_piso: float = 0.4,
                   Mx: float = 0.0, My: float = 0.0,
                   factor_sismo: float = 1.0, permite_despegue: bool = False,
                   contacto_min: float = 0.5, B_min: float = 0.0,
                   arranques: tuple[int, int] | None = None) -> dict:
    """Zapata aislada cuadrada. Cargas en Tn, dims en m.

    Mx, My = momentos de servicio en la base de la columna (Tn·m). Si se dan,
    además del axial dimensiona por **presión biaxial**: agranda B hasta que
    σmax ≤ σn y la resultante caiga en el núcleo (sin despegue), y amplifica la
    presión de diseño por el momento. Con Mx=My=0 el resultado es idéntico al
    concéntrico (regresión intacta). Van con PD + PL: si el momento es de la carga
    muerta, sin la viva pesa más que acá, y hay que correrla también con PL = 0
    (B.2.3.1).

    `B_min` = lado mínimo (m) para FORZAR una zapata más grande que la que pide
    la presión — típico cuando el ASENTAMIENTO gobierna (más área → menos
    presión → menos Se). 0 = automático (sin piso).

    `factor_sismo` sube la presión admisible donde se revisa el momento. El área que pide la
    carga vertical sale siempre con σn, en las tres zapatas.

    `arranques` = las barras de la columna, (cuántas, número): (8, 6) son 8 #6. Con ellas se
    revisa cómo pasa la carga a la zapata y el alto crece hasta que se desarrollan (C.15.8)."""
    mem: list[str] = []
    cd, cl = combo
    flexion.revisar_numeros({"PD": PD, "Mx": Mx, "My": My}, PL=PL)
    t1, t2 = _lados((t1, t2))
    P = PD + PL
    sn = _sigma_n(sigma_t, hf, gamma_m, s_piso, PD, P)
    Pu, f_D = _ultima(PD, PL, combo)
    mem.append(f"σn = {sigma_t:g}·10 − {hf:g}·{gamma_m:g} − {s_piso:g} = "
               f"{sn:.1f} Tn/m² · P = {P:.1f} Tn · Pu = "
               + (f"{cd}·{PD:g}+{cl}·{PL:g} = {Pu:.1f} Tn" if f_D == cd
                  else f"1.4·{PD:g} = {Pu:.1f} Tn (C.9-1)"))

    Az = P / sn
    B0 = _ceil5(max(math.sqrt(Az), max(t1, t2) + 2 * VUELO_MIN), 0.80)
    if B_min and B_min > B0:                    # piso pedido (p. ej. por asentamiento)
        B0 = _ceil5(B_min, B_min)
        mem.append(f"Lado mínimo pedido B ≥ {B_min:g} m (asentamiento/criterio) → "
                   f"arranca en {B0:.2f} m")
    Bx = By = B0
    sn_chk = sn * factor_sismo                  # σn admisible (×factor bajo sismo, NSR-10 H)
    pb = presion_biaxial(P, Mx, My, Bx, By)

    def _acepta(bx, by):                         # ¿cumple la zapata bx×by?
        return _presion_ok(P, Mx, My, bx, by, sn_chk, permite_despegue, contacto_min)

    if Mx or My:                                # crecer RECTANGULAR por presión biaxial:
        ok, chk = _acepta(Bx, By)               # alarga la dirección con peor excentricidad
        while not ok and min(Bx, By) < LADO_MAX:
            # y si esa ya llegó al tope, la otra
            if By >= LADO_MAX or Bx < LADO_MAX and chk["ex"] / Bx >= chk["ey"] / By:
                Bx = round(Bx + 0.05, 2)
            else:
                By = round(By + 0.05, 2)
            ok, chk = _acepta(Bx, By)
        pb = presion_biaxial(P, Mx, My, Bx, By)
    Az_prov = Bx * By
    # la presión de servicio que se informa: si hay despegue, el PICO real (contacto parcial)
    pe_fin = (presion_biaxial_efectiva(P, Mx, My, Bx, By)
              if (permite_despegue and (Mx or My)) else None)
    smax_dis = pe_fin["smax"] if pe_fin else pb["smax"]
    contacto = pe_fin["contacto"] if pe_fin else (1.0 if pb["sin_despegue"] else 0.0)
    wnu = Pu / Az_prov                          # Tn/m² (la media)
    # el momento último guarda la proporción de la carga
    f_u = Pu / P if P > 0 else 0.0
    suelo = _plano_presion(Pu, Mx * f_u, My * f_u, Bx, By)
    punta = (f" · la última va de {wnu:.1f} de media a "
             f"{suelo[0] + suelo[1] * Bx / 2 + suelo[2] * By / 2:.1f} Tn/m² en la punta" if suelo else "")
    rect = abs(Bx - By) > 0.001
    mem.append(f"Az = P/σn = {Az:.3f} m² → {Bx:.2f}×{By:.2f}"
               f"{' (rectangular)' if rect else ''} (Az = {Az_prov:.2f} m²) · "
               f"Wnu = {wnu:.1f} Tn/m²")
    if (Mx or My) and permite_despegue:
        mem.append(
            f"Sismo (NSR-10 H): σadm×{factor_sismo:g} = {sn_chk:.1f} · σmax = "
            f"{smax_dis:.1f} {'≤' if smax_dis <= sn_chk else '> ⚠'} · contacto "
            f"{contacto*100:.0f}% {'≥' if contacto >= contacto_min else '< ⚠'} "
            f"{contacto_min*100:.0f}% (despegue parcial admitido){punta}")
    elif Mx or My:
        mem.append(
            f"Biaxial: ex = {pb['ex']:.3f} / ey = {pb['ey']:.3f} m → σmax = "
            f"{pb['smax']:.1f} {'≤' if pb['smax'] <= sn else '> ⚠'} σn {sn:.1f} · "
            f"σmin = {pb['smin']:.1f} Tn/m² "
            f"({'sin despegue ✓' if pb['sin_despegue'] else '⚠ DESPEGUE: agranda'}){punta}")
    cumple_presion = _acepta(Bx, By)[0]
    if not cumple_presion:
        mem.append(f"⚠ {_NO_PRESION}")

    lv_x = (Bx - t1) / 2                         # volado en X (franja de ancho By)
    lv_y = (By - t2) / 2                         # volado en Y (franja de ancho Bx)
    Mu_x, Mu_y = (_voladizo(Pu, suelo, (Bx, By), eje, t / 2)[0] for eje, t in enumerate((t1, t2)))

    # En la dirección corta, 2/(β + 1) del acero va en una franja del ancho del lado corto
    # (C.15.4.4.2). Como se reparte parejo, en todo el largo queda β veces eso
    union = _union(arranques, Pu, (t1, t2), fc, fy)
    beta = max(Bx, By) / min(Bx, By)
    veces_x, veces_y = (2 * beta / (beta + 1) if corta else 1.0 for corta in (Bx < By, By < Bx))

    def _con(h_v: float) -> dict:
        x, y = _parrilla((Mu_x, By, lv_x, veces_x), (Mu_y, Bx, lv_y, veces_y), h_v, fc, fy)
        d = (x["d"] + y["d"]) / 200                  # m: el punzonamiento corta las dos capas
        # el punzonamiento, sin lo que sube debajo de la columna
        Vup = _vp_con_momento(Pu - _bajo_columna(suelo, t1 + d, t2 + d), Mx * f_u, My * f_u,
                              t1, t2, d * 100)
        phiVcp = PHI_CORTE * flexion.vc_punzonamiento(200 * (t1 + t2 + 2 * d), d * 100, fc,
                                                      t1 * 100, t2 * 100)
        a_d = all(_voladizo(Pu, suelo, (Bx, By), eje, t / 2, capa["d"])[1]
                  <= PHI_CORTE * _vc_uni(ancho * 100, capa["d"], fc)
                  for eje, t, ancho, capa in ((0, t1, By, x), (1, t2, Bx, y)))
        return {"x": x, "y": y, "Vup": Vup, "phiVcp": phiVcp, **_entra(union, h_v, x, y),
                "corte": Vup <= phiVcp and a_d,
                "flexion": x["permitida"] and y["permitida"]}

    h, chk = _peralte(H_MIN_AISLADA, H_MAX_AISLADA, _con)
    cumple_cortante, cumple_flexion = chk["corte"], chk["flexion"]
    Vup, phiVcp = chk["Vup"], chk["phiVcp"]
    # El símbolo se EVALÚA. Estaba escrito a mano como «≤», así que una zapata
    # que no daba imprimía «Vu 1635.5 ≤ φVc 1016.5 Tn» — una desigualdad falsa
    # en la memoria que se firma.
    mem.append(f"h = {h*100:.0f} cm (punz.: Vu {Vup:.1f} "
               f"{_CON_MOMENTO if Mx or My else ''}"
               f"{'≤' if Vup <= phiVcp else '>'} φVc {phiVcp:.1f} Tn)")
    if not cumple_cortante:
        mem.append(
            f"⚠ NO CUMPLE cortante con h = {H_MAX_AISLADA*100:.0f} cm, que es el "
            f"tope del dimensionador: la zapata aislada NO da para esta carga. "
            f"Pasar a zapata combinada, losa de cimentación o pilotes — no "
            f"seguir subiendo el peralte.")
    if not cumple_flexion:
        mem.append(f"{_NO_FLEXION} h = {h*100:.0f} cm.")

    prop_x, prop_y = chk["x"], chk["y"]
    As_x, As_y = prop_x["As"], prop_y["As"]
    if rect or prop_x["texto"] != prop_y["texto"]:
        mem.append(f"Acero: dir X (volado {lv_x:.2f} m, Mu = {Mu_x:.1f} Tn·m) {prop_x['texto']} · "
                   f"dir Y (volado {lv_y:.2f} m, Mu = {Mu_y:.1f} Tn·m) {prop_y['texto']} · contra el suelo las de "
                   f"{'X' if lv_x >= lv_y else 'Y'}")
    else:
        mem.append(f"Volado lv = {lv_x:.2f} m → Mu = {max(Mu_x, Mu_y):.1f} Tn·m → As = {As_x:.1f} → "
                   f"{prop_x['texto']} (ambos sentidos)")
    mem.append(_dice_anclaje(("X ", prop_x), ("Y ", prop_y))
               if prop_x["anclaje"]["forma"] != prop_y["anclaje"]["forma"]
               else _dice_anclaje(("", prop_x)))
    if rect:
        parejo = As_x if Bx < By else As_y
        pide = parejo * (beta + 1) / (2 * beta)
        mem.append(f"Franja central (C.15.4.4.2): en la dirección {'X' if Bx < By else 'Y'}, "
                   f"{parejo / beta:.1f} de {pide:.1f} cm² en los {min(Bx, By):.2f} m centrados "
                   f"en la columna y el resto a los lados; repartido parejo son {parejo:.1f} cm²")

    cumple_arranques, memo = _dice_union(arranques=chk["union"])
    mem += memo

    return {"tipo": "aislada", "B": Bx, "Bx": Bx, "By": By, "h": h,
            "sigma_n": round(sn, 2), "Az_req": round(Az, 3), "Wnu": round(wnu, 2),
            "Mu": round(max(Mu_x, Mu_y), 2), "As_cm2": As_x,
            "As_x": round(As_x, 2), "As_y": round(As_y, 2),
            "barras": prop_x["texto"], "barras_x": prop_x["texto"],
            "barras_y": prop_y["texto"],
            "anclaje_x": prop_x["anclaje"], "anclaje_y": prop_y["anclaje"],
            "smax": round(smax_dis, 3), "smin": pb["smin"], "ex": pb["ex"],
            "ey": pb["ey"], "sin_despegue": pb["sin_despegue"],
            "contacto": round(contacto, 3), "cumple_presion": cumple_presion,
            "cumple_cortante": cumple_cortante, "cumple_flexion": cumple_flexion,
            "arranques": chk["union"], "cumple_arranques": cumple_arranques,
            "cumple_todo": (cumple_presion and cumple_cortante and cumple_flexion
                            and cumple_arranques is not False),
            "memoria": mem, "combo": combo}


# ══════════════════════════════════════════════════════════════════════════════
# ZAPATA CONECTADA (viga de conexión) — método de la hoja de Jorge
# ══════════════════════════════════════════════════════════════════════════════

def _lados(t) -> tuple[float, float]:
    """(en X, en Y) [m] de una columna: un número es una cuadrada y un par, una rectangular."""
    lados = tuple(map(float, t)) if isinstance(t, (tuple, list)) else (float(t), float(t))
    if len(lados) != 2 or not all(0 < lado < math.inf for lado in lados):
        raise ValueError(f"Los lados de la columna van en metros, uno o dos (en X y en Y): {t}")
    return lados


_CON_MOMENTO = "con el momento (C.11.11.7) "
_NO_CABE = " ⚠ no cabe en una capa (C.7.6.1): agrandar sección o usar 2 capas"


def _ancho_des(ln: float) -> float:
    """Lado menor [m] de la viga de conexión en DES, con `ln` libres entre columnas
    (C.21.12.3.2)."""
    return min(ln / 20, 0.45)


def _seccion_viga(P1: float, L: float, ln: float, b_max: float = math.inf
                  ) -> tuple[float, float]:
    """(b, h) [m] de arranque de la viga de conexión: P1/(31·L) × L/7, los de la hoja. El
    ancho no pasa de `b_max` ni del alto, y no baja del que pide la DES."""
    h = _ceil5(L / 7, 0.40)
    return _ceil5(max(min(P1 / (31 * L), b_max, h), _ancho_des(ln)), 0.30), h


def _viga_que_sigue(v: dict, ln: float, b_dado: float | None = None,
                    h_dado: float | None = None) -> tuple[float, float] | None:
    """(b, h) para probar si la viga `v` no alcanza; None si alcanza o si ya no crece. Primero
    el alto, hasta 2b y ln/4 (C.21.5.1.2), y después el ancho, hasta quedar cuadrada. Los lados
    que vienen dados no se tocan."""
    b, h = v["b"], v["h"]
    if v["cumple_flexion"] and v["cumple_cortante"] and v["cabe"]:
        return None
    if not h_dado and (h < 2 * b or b_dado) and h + 0.05 <= ln / 4:
        return b, round(h + 0.05, 2)
    if not b_dado and b < h:
        return round(b + 0.05, 2), h
    return None


def _avisos_des(b: float, h: float, ln: float) -> list[str]:
    """Lo que le falta a la sección si la estructura es DES. Estas funciones no lo saben:
    avisan y no rechazan."""
    si, avisos = "⚠ Si la estructura es DES,", []
    if min(b, h) < _ancho_des(ln) - 1e-9:
        avisos.append(f"{si} el lado menor de la viga va de {_ancho_des(ln)*100:.0f} cm "
                      f"o más: luz libre/20 (C.21.12.3.2).")
    if _d_util(h, 2.54) > ln * 25:
        avisos.append(f"{si} el alto útil de la viga no pasa de {ln*25:.0f} cm: luz libre/4 "
                      f"(C.21.5.1.2).")
    return avisos


def _amarre(Aa: float | None, *Pu: float) -> float | None:
    """Fuerza axial [Tn] que tiene que resistir una viga entre zapatas (A.3.6.4.2): 0.25·Aa por
    la carga última de la columna que más tiene. None sin `Aa`."""
    if Aa is not None and not Aa >= 0:
        raise ValueError(f"Aa = {Aa}: va la aceleración de la Tabla A.2.3-2, como 0.25")
    return None if Aa is None else 0.25 * Aa * max(Pu)


def _dice_viga(momento: bool, Aa: float | None) -> list[str]:
    """Renglones de la memoria sobre lo que carga la viga además de la excentricidad."""
    return (["El momento de la columna del lindero lo aguantan enteros la zapata y la viga: no se "
             "sabe cuál de las dos lo toma."] if momento else []) + (
            ["Sin revisar: la fuerza axial de amarre de la viga (A.3.6.4.2). Falta Aa."]
            if Aa is None else []) + [
            "Sin revisar: que las barras de la viga desarrollen fy dentro de la columna del lindero "
            "(C.15.13.2). Acá se anclan dentro de la zapata (C.21.12.3.1)."]


def _anclaje_viga(barras: str, Xo: float, b_v: float, fc: float, fy: float) -> dict:
    """Las barras de arriba de la viga de conexión, de donde el momento es mayor (a `Xo` metros del
    lindero) hasta el borde: dentro de la zapata, como deja C.21.12.3.1. Llevan más de 30 cm de
    concreto debajo (1.3, C.12.2.4(a)), y al costado menos de los 6.5 cm que piden los ganchos
    para el 0.7 (C.12.5.3(a)). Largos en cm."""
    m = re.match(r"(\d+)Ø.*#(\d)", barras)
    if not m:                                             # no hay barras que alcancen
        return {"forma": "no alcanza", "hay": Xo * 100 - 7.5, "recta": math.inf, "gancho": math.inf}
    n, db = int(m[1]), _DB_CM[int(m[2])]
    borde = 4.0 + ESTRIBO_DE + db / 2
    cb = min(borde, (b_v * 100 - 2 * borde) / max(n - 1, 1) / 2)
    hay, recta = Xo * 100 - 7.5, 1.3 * flexion.desarrollo_recto(db, fc, fy, cb)
    gancho = flexion.desarrollo_con_gancho(db, fc, fy) / 0.7
    return {"forma": "rectas" if recta <= hay else "con gancho" if gancho <= hay else "no alcanza",
            "hay": hay, "recta": recta, "gancho": gancho}


def _viga_conexion(Pu: float, RNU: float, S1: float, wvu: float, t1: float, b_v: float,
                   h_v: float, fc: float, fy: float, lado: str = "S1", M: float = 0.0,
                   T: float | None = None) -> tuple[dict, list[str]]:
    """Viga de conexión con últimas: `Pu` baja en el eje de la columna del lindero, a t1/2 del
    borde, y la reacción RNU sube repartida en S1. `M` ≥ 0 es el momento de esa columna, que
    puede venir en los dos sentidos: RNU trae ya lo que le suma. `T` es la fuerza axial de
    `_amarre`, en los dos sentidos: su acero va mitad arriba y mitad abajo. Devuelve la viga y
    sus renglones; `lado` es el nombre de S1 en la memoria."""
    WNU = RNU / S1                                    # Tn/m bajo la zapata ext
    Xo = Pu / (WNU - wvu)                             # V=0 (desde el lindero)
    Mu_v = (WNU - wvu) * Xo ** 2 / 2 - Pu * (Xo - t1 / 2) - M   # < 0: tracción ARRIBA
    # con M al revés, en la cara de la columna (con esta RNU, que es la mayor)
    M_abajo = max(M + (WNU - wvu) * t1 ** 2 / 2 - Pu * t1 / 2, 0.0) if M else 0.0
    d_v = _d_util(h_v, 2.54)
    As_T = (T or 0.0) * 1000 / (PHI_FLEX * fy) / 2
    As_sup = _as_flexion(Mu_v, b_v * 100, d_v, fc, fy)
    As_min_v = flexion.as_minimo(b_v * 100, _d_util(h_v, 1.27), fc, fy)    # el mayor d: con #4
    # abajo, la mitad (C.21.5.2.2; la hoja: un tercio)
    As_inf = max(As_min_v, max(As_sup / 2, _as_flexion(M_abajo, b_v * 100, d_v, fc, fy)) + As_T)
    As_sup += As_T
    prop_sup, prop_inf = barras_viga(max(As_sup, As_min_v), As_inf, b_v * 100, n_max=24)
    cabe_v = prop_sup["cabe"] and prop_inf["cabe"]
    flexion_v = math.isfinite(As_sup) and cumple_cuantia_viga(
        prop_sup, prop_inf, b_v * 100, h_v * 100, d_v, fc, fy)
    memo = [f"RNU = {RNU:.2f} Tn{' con el momento de la columna' if M else ''} → "
            f"WNU = {WNU:.1f} Tn/m · Xo = {Xo:.2f} m {'≤' if Xo <= S1 else '> ⚠'} {lado}"
            + (f" · axial de amarre {T:.1f} Tn (A.3.6.4.2)" if T is not None else ""),
            f"Mu viga = {Mu_v:.1f} Tn·m (negativo → refuerzo principal "
            f"ARRIBA): As sup = {As_sup:.1f} cm² → {prop_sup['texto']} · "
            f"inf {prop_inf['texto']}"
            f"{'' if cabe_v else _NO_CABE}"]
    if not flexion_v:
        memo.append(f"{_NO_FLEXION} esa viga: agrandar la sección.")
    ancla = _anclaje_viga(prop_sup["texto"], Xo, b_v, fc, fy)
    memo.append(f"Barras de arriba hasta el lindero (C.12.1.1): " + (
        "rectas" if ancla["forma"] == "rectas" else
        f"{ancla['forma']}, desde donde el momento es mayor piden {ancla['recta']:.0f} cm rectas o "
        f"{ancla['gancho']:.0f} con gancho y hay {max(ancla['hay'], 0):.0f}"
        + (" ⚠ agrandar la zapata o usar barras más delgadas" if ancla["forma"] == "no alcanza" else "")))

    # Cortante en la cara interior de la zapata exterior → DISEÑO de estribos. Más cerca de la
    # columna puede ser mayor, pero ahí lo toma el ancho entero de la zapata (C.11.11.1.1), que
    # cada zapata revisa por su lado
    V2u = (WNU - wvu) * S1 - Pu
    Vc_v = _vc_uni(b_v * 100, d_v, fc)
    est_v = _estribos_cortante(abs(V2u), b_v * 100, d_v, fc, fy,
                               _db_min(prop_sup["texto"], prop_inf["texto"]),
                               max(prop_sup["n"], prop_inf["n"]))
    memo.append(f"Vu viga = {abs(V2u):.1f} Tn vs φVc = {PHI_CORTE*Vc_v:.1f} Tn · "
                f"Vs = {est_v['Vs']:.1f} Tn → estribos {est_v['texto']}"
                f"{'' if est_v['seccion_ok'] else ' ⚠ Vs alto: agrandar sección'}")
    return {"b": b_v, "h": h_v, "Mu": round(Mu_v, 2), "Xo": round(Xo, 3),
            "As_sup": As_sup, "barras_sup": prop_sup["texto"],
            "As_inf": round(As_inf, 2), "barras_inf": prop_inf["texto"],
            "T": T, "cabe": cabe_v, "anclaje": ancla,
            "cumple_flexion": flexion_v,
            "cumple_cortante": est_v["seccion_ok"],
            "Vu": round(abs(V2u), 2), "phiVc": round(PHI_CORTE * Vc_v, 2),
            "corte_ok": abs(V2u) <= PHI_CORTE * Vc_v, "barras_transv": est_v["texto"],
            "Vs": est_v["Vs"]}, memo


def _zapata_interior(nombre: str, PD2: float, PL2: float, combo: tuple, H_D: float, H_L: float,
                     M2x: float, M2y: float, t2: tuple[float, float], sn: float, sn_chk: float,
                     permite_despegue: bool, contacto_min: float, fc: float, fy: float,
                     union: dict | None, dH: float = 0.0, dHu: float = 0.0
                     ) -> tuple[dict, list[str]]:
    """Zapata cuadrada de la columna que sujeta la viga, de `t2` = (en X, en Y). La parrilla es
    igual en los dos sentidos, con el voladizo del lado corto.

    `H_D` y `H_L` = lo que la viga la levanta en servicio por la muerta y por la viva de la
    columna del lindero. Cualquiera de las vivas puede no estar (B.2.3.1): a la zapata le llega
    P2ef = P2 − H_D, y tiene que sujetar la viga con su carga muerta sola. `dH` y `dHu` = lo que
    mueve el momento del lindero, en servicio y mayorado, para los dos lados. Devuelve la zapata
    y sus renglones de la memoria."""
    tx, ty = t2
    D2 = PD2 - H_D                          # la muerta que le queda
    P2ef, P2uef, menor = D2 + PL2 + dH, _ultima(D2, PL2, combo)[0] + dHu, D2 + PL2 - H_L - dH
    # la viga levanta la columna: B2 queda en el mínimo para terminar la cuenta, pero no cumple
    levanta = min(D2 - H_L - dH, combo[0] * D2 - combo[1] * H_L - dHu) <= 0
    Az2 = P2ef / sn
    B2 = _ceil5(max(math.sqrt(max(Az2, 0.0)), max(t2) + 2 * VUELO_MIN), 1.00)
    pb2 = presion_biaxial(P2ef, M2x, M2y, B2, B2)

    def _ok2(b2v):                          # ¿cumple la zapata interior, con la mayor y la menor?
        return all(_presion_ok(p, M2x, M2y, b2v, b2v, sn_chk, permite_despegue, contacto_min)[0]
                   for p in {P2ef, menor})

    if M2x or M2y:                          # agranda B2 si el momento de columna despega
        _g2 = 0
        while not _ok2(B2) and B2 < LADO_MAX and _g2 < 200:
            B2 = round(B2 + 0.05, 2)
            pb2 = presion_biaxial(P2ef, M2x, M2y, B2, B2)
            _g2 += 1
    pe2 = (presion_biaxial_efectiva(P2ef, M2x, M2y, B2, B2)
           if (permite_despegue and (M2x or M2y) and P2ef > 0) else None)
    sin_despegue = pb2["sin_despegue"] and not levanta
    contacto2 = 0.0 if levanta else pe2["contacto"] if pe2 else float(sin_despegue)
    lv2 = (B2 - min(t2)) / 2
    f_u = P2uef / P2ef if P2ef > 0 else 0.0
    suelo = _plano_presion(P2uef, M2x * f_u, M2y * f_u, B2, B2)

    def _vuela(d: float) -> tuple[float, float]:      # el que más carga de los dos sentidos
        casos = [_voladizo(P2uef, suelo, (B2, B2), eje, t2[eje] / 2, d) for eje in (0, 1)]
        return max(M for M, _ in casos), max(V for _, V in casos)

    Mu2 = _vuela(0.0)[0]

    def _con(h_v: float) -> dict:
        abajo, arriba = _parrilla((Mu2, B2, lv2), (Mu2, B2, lv2), h_v, fc, fy)
        d = (abajo["d"] + arriba["d"]) / 200         # m: el punzonamiento corta las dos capas
        Vup = _vp_con_momento(P2uef - _bajo_columna(suelo, tx + d, ty + d), M2x * f_u, M2y * f_u,
                              tx, ty, d * 100)
        phiVcp = PHI_CORTE * flexion.vc_punzonamiento(200 * (tx + ty + 2 * d), d * 100, fc,
                                                      tx * 100, ty * 100)
        return {"capa": arriba, "Vup": Vup, "phiVcp": phiVcp, "flexion": arriba["permitida"],
                **_entra(union, h_v, abajo, arriba),
                "corte": (Vup <= phiVcp
                          and _vuela(arriba["d"])[1] <= PHI_CORTE * _vc_uni(B2 * 100, arriba["d"], fc))}

    h2, chk2 = _peralte(H_MIN_CONECTADA, H_MAX_CONECTADA, _con)
    cumple_h2, flexion_2, prop2 = chk2["corte"], chk2["flexion"], chk2["capa"]
    As2 = prop2["As"]
    memo = [f"{nombre}: P2ef = P2−H{'+ΔH por el momento' if dH else ''} = {P2ef:.1f} Tn (servicio) / "
            f"{P2uef:.1f} Tn (última), con H = {H_D:.1f} Tn que le quita la viga sin la viva del "
            f"lindero (B.2.3.1) → Az = {Az2:.3f} m² → "
            f"B×B = {B2:.2f}×{B2:.2f} · h = {h2*100:.0f} cm "
            f"(punz.: Vu {chk2['Vup']:.1f} "
            f"{_CON_MOMENTO if M2x or M2y else ''}"
            f"{'≤' if chk2['Vup'] <= chk2['phiVcp'] else '>'} "
            f"φVc {chk2['phiVcp']:.1f} Tn) · "
            f"As = {As2:.1f} → {prop2['texto']} (ambos sentidos)"]
    presion_2 = _ok2(B2) and not levanta
    if levanta:
        memo.append(f"⚠ {nombre} NO CUMPLE: la viga levanta esa columna, que sin su viva no pesa lo "
                    f"que hace falta para sujetarla. Revisar tipología (combinada, losa o pilotes).")
    elif not presion_2:
        memo.append(f"⚠ {nombre} {_NO_PRESION}")
    if not cumple_h2:
        memo.append(f"⚠ {nombre} NO CUMPLE cortante con h = {H_MAX_CONECTADA*100:.0f} cm "
                    f"(tope del dimensionador) — revisar tipología.")
    if not flexion_2:
        memo.append(f"{nombre}: {_NO_FLEXION} h = {h2*100:.0f} cm.")
    memo.append(f"{nombre}: " + _dice_anclaje(("", prop2)))
    return {"B": B2, "h": h2, "P2ef": round(P2ef, 2),
            "P2uef": round(P2uef, 2), "Az_req": round(Az2, 3),
            "Mu": round(Mu2, 2), "As": As2, "barras": prop2["texto"],
            "anclaje": prop2["anclaje"], "arranques": chk2["union"],
            "sin_despegue": sin_despegue, "cumple_presion": presion_2,
            "cumple_cortante": cumple_h2, "cumple_flexion": flexion_2,
            "contacto": round(contacto2, 3)}, memo


def _cumple_todo(r: dict, *vigas) -> bool:
    """Los chequeos de la zapata, que no se monte sobre la vecina y que las barras de cada viga
    entren en una capa y se puedan anclar en el lindero."""
    return (r["cumple_presion"] and r["cumple_cortante"] and r["cumple_flexion"]
            and r["cumple_arranques"] is not False and r["solape"] == 0
            and all(v["cabe"] and v["anclaje"]["forma"] != "no alcanza" for v in vigas))


def zapata_conectada(PD1: float, PL1: float, PD2: float, PL2: float,
                     L: float, t1: float | tuple[float, float],
                     t2: float | tuple[float, float],
                     sigma_t: float, hf: float, gamma_m: float,
                     fc: float = 210.0, fy: float = 4200.0,
                     combo: tuple = COMBO_NSR10, s_piso: float = 0.4,
                     S1: float | None = None,
                     b_viga: float | None = None,
                     h_viga: float | None = None,
                     M1x: float = 0.0, M1y: float = 0.0,
                     M2x: float = 0.0, M2y: float = 0.0,
                     factor_sismo: float = 1.0, permite_despegue: bool = False,
                     contacto_min: float = 0.5, eje_t1: str = "x",
                     arranques1: tuple[int, int] | None = None,
                     arranques2: tuple[int, int] | None = None,
                     Aa: float | None = None) -> dict:
    """
    Zapata conectada: columna EXTERIOR (1, medianera en el lindero) + columna
    INTERIOR (2) unidas por viga de conexión. Cargas de servicio en Tn,
    L = distancia entre ejes de columnas (m), t1/t2 = lado de columna (m), o los dos
    lados, (en X, en Y).

    M1x,M1y / M2x,M2y = momentos de servicio de la columna exterior / interior
    (Tn·m). Si se dan, cada zapata se CHEQUEA por presión biaxial y se agranda
    si se despegaría (σmin<0). El de la exterior a lo largo de la viga puede
    irse por la zapata o por la viga, que es más rígida: las dos lo aguantan
    entero, en los dos sentidos, y la interior recibe o pierde M/brazo. Con M=0
    y sin `Aa` el resultado es el del método validado contra la hoja.

    `Aa` = la de la Tabla A.2.3-2: con ella la viga resiste además la fuerza
    axial de amarre (A.3.6.4.2).

    De la zapata exterior, S1 va a lo largo de la viga, desde el lindero, y T1 a lo largo
    del lindero. `eje_t1` = eje global de la viga, 'x' o 'y': dice cuál de los dos lados
    toma cada momento. La viga va fundida con la zapata en todo S1: la columna punzona con
    su propia carga, menos el suelo que tiene debajo, y lo que la reacción tiene de más se
    lo lleva la viga. Si la viga llega
    al pedestal, por encima de la zapata, todo RNU baja por la columna y hace falta más h.
    Los momentos de la columna entran en ese punzonamiento (C.11.11.7): la viga ayudaría a
    repartirlos, pero su torsión no se revisa.

    `b_viga` y `h_viga` fijan un lado de la viga; el que no se da crece hasta que alcanza.
    `arranques1` y `arranques2` = barras de cada columna, como en `zapata_aislada`.
    """
    mem: list[str] = []
    flexion.revisar_numeros({"PD1": PD1, "PD2": PD2, "L": L, "M1x": M1x, "M1y": M1y,
                             "M2x": M2x, "M2y": M2y}, PL1=PL1, PL2=PL2)
    flexion.revisar_materiales(fc, fy)
    P1, P2 = PD1 + PL1, PD2 + PL2
    t2 = _lados(t2)
    # lados de cada columna a lo largo de la viga, y el de la exterior a lo largo del lindero
    (a1, l1), a2 = (_lados(t1), t2[0]) if eje_t1 == "x" else (_lados(t1)[::-1], t2[1])
    sn = _sigma_n(sigma_t, hf, gamma_m, s_piso, PD1, P1, PD2, P2)
    sn_chk = sn * factor_sismo                      # σn admisible (×factor bajo sismo)
    if L <= (a1 + a2) / 2:
        raise ValueError(_MUY_JUNTAS)
    P1c, P2u = _ultima(PD1, PL1, combo)[0], _ultima(PD2, PL2, combo)[0]     # las de cada columna
    mem.append(f"σn = {sn:.1f} Tn/m² · P1 = {P1:.1f} / P1u = {P1c:.1f} Tn · "
               f"P2 = {P2:.1f} / P2u = {P2u:.1f} Tn · {_dice_combo(combo)}")
    if a1 != l1:
        mem.append(f"Z.ext: columna de {a1:.2f}×{l1:.2f} m, a lo largo de la viga y del lindero")

    # ── 1. Zapata exterior: S1, T1 y equilibrio ΣM₂=0, según lo que pesa la viga ─
    s1_max = L + (a1 - a2) / 2                       # hasta la cara de la otra columna
    if S1 is None:
        S1 = _ceil5(max(math.sqrt(1.2 * P1 / sn / 2), a1))    # ~T1≈2·S1 (medianera)
        S1 = max(min(S1, round(math.floor(s1_max / 0.05 + 1e-6) * 0.05, 2)), a1)
    elif not a1 <= S1 <= s1_max:
        raise ValueError(f"S1 = {S1:g} m tiene que estar entre el ancho de la columna "
                         f"({a1:g}) y la cara de la otra columna ({s1_max:.2f})")
    Lv = L + a1 / 2                                   # lindero → eje C2
    # S1 va a lo largo de la viga: el brazo de RN es L − (S1/2 − a1/2). El momento que
    # la despega en esa dirección es My si la viga va en X, y Mx si va en Y.
    _m1x, _m1y = (M1x, M1y) if eje_t1 == "x" else (M1y, M1x)

    def _ok1(rn: float, s: float, t: float) -> bool:  # ¿cumple la zapata exterior?
        return _presion_ok(rn, _m1x, _m1y, s, t, sn_chk, permite_despegue, contacto_min)[0]

    def _exterior(wv: float) -> tuple[float, float, float]:
        """(S1, T1, RN) con una viga que pesa `wv`."""
        def _RN(s: float) -> float:                   # S1 cambia el brazo
            return (P1 * L + wv * Lv ** 2 / 2) / (L - (s / 2 - a1 / 2))

        s, rn = S1, _RN(S1)
        t = _ceil5(max(rn / sn / s, l1 + 2 * VUELO_MIN))
        if M1x or M1y:     # el momento puede despegar: agranda el lado que GOBIERNA y, si
            while not _ok1(rn, s, t):              # ese ya no puede, el otro
                crece_s, crece_t = s + 0.05 <= min(s1_max, LADO_MAX) + 1e-9, t < LADO_MAX
                if crece_s and (not crece_t or abs(_m1y) / s >= abs(_m1x) / t):
                    s = round(s + 0.05, 2)
                    rn = _RN(s)
                elif crece_t:
                    t = round(t + 0.05, 2)
                else:
                    break
        return s, t, rn

    # ── 2. Viga de conexión con últimas: crece hasta que alcanza ────────────
    ln = L - (a1 + a2) / 2
    M1, T = abs(_m1y), _amarre(Aa, P1c, P2u)          # el momento a lo largo de la viga
    b_v, h_v = _seccion_viga(P1, L, ln)
    seccion: tuple | None = (b_viga or b_v, h_viga or h_v)
    while seccion:
        b_v, h_v = seccion
        wv = b_v * h_v * GAMMA_CONCRETO               # Tn/m
        ancho, T1, RN = _exterior(wv)
        brazo = L - (ancho / 2 - a1 / 2)
        # 1.4D o 1.2D + 1.6L, la que más cargue la zapata: el peso de la viga también es muerta
        RNU, f_D = _ultima((PD1 * L + wv * Lv ** 2 / 2) / brazo, PL1 * L / brazo, combo)
        P1u, wvu = f_D * PD1 + combo[1] * PL1 * (f_D == combo[0]), f_D * wv
        M1u = M1 * P1u / P1 if P1 > 0 else 0.0
        viga, memo = _viga_conexion(P1u, RNU + M1u / brazo, ancho, wvu, a1, b_v, h_v, fc, fy,
                                    M=M1u, T=T)
        seccion = _viga_que_sigue(viga, ln, b_viga, h_viga)
    S1 = ancho
    Az1 = RN / sn
    mem.append(f"Viga de conexión: {b_v:.2f} × {h_v:.2f} m, desde P1/(31·L) × L/7 hasta que "
               f"alcanza · peso wv = {wv:.3f} Tn/m")
    mem += _avisos_des(b_v, h_v, ln)
    pb1 = presion_biaxial(RN, _m1x, _m1y, S1, T1)
    pe1 = (presion_biaxial_efectiva(RN, _m1x, _m1y, S1, T1)
           if (permite_despegue and (M1x or M1y)) else None)
    smax1 = pe1["smax"] if pe1 else pb1["smax"]
    contacto1 = pe1["contacto"] if pe1 else (1.0 if pb1["sin_despegue"] else 0.0)
    mem.append(f"ΣM₂=0: RN·{brazo:.3f} = P1·{L:g} + wv·{Lv:.2f}²/2 → "
               f"RN = {RN:.2f} Tn (> P1: la palanca carga más la zapata ext.)")
    mem.append(f"Az = RN/σn = {Az1:.3f} m² → usar T1×S1 = {T1:.2f}×{S1:.2f} m")
    if (M1x or M1y) and permite_despegue:
        mem.append(f"Z.ext sismo: σmax={smax1:.1f}/{sn_chk:.1f} · contacto "
                   f"{contacto1*100:.0f}% (despegue parcial admitido)")
    elif M1x or M1y:
        mem.append(f"Z.ext biaxial (M col {M1x:g}/{M1y:g} Tn·m): σmax="
                   f"{pb1['smax']:.1f}/{sn:.1f} "
                   f"{'sin despegue ✓' if pb1['sin_despegue'] else '⚠ DESPEGUE'}")
    presion_1 = _ok1(RN, S1, T1)
    if not presion_1:
        mem.append(f"⚠ Z.ext {_NO_PRESION}")
    if T1 > LADO_MAX:
        mem.append(f"⚠ Z.ext de {T1:.2f} m a lo largo del lindero: revisar tipología (combinada, "
                   f"losa o pilotes).")
    mem += memo + _dice_viga(M1 > 0, Aa)

    # ── 3. Zapata exterior: peralte y refuerzo (volado en dirección T1) ─────
    lv1 = T1 / 2 - l1 / 2
    f_u = P1u / P1 if P1 > 0 else 0.0
    # a lo largo del lindero vuela con la reacción de cuando la viga toma su momento, que es mayor
    R_T = RNU + M1u / brazo
    suelo_T = _plano_presion(R_T, _m1x * f_u, 0.0, S1, T1)

    Mu1 = _voladizo(R_T, suelo_T, (S1, T1), 1, l1 / 2)[0]
    union = _union(arranques1, P1c, (a1, l1), fc, fy)
    suelo1 = _plano_presion(RNU, _m1x * f_u, _m1y * f_u, S1, T1)

    def _con(h_v: float) -> dict:
        # a lo largo de T1, contra el suelo; a lo largo de S1, encima y con el mínimo
        en_T1, en_S1 = _parrilla((Mu1, S1, lv1), (0.0, T1, 0.0), h_v, fc, fy)
        d = (en_T1["d"] + en_S1["d"]) / 2             # el punzonamiento corta las dos capas
        x = a1 + en_S1["d"] / 100                     # a d de la columna, sobre la viga
        Vup, phiVcp = _punz_lindero(P1u + wvu * (a1 + d / 200), suelo1, (a1, l1), d,
                                    S1, T1, fc, M_S=_m1y * f_u, M_T=_m1x * f_u)
        c = {"Vut": _voladizo(R_T, suelo_T, (S1, T1), 1, l1 / 2, en_T1["d"])[1],
             "phiVct": PHI_CORTE * _vc_uni(S1 * 100, en_T1["d"], fc),
             "Vul": abs(P1u - (RNU / S1 - wvu) * x) if x < S1 else 0.0,
             "phiVcl": PHI_CORTE * _vc_uni(T1 * 100, en_S1["d"], fc),
             "Vup": Vup, "phiVcp": phiVcp}
        return {**c, "en_T1": en_T1, "en_S1": en_S1, "flexion": en_T1["permitida"],
                **_entra(union, h_v, en_T1, en_S1),
                "corte": all(c["Vu" + k] <= c["phiVc" + k] for k in "tlp")}

    h1, chk1 = _peralte(H_MIN_CONECTADA, H_MAX_CONECTADA, _con)
    con_M = " con su momento" if M1x or M1y else ""
    cumple_h1, flexion_1 = chk1["corte"], chk1["flexion"]
    prop1, prop1t = chk1["en_T1"], chk1["en_S1"]
    As1 = prop1["As"]
    mem.append(f"Z.ext: volado {lv1:.2f} m → Mu = {Mu1:.1f} Tn·m → h = {h1*100:.0f} cm ("
               + " · ".join(f"{n}: Vu {chk1['Vu' + k]:.1f} "
                            f"{'≤' if chk1['Vu' + k] <= chk1['phiVc' + k] else '>'} "
                            f"φVc {chk1['phiVc' + k]:.1f}"
                            for n, k in (("corte en T1", "t"), ("en S1", "l"),
                                         (f"punz. de borde{con_M}", "p")))
               + f" Tn) · As = {As1:.1f} → {prop1['texto']} a lo largo de T1, contra el suelo, "
               f"y {prop1t['texto']} encima, a lo largo de S1")
    if not cumple_h1:
        mem.append(f"⚠ Z.ext NO CUMPLE cortante con h = {H_MAX_CONECTADA*100:.0f} cm "
                   f"(tope del dimensionador) — revisar tipología.")
    if not flexion_1:
        mem.append(f"Z.ext: {_NO_FLEXION} h = {h1*100:.0f} cm.")
    mem.append("Z.ext: " + _dice_anclaje(("", prop1)))

    # ── 4. Zapata interior: lo que pesa menos lo que la viga la levanta ─────
    H_L = PL1 * (L / brazo - 1)                       # RN menos lo que baja por el lindero
    interior, memo = _zapata_interior(
        "Z.int", PD2, PL2, combo, RN - P1 - wv * Lv - H_L, H_L, M2x, M2y, t2, sn, sn_chk,
        permite_despegue, contacto_min, fc, fy, _union(arranques2, P2u, t2, fc, fy),
        M1 / brazo, M1u / brazo)
    cumple_arranques, pasos = _dice_union(arranques1=chk1["union"], arranques2=interior["arranques"])
    mem += memo + pasos
    solape = max(S1 - a1 / 2 + interior["B"] / 2 - L, 0.0)
    if solape > 1e-6:
        mem.append(f"⚠ Las zapatas se montan {solape:.2f} m: probar con S1 menor o pasar a "
                   f"zapata combinada (engine/zapata_combinada.py).")

    r = {
        "tipo": "conectada", "sigma_n": round(sn, 2), "combo": combo,
        "sin_despegue": pb1["sin_despegue"] and interior["sin_despegue"],
        "cumple_presion": presion_1 and interior["cumple_presion"],
        "cumple_cortante": (cumple_h1 and interior["cumple_cortante"]
                            and viga["cumple_cortante"]),
        "cumple_flexion": viga["cumple_flexion"] and flexion_1 and interior["cumple_flexion"],
        "cumple_arranques": cumple_arranques,
        "solape": round(solape, 2),
        "viga": viga,
        "exterior": {"T1": T1, "S1": S1, "h": h1, "RN": round(RN, 2),
                     "RNU": round(RNU, 2), "Az_req": round(Az1, 3),
                     "Mu": round(Mu1, 2), "As": As1,
                     "barras": prop1["texto"], "barras_transv": prop1t["texto"],
                     "anclaje": prop1["anclaje"], "arranques": chk1["union"],
                     "sin_despegue": pb1["sin_despegue"], "cumple_presion": presion_1,
                     "cumple_cortante": cumple_h1, "cumple_flexion": flexion_1,
                     "contacto": round(contacto1, 3)},
        "interior": interior,
        "memoria": mem,
    }
    r["cumple_todo"] = _cumple_todo(r, viga)
    return r


# ══════════════════════════════════════════════════════════════════════════════
# ZAPATA ESQUINERA (doble excéntrica) — columna en esquina, 2 vigas de conexión
# ══════════════════════════════════════════════════════════════════════════════

def _equilibrio_esquina(P: float, A: float, B: float, Lx: float, Ly: float,
                        t: tuple[float, float], wx: float, wy: float,
                        M: tuple[float, float] = (0.0, 0.0)) -> tuple[float, float, float]:
    """Equilibrio de la zapata de esquina A×B con sus dos vigas, de peso wx y wy (Tn/m), y la
    presión uniforme: la reacción R va en el centro de la zapata. Hx y Hy son la fuerza con
    que cada vecina sujeta su viga; W, el peso de la viga hasta el lindero.

        en X:      R·ex + Mx = Hx·Lx + Wx·(Lx/2 − tx/4)       ex = (A − tx)/2
        en Y:      R·ey + My = Hy·Ly + Wy·(Ly/2 − ty/4)       ey = (B − ty)/2
        vertical:  R = P + Wx + Wy + Hx + Hy

    `M` = (Mx, My), el momento de la columna que toma cada viga, en el sentido que carga más.

    Las dos vigas cargan la misma zapata: las excentricidades van juntas en R y ninguna
    dirección se puede resolver por su lado. Devuelve (R, Hx, Hy); infinitos si el centro de
    la zapata queda tan lejos de la columna que ninguna fuerza la equilibra."""
    tx, ty = t
    Wx, Wy = wx * (Lx + tx / 2), wy * (Ly + ty / 2)
    ex, ey = (A - tx) / 2, (B - ty) / 2
    palanca = 1 - ex / Lx - ey / Ly
    if palanca <= 1e-9:
        return math.inf, math.inf, math.inf
    R = (P + Wx * (0.5 + tx / (4 * Lx)) + Wy * (0.5 + ty / (4 * Ly)) + M[0] / Lx + M[1] / Ly) / palanca
    return (R, (R * ex + M[0] - Wx * (Lx / 2 - tx / 4)) / Lx,
            (R * ey + M[1] - Wy * (Ly / 2 - ty / 4)) / Ly)


def _punz_lindero(Pu: float, suelo, t, d: float, S: float, T: float, fc: float,
                  esquina: bool = False, M_S: float = 0.0, M_T: float = 0.0
                  ) -> tuple[float, float]:
    """(Vu, φVc) [Tn] de punzonamiento de una columna pegada al lindero, a d/2 de sus caras
    (C.11.11.1.2): tres caras y αs = 30, o dos y αs = 20 si está en la esquina. La zapata mide
    S desde el lindero y T a lo largo, y la columna, `t` = (en S, en T) o un número; `d` va en
    cm. No cuenta la viga.

    `suelo` = la presión última, el plano de `_plano_presion`. La columna está en el borde que el
    momento puede descargar (−S/2, y −T/2 en la esquina): se descuenta lo que empuja el suelo
    ahí, que es menos que la media.

    `M_S` y `M_T` [Tn·m] son los momentos últimos de la columna que flexionan a lo largo de S
    y de T. Su parte γv se suma como cortante que crece hacia las puntas de la sección
    (C.11.11.7), con las dos direcciones juntas; el que flexiona desde el lindero hacia adentro
    baja entero por flexión si Vu no pasa de 0.75·φVc, o de 0.5·φVc en la esquina
    (C.13.5.3.3(a)). El Vu que sale es la fuerza pareja que da el mismo esfuerzo."""
    tS, tT = _lados(t)
    a, b = tS + d / 200, tT + d / (200 if esquina else 100)
    # caras de la sección que quedan dentro de la zapata: (x, y, largo en x, largo en y)
    caras = [(min(a, S) / 2, y, min(a, S), 0.0)
             for y in ((b,) if esquina else (-b / 2, b / 2)) if b < T]
    if a < S:
        caras.append((a, min(b, T) / 2 if esquina else 0.0, 0.0, min(b, T)))
    bo = sum(lx + ly for *_, lx, ly in caras)
    if not bo:                                    # el perímetro cae fuera de la zapata
        return 0.0, 0.0
    phiVc = PHI_CORTE * flexion.vc_punzonamiento(
        bo * 100, d, fc, tS * 100, tT * 100, flexion.ALFA_S["esquina" if esquina else "borde"])
    y0 = -T / 2 if esquina else -min(b, T) / 2
    Vu = Pu - _empuja(suelo, -S / 2, min(a, S) - S / 2, y0, y0 + min(b, T))[0]
    if Vu <= (0.5 if esquina else 0.75) * phiVc:
        M_S, M_T = 0.0, 0.0 if esquina else M_T

    dm, lados = d / 100, (min(a, S), min(b, T))
    puntas = [(x + s * lx / 2, y + s * ly / 2) for x, y, lx, ly in caras for s in (-1, 1)]
    esfuerzo = [0.0] * len(puntas)
    for M, k in ((M_S, 0), (M_T, 1)):
        centro = sum(c[k] * (c[2] + c[3]) for c in caras) / bo
        J = sum(dm * c[2 + k] ** 3 / 12 + c[2 + k] * dm ** 3 / 12
                + (c[2] + c[3]) * dm * (c[k] - centro) ** 2 for c in caras)
        if J > 0:                                 # con una sola cara de frente no hay brazo
            gamma_v = 1 - 1 / (1 + 2 / 3 * math.sqrt(lados[k] / lados[1 - k]))
            esfuerzo = [e + gamma_v * abs(M) * abs(p[k] - centro) / J
                        for e, p in zip(esfuerzo, puntas, strict=True)]
    return Vu + max(esfuerzo) * bo * dm, phiVc


def zapata_esquinera(PD: float, PL: float,
                     PDx: float, PLx: float, Lx: float, t_x: float | tuple[float, float],
                     PDy: float, PLy: float, Ly: float, t_y: float | tuple[float, float],
                     t_esq: float | tuple[float, float], sigma_t: float, hf: float, gamma_m: float,
                     fc: float = 210.0, fy: float = 4200.0,
                     combo: tuple = COMBO_NSR10, s_piso: float = 0.4,
                     Mex: float = 0.0, Mey: float = 0.0,
                     Mxx: float = 0.0, Mxy: float = 0.0,
                     Myx: float = 0.0, Myy: float = 0.0,
                     factor_sismo: float = 1.0, permite_despegue: bool = False,
                     contacto_min: float = 0.5,
                     arranques_esq: tuple[int, int] | None = None,
                     arranques_x: tuple[int, int] | None = None,
                     arranques_y: tuple[int, int] | None = None,
                     Aa: float | None = None) -> dict:
    """Zapata ESQUINERA (doble excéntrica): columna en la esquina del lote, que no puede
    centrarse NI en X NI en Y. La centran DOS vigas de conexión, una hacia la columna vecina
    en X y otra hacia la vecina en Y.

    Modelo: presión uniforme, con la reacción en el centro de la zapata, y equilibrio de los
    tres cuerpos juntos (`_equilibrio_esquina`). Supone vigas rígidas. Cada viga toma todo el
    momento de su dirección, con lo que baja la otra viga sumado a la columna, y crece desde
    el ancho de la columna y L/7 de alto hasta que alcanza. La losa se diseña en cada
    dirección con el voladizo completo, de la columna al otro borde, sin repartir la carga
    entre las dos (lado seguro). Como vuela hacia un solo lado de cada viga, lleva además
    malla mínima arriba. La torsión de las vigas (C.11.5) no se revisa ni se cuenta con ella:
    la losa llega a las dos vigas doblándose por la diagonal, y para eso alcanza esa malla
    (líneas de rotura). Las vecinas reciben P2 − H.

    PD,PL          carga de servicio de la columna esquinera (Tn).
    PDx,PLx,Lx,t_x  vecina interior en X: carga, distancia entre ejes (m), lado (m).
    PDy,PLy,Ly,t_y  vecina interior en Y (ídem).
    t_esq           lado de la columna esquinera (m). Los tres, `t_esq`, `t_x` y `t_y`, pueden
                   ser los dos lados, (en X, en Y).
    Mex,Mey        momentos de servicio de la columna ESQUINERA (Tn·m); Mxx,Mxy los de la
                   vecina X; Myx,Myy los de la vecina Y. Chequean biaxialmente cada zapata.
                   Los de la esquinera los aguantan también las vigas, como en la conectada.
    arranques_esq, arranques_x, arranques_y: barras de cada columna, como en `zapata_aislada`.
    Aa             como en `zapata_conectada`.
    """
    flexion.revisar_numeros({"PD": PD, "PDx": PDx, "PDy": PDy, "Lx": Lx, "Ly": Ly, "Mex": Mex,
                             "Mey": Mey, "Mxx": Mxx, "Mxy": Mxy, "Myx": Myx, "Myy": Myy},
                            PL=PL, PLx=PLx, PLy=PLy)
    flexion.revisar_materiales(fc, fy)
    t, t_x, t_y = _lados(t_esq), _lados(t_x), _lados(t_y)
    sn = _sigma_n(sigma_t, hf, gamma_m, s_piso, PD, PD + PL, PDx, PDx + PLx, PDy, PDy + PLy)
    sn_chk = sn * factor_sismo
    P, Pc = PD + PL, _ultima(PD, PL, combo)[0]
    M = (abs(Mey), abs(Mex))                          # lo que flexiona a lo largo de cada viga
    T = [_amarre(Aa, Pc, _ultima(D2, L2, combo)[0]) for D2, L2 in ((PDx, PLx), (PDy, PLy))]
    luces, lados_v = (Lx, Ly), [Lx + t[0] / 2, Ly + t[1] / 2]

    def _uso(A: float, B: float) -> float:
        """Lo que falta para que pase la presión: ≤ 1 cumple."""
        R = _equilibrio_esquina(P, A, B, Lx, Ly, t, *w)[0]
        uso = R / (A * B) / sn
        if (Mex or Mey) and uso < math.inf:
            _, p = _presion_ok(R, Mex, Mey, A, B, sn_chk, permite_despegue, contacto_min)
            if permite_despegue and not p["contacto"]:     # vuelca: que siga creciendo
                return 1e6 * (p["ex"] / A + p["ey"] / B)
            uso = max(uso, p["smax"] / sn_chk,
                      contacto_min / p["contacto"] if permite_despegue
                      else 6 * (p["ex"] / A + p["ey"] / B))
        return uso

    # van sobre el lindero: arrancan del ancho de la columna, no del de la hoja. El de la viga
    # en X es el lado de la columna en Y, y al revés
    libres = (Lx - (t[0] + t_x[0]) / 2, Ly - (t[1] + t_y[1]) / 2)
    if min(libres) <= 0:
        raise ValueError(_MUY_JUNTAS)
    vigas = [_seccion_viga(P, L, ln, b_max=ancho)
             for L, ln, ancho in zip(luces, libres, t[::-1], strict=True)]
    A, B = (_ceil5(ti + VUELO_MIN, 0.80) for ti in t)
    if _equilibrio_esquina(P, A, B, Lx, Ly, t, 0, 0)[0] == math.inf:
        raise ValueError(_MUY_JUNTAS)
    while True:
        w = [b * h * GAMMA_CONCRETO for b, h in vigas]
        uso, sin_mejora = _uso(A, B), 0
        mejor = uso, A, B
        while uso > 1:                    # agranda el lado que más alivia
            lados = [(a, b) for a, b in ((round(A + 0.05, 2), B), (A, round(B + 0.05, 2)))
                     if max(a, b) <= LADO_MAX]
            # más zapata es más palanca, y puede dejar de aliviar. Espera medio metro: con
            # despegue parcial la presión no baja parejo y un paso peor no dice nada
            if not lados or sin_mejora == 10:
                uso, A, B = mejor
                break
            uso, A, B = min((_uso(a, b), a, b) for a, b in lados)
            sin_mejora = 0 if uso < mejor[0] else sin_mejora + 1
            mejor = min(mejor, (uso, A, B))
        R, *H = _equilibrio_esquina(P, A, B, Lx, Ly, t, *w)
        R_D, *H_D = _equilibrio_esquina(PD, A, B, Lx, Ly, t, *w)       # sin la viva de la esquina
        # 1.4D o 1.2D + 1.6L, la que más cargue la zapata: el peso de las vigas también es muerta
        f_D = _ultima(R_D, R - R_D, combo)[1]
        Pu, wu = f_D * PD + combo[1] * PL * (f_D == combo[0]), [f_D * wi for wi in w]
        Mu = tuple(m * Pu / P if P > 0 else 0.0 for m in M)
        Ru, *Hu = _equilibrio_esquina(Pu, A, B, Lx, Ly, t, *wu)
        _, *H_M = _equilibrio_esquina(P, A, B, Lx, Ly, t, *w, M)       # si las vigas toman el momento
        Ru_M, *Hu_M = _equilibrio_esquina(Pu, A, B, Lx, Ly, t, *wu, Mu)
        # en el eje de la columna baja también lo que trae la otra viga: su peso y su H
        disenos = [_viga_conexion(Pu + Hu_M[1 - i] + wu[1 - i] * lados_v[1 - i], Ru_M, (A, B)[i],
                                  wu[i], t[i], *vigas[i], fc, fy, ("Lx", "Ly")[i], Mu[i], T[i])
                   for i in (0, 1)]
        siguen = [_viga_que_sigue(v, ln) for (v, _), ln in zip(disenos, libres, strict=True)]
        if not any(siguen):
            break
        vigas = [nueva or b_h for nueva, b_h in zip(siguen, vigas, strict=True)]
    (viga_x, memo_x), (viga_y, memo_y) = disenos

    presion = uso <= 1
    est = _presion_ok(R, Mex, Mey, A, B, sn_chk, permite_despegue, contacto_min)[1]
    contacto = est.get("contacto", float(est.get("sin_despegue", True)))
    sin_despegue = presion_biaxial(R, Mex, Mey, A, B)["sin_despegue"]

    # Losa: voladizo completo en cada dirección (la columna está en la esquina)
    vx, vy = A - t[0], B - t[1]
    f_u = Pu / P if P > 0 else 0.0
    union = _union(arranques_esq, Pc, t, fc, fy)
    suelo = _plano_presion(Ru, Mex * f_u, Mey * f_u, A, B)
    # el momento lo aguanta entero la zapata, o las vigas, y entonces la reacción es mayor
    suelos = ((Ru, suelo), (Ru_M, _plano_presion(Ru_M, 0.0, 0.0, A, B)))

    def _vuela(eje: int, d: float) -> tuple[float, float]:
        casos = [_voladizo(P, s, (A, B), eje, t[eje] - (A, B)[eje] / 2, d) for P, s in suelos]
        return max(M for M, _ in casos), max(V for _, V in casos)

    Mu_x, Mu_y = _vuela(0, 0.0)[0], _vuela(1, 0.0)[0]

    def _losa(h_: float) -> dict:
        x, y = _parrilla((Mu_x, B, vx), (Mu_y, A, vy), h_, fc, fy)
        d = (x["d"] + y["d"]) / 2                     # el punzonamiento corta las dos capas
        encima = sum(wi * (ti + d / 200) for wi, ti in zip(wu, t, strict=True))
        Vup, phiVcp = _punz_lindero(Pu + encima, suelo, t, d, A, B, fc,
                                    esquina=True, M_S=Mey * f_u, M_T=Mex * f_u)
        c = {"Vux": _vuela(0, x["d"])[1],
             "phiVcx": PHI_CORTE * _vc_uni(B * 100, x["d"], fc),
             "Vuy": _vuela(1, y["d"])[1],
             "phiVcy": PHI_CORTE * _vc_uni(A * 100, y["d"], fc),
             "Vup": Vup, "phiVcp": phiVcp}
        return {**c, "x": x, "y": y, "flexion": x["permitida"] and y["permitida"],
                **_entra(union, h_, x, y),
                "corte": all(c["Vu" + k] <= c["phiVc" + k] for k in "xyp")}

    h_z, chk = _peralte(H_MIN_CONECTADA, H_MAX_CONECTADA, _losa)
    corte_z = chk["corte"]
    As_x, As_y = chk["x"]["As"], chk["y"]["As"]
    barras_x, barras_y = chk["x"]["texto"], chk["y"]["texto"]
    sup_x, sup_y = (_capa(0.0, s, h_z, fc, fy)["texto"] for s in (B, A))

    mem = [
        "ESQUINERA (doble excéntrica): columna en la esquina, centrada por DOS vigas de "
        "conexión. Presión uniforme, con la reacción en el centro de la zapata (vigas rígidas).",
        f"σn = {sn:.1f} Tn/m² · P esquina = {P:.1f} / Pu = {Pc:.1f} Tn · {_dice_combo(combo)}",
        f"Zapata {A:.2f}×{B:.2f} m (X×Y): ex = {vx / 2:.3f} · ey = {vy / 2:.3f} m → "
        f"1 − ex/Lx − ey/Ly = {1 - vx / 2 / Lx - vy / 2 / Ly:.3f} → R = {R:.1f} Tn "
        f"(P, vigas y lo que sujetan las vecinas: {H[0]:.1f} en X, {H[1]:.1f} en Y) → "
        f"σmax = {est['smax']:.1f} {'≤' if presion else '⚠ no pasa'} "
        f"{sn_chk if Mex or Mey else sn:.1f} Tn/m²",
    ]
    if not presion:
        mem.append("⚠ Zapata NO CUMPLE presión: ni agrandándola pasa, porque su centro se aleja "
                   "de la columna. Revisar tipología (combinada, losa o pilotes).")
    for eje, L, v, memo in (("X", Lx, viga_x, memo_x), ("Y", Ly, viga_y, memo_y)):
        mem.append(f"Dirección {eje} (L={L:g} m): viga {v['b']*100:.0f}×{v['h']*100:.0f} cm · "
                   + " · ".join(memo))
    mem += _dice_viga(any(M), Aa)
    mem.append(
        f"Losa h = {h_z*100:.0f} cm, voladizos {vx:.2f} y {vy:.2f} m · "
        + " · ".join(f"{n}: Vu {chk['Vu' + k]:.1f} "
                     f"{'≤' if chk['Vu' + k] <= chk['phiVc' + k] else '>'} "
                     f"φVc {chk['phiVc' + k]:.1f} Tn"
                     for n, k in (("corte X", "x"), ("corte Y", "y"), (
                         f"punz. de esquina{' con su momento' if Mex or Mey else ''}", "p")))
        + f" · acero abajo X {barras_x} · Y {barras_y}, contra el suelo las de "
        f"{'X' if vx >= vy else 'Y'} · arriba, mínimo, X {sup_x} · Y {sup_y}")
    if not corte_z:
        mem.append(f"⚠ Losa NO CUMPLE cortante con h = {H_MAX_CONECTADA*100:.0f} cm "
                   f"(tope del dimensionador) — revisar tipología.")
    if not chk["flexion"]:
        mem.append(f"Losa: {_NO_FLEXION} h = {h_z*100:.0f} cm.")
    mem.append("Losa: " + _dice_anclaje(("X ", chk["x"]), ("Y ", chk["y"])))
    vecinas, solape = [], 0.0
    for i, (eje, Pd2, Pl2, M2x, M2y, t2, barras) in enumerate((
            ("X", PDx, PLx, Mxx, Mxy, t_x, arranques_x), ("Y", PDy, PLy, Myx, Myy, t_y, arranques_y))):
        z, memo = _zapata_interior(f"Vecina {eje}", Pd2, Pl2, combo, H_D[i], H[i] - H_D[i],
                                   M2x, M2y, t2, sn, sn_chk, permite_despegue, contacto_min, fc, fy,
                                   _union(barras, _ultima(Pd2, Pl2, combo)[0], t2, fc, fy),
                                   H_M[i] - H[i], Hu_M[i] - Hu[i])
        vecinas.append(z)
        mem += memo
        monta = (A, B)[i] - t[i] / 2 + z["B"] / 2 - luces[i]
        if monta > 1e-6:
            mem.append(f"⚠ La zapata de la esquina y la vecina {eje} se montan {monta:.2f} m: "
                       f"pasar a zapata combinada o losa.")
            solape = max(solape, monta)
    interior_x, interior_y = vecinas
    piezas = (viga_x, viga_y, interior_x, interior_y)
    cumple_arranques, memo = _dice_union(arranques_esq=chk["union"], arranques_x=interior_x["arranques"],
                                         arranques_y=interior_y["arranques"])
    mem += memo
    r = {
        "tipo": "esquinera", "sigma_n": round(sn, 2), "combo": combo,
        "sin_despegue": (sin_despegue and interior_x["sin_despegue"]
                         and interior_y["sin_despegue"]),
        "cumple_presion": (presion and interior_x["cumple_presion"]
                           and interior_y["cumple_presion"]),
        "cumple_cortante": corte_z and all(p["cumple_cortante"] for p in piezas),
        "cumple_flexion": chk["flexion"] and all(p["cumple_flexion"] for p in piezas),
        "cumple_arranques": cumple_arranques,
        "solape": round(solape, 2),
        "esquinera": {"Lx": A, "Ly": B, "h": h_z, "RN": round(R, 2), "RNU": round(Ru, 2),
                      "As_x": round(As_x, 2), "As_y": round(As_y, 2),
                      "barras_x": barras_x, "barras_y": barras_y,
                      "anclaje_x": chk["x"]["anclaje"], "anclaje_y": chk["y"]["anclaje"],
                      "arranques": chk["union"],
                      "barras_sup_x": sup_x, "barras_sup_y": sup_y,
                      "sin_despegue": sin_despegue, "cumple_presion": presion,
                      "cumple_cortante": corte_z, "cumple_flexion": chk["flexion"],
                      "contacto": round(contacto, 3)},
        "viga_x": viga_x, "viga_y": viga_y,
        "interior_x": interior_x, "interior_y": interior_y,
        "memoria": mem,
    }
    r["cumple_todo"] = _cumple_todo(r, viga_x, viga_y)
    return r


def solapes_zapatas(proyecto, tol=0.15):
    """Detecta zapatas que SE SOLAPAN en planta (solape ≥ `tol` en AMBOS ejes). Es una señal de
    DISEÑO: esas columnas quedaron tan juntas para zapatas tan grandes que no caben aisladas →
    deben ir como zapata COMBINADA / mat (no aisladas). El plano 2D dibuja las zapatas como las
    diseñó la suite y NO atrapa este choque; este chequeo sí (lo destapa el modelo 3D). PURO.
    Devuelve clusters de nudos solapados [['A','B','C'], ...] (vacío si ninguno).
    La aislada y la interior van centradas en su columna; la exterior de la conectada y la
    esquinera, corridas desde el lindero hacia sus vecinas."""
    cim = (proyecto.get("cimentacion") or {})
    coords = {str(r.get("nudo")): (float(r.get("x", 0.0)), float(r.get("y", 0.0)))
              for r in (cim.get("reacciones") or [])}
    t_col = secciones.dims_m((proyecto.get("geometria", {}).get("secciones", {}) or {}).get("col"),
                             default=(0.40, 0.40))                  # de la columna, en X y en Y
    huellas = {}                                  # nodo -> (cx, cy, Bx, By)
    propios = set()                               # nodos con zapata propia, no la de una viga

    def _set(nodo, cx, cy, Bx, By, propio):
        if not (nodo and Bx and By):
            return
        if propio:
            propios.add(nodo)
        elif nodo in huellas:                     # manda la propia; entre dos vigas, la mayor
            _, _, bx0, by0 = huellas[nodo]
            if nodo in propios or float(Bx) * float(By) <= bx0 * by0:
                return
        huellas[nodo] = (cx, cy, float(Bx), float(By))

    def _cent(nodo, Bx, By, propio):              # dado centrado en el nudo
        c = coords.get(nodo)
        if c:
            _set(nodo, c[0], c[1], Bx, By, propio)

    def _lindero(nodo, vecina_x, vecina_y, Bx, By):
        """La columna queda en el borde y la zapata se corre hacia la vecina de cada dirección;
        sin vecina, centrada."""
        c = coords.get(nodo)
        if not (c and Bx and By):
            return
        centro = []
        for i, (vecina, lado) in enumerate(((vecina_x, Bx), (vecina_y, By))):
            v = coords.get(vecina)
            centro.append(c[i] + (math.copysign((lado - t_col[i]) / 2, v[i] - c[i]) if v else 0.0))
        _set(nodo, *centro, Bx, By, True)

    def _med(n_ext, n_int, T1, S1):               # S1 a lo largo de la viga, T1 del lindero
        ce, ci = coords.get(n_ext), coords.get(n_int)
        if ce and ci and abs(ci[1] - ce[1]) > abs(ci[0] - ce[0]):     # viga en Y
            _lindero(n_ext, None, n_int, T1, S1)
        else:
            _lindero(n_ext, n_int, None, S1, T1)

    def _C(nud, i):
        return str(nud[i]) if i < len(nud) else None

    zaps = cim.get("zapatas") or []
    for z in zaps:                                # 1ª pasada: dados propios
        r = z.get("resultado") or {}
        t = z.get("tipo", "aislada")
        nud = z.get("nudos") or []
        if t == "aislada":
            _cent(_C(nud, 0), r.get("Bx", r.get("B")), r.get("By", r.get("B")), True)
        elif t == "conectada":
            ext = r.get("exterior", {})
            _med(_C(nud, 0), _C(nud, 1), ext.get("T1"), ext.get("S1"))
        elif t == "esquinera":
            esq = r.get("esquinera", {})
            _lindero(_C(nud, 0), _C(nud, 1), _C(nud, 2), esq.get("Lx"), esq.get("Ly"))
    for z in zaps:                                # 2ª pasada: dados interiores (si el nudo no tiene)
        r = z.get("resultado") or {}
        t = z.get("tipo", "aislada")
        nud = z.get("nudos") or []
        if t == "conectada":
            ina = r.get("interior", {})
            _cent(_C(nud, 1), ina.get("B"), ina.get("B"), False)
        elif t == "esquinera":
            ix, iy = r.get("interior_x", {}), r.get("interior_y", {})
            _cent(_C(nud, 1), ix.get("B"), ix.get("B"), False)
            _cent(_C(nud, 2), iy.get("B"), iy.get("B"), False)

    nodos = list(huellas)
    n = len(nodos)
    padre = list(range(n))

    def find(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    def rect(nodo):
        cx, cy, Bx, By = huellas[nodo]
        return cx - Bx / 2, cy - By / 2, cx + Bx / 2, cy + By / 2

    hay = False
    for i in range(n):
        ax0, ay0, ax1, ay1 = rect(nodos[i])
        for j in range(i + 1, n):
            bx0, by0, bx1, by1 = rect(nodos[j])
            if min(ax1, bx1) - max(ax0, bx0) > tol and min(ay1, by1) - max(ay0, by0) > tol:
                padre[find(i)] = find(j)
                hay = True
    if not hay:
        return []
    grupos = {}
    for i in range(n):
        grupos.setdefault(find(i), []).append(nodos[i])
    return [sorted(g) for g in grupos.values() if len(g) > 1]


def amarre_pares(proyecto):
    """Pares de columnas ADYACENTES en la grilla (misma línea X o Y, consecutivas) que deben
    llevar VIGA DE AMARRE de cimentación — NSR-10 A.3.6.4.2 / H.4.7: en zona sísmica TODAS las
    zapatas se amarran para que la cimentación trabaje como una sola y reparta el sismo. EXCLUYE
    los pares que YA tienen viga de conexión (conectada/esquinera), para no duplicar. PURO.
    Devuelve [(na, nb), ...] (nudos)."""
    from collections import defaultdict
    cim = proyecto.get("cimentacion") or {}
    coords = {str(r.get("nudo")): (round(float(r.get("x", 0.0)), 3), round(float(r.get("y", 0.0)), 3))
              for r in (cim.get("reacciones") or [])}
    ya = set()                                    # pares ya unidos por viga de conexión
    for z in cim.get("zapatas") or []:
        nud = [str(x) for x in (z.get("nudos") or [])]
        if z.get("tipo") == "conectada" and len(nud) >= 2:
            ya.add(frozenset(nud[:2]))
        elif z.get("tipo") == "esquinera" and len(nud) >= 3:
            ya.add(frozenset([nud[0], nud[1]]))
            ya.add(frozenset([nud[0], nud[2]]))
    porX, porY = defaultdict(list), defaultdict(list)
    for n, (x, y) in coords.items():
        porX[x].append((y, n))                    # misma columna (X) → consecutivos en Y
        porY[y].append((x, n))                    # misma fila (Y) → consecutivos en X
    pares, vistos, out = [], set(), []
    for lst in list(porX.values()) + list(porY.values()):
        lst.sort()
        for (_a1, n1), (_a2, n2) in zip(lst, lst[1:]):
            pares.append((n1, n2))
    for a, b in pares:
        k = frozenset([a, b])
        if k in ya or k in vistos:
            continue
        vistos.add(k)
        out.append((a, b))
    return out
