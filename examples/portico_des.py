"""
Un pórtico de concreto DES de tres pisos, de las cargas a las barras, con los módulos de este
repositorio y nada más que numpy:

    python examples/portico_des.py

Edificio de vivienda en Armenia, suelo D, con tres vanos de 6 m y pórticos cada 5 m. Se diseña un
pórtico interior: sismo (A.4), análisis elástico, vigas y columnas, nudos, cortante por
capacidad y la zapata de una columna interior. Prueba columnas de 40 cm en adelante hasta
que cumple todo.

Es un ejemplo, no un diseño. Le faltan, entre otras cosas, las derivas (A.6), la esbeltez, la otra
dirección, el diafragma con la torsión, la losa y las demás zapatas.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine import despiece, fhe, nudos, zapatas  # noqa: E402
from engine.flexion import KGCM2_POR_MPA, as_flexion  # noqa: E402
from engine.nsr10_data import CIUDADES, SISTEMAS  # noqa: E402

FC, FY = 28.0, 420.0                    # MPa
LUCES, ALTURAS = [6.0] * 3, [3.2] * 3   # m
ANCHO, PORTICOS = 5.0, 4                # m entre pórticos, y cuántos hay
MUERTA, VIVA = 6.0, 1.8                 # kN/m²: losa de 12 cm, acabados y muros; vivienda (B.4.2)
VIGA, LOSA = "V35x50", 0.12
LOSA_CM2 = 3.3                          # Ø3/8" cada 25 cm, arriba, en el ancho efectivo (C.8.12)
SUELO = dict(sigma_t=2.0, hf=1.5, gamma_m=1.8)      # kg/cm², m, Tn/m³
SISTEMA = next(s for s in SISTEMAS if s.startswith("Pórtico de concreto — DES"))
G = 9.80665                             # kN por Tn
PISOS, EJES = len(ALTURAS), len(LUCES) + 1


# ── Análisis ────────────────────────────────────────────────────────────────
def portico_plano(viga, col, w, fuerzas):
    """Análisis elástico, por rigideces, de un pórtico plano empotrado en la base. `viga` y `col` =
    (área, inercia); `w` = la carga de cada vano, en kN/m; `fuerzas` = la horizontal de cada
    piso, en kN. Las fuerzas internas no dependen de E, que vale 1.

    Devuelve las seis fuerzas de extremo de cada barra, en sus ejes: N, V y M en cada punta, con M
    positivo antihorario."""
    def gdl(piso, eje):
        n = 3 * (piso * EJES + eje)
        return [n, n + 1, n + 2]

    n = 3 * (PISOS + 1) * EJES
    K, F, barras = np.zeros((n, n)), np.zeros(n), {}
    for p in range(PISOS):
        for v, L in enumerate(LUCES):
            barras["viga", p, v] = (gdl(p + 1, v) + gdl(p + 1, v + 1), L, *viga, np.eye(3),
                                    w[v] * L / 2 * np.array([0, 1, L / 6, 0, 1, -L / 6]))
        for e in range(EJES):
            barras["col", p, e] = (gdl(p, e) + gdl(p + 1, e), ALTURAS[p], *col,
                                   np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1]]), np.zeros(6))
            F[gdl(p + 1, e)[0]] += fuerzas[p] / EJES
    for clave, (i, L, area, inercia, giro, fijas) in barras.items():
        a, b, m, t = area / L, 12 * inercia / L**3, 6 * inercia / L**2, 4 * inercia / L
        k = np.array([[a, 0, 0, -a, 0, 0], [0, b, m, 0, -b, m], [0, m, t, 0, -m, t / 2],
                      [-a, 0, 0, a, 0, 0], [0, -b, -m, 0, b, -m], [0, m, t / 2, 0, -m, t]])
        T = np.kron(np.eye(2), giro)
        barras[clave] = i, k @ T, fijas
        K[np.ix_(i, i)] += T.T @ k @ T
        F[i] -= T.T @ fijas
    U, libre = np.zeros(n), slice(3 * EJES, None)                # la base está empotrada
    U[libre] = np.linalg.solve(K[libre, libre], F[libre])
    return {clave: kT @ U[i] + fijas for clave, (i, kT, fijas) in barras.items()}


def analizar(lado, b, h, sismo):
    """(combinaciones mayoradas, D, L, E). Cada combinación (B.2.4.2) es (carga de cada vano,
    fuerzas de extremo)."""
    viga, col = (b * h, 0.35 * b * h**3 / 12), (lado**2, 0.70 * lado**4 / 12)        # C.10.10.4.1
    muerta, viva = MUERTA * ANCHO + b * (h - LOSA) * 24, VIVA * ANCHO                # kN/m
    D = portico_plano(viga, col, [muerta] * 3, [0] * PISOS)
    E = portico_plano(viga, col, [0] * 3, sismo)
    # la viva: en todos los vanos, en dos seguidos y alternados (C.8.11.2)
    L = {vanos: portico_plano(viga, col, [viva * x for x in vanos], [0] * PISOS)
         for vanos in ((1, 1, 1), (1, 1, 0), (0, 1, 1), (1, 0, 1), (0, 1, 0))}
    combos = []
    for d, v, s in ((1.4, 0, 0), (1.2, 1.6, 0), (1.2, 1.0, 1), (1.2, 1.0, -1), (0.9, 0, 1), (0.9, 0, -1)):
        for vanos, Li in L.items():
            combos.append(([d * muerta + v * viva * x for x in vanos],
                           {k: d * D[k] + v * Li[k] + s * E[k] for k in D}))
    return combos, D, L[1, 1, 1], E


# ── Diseño ──────────────────────────────────────────────────────────────────
def peso_de_un_piso(lado, b, h):
    largo, fondo = sum(LUCES), (PORTICOS - 1) * ANCHO
    vigas = PORTICOS * largo + EJES * fondo
    return MUERTA * largo * fondo + 24 * (vigas * b * (h - LOSA) + PORTICOS * EJES * lado**2 * ALTURAS[0])


def momentos_de_viga(f, w, L, cara):
    """(el negativo más grande en las caras de los apoyos (C.8.9.3), el positivo más grande)."""
    x = np.linspace(cara, L - cara, 61)
    M = -f[2] + f[1] * x - w * x**2 / 2                          # positivo = tracción abajo
    return max(-min(M[0], M[-1]), 0), max(M.max(), 0)


def acero_cm2(M_kNm, b, h):
    return as_flexion(M_kNm / G, 100 * b, 100 * h - 6, FC * KGCM2_POR_MPA, FY * KGCM2_POR_MPA)


def resiste(c, Pu, Mu):
    """¿La columna aguanta Pu y Mu juntos, con φ = 0.65? La carga axial tiene su tope (C.10.3.6.2)."""
    As = sum(As for _, As in c["capas"])
    P0 = (0.85 * FC * (c["Ag_cm2"] - As) + FY * As) / 10                                  # kN
    return Pu <= 0.65 * 0.75 * P0 and Mu <= 0.65 * nudos.momento_nominal(
        Pu / 0.65, c["franjas"], c["capas"], FC, FY)


def columnas_que_alcanzan(lado_cm, L, cargas):
    """Fila de `procesar_columnas` con el menos acero que resiste las (Pu, Mu) de `cargas`."""
    for cuantia in np.arange(0.010, 0.0401, 0.0025):
        fila = despiece.procesar_columnas([{"seccion": f"C{lado_cm}x{lado_cm}", "L": L,
                                            "As_pmm_m2": cuantia * lado_cm**2 / 1e4}], fc=FC, fyt=FY)[0]
        c = nudos._columna(fila, "x")
        if all(resiste(c, Pu, Mu) for Pu, Mu in cargas):
            return fila
    return {**fila, "estado": "error"}


def zapata_interior(lado, PD, PL, ME, arranques):
    """La cuadrada más chica que sirve para las combinaciones de servicio de B.2.3.1, en Tn: cuadrada
    porque el sismo viene igual en la otra dirección."""
    casos = ((PD, PL, 0), (PD, 0, 0.7 * ME), (PD, 0.75 * PL, 0.75 * 0.7 * ME), (0.6 * PD, 0, 0.7 * ME))
    for B in np.arange(lado + 0.45, 6.01, 0.05):
        zs = [zapatas.zapata_aislada(D, L, t1=lado, t2=lado, fc=FC * KGCM2_POR_MPA, fy=FY * KGCM2_POR_MPA,
                                     Mx=M, B_min=round(B, 2), arranques=arranques, **SUELO) for D, L, M in casos]
        if all(z["Bx"] == z["By"] == zs[0]["Bx"] and z["cumple_todo"] for z in zs):
            break
    return max(zs, key=lambda z: (z["h"], z["As_x"] + z["As_y"]))


def disenar(lado_cm):
    """El diseño con columnas cuadradas de `lado_cm`, y en `fallas` lo que no cumple."""
    lado, (b, h) = lado_cm / 100, (x / 100 for x in despiece._dims_cm(VIGA))
    fallas = []

    # Sismo (A.4): cortante de base y fuerza de cada piso, entre pórticos iguales
    Aa, Av = CIUDADES["Armenia (Quindío)"]
    pisos = [fhe.StoreyInput(f"piso {p + 1}", sum(ALTURAS[:p + 1]), peso_de_un_piso(lado, b, h))
             for p in range(PISOS)]
    sismo = fhe.calcular_fhe(Aa, Av, "D", 1.0, SISTEMAS[SISTEMA],
                             fhe.periodo_aproximado(SISTEMA, sum(ALTURAS)), pisos, sistema=SISTEMA)
    combos, D, viva, E = analizar(lado, b, h, [p["Fx"] / PORTICOS for p in sismo.pisos])

    # Vigas: en cada piso, la peor de los tres vanos
    ln, hn = LUCES[0] - lado, ALTURAS[0] - h
    muerta = MUERTA * ANCHO + b * (h - LOSA) * 24
    vigas = []
    for p in range(PISOS):
        neg, pos = np.max([momentos_de_viga(f["viga", p, v], w[v], LUCES[v], lado / 2)
                           for w, f in combos for v in range(len(LUCES))], axis=0)
        vigas.append({"seccion": VIGA, "L": ln, "As_top_m2": acero_cm2(neg, b, h) / 1e4,
                      "As_bot_m2": acero_cm2(pos, b, h) / 1e4, "As_losa_cm2": LOSA_CM2,
                      "Vg_kN": (1.2 * muerta + VIVA * ANCHO) * ln / 2, "Mu_neg": neg, "Mu_pos": pos})
    vigas = despiece.procesar_vigas(vigas, fc=FC, fy=FY)
    fallas += [f"viga {v['seccion']} del piso {p + 1}" for p, v in enumerate(vigas) if v["estado"] == "error"]

    # Columnas: interiores (ejes 1 y 2) y de borde (0 y 3), con lo peor de cada piso en la cara
    cols, nudo, corte = {}, {}, {}
    for donde, ejes in (("interior", (1, 2)), ("borde", (0, 3))):
        Pu = {}
        for p in range(PISOS):
            cargas = [(f["col", p, e][0], max(abs(f["col", p, e][2]), abs(f["col", p, e][5]))
                       - abs(f["col", p, e][1]) * h / 2) for _, f in combos for e in ejes]
            Pu[p] = min(c[0] for c in cargas), max(c[0] for c in cargas)
            cols[donde, p] = columnas_que_alcanzan(lado_cm, hn, cargas)
        # Nudos, con las barras que quedaron puestas, y cortante de la columna por capacidad
        for p in range(PISOS):
            v, arriba = vigas[p], cols.get((donde, p + 1))
            nudo[donde, p] = nudos.revisar_nudo(
                cols[donde, p], v, v if donde == "interior" else None, Pu[p], Pu.get(p + 1), fc=FC, fy=FY,
                columna_sup=arriba, H_sup_m=ALTURAS[p + 1] if arriba else None, transversales=[VIGA] * 2,
                Pu_max_kN=Pu[p][1])
        for p in range(PISOS):
            reparto = [nudo[donde, q]["Mpr_vigas_kNm"] / (2 if q < PISOS - 1 else 1) if q >= 0 else None
                       for q in (p, p - 1)]
            corte[donde, p] = q = nudos.cortante_columna(cols[donde, p], hn, Pu[p], fc=FC, fy=FY,
                                                         M_vigas_kNm=reparto)
            fila = despiece.procesar_columnas([{**cols[donde, p], "Av_m2m": q["Av_m2m"]}], fc=FC, fyt=FY)[0]
            fila["kg_estribos_nudo"] = nudos.estribos_nudo(
                fila, [VIGA] * (2 if donde == "interior" else 1), [VIGA] * 2, fc=FC, fyt=FY)["kg"]
            if cols[donde, p]["estado"] == "error" or fila["estado"] == "error" or not q["cumple_seccion"]:
                fallas.append(f"columna de {donde}, piso {p + 1}")
            fallas += [f"{k}, {donde}, piso {p + 1}" for k in nudo[donde, p]["no_cumple"]]
            cols[donde, p] = fila

    zapata = zapata_interior(lado, *(abs(f["col", 0, 1][i]) / G for f, i in ((D, 0), (viva, 0), (E, 2))),
                             nudos._leer_barras(cols["interior", 0]["propuesta"]))
    if not zapata["cumple_todo"]:
        fallas.append("zapata")
    return {"lado": lado_cm, "fallas": fallas, "sismo": sismo, "vigas": vigas, "columnas": cols, "nudos": nudo,
            "cortante": corte, "zapata": zapata}


def main():
    print("Pórtico DES de tres pisos en Armenia, vigas de 35x50. Columnas:\n")
    for lado in range(40, 81, 5):
        r = disenar(lado)
        print(f"  C{lado}x{lado}: " + ("cumple todo" if not r["fallas"] else f"no cumplen {len(r['fallas'])}: "
                                       + "; ".join(r["fallas"][:3]) + ("…" if len(r["fallas"]) > 3 else "")))
        if not r["fallas"]:
            break
    s = r["sismo"]
    print(f"\nSismo   W = {s.W:.0f} kN · T = {s.T:.2f} s · V = {s.V:.0f} kN ({100 * s.V / s.W:.1f} % del peso)")
    for p, v in enumerate(r["vigas"]):
        print(f"\nViga piso {p + 1}   {v['seccion']} · Mu = −{v['Mu_neg']:.0f} y +{v['Mu_pos']:.0f} kN·m · arriba "
              f"{v['sup_propuesta']} · abajo {v['inf_propuesta']}\n        {v['estribos']}")
    for (donde, p), c in r["columnas"].items():
        n, q = r["nudos"][donde, p], r["cortante"][donde, p]
        razon = f"{n['razon']:.2f}" + ("" if n["exige_razon"] else " (no se exige: poca carga axial, C.21.6.1)")
        print(f"\nColumna de {donde}, piso {p + 1}   {c['seccion']} · {c['propuesta']}\n        {c['estribos']}"
              f"\n        ΣMnc/ΣMnb = {razon} · nudo Vu = {n['Vj_kN']:.0f} de {n['phiVn_kN']:.0f} kN · "
              f"columna Ve = {q['Ve_kN']:.0f} kN")
    z = r["zapata"]
    print(f"\nZapata interior   {z['Bx']:.2f}×{z['By']:.2f} m, h = {z['h']:.2f} m · {z['barras_x']} y {z['barras_y']}")
    acero = despiece.resumen_acero(list(r["columnas"].values()), r["vigas"], fc=FC, fy=FY)
    print(f"\nAcero de seis tramos de columna y tres de viga: {acero['total_con_traslapos']:.0f} kg, con traslapos")
    return r


if __name__ == "__main__":
    main()
