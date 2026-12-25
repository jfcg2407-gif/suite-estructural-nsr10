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

    Con sismo (seudo-estático, H.5.2.5) al denominador se le suma kh·W·brazo/R.
    Comprobado contra Taylor (cortes a 60°, 75° y 90° con φ = 0) y el talud simple
    de ACADS: ver tests/test_estabilidad_global.py.

    Bishop da SIEMPRE un FS mayor que Fellenius sobre el mismo círculo —
    Fellenius subestima entre 5 % y 20 %. Esa desigualdad se usa como
    verificación en los tests: no depende de ninguna hoja de referencia.

ALCANCE — lo que este módulo NO hace
    · Superficies no circulares (cuñas, planos débiles)
    · Interacción suelo-estructura: el muro entra como SOBRECARGA sobre el
      terreno, no como un cuerpo rígido que gira con la masa
    · Estratos inclinados y grietas de tracción en la corona
    Para un muro corriente sobre terreno firme la aproximación alcanza; sobre
    arcilla blanda o talud pronunciado hay que ir a un programa de taludes.

UNIDADES (las de obra): longitudes en m, γ en Tn/m³, cohesión en Tn/m².

Módulo PURO.
"""
from __future__ import annotations

import itertools
import math

FS_GLOBAL_MIN = 1.5          # taludes, condición estática — tabla H.2.4-1 (H.5.2.7)
FS_GLOBAL_SISMO_MIN = 1.05   # taludes, seudo-estática — tabla H.2.4-1
GAMMA_AGUA = 1.0             # Tn/m³
N_DOVELAS = 50
N_AFINAR = 5                 # mitades del paso de la malla alrededor del crítico
M_ALFA_MIN = 0.2             # con menos, Bishop da números sin sentido (Whitman y Bailey)


def _y_terreno(x: float, perfil: list[tuple[float, float]]) -> float:
    """Cota del terreno en x, interpolando el perfil. Fuera de él sigue horizontal."""
    if x <= perfil[0][0]:
        return perfil[0][1]
    for (x1, y1), (x2, y2) in zip(perfil, perfil[1:]):
        if x <= x2 and x2 > x1:
            return y1 + (y2 - y1) * (x - x1) / (x2 - x1)
    return perfil[-1][1]


def _masas(xc: float, yc: float, R: float,
           perfil: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Tramos [xa, xb] en que el arco de abajo va por debajo del terreno y sale a la
    superficie en las dos puntas. Un círculo puede dejar más de uno (una berma, el pie de
    un corte): cada uno desliza por su cuenta. Donde el terreno queda más alto que el
    centro y el arco no llega a salir, no hay masa."""
    lejos = abs(xc) + R + max(abs(x) for x, _ in perfil) + 1.0
    puntos = [(-lejos, perfil[0][1]), *perfil, (lejos, perfil[-1][1])]
    cortes = []
    for (x1, y1), (x2, y2) in zip(puntos, puntos[1:]):
        dx, dy = x2 - x1, y2 - y1                      # el tramo del terreno contra el círculo
        a = dx * dx + dy * dy
        p = dx * (x1 - xc) + dy * (y1 - yc)
        disc = p * p - a * ((x1 - xc) ** 2 + (y1 - yc) ** 2 - R * R)
        if a > 0 and disc > 0:
            for t in ((-p - math.sqrt(disc)) / a, (-p + math.sqrt(disc)) / a):
                if 0.0 <= t <= 1.0 and y1 + t * dy <= yc:
                    cortes.append(x1 + t * dx)
    cortes.sort()
    masas = []
    for xa, xb in zip(cortes, cortes[1:]):
        xm = (xa + xb) / 2.0
        if xb - xa > 1e-6 * R and _y_terreno(xm, perfil) > yc - math.sqrt(R * R - (xm - xc) ** 2):
            masas.append((xa, xb))
    return masas


def _capas(estratos: list[dict], perfil: list[tuple[float, float]]) -> list[tuple]:
    """[(techo, base, estrato)] en cotas, desde el punto más alto del terreno. El último
    estrato sigue hacia abajo."""
    if not estratos:
        raise ValueError("hace falta al menos un estrato")
    y, capas = max(y for _, y in perfil), []
    for e in estratos:
        if e.get("gamma") is None or not e["gamma"] > 0:
            raise ValueError(f"estrato sin gamma: {e}")
        capas.append((y, y - e["espesor"], e))
        y -= e["espesor"]
    capas[-1] = (capas[-1][0], -math.inf, estratos[-1])
    return capas


def _fs_masa(xa: float, xb: float, xc: float, yc: float, R: float, perfil: list,
             capas: list, metodo: str, nivel_freatico: float | None,
             sobrecargas: list[dict], n: int, kh: float) -> dict | None:
    """FS de una masa, o None si no la empuja nada hacia ningún lado."""
    b = (xb - xa) / n
    dovelas, motor, sismo, peso, alto = [], 0.0, 0.0, 0.0, 0.0
    for i in range(n):
        x = xa + b * (i + 0.5)
        y_base = yc - math.sqrt(R * R - (x - xc) ** 2)
        y_sup = _y_terreno(x, perfil)
        W = sum(e["gamma"] * b * max(0.0, min(y_sup, techo) - max(y_base, base))
                for techo, base, e in capas)
        Q = sum(s["q"] * max(0.0, min(x + b / 2, s["x_fin"]) - max(x - b / 2, s["x_ini"]))
                for s in sobrecargas)
        suelo = next(e for _, base, e in capas if y_base > base)
        u = 0.0 if nivel_freatico is None else \
            GAMMA_AGUA * max(0.0, min(nivel_freatico, y_sup) - y_base)
        seno = (x - xc) / R
        dovelas.append((seno, W + Q, suelo.get("c", 0.0),
                        math.tan(math.radians(suelo.get("phi", 0.0))), u))
        motor += (W + Q) * seno
        sismo += kh * (W * (yc - (y_base + y_sup) / 2.0) + Q * (yc - y_sup)) / R
        peso += W + Q
        alto = max(alto, y_sup - y_base)
    lado = -1.0 if motor < 0 else 1.0                  # empuja hacia donde baja el arco
    motor = abs(motor) + sismo
    if motor <= 1e-6 * peso:
        return None

    datos = [(lado * s, math.sqrt(1.0 - s * s), W, c, t, u) for s, W, c, t, u in dovelas]
    FS = sum(c * b / cos + max(0.0, W * (cos - kh * sen) - u * b / cos) * t
             for sen, cos, W, c, t, u in datos) / motor
    usado, iteraciones = "fellenius", 1
    if metodo == "bishop":
        F = max(FS, 0.01)
        for iteraciones in range(1, 101):
            m = [cos + sen * t / F for sen, cos, _, _, t, _ in datos]
            nuevo = sum((c * b + (W - u * b) * t) / max(mi, M_ALFA_MIN)
                        for (_, _, W, c, t, u), mi in zip(datos, m)) / motor
            cambio, F = abs(nuevo - F), nuevo
            if cambio < 1e-6:
                break
        if cambio < 1e-6 and min(m) >= M_ALFA_MIN:
            FS, usado = F, "bishop"
    minimo = FS_GLOBAL_SISMO_MIN if kh > 0 else FS_GLOBAL_MIN
    return {"valido": True, "FS": FS, "metodo": usado, "n_dovelas": n,
            "momento_motor": motor, "iteraciones": iteraciones,
            "cumple": FS >= minimo, "minimo": minimo,
            "circulo": {"xc": xc, "yc": yc, "R": R},
            "x_ini": xa, "x_fin": xb, "espesor_max": alto,
            "desliza_hacia": "izquierda" if lado > 0 else "derecha",
            "fuera_del_perfil": xa < perfil[0][0] - 1e-9 or xb > perfil[-1][0] + 1e-9}


def factor_seguridad(xc: float, yc: float, R: float,
                     perfil: list[tuple[float, float]],
                     estratos: list[dict],
                     metodo: str = "bishop",
                     nivel_freatico: float | None = None,
                     sobrecargas: list[dict] | None = None,
                     n_dovelas: int = N_DOVELAS, kh: float = 0.0,
                     no_cortar: tuple[float, float] | None = None) -> dict:
    """FS de un círculo dado, por Fellenius o Bishop simplificado.

    Args:
        xc, yc, R:      centro y radio del círculo
        perfil:         [(x, y)] del terreno, de izquierda a derecha; fuera de él se
                        supone horizontal (`fuera_del_perfil` lo avisa)
        estratos:       [{"espesor", "gamma", "c", "phi"}] horizontales, de arriba abajo
                        desde el punto más alto del terreno
        metodo:         'fellenius' o 'bishop'
        nivel_freatico: cota (no profundidad) del agua. None = sin agua. Donde el
                        terreno queda más bajo, el agua se toma a ras del terreno.
        sobrecargas:    [{"x_ini", "x_fin", "q"}] en Tn/m² — acá entra el muro
        kh:             coeficiente sísmico del análisis seudo-estático (KST de la tabla
                        H.5.2-1, H.5.2.5). Con kh > 0 el mínimo es 1.05.
        no_cortar:      (x_ini, x_fin) donde la superficie no puede salir: una zapata

    Sirve para taludes que bajan a cualquiera de los dos lados. Si el círculo deja varias
    masas, manda la de menor FS. Si en alguna dovela Bishop no es de fiar (mα < 0.2) o no
    converge, se da el de Fellenius, que es menor; `metodo` dice cuál se usó.
    """
    if metodo not in ("fellenius", "bishop"):
        raise ValueError("método debe ser 'fellenius' o 'bishop'")
    if R <= 0:
        raise ValueError("R debe ser > 0")
    if len(perfil) < 2 or any(b[0] < a[0] for a, b in zip(perfil, perfil[1:])):
        raise ValueError("el perfil va de izquierda a derecha y con al menos dos puntos")
    if kh < 0:
        raise ValueError("kh va sin signo: el sismo empuja hacia donde desliza")
    capas = _capas(estratos, perfil)

    masas = _masas(xc, yc, R, perfil)
    if not masas:
        return {"valido": False, "motivo": "el círculo no corta el terreno"}
    if no_cortar:
        masas = [m for m in masas
                 if not any(no_cortar[0] < x < no_cortar[1] for x in m)]
        if not masas:
            return {"valido": False, "motivo": "el círculo corta la zapata"}
    casos = [_fs_masa(xa, xb, xc, yc, R, perfil, capas, metodo, nivel_freatico,
                      sobrecargas or [], n_dovelas, kh) for xa, xb in masas]
    casos = [c for c in casos if c]
    if not casos:
        return {"valido": False, "motivo": "la masa no desliza hacia ningún lado"}
    return min(casos, key=lambda c: c["FS"])


def buscar_circulo_critico(perfil: list[tuple[float, float]],
                           estratos: list[dict],
                           x_centros: tuple[float, float, int],
                           y_centros: tuple[float, float, int],
                           radios: tuple[float, float, int],
                           metodo: str = "bishop",
                           nivel_freatico: float | None = None,
                           sobrecargas: list[dict] | None = None,
                           kh: float = 0.0,
                           no_cortar: tuple[float, float] | None = None) -> dict:
    """Barre una malla de centros y radios y devuelve el círculo de menor FS.

    Es fuerza bruta a propósito: el espacio de búsqueda no es convexo y un
    optimizador se queda en mínimos locales. En cada centro se prueban, además de los
    radios de la malla, los que pasan por los quiebres del terreno: el crítico suele
    salir justo por el pie y una malla pareja lo salta. Desde el mejor se afina con pasos
    cada vez más cortos, sin salir de la malla. El resultado es reproducible.

    Args:
        x_centros, y_centros, radios: (desde, hasta, n_pasos)

    `descartados` cuenta los círculos que no sirvieron, por motivo, y `avisos` dice qué le
    puede faltar a la búsqueda: por ejemplo, que el crítico quedó en el borde de la malla.
    """
    def _rango(t):
        a, b, n = t
        if n < 1:
            raise ValueError("n_pasos debe ser >= 1")
        if n == 1:
            return [a]
        return [a + (b - a) * i / (n - 1) for i in range(n)]

    def evaluar(circulo):
        return factor_seguridad(*circulo, perfil, estratos, metodo, nivel_freatico,
                                sobrecargas, kh=kh, no_cortar=no_cortar)

    ejes = [_rango(t) for t in (x_centros, y_centros, radios)]
    limites = [(min(e), max(e)) for e in ejes]

    def con_quiebres(xc, yc, Rs):
        por_quiebre = [math.hypot(xc - x, yc - y) * (1.0 - 1e-9) for x, y in perfil]
        return [*Rs, *(r for r in por_quiebre if limites[2][0] < r < limites[2][1])]

    mejor, donde, evaluados, descartados = None, None, 0, {}
    for xc, yc in itertools.product(*ejes[:2]):
        for radio in con_quiebres(xc, yc, ejes[2]):
            r = evaluar((xc, yc, radio))
            if not r["valido"]:
                descartados[r["motivo"]] = descartados.get(r["motivo"], 0) + 1
                continue
            evaluados += 1
            if mejor is None or r["FS"] < mejor["FS"]:
                mejor, donde = r, (xc, yc, radio)

    if mejor is None:
        return {"valido": False, "evaluados": 0, "descartados": descartados,
                "motivo": "ningún círculo de la malla sirve: "
                          + ", ".join(f"{n} {m}" for m, n in descartados.items())}

    pasos = [abs(e[1] - e[0]) if len(e) > 1 else 0.0 for e in ejes]
    for _ in range(N_AFINAR):
        pasos = [p / 2.0 for p in pasos]
        mejora = True
        while mejora:
            mejora = False
            xs, ys, Rs = ({min(max(x + k * p, a), b) for k in (-1, 0, 1)}
                          for x, p, (a, b) in zip(donde, pasos, limites))
            for xc, yc in itertools.product(sorted(xs), sorted(ys)):
                for radio in con_quiebres(xc, yc, sorted(Rs)):
                    r = evaluar((xc, yc, radio))
                    if r["valido"] and r["FS"] < mejor["FS"] - 1e-4:
                        mejor, donde, mejora = r, (xc, yc, radio), True

    avisos = []
    borde = [nombre for nombre, x, (a, b) in zip(("x del centro", "y del centro", "radio"),
                                                 donde, limites)
             if min(x - a, b - x) < 1e-6 * (b - a)]
    if borde:
        avisos.append(f"El crítico quedó en el borde de la malla ({', '.join(borde)}): puede "
                      "haber uno peor afuera. Ampliala.")
    if mejor["fuera_del_perfil"]:
        avisos.append("El crítico se sale del perfil dado: ahí se supuso terreno horizontal.")
    if mejor["metodo"] != metodo:
        avisos.append("En el crítico Bishop no es de fiar (mα < 0.2): se dio el de Fellenius.")
    return {"valido": True, "critico": mejor, "FS": mejor["FS"],
            "cumple": mejor["cumple"], "minimo": mejor["minimo"], "evaluados": evaluados,
            "descartados": descartados, "circulo": mejor["circulo"], "avisos": avisos}
