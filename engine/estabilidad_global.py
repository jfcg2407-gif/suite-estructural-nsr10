"""
Estabilidad GLOBAL — falla profunda por debajo de la cimentación.

El modo que ningún chequeo local ve. Un muro puede cumplir volcamiento,
deslizamiento y capacidad portante, y aun así irse entero con el talud: la
superficie de falla pasa POR DEBAJO de la zapata y no la corta. Los tres
chequeos de `muro_contencion.py` miran el muro contra el suelo; este mira el
conjunto contra el terreno.

MÉTODO
    Dovelas sobre una superficie circular. Dos formulaciones:

    Fellenius (ordinario)  — no iterativo, ignora las fuerzas entre dovelas.
        FS = Σ[c·Δl + (W·cosα − u·Δl)·tanφ] / Σ[W·senα]

    Bishop simplificado    — itera, sí considera la componente horizontal.
        FS = Σ[(c·b + W·tanφ)/mα] / Σ[W·senα]
        mα = cosα·(1 + tanα·tanφ/FS)

    Bishop da SIEMPRE un FS mayor que Fellenius sobre el mismo círculo —
    Fellenius subestima entre 5 % y 20 %. Esa desigualdad se usa como
    verificación en los tests: no depende de ninguna hoja de referencia.

ALCANCE — lo que este módulo NO hace
    · Superficies no circulares (cuñas, planos débiles)
    · Interacción suelo-estructura: el muro entra como SOBRECARGA sobre el
      terreno, no como un cuerpo rígido que gira con la masa
    · Sismo (análisis pseudo-estático)
    Para un muro corriente sobre terreno firme la aproximación alcanza; sobre
    arcilla blanda o talud pronunciado hay que ir a un programa de taludes.

UNIDADES (las de obra): longitudes en m, γ en Tn/m³, cohesión en Tn/m².

Módulo PURO.
"""
from __future__ import annotations

import math

FS_GLOBAL_MIN = 1.5          # práctica corriente para condición estática
GAMMA_AGUA = 1.0             # Tn/m³
N_DOVELAS = 30               # 30 dovelas ya converge a <0.5 % del FS


def _y_terreno(x: float, perfil: list[tuple[float, float]]) -> float:
    """Cota del terreno en x, interpolando el perfil (lista de (x, y))."""
    if not perfil:
        raise ValueError("perfil vacío")
    if x <= perfil[0][0]:
        return perfil[0][1]
    if x >= perfil[-1][0]:
        return perfil[-1][1]
    for (x1, y1), (x2, y2) in zip(perfil, perfil[1:]):
        if x1 <= x <= x2:
            if x2 == x1:
                return y2
            return y1 + (y2 - y1) * (x - x1) / (x2 - x1)
    return perfil[-1][1]


def _dovelas(xc: float, yc: float, R: float, perfil: list[tuple[float, float]],
             n: int) -> list[dict]:
    """Parte la masa deslizante en dovelas verticales.

    El círculo corta el terreno en dos puntos; entre ellos se reparten n
    dovelas de igual ancho. Una dovela cuyo centro queda fuera del círculo o
    con altura nula no aporta y se descarta.
    """
    if R <= 0:
        raise ValueError("R debe ser > 0")

    # Extremos: se buscan por barrido fino donde el círculo cruza el terreno.
    x_ini = xc - R
    x_fin = xc + R
    paso = 2.0 * R / 400.0
    cortes = []
    x = x_ini
    prev = None
    while x <= x_fin:
        dx = x - xc
        dentro = R * R - dx * dx
        if dentro >= 0:
            y_circ = yc - math.sqrt(dentro)          # rama inferior
            dif = _y_terreno(x, perfil) - y_circ
            if prev is not None and prev[1] * dif < 0:
                cortes.append((prev[0] + x) / 2.0)
            prev = (x, dif)
        x += paso

    if len(cortes) < 2:
        return []

    xa, xb = cortes[0], cortes[-1]
    b = (xb - xa) / n
    if b <= 0:
        return []

    out = []
    for i in range(n):
        xm = xa + b * (i + 0.5)
        dx = xm - xc
        dentro = R * R - dx * dx
        if dentro <= 0:
            continue
        y_circ = yc - math.sqrt(dentro)
        h = _y_terreno(xm, perfil) - y_circ
        if h <= 0:
            continue
        alfa = math.asin(max(-1.0, min(1.0, dx / R)))
        out.append({"x": xm, "b": b, "h": h, "alfa": alfa,
                    "y_base": y_circ, "dl": b / math.cos(alfa)})
    return out


def _propiedades(y: float, estratos: list[dict], y_superficie: float) -> dict:
    """c, φ y γ del estrato que contiene la cota y (estratos de arriba abajo)."""
    z = y_superficie - y
    acumulado = 0.0
    for e in estratos:
        acumulado += e["espesor"]
        if z <= acumulado:
            return e
    return estratos[-1]


def factor_seguridad(xc: float, yc: float, R: float,
                     perfil: list[tuple[float, float]],
                     estratos: list[dict],
                     metodo: str = "bishop",
                     nivel_freatico: float | None = None,
                     sobrecargas: list[dict] | None = None,
                     n_dovelas: int = N_DOVELAS) -> dict:
    """FS de un círculo dado, por Fellenius o Bishop simplificado.

    Args:
        xc, yc, R:      centro y radio del círculo
        perfil:         [(x, y)] del terreno, de izquierda a derecha
        estratos:       [{"espesor", "gamma", "c", "phi"}] de arriba abajo
        metodo:         'fellenius' o 'bishop'
        nivel_freatico: cota (no profundidad) del agua. None = sin agua.
        sobrecargas:    [{"x_ini", "x_fin", "q"}] en Tn/m² — acá entra el muro
    """
    if metodo not in ("fellenius", "bishop"):
        raise ValueError("método debe ser 'fellenius' o 'bishop'")
    if not estratos:
        raise ValueError("hace falta al menos un estrato")

    dov = _dovelas(xc, yc, R, perfil, n_dovelas)
    if not dov:
        return {"valido": False, "motivo": "el círculo no corta el terreno"}

    y_sup = max(y for _, y in perfil)
    sobrecargas = sobrecargas or []

    for d in dov:
        prop = _propiedades(d["y_base"], estratos, y_sup)
        d["c"] = prop.get("c", 0.0)
        d["phi"] = prop.get("phi", 0.0)
        gamma = prop.get("gamma", 1.8)

        W = gamma * d["b"] * d["h"]
        for sc in sobrecargas:
            if sc["x_ini"] <= d["x"] <= sc["x_fin"]:
                W += sc["q"] * d["b"]
        d["W"] = W

        if nivel_freatico is None:
            d["u"] = 0.0
        else:
            d["u"] = max(0.0, (nivel_freatico - d["y_base"]) * GAMMA_AGUA)

    motor = sum(d["W"] * math.sin(d["alfa"]) for d in dov)
    if motor <= 0:
        return {"valido": False, "motivo": "momento motor nulo o negativo"}

    if metodo == "fellenius":
        resistente = sum(
            d["c"] * d["dl"]
            + max(0.0, d["W"] * math.cos(d["alfa"]) - d["u"] * d["dl"])
            * math.tan(math.radians(d["phi"]))
            for d in dov)
        FS = resistente / motor
        iteraciones = 1
    else:
        FS = 1.0
        for iteraciones in range(1, 51):
            resistente = 0.0
            for d in dov:
                tanphi = math.tan(math.radians(d["phi"]))
                m_alfa = math.cos(d["alfa"]) * (
                    1.0 + math.tan(d["alfa"]) * tanphi / FS)
                if abs(m_alfa) < 1e-9:
                    continue
                resistente += (d["c"] * d["b"]
                               + (d["W"] - d["u"] * d["b"]) * tanphi) / m_alfa
            nuevo = resistente / motor
            if abs(nuevo - FS) < 1e-6:
                FS = nuevo
                break
            FS = nuevo

    return {"valido": True, "FS": FS, "metodo": metodo,
            "n_dovelas": len(dov), "momento_motor": motor,
            "iteraciones": iteraciones,
            "cumple": FS >= FS_GLOBAL_MIN, "minimo": FS_GLOBAL_MIN,
            "circulo": {"xc": xc, "yc": yc, "R": R}}


def buscar_circulo_critico(perfil: list[tuple[float, float]],
                           estratos: list[dict],
                           x_centros: tuple[float, float, int],
                           y_centros: tuple[float, float, int],
                           radios: tuple[float, float, int],
                           metodo: str = "bishop",
                           nivel_freatico: float | None = None,
                           sobrecargas: list[dict] | None = None) -> dict:
    """Barre una malla de centros y radios y devuelve el círculo de menor FS.

    Es fuerza bruta a propósito: el espacio de búsqueda no es convexo y un
    optimizador se queda en mínimos locales. Con una malla razonable el
    resultado es estable y, sobre todo, reproducible.

    Args:
        x_centros, y_centros, radios: (desde, hasta, n_pasos)
    """
    def _rango(t):
        a, b, n = t
        if n < 1:
            raise ValueError("n_pasos debe ser >= 1")
        if n == 1:
            return [a]
        return [a + (b - a) * i / (n - 1) for i in range(n)]

    mejor = None
    evaluados = 0
    for xc in _rango(x_centros):
        for yc in _rango(y_centros):
            for R in _rango(radios):
                r = factor_seguridad(xc, yc, R, perfil, estratos, metodo,
                                     nivel_freatico, sobrecargas)
                if not r["valido"]:
                    continue
                evaluados += 1
                if mejor is None or r["FS"] < mejor["FS"]:
                    mejor = r

    if mejor is None:
        return {"valido": False, "evaluados": 0,
                "motivo": "ningún círculo de la malla corta el terreno"}

    return {"valido": True, "critico": mejor, "FS": mejor["FS"],
            "cumple": mejor["cumple"], "evaluados": evaluados,
            "circulo": mejor["circulo"]}
