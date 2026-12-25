"""
engine/nudos.py — Nudo viga-columna y cortante de la columna por CAPACIDAD (NSR-10 C.21).

El despiece arma la viga por un lado y la columna por otro. Acá se mira el nudo donde se
juntan, con las barras que quedaron puestas:
  · Columna fuerte, viga débil: ΣMnc ≥ 1.2·ΣMnb en los dos sentidos del sismo (C.21.6.2.2 en
    DES, C.21.3.6.2 en DMO), con el Pu que deja más floja a la columna.
  · Cortante del nudo, en DES: las barras de las vigas a 1.25·fy (C.21.7.2.1) contra
    φ·γ·√f'c·Aj, con γ = 1.7, 1.2 o 1.0 (C.21.7.4.1, Decreto 092 de 2011) y φ = 0.85 (C.9.3.4).
  · Las barras de la viga en el nudo, en DES: si pasan, 20 diámetros de columna (C.21.7.2.3);
    si terminan ahí, el gancho de la ecuación C.21-9.
  · Cortante de la columna con los momentos de sus dos extremos: los probables en DES
    (C.21.6.5) y los nominales en DMO (C.21.3.3.2).

  · Los estribos de la columna dentro del nudo, y lo que pesan (C.21.7.3 y C.11.10).

Las revisiones miran una dirección por llamada.

Puro. kN, m, kN·m y MPa; secciones y barras en cm, acero en cm².
"""
from __future__ import annotations

import math
import re

from engine.cortante_viga import (PHI_V, PHI_V_FRAGIL, es_nivel_des, raiz_fc_mpa, vn_necesario,
                                  vs_maximo)
from engine.despiece import (BARRAS, DB_CM, ESTRIBOS, NOMBRE_ESTRIBO, NUM_BARRA, _dims_cm,
                             _floor_cm, _largo_m, estribos_columna)
from engine.flexion import ECU, KGCM2_POR_MPA, beta1, revisar_materiales, revisar_numeros

ES_MPA = 200_000.0         # C.8.5.2
PHI_NUDO = 0.85            # C.9.3.4(c)
RAZON_MINIMA = 1.2         # ecuación C.21-4
FY_PROBABLE = 1.25         # C.21.7.2.1 y la definición de Mpr (C.2.1)
REC_COLUMNA_CM = 4.0       # al estribo, el mismo de `despiece`
CENTRO_VIGA_CM = 6.0       # de la cara de la viga al centro de su acero, el mismo de `despiece`
BARRA = {NUM_BARRA[nombre]: (area, DB_CM[nombre]) for nombre, area in BARRAS}     # cm², cm


# ── Resistencia a flexión con carga axial (C.10.2) ──────────────────────────
def _fuerzas(c: float, franjas, capas, fc: float, fyk: float) -> tuple[float, float]:
    """(P, M) en kN y kN·m con el eje neutro a `c` m de la cara comprimida."""
    h = sum(alto for _, alto in franjas)
    a = beta1(fc * KGCM2_POR_MPA) * c
    y = P = M = 0.0
    for ancho, alto in franjas:
        comprimido = min(max(a - y, 0.0), alto)
        C = 0.85 * fc * 1000 * ancho * comprimido
        P, M, y = P + C, M + C * (h / 2 - y - comprimido / 2), y + alto
    for dist, As in capas:
        fs = max(-fyk, min(fyk, ES_MPA * ECU * (1 - dist / c)))
        F = (fs - (0.85 * fc if dist < a else 0.0)) * As / 10     # el concreto que ocupa la barra
        P, M = P + F, M + F * (h / 2 - dist)
    return P, M


def _eje_neutro(P_kN: float, franjas, capas, fc: float, fyk: float) -> float:
    """El `c` que equilibra `P_kN`. ValueError si la sección no aguanta esa carga axial."""
    h = sum(alto for _, alto in franjas)
    abajo, arriba = 1e-9 * h, 1e4 * h
    Pmin, Pmax = (_fuerzas(c, franjas, capas, fc, fyk)[0] for c in (abajo, arriba))
    if not Pmin - 1e-3 <= P_kN <= Pmax + 1e-3:
        raise ValueError(f"La sección aguanta entre {Pmin:.0f} y {Pmax:.0f} kN de carga axial, "
                         f"no {P_kN:g}.")
    for _ in range(70):
        c = math.sqrt(abajo * arriba)
        if _fuerzas(c, franjas, capas, fc, fyk)[0] < P_kN:
            abajo = c
        else:
            arriba = c
    return arriba


def momento_nominal(P_kN: float, franjas: list[tuple[float, float]],
                    capas: list[tuple[float, float]], fc: float, fy: float,
                    factor_fy: float = 1.0) -> float:
    """Momento (kN·m, a media altura) que resiste una sección con la carga axial `P_kN`
    (compresión positiva), con φ = 1 y las hipótesis de C.10.2.
    `franjas` = [(ancho, alto), …] en m, desde la cara comprimida; `capas` = [(distancia a esa
    cara en m, As en cm²), …]. Con `factor_fy` = 1.25 sale el momento probable."""
    revisar_materiales(fc, fy, "MPa")
    c = _eje_neutro(P_kN, franjas, capas, fc, factor_fy * fy)
    return _fuerzas(c, franjas, capas, fc, factor_fy * fy)[1]


# ── Lo que dejó el despiece ─────────────────────────────────────────────────
def _leer_barras(texto) -> tuple[int, int]:
    """'12Ø3/4" (#6)' → (12, 6), como las escribe `despiece`."""
    m = re.match(r"\s*(\d+)\s*Ø.*\(#(\d+)\)", str(texto or ""))
    if not m or int(m[1]) < 2 or int(m[2]) not in BARRA:
        raise ValueError(f"No se entienden las barras «{texto}»: van como 12Ø3/4\" (#6).")
    return int(m[1]), int(m[2])


def repartir_barras(n: int, b_cm: float, h_cm: float) -> tuple[int, int]:
    """(n_b, n_h): barras en cada cara de ancho b y en cada cara de largo h, las de esquina
    contadas en las dos, con la separación más pareja."""
    if n < 4 or n % 2:
        raise ValueError(f"Las barras de una columna van de a pares y son 4 o más, no {n}.")
    return min(((i, n // 2 + 2 - i) for i in range(2, n // 2 + 1)),
               key=lambda r: max((b_cm - 8) / (r[0] - 1), (h_cm - 8) / (r[1] - 1)))


def _columna(fila: dict, direccion: str) -> dict:
    """La columna mirada en la `direccion` del pórtico: `prof` va paralela a las vigas. En
    `seccion`, el primer lado es el de X, como en `despiece.ramas_columna`."""
    if direccion not in ("x", "y"):
        raise ValueError(f"La dirección es «x» o «y», no «{direccion}».")
    b, h = _dims_cm(fila.get("seccion", ""))
    n, num = _leer_barras(fila.get("propuesta"))
    n_b, n_h = (int(fila.get("n_b") or 0), int(fila.get("n_h") or 0))
    if not (n_b or n_h):
        n_b, n_h = repartir_barras(n, b, h)
    if min(n_b, n_h) < 2 or 2 * (n_b + n_h) - 4 != n:
        raise ValueError(f"{n} barras no se reparten con {n_b} en la cara de {b:g} cm y {n_h} "
                         f"en la de {h:g} cm.")
    prof, ancho, n_prof, n_ancho = (b, h, n_b, n_h) if direccion == "x" else (h, b, n_h, n_b)
    As, db = BARRA[num]
    db_e = ESTRIBOS[int(fila.get("estribo") or 3)][1]
    r = REC_COLUMNA_CM + db_e + db / 2
    paso = (prof - 2 * r) / (n_prof - 1)
    return {"ancho": ancho, "prof": prof, "Ag_cm2": b * h, "gancho_cm": prof - REC_COLUMNA_CM - db_e,
            "franjas": [(ancho / 100, prof / 100)],
            "capas": [((r + i * paso) / 100, (n_ancho if i in (0, n_prof - 1) else 2) * As)
                      for i in range(n_prof)]}


def _dato(fila: dict, clave: str) -> float | None:
    """El dato de la fila, o None si no está o es un hueco de la tabla (NaN)."""
    v = fila.get(clave)
    if v is None or v != v:
        return None
    revisar_numeros(**{clave: v})
    return float(v)


def _viga(fila: dict, fc: float, fy: float) -> dict:
    """Resistencia de la viga en la cara del nudo: `neg` con tracción arriba y `pos`, abajo."""
    b, h = _dims_cm(fila.get("seccion", ""))
    barras = [_leer_barras(fila.get(k)) for k in ("sup_propuesta", "inf_propuesta")]
    sup, inf = (n * BARRA[num][0] for n, num in barras)
    sup += _dato(fila, "As_losa_cm2") or 0.0
    r, alto = CENTRO_VIGA_CM / 100, h / 100
    bf, hf = ((_dato(fila, k) or 0.0) / 100 for k in ("bf_cm", "hf_cm"))
    ala = [(bf, hf), (b / 100, alto - hf)] if bf and hf else [(b / 100, alto)]
    M = {(cara, k): momento_nominal(0.0, *seccion, fc, fy, k) for k in (1.0, FY_PROBABLE)
         for cara, seccion in (("neg", ([(b / 100, alto)], [(r, inf), (alto - r, sup)])),
                               ("pos", (ala, [(r, sup), (alto - r, inf)])))}
    return {"b": b, "h": h, "As": {"neg": sup, "pos": inf}, "M": M,
            "db": max(BARRA[num][1] for _, num in barras), "borde": _dato(fila, "borde_cm")}


def _rango(Pu) -> tuple[float, float]:
    """(menor, mayor) de un Pu suelto o de un par, en kN."""
    par = (Pu, Pu) if isinstance(Pu, (int, float)) else tuple(Pu)
    return float(min(par)), float(max(par))


# ── El nudo ─────────────────────────────────────────────────────────────────
def _gamma(col: dict, vigas: list, transversales) -> tuple[float, int]:
    """(γ, caras confinadas) de C.21.7.4.1. Una viga confina la cara si tapa tres cuartos."""
    alto = max(v["h"] for v in vigas if v)
    trans = [_dims_cm(t.get("seccion", "") if isinstance(t, dict) else t) for t in transversales]
    alto = max([alto] + [h for _, h in trans])

    def confina(b, h, cara):
        return min(b, cara) * h >= 0.75 * cara * alto - 1e-9

    en_x = sum(confina(v["b"], v["h"], col["ancho"]) for v in vigas if v)
    en_y = sum(confina(b, h, col["prof"]) for b, h in trans)
    caras = en_x + en_y
    # con tres caras siempre hay dos opuestas
    return (1.7 if caras == 4 else 1.2 if 2 in (en_x, en_y) else 1.0), caras


def revisar_nudo(columna: dict, izq: dict | None, der: dict | None, Pu_kN, Pu_sup_kN=None, *,
                 fc: float, fy: float, nivel: str = "DES", direccion: str = "x",
                 columna_sup: dict | None = None, H_sup_m: float | None = None,
                 transversales=(), Pu_max_kN: float | None = None) -> dict:
    """El nudo de `columna` con las vigas `izq` y `der` (None si de ese lado no hay), en una
    dirección del pórtico. Las filas son las que devuelven `despiece.procesar_columnas` y
    `procesar_vigas`; se leen `seccion` y las barras propuestas.

    `Pu_kN` = la carga axial mayorada de la columna de abajo con sismo en esta dirección, y
    `Pu_sup_kN` la de la de arriba, o None en la cubierta: un valor o (menor, mayor), con la
    compresión positiva. `columna_sup` = la de arriba, si no es igual. `transversales` = las
    secciones de las vigas que llegan en la otra dirección.
    En cada viga se puede agregar: `As_losa_cm2`, el acero de la losa en el ancho efectivo, que
    C.21.6.2.2 pide sumar al de arriba; `bf_cm` y `hf_cm`, el ala comprimida (C.8.12); y
    `borde_cm`, del eje de la viga al costado más cercano de la columna, si no va centrada.
    Sin `As_losa_cm2` el nudo puede quedar «por revisar»: va 0 si no hay losa.
    En la columna, `n_b` y `n_h` son las barras en cada cara de ancho b y de largo h, con las de
    esquina en las dos; sin ellos se reparten parejo.

    El cortante del nudo descuenta el de la columna de arriba, ΣMpr/`H_sup_m` (piso a piso, con
    el momento por igual arriba y abajo y el punto de inflexión a media altura). Sin
    `H_sup_m`, no descuenta nada. En DMO la norma solo pide la columna fuerte.

    `Pu_max_kN` = la mayor de todas las combinaciones: con Ag·f'c/10 o menos, en DES no se
    exige la columna fuerte (C.21.6.1). Si no cumple y se exige, hay que agrandar la columna o
    dejar de contarla ante el sismo (C.21.6.2.3; en DMO, hasta el 10 % de un piso, C.21.3.6.3).
    `Mpr_vigas_kNm` es lo más que las vigas le pueden pasar a las columnas, para
    `cortante_columna`."""
    revisar_materiales(fc, fy, "MPa")
    des = es_nivel_des(nivel)
    if izq is None and der is None:
        raise ValueError("Al nudo no le llega ninguna viga en esta dirección.")
    col = _columna(columna, direccion)
    vigas = [_viga(v, fc, fy) if v is not None else None for v in (izq, der)]

    def suma(que, k=1.0):
        """Lo de las dos vigas en el peor sentido del sismo: una con tracción arriba y la otra,
        abajo."""
        return max(sum(que(v, cara, k) for v, cara in zip(vigas, caras) if v)
                   for caras in (("neg", "pos"), ("pos", "neg")))

    pisos = [(columna_sup or columna, Pu_sup_kN), (columna, Pu_kN)]
    Mnc = []
    for fila, Pu in pisos:
        c = _columna(fila, direccion)
        Mnc.append(0.0 if Pu is None else
                   min(momento_nominal(P, c["franjas"], c["capas"], fc, fy) for P in _rango(Pu)))
    Mnb = suma(lambda v, cara, k: v["M"][cara, k])
    Mpr = suma(lambda v, cara, k: v["M"][cara, k], FY_PROBABLE)
    razon = sum(Mnc) / Mnb
    exige = not (des and Pu_max_kN is not None and Pu_max_kN <= col["Ag_cm2"] * fc / 100)

    revisado = {"columna fuerte": razon >= RAZON_MINIMA - 1e-9 if exige else True}
    r = {"nivel": "DES" if des else "DMO", "direccion": direccion,
         "Mnc_kNm": tuple(round(m, 1) for m in Mnc), "Mnb_kNm": round(Mnb, 1),
         "Mpr_vigas_kNm": round(Mpr, 1), "razon": round(razon, 3), "exige_razon": exige}
    if des:
        T = suma(lambda v, cara, k: k * fy * v["As"][cara] / 10, FY_PROBABLE)              # kN
        V_col = 0.0 if Pu_sup_kN is None or H_sup_m is None else Mpr / _largo_m({"L": H_sup_m}, 0)
        b_ef = min(col["ancho"] if v["b"] >= col["ancho"] else
                   min(col["ancho"], v["b"] + col["prof"], 2 * (v["borde"] or col["ancho"] / 2))
                   for v in vigas if v)
        gamma, caras = _gamma(col, vigas, transversales)
        phiVn = PHI_NUDO * gamma * raiz_fc_mpa(fc) * b_ef * col["prof"] / 10              # kN
        pasa, db = None not in vigas, max(v["db"] for v in vigas if v)
        gancho = max(fy * db / (5.4 * raiz_fc_mpa(fc)), 8 * db, 15.0)
        pide, hay = (20 * db, col["prof"]) if pasa else (gancho, col["gancho_cm"])
        revisado["cortante del nudo"] = T - V_col <= phiVn * (1 + 1e-9)
        revisado["barras de la viga en el nudo"] = hay >= pide - 1e-9
        r |= {"Vj_kN": round(T - V_col, 1), "V_columna_kN": round(V_col, 1),
              "phiVn_kN": round(phiVn, 1), "gamma": gamma, "caras_confinadas": caras,
              "ancho_efectivo_cm": round(b_ef, 1), "barras_pasan": pasa,
              "pide_barra_cm": round(pide, 1), "hay_barra_cm": round(hay, 2)}
    no_cumple = [k for k, ok in revisado.items() if not ok]
    falta = ["acero de la losa"] if any(v is not None and _dato(v, "As_losa_cm2") is None
                                        for v in (izq, der)) else []
    return r | {"no_cumple": no_cumple, "falta": falta,
                "cumple_todo": False if no_cumple else None if falta else True}


def estribos_nudo(columna: dict, vigas_x, vigas_y=(), *, fc: float, fyt: float,
                  nivel: str = "DES") -> dict:
    """Los estribos de la columna en la altura del nudo, que no están en el peso de la columna:
    ahí el largo es el libre. `vigas_x` y `vigas_y` = las secciones, o las filas de `despiece`,
    de las vigas que llegan en cada dirección.

    DES (C.21.7.3): siguen los de confinamiento de ℓo. Si llegan vigas por los cuatro lados y
    cada una mide de ancho tres cuartos de la columna, alcanza con la mitad del Ash y hasta 15 cm
    de separación, en la altura de la viga más baja.
    DMO: también siguen los de ℓo. La norma pide menos, el mínimo de la ecuación C.11-13
    (C.21.3.5.12 y C.11.10.2)."""
    b, h = _dims_cm(columna.get("seccion", ""))
    n, num = _leer_barras(columna.get("propuesta"))
    estribo = int(columna.get("estribo") or 3)
    en_x, en_y = ([_dims_cm(v.get("seccion", "") if isinstance(v, dict) else v) for v in vigas]
                  for vigas in (vigas_x, vigas_y))
    if not en_x + en_y:
        raise ValueError("Al nudo no le llega ninguna viga.")
    altos = [alto for _, alto in en_x + en_y]
    est = estribos_columna(0.0, b, h, BARRA[num][1], 3.0, fc=fc, fyt=fyt, n_long=n, nivel=nivel,
                           estribo=estribo)
    s = s_bajo = est["s_conf_cm"]
    mitad = (es_nivel_des(nivel) and len(en_x) == len(en_y) == 2
             and all(bv >= 0.75 * h - 1e-9 for bv, _ in en_x)
             and all(bv >= 0.75 * b - 1e-9 for bv, _ in en_y))
    if mitad:
        s_bajo = _floor_cm(min(2 * est["s_ash_cm"], 15.0))
    juegos = math.ceil(min(altos) / s_bajo) + math.ceil((max(altos) - min(altos)) / s)
    texto = f"{NOMBRE_ESTRIBO[estribo]}: @{s_bajo:g} en {min(altos):g} cm de nudo"
    if max(altos) > min(altos):
        texto += f" y @{s:g} en los otros {max(altos) - min(altos):g}"
    return {"texto": texto, "s_cm": s_bajo, "mitad": mitad, "juegos": juegos,
            "kg": round(juegos * est["kg_juego"], 1)}


# ── La columna ──────────────────────────────────────────────────────────────
def _mayor_momento(col: dict, Pu, fc: float, fy: float, factor_fy: float) -> float:
    """El mayor momento de la columna en el rango de Pu (kN·m). Crece hasta la carga
    balanceada y después baja: se busca entre los ejes neutros de los dos extremos."""
    seccion = col["franjas"], col["capas"], fc, factor_fy * fy
    c1, c2 = (_eje_neutro(P, *seccion) for P in _rango(Pu))
    n = 1 if c1 == c2 else 400
    return max(_fuerzas(c1 * (c2 / c1) ** (i / n), *seccion)[1] for i in range(n + 1))


def cortante_columna(columna: dict, L_m: float, Pu_kN, *, fc: float, fy: float,
                     fyt: float | None = None, nivel: str = "DES", direccion: str = "x",
                     M_vigas_kNm=(None, None), Vu_kN: float = 0.0,
                     V_omega_kN: float | None = None) -> dict:
    """Cortante de diseño de una columna por capacidad, y el estribo que pide: `Av_m2m`, para
    pasárselo a `despiece.procesar_columnas` (el mayor de las dos direcciones).

    `L_m` = la altura libre. `Pu_kN` = la carga axial mayorada con sismo, un valor o (menor,
    mayor): el momento va con la del rango que da el mayor y el concreto, con la menor.
    DES (C.21.6.5): los momentos probables de los dos extremos entre `L_m`. No hace falta
    contar más de lo que las vigas pueden pasar: `M_vigas_kNm` = (arriba, abajo), la parte de
    `Mpr_vigas_kNm` del nudo que le toca a esta columna, o None donde no hay tope, como en la
    base. Nunca menos que `Vu_kN`, el del análisis. El concreto no cuenta si el sismo pone la
    mitad o más y Pu baja de Ag·f'c/20.
    DMO (C.21.3.3.2, Decreto 092 de 2011): los momentos nominales, o `V_omega_kN`, el de las
    combinaciones con Ω0·E, si es menor; tampoco menos que `Vu_kN`.
    Si con el tope de las vigas o con Ω0 la columna queda más débil a cortante que a flexión,
    φ es 0.60 y no 0.75 (`cortante_viga.vn_necesario`).
    `cumple_seccion` es el tope de los estribos (C.11.4.7.9): si es False, va otra sección."""
    revisar_materiales(fc, fy, "MPa")
    des = es_nivel_des(nivel)
    col = _columna(columna, direccion)
    L = _largo_m({"L": L_m, "seccion": columna.get("seccion")}, 0)
    Mn = _mayor_momento(col, Pu_kN, fc, fy, 1.0)
    M = _mayor_momento(col, Pu_kN, fc, fy, FY_PROBABLE) if des else Mn
    revisar_numeros({"Vu_kN": Vu_kN, "V_omega_kN": V_omega_kN or 0.0,
                     "M_vigas_kNm (arriba)": M_vigas_kNm[0] or 0.0,
                     "M_vigas_kNm (abajo)": M_vigas_kNm[1] or 0.0})
    topes = M_vigas_kNm if des else (None, None)
    V_cap = sum(M if tope is None else min(M, abs(tope)) for tope in topes) / L
    Vu = abs(float(Vu_kN))
    Ve = max(V_cap if des or V_omega_kN is None else min(V_cap, abs(V_omega_kN)), Vu)

    b, d = col["ancho"] * 10, col["capas"][-1][0] * 1000                                 # mm
    Pu, Ag = _rango(Pu_kN)[0], col["Ag_cm2"] * 100                                       # kN, mm²
    axial = 1000 * Pu / Ag                                                               # MPa
    Vc = 0.17 * max(1 + (axial / 14 if Pu >= 0 else 0.29 * axial), 0) * raiz_fc_mpa(fc) * b * d / 1000
    if des and V_cap >= Ve / 2 and axial < fc / 20:
        Vc = 0.0
    Vn = vn_necesario(Ve, 2 * Mn / L)
    Vs = max(Vn - Vc, 0.0)
    return {"nivel": "DES" if des else "DMO", "direccion": direccion,
            "M_columna_kNm": round(M, 1), "V_capacidad_kN": round(V_cap, 1), "Ve_kN": round(Ve, 1),
            "Vc_kN": round(Vc, 1), "Vs_kN": round(Vs, 1),
            "phi": PHI_V if max(Vn, Vc) >= 2 * Mn / L else PHI_V_FRAGIL,
            "Av_m2m": round(Vs / (min(fyt or fy, 420.0) * d), 7),
            "cumple_seccion": Vs * 1000 <= vs_maximo(fc) * b * d * (1 + 1e-9)}
