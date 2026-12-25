"""
Zapata COMBINADA: dos columnas sobre una sola zapata rectangular (C.15.10).

La salida cuando dos zapatas aisladas se montan, o cuando la columna del lindero y su vecina
están muy cerca para una viga de conexión.

Modelo: zapata rígida, con la presión del suelo lineal a lo largo de la línea de columnas (X) y
pareja a lo ancho (C.15.10.3). A lo largo trabaja como una viga cargada por el suelo y apoyada en
las columnas: acero arriba entre las dos y abajo en los voladizos. A lo ancho, bajo cada columna
hay una viga transversal que reparte TODA la carga de esa columna en el ancho B.

Se mira cada posición de la viva (en las dos columnas, en una o en ninguna: B.2.3.1), los momentos
de las columnas en los dos sentidos y 1.4D (C.9-1). De las zapatas que cumplen queda la que gasta
menos concreto.

Es práctica y no norma: el ancho de la viga transversal (la columna y d/2 a cada lado), los topes
de largo y de alto, y que el centro de la zapata vaya bajo la resultante de D + L.

No revisa: asentamientos (los diferenciales son lo que más daño le hace a una combinada), sismo,
ni una zapata trapezoidal.

UNIDADES: cargas en Tn, momentos en Tn·m, longitudes en m, σt en kg/cm², f'c y fy en kg/cm².
Módulo PURO.
"""
from __future__ import annotations

import math

from engine import flexion
from engine.despiece import BARRAS, NUM_BARRA
from engine.flexion import PHI_CORTE
from engine.zapatas import (COMBO_NSR10, H_MAX_CONECTADA, H_MIN_CONECTADA, VUELO_MIN, _anclaje,
                            _as_flexion, _capa, _ceil5, _dice_combo, _dice_union, _entra, _lados,
                            _sigma_n, _union, _vc_uni, _vp_con_momento)

LADO_TOPE = 12.0          # m, del dimensionador: más larga ya es una losa
PACIENCIA = 40            # largos seguidos, de 5 en 5 cm, sin gastar menos concreto
_FORMAS = ("rectas", "con gancho", "no alcanza")


def _casos(PD: tuple, PL: tuple, M: tuple, combo: tuple) -> tuple[list, list]:
    """(de servicio, mayorados), cada uno (P1, P2, m1, m2): la viva en las dos columnas, en una
    o en ninguna, y cada momento en los dos sentidos."""
    signos = sorted({(s1 * M[0], s2 * M[1]) for s1 in (1, -1) for s2 in (1, -1)})
    vivas = [(1, 1), (1, 0), (0, 1), (0, 0)]
    norma = tuple(combo) == COMBO_NSR10
    f_M = max(*combo, 1.4) if norma else max(combo)

    def arma(factores, f):
        cargas = {(fD * PD[0] + f1 * PL[0], fD * PD[1] + f2 * PL[1]) for fD, f1, f2 in factores}
        return [(*P, f * m1, f * m2) for P in sorted(cargas) if sum(P) > 0 for m1, m2 in signos]

    return (arma([(1, *v) for v in vivas], 1.0),
            arma([(combo[0], combo[1] * a, combo[1] * b) for a, b in vivas]
                 + [(1.4, 0, 0)] * norma, f_M))


def _presion(caso: tuple, x1: float, x2: float, S: float) -> tuple[float, float]:
    """(w0, k) [Tn/m, Tn/m²]: el suelo empuja w0 + k·x por metro de largo, con x desde el borde
    izquierdo. Es la recta que equilibra las cargas y los momentos de las columnas."""
    P1, P2, m1, m2 = caso
    k = 12 * (P1 * (x1 - S / 2) + P2 * (x2 - S / 2) + m1 + m2) / S ** 3
    return (P1 + P2) / S - k * S / 2, k


def _corte_y_momento(caso: tuple, w: tuple, x1: float, x2: float, x: float
                     ) -> tuple[float, float]:
    """(V [Tn], M [Tn·m]) de la zapata como viga en `x`. M positivo tracciona abajo."""
    (P1, P2, m1, m2), (w0, k) = caso, w
    V, M = w0 * x + k * x ** 2 / 2, w0 * x ** 2 / 2 + k * x ** 3 / 6
    for P, m, xi in ((P1, m1, x1), (P2, m2, x2)):
        if x > xi:
            V, M = V - P, M + m - P * (x - xi)
    return V, M


def _viga(casos: list, x1: float, x2: float, S: float, caras: tuple) -> dict:
    """La zapata a lo largo con las cargas mayoradas. `caras` = las cuatro caras de las columnas,
    de izquierda a derecha. En los voladizos el momento crece hasta la cara (C.15.4.2); entre
    columnas es mayor abajo en las caras y arriba donde el cortante se anula."""
    vigas = [(c, _presion(c, x1, x2, S)) for c in casos]
    en_caras = [[_corte_y_momento(c, w, x1, x2, x)[1] for c, w in vigas] for x in caras]
    arriba = [max(0.0, *(-m for m in ms)) for ms in en_caras]
    medio = 0.0
    for c, (w0, k) in vigas:
        raiz = w0 ** 2 + 2 * k * c[0]                   # V = w0·x + k·x²/2 − P1 = 0
        x0 = 2 * c[0] / (w0 + math.sqrt(raiz)) if raiz >= 0 and w0 + math.sqrt(raiz) > 0 else 0
        if caras[1] < x0 < caras[2]:
            medio = max(medio, -_corte_y_momento(c, (w0, k), x1, x2, x0)[1])
    return {"vigas": vigas, "abajo": [max(0.0, *ms) for ms in en_caras], "arriba": arriba,
            "M_sup": max(medio, *arriba)}


def _corte_a_d(v: dict, x1: float, x2: float, S: float, caras: tuple, d: float) -> float:
    """El mayor cortante [Tn] a `d` metros de las caras de las columnas (C.11.11.1.1)."""
    i1, d1, i2, d2 = caras
    donde = [x for x, vale in ((i1 - d, i1 > d), (d1 + d, d1 + d < i2), (i2 - d, i2 - d > d1),
                               (d2 + d, d2 + d < S)) if vale]
    return max((abs(_corte_y_momento(c, w, x1, x2, x)[0]) for c, w in v["vigas"] for x in donde),
               default=0.0)


def _punzona(v: dict, i: int, x: float, t: tuple, S: float, B: float, d: float, fc: float
             ) -> tuple[float, float]:
    """(Vu, φVc) [Tn] de la columna `i` en su peor caso, con `d` en cm. El perímetro es el más
    corto de los que la separan de la zapata (C.11.11.1.2): el de cuatro caras a d/2, con el
    momento de la columna (C.11.11.7), o el de tres que sale al borde más cercano. En el de tres
    φVc va por 0.75: así el momento baja entero por flexión (C.13.5.3.3(a)). Si a lo ancho o a lo
    largo no cabe, no hay cono: la zapata trabaja como viga y la revisa el cortante a d."""
    (a, b), m = t, d / 200
    izq, der = x - a / 2, S - x - a / 2
    if (B - b) / 2 < m or max(izq, der) < m:
        return 0.0, 1.0
    largo = min(izq, der) + a + m                        # del borde cercano a la cara del frente
    cerrado, abierto = 2 * (a + b + 4 * m), 2 * largo + b + 2 * m
    if min(izq, der) >= m and cerrado <= abierto:
        phiVc = PHI_CORTE * flexion.vc_punzonamiento(100 * cerrado, d, fc, a * 100, b * 100)
        return max(_vp_con_momento(c[i] - (w0 + k * x) / B * (a + 2 * m) * (b + 2 * m), 0.0,
                                   c[i + 2], a, b, d) for c, (w0, k) in v["vigas"]), phiVc
    phiVc = 0.75 * PHI_CORTE * flexion.vc_punzonamiento(100 * abierto, d, fc, a * 100, b * 100,
                                                        flexion.ALFA_S["borde"])
    centro = largo / 2 if izq <= der else S - largo / 2
    return max(c[i] - (w0 + k * centro) / B * largo * (b + 2 * m) for c, (w0, k) in v["vigas"]), phiVc


def _anclaje_arriba(sup: dict, M: float, B: float, lv: float, h: float, fc: float, fy: float
                    ) -> dict:
    """Las barras de arriba, desde la cara de la columna hacia su borde, con el momento `M` que hay
    ahí. Llevan más de 30 cm de concreto debajo: ψt = 1.3 (C.12.2.4(a))."""
    uso = _as_flexion(M, B * 100, sup["d"], fc, fy) / sup["As_prop"] if sup["As_prop"] else math.inf
    a = _anclaje({**sup, "uso": uso}, M, B, lv, h, fc, fy)
    a["recta"] *= 1.3
    if a["forma"] == "rectas" and M > 0 and a["recta"] > a["hay"]:
        a["forma"] = "con gancho" if a["gancho"] <= a["hay"] else "no alcanza"
    return a


def _peor_forma(anclajes: list[dict]) -> dict:
    return max(anclajes, key=lambda a: _FORMAS.index(a["forma"]))


def _malla_minima(h: float, fy: float) -> str:
    """Las barras a lo ancho entre las vigas transversales, por C.7.12.2.1: a lo sumo cada
    45 cm (C.15.10.4)."""
    pide = flexion.cuantia_retraccion(fy) * h * 1e4                       # cm²/m
    for nombre, area in BARRAS:
        s = math.floor(area / pide * 100 + 1e-9)
        if s >= 10:
            return f"{nombre} (#{NUM_BARRA[nombre]}) cada {min(s, 45, int(300 * h))} cm"
    return "2 capas"


def zapata_combinada(PD1: float, PL1: float, PD2: float, PL2: float, L: float,
                     t1: float | tuple[float, float], t2: float | tuple[float, float],
                     sigma_t: float, hf: float, gamma_m: float,
                     fc: float = 210.0, fy: float = 4200.0,
                     combo: tuple = COMBO_NSR10, s_piso: float = 0.4,
                     lindero: bool = False, M1: float = 0.0, M2: float = 0.0,
                     arranques1: tuple[int, int] | None = None,
                     arranques2: tuple[int, int] | None = None,
                     B_max: float | None = None) -> dict:
    """Diseña la zapata de dos columnas a `L` metros entre ejes, con cargas de servicio.

    `t1` y `t2` = lado de cada columna, o (en X, en Y); X es la línea de columnas. `lindero`: la
    cara de afuera de la columna 1 está sobre el lindero y la zapata arranca ahí. Si no, el centro
    va bajo la resultante de D + L. `M1` y `M2` = momentos de servicio que flexionan en X. `B_max`
    = lo más ancha que puede ser. Lo demás, como en `zapata_conectada`.

    Devuelve la geometría (`S` a lo largo, `B` a lo ancho, `x1` del borde izquierdo al eje de la
    columna 1, `h`), las barras de abajo y de arriba a lo largo (`barras_inf`, `barras_sup`), en
    `col1` y `col2` la viga transversal de cada una, los `cumple_*` y la `memoria`."""
    flexion.revisar_numeros({"PD1": PD1, "PD2": PD2, "L": L, "M1": M1, "M2": M2}, PL1=PL1, PL2=PL2)
    t = _lados(t1), _lados(t2)
    (a1, b1), (a2, b2) = t
    if L <= (a1 + a2) / 2:
        raise ValueError(f"L = {L:g} m: las columnas se tocan")
    if B_max is not None and not 0 < B_max < math.inf:
        raise ValueError(f"B_max = {B_max}: va en metros, o no se da")
    P1, P2 = PD1 + PL1, PD2 + PL2
    sn = _sigma_n(sigma_t, hf, gamma_m, s_piso, PD1, P1, PD2, P2)
    if P1 + P2 <= 0:
        raise ValueError("las columnas no traen carga")
    servicio, ultimos = _casos((PD1, PD2), (PL1, PL2), (M1, M2), combo)
    Pu = [max(c[i] for c in ultimos) for i in (0, 1)]
    uniones = [_union(arr, p, ti, fc, fy) for arr, p, ti in
               zip((arranques1, arranques2), Pu, t, strict=True)]
    x_R = P2 * L / (P1 + P2)                             # la resultante, desde la columna 1
    ancho_max = min(LADO_TOPE, B_max or LADO_TOPE)

    def _x1(S: float) -> float:
        return a1 / 2 if lindero else S / 2 - x_R

    def _ancho_por_presion(S: float) -> float:
        """El menor B con el que ningún caso pasa de σn; infinito si alguno despega un borde.
        Tampoco con las mayoradas, para que la presión siga siendo una recta."""
        x1, B = _x1(S), max(b1, b2) + 2 * VUELO_MIN
        for casos, mira in ((servicio, True), (ultimos, False)):
            for c in casos:
                w0, k = _presion(c, x1, x1 + L, S)
                if min(w0, w0 + k * S) < -1e-9:
                    return math.inf
                if mira:
                    B = max(B, max(w0, w0 + k * S) / sn)
        return _ceil5(B)

    def _revisa(S: float, B: float, h: float, x1: float, v: dict, caras: tuple) -> dict:
        x = x1, x1 + L
        inf = _capa(max(v["abajo"]), B, h, fc, fy)
        sup = _capa(v["M_sup"], B, h, fc, fy)
        d = min(inf["d"], sup["d"])
        Vu, phiVc = _corte_a_d(v, *x, S, caras, d / 100), PHI_CORTE * _vc_uni(B * 100, d, fc)
        # hacia dónde se ancla cada cara: al borde de su lado, pasando por la columna si hace falta
        vuelos = caras[0], caras[1], S - caras[2], S - caras[3]
        r = {"inf": inf, "sup": sup, "Vu": Vu, "phiVc": phiVc, "corte": Vu <= phiVc,
             "anclaje_inf": _peor_forma([_anclaje(inf, m, B, lv, h, fc, fy)
                                         for m, lv in zip(v["abajo"], vuelos, strict=True)]),
             "anclaje_sup": _peor_forma([_anclaje_arriba(sup, v["arriba"][j], B, vuelos[j], h, fc, fy)
                                         for j in (1, 2)]),
             "arranques": True, "cols": []}
        for i, (a, b) in enumerate(t):
            medio = (x[0] + x[1]) / 2                    # las dos bandas no se montan
            desde, hasta = (0.0, medio) if i == 0 else (medio, S)
            banda = (min(x[i] + a / 2 + inf["d"] / 200, hasta)
                     - max(x[i] - a / 2 - inf["d"] / 200, desde))
            banda = max(a, math.floor(banda / 0.05 + 1e-6) * 0.05)
            lv = (B - b) / 2
            Mu = Pu[i] / B * lv ** 2 / 2                 # toda la carga de la columna, en B
            tr = _capa(Mu, banda, h, fc, fy, inf["db"])
            ancla = _anclaje(tr, Mu, banda, lv, h, fc, fy)
            Vt, phiVt = (Pu[i] / B * max(lv - tr["d"] / 100, 0.0),
                         PHI_CORTE * _vc_uni(banda * 100, tr["d"], fc))
            Vup, phiVcp = _punzona(v, i, x[i], (a, b), S, B, (inf["d"] + tr["d"]) / 2, fc)
            baja = _entra(uniones[i], h, inf, tr)
            r["corte"] &= Vt <= phiVt and Vup <= phiVcp
            r["arranques"] &= baja["arranques"]
            r["cols"].append({"banda": round(banda, 2), "Mu": round(Mu, 2), "barras": tr["texto"],
                              "As": tr["As"], "Vu": round(Vt, 2), "phiVc": round(phiVt, 2),
                              "Vup": round(Vup, 2), "phiVcp": round(phiVcp, 2), "anclaje": ancla,
                              "permitida": tr["permitida"], "arranques": baja["union"]})
        r["flexion"] = (all(c["permitida"] and c["anclaje"]["forma"] != "no alcanza"
                            for c in r["cols"]) and inf["permitida"] and sup["permitida"]
                        and "no alcanza" not in (r["anclaje_inf"]["forma"], r["anclaje_sup"]["forma"]))
        return r

    def _puede_a_lo_ancho(B: float, h: float) -> bool:
        """El cortante de las vigas transversales con las barras más finas. Si ni así pasa, no hace
        falta calcular el acero: descarta casi todas las que no sirven en suelo blando."""
        d = h - 0.075 - 0.0127 / 2
        return all(p / B * ((B - b) / 2 - d) <= PHI_CORTE * _vc_uni((a + d) * 100, d * 100, fc)
                   for p, (a, b) in zip(Pu, t, strict=True))

    # De cada largo y cada alto, el ancho que piden la presión y el cortante; queda la que
    # cumple con menos concreto
    voladizo = VUELO_MIN + a2 / 2
    S = _ceil5(a1 / 2 + L + voladizo if lindero
               else 2 * max(x_R + a1 / 2 + VUELO_MIN, L - x_R + voladizo))
    primero, mejor, sin_mejora, presion, apoya = S, None, 0, False, False
    altos = [round(H_MIN_CONECTADA + 0.05 * i, 2)
             for i in range(round((H_MAX_CONECTADA - H_MIN_CONECTADA) / 0.05) + 1)]
    intento = None                                       # para mostrar algo si ninguna cumple
    while S <= LADO_TOPE + 1e-9 and sin_mejora < PACIENCIA:
        B0, sin_mejora = _ancho_por_presion(S), sin_mejora + (mejor is not None)
        apoya |= B0 < math.inf                           # algún largo no despega
        if B0 <= ancho_max + 1e-9:
            presion, x1 = True, _x1(S)
            caras = x1 - a1 / 2, x1 + a1 / 2, x1 + L - a2 / 2, x1 + L + a2 / 2
            v = _viga(ultimos, x1, x1 + L, S, caras)
            for h in altos:
                d = h - 0.075 - 0.0127                   # con #8, la barra más gruesa
                B = _ceil5(max(B0, _corte_a_d(v, x1, x1 + L, S, caras, d)
                               / (PHI_CORTE * _vc_uni(100, d * 100, fc))))
                para_mostrar = h == altos[-1] and not (mejor or intento)
                if (B > ancho_max + 1e-9 or mejor and S * B * h >= mejor[0] - 1e-9
                        or not (para_mostrar or _puede_a_lo_ancho(B, h))):
                    continue
                r = _revisa(S, B, h, x1, v, caras)
                if r["corte"] and r["flexion"] and r["arranques"]:
                    mejor, sin_mejora = (S * B * h, S, B, h, x1, v, r), 0
                elif para_mostrar:
                    intento = 0.0, S, B, h, x1, v, r
        S = round(S + 0.05, 2)

    mem = [f"σn = {sn:.1f} Tn/m² · P1 = {P1:.1f} / P1u = {Pu[0]:.1f} Tn · P2 = {P2:.1f} / "
           f"P2u = {Pu[1]:.1f} Tn · {_dice_combo(combo)}, con la viva en las dos columnas, en una "
           f"o en ninguna (B.2.3.1)"]
    if not mejor and not intento:                        # ni la presión, o no cabe en el ancho
        S, h = primero, altos[-1]
        x1 = _x1(S)
        caras = x1 - a1 / 2, x1 + a1 / 2, x1 + L - a2 / 2, x1 + L + a2 / 2
        v = _viga(ultimos, x1, x1 + L, S, caras)
        intento = 0.0, S, ancho_max, h, x1, v, _revisa(S, ancho_max, h, x1, v, caras)
    _, S, B, h, x1, v, r = mejor or intento
    if not presion:
        mem.append("⚠ NO CUMPLE presión: " + (
            f"la resultante cae a {x_R + a1 / 2:.2f} m del lindero y la zapata, que tiene que llegar "
            f"a la otra columna, tiene el centro a {primero / 2:.2f} m: se despega. "
            f"Revisar tipología (viga de conexión, trapezoidal, losa o pilotes)."
            if lindero and not apoya else f"ninguna de hasta {LADO_TOPE:g} m de largo y {ancho_max:g} de ancho "
            f"alcanza. Revisar tipología (losa o pilotes)."))
    inf, sup = r["inf"], r["sup"]
    signo = "≤" if r["Vu"] <= r["phiVc"] else "⚠ >"
    mem += [f"Zapata {S:.2f}×{B:.2f} m, h = {h * 100:.0f} cm · el eje de la columna 1 a {x1:.2f} m "
            f"del borde" + (", que es el lindero" if lindero else ""),
            f"A lo largo: Mu abajo {max(v['abajo']):.1f} Tn·m (en la cara, C.15.4.2) → {inf['texto']} "
            f"· Mu arriba {v['M_sup']:.1f} Tn·m (entre columnas) → {sup['texto']} · cortante a d: "
            f"Vu {r['Vu']:.1f} {signo} φVc {r['phiVc']:.1f} Tn"]
    for n, c in enumerate(r["cols"], 1):
        mem.append(f"Columna {n}: viga transversal de {c['banda']:.2f} m con sus {Pu[n - 1]:.1f} Tn "
                   f"repartidas en B → Mu {c['Mu']:.1f} Tn·m → {c['barras']}, encima de las largas · "
                   f"Vu {c['Vu']:.1f} {'≤' if c['Vu'] <= c['phiVc'] else '⚠ >'} φVc {c['phiVc']:.1f} Tn · "
                   + (f"punz. Vu {c['Vup']:.1f} {'≤' if c['Vup'] <= c['phiVcp'] else '⚠ >'} "
                      f"φVc {c['phiVcp']:.1f} Tn" if c["Vup"] else "sin cono de punzonamiento: a lo "
                      "ancho no cabe y la revisa el cortante a d"))
    resto = _malla_minima(h, fy)
    mem.append(f"A lo ancho, entre las dos vigas transversales: {resto} (mínimo, C.7.12.2.1)")
    mem.append("Anclaje (C.15.6): " + " · ".join(
        f"{n} {a['forma']}" for n, a in (("abajo", r["anclaje_inf"]), ("arriba", r["anclaje_sup"]),
                                         ("bajo la columna 1", r["cols"][0]["anclaje"]),
                                         ("bajo la columna 2", r["cols"][1]["anclaje"]))))
    cumple_arranques, pasos = _dice_union(arranques1=r["cols"][0]["arranques"],
                                          arranques2=r["cols"][1]["arranques"])
    if presion and not mejor:
        mem.append(f"⚠ NO CUMPLE: ninguna de hasta {LADO_TOPE:g}×{ancho_max:g} m y "
                   f"{H_MAX_CONECTADA * 100:.0f} cm de alto pasa todo. Se muestra una para ver qué "
                   f"falta. Revisar tipología (losa o pilotes).")
    mem.append("Sin revisar: asentamientos ni sismo.")
    return {
        "tipo": "combinada", "S": S, "B": B, "h": h, "x1": round(x1, 3), "sigma_n": round(sn, 2),
        "combo": combo, "volumen": round(S * B * h, 2),
        "Mu_inf": round(max(v["abajo"]), 2), "Mu_sup": round(v["M_sup"], 2),
        "barras_inf": inf["texto"], "barras_sup": sup["texto"], "barras_resto": resto,
        "Vu": round(r["Vu"], 2), "phiVc": round(r["phiVc"], 2),
        "anclaje_inf": r["anclaje_inf"], "anclaje_sup": r["anclaje_sup"],
        "col1": r["cols"][0], "col2": r["cols"][1],
        "cumple_presion": presion, "cumple_cortante": r["corte"], "cumple_flexion": r["flexion"],
        "cumple_arranques": cumple_arranques,
        "cumple_todo": mejor is not None and cumple_arranques is not False,
        "memoria": mem + pasos,
    }
